import os
import uuid
from django.core.files.storage import default_storage
from django.utils import timezone


def generate_user_media_path(instance, filename, subfolder, target_ext=None):
    """
    Generates a secure, user-partitioned UUID file path:
    users/<user_id>/<subfolder>/YYYY/MM/<uuid_hex><ext>
    """
    user_id = instance.owner_id or (instance.owner.id if hasattr(instance, 'owner') and instance.owner else 'unknown')

    if target_ext:
        ext = target_ext.lower()
        if not ext.startswith('.'):
            ext = f".{ext}"
    else:
        ext = os.path.splitext(filename)[1].lower()

    unique_token = uuid.uuid4().hex
    # Use photo date_created if present, otherwise current timestamp
    dt = getattr(instance, 'date_created', None) or timezone.now()
    year_month = dt.strftime('%Y/%m')

    return f"users/{user_id}/{subfolder}/{year_month}/{unique_token}{ext}"


def upload_original_to(instance, filename):
    """Path callable for Photo.original_file."""
    return generate_user_media_path(instance, filename, 'originals')


def upload_preview_to(instance, filename):
    """Path callable for Photo.preview_image (always normalized to JPEG)."""
    return generate_user_media_path(instance, filename, 'previews', target_ext='.jpg')


def upload_thumbnail_to(instance, filename):
    """Path callable for Photo.thumbnail (always normalized to JPEG)."""
    return generate_user_media_path(instance, filename, 'thumbnails', target_ext='.jpg')


def upload_profile_picture_to(instance, filename):
    """Path callable for UserProfile.profile_picture under user-partitioned storage."""
    user_id = instance.user_id or (instance.user.id if hasattr(instance, 'user') and instance.user else 'unknown')
    ext = os.path.splitext(filename)[1].lower() or '.jpg'
    unique_token = uuid.uuid4().hex
    year_month = timezone.now().strftime('%Y/%m')
    return f"users/{user_id}/profile/{year_month}/{unique_token}{ext}"


def validate_user_media_access(user, path):
    """
    Strict security validation for user media requests (storage-backend agnostic):
    1. Rejects null bytes, drive prefixes, and path traversal patterns ('..').
    2. Fast O(1) user partition validation: if path begins with 'users/<user_id>/',
       guarantees the requesting user matches that user_id before querying storage or DB.
    3. Verifies blob/file existence via Django's configured default_storage
       (works identically with Azure Blob Storage and local FileSystemStorage).

    Returns (is_allowed: bool, storage_path: str or None).
    """
    if not path or '\x00' in path or '..' in path:
        return False, None

    clean_path = path.strip('/\\').replace('\\', '/')
    if not clean_path or (len(clean_path) >= 2 and clean_path[1] == ':'):
        return False, None

    parts = [p for p in clean_path.split('/') if p]
    if not parts or any(p in ('.', '..') for p in parts):
        return False, None

    # Fast O(1) partition check
    if len(parts) >= 2 and parts[0] == 'users':
        partition_user_id = parts[1]
        if str(user.id) != partition_user_id:
            return False, None

    normalized_key = '/'.join(parts)
    try:
        if not default_storage.exists(normalized_key):
            return False, None
    except Exception:
        return False, None

    return True, normalized_key
