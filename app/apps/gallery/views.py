import json
import os
from urllib.parse import urlsplit
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST, require_GET, require_safe
from django.http import JsonResponse, HttpResponse, Http404, FileResponse
from django.db import transaction
from django.db.models import Q, Count, F
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.contrib import messages
from django.core.paginator import Paginator

from .models import Folder, Photo, Tag
from accounts.models import UserProfile
from .forms import PhotoUploadForm, FolderForm, PhotoUpdateForm
from .services.folder_tree import build_folder_tree
from .services.image_processor import process_image_file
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
        if 'already exists' in raw_err or 'filesystem path' in raw_err:
            return raw_err
        return 'Please provide a valid folder name.'
    for field_errors in form.errors.values():
        if field_errors:
            return field_errors[0]
    return 'Please provide a valid folder name.'


@login_required
def index_view(request):
    user = request.user
    total_photos_count = Photo.objects.filter(owner=user).count()

    folder_id = request.GET.get('folder', '').strip()
    active_folder = None
    all_media_mode = False

    if folder_id == 'all':
        all_media_mode = True
        photos_qs = Photo.objects.filter(owner=user)
    elif folder_id.isdigit():
        active_folder = get_object_or_404(Folder, id=int(folder_id), owner=user)
        photos_qs = Photo.objects.filter(owner=user, folder=active_folder)
    else:
        # If no folder parameter, check if user has folders
        # If no folder selected and not all, default to showing empty state or first folder
        photos_qs = Photo.objects.none()

    expanded_ids = set()
    raw_expand = request.GET.get('expand', '').strip()
    if raw_expand:
        for part in raw_expand.split(','):
            part = part.strip()
            if part.isdigit():
                expanded_ids.add(int(part))

    tree_data = build_folder_tree(user, active_folder=active_folder, expanded_ids=expanded_ids)
    active_folder_ancestors = active_folder.get_ancestors() if active_folder else []
    folders = Folder.objects.filter(owner=user).annotate(photo_count=Count('photos')).order_by('name')[:tree_data['limit']]

    # Search query
    q = request.GET.get('q', '').strip()
    if q and (all_media_mode or active_folder):
        photos_qs = photos_qs.filter(
            Q(original_filename__icontains=q) |
            Q(description__icontains=q) |
            Q(tags__name__icontains=q)
        ).distinct()

    # Filter: Tag
    tag_filter = request.GET.get('tag', '').strip()
    if tag_filter:
        photos_qs = photos_qs.filter(tags__name=tag_filter.lower())

    # Tab counts (total and favourites within the active folder / search scope)
    tab_all_count = photos_qs.count()
    tab_fav_count = photos_qs.filter(is_favourite=True).count()

    # Filter: Favourite
    favourite_filter = request.GET.get('favourite', '').strip()
    if favourite_filter in ['1', 'true', 'True']:
        photos_qs = photos_qs.filter(is_favourite=True)

    # Sorting
    sort_by = request.GET.get('sort', 'date_created').lower()
    direction = request.GET.get('direction', 'desc').lower()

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
            photos_qs = photos_qs.order_by(F('metadata_date').asc(nulls_last=True), 'original_filename')
        else:
            photos_qs = photos_qs.order_by(db_sort_field)
    else:
        if db_sort_field == 'metadata_date':
            photos_qs = photos_qs.order_by(F('metadata_date').desc(nulls_last=True), '-date_added')
        else:
            photos_qs = photos_qs.order_by(f"-{db_sort_field}")

    # Prefetch tags
    photos = photos_qs.select_related('folder').prefetch_related('tags')

    if all_media_mode:
        child_folders = []
    elif active_folder is not None:
        child_folders = tree_data['active_children']
    else:
        child_folders = tree_data['root_folders']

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
        'photos': photos,
        'photos_count': photos.count(),
        'total_photos_count': total_photos_count,
        'q': q,
        'tab_all_count': tab_all_count,
        'tab_fav_count': tab_fav_count,
        'favourite_filter': favourite_filter,
        'tag_filter': tag_filter,
        'sort_by': sort_by,
        'direction': direction,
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
        folder = form.save(commit=False)
        folder.owner = request.user
        folder.save()
        if _is_ajax_or_json(request):
            return JsonResponse({
                'success': True,
                'id': folder.id,
                'name': folder.name,
                'parent_id': folder.parent_id,
            })
        messages.success(request, f"Folder '{folder.name}' created.")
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
    payload = {
        'name': '' if raw_name is None else raw_name,
        'parent': raw_data['parent'] if 'parent' in raw_data else (folder.parent_id or ''),
    }
    form = FolderForm(payload, instance=folder, user=request.user)
    if form.is_valid():
        updated = form.save()
        if _is_ajax_or_json(request):
            return JsonResponse({
                'success': True,
                'id': updated.id,
                'name': updated.name,
                'parent_id': updated.parent_id,
            })
        messages.success(request, f"Folder '{updated.name}' updated.")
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
        error_msg = (
            f"Folder '{folder.name}' is not empty "
            f"({child_count} subfolder(s), {photo_count} photo(s)). "
            "Confirm recursive deletion to delete it and all its contents."
        )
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
    if _is_ajax_or_json(request):
        return JsonResponse({
            'success': True,
            'deleted_folders': deleted_count,
            'parent_id': parent_id,
            'message': f"Folder '{folder_name}' deleted.",
        })
    messages.success(request, f"Folder '{folder_name}' deleted.")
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
        error_msg = 'No files provided for upload.'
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
        default_folder, _ = Folder.objects.get_or_create(owner=user, parent=None, name='Default')
        folder = default_folder

    files = form.cleaned_data['files']
    uploaded_count = 0
    errors = []

    for f in files:
        try:
            processed = process_image_file(f, f.name)
            Photo.objects.create(
                owner=user,
                folder=folder,
                original_file=f,
                preview_image=processed['preview_content'],
                thumbnail=processed['thumb_content'],
                original_filename=f.name,
                file_format=processed['file_format'],
                file_size=processed['file_size'],
                width=processed['width'],
                height=processed['height'],
                metadata_date=processed['metadata_date'],
                date_created=processed['date_created'],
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
        messages.success(request, f"Successfully uploaded {uploaded_count} image(s).")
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
        'date_created': photo.date_created.strftime('%Y-%m-%d %H:%M:%S') if photo.date_created else 'Unknown',
        'date_modified': photo.date_modified.strftime('%Y-%m-%d %H:%M:%S'),
        'metadata_date': photo.metadata_date.strftime('%Y-%m-%d %H:%M:%S') if photo.metadata_date else 'None',
        'folder_name': photo.folder.name if photo.folder else 'Uncategorized',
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
        raw_tag_names = [t.strip().lower() for t in tags_str.split(',') if t.strip()]
        photo.tags.clear()
        for t_name in raw_tag_names:
            tag_obj, _ = Tag.objects.get_or_create(owner=request.user, name=t_name)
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
    photo.delete()  # Files on disk deleted via signal
    return JsonResponse({
        'success': True,
        'message': f"Deleted {filename}."
    })


def _parse_bulk_photo_json(request):
    """Validate application/json object payload and non-empty positive integer image_ids."""
    if request.content_type != 'application/json':
        return None, JsonResponse(
            {'success': False, 'error': 'Content-Type must be application/json.'},
            status=400,
        )

    try:
        payload = json.loads((request.body or b'').decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        return None, JsonResponse({'success': False, 'error': 'Invalid JSON payload.'}, status=400)

    if not isinstance(payload, dict):
        return None, JsonResponse({'success': False, 'error': 'JSON body must be an object.'}, status=400)

    raw_image_ids = payload.get('image_ids')
    if not isinstance(raw_image_ids, list) or not raw_image_ids:
        return None, JsonResponse(
            {'success': False, 'error': 'image_ids must be a non-empty list of photo IDs.'},
            status=400,
        )

    if any(isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in raw_image_ids):
        return None, JsonResponse(
            {'success': False, 'error': 'All image_ids must be positive integers.'},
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
            {'success': False, 'error': 'destination_folder_id must be a positive integer.'},
            status=400,
        )

    with transaction.atomic():
        destination_folder = Folder.objects.filter(id=dest_folder_id, owner=request.user).first()
        if destination_folder is None:
            return JsonResponse(
                {'success': False, 'error': 'Destination folder not found.'},
                status=404,
            )

        found_ids = list(
            Photo.objects.filter(id__in=unique_ids, owner=request.user).values_list('id', flat=True)
        )
        if len(found_ids) != len(unique_ids):
            return JsonResponse(
                {'success': False, 'error': 'One or more selected photos were not found.'},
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
        'message': f"Moved {moved_count} photo(s) to '{destination_folder.name}'.",
    })


@login_required
@require_POST
def photo_bulk_delete(request):
    parsed, error_resp = _parse_bulk_photo_json(request)
    if error_resp is not None:
        return error_resp

    _, unique_ids = parsed

    with transaction.atomic():
        found_ids = list(
            Photo.objects.filter(id__in=unique_ids, owner=request.user).values_list('id', flat=True)
        )
        if len(found_ids) != len(unique_ids):
            return JsonResponse(
                {'success': False, 'error': 'One or more selected photos were not found.'},
                status=404,
            )

        _, deleted_per_model = Photo.objects.filter(id__in=found_ids, owner=request.user).delete()
        deleted_count = deleted_per_model.get(Photo._meta.label, 0)
        if deleted_count != len(unique_ids):
            raise RuntimeError('Bulk delete removed an unexpected number of photos.')

    return JsonResponse({
        'success': True,
        'deleted_count': deleted_count,
        'deleted_ids': unique_ids,
        'message': f"Deleted {deleted_count} photo(s).",
    })


@login_required
@require_safe
def photo_download(request, pk):
    photo = get_object_or_404(Photo, id=pk, owner=request.user)
    if not photo.original_file or not os.path.isfile(photo.original_file.path):
        raise Http404("Original file not found on disk.")
    response = FileResponse(open(photo.original_file.path, 'rb'), as_attachment=True, filename=photo.original_filename)
    return response


@login_required
@require_safe
def protected_media_serve(request, path):
    """
    Safely serves user media files ensuring strict ownership isolation:
    1. Fast O(1) user partition validation.
    2. Path traversal security checks.
    3. Database-level ownership verification.
    """
    is_allowed, full_path = validate_user_media_access(request.user, path)
    if not is_allowed:
        raise Http404("Media file not found or permission denied.")

    # Find the photo or user profile picture in database to confirm ownership
    normalized_path = path.replace('\\', '/')
    has_photo = Photo.objects.filter(
        Q(original_file=normalized_path) | Q(preview_image=normalized_path) | Q(thumbnail=normalized_path) |
        Q(original_file=path) | Q(preview_image=path) | Q(thumbnail=path),
        owner=request.user
    ).exists()
    has_profile_pic = UserProfile.objects.filter(
        Q(profile_picture=normalized_path) | Q(profile_picture=path),
        user=request.user
    ).exists()

    if not has_photo and not has_profile_pic and not request.user.is_staff:
        # Deny access to other users' media
        raise Http404("Media file not found or permission denied.")

    return FileResponse(open(full_path, 'rb'))
