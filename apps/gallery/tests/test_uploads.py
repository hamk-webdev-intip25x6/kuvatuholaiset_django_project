import io
import os
from unittest.mock import patch
from django.test import TestCase, Client
from django.contrib.auth.models import User
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image
import numpy as np

from gallery.models import Folder, Photo
from gallery.services.image_processor import process_image_file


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
        self.assertTrue(os.path.isfile(photo.original_file.path))
        self.assertTrue(os.path.isfile(photo.thumbnail.path))

        # Test safe deletion: deleting photo removes file from disk
        orig_path = photo.original_file.path
        thumb_path = photo.thumbnail.path
        photo.delete()

        self.assertFalse(os.path.isfile(orig_path))
        self.assertFalse(os.path.isfile(thumb_path))
