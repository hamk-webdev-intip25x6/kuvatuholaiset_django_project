import io
import math
import os
import tempfile
from datetime import datetime
from PIL import Image, ImageOps, ExifTags, ImageSequence
from django.core.files.base import ContentFile
from django.utils import timezone
from django.utils.translation import gettext as _
import rawpy
import numpy as np

MAX_GIF_BYTES = 25 * 1024 * 1024  # 25 MB
MAX_GIF_DIMENSION = 4096
MAX_GIF_FRAMES = 500
MAX_GIF_TOTAL_PIXELS = 150_000_000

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

# Camera JPEGs with embedded MPF/APP2 preview frames are decoded by Pillow as 'MPO' (MpoImageFile).
EXPECTED_PIL_FORMATS = {
    'JPEG': {'JPEG', 'MPO'},
    'PNG': {'PNG'},
}

_BIDI_AND_FORMAT_CHARS = frozenset({
    '\u200e', '\u200f',
    '\u202a', '\u202b', '\u202c', '\u202d', '\u202e',
    '\u2066', '\u2067', '\u2068', '\u2069',
})


def _strip_control_and_bidi_chars(text):
    """Remove ASCII control characters and Unicode bidirectional override characters."""
    return ''.join(
        ch for ch in text
        if ord(ch) >= 32 and ord(ch) != 127 and ch not in _BIDI_AND_FORMAT_CHARS
    )


def sanitize_original_filename(filename, fallback='image', max_length=255):
    """Strip directory traversal, control/CRLF characters, and enforce max_length."""
    if not isinstance(filename, str):
        return fallback
    base = os.path.basename(filename.replace('\\', '/'))
    cleaned = ' '.join(_strip_control_and_bidi_chars(base).split())
    if not cleaned or cleaned in ('.', '..'):
        return fallback
    if len(cleaned) <= max_length:
        return cleaned
    stem, ext = os.path.splitext(cleaned)
    ext = ext[:32]
    max_stem = max(1, max_length - len(ext))
    return f"{stem[:max_stem]}{ext}"[:max_length]


def parse_exif_datetime(dt_str):
    """Parse standard EXIF date time strings (YYYY:MM:DD HH:MM:SS) into aware datetime."""
    if isinstance(dt_str, bytes):
        dt_str = dt_str[:64].decode('utf-8', errors='ignore')
    if not dt_str or not isinstance(dt_str, str):
        return None
    # Strip null/control bytes and extra spaces
    cleaned = _strip_control_and_bidi_chars(dt_str[:64]).strip()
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


def _empty_camera_metadata():
    return {
        'camera_make': '',
        'camera_model': '',
        'lens_make': '',
        'lens_model': '',
        'focal_length': '',
        'aperture': '',
        'exposure_time': '',
        'iso_speed': '',
        'metadata_date': None,
    }


def _clean_exif_text(val, max_length=120):
    """Normalize a text EXIF value, rejecting unexpected types and control/BiDi chars."""
    if val is None or isinstance(val, bool):
        return ''
    if isinstance(val, bytes):
        text = val[:4096].decode('utf-8', errors='ignore')
    elif isinstance(val, str):
        text = val[:4096]
    else:
        return ''
    cleaned = ' '.join(_strip_control_and_bidi_chars(text).split())
    return cleaned[:max_length] if cleaned else ''


def _parse_exif_float(val):
    """Convert an EXIF numeric or rational value to a finite float, or return None."""
    if val is None or isinstance(val, bool):
        return None
    try:
        if isinstance(val, (int, float)):
            num = float(val)
        elif hasattr(val, 'numerator') and hasattr(val, 'denominator'):
            if val.denominator == 0:
                return None
            num = float(val)
        elif isinstance(val, (tuple, list)) and len(val) == 2:
            if isinstance(val[0], bool) or isinstance(val[1], bool):
                return None
            denom = float(val[1])
            if denom == 0:
                return None
            num = float(val[0]) / denom
        elif isinstance(val, str):
            cleaned = val.replace('\x00', '').strip()
            if not cleaned:
                return None
            if '/' in cleaned:
                parts = cleaned.split('/')
                if len(parts) != 2:
                    return None
                denom = float(parts[1].strip())
                if denom == 0:
                    return None
                num = float(parts[0].strip()) / denom
            else:
                num = float(cleaned)
        else:
            return None
    except (ValueError, TypeError, ZeroDivisionError, OverflowError):
        return None
    return num if math.isfinite(num) else None


def _format_decimal(value, decimals=2):
    rounded = round(value, decimals)
    formatted = f"{rounded:.{decimals}f}".rstrip('0').rstrip('.')
    return formatted


def _format_aperture(val):
    f_num = _parse_exif_float(val)
    if f_num is None or f_num <= 0 or f_num > 1000:
        return ''
    return f"f/{_format_decimal(f_num, decimals=2)}"


def _format_exposure_time(val):
    secs = _parse_exif_float(val)
    if secs is None or secs <= 0 or secs > 100000:
        return ''
    if secs >= 1.0:
        return f"{_format_decimal(secs, decimals=2)} s"
    denom = round(1.0 / secs)
    if denom >= 1 and abs(secs - (1.0 / denom)) / secs <= 0.02:
        return f"1/{denom} s"
    return f"{_format_decimal(secs, decimals=2)} s"


def _format_focal_length(val):
    mm = _parse_exif_float(val)
    if mm is None or mm <= 0 or mm > 100000:
        return ''
    return f"{_format_decimal(mm, decimals=1)} mm"


def _format_iso_speed(val):
    if isinstance(val, (tuple, list)):
        val = val[0] if val else None
    iso_num = _parse_exif_float(val)
    if iso_num is None or iso_num <= 0 or iso_num > 10_000_000:
        return ''
    return f"ISO {int(round(iso_num))}"


def extract_exif_metadata_from_pil(img):
    """Safely extract normalized camera EXIF metadata (excluding GPS) from a PIL Image."""
    meta = _empty_camera_metadata()
    try:
        exif = img.getexif()
    except Exception:
        return meta

    if not exif:
        return meta

    exif_ifd = None
    try:
        exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
    except Exception:
        exif_ifd = None

    def get_ifd0_first(*tag_ids):
        for tag_id in tag_ids:
            for source in (exif, exif_ifd):
                if source:
                    try:
                        val = source.get(tag_id)
                    except Exception:
                        val = None
                    if val is not None:
                        return val
        return None

    def get_exif_first(*tag_ids):
        for tag_id in tag_ids:
            for source in (exif_ifd, exif):
                if source:
                    try:
                        val = source.get(tag_id)
                    except Exception:
                        val = None
                    if val is not None:
                        return val
        return None

    # Text fields (Make, Model, LensMake, LensModel)
    for key, getter, tag_id in (
        ('camera_make', get_ifd0_first, 271),
        ('camera_model', get_ifd0_first, 272),
        ('lens_make', get_exif_first, 42035),
        ('lens_model', get_exif_first, 42036),
    ):
        try:
            meta[key] = _clean_exif_text(getter(tag_id), max_length=120)
        except Exception:
            meta[key] = ''

    # Optical / exposure fields
    try:
        meta['focal_length'] = _format_focal_length(get_exif_first(37386))
    except Exception:
        meta['focal_length'] = ''

    try:
        meta['aperture'] = _format_aperture(get_exif_first(33437))
        if not meta['aperture']:
            apex_ap = _parse_exif_float(get_exif_first(37378))
            if apex_ap is not None and 0 <= apex_ap <= 20:
                meta['aperture'] = _format_aperture(2 ** (apex_ap / 2.0))
    except Exception:
        meta['aperture'] = ''

    try:
        meta['exposure_time'] = _format_exposure_time(get_exif_first(33434))
    except Exception:
        meta['exposure_time'] = ''

    try:
        meta['iso_speed'] = _format_iso_speed(get_exif_first(34855, 34867, 34866))
    except Exception:
        meta['iso_speed'] = ''

    # Capture timestamp (DateTimeOriginal > DateTimeDigitized > DateTime)
    for getter, tag_id in (
        (get_exif_first, 36867),
        (get_exif_first, 36868),
        (get_ifd0_first, 306),
    ):
        try:
            raw_dt = getter(tag_id)
            if isinstance(raw_dt, bytes):
                raw_dt = raw_dt.decode('utf-8', errors='ignore')
            if raw_dt:
                parsed = parse_exif_datetime(str(raw_dt))
                if parsed:
                    meta['metadata_date'] = parsed
                    break
        except Exception:
            continue

    return meta


def extract_exif_date_from_pil(img):
    """Extract EXIF datetime from a PIL Image."""
    return extract_exif_metadata_from_pil(img)['metadata_date']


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
        raise ValueError(
            _("Unsupported file format '%(ext)s'. Allowed formats: JPEG, PNG, GIF, RAW (.cr2, .nef, .arw, .dng, .orf, .rw2, .raf)")
            % {'ext': ext}
        )

    file_format = ALLOWED_EXTENSIONS_MAP[ext]
    uploaded_file.seek(0)
    raw_bytes = uploaded_file.read()
    file_size = len(raw_bytes)
    uploaded_file.seek(0)

    camera_meta = _empty_camera_metadata()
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
            # Fallback attempt writing to ephemeral OS scratch file for rawpy formats requiring a path
            tf_path = None
            try:
                with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf:
                    tf.write(raw_bytes)
                    tf_path = tf.name
                with rawpy.imread(tf_path) as raw:
                    rgb_array = raw.postprocess(use_camera_wb=True, half_size=False)
                    base_image = Image.fromarray(rgb_array)
                    width, height = base_image.size
            except Exception as e2:
                raise ValueError(_("Failed to decode RAW file '%(filename)s': %(error)s") % {'filename': filename, 'error': str(e2)})
            finally:
                if tf_path and os.path.exists(tf_path):
                    try:
                        os.remove(tf_path)
                    except OSError:
                        pass

        # Try extracting EXIF metadata via Pillow for TIFF-compatible RAWs (e.g. DNG)
        try:
            with Image.open(io.BytesIO(raw_bytes)) as raw_pil:
                camera_meta = extract_exif_metadata_from_pil(raw_pil)
        except Exception:
            pass

        # Fallback: extract EXIF metadata date using exifread if Pillow could not read it
        if camera_meta['metadata_date'] is None:
            try:
                import exifread
                tags = exifread.process_file(io.BytesIO(raw_bytes), stop_tag='DateTimeOriginal', details=False)
                dt_tag = tags.get('EXIF DateTimeOriginal') or tags.get('Image DateTime')
                if dt_tag:
                    camera_meta['metadata_date'] = parse_exif_datetime(str(dt_tag))
            except Exception:
                pass

    elif file_format == 'GIF':
        if file_size == 0:
            raise ValueError(_("Empty GIF file '%(filename)s'.") % {'filename': filename})
        if file_size > MAX_GIF_BYTES:
            raise ValueError(
                _("GIF file '%(filename)s' exceeds the maximum allowed size (%(max_mb)d MB).")
                % {'filename': filename, 'max_mb': MAX_GIF_BYTES // (1024 * 1024)}
            )

        try:
            verify_img = Image.open(io.BytesIO(raw_bytes))
            detected_format = (verify_img.format or '').upper()
            verify_img.verify()
        except Exception as e:
            raise ValueError(_("Corrupt or invalid GIF file '%(filename)s': %(error)s") % {'filename': filename, 'error': str(e)})

        if detected_format != 'GIF':
            raise ValueError(
                _("Invalid GIF content in '%(filename)s': detected format '%(detected)s'.")
                % {'filename': filename, 'detected': detected_format or _('unknown')}
            )

        try:
            gif_img = Image.open(io.BytesIO(raw_bytes))
            width, height = gif_img.size
            if width <= 0 or height <= 0 or width > MAX_GIF_DIMENSION or height > MAX_GIF_DIMENSION:
                raise ValueError(
                    _("GIF dimensions (%(width)dx%(height)d) exceed the maximum allowed %(max_dim)dx%(max_dim)d.")
                    % {'width': width, 'height': height, 'max_dim': MAX_GIF_DIMENSION}
                )

            frame_count = 0
            for frame in ImageSequence.Iterator(gif_img):
                frame_count += 1
                if frame_count > MAX_GIF_FRAMES:
                    raise ValueError(
                        _("GIF '%(filename)s' exceeds the maximum allowed frame count (%(max_frames)d).")
                        % {'filename': filename, 'max_frames': MAX_GIF_FRAMES}
                    )
                if width * height * frame_count > MAX_GIF_TOTAL_PIXELS:
                    raise ValueError(_("GIF '%(filename)s' exceeds the maximum total decoded pixel budget.") % {'filename': filename})
                frame.load()

            if frame_count < 1:
                raise ValueError(_("GIF '%(filename)s' contains no decodable frames.") % {'filename': filename})

            gif_img.seek(0)
            base_image = prepare_rgb_image(gif_img.copy())
        except ValueError:
            raise
        except Exception as e:
            raise ValueError(_("Corrupt or malformed GIF frames in '%(filename)s': %(error)s") % {'filename': filename, 'error': str(e)})

    else:
        # Standard static bitmap format (JPEG, PNG)
        try:
            verify_img = Image.open(io.BytesIO(raw_bytes))
            detected_format = (verify_img.format or '').upper()
            verify_img.verify()  # verify integrity
        except Exception as e:
            raise ValueError(_("Corrupt or invalid image file '%(filename)s': %(error)s") % {'filename': filename, 'error': str(e)})

        expected_formats = EXPECTED_PIL_FORMATS.get(file_format, {file_format})
        if detected_format not in expected_formats:
            raise ValueError(_("Invalid %(format)s content in '%(filename)s'.") % {'format': file_format, 'filename': filename})

        # Re-open for processing as verify() damages image state
        base_image = Image.open(io.BytesIO(raw_bytes))
        try:
            camera_meta = extract_exif_metadata_from_pil(base_image)
        except Exception:
            camera_meta = _empty_camera_metadata()

        # Apply EXIF rotation transpose
        try:
            base_image = ImageOps.exif_transpose(base_image)
        except Exception:
            pass

        width, height = base_image.size
        base_image = prepare_rgb_image(base_image)

    # Fallback for date_created
    metadata_date = camera_meta['metadata_date']
    date_created = metadata_date or timezone.now()

    safe_stem = os.path.splitext(sanitize_original_filename(filename))[0]

    # For GIFs, thumbnails are intentionally static JPEGs (400x400) for fast grid rendering,
    # while preview_content is omitted so the full-size lightbox serves the animated original GIF.
    if file_format == 'GIF':
        preview_content = None
    else:
        # Generate Web Preview (Max 1920x1920)
        preview_img = base_image.copy()
        preview_img.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
        preview_io = io.BytesIO()
        preview_img.save(preview_io, format='JPEG', quality=88, optimize=True)
        preview_content = ContentFile(preview_io.getvalue(), name=f"{safe_stem}_preview.jpg")

    # Generate Thumbnail (Max 400x400)
    thumb_img = base_image.copy()
    thumb_img.thumbnail((400, 400), Image.Resampling.LANCZOS)
    thumb_io = io.BytesIO()
    thumb_img.save(thumb_io, format='JPEG', quality=82, optimize=True)
    thumb_content = ContentFile(thumb_io.getvalue(), name=f"{safe_stem}_thumb.jpg")

    uploaded_file.seek(0)

    return {
        'file_format': file_format,
        'file_size': file_size,
        'width': width,
        'height': height,
        'metadata_date': metadata_date,
        'date_created': date_created,
        'camera_make': camera_meta['camera_make'],
        'camera_model': camera_meta['camera_model'],
        'lens_make': camera_meta['lens_make'],
        'lens_model': camera_meta['lens_model'],
        'focal_length': camera_meta['focal_length'],
        'aperture': camera_meta['aperture'],
        'exposure_time': camera_meta['exposure_time'],
        'iso_speed': camera_meta['iso_speed'],
        'preview_content': preview_content,
        'thumb_content': thumb_content,
    }
