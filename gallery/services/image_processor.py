import io
import os
import tempfile
from datetime import datetime
from PIL import Image, ImageOps, ExifTags
from django.core.files.base import ContentFile
from django.utils import timezone
import rawpy
import numpy as np

ALLOWED_EXTENSIONS_MAP = {
    '.jpg': 'JPEG',
    '.jpeg': 'JPEG',
    '.png': 'PNG',
    '.gif': 'GIF',
    '.cr2': 'RAW',
    '.nef': 'RAW',
    '.arw': 'RAW',
    '.dng': 'RAW',
    '.orf': 'RAW',
    '.rw2': 'RAW',
    '.raf': 'RAW',
}

def parse_exif_datetime(dt_str):
    """Parse standard EXIF date time strings (YYYY:MM:DD HH:MM:SS) into aware datetime."""
    if not dt_str or not isinstance(dt_str, str):
        return None
    # Strip null bytes and extra spaces
    cleaned = dt_str.strip().replace('\x00', '')
    formats = [
        '%Y:%m:%d %H:%M:%S',
        '%Y-%m-%d %H:%M:%S',
        '%Y/%m/%d %H:%M:%S',
        '%Y:%m:%d %H:%M',
        '%Y-%m-%d %H:%M',
    ]
    for fmt in formats:
        try:
            naive_dt = datetime.strptime(cleaned[:19], fmt)
            if timezone.is_naive(naive_dt):
                return timezone.make_aware(naive_dt, timezone.get_current_timezone())
            return naive_dt
        except (ValueError, TypeError):
            continue
    return None


def extract_exif_date_from_pil(img):
    """Extract EXIF datetime from a PIL Image."""
    try:
        exif = img.getexif()
        if not exif:
            return None
        # Tags: 36867 = DateTimeOriginal, 36868 = DateTimeDigitized, 306 = DateTime
        for tag_id in [36867, 36868, 306]:
            val = exif.get(tag_id)
            if val:
                parsed = parse_exif_datetime(str(val))
                if parsed:
                    return parsed
        # Check Exif IFD
        try:
            exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
            if exif_ifd:
                for tag_id in [36867, 36868]:
                    val = exif_ifd.get(tag_id)
                    if val:
                        parsed = parse_exif_datetime(str(val))
                        if parsed:
                            return parsed
        except Exception:
            pass
    except Exception:
        pass
    return None


def prepare_rgb_image(pil_img):
    """Ensure image is in RGB mode with transparency safely composited onto dark neutral canvas."""
    if pil_img.mode in ('RGBA', 'LA') or (pil_img.mode == 'P' and 'transparency' in pil_img.info):
        alpha_img = pil_img.convert('RGBA')
        # Create dark background #1f1f1f
        background = Image.new('RGB', alpha_img.size, (31, 31, 31))
        background.paste(alpha_img, mask=alpha_img.split()[3])
        return background
    elif pil_img.mode != 'RGB':
        return pil_img.convert('RGB')
    return pil_img


def process_image_file(uploaded_file, filename):
    """
    Validates, extracts metadata, and generates web preview and thumbnail.
    
    Returns a dict with:
        - file_format ('JPEG', 'PNG', 'RAW', 'GIF')
        - file_size (int)
        - width (int)
        - height (int)
        - metadata_date (datetime or None)
        - date_created (datetime)
        - preview_content (ContentFile)
        - thumb_content (ContentFile)
    """
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS_MAP:
        raise ValueError(f"Unsupported file format '{ext}'. Allowed formats: JPEG, PNG, GIF, RAW (.cr2, .nef, .arw, .dng, .orf, .rw2, .raf)")

    file_format = ALLOWED_EXTENSIONS_MAP[ext]
    uploaded_file.seek(0)
    raw_bytes = uploaded_file.read()
    file_size = len(raw_bytes)
    uploaded_file.seek(0)

    metadata_date = None
    width = 0
    height = 0

    if file_format == 'RAW':
        # Process RAW image via rawpy
        try:
            with rawpy.imread(io.BytesIO(raw_bytes)) as raw:
                # Postprocess RAW to RGB numpy array
                rgb_array = raw.postprocess(use_camera_wb=True, half_size=False)
                base_image = Image.fromarray(rgb_array)
                width, height = base_image.size
        except Exception as e:
            # Fallback attempt writing to temporary file
            try:
                with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
                    tf.write(raw_bytes)
                    tf_path = tf.name
                with rawpy.imread(tf_path) as raw:
                    rgb_array = raw.postprocess(use_camera_wb=True, half_size=False)
                    base_image = Image.fromarray(rgb_array)
                    width, height = base_image.size
                os.remove(tf_path)
            except Exception as e2:
                raise ValueError(f"Failed to decode RAW file '{filename}': {str(e2)}")

        # Try extracting EXIF metadata date using exifread
        try:
            import exifread
            tags = exifread.process_file(io.BytesIO(raw_bytes), stop_tag='DateTimeOriginal', details=False)
            dt_tag = tags.get('EXIF DateTimeOriginal') or tags.get('Image DateTime')
            if dt_tag:
                metadata_date = parse_exif_datetime(str(dt_tag))
        except Exception:
            pass

    else:
        # Standard bitmap format (JPEG, PNG, GIF)
        try:
            base_image = Image.open(io.BytesIO(raw_bytes))
            base_image.verify()  # verify integrity
        except Exception as e:
            raise ValueError(f"Corrupt or invalid image file '{filename}': {str(e)}")

        # Re-open for processing as verify() damages image state
        base_image = Image.open(io.BytesIO(raw_bytes))
        metadata_date = extract_exif_date_from_pil(base_image)

        # Apply EXIF rotation transpose
        try:
            base_image = ImageOps.exif_transpose(base_image)
        except Exception:
            pass

        width, height = base_image.size
        base_image = prepare_rgb_image(base_image)

    # Fallback for date_created
    date_created = metadata_date or timezone.now()

    # Generate Web Preview (Max 1920x1920)
    preview_img = base_image.copy()
    preview_img.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
    preview_io = io.BytesIO()
    preview_img.save(preview_io, format='JPEG', quality=88, optimize=True)
    preview_content = ContentFile(preview_io.getvalue(), name=f"{os.path.splitext(filename)[0]}_preview.jpg")

    # Generate Thumbnail (Max 400x400)
    thumb_img = base_image.copy()
    thumb_img.thumbnail((400, 400), Image.Resampling.LANCZOS)
    thumb_io = io.BytesIO()
    thumb_img.save(thumb_io, format='JPEG', quality=82, optimize=True)
    thumb_content = ContentFile(thumb_io.getvalue(), name=f"{os.path.splitext(filename)[0]}_thumb.jpg")

    return {
        'file_format': file_format,
        'file_size': file_size,
        'width': width,
        'height': height,
        'metadata_date': metadata_date,
        'date_created': date_created,
        'preview_content': preview_content,
        'thumb_content': thumb_content,
    }
