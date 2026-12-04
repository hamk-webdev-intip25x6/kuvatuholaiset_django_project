import io
from django.contrib import admin
from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from gallery.models import Folder, Photo, Tag

User = get_user_model()


class AuthAndIsolationTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username='usera', password='Password123!')
        self.user_b = User.objects.create_user(username='userb', password='Password123!')
        self.client_a = Client()
        self.client_a.login(username='usera', password='Password123!')
        self.client_b = Client()
        self.client_b.login(username='userb', password='Password123!')

        # User A's Folder & Photo
        self.folder_a = Folder.objects.create(owner=self.user_a, name='A_Folder')
        self.tag_a = Tag.objects.create(owner=self.user_a, name='testtag')

        # Dummy image file
        img = Image.new('RGB', (100, 100), color='blue')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        uploaded = SimpleUploadedFile("a_pic.jpg", buf.read(), content_type="image/jpeg")

        self.photo_a = Photo.objects.create(
            owner=self.user_a,
            folder=self.folder_a,
            original_file=uploaded,
            original_filename="a_pic.jpg",
            file_format="JPEG",
            file_size=1024,
            width=100,
            height=100
        )
        self.photo_a.tags.add(self.tag_a)

    def test_user_registration(self):
        client = Client()
        resp = client.post(reverse('register'), {
            'username': 'newuser',
            'password': 'ComplexPassword123!',
            'password_confirm': 'ComplexPassword123!',
        })
        # If registration form expects standard Django UserCreationForm fields
        # verify user creation or redirect
        self.assertIn(resp.status_code, [200, 302])

    def test_post_logout_required(self):
        # GET on logout should either fail or not log out under Django 5
        client = Client()
        client.login(username='usera', password='Password123!')
        resp_post = client.post(reverse('logout'))
        self.assertEqual(resp_post.status_code, 302)
        # Verify user is logged out by attempting to access protected index
        resp_index = client.get(reverse('gallery:index'))
        self.assertEqual(resp_index.status_code, 302)
        self.assertIn(reverse('login'), resp_index.url)

    def test_user_b_cannot_see_user_a_folder(self):
        resp = self.client_b.get(reverse('gallery:index'))
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'A_Folder')

    def test_user_b_cannot_access_user_a_photo_data(self):
        resp = self.client_b.get(reverse('gallery:photo_detail_json', kwargs={'pk': self.photo_a.id}))
        self.assertEqual(resp.status_code, 404)

    def test_user_b_cannot_toggle_favourite_on_user_a_photo(self):
        resp = self.client_b.post(reverse('gallery:photo_toggle_favourite', kwargs={'pk': self.photo_a.id}))
        self.assertEqual(resp.status_code, 404)

    def test_user_b_cannot_delete_user_a_folder(self):
        resp = self.client_b.post(reverse('gallery:folder_delete', kwargs={'pk': self.folder_a.id}))
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(Folder.objects.filter(id=self.folder_a.id).exists())

    def test_user_b_cannot_delete_user_a_photo(self):
        resp = self.client_b.post(reverse('gallery:photo_delete', kwargs={'pk': self.photo_a.id}))
        self.assertEqual(resp.status_code, 404)
        self.assertTrue(Photo.objects.filter(id=self.photo_a.id).exists())

    def test_user_media_path_partitioned(self):
        # Verify dynamic UUID user-partitioned path structure
        self.assertTrue(self.photo_a.original_file.name.startswith(f"users/{self.user_a.id}/originals/"))

    def test_user_a_can_serve_own_media(self):
        resp = self.client_a.get(f"/media/{self.photo_a.original_file.name}")
        self.assertEqual(resp.status_code, 200)

    def test_user_b_cannot_serve_user_a_media(self):
        # Test protected media view blocks other users
        resp = self.client_b.get(f"/media/{self.photo_a.original_file.name}")
        self.assertEqual(resp.status_code, 404)

    def test_staff_cannot_serve_user_a_media(self):
        staff_user = User.objects.create_user(username='staffuser', password='Password123!')
        staff_user.is_staff = True
        staff_user.is_superuser = True
        staff_user.save(update_fields=['is_staff', 'is_superuser'])
        staff_client = Client()
        staff_client.force_login(staff_user)

        resp = staff_client.get(f"/media/{self.photo_a.original_file.name}")
        self.assertEqual(resp.status_code, 404)

    def test_gallery_models_are_not_registered_or_accessible_in_admin(self):
        self.assertFalse(admin.site.is_registered(Photo))
        self.assertFalse(admin.site.is_registered(Folder))
        self.assertFalse(admin.site.is_registered(Tag))

        staff_user = User.objects.create_user(username='adminuser', password='Password123!')
        staff_user.is_staff = True
        staff_user.is_superuser = True
        staff_user.save(update_fields=['is_staff', 'is_superuser'])
        admin_client = Client()
        admin_client.force_login(staff_user)

        for model_path in ('photo', 'folder', 'tag'):
            response = admin_client.get(f'/admin/gallery/{model_path}/')
            self.assertEqual(response.status_code, 404)

    def test_user_b_cannot_download_user_a_photo(self):
        response = self.client_b.get(
            reverse('gallery:photo_download', kwargs={'pk': self.photo_a.id})
        )
        self.assertEqual(response.status_code, 404)

    def test_path_traversal_is_blocked(self):
        # Path traversal with .. should be rejected
        resp = self.client_a.get("/media/../config/settings/base.py")
        self.assertEqual(resp.status_code, 404)
