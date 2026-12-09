import io
import os
import tempfile
from unittest.mock import patch
from django.test import TestCase, Client, override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.datastructures import MultiValueDict
from PIL import Image
import numpy as np

from gallery.forms import (
    MAX_UPLOAD_FILE_COUNT,
    MAX_UPLOAD_FILE_SIZE_BYTES,
    MAX_UPLOAD_TOTAL_SIZE_BYTES,
    PhotoUploadForm,
)
from gallery.models import Folder, Photo
from gallery.services.image_processor import process_image_file, sanitize_original_filename

User = get_user_model()


class UploadAndProcessingTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='uploader', password='Password123!')
        self.client = Client()
        self.client.login(username='uploader', password='Password123!')
        self.folder = Folder.objects.create(owner=self.user, name='UploadFolder')

    def test_process_jpeg(self):
        img = Image.new('RGB', (1200, 800), color='green')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)

        result = process_image_file(buf, 'sample.jpg')
        self.assertEqual(result['file_format'], 'JPEG')
        self.assertEqual(result['width'], 1200)
        self.assertEqual(result['height'], 800)
        self.assertIsNotNone(result['preview_content'])
        self.assertIsNotNone(result['thumb_content'])

    def test_process_png_with_transparency(self):
        img = Image.new('RGBA', (600, 600), color=(255, 0, 0, 128))
        buf = io.BytesIO()
        img.save(buf, format='PNG')
        buf.seek(0)

        result = process_image_file(buf, 'alpha.png')
        self.assertEqual(result['file_format'], 'PNG')
        self.assertEqual(result['width'], 600)
        self.assertEqual(result['height'], 600)

    def test_process_gif(self):
        img = Image.new('RGB', (300, 200), color='purple')
        buf = io.BytesIO()
        img.save(buf, format='GIF')
        buf.seek(0)

        result = process_image_file(buf, 'animation.gif')
        self.assertEqual(result['file_format'], 'GIF')
        self.assertEqual(result['width'], 300)

    def test_corrupt_file_rejected(self):
        buf = io.BytesIO(b"this is corrupt random data not an image")
        with self.assertRaises(ValueError):
            process_image_file(buf, 'bad.jpg')

    def test_unsupported_extension_rejected(self):
        buf = io.BytesIO(b"fake executable")
        with self.assertRaises(ValueError):
            process_image_file(buf, 'virus.exe')

    @patch('rawpy.imread')
    def test_raw_pipeline_processing(self, mock_imread):
        # Mock rawpy RawPy object postprocess
        class MockRaw:
            def __enter__(self):
                return self
            def __exit__(self, exc_type, exc_val, exc_tb):
                pass
            def postprocess(self, **kwargs):
                return np.zeros((400, 600, 3), dtype=np.uint8)

        mock_imread.return_value = MockRaw()
        buf = io.BytesIO(b"raw binary content")

        result = process_image_file(buf, 'sample.cr2')
        self.assertEqual(result['file_format'], 'RAW')
        self.assertEqual(result['width'], 600)
        self.assertEqual(result['height'], 400)
        self.assertIsNotNone(result['preview_content'])
        self.assertIsNotNone(result['thumb_content'])

    def test_photo_upload_endpoint(self):
        img = Image.new('RGB', (500, 500), color='yellow')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        upload_file = SimpleUploadedFile("car.jpg", buf.read(), content_type="image/jpeg")

        resp = self.client.post(reverse('gallery:photo_upload'), {
            'files': [upload_file],
            'folder': self.folder.id,
        })
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Photo.objects.filter(owner=self.user, folder=self.folder).count(), 1)

        photo = Photo.objects.get(owner=self.user, original_filename="car.jpg")
        self.assertEqual(photo.file_format, 'JPEG')
        self.assertTrue(photo.original_file.name.startswith(f"users/{self.user.id}/originals/"))
        self.assertTrue(photo.thumbnail.name.startswith(f"users/{self.user.id}/thumbnails/"))
        self.assertTrue(photo.preview_image.name.startswith(f"users/{self.user.id}/previews/"))
        orig_name = photo.original_file.name
        thumb_name = photo.thumbnail.name
        storage = photo.original_file.storage
        self.assertTrue(storage.exists(orig_name))
        self.assertTrue(storage.exists(thumb_name))

        # Test safe deletion: deleting photo removes file from storage
        photo.delete()

        self.assertFalse(storage.exists(orig_name))
        self.assertFalse(storage.exists(thumb_name))



class GifAnimationAndSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='gifuser', password='Password123!')
        self.client = Client()
        self.assertTrue(self.client.login(username='gifuser', password='Password123!'))
        self.folder = Folder.objects.create(owner=self.user, name='Gifs')

    def _make_gif_bytes(self, frame_colors, size=(120, 80)):
        frames = [Image.new('RGB', size, color=c) for c in frame_colors]
        buf = io.BytesIO()
        if len(frames) == 1:
            frames[0].save(buf, format='GIF')
        else:
            frames[0].save(
                buf,
                format='GIF',
                save_all=True,
                append_images=frames[1:],
                duration=80,
                loop=0,
            )
        return buf.getvalue()

    def test_multiframe_gif_retains_animation_and_serves_animated_original(self):
        raw_gif = self._make_gif_bytes(['red', 'green', 'blue'], size=(240, 160))

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload_file = SimpleUploadedFile('party.gif', raw_gif, content_type='image/gif')
                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload_file],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)

                photo = Photo.objects.get(owner=self.user, folder=self.folder, original_filename='party.gif')
                self.assertEqual(photo.file_format, 'GIF')
                self.assertFalse(bool(photo.preview_image))
                self.assertTrue(bool(photo.thumbnail))

                # Stored original retains all 3 frames
                with photo.original_file.open('rb') as stored_fh:
                    with Image.open(stored_fh) as stored_img:
                        self.assertEqual(stored_img.format, 'GIF')
                        self.assertGreater(getattr(stored_img, 'n_frames', 1), 1)
                        self.assertEqual(stored_img.n_frames, 3)

                # Grid data-preview-url and detail JSON point to animated original_file.url
                index_resp = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}")
                self.assertEqual(index_resp.status_code, 200)
                self.assertContains(index_resp, f'data-preview-url="{photo.original_file.url}"')

                detail_resp = self.client.get(reverse('gallery:photo_detail_json', kwargs={'pk': photo.id}))
                self.assertEqual(detail_resp.status_code, 200)
                self.assertEqual(detail_resp.json()['preview_url'], photo.original_file.url)

                # Served preview_url returns image/gif with > 1 frame
                served_resp = self.client.get(detail_resp.json()['preview_url'])
                self.assertEqual(served_resp.status_code, 200)
                self.assertEqual(served_resp['Content-Type'], 'image/gif')
                served_bytes = b''.join(served_resp.streaming_content)
                served_resp.close()
                with Image.open(io.BytesIO(served_bytes)) as served_img:
                    self.assertEqual(served_img.format, 'GIF')
                    self.assertGreater(getattr(served_img, 'n_frames', 1), 1)

    def test_single_frame_gif_upload_succeeds(self):
        raw_gif = self._make_gif_bytes(['purple'], size=(160, 120))
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload_file = SimpleUploadedFile('single.gif', raw_gif, content_type='image/gif')
                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload_file],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)
                photo = Photo.objects.get(owner=self.user, original_filename='single.gif')
                self.assertEqual(photo.file_format, 'GIF')
                with photo.original_file.open('rb') as stored_fh:
                    with Image.open(stored_fh) as stored_img:
                        self.assertEqual(getattr(stored_img, 'n_frames', 1), 1)

    def test_oversized_animated_gif_rejected(self):
        # 1. Excessive dimensions (exceeds MAX_GIF_DIMENSION)
        wide_gif = self._make_gif_bytes(['red', 'blue'], size=(4100, 16))
        with self.assertRaises(ValueError):
            process_image_file(io.BytesIO(wide_gif), 'wide.gif')

        # 2. Excessive frame count
        many_frames_gif = self._make_gif_bytes(['red', 'green', 'blue', 'yellow'], size=(32, 32))
        with patch('gallery.services.image_processor.MAX_GIF_FRAMES', 3):
            with self.assertRaises(ValueError):
                process_image_file(io.BytesIO(many_frames_gif), 'many_frames.gif')

        # 3. Excessive byte size via upload endpoint
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                with patch('gallery.services.image_processor.MAX_GIF_BYTES', 50):
                    upload_file = SimpleUploadedFile('heavy.gif', many_frames_gif, content_type='image/gif')
                    self.client.post(reverse('gallery:photo_upload'), {
                        'files': [upload_file],
                        'folder': self.folder.id,
                    })
                    self.assertFalse(Photo.objects.filter(owner=self.user, original_filename='heavy.gif').exists())

    def test_malformed_file_with_gif_extension_rejected(self):
        # 1. Corrupt non-image bytes with .gif extension
        with self.assertRaises(ValueError):
            process_image_file(io.BytesIO(b'GIF89a-not-actually-a-valid-gif'), 'corrupt.gif')

        # 2. Valid PNG bytes disguised with .gif extension
        png_buf = io.BytesIO()
        Image.new('RGB', (64, 64), color='orange').save(png_buf, format='PNG')
        with self.assertRaises(ValueError):
            process_image_file(io.BytesIO(png_buf.getvalue()), 'disguised.gif')

        # 3. Upload endpoint rejects malformed .gif without saving Photo
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                bad_upload = SimpleUploadedFile('fake.gif', b'<script>alert(1)</script>', content_type='image/gif')
                self.client.post(reverse('gallery:photo_upload'), {
                    'files': [bad_upload],
                    'folder': self.folder.id,
                })
                self.assertFalse(Photo.objects.filter(owner=self.user, original_filename='fake.gif').exists())



class UploadValidationAndAuthTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='uploadtester', password='Password123!')
        self.client = Client()
        self.assertTrue(self.client.login(username='uploadtester', password='Password123!'))
        self.folder = Folder.objects.create(owner=self.user, name='MyPhotos')
        self.upload_url = reverse('gallery:photo_upload')
        self.index_url = reverse('gallery:index')
        self.login_url = reverse('login')

    def test_upload_modal_renders_accessible_error_banner_and_focusable_input(self):
        resp = self.client.get(f"{self.index_url}?folder={self.folder.id}")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'id="upload-error"')
        self.assertContains(resp, 'class="form-error-banner"')
        self.assertContains(resp, 'id="upload-file-input"')
        self.assertContains(resp, 'class="sr-only-file-input"')
        self.assertContains(resp, 'data-max-files="30"')
        self.assertContains(resp, 'data-max-file-size="52428800"')
        self.assertContains(resp, 'data-max-total-size="314572800"')
        self.assertContains(resp, '300 MB total per upload')

    def _make_sized_upload(self, name, size):
        uploaded_file = SimpleUploadedFile(name, b'x', content_type='image/jpeg')
        uploaded_file.size = size
        return uploaded_file

    def _upload_form(self, files):
        return PhotoUploadForm(
            data={'folder': self.folder.id},
            files=MultiValueDict({'files': files}),
            user=self.user,
        )

    def test_upload_endpoint_rejects_more_than_30_files(self):
        files = [
            SimpleUploadedFile(f'image-{index}.jpg', b'x', content_type='image/jpeg')
            for index in range(MAX_UPLOAD_FILE_COUNT + 1)
        ]
        response = self.client.post(
            self.upload_url,
            {'files': files, 'folder': self.folder.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()['error'],
            'You can upload at most 30 files at once.',
        )
        self.assertFalse(Photo.objects.filter(owner=self.user).exists())

    def test_upload_form_rejects_file_over_50_mib(self):
        form = self._upload_form([
            self._make_sized_upload(
                'large.jpg',
                MAX_UPLOAD_FILE_SIZE_BYTES + 1,
            ),
        ])

        self.assertFalse(form.is_valid())
        self.assertIn('large.jpg exceeds the per-image upload limit of 50 MB.', form.errors['files'][0])

    def test_upload_form_rejects_total_over_300_mib(self):
        form = self._upload_form([
            self._make_sized_upload(f'image-{index}.jpg', 43 * 1024 * 1024)
            for index in range(7)
        ])

        self.assertFalse(form.is_valid())
        self.assertEqual(
            form.errors['files'][0],
            'The total size of files in one upload cannot exceed 300 MB.',
        )

    def test_upload_form_accepts_exact_limits(self):
        count_limit_form = self._upload_form([
            self._make_sized_upload(f'image-{index}.jpg', 1)
            for index in range(MAX_UPLOAD_FILE_COUNT)
        ])
        self.assertTrue(count_limit_form.is_valid(), count_limit_form.errors)

        size_limit_form = self._upload_form([
            self._make_sized_upload(f'image-{index}.jpg', MAX_UPLOAD_FILE_SIZE_BYTES)
            for index in range(6)
        ])
        self.assertEqual(
            sum(uploaded_file.size for uploaded_file in size_limit_form.files.getlist('files')),
            MAX_UPLOAD_TOTAL_SIZE_BYTES,
        )
        self.assertTrue(size_limit_form.is_valid(), size_limit_form.errors)

    def test_empty_normal_form_submission_redirects_with_html_message_not_raw_json(self):
        # Standard browser multipart/form-data POST without files
        resp = self.client.post(
            self.upload_url,
            {'folder': self.folder.id},
            HTTP_REFERER=f"http://testserver{self.index_url}?folder={self.folder.id}",
            follow=True,
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn('text/html', resp['Content-Type'])
        self.assertRedirects(resp, f"{self.index_url}?folder={self.folder.id}")
        self.assertContains(resp, 'No files provided for upload.')
        self.assertEqual(Photo.objects.filter(owner=self.user).count(), 0)

    def test_empty_ajax_or_fetch_submission_returns_json_400(self):
        # XMLHttpRequest
        resp_xhr = self.client.post(
            self.upload_url,
            {'folder': self.folder.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_xhr.status_code, 400)
        self.assertIn('application/json', resp_xhr['Content-Type'])
        self.assertFalse(resp_xhr.json()['success'])
        self.assertEqual(resp_xhr.json()['error'], 'No files provided for upload.')

        # Fetch explicitly requesting JSON via Accept header
        resp_fetch = self.client.post(
            self.upload_url,
            {'folder': self.folder.id},
            HTTP_ACCEPT='application/json',
        )
        self.assertEqual(resp_fetch.status_code, 400)
        self.assertIn('application/json', resp_fetch['Content-Type'])
        self.assertFalse(resp_fetch.json()['success'])

    def test_successful_upload_with_temp_media_root(self):
        img = Image.new('RGB', (400, 300), color='navy')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        upload_file = SimpleUploadedFile('valid.jpg', buf.read(), content_type='image/jpeg')

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                resp = self.client.post(
                    self.upload_url,
                    {'files': [upload_file], 'folder': self.folder.id},
                    follow=True,
                )
                self.assertEqual(resp.status_code, 200)
                self.assertRedirects(resp, f"{self.index_url}?folder={self.folder.id}")
                self.assertContains(resp, 'Successfully uploaded 1 image.')
                self.assertEqual(Photo.objects.filter(owner=self.user, folder=self.folder).count(), 1)

    def test_upload_without_valid_csrf_token_rejected_with_403(self):
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertTrue(csrf_client.login(username='uploadtester', password='Password123!'))

        img = Image.new('RGB', (100, 100), color='teal')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        upload_file = SimpleUploadedFile('nocsrf.jpg', buf.read(), content_type='image/jpeg')

        resp = csrf_client.post(self.upload_url, {'files': [upload_file], 'folder': self.folder.id})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(Photo.objects.filter(owner=self.user).count(), 0)

    def test_anonymous_upload_inaccessible_and_redirects_to_login(self):
        anon = Client()
        resp = anon.post(self.upload_url, {'folder': self.folder.id})
        self.assertEqual(resp.status_code, 302)
        self.assertIn(self.login_url, resp.url)

        resp_ajax = anon.post(
            self.upload_url,
            {'folder': self.folder.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_ajax.status_code, 302)
        self.assertIn(self.login_url, resp_ajax.url)
        self.assertEqual(Photo.objects.count(), 0)


class LightboxImageSourceTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='vieweruser', password='Password123!')
        self.client = Client()
        self.assertTrue(self.client.login(username='vieweruser', password='Password123!'))
        self.folder = Folder.objects.create(owner=self.user, name='ViewerFolder')

    def test_grid_uses_thumbnails_while_detail_json_exposes_preview_and_original(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                img = Image.new('RGB', (2400, 1600), color='navy')
                buf = io.BytesIO()
                img.save(buf, format='JPEG', quality=95)
                buf.seek(0)
                upload = SimpleUploadedFile('highres.jpg', buf.read(), content_type='image/jpeg')

                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)
                photo = Photo.objects.get(owner=self.user, original_filename='highres.jpg')

                grid_resp = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}")
                self.assertEqual(grid_resp.status_code, 200)
                html = grid_resp.content.decode('utf-8')
                self.assertIn(f'src="{photo.thumbnail.url}"', html)
                self.assertIn(f'data-preview-url="{photo.preview_image.url}"', html)
                self.assertNotIn(f'src="{photo.original_file.url}"', html)
                self.assertIn('id="lightbox-fullres-btn"', html)
                self.assertIn('id="lightbox-status-msg"', html)

                detail_resp = self.client.get(reverse('gallery:photo_detail_json', kwargs={'pk': photo.id}))
                self.assertEqual(detail_resp.status_code, 200)
                payload = detail_resp.json()
                self.assertEqual(payload['file_format'], 'JPEG')
                self.assertEqual(payload['preview_url'], photo.preview_image.url)
                self.assertEqual(payload['original_url'], photo.original_file.url)

                # Protected original URL serves to owner and rejects unauthorized users with 404
                orig_owner_resp = self.client.get(payload['original_url'])
                self.assertEqual(orig_owner_resp.status_code, 200)
                orig_owner_resp.close()

                other_user = User.objects.create_user(username='otherviewer', password='Password123!')
                other_client = Client()
                self.assertTrue(other_client.login(username='otherviewer', password='Password123!'))
                self.assertEqual(other_client.get(payload['original_url']).status_code, 404)


class CameraExifMetadataTests(TestCase):
    """Verify EXIF camera metadata extraction, normalization, privacy, resilience, and display."""

    def setUp(self):
        self.user = User.objects.create_user(username='exifuser', password='Password123!')
        self.client = Client()
        self.assertTrue(self.client.login(username='exifuser', password='Password123!'))
        self.folder = Folder.objects.create(owner=self.user, name='ExifFolder')

    def _make_jpeg_with_exif(self, *, ifd0=None, exif_ifd=None, gps_ifd=None):
        from PIL import ExifTags

        img = Image.new('RGB', (320, 240), color='navy')
        exif = Image.Exif()
        for k, v in (ifd0 or {}).items():
            exif[k] = v
        if exif_ifd:
            sub_ifd = exif.get_ifd(ExifTags.IFD.Exif)
            for k, v in exif_ifd.items():
                sub_ifd[k] = v
        if gps_ifd:
            gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
            for k, v in gps_ifd.items():
                gps[k] = v
        buf = io.BytesIO()
        img.save(buf, format='JPEG', exif=exif.tobytes() if (ifd0 or exif_ifd or gps_ifd) else b'')
        buf.seek(0)
        return buf.getvalue()

    def test_upload_with_complete_exif_metadata_and_privacy(self):
        from PIL.TiffImagePlugin import IFDRational

        raw_bytes = self._make_jpeg_with_exif(
            ifd0={
                271: 'Canon',
                272: 'Canon EOS R5',
                306: '2025:01:01 00:00:00',
            },
            exif_ifd={
                42035: 'Canon',
                42036: 'RF 50mm F1.8 STM',
                37386: IFDRational(50, 1),
                33437: IFDRational(28, 10),
                33434: IFDRational(1, 250),
                34855: 400,
                36867: '2024:08:15 14:30:05',
            },
            gps_ifd={
                1: 'N',
                2: (IFDRational(60, 1), IFDRational(10, 1), IFDRational(10, 1)),
                3: 'E',
                4: (IFDRational(24, 1), IFDRational(56, 1), IFDRational(0, 1)),
            },
        )

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload = SimpleUploadedFile('complete_exif.jpg', raw_bytes, content_type='image/jpeg')
                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)

                photo = Photo.objects.get(owner=self.user, original_filename='complete_exif.jpg')
                self.assertEqual(photo.camera_make, 'Canon')
                self.assertEqual(photo.camera_model, 'Canon EOS R5')
                self.assertEqual(photo.lens_make, 'Canon')
                self.assertEqual(photo.lens_model, 'RF 50mm F1.8 STM')
                self.assertEqual(photo.focal_length, '50 mm')
                self.assertEqual(photo.aperture, 'f/2.8')
                self.assertEqual(photo.exposure_time, '1/250 s')
                self.assertEqual(photo.iso_speed, 'ISO 400')
                self.assertIsNotNone(photo.metadata_date)
                self.assertEqual(photo.metadata_date.strftime('%Y-%m-%d %H:%M:%S'), '2024-08-15 14:30:05')

                detail_resp = self.client.get(reverse('gallery:photo_detail_json', kwargs={'pk': photo.id}))
                self.assertEqual(detail_resp.status_code, 200)
                payload = detail_resp.json()
                self.assertEqual(payload['camera_make'], 'Canon')
                self.assertEqual(payload['camera_model'], 'Canon EOS R5')
                self.assertEqual(payload['lens_make'], 'Canon')
                self.assertEqual(payload['lens_model'], 'RF 50mm F1.8 STM')
                self.assertEqual(payload['focal_length'], '50 mm')
                self.assertEqual(payload['aperture'], 'f/2.8')
                self.assertEqual(payload['exposure_time'], '1/250 s')
                self.assertEqual(payload['iso_speed'], 'ISO 400')
                self.assertEqual(payload['metadata_date'], '2024-08-15 14:30:05')
                # GPS data must never be exposed
                payload_text = detail_resp.content.decode('utf-8').lower()
                self.assertNotIn('gps', payload_text)
                self.assertNotIn('latitude', payload_text)
                self.assertNotIn('longitude', payload_text)

                # User-entered description is never overwritten and metadata stays intact
                update_resp = self.client.post(
                    reverse('gallery:photo_update', kwargs={'pk': photo.id}),
                    {'description': 'Sunset shot', 'tags': 'nature'},
                )
                self.assertEqual(update_resp.status_code, 200)
                photo.refresh_from_db()
                self.assertEqual(photo.description, 'Sunset shot')
                self.assertEqual(photo.camera_make, 'Canon')

    def test_upload_with_partial_exif_metadata(self):
        from PIL.TiffImagePlugin import IFDRational

        raw_bytes = self._make_jpeg_with_exif(
            ifd0={271: 'Fujifilm', 272: 'X-T5'},
            exif_ifd={33437: IFDRational(4, 1), 34855: 160},
        )
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload = SimpleUploadedFile('partial_exif.jpg', raw_bytes, content_type='image/jpeg')
                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)

                photo = Photo.objects.get(owner=self.user, original_filename='partial_exif.jpg')
                self.assertEqual(photo.camera_make, 'Fujifilm')
                self.assertEqual(photo.camera_model, 'X-T5')
                self.assertEqual(photo.aperture, 'f/4')
                self.assertEqual(photo.iso_speed, 'ISO 160')
                self.assertEqual(photo.lens_make, '')
                self.assertEqual(photo.lens_model, '')
                self.assertEqual(photo.focal_length, '')
                self.assertEqual(photo.exposure_time, '')
                self.assertIsNone(photo.metadata_date)

                detail_resp = self.client.get(reverse('gallery:photo_detail_json', kwargs={'pk': photo.id}))
                payload = detail_resp.json()
                self.assertEqual(payload['camera_make'], 'Fujifilm')
                self.assertEqual(payload['lens_model'], '')
                self.assertEqual(payload['metadata_date'], '')

    def test_upload_with_no_exif_metadata_and_non_exif_format(self):
        # Plain JPEG without EXIF + GIF (format without EXIF support)
        jpg_buf = io.BytesIO()
        Image.new('RGB', (200, 150), color='teal').save(jpg_buf, format='JPEG')
        gif_buf = io.BytesIO()
        Image.new('RGB', (160, 120), color='gold').save(gif_buf, format='GIF')

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [
                        SimpleUploadedFile('no_exif.jpg', jpg_buf.getvalue(), content_type='image/jpeg'),
                        SimpleUploadedFile('no_exif.gif', gif_buf.getvalue(), content_type='image/gif'),
                    ],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)

                for fname in ('no_exif.jpg', 'no_exif.gif'):
                    photo = Photo.objects.get(owner=self.user, original_filename=fname)
                    self.assertEqual(photo.camera_make, '')
                    self.assertEqual(photo.camera_model, '')
                    self.assertEqual(photo.lens_make, '')
                    self.assertEqual(photo.lens_model, '')
                    self.assertEqual(photo.focal_length, '')
                    self.assertEqual(photo.aperture, '')
                    self.assertEqual(photo.exposure_time, '')
                    self.assertEqual(photo.iso_speed, '')
                    self.assertIsNone(photo.metadata_date)

                # Lightbox renders optional metadata rows hidden by default (no 'None' placeholder)
                index_resp = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}")
                self.assertEqual(index_resp.status_code, 200)
                for row_id in (
                    'meta-row-metadata-date',
                    'meta-row-camera-make',
                    'meta-row-camera-model',
                    'meta-row-lens-make',
                    'meta-row-lens-model',
                    'meta-row-focal-length',
                    'meta-row-aperture',
                    'meta-row-exposure-time',
                    'meta-row-iso-speed',
                ):
                    self.assertContains(index_resp, f'id="{row_id}" hidden')

    def test_malformed_or_unexpected_exif_values_do_not_break_extraction_or_upload(self):
        from PIL.TiffImagePlugin import IFDRational
        from gallery.services.image_processor import extract_exif_metadata_from_pil

        class FakeExif(dict):
            def get_ifd(self, _ifd):
                return {
                    42035: ['unexpected', 'list'],  # unexpected type for text
                    42036: 12345,  # unexpected numeric type for lens model
                    37386: IFDRational(50, 0),  # zero denominator -> NaN
                    33437: -2.5,  # negative f-number
                    33434: 'not-a-fraction',  # malformed exposure time
                    34855: 'ISO_BAD',  # malformed ISO
                    36867: '9999:99:99 99:99:99',  # invalid date
                    65000: b'\xff\xfe\x00unrecognized-tag',  # unrecognized tag ID
                }

        class FakeImg:
            def getexif(self):
                return FakeExif({
                    271: b'Nikon\x00\x00',  # valid with trailing null bytes
                    272: True,  # unexpected bool
                })

        meta = extract_exif_metadata_from_pil(FakeImg())
        self.assertEqual(meta['camera_make'], 'Nikon')
        self.assertEqual(meta['camera_model'], '')
        self.assertEqual(meta['lens_make'], '')
        self.assertEqual(meta['lens_model'], '')
        self.assertEqual(meta['focal_length'], '')
        self.assertEqual(meta['aperture'], '')
        self.assertEqual(meta['exposure_time'], '')
        self.assertEqual(meta['iso_speed'], '')
        self.assertIsNone(meta['metadata_date'])

        # End-to-end upload with malformed Pillow EXIF still succeeds
        raw_bytes = self._make_jpeg_with_exif(
            ifd0={271: 'Sony\x00', 272: 'ILCE-7M4', 306: 'invalid-date'},
            exif_ifd={37386: IFDRational(10, 0), 33434: IFDRational(0, 1)},
        )
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload = SimpleUploadedFile('malformed_exif.jpg', raw_bytes, content_type='image/jpeg')
                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)
                photo = Photo.objects.get(owner=self.user, original_filename='malformed_exif.jpg')
                self.assertEqual(photo.camera_make, 'Sony')
                self.assertEqual(photo.camera_model, 'ILCE-7M4')
                self.assertEqual(photo.focal_length, '')
                self.assertEqual(photo.exposure_time, '')
                self.assertIsNone(photo.metadata_date)

    @patch('gallery.services.image_processor.extract_exif_metadata_from_pil', side_effect=RuntimeError('EXIF parser failure'))
    def test_upload_succeeds_even_when_metadata_extraction_fails(self, _mock_extract):
        buf = io.BytesIO()
        Image.new('RGB', (300, 200), color='orange').save(buf, format='JPEG')
        buf.seek(0)

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload = SimpleUploadedFile('exif_crash.jpg', buf.read(), content_type='image/jpeg')
                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)
                photo = Photo.objects.get(owner=self.user, original_filename='exif_crash.jpg')
                self.assertEqual(photo.width, 300)
                self.assertEqual(photo.height, 200)
                self.assertEqual(photo.camera_make, '')
                self.assertIsNone(photo.metadata_date)
                self.assertTrue(photo.thumbnail.storage.exists(photo.thumbnail.name))
                self.assertTrue(photo.preview_image.storage.exists(photo.preview_image.name))

    def test_camera_mpo_jpeg_upload_succeeds_and_spoofed_extension_rejected(self):
        from PIL.TiffImagePlugin import IFDRational

        primary = Image.new('RGB', (640, 480), color='forestgreen')
        embedded_preview = Image.new('RGB', (160, 120), color='gray')
        exif = Image.Exif()
        exif[271] = 'SONY'
        exif[272] = 'ILCE-7M4'
        exif_ifd = exif.get_ifd(0x8769)
        exif_ifd[33437] = IFDRational(56, 10)
        exif_ifd[34855] = 200

        mpo_buf = io.BytesIO()
        primary.save(mpo_buf, format='MPO', save_all=True, append_images=[embedded_preview], exif=exif.tobytes())
        mpo_bytes = mpo_buf.getvalue()

        with Image.open(io.BytesIO(mpo_bytes)) as check_img:
            self.assertEqual(check_img.format, 'MPO')

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload = SimpleUploadedFile('DSC06837.JPG', mpo_bytes, content_type='image/jpeg')
                resp = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload],
                    'folder': self.folder.id,
                })
                self.assertEqual(resp.status_code, 302)
                photo = Photo.objects.get(owner=self.user, original_filename='DSC06837.JPG')
                self.assertEqual(photo.file_format, 'JPEG')
                self.assertEqual(photo.width, 640)
                self.assertEqual(photo.height, 480)
                self.assertEqual(photo.camera_make, 'SONY')
                self.assertEqual(photo.camera_model, 'ILCE-7M4')
                self.assertEqual(photo.aperture, 'f/5.6')
                self.assertEqual(photo.iso_speed, 'ISO 200')
                self.assertTrue(photo.thumbnail.storage.exists(photo.thumbnail.name))
                self.assertTrue(photo.preview_image.storage.exists(photo.preview_image.name))

        # Spoofed .png containing JPEG/MPO bytes must still be rejected
        with self.assertRaises(ValueError):
            process_image_file(io.BytesIO(mpo_bytes), 'spoofed.png')

        # Spoofed .jpg containing PNG bytes must still be rejected
        png_buf = io.BytesIO()
        Image.new('RGB', (100, 100), color='red').save(png_buf, format='PNG')
        with self.assertRaises(ValueError):
            process_image_file(io.BytesIO(png_buf.getvalue()), 'spoofed.jpg')

    def test_hostile_exif_text_is_bounded_normalized_and_not_copied_to_derivatives(self):
        malicious_text = '<img src=x onerror=alert(1)>'
        raw_bytes = self._make_jpeg_with_exif(
            ifd0={
                271: f'{malicious_text}\r\n',
                272: '<script>alert(1)</script>',
            },
            exif_ifd={42036: 'x' * 5000},
        )

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                upload = SimpleUploadedFile(
                    'metadata.jpg',
                    raw_bytes,
                    content_type='image/jpeg',
                )
                response = self.client.post(reverse('gallery:photo_upload'), {
                    'files': [upload],
                    'folder': self.folder.id,
                })
                self.assertEqual(response.status_code, 302)

                photo = Photo.objects.get(owner=self.user, original_filename='metadata.jpg')
                self.assertEqual(photo.camera_make, malicious_text)
                self.assertEqual(photo.camera_model, '<script>alert(1)</script>')
                self.assertEqual(len(photo.lens_model), 120)

                detail = self.client.get(
                    reverse('gallery:photo_detail_json', kwargs={'pk': photo.id})
                ).json()
                self.assertEqual(detail['camera_make'], malicious_text)
                self.assertEqual(detail['camera_model'], '<script>alert(1)</script>')

                for image_field in (photo.preview_image, photo.thumbnail):
                    with image_field.open('rb') as image_file:
                        with Image.open(image_file) as derived_image:
                            self.assertFalse(derived_image.getexif())

    def test_filename_sanitizer_removes_paths_controls_and_bidi_overrides(self):
        unsafe_name = '..\\outside\\photo\r\nX-Injected: yes\u202e.jpg'
        safe_name = sanitize_original_filename(unsafe_name)

        self.assertEqual(safe_name, 'photoX-Injected: yes.jpg')
        self.assertNotIn('\\', safe_name)
        self.assertNotIn('/', safe_name)
        self.assertNotIn('\r', safe_name)
        self.assertNotIn('\n', safe_name)
        self.assertNotIn('\u202e', safe_name)
        self.assertLessEqual(len(sanitize_original_filename('a' * 300 + '.jpg')), 255)
