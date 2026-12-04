from urllib.parse import urlencode
from django.conf import settings
from django.core.paginator import Paginator
from django.db.models import F, Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext as _

from gallery.models import Folder, Photo

DEFAULT_PAGE_SIZE = 24
SEARCH_SCOPE_FOLDER = 'folder'
SEARCH_SCOPE_DESCENDANTS = 'descendants'
SEARCH_SCOPE_ALL = 'all'
FILTER_MATCH_ALL = 'all'
FILTER_MATCH_ANY = 'any'
MAX_FILTER_TERMS = 20
MAX_SAFE_ID = (1 << 63) - 1


def resolve_folder_context(user, raw_folder_id):
    """
    Resolve the `folder` query parameter safely for the authenticated user.

    Returns `(active_folder, all_media_mode)`.
    Raises `Http404` for non-numeric, out-of-range, non-existent, or cross-user folder IDs.
    """
    folder_id = (raw_folder_id or '').strip()
    if not folder_id:
        return None, False
    if folder_id == 'all':
        return None, True
    if folder_id.isdigit():
        parsed_id = int(folder_id)
        if 1 <= parsed_id <= MAX_SAFE_ID:
            return get_object_or_404(Folder, id=parsed_id, owner=user), False
    raise Http404(_("Folder not found."))


def normalize_search_scope(raw_scope, active_folder, all_media_mode, is_search_active):
    """Normalize search scope to 'folder', 'descendants', 'all', or ''."""
    if all_media_mode or (active_folder is None and is_search_active):
        return SEARCH_SCOPE_ALL
    if active_folder is not None:
        candidate = (raw_scope or '').strip().lower()
        if candidate == SEARCH_SCOPE_FOLDER:
            return SEARCH_SCOPE_FOLDER
        if candidate == SEARCH_SCOPE_DESCENDANTS:
            return SEARCH_SCOPE_DESCENDANTS
        return SEARCH_SCOPE_DESCENDANTS
    return ''


def normalize_filter_terms(raw_terms):
    """Trim, deduplicate case-insensitively, and bound multi-term filter keywords."""
    normalized = []
    seen = set()
    for raw in (raw_terms or []):
        term = (raw or '').strip()
        if not term:
            continue
        key = term.lower()
        if key in seen:
            continue
        seen.add(key)
        normalized.append(term)
        if len(normalized) >= MAX_FILTER_TERMS:
            break
    return normalized


def normalize_filter_match(raw_match):
    """Normalize multi-filter match mode to 'all' (includes all) or 'any' (includes one)."""
    candidate = (raw_match or '').strip().lower()
    if candidate == FILTER_MATCH_ANY:
        return FILTER_MATCH_ANY
    return FILTER_MATCH_ALL


def _build_photo_term_q(user, term):
    return (
        Q(original_filename__icontains=term)
        | Q(description__icontains=term)
        | Q(tags__name__icontains=term, tags__owner=user)
    )


def build_scoped_search_querysets(
    user,
    active_folder,
    all_media_mode,
    query,
    search_scope,
    tag_filter='',
    filter_terms=None,
    filter_match=FILTER_MATCH_ALL,
):
    """
    Build owner-scoped Django ORM querysets for matching photos and folders.

    Descendant lookups use `Folder.get_subtree_queryset()` backed by the bounded
    materialized `tree_path` column (`MAX_DEPTH = 10`) so filtering executes in SQL
    without per-folder queries or Python-side filtering.
    """
    q = (query or '').strip()
    clean_terms = normalize_filter_terms(filter_terms)
    match_mode = normalize_filter_match(filter_match)
    is_search_active = bool(q or clean_terms)

    if all_media_mode or (active_folder is None and is_search_active):
        photos_qs = Photo.objects.filter(owner=user)
        folders_qs = Folder.objects.filter(owner=user) if is_search_active else Folder.objects.none()
    elif active_folder is not None:
        if is_search_active and search_scope == SEARCH_SCOPE_DESCENDANTS:
            subtree_folders = active_folder.get_subtree_queryset(include_self=True)
            photos_qs = Photo.objects.filter(owner=user, folder__in=subtree_folders)
            folders_qs = active_folder.get_subtree_queryset(include_self=False)
        else:
            photos_qs = Photo.objects.filter(owner=user, folder=active_folder)
            folders_qs = Folder.objects.none()
    else:
        photos_qs = Photo.objects.none()
        folders_qs = Folder.objects.none()

    include_folders = all_media_mode or active_folder is None or search_scope == SEARCH_SCOPE_DESCENDANTS

    if clean_terms:
        if match_mode == FILTER_MATCH_ANY:
            photo_any_q = Q()
            folder_any_q = Q()
            for term in clean_terms:
                photo_any_q |= _build_photo_term_q(user, term)
                folder_any_q |= Q(name__icontains=term)
            photos_qs = photos_qs.filter(photo_any_q)
            if include_folders:
                folders_qs = folders_qs.filter(folder_any_q)
        else:
            # Chain .filter() per term so distinct M2M Tag rows satisfy different terms
            for term in clean_terms:
                photos_qs = photos_qs.filter(_build_photo_term_q(user, term))
                if include_folders:
                    folders_qs = folders_qs.filter(name__icontains=term)
        photos_qs = photos_qs.distinct()

    if q:
        photos_qs = photos_qs.filter(_build_photo_term_q(user, q)).distinct()
        if include_folders:
            folders_qs = folders_qs.filter(name__icontains=q)

    clean_tag = (tag_filter or '').strip().lower()
    if clean_tag:
        photos_qs = photos_qs.filter(tags__name=clean_tag, tags__owner=user).distinct()

    return photos_qs, folders_qs, is_search_active


def apply_photo_sorting(photos_qs, sort_by, direction):
    """Apply validated sort order with a deterministic ID tie-breaker for pagination."""
    sort_mapping = {
        'name': 'original_filename',
        'date_created': 'date_created',
        'date_modified': 'date_modified',
        'metadata_date': 'metadata_date',
        'size': 'file_size',
    }
    db_sort_field = sort_mapping.get(sort_by, 'date_created')

    if direction == 'asc':
        if db_sort_field == 'metadata_date':
            return photos_qs.order_by(F('metadata_date').asc(nulls_last=True), 'original_filename', 'id')
        return photos_qs.order_by(db_sort_field, 'id')

    if db_sort_field == 'metadata_date':
        return photos_qs.order_by(F('metadata_date').desc(nulls_last=True), '-date_added', '-id')
    return photos_qs.order_by(f"-{db_sort_field}", '-id')


def paginate_queryset(queryset, page_number, per_page=None):
    """Paginate queryset using Django Paginator while handling invalid page numbers safely."""
    raw_size = per_page if per_page is not None else getattr(settings, 'GALLERY_PAGE_SIZE', DEFAULT_PAGE_SIZE)
    try:
        page_size = max(1, int(raw_size))
    except (TypeError, ValueError):
        page_size = DEFAULT_PAGE_SIZE
    paginator = Paginator(queryset, page_size)
    page_obj = paginator.get_page(page_number)
    return paginator, page_obj


def build_query_string(
    folder_id='',
    q='',
    search_scope='',
    favourite_filter='',
    tag_filter='',
    sort_by='date_created',
    direction='desc',
    expand_raw='',
    filter_terms=None,
    filter_match=FILTER_MATCH_ALL,
):
    """Build URL-encoded query parameters (excluding `page`) to preserve search & filter state."""
    params = []
    if folder_id:
        params.append(('folder', str(folder_id)))
    if q:
        params.append(('q', q))
    clean_terms = normalize_filter_terms(filter_terms)
    match_mode = normalize_filter_match(filter_match)
    for term in clean_terms:
        params.append(('f', term))
    if clean_terms or match_mode == FILTER_MATCH_ANY:
        params.append(('match', match_mode))
    if search_scope and folder_id and folder_id != 'all':
        params.append(('scope', search_scope))
    if favourite_filter:
        params.append(('favourite', favourite_filter))
    if tag_filter:
        params.append(('tag', tag_filter))
    if sort_by:
        params.append(('sort', sort_by))
    if direction:
        params.append(('direction', direction))
    if expand_raw:
        params.append(('expand', expand_raw))
    return urlencode(params)
