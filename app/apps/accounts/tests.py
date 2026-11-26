import json
from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from accounts.forms import ThemePreferenceForm
from accounts.models import UserPreference


class UserThemePreferenceTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username='alice', password='Password123!')
        self.user_b = User.objects.create_user(username='bob', password='Password123!')
        self.theme_url = reverse('theme_preference')
        self.index_url = reverse('gallery:index')
        self.login_url = reverse('login')
        self.logout_url = reverse('logout')

    def test_two_users_have_independent_theme_settings(self):
        client_a = Client()
        client_b = Client()
        self.assertTrue(client_a.login(username='alice', password='Password123!'))
        self.assertTrue(client_b.login(username='bob', password='Password123!'))

        # User A sets light; User B keeps dark (and explicitly updates to dark)
        resp_a = client_a.post(
            self.theme_url,
            data=json.dumps({'theme': 'light'}),
            content_type='application/json',
        )
        self.assertEqual(resp_a.status_code, 200)
        self.assertEqual(resp_a.json()['theme'], 'light')

        resp_b = client_b.post(
            self.theme_url,
            data=json.dumps({'theme': 'dark'}),
            content_type='application/json',
        )
        self.assertEqual(resp_b.status_code, 200)
        self.assertEqual(resp_b.json()['theme'], 'dark')

        # Verify User A's preference was not changed by User B
        self.assertEqual(UserPreference.get_theme_for_user(self.user_a), 'light')
        self.assertEqual(UserPreference.get_theme_for_user(self.user_b), 'dark')

        page_a = client_a.get(self.index_url)
        page_b = client_b.get(self.index_url)
        self.assertContains(page_a, 'data-theme="light"')
        self.assertContains(page_b, 'data-theme="dark"')
        # Verify original icon toggle button is preserved without dropdown/system buttons
        self.assertContains(page_a, 'id="theme-toggle-btn"')
        self.assertContains(page_a, 'id="mobile-theme-toggle-btn"')
        self.assertNotContains(page_a, 'theme-dropdown-menu')

    def test_theme_persists_across_logout_and_login(self):
        client = Client()
        self.assertTrue(client.login(username='alice', password='Password123!'))

        # Set light theme, log out, log back in
        resp = client.post(
            self.theme_url,
            {'theme': 'light'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 200)

        client.post(self.logout_url)

        # Log in as User B first (defaults to dark), verify Alice's setting is isolated
        self.assertTrue(client.login(username='bob', password='Password123!'))
        bob_page = client.get(self.index_url)
        self.assertContains(bob_page, 'data-theme="dark"')

        client.post(self.logout_url)

        # Log back in as User A and confirm light theme is applied immediately
        self.assertTrue(client.login(username='alice', password='Password123!'))
        alice_page = client.get(self.index_url)
        self.assertContains(alice_page, 'data-theme="light"')
        self.assertContains(alice_page, 'data-user-authenticated="true"')

    def test_unauthorized_and_csrf_protected_update_attempts(self):
        anon_client = Client()
        # Anonymous POST redirects to login and creates no preference rows
        resp = anon_client.post(self.theme_url, {'theme': 'light'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn(self.login_url, resp.url)
        self.assertEqual(UserPreference.objects.count(), 0)

        # Anonymous GET also redirects to login
        resp_get = anon_client.get(self.theme_url)
        self.assertEqual(resp_get.status_code, 302)

        # Authenticated GET is rejected (POST-only)
        auth_client = Client()
        self.assertTrue(auth_client.login(username='alice', password='Password123!'))
        resp_auth_get = auth_client.get(self.theme_url)
        self.assertEqual(resp_auth_get.status_code, 405)

        # Authenticated POST without CSRF token is rejected with 403
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertTrue(csrf_client.login(username='alice', password='Password123!'))
        resp_no_csrf = csrf_client.post(self.theme_url, {'theme': 'light'})
        self.assertEqual(resp_no_csrf.status_code, 403)
        self.assertEqual(UserPreference.get_theme_for_user(self.user_a), 'dark')

    def test_invalid_preference_values_fall_back_safely_to_default(self):
        client = Client()
        self.assertTrue(client.login(username='alice', password='Password123!'))

        for bad_value in ['system', 'neon', '', None, '123']:
            form = ThemePreferenceForm({'theme': bad_value})
            self.assertFalse(form.is_valid())

            resp = client.post(
                self.theme_url,
                data=json.dumps({'theme': bad_value}),
                content_type='application/json',
            )
            self.assertEqual(resp.status_code, 400)
            payload = resp.json()
            self.assertFalse(payload['success'])
            self.assertEqual(payload['theme'], UserPreference.DEFAULT_THEME)
            self.assertEqual(UserPreference.get_theme_for_user(self.user_a), 'dark')

        # Even if DB contains an invalid value directly, helper & template fall back to default
        UserPreference.objects.update_or_create(
            user=self.user_a,
            defaults={'theme': 'corrupted'},
        )
        self.assertEqual(UserPreference.get_theme_for_user(self.user_a), 'dark')
        page = client.get(self.index_url)
        self.assertContains(page, 'data-theme="dark"')

    def test_anonymous_user_fallback_and_isolation_from_authenticated_user(self):
        anon_client = Client()
        login_page = anon_client.get(self.login_url)
        self.assertEqual(login_page.status_code, 200)
        self.assertContains(login_page, 'data-theme="dark"')
        self.assertContains(login_page, 'data-user-authenticated="false"')
        # Inline head initializer uses browser-local storage only when unauthenticated
        self.assertContains(login_page, "localStorage.getItem('sg_theme')")

        register_page = anon_client.get(reverse('register'))
        self.assertEqual(register_page.status_code, 200)
        self.assertContains(register_page, 'data-user-authenticated="false"')
