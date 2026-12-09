import json
import mimetypes
from urllib.parse import urlsplit
from django.conf import settings
from django.core.files.storage import default_storage
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST, require_GET, require_safe
from django.http import JsonResponse, HttpResponse, Http404, FileResponse
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Count, F
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _, ngettext
from django.contrib import messages

from .models import Folder, Photo, Tag
from accounts.models import UserProfile
from .forms import (
    MAX_UPLOAD_FILE_COUNT,
    MAX_UPLOAD_FILE_SIZE_BYTES,
    MAX_UPLOAD_TOTAL_SIZE_BYTES,
    PhotoUploadForm,
    FolderForm,
    PhotoUpdateForm,
)
from .services.folder_tree import attach_recursive_photo_counts, build_folder_tree
from .services.image_processor import process_image_file, sanitize_original_filename
from .services.search_service import (
    FILTER_MATCH_ALL,
    apply_photo_sorting,
    build_query_string,
    build_scoped_search_querysets,
    normalize_filter_match,
    normalize_filter_terms,
    normalize_search_scope,
    paginate_queryset,
    resolve_folder_context,
)
from .services.storage_service import validate_user_media_access


def _is_ajax_or_json(request):
    return (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or request.content_type == 'application/json'
        or 'application/json' in request.headers.get('accept', '')
    )


def _extract_request_data(request):
    if request.content_type == 'application/json':
        try:
            parsed = json.loads((request.body or b'{}').decode('utf-8'))
            return parsed if isinstance(parsed, dict) else {}
        except (ValueError, UnicodeDecodeError):
            return {}
    return request.POST


def _parse_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value == 1
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return False


def _folder_form_error_message(form):
    if 'parent' in form.errors:
        return form.errors['parent'][0]
    if 'name' in form.errors:
        raw_err = form.errors['name'][0]
        err_data = form.errors.as_data().get('name', [])
        err_code = getattr(err_data[0], 'code', None) if err_data else None
        if err_code in ('invalid_path', 'unique_folder') or 'already exists' in raw_err or 'filesystem path' in raw_err:
            return raw_err
        return _('Please provide a valid folder name.')
    for field_errors in form.errors.values():
        if field_errors:
            return field_errors[0]
    return _('Please provide a valid folder name.')


@login_required
def index_view(request):
    user = request.user
    total_photos_count = Photo.objects.filter(owner=user).count()

    raw_folder_id = request.GET.get('folder', '').strip()
    active_folder, all_media_mode = resolve_folder_context(user, raw_folder_id)

    expanded_ids = set()
    raw_expand = request.GET.get('expand', '').strip()
    if raw_expand:
        for part in raw_expand.split(','):
            part = part.strip()
            if part.isdigit():
                expanded_ids.add(int(part))

    tree_data = build_folder_tree(user, active_folder=active_folder, expanded_ids=expanded_ids)
    active_folder_ancestors = active_folder.get_ancestors() if active_folder else []
    if not tree_data['truncated']:
        folders = sorted(tree_data['folders_flat'], key=lambda f: f.name)
    else:
        folders = list(Folder.objects.filter(owner=user).order_by('name')[:tree_data['limit']])
        attach_recursive_photo_counts(user, folders)

    q = request.GET.get('q', '').strip()
    filter_terms = normalize_filter_terms(request.GET.getlist('f'))
    filter_match = normalize_filter_match(request.GET.get('match', ''))
    is_search_active = bool(q or filter_terms)
    search_scope = normalize_search_scope(
        request.GET.get('scope', ''),
        active_folder=active_folder,
        all_media_mode=all_media_mode,
        is_search_active=is_search_active,
    )
    tag_filter = request.GET.get('tag', '').strip()

    photos_qs, matching_folders_qs, is_search_active = build_scoped_search_querysets(
        user=user,
        active_folder=active_folder,
        all_media_mode=all_media_mode,
        query=q,
        search_scope=search_scope,
        tag_filter=tag_filter,
        filter_terms=filter_terms,
        filter_match=filter_match,
    )

    # Tab counts (total and favourites within the active folder / search scope)
    tab_all_count = photos_qs.count()
    tab_fav_count = photos_qs.filter(is_favourite=True).count()

    # Filter: Favourite
    favourite_filter = request.GET.get('favourite', '').strip()
    if favourite_filter in ['1', 'true', 'True']:
        photos_qs = photos_qs.filter(is_favourite=True)
    else:
        favourite_filter = ''

    # Sorting
    sort_by = request.GET.get('sort', 'date_created').lower()
    direction = request.GET.get('direction', 'desc').lower()
    if sort_by not in ('name', 'date_created', 'date_modified', 'metadata_date', 'size'):
        sort_by = 'date_created'
    if direction not in ('asc', 'desc'):
        direction = 'desc'

    photos_qs = apply_photo_sorting(photos_qs, sort_by, direction)
    photos_qs = photos_qs.select_related('folder').prefetch_related('tags')

    paginator, page_obj = paginate_queryset(photos_qs, request.GET.get('page', '1'))

    if is_search_active:
        if favourite_filter:
            child_folders = []
        else:
            child_folders = list(
                matching_folders_qs.select_related('parent')
                .order_by('name')[:tree_data['limit']]
            )
            if not tree_data['truncated']:
                for cf in child_folders:
                    cf.photo_count = tree_data['recursive_counts'].get(cf.id, 0)
            else:
                attach_recursive_photo_counts(user, child_folders)
    elif all_media_mode:
        child_folders = []
    elif active_folder is not None:
        child_folders = tree_data['active_children']
    else:
        child_folders = tree_data['root_folders']

    folder_param = 'all' if all_media_mode else (str(active_folder.id) if active_folder else '')
    pagination_query = build_query_string(
        folder_id=folder_param,
        q=q,
        search_scope=search_scope,
        favourite_filter=favourite_filter,
        tag_filter=tag_filter,
        sort_by=sort_by,
        direction=direction,
        expand_raw=raw_expand,
        filter_terms=filter_terms,
        filter_match=filter_match,
    )
    clear_search_query = build_query_string(
        folder_id=folder_param,
        q='',
        search_scope=search_scope if active_folder else '',
        favourite_filter=favourite_filter,
        tag_filter=tag_filter,
        sort_by=sort_by,
        direction=direction,
        expand_raw=raw_expand,
        filter_terms=[],
        filter_match=FILTER_MATCH_ALL,
    )
    clear_q_only_query = build_query_string(
        folder_id=folder_param,
        q='',
        search_scope=search_scope if active_folder else '',
        favourite_filter=favourite_filter,
        tag_filter=tag_filter,
        sort_by=sort_by,
        direction=direction,
        expand_raw=raw_expand,
        filter_terms=filter_terms,
        filter_match=filter_match,
    )
    tab_all_query = build_query_string(
        folder_id=folder_param,
        q=q,
        search_scope=search_scope if active_folder else '',
        favourite_filter='',
        tag_filter=tag_filter,
        sort_by=sort_by,
        direction=direction,
        expand_raw=raw_expand,
        filter_terms=filter_terms,
        filter_match=filter_match,
    )
    tab_fav_query = build_query_string(
        folder_id=folder_param,
        q=q,
        search_scope=search_scope if active_folder else '',
        favourite_filter='1',
        tag_filter=tag_filter,
        sort_by=sort_by,
        direction=direction,
        expand_raw=raw_expand,
        filter_terms=filter_terms,
        filter_match=filter_match,
    )
    active_filter_chips = []
    for idx, term in enumerate(filter_terms):
        remaining = [t for j, t in enumerate(filter_terms) if j != idx]
        remove_query = build_query_string(
            folder_id=folder_param,
            q=q,
            search_scope=search_scope if active_folder else '',
            favourite_filter=favourite_filter,
            tag_filter=tag_filter,
            sort_by=sort_by,
            direction=direction,
            expand_raw=raw_expand,
            filter_terms=remaining,
            filter_match=filter_match if remaining else FILTER_MATCH_ALL,
        )
        active_filter_chips.append({'term': term, 'remove_query': remove_query})
    summary_parts = list(filter_terms)
    if q:
        summary_parts.append(q)
    search_summary = ', '.join(summary_parts)

    context = {
        'folders': folders,
        'folder_tree': tree_data['tree'],
        'folder_options': tree_data['options'],
        'folder_tree_truncated': tree_data['truncated'],
        'folder_tree_limit': tree_data['limit'],
        'folder_tree_total': tree_data['total_count'],
        'active_folder': active_folder,
        'active_folder_ancestors': active_folder_ancestors,
        'child_folders': child_folders,
        'all_media_mode': all_media_mode,
        'is_search_active': is_search_active,
        'search_scope': search_scope,
        'matching_folders_count': len(child_folders) if is_search_active else 0,
        'photos': page_obj,
        'page_obj': page_obj,
        'paginator': paginator,
        'is_paginated': page_obj.has_other_pages(),
        'photos_count': paginator.count,
        'total_photos_count': total_photos_count,
        'q': q,
        'filter_terms': filter_terms,
        'filter_match': filter_match,
        'active_filter_chips': active_filter_chips,
        'search_summary': search_summary,
        'pagination_query': pagination_query,
        'clear_search_query': clear_search_query,
        'clear_q_only_query': clear_q_only_query,
        'tab_all_query': tab_all_query,
        'tab_fav_query': tab_fav_query,
        'tab_all_count': tab_all_count,
        'tab_fav_count': tab_fav_count,
        'favourite_filter': favourite_filter,
        'tag_filter': tag_filter,
        'sort_by': sort_by,
        'direction': direction,
        'upload_limits': {
            'max_files': MAX_UPLOAD_FILE_COUNT,
            'max_file_size_bytes': MAX_UPLOAD_FILE_SIZE_BYTES,
            'max_file_size_mb': MAX_UPLOAD_FILE_SIZE_BYTES // (1024 * 1024),
            'max_total_size_bytes': MAX_UPLOAD_TOTAL_SIZE_BYTES,
            'max_total_size_mb': MAX_UPLOAD_TOTAL_SIZE_BYTES // (1024 * 1024),
        },
        'upload_form': PhotoUploadForm(user=user),
        'folder_form': FolderForm(user=user),
    }
    return render(request, 'gallery/index.html', context)


@login_required
@require_POST
def folder_create(request):
    data = _extract_request_data(request)
    form = FolderForm(data, user=request.user)
    if form.is_valid():
        try:
            with transaction.atomic():
                folder = form.save(commit=False)
                folder.owner = request.user
                folder.save()
        except (DjangoValidationError, IntegrityError):
            error_msg = _('A folder with this name already exists in the selected parent folder.')
            if _is_ajax_or_json(request):
                return JsonResponse({'success': False, 'error': error_msg}, status=400)
            messages.error(request, error_msg)
            return redirect('gallery:index')

        if _is_ajax_or_json(request):
            return JsonResponse({
                'success': True,
                'id': folder.id,
                'name': folder.name,
                'parent_id': folder.parent_id,
            })
        messages.success(request, _("Folder '%(name)s' created.") % {'name': folder.name})
        return redirect(f"{reverse('gallery:index')}?folder={folder.id}")

    error_msg = _folder_form_error_message(form)
    if _is_ajax_or_json(request):
        return JsonResponse({'success': False, 'error': error_msg}, status=400)
    messages.error(request, error_msg)
    return redirect('gallery:index')


@login_required
@require_POST
def folder_update(request, pk):
    folder = get_object_or_404(Folder, id=pk, owner=request.user)
    raw_data = _extract_request_data(request)
    raw_name = raw_data.get('name', folder.name)
    raw_parent = raw_data['parent'] if 'parent' in raw_data else folder.parent_id
    payload = {
        'name': '' if raw_name is None else raw_name,
        'parent': '' if raw_parent is None else raw_parent,
    }
    form = FolderForm(payload, instance=folder, user=request.user)
    if form.is_valid():
        try:
            with transaction.atomic():
                updated = form.save()
        except DjangoValidationError as exc:
            error_msg = exc.messages[0] if getattr(exc, 'messages', None) else _('Invalid folder hierarchy or name.')
            if _is_ajax_or_json(request):
                return JsonResponse({'success': False, 'error': error_msg}, status=400)
            messages.error(request, error_msg)
            return redirect(f"{reverse('gallery:index')}?folder={folder.id}")
        except IntegrityError:
            error_msg = _('A folder with this name already exists in the selected parent folder.')
            if _is_ajax_or_json(request):
                return JsonResponse({'success': False, 'error': error_msg}, status=400)
            messages.error(request, error_msg)
            return redirect(f"{reverse('gallery:index')}?folder={folder.id}")

        if _is_ajax_or_json(request):
            return JsonResponse({
                'success': True,
                'id': updated.id,
                'name': updated.name,
                'parent_id': updated.parent_id,
            })
        messages.success(request, _("Folder '%(name)s' updated.") % {'name': updated.name})
        return redirect(f"{reverse('gallery:index')}?folder={updated.id}")

    error_msg = _folder_form_error_message(form)
    if _is_ajax_or_json(request):
        return JsonResponse({'success': False, 'error': error_msg}, status=400)
    messages.error(request, error_msg)
    return redirect(f"{reverse('gallery:index')}?folder={folder.id}")


@login_required
@require_POST
def folder_delete(request, pk):
    folder = get_object_or_404(Folder, id=pk, owner=request.user)
    data = _extract_request_data(request)
    confirm_recursive = _parse_bool(data.get('confirm_recursive'))

    if not folder.is_empty() and not confirm_recursive:
        child_count, photo_count = folder.get_subtree_counts()
        subfolders_label = ngettext('%(count)d subfolder', '%(count)d subfolders', child_count) % {'count': child_count}
        photos_label = ngettext('%(count)d photo', '%(count)d photos', photo_count) % {'count': photo_count}
        error_msg = _(
            "Folder '%(name)s' is not empty (%(subfolders)s, %(photos)s). "
            "Confirm recursive deletion to delete it and all its contents."
        ) % {'name': folder.name, 'subfolders': subfolders_label, 'photos': photos_label}
        if _is_ajax_or_json(request):
            return JsonResponse({
                'success': False,
                'requires_confirmation': True,
                'folder_id': folder.id,
                'folder_name': folder.name,
                'child_folder_count': child_count,
                'photo_count': photo_count,
                'error': error_msg,
            }, status=409)
        messages.error(request, error_msg)
        return redirect(f"{reverse('gallery:index')}?folder={folder.id}")

    folder_name = folder.name
    parent_id = folder.parent_id
    deleted_count = folder.delete_subtree()
    deleted_msg = _("Folder '%(name)s' deleted.") % {'name': folder_name}
    if _is_ajax_or_json(request):
        return JsonResponse({
            'success': True,
            'deleted_folders': deleted_count,
            'parent_id': parent_id,
            'message': deleted_msg,
        })
    messages.success(request, deleted_msg)
    if parent_id:
        return redirect(f"{reverse('gallery:index')}?folder={parent_id}")
    return redirect('gallery:index')


@login_required
@require_POST
def photo_upload(request):
    user = request.user
    folder_id = request.POST.get('folder', '').strip()

    folder = None
    if folder_id and folder_id != 'all' and folder_id.isdigit():
        folder = get_object_or_404(Folder, id=int(folder_id), owner=user)

    post_data = request.POST.copy()
    if folder_id == 'all':
        post_data['folder'] = ''

    form = PhotoUploadForm(post_data, request.FILES, user=user)
    if not form.is_valid():
        error_msg = _('No files provided for upload.')
        if 'files' in form.errors and form.errors['files']:
            error_msg = form.errors['files'][0]
        elif 'folder' in form.errors and form.errors['folder']:
            error_msg = form.errors['folder'][0]

        if _is_ajax_or_json(request):
            return JsonResponse({'success': False, 'error': error_msg}, status=400)

        messages.error(request, error_msg)
        referer = request.META.get('HTTP_REFERER', '')
        if referer and url_has_allowed_host_and_scheme(referer, allowed_hosts={request.get_host()}):
            parsed = urlsplit(referer)
            target = parsed.path or reverse('gallery:index')
            if parsed.query:
                target = f"{target}?{parsed.query}"
            return redirect(target)
        if folder is not None:
            return redirect(f"{reverse('gallery:index')}?folder={folder.id}")
        if folder_id == 'all':
            return redirect(f"{reverse('gallery:index')}?folder=all")
        return redirect('gallery:index')

    if folder is None:
        default_folder, _created = Folder.objects.get_or_create(owner=user, parent=None, name='Default')
        folder = default_folder

    files = form.cleaned_data['files']
    uploaded_count = 0
    errors = []

    for f in files:
        safe_filename = sanitize_original_filename(f.name)
        try:
            processed = process_image_file(f, safe_filename)
            Photo.objects.create(
                owner=user,
                folder=folder,
                original_file=f,
                preview_image=processed['preview_content'],
                thumbnail=processed['thumb_content'],
                original_filename=safe_filename,
                file_format=processed['file_format'],
                file_size=processed['file_size'],
                width=processed['width'],
                height=processed['height'],
                metadata_date=processed['metadata_date'],
                date_created=processed['date_created'],
                camera_make=processed.get('camera_make', ''),
                camera_model=processed.get('camera_model', ''),
                lens_make=processed.get('lens_make', ''),
                lens_model=processed.get('lens_model', ''),
                focal_length=processed.get('focal_length', ''),
                aperture=processed.get('aperture', ''),
                exposure_time=processed.get('exposure_time', ''),
                iso_speed=processed.get('iso_speed', ''),
            )
            uploaded_count += 1
        except Exception as e:
            errors.append(f"{f.name}: {str(e)}")

    if _is_ajax_or_json(request):
        return JsonResponse({
            'success': uploaded_count > 0,
            'uploaded_count': uploaded_count,
            'errors': errors,
            'folder_id': folder.id if folder else 'all',
        }, status=200 if uploaded_count > 0 else 400)

    if uploaded_count > 0:
        messages.success(
            request,
            ngettext(
                "Successfully uploaded %(count)d image.",
                "Successfully uploaded %(count)d images.",
                uploaded_count,
            ) % {'count': uploaded_count},
        )
    if errors:
        for err in errors:
            messages.warning(request, err)

    dest_url = f"{reverse('gallery:index')}?folder={folder.id}" if folder else reverse('gallery:index')
    return redirect(dest_url)


@login_required
@require_GET
def photo_detail_json(request, pk):
    photo = get_object_or_404(Photo.objects.select_related('folder').prefetch_related('tags'), id=pk, owner=request.user)
    tags_list = [t.name for t in photo.tags.all()]

    data = {
        'id': photo.id,
        'original_filename': photo.original_filename,
        'preview_url': photo.original_file.url if photo.file_format == 'GIF' else (photo.preview_image.url if photo.preview_image else photo.original_file.url),
        'thumbnail_url': photo.thumbnail.url if photo.thumbnail else photo.original_file.url,
        'original_url': photo.original_file.url,
        'download_url': f"/gallery/photo/{photo.id}/download/",
        'file_format': photo.file_format,
        'file_size_formatted': photo.file_size_formatted,
        'dimensions_formatted': photo.dimensions_formatted,
        'width': photo.width,
        'height': photo.height,
        'description': photo.description,
        'is_favourite': photo.is_favourite,
        'tags': tags_list,
        'date_added': photo.date_added.strftime('%Y-%m-%d %H:%M:%S'),
        'date_created': photo.date_created.strftime('%Y-%m-%d %H:%M:%S') if photo.date_created else _('Unknown'),
        'date_modified': photo.date_modified.strftime('%Y-%m-%d %H:%M:%S'),
        'metadata_date': photo.metadata_date.strftime('%Y-%m-%d %H:%M:%S') if photo.metadata_date else '',
        'camera_make': photo.camera_make,
        'camera_model': photo.camera_model,
        'lens_make': photo.lens_make,
        'lens_model': photo.lens_model,
        'focal_length': photo.focal_length,
        'aperture': photo.aperture,
        'exposure_time': photo.exposure_time,
        'iso_speed': photo.iso_speed,
        'folder_name': photo.folder.name if photo.folder else _('Uncategorized'),
    }
    return JsonResponse(data)


@login_required
@require_POST
def photo_toggle_favourite(request, pk):
    photo = get_object_or_404(Photo, id=pk, owner=request.user)
    photo.is_favourite = not photo.is_favourite
    photo.save(update_fields=['is_favourite', 'date_modified'])
    return JsonResponse({
        'success': True,
        'id': photo.id,
        'is_favourite': photo.is_favourite,
    })


@login_required
@require_POST
def photo_update(request, pk):
    photo = get_object_or_404(Photo, id=pk, owner=request.user)
    description = request.POST.get('description', '').strip()
    tags_str = request.POST.get('tags', '')

    photo.description = description
    photo.save(update_fields=['description', 'date_modified'])

    if tags_str is not None:
        raw_tag_names = [t.strip().lower()[:100] for t in tags_str.split(',') if t.strip()]
        photo.tags.clear()
        for t_name in raw_tag_names:
            if t_name:
                tag_obj, _created = Tag.objects.get_or_create(owner=request.user, name=t_name)
                photo.tags.add(tag_obj)

    tags_list = [t.name for t in photo.tags.all()]
    return JsonResponse({
        'success': True,
        'id': photo.id,
        'description': photo.description,
        'tags': tags_list,
    })


@login_required
@require_POST
def photo_delete(request, pk):
    photo = get_object_or_404(Photo, id=pk, owner=request.user)
    filename = photo.original_filename
    photo.delete()  # Stored media files deleted via post_delete signal
    return JsonResponse({
        'success': True,
        'message': _("Deleted %(filename)s.") % {'filename': filename}
    })


def _parse_bulk_photo_json(request):
    """Validate application/json object payload and non-empty positive integer image_ids."""
    if request.content_type != 'application/json':
        return None, JsonResponse(
            {'success': False, 'error': _('Content-Type must be application/json.')},
            status=400,
        )

    try:
        payload = json.loads((request.body or b'').decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None, JsonResponse({'success': False, 'error': _('Invalid JSON payload.')}, status=400)

    if not isinstance(payload, dict):
        return None, JsonResponse({'success': False, 'error': _('JSON body must be an object.')}, status=400)

    raw_image_ids = payload.get('image_ids')
    if not isinstance(raw_image_ids, list) or not raw_image_ids:
        return None, JsonResponse(
            {'success': False, 'error': _('image_ids must be a non-empty list of photo IDs.')},
            status=400,
        )

    if any(isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in raw_image_ids):
        return None, JsonResponse(
            {'success': False, 'error': _('All image_ids must be positive integers.')},
            status=400,
        )

    return (payload, list(dict.fromkeys(raw_image_ids))), None


@login_required
@require_POST
def photo_bulk_move(request):
    parsed, error_resp = _parse_bulk_photo_json(request)
    if error_resp is not None:
        return error_resp

    payload, unique_ids = parsed
    dest_folder_id = payload.get('destination_folder_id')
    if isinstance(dest_folder_id, bool) or not isinstance(dest_folder_id, int) or dest_folder_id <= 0:
        return JsonResponse(
            {'success': False, 'error': _('destination_folder_id must be a positive integer.')},
            status=400,
        )

    with transaction.atomic():
        destination_folder = Folder.objects.filter(id=dest_folder_id, owner=request.user).first()
        if destination_folder is None:
            return JsonResponse(
                {'success': False, 'error': _('Destination folder not found.')},
                status=404,
            )

        found_ids = list(
            Photo.objects.filter(id__in=unique_ids, owner=request.user).values_list('id', flat=True)
        )
        if len(found_ids) != len(unique_ids):
            return JsonResponse(
                {'success': False, 'error': _('One or more selected photos were not found.')},
                status=404,
            )

        moved_count = Photo.objects.filter(
            id__in=found_ids,
            owner=request.user,
        ).update(folder=destination_folder, date_modified=timezone.now())

        if moved_count != len(unique_ids):
            raise RuntimeError('Bulk move updated an unexpected number of photos.')

    return JsonResponse({
        'success': True,
        'moved_count': moved_count,
        'moved_ids': unique_ids,
        'destination_folder_id': destination_folder.id,
        'destination_folder_name': destination_folder.name,
        'message': ngettext(
            "Moved %(count)d photo to '%(folder)s'.",
            "Moved %(count)d photos to '%(folder)s'.",
            moved_count,
        ) % {'count': moved_count, 'folder': destination_folder.name},
    })


@login_required
@require_POST
def photo_bulk_delete(request):
    parsed, error_resp = _parse_bulk_photo_json(request)
    if error_resp is not None:
        return error_resp

    _payload, unique_ids = parsed

    with transaction.atomic():
        found_ids = list(
            Photo.objects.filter(id__in=unique_ids, owner=request.user).values_list('id', flat=True)
        )
        if len(found_ids) != len(unique_ids):
            return JsonResponse(
                {'success': False, 'error': _('One or more selected photos were not found.')},
                status=404,
            )

        _total_deleted, deleted_per_model = Photo.objects.filter(id__in=found_ids, owner=request.user).delete()
        deleted_count = deleted_per_model.get(Photo._meta.label, 0)
        if deleted_count != len(unique_ids):
            raise RuntimeError('Bulk delete removed an unexpected number of photos.')

    return JsonResponse({
        'success': True,
        'deleted_count': deleted_count,
        'deleted_ids': unique_ids,
        'message': ngettext(
            "Deleted %(count)d photo.",
            "Deleted %(count)d photos.",
            deleted_count,
        ) % {'count': deleted_count},
    })


@login_required
@require_safe
def photo_download(request, pk):
    photo = get_object_or_404(Photo, id=pk, owner=request.user)
    if not photo.original_file or not photo.original_file.name:
        raise Http404(_("Original file not found."))
    storage = photo.original_file.storage
    if not storage.exists(photo.original_file.name):
        raise Http404(_("Original file not found."))
    file_handle = photo.original_file.open('rb')
    safe_download_name = sanitize_original_filename(photo.original_filename)
    response = FileResponse(file_handle, as_attachment=True, filename=safe_download_name)
    response['X-Content-Type-Options'] = 'nosniff'
    return response


@login_required
@require_safe
def protected_media_serve(request, path):
    """
    Safely serves user media files via Django's configured storage backend
    ensuring strict ownership isolation:
    1. Fast O(1) user partition validation & traversal rejection.
    2. Storage existence check (Azure Blob Storage or local FileSystemStorage).
    3. Database-level ownership verification.
    """
    is_allowed, storage_path = validate_user_media_access(request.user, path)
    if not is_allowed:
        raise Http404(_("Media file not found or permission denied."))

    # Find the photo or user profile picture in database to confirm ownership
    normalized_path = path.replace('\\', '/')
    has_photo = Photo.objects.filter(
        Q(original_file=storage_path) | Q(preview_image=storage_path) | Q(thumbnail=storage_path) |
        Q(original_file=normalized_path) | Q(preview_image=normalized_path) | Q(thumbnail=normalized_path) |
        Q(original_file=path) | Q(preview_image=path) | Q(thumbnail=path),
        owner=request.user
    ).exists()
    has_profile_pic = UserProfile.objects.filter(
        Q(profile_picture=storage_path) | Q(profile_picture=normalized_path) | Q(profile_picture=path),
        user=request.user
    ).exists()

    if not has_photo and not has_profile_pic:
        raise Http404(_("Media file not found or permission denied."))

    content_type, _encoding = mimetypes.guess_type(storage_path)
    file_handle = default_storage.open(storage_path, 'rb')
    if content_type:
        response = FileResponse(file_handle, content_type=content_type)
    else:
        response = FileResponse(file_handle)
    response['X-Content-Type-Options'] = 'nosniff'
    return response
