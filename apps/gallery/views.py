import os
from django.conf import settings
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST, require_GET
from django.http import JsonResponse, HttpResponse, Http404, FileResponse
from django.db.models import Q, Count, F
from django.utils import timezone
from django.contrib import messages
from django.core.paginator import Paginator

from .models import Folder, Photo, Tag
from .forms import PhotoUploadForm, FolderForm, PhotoUpdateForm
from .services.image_processor import process_image_file
from .services.storage_service import validate_user_media_access


@login_required
def index_view(request):
    user = request.user
    folders = Folder.objects.filter(owner=user).annotate(photo_count=Count('photos')).order_by('name')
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

    context = {
        'folders': folders,
        'active_folder': active_folder,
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
        'folder_form': FolderForm(),
    }
    return render(request, 'gallery/index.html', context)


@login_required
@require_POST
def folder_create(request):
    form = FolderForm(request.POST)
    if form.is_valid():
        folder_name = form.cleaned_data['name'].strip()
        if Folder.objects.filter(owner=request.user, name__iexact=folder_name).exists():
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
                return JsonResponse({'success': False, 'error': f"Folder '{folder_name}' already exists."}, status=400)
            messages.error(request, f"Folder '{folder_name}' already exists.")
            return redirect('gallery:index')

        folder = Folder.objects.create(owner=request.user, name=folder_name)
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
            return JsonResponse({'success': True, 'id': folder.id, 'name': folder.name})
        messages.success(request, f"Folder '{folder.name}' created.")
        return redirect(f"{redirect('gallery:index').url}?folder={folder.id}")

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
        return JsonResponse({'success': False, 'error': 'Invalid folder name.'}, status=400)
    messages.error(request, 'Please provide a valid folder name.')
    return redirect('gallery:index')


@login_required
@require_POST
def folder_delete(request, pk):
    folder = get_object_or_404(Folder, id=pk, owner=request.user)
    folder_name = folder.name
    # Delete folder (photos and their files are deleted via CASCADE & signal)
    folder.delete()
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.content_type == 'application/json':
        return JsonResponse({'success': True, 'message': f"Folder '{folder_name}' deleted."})
    messages.success(request, f"Folder '{folder_name}' deleted.")
    return redirect('gallery:index')


@login_required
@require_POST
def photo_upload(request):
    user = request.user
    files = request.FILES.getlist('files')
    folder_id = request.POST.get('folder', '').strip()

    folder = None
    if folder_id and folder_id != 'all' and folder_id.isdigit():
        folder = get_object_or_404(Folder, id=int(folder_id), owner=user)
    elif folder_id == 'all' or not folder_id:
        # If user has at least one folder, default to it, or create default 'Default' folder
        default_folder, _ = Folder.objects.get_or_create(owner=user, name='Default')
        folder = default_folder

    if not files:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'multipart/form-data' in request.content_type:
            return JsonResponse({'success': False, 'error': 'No files provided for upload.'}, status=400)
        messages.error(request, 'No files provided for upload.')
        return redirect('gallery:index')

    uploaded_count = 0
    errors = []

    for f in files:
        try:
            processed = process_image_file(f, f.name)
            photo = Photo.objects.create(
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

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or request.is_ajax if hasattr(request, 'is_ajax') else False:
        return JsonResponse({
            'success': uploaded_count > 0,
            'uploaded_count': uploaded_count,
            'errors': errors,
            'folder_id': folder.id if folder else 'all',
        })

    if uploaded_count > 0:
        messages.success(request, f"Successfully uploaded {uploaded_count} image(s).")
    if errors:
        for err in errors:
            messages.warning(request, err)

    dest_url = f"{redirect('gallery:index').url}?folder={folder.id}" if folder else redirect('gallery:index').url
    return redirect(dest_url)


@login_required
@require_GET
def photo_detail_json(request, pk):
    photo = get_object_or_404(Photo.objects.select_related('folder').prefetch_related('tags'), id=pk, owner=request.user)
    tags_list = [t.name for t in photo.tags.all()]

    data = {
        'id': photo.id,
        'original_filename': photo.original_filename,
        'preview_url': photo.preview_image.url if photo.preview_image else photo.original_file.url,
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


@login_required
def photo_download(request, pk):
    photo = get_object_or_404(Photo, id=pk, owner=request.user)
    if not photo.original_file or not os.path.isfile(photo.original_file.path):
        raise Http404("Original file not found on disk.")
    response = FileResponse(open(photo.original_file.path, 'rb'), as_attachment=True, filename=photo.original_filename)
    return response


@login_required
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

    # Find the photo in database to confirm ownership
    normalized_path = path.replace('\\', '/')
    photo = Photo.objects.filter(
        Q(original_file=normalized_path) | Q(preview_image=normalized_path) | Q(thumbnail=normalized_path) |
        Q(original_file=path) | Q(preview_image=path) | Q(thumbnail=path),
        owner=request.user
    ).first()

    if not photo and not request.user.is_staff:
        # Deny access to other users' media
        raise Http404("Media file not found or permission denied.")

    return FileResponse(open(full_path, 'rb'))
