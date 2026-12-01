from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from gallery.models import Folder

User = get_user_model()


class SidebarNewFolderTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username='alice', password='Password123!')
        self.user_b = User.objects.create_user(username='bob', password='Password123!')
        self.index_url = reverse('gallery:index')
        self.create_url = reverse('gallery:folder_create')
        self.login_url = reverse('login')

    def test_new_folder_button_visible_in_sidebar_and_existing_buttons_preserved(self):
        client = Client()
        self.assertTrue(client.login(username='alice', password='Password123!'))

        resp = client.get(self.index_url)
        self.assertEqual(resp.status_code, 200)
        # Left sidebar New Folder button
        self.assertContains(resp, 'id="sidebar-add-folder-btn"')
        self.assertContains(resp, 'aria-label="New Folder"')
        # Existing header & mobile New Folder buttons preserved
        self.assertContains(resp, 'id="add-folder-btn"')
        self.assertContains(resp, 'id="mobile-add-folder-btn"')
        # Reuses existing modal/form endpoint with CSRF protection
        self.assertContains(resp, 'id="add-folder-modal"')
        self.assertContains(resp, f'action="{self.create_url}"')

    def test_anonymous_access_and_csrf_protection(self):
        anon_client = Client()
        resp_index = anon_client.get(self.index_url)
        self.assertEqual(resp_index.status_code, 302)
        self.assertIn(self.login_url, resp_index.url)

        resp_post = anon_client.post(self.create_url, {'name': 'SecretFolder'})
        self.assertEqual(resp_post.status_code, 302)
        self.assertIn(self.login_url, resp_post.url)
        self.assertFalse(Folder.objects.filter(name='SecretFolder').exists())

        # GET on folder_create is not allowed
        auth_client = Client()
        self.assertTrue(auth_client.login(username='alice', password='Password123!'))
        resp_get = auth_client.get(self.create_url)
        self.assertEqual(resp_get.status_code, 405)

        # POST without CSRF token is rejected with 403
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertTrue(csrf_client.login(username='alice', password='Password123!'))
        resp_no_csrf = csrf_client.post(self.create_url, {'name': 'NoCsrf'})
        self.assertEqual(resp_no_csrf.status_code, 403)
        self.assertFalse(Folder.objects.filter(name='NoCsrf').exists())

    def test_successful_folder_creation_updates_sidebar_list(self):
        client = Client()
        self.assertTrue(client.login(username='alice', password='Password123!'))

        resp = client.post(self.create_url, {'name': 'Trips2026'}, follow=True)
        self.assertEqual(resp.status_code, 200)
        folder = Folder.objects.get(owner=self.user_a, name='Trips2026')
        self.assertRedirects(resp, f"{self.index_url}?folder={folder.id}")
        self.assertContains(resp, 'Trips2026')

        # AJAX submission through the same endpoint also succeeds
        resp_ajax = client.post(
            self.create_url,
            {'name': 'StudioShots'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_ajax.status_code, 200)
        payload = resp_ajax.json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['name'], 'StudioShots')
        self.assertTrue(Folder.objects.filter(owner=self.user_a, name='StudioShots').exists())

    def test_invalid_folder_names_show_ui_error_not_raw_json(self):
        client = Client()
        self.assertTrue(client.login(username='alice', password='Password123!'))

        for invalid_name in ['', '   ', 'x' * 256]:
            # Standard browser form submission redirects and shows toast in HTML UI (not JSON)
            resp = client.post(self.create_url, {'name': invalid_name}, follow=True)
            self.assertEqual(resp.status_code, 200)
            self.assertIn('text/html', resp['Content-Type'])
            self.assertContains(resp, 'Please provide a valid folder name.')
            self.assertEqual(Folder.objects.filter(owner=self.user_a).count(), 0)

            # AJAX submission returns structured 400 error for modal UI banner
            resp_ajax = client.post(
                self.create_url,
                {'name': invalid_name},
                HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            )
            self.assertEqual(resp_ajax.status_code, 400)
            self.assertFalse(resp_ajax.json()['success'])

    def test_duplicate_folder_names_follow_per_user_case_insensitive_rules(self):
        Folder.objects.create(owner=self.user_a, name='Cars')

        client_a = Client()
        self.assertTrue(client_a.login(username='alice', password='Password123!'))

        # Case-insensitive duplicate for same owner fails and renders UI error message
        resp_dup = client_a.post(self.create_url, {'name': 'cars'}, follow=True)
        self.assertEqual(resp_dup.status_code, 200)
        self.assertIn('text/html', resp_dup['Content-Type'])
        self.assertContains(resp_dup, "already exists.")
        self.assertEqual(Folder.objects.filter(owner=self.user_a).count(), 1)

        # AJAX duplicate fails with 400 error message
        resp_dup_ajax = client_a.post(
            self.create_url,
            {'name': 'CARS'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_dup_ajax.status_code, 400)
        self.assertFalse(resp_dup_ajax.json()['success'])
        self.assertIn('already exists', resp_dup_ajax.json()['error'])

        # Another user can create a folder with the same name
        client_b = Client()
        self.assertTrue(client_b.login(username='bob', password='Password123!'))
        resp_b = client_b.post(self.create_url, {'name': 'Cars'}, follow=True)
        self.assertEqual(resp_b.status_code, 200)
        self.assertTrue(Folder.objects.filter(owner=self.user_b, name='Cars').exists())
