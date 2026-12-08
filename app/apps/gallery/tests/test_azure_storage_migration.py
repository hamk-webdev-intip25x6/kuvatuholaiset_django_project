import importlib
import io
import os
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import Storage, default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import UserProfile
from gallery.models import Folder, Photo
from gallery.services.image_processor import process_image_file
from gallery.services.storage_service import validate_user_media_access

User = get_user_model()


class InMemoryCloudStorage(Storage):
    """
    In-memory Django Storage simulating AzureStorage:
    - Does NOT implement .path() (raises NotImplementedError like AzureStorage).
    - Generates https://<account>.blob.core.windows.net/<container>/<name> URLs.
    - Stores blobs purely in memory with zero local disk writes.
    """

    def __init__(self, base_url='https://testaccount.blob.core.windows.net/media/'):
        self.base_url = base_url.rstrip('/') + '/'
        self._blobs = {}

    def _open(self, name, mode='rb'):
        if name not in self._blobs:
            raise FileNotFoundError(name)
        return ContentFile(self._blobs[name], name=name)

    def _save(self, name, content):
        content.seek(0)
        self._blobs[name] = content.read()
        return name

    def exists(self, name):
        return name in self._blobs

    def delete(self, name):
        self._blobs.pop(name, None)

    def size(self, name):
        return len(self._blobs[name])

    def url(self, name):
        return f"{self.base_url}{name.lstrip('/')}"


class AzureStorageConfigAndDependenciesTests(TestCase):
    def test_requirements_include_django_storages_and_azure_storage_blob(self):
        repo_root = Path(settings.BASE_DIR).parent
        root_reqs = (repo_root / 'requirements.txt').read_text(encoding='utf-8')
        prod_reqs = (repo_root / 'requirements' / 'production.txt').read_text(encoding='utf-8')

        self.assertIn('-r requirements/production.txt', root_reqs)
        self.assertIn('django-storages', prod_reqs)
        self.assertIn('azure-storage-blob', prod_reqs)
        self.assertIn('whitenoise', prod_reqs.lower())

    def test_production_settings_configure_azure_storage_with_placeholders_and_no_media_root(self):
        env_keys = [
            'SECRET_KEY',
            'ALLOWED_HOSTS',
            'AZURE_STORAGE_ACCOUNT_NAME',
            'AZURE_STORAGE_CONTAINER',
            'AZURE_STORAGE_BLOB_ENDPOINT',
            'AZURE_ACCOUNT_NAME',
            'AZURE_CONTAINER',
            'AZURE_ACCOUNT_KEY',
            'AZURE_STORAGE_ACCOUNT_KEY',
            'AZURE_CONNECTION_STRING',
            'AZURE_STORAGE_CONNECTION_STRING',
            'AZURE_CUSTOM_DOMAIN',
            'AZURE_URL_EXPIRATION_SECS',
        ]
        saved = {k: os.environ.get(k) for k in env_keys}
        try:
            for k in env_keys:
                os.environ.pop(k, None)
            os.environ['SECRET_KEY'] = 'test-prod-secret-key-for-azure-storage-validation-12345'
            os.environ['ALLOWED_HOSTS'] = 'sanegallery.azurewebsites.net'

            prod = importlib.import_module('config.settings.production')
            importlib.reload(prod)

            self.assertIsNone(prod.MEDIA_ROOT)
            self.assertEqual(
                prod.STORAGES['default']['BACKEND'],
                'storages.backends.azure_storage.AzureStorage',
            )
            self.assertEqual(
                prod.STORAGES['staticfiles']['BACKEND'],
                'django.contrib.staticfiles.storage.StaticFilesStorage',
            )
            self.assertEqual(prod.STATIC_ROOT, prod.BASE_DIR / 'staticfiles')
            self.assertEqual(
                prod.MIDDLEWARE[1],
                'whitenoise.middleware.WhiteNoiseMiddleware',
            )
            self.assertEqual(prod.AZURE_ACCOUNT_NAME, 'REPLACE_WITH_STORAGE_ACCOUNT_NAME')
            self.assertEqual(prod.AZURE_CONTAINER, 'REPLACE_WITH_CONTAINER_NAME')
            self.assertEqual(prod.AZURE_STORAGE_BLOB_ENDPOINT, 'REPLACE_WITH_BLOB_ENDPOINT')
            self.assertIsNone(prod.AZURE_ACCOUNT_KEY)
            self.assertIsNone(prod.AZURE_CONNECTION_STRING)
            self.assertIsNone(prod.AZURE_CUSTOM_DOMAIN)
            self.assertEqual(prod.AZURE_URL_EXPIRATION_SECS, 3600)
            self.assertTrue(prod.AZURE_SSL)
            self.assertFalse(prod.AZURE_OVERWRITE_FILES)

            # Verify env-var / Key Vault overrides propagate cleanly
            os.environ['AZURE_STORAGE_ACCOUNT_NAME'] = 'kvstorageacct'
            os.environ['AZURE_STORAGE_CONTAINER'] = 'gallery-media'
            os.environ['AZURE_STORAGE_BLOB_ENDPOINT'] = 'https://kvstorageacct.blob.core.windows.net'
            os.environ['AZURE_CUSTOM_DOMAIN'] = 'https://cdn.sanegallery.example/'
            importlib.reload(prod)

            self.assertEqual(prod.AZURE_ACCOUNT_NAME, 'kvstorageacct')
            self.assertEqual(prod.AZURE_CONTAINER, 'gallery-media')
            self.assertEqual(prod.AZURE_CUSTOM_DOMAIN, 'cdn.sanegallery.example')
            self.assertEqual(prod.MEDIA_URL, 'https://kvstorageacct.blob.core.windows.net/gallery-media/')
        finally:
            for k, val in saved.items():
                if val is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = val
            # Restore module state cleanly if SECRET_KEY is present
            if saved.get('SECRET_KEY'):
                prod = importlib.import_module('config.settings.production')
                importlib.reload(prod)

    def test_development_settings_enable_azure_storage_when_flag_is_true(self):
        saved_flag = os.environ.get('USE_AZURE_STORAGE')
        try:
            os.environ['USE_AZURE_STORAGE'] = 'True'
            dev = importlib.import_module('config.settings.development')
            importlib.reload(dev)
            self.assertEqual(
                dev.STORAGES['default']['BACKEND'],
                'storages.backends.azure_storage.AzureStorage',
            )
        finally:
            if saved_flag is None:
                os.environ.pop('USE_AZURE_STORAGE', None)
            else:
                os.environ['USE_AZURE_STORAGE'] = saved_flag
            dev = importlib.import_module('config.settings.development')
            importlib.reload(dev)


class CloudStorageBehaviorTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username='cloud_alice', password='Password123!')
        self.user_b = User.objects.create_user(username='cloud_bob', password='Password123!')
        self.client_a = Client()
        self.client_a.login(username='cloud_alice', password='Password123!')
        self.client_b = Client()
        self.client_b.login(username='cloud_bob', password='Password123!')
        self.folder_a = Folder.objects.create(owner=self.user_a, name='CloudFolder')

    def _make_jpeg(self, size=(600, 400), color='navy'):
        img = Image.new('RGB', size, color=color)
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        return buf.getvalue()

    def test_upload_render_download_serve_and_delete_without_local_disk_paths(self):
        cloud_storage = InMemoryCloudStorage()

        with override_settings(MEDIA_ROOT=None):
            with patch('django.core.files.storage.default_storage._wrapped', cloud_storage):
                upload_file = SimpleUploadedFile('skyline.jpg', self._make_jpeg(), content_type='image/jpeg')
                resp = self.client_a.post(reverse('gallery:photo_upload'), {
                    'files': [upload_file],
                    'folder': self.folder_a.id,
                })
                self.assertEqual(resp.status_code, 302)

                photo = Photo.objects.get(owner=self.user_a, original_filename='skyline.jpg')
                # Verify cloud storage has no .path support yet all operations succeed
                with self.assertRaises(NotImplementedError):
                    _ = photo.original_file.path

                orig_key = photo.original_file.name
                prev_key = photo.preview_image.name
                thumb_key = photo.thumbnail.name

                self.assertTrue(orig_key.startswith(f"users/{self.user_a.id}/originals/"))
                self.assertTrue(prev_key.startswith(f"users/{self.user_a.id}/previews/"))
                self.assertTrue(thumb_key.startswith(f"users/{self.user_a.id}/thumbnails/"))
                self.assertTrue(cloud_storage.exists(orig_key))
                self.assertTrue(cloud_storage.exists(prev_key))
                self.assertTrue(cloud_storage.exists(thumb_key))

                # Grid and detail JSON expose cloud URLs seamlessly
                index_resp = self.client_a.get(f"{reverse('gallery:index')}?folder={self.folder_a.id}")
                self.assertEqual(index_resp.status_code, 200)
                self.assertContains(index_resp, photo.thumbnail.url)
                self.assertContains(index_resp, photo.preview_image.url)
                self.assertTrue(photo.thumbnail.url.startswith('https://testaccount.blob.core.windows.net/media/users/'))

                detail_resp = self.client_a.get(reverse('gallery:photo_detail_json', kwargs={'pk': photo.id}))
                self.assertEqual(detail_resp.status_code, 200)
                self.assertEqual(detail_resp.json()['original_url'], photo.original_file.url)
                self.assertEqual(detail_resp.json()['preview_url'], photo.preview_image.url)

                # Download streams original file from cloud storage without .path
                dl_resp = self.client_a.get(reverse('gallery:photo_download', kwargs={'pk': photo.id}))
                self.assertEqual(dl_resp.status_code, 200)
                self.assertIn('skyline.jpg', dl_resp['Content-Disposition'])
                dl_bytes = b''.join(dl_resp.streaming_content)
                dl_resp.close()
                self.assertGreater(len(dl_bytes), 0)

                # Protected media serve also works against cloud storage & blocks cross-user/traversal
                allowed, key = validate_user_media_access(self.user_a, orig_key)
                self.assertTrue(allowed)
                self.assertEqual(key, orig_key)

                serve_resp = self.client_a.get(f"/media/{orig_key}")
                self.assertEqual(serve_resp.status_code, 200)
                serve_resp.close()
                self.assertEqual(self.client_b.get(f"/media/{orig_key}").status_code, 404)
                self.assertEqual(self.client_a.get('/media/../etc/passwd').status_code, 404)

                # Deleting photo removes all 3 blobs from cloud storage
                photo.delete()
                self.assertFalse(cloud_storage.exists(orig_key))
                self.assertFalse(cloud_storage.exists(prev_key))
                self.assertFalse(cloud_storage.exists(thumb_key))

    def test_profile_picture_lifecycle_with_cloud_storage_and_no_media_root(self):
        cloud_storage = InMemoryCloudStorage()

        with override_settings(MEDIA_ROOT=None):
            with patch('django.core.files.storage.default_storage._wrapped', cloud_storage):
                avatar1 = SimpleUploadedFile('av1.jpg', self._make_jpeg(size=(160, 160)), content_type='image/jpeg')
                resp1 = self.client_a.post(reverse('account_update_picture'), {'profile_picture': avatar1}, follow=True)
                self.assertEqual(resp1.status_code, 200)

                profile = UserProfile.objects.get(user=self.user_a)
                first_key = profile.profile_picture.name
                self.assertTrue(first_key.startswith(f"users/{self.user_a.id}/profile/"))
                self.assertTrue(cloud_storage.exists(first_key))
                self.assertTrue(profile.profile_picture.url.startswith('https://testaccount.blob.core.windows.net/media/'))

                avatar2 = SimpleUploadedFile('av2.jpg', self._make_jpeg(size=(200, 200), color='green'), content_type='image/jpeg')
                resp2 = self.client_a.post(reverse('account_update_picture'), {'profile_picture': avatar2}, follow=True)
                self.assertEqual(resp2.status_code, 200)
                profile.refresh_from_db()
                second_key = profile.profile_picture.name
                self.assertNotEqual(first_key, second_key)
                self.assertFalse(cloud_storage.exists(first_key))
                self.assertTrue(cloud_storage.exists(second_key))

                resp_rem = self.client_a.post(reverse('account_remove_picture'), follow=True)
                self.assertEqual(resp_rem.status_code, 200)
                profile.refresh_from_db()
                self.assertFalse(bool(profile.profile_picture))
                self.assertFalse(cloud_storage.exists(second_key))

    def test_raw_fallback_temp_file_is_always_cleaned_up_on_decode_failure(self):
        created_paths = []
        real_named_temp = __import__('tempfile').NamedTemporaryFile

        def tracking_named_temp(*args, **kwargs):
            tf = real_named_temp(*args, **kwargs)
            created_paths.append(tf.name)
            return tf

        with patch('gallery.services.image_processor.rawpy.imread', side_effect=RuntimeError('decode fail')):
            with patch('gallery.services.image_processor.tempfile.NamedTemporaryFile', side_effect=tracking_named_temp):
                with self.assertRaises(ValueError):
                    process_image_file(io.BytesIO(b'bad raw bytes'), 'broken.cr2')

        self.assertEqual(len(created_paths), 1)
        self.assertFalse(os.path.exists(created_paths[0]))
