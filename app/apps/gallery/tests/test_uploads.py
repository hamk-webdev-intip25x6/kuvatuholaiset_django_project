import io
import os
import tempfile
from unittest.mock import patch
from django.test import TestCase, Client, override_settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
import numpy as np

from gallery.models import Folder, Photo
from gallery.services.image_processor import process_image_file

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
