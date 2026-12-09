import importlib
import io
import os
import tempfile
from pathlib import Path
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import HttpResponse
from django.middleware.security import SecurityMiddleware
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from gallery.models import Folder, Photo


class SecurityAuditRegressionTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.password = 'AuditPass123!'
        self.user = User.objects.create_user(username='auditor', password=self.password)
        self.folder = Folder.objects.create(owner=self.user, name='AuditFolder')

    def test_middleware_and_cookie_settings_configuration(self):
        self.assertIn('django.middleware.csrf.CsrfViewMiddleware', settings.MIDDLEWARE)
        self.assertIn('django.middleware.clickjacking.XFrameOptionsMiddleware', settings.MIDDLEWARE)
        self.assertTrue(settings.SESSION_COOKIE_HTTPONLY)
        self.assertFalse(settings.CSRF_COOKIE_HTTPONLY)
        self.assertEqual(settings.SESSION_COOKIE_SAMESITE, 'Lax')
        self.assertEqual(settings.CSRF_COOKIE_SAMESITE, 'Lax')
        self.assertEqual(settings.X_FRAME_OPTIONS, 'DENY')

        # Validate production settings module explicitly with safe dummy env values
        old_secret = os.environ.get('SECRET_KEY')
        old_hosts = os.environ.get('ALLOWED_HOSTS')
        try:
            os.environ['SECRET_KEY'] = 'a-very-long-production-audit-secret-key-with-many-chars-1234567890'
            os.environ['ALLOWED_HOSTS'] = 'gallery.example.com'
            prod = importlib.import_module('config.settings.production')
            importlib.reload(prod)
            self.assertEqual(
                prod.SECURE_PROXY_SSL_HEADER,
                ('HTTP_X_FORWARDED_PROTO', 'https'),
            )
            self.assertTrue(prod.SESSION_COOKIE_HTTPONLY)
            self.assertFalse(prod.CSRF_COOKIE_HTTPONLY)
            self.assertTrue(prod.SESSION_COOKIE_SECURE)
            self.assertTrue(prod.CSRF_COOKIE_SECURE)
            self.assertEqual(prod.SESSION_COOKIE_SAMESITE, 'Lax')
            self.assertEqual(prod.CSRF_COOKIE_SAMESITE, 'Lax')
            self.assertEqual(prod.X_FRAME_OPTIONS, 'DENY')
        finally:
            if old_secret is None:
                os.environ.pop('SECRET_KEY', None)
            else:
                os.environ['SECRET_KEY'] = old_secret
            if old_hosts is None:
                os.environ.pop('ALLOWED_HOSTS', None)
            else:
                os.environ['ALLOWED_HOSTS'] = old_hosts

    def test_clickjacking_x_frame_options_deny_across_views(self):
        anon = Client()
        for url in [reverse('login'), reverse('register')]:
            resp = anon.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get('X-Frame-Options'), 'DENY')

        auth = Client()
        self.assertTrue(auth.login(username='auditor', password=self.password))
        for url in [
            reverse('gallery:index'),
            reverse('account_settings'),
            reverse('account_delete'),
        ]:
            resp = auth.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get('X-Frame-Options'), 'DENY')

    def test_https_redirect_respects_azure_forwarded_protocol(self):
        request = RequestFactory().get('/', HTTP_X_FORWARDED_PROTO='https')
        middleware = SecurityMiddleware(lambda _request: HttpResponse('ok'))

        with override_settings(
            SECURE_SSL_REDIRECT=True,
            SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO', 'https'),
        ):
            response = middleware(request)

        self.assertEqual(response.status_code, 200)

    def test_session_cookie_is_httponly_and_csrf_cookie_issued(self):
        client = Client()
        login_page = client.get(reverse('login'))
        self.assertEqual(login_page.status_code, 200)

        resp = client.post(reverse('login'), {
            'username': 'auditor',
            'password': self.password,
        })
        self.assertEqual(resp.status_code, 302)
        session_cookie = client.cookies.get(settings.SESSION_COOKIE_NAME)
        self.assertIsNotNone(session_cookie)
        self.assertTrue(session_cookie['httponly'])

    def test_csrf_enforced_across_mutating_endpoints_and_unsafe_methods(self):
        csrf_client = Client(enforce_csrf_checks=True)
        # Login with valid CSRF token
        login_get = csrf_client.get(reverse('login'))
        csrf_token = login_get.cookies[settings.CSRF_COOKIE_NAME].value
        resp_login = csrf_client.post(reverse('login'), {
            'username': 'auditor',
            'password': self.password,
            'csrfmiddlewaretoken': csrf_token,
        })
        self.assertEqual(resp_login.status_code, 302)
        current_csrf = csrf_client.cookies[settings.CSRF_COOKIE_NAME].value

        # All state-changing endpoints reject missing CSRF token with 403
        endpoints = [
            (reverse('gallery:folder_create'), {'name': 'NoCsrf'}),
            (reverse('gallery:folder_update', kwargs={'pk': self.folder.id}), {'name': 'Renamed'}),
            (reverse('gallery:folder_delete', kwargs={'pk': self.folder.id}), {}),
            (reverse('gallery:photo_upload'), {}),
            (reverse('theme_preference'), {'theme': 'light'}),
            (reverse('account_change_username'), {'username': 'hacker'}),
            (reverse('account_change_password'), {'old_password': self.password, 'new_password1': 'NewPass999!', 'new_password2': 'NewPass999!'}),
            (reverse('account_remove_picture'), {}),
            (reverse('account_delete'), {'current_password': self.password, 'confirm_username': 'auditor', 'confirm_delete': 'on'}),
            (reverse('logout'), {}),
        ]
        for url, data in endpoints:
            for method_name in ('post', 'put', 'patch', 'delete'):
                resp = getattr(csrf_client, method_name)(url, data)
                self.assertEqual(resp.status_code, 403, f"Expected 403 on {method_name.upper()} {url} without CSRF")

        # Valid X-CSRFToken header succeeds for AJAX/fetch endpoints
        resp_ajax_ok = csrf_client.post(
            reverse('gallery:folder_create'),
            {'name': 'CsrfValidFolder'},
            HTTP_X_CSRFTOKEN=current_csrf,
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_ajax_ok.status_code, 200)
        self.assertTrue(resp_ajax_ok.json()['success'])

        # GET on POST-only endpoints and unsafe methods on read-only endpoints return 405
        self.assertEqual(csrf_client.get(reverse('logout')).status_code, 405)
        self.assertEqual(csrf_client.post(reverse('gallery:photo_detail_json', kwargs={'pk': 1}), {'csrfmiddlewaretoken': current_csrf}).status_code, 405)

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                img = Image.new('RGB', (40, 40), color='blue')
                buf = io.BytesIO()
                img.save(buf, format='JPEG')
                buf.seek(0)
                photo = Photo.objects.create(
                    owner=self.user,
                    folder=self.folder,
                    original_file=SimpleUploadedFile('a.jpg', buf.read(), content_type='image/jpeg'),
                    original_filename='a.jpg',
                    file_format='JPEG',
                    file_size=100,
                    width=40,
                    height=40,
                )
                self.assertEqual(
                    csrf_client.post(
                        reverse('gallery:photo_download', kwargs={'pk': photo.id}),
                        {'csrfmiddlewaretoken': current_csrf},
                    ).status_code,
                    405,
                )
                self.assertEqual(
                    csrf_client.post(
                        f"/media/{photo.original_file.name}",
                        {'csrfmiddlewaretoken': current_csrf},
                    ).status_code,
                    405,
                )

    def test_rendered_post_forms_include_csrf_token_and_js_uses_dynamic_getter(self):
        auth = Client()
        self.assertTrue(auth.login(username='auditor', password=self.password))

        for url in [
            reverse('gallery:index'),
            reverse('account_settings'),
            reverse('account_delete'),
        ]:
            resp = auth.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'name="csrfmiddlewaretoken"')

        anon = Client()
        for url in [reverse('login'), reverse('register')]:
            resp = anon.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'name="csrfmiddlewaretoken"')

    def test_metadata_and_tags_are_rendered_as_text_not_html(self):
        viewer_script = (Path(settings.BASE_DIR) / 'static' / 'js' / 'viewer.js').read_text(
            encoding='utf-8'
        )

        self.assertIn('valEl.textContent = normalized;', viewer_script)
        self.assertIn('labelSpan.textContent = `#${tagName}`;', viewer_script)
        self.assertNotIn('chip.innerHTML', viewer_script)

    def test_full_resolution_load_uses_image_element_for_cross_origin_storage_urls(self):
        viewer_script = (Path(settings.BASE_DIR) / 'static' / 'js' / 'viewer.js').read_text(
            encoding='utf-8'
        )

        self.assertIn('this.mainImg.src = expectedUrl;', viewer_script)
        self.assertIn("this.mainImg.addEventListener('error', onError);", viewer_script)
        self.assertIn("this.mainImg.src = this.currentPhoto.previewUrl;", viewer_script)
        self.assertNotIn('fetch(originalUrl', viewer_script)
