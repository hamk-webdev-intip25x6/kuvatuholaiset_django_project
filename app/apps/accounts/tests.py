import io
import json
import os
import tempfile
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.forms import ThemePreferenceForm
from accounts.models import UserPreference, UserProfile
from gallery.models import Folder, Photo, Tag


class UserThemePreferenceTests(TestCase):
    def setUp(self):
        User = get_user_model()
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



class AccountSettingsTests(TestCase):
    def setUp(self):
        cache.clear()
        self.UserModel = get_user_model()
        self.password = 'ComplexPass987!'
        self.user_a = self.UserModel.objects.create_user(username='alice', password=self.password)
        self.user_b = self.UserModel.objects.create_user(username='bob', password=self.password)
        self.client_a = Client()
        self.client_b = Client()
        self.assertTrue(self.client_a.login(username='alice', password=self.password))
        self.assertTrue(self.client_b.login(username='bob', password=self.password))

        self.settings_url = reverse('account_settings')
        self.username_url = reverse('account_change_username')
        self.password_url = reverse('account_change_password')
        self.picture_url = reverse('account_update_picture')
        self.remove_picture_url = reverse('account_remove_picture')
        self.delete_url = reverse('account_delete')
        self.login_url = reverse('login')

    def _make_image_upload(self, filename='avatar.png', fmt='PNG', size=(128, 128), content_type='image/png'):
        img = Image.new('RGB', size, color='teal')
        buf = io.BytesIO()
        img.save(buf, format=fmt)
        buf.seek(0)
        return SimpleUploadedFile(filename, buf.read(), content_type=content_type)

    def test_settings_page_access_and_permission_boundaries(self):
        anon = Client()
        for url in [self.settings_url, self.delete_url]:
            resp = anon.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn(self.login_url, resp.url)

        for url in [self.username_url, self.password_url, self.picture_url, self.remove_picture_url, self.delete_url]:
            resp = anon.post(url, {})
            self.assertEqual(resp.status_code, 302)
            self.assertIn(self.login_url, resp.url)

        # GET on POST-only action endpoints returns 405
        for url in [self.username_url, self.password_url, self.picture_url, self.remove_picture_url]:
            resp = self.client_a.get(url)
            self.assertEqual(resp.status_code, 405)

        # CSRF check enforced
        csrf_client = Client(enforce_csrf_checks=True)
        self.assertTrue(csrf_client.login(username='alice', password=self.password))
        resp_no_csrf = csrf_client.post(self.username_url, {'username': 'alice_new'})
        self.assertEqual(resp_no_csrf.status_code, 403)

        # Authenticated settings page and gallery link render cleanly
        resp_settings = self.client_a.get(self.settings_url)
        self.assertEqual(resp_settings.status_code, 200)
        self.assertContains(resp_settings, 'CHANGE USERNAME')
        self.assertContains(resp_settings, 'CHANGE PASSWORD')
        self.assertContains(resp_settings, 'PROFILE PICTURE')
        self.assertContains(resp_settings, 'DELETE ACCOUNT')

        resp_gallery = self.client_a.get(reverse('gallery:index'))
        self.assertContains(resp_gallery, self.settings_url)
        self.assertNotContains(resp_gallery, 'class="scrollable-page"')

        # Settings & delete confirmation pages opt into document-level vertical scrolling
        self.assertContains(resp_settings, 'class="scrollable-page"')
        self.assertContains(resp_settings, 'id="request-delete-account-link"')
        resp_delete = self.client_a.get(self.delete_url)
        self.assertEqual(resp_delete.status_code, 200)
        self.assertContains(resp_delete, 'class="scrollable-page"')

    def test_change_username_success_and_validation(self):
        # Success
        resp = self.client_a.post(self.username_url, {'username': 'alice_studio'}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.user_a.refresh_from_db()
        self.assertEqual(self.user_a.username, 'alice_studio')
        self.assertContains(resp, 'alice_studio')

        # Reject duplicate (case-insensitive) against another user
        resp_dup = self.client_a.post(self.username_url, {'username': 'BOB'})
        self.assertEqual(resp_dup.status_code, 200)
        self.assertContains(resp_dup, 'already taken')
        self.user_a.refresh_from_db()
        self.assertEqual(self.user_a.username, 'alice_studio')

        # Reject unchanged, empty, and invalid characters
        for bad_name in ['alice_studio', '', '   ', 'invalid name!']:
            resp_bad = self.client_a.post(self.username_url, {'username': bad_name})
            self.assertEqual(resp_bad.status_code, 200)
            self.user_a.refresh_from_db()
            self.assertEqual(self.user_a.username, 'alice_studio')

    def test_change_password_keeps_session_and_enforces_django_validators(self):
        # Reject wrong old password
        resp_wrong = self.client_a.post(self.password_url, {
            'old_password': 'WrongPassword1!',
            'new_password1': 'BrandNewStrong99!',
            'new_password2': 'BrandNewStrong99!',
        })
        self.assertEqual(resp_wrong.status_code, 200)
        self.assertContains(resp_wrong, 'incorrect')

        # Reject weak / numeric / short / common / username-similar / mismatched passwords via Django validators
        for p1, p2 in [
            ('short1', 'short1'),
            ('123456789', '123456789'),
            ('password', 'password'),
            ('alice123', 'alice123'),
            ('BrandNewStrong99!', 'MismatchStrong99!'),
        ]:
            resp_weak = self.client_a.post(self.password_url, {
                'old_password': self.password,
                'new_password1': p1,
                'new_password2': p2,
            })
            self.assertEqual(resp_weak.status_code, 200)
            self.user_a.refresh_from_db()
            self.assertTrue(self.user_a.check_password(self.password))

        # Successful password change preserves authenticated session
        new_pw = 'BrandNewStudio99!'
        resp_ok = self.client_a.post(self.password_url, {
            'old_password': self.password,
            'new_password1': new_pw,
            'new_password2': new_pw,
        }, follow=True)
        self.assertEqual(resp_ok.status_code, 200)
        self.assertContains(resp_ok, 'password has been changed')

        # Still logged in without re-login
        resp_still_auth = self.client_a.get(self.settings_url)
        self.assertEqual(resp_still_auth.status_code, 200)
        self.assertEqual(int(self.client_a.session.get('_auth_user_id')), self.user_a.id)

        # Verify new password works and old password no longer works
        fresh_client = Client()
        self.assertFalse(fresh_client.login(username='alice', password=self.password))
        self.assertTrue(fresh_client.login(username='alice', password=new_pw))

    def test_profile_picture_upload_replace_remove_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                # Upload PNG avatar
                avatar1 = self._make_image_upload('first.png', fmt='PNG', size=(200, 200), content_type='image/png')
                resp1 = self.client_a.post(self.picture_url, {'profile_picture': avatar1}, follow=True)
                self.assertEqual(resp1.status_code, 200)
                profile = UserProfile.objects.get(user=self.user_a)
                self.assertTrue(profile.profile_picture.name.startswith(f"users/{self.user_a.id}/profile/"))
                first_name = profile.profile_picture.name
                storage = profile.profile_picture.storage
                self.assertTrue(storage.exists(first_name))

                # Owner can fetch avatar via protected media serve; User B gets 404
                media_url = profile.profile_picture.url
                resp_media = self.client_a.get(media_url)
                self.assertEqual(resp_media.status_code, 200)
                resp_media.close()
                self.assertEqual(self.client_b.get(media_url).status_code, 404)

                # Replace with new JPEG avatar and confirm old file is deleted from storage
                avatar2 = self._make_image_upload('second.jpg', fmt='JPEG', size=(640, 480), content_type='image/jpeg')
                resp2 = self.client_a.post(self.picture_url, {'profile_picture': avatar2}, follow=True)
                self.assertEqual(resp2.status_code, 200)
                profile.refresh_from_db()
                second_name = profile.profile_picture.name
                self.assertNotEqual(first_name, second_name)
                self.assertFalse(storage.exists(first_name))
                self.assertTrue(storage.exists(second_name))

                # Remove profile picture
                resp_rem = self.client_a.post(self.remove_picture_url, follow=True)
                self.assertEqual(resp_rem.status_code, 200)
                profile.refresh_from_db()
                self.assertFalse(bool(profile.profile_picture))
                self.assertFalse(storage.exists(second_name))

    def test_profile_picture_upload_rejections(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                # 1. Spoofed .jpg filename and image/jpeg MIME type containing non-image payload
                spoofed = SimpleUploadedFile('evil.jpg', b'<html><script>alert(1)</script></html>', content_type='image/jpeg')
                resp_spoof = self.client_a.post(self.picture_url, {'profile_picture': spoofed})
                self.assertEqual(resp_spoof.status_code, 200)
                self.assertFalse(UserProfile.objects.filter(user=self.user_a, profile_picture__gt='').exists())

                # 2. Disallowed extension (.svg / .gif)
                bad_ext = self._make_image_upload('anim.gif', fmt='GIF', size=(100, 100), content_type='image/gif')
                resp_ext = self.client_a.post(self.picture_url, {'profile_picture': bad_ext})
                self.assertEqual(resp_ext.status_code, 200)
                self.assertContains(resp_ext, 'Unsupported image extension')

                # 3. Too small dimensions (< 32x32)
                tiny = self._make_image_upload('tiny.png', fmt='PNG', size=(16, 16), content_type='image/png')
                resp_tiny = self.client_a.post(self.picture_url, {'profile_picture': tiny})
                self.assertEqual(resp_tiny.status_code, 200)
                self.assertContains(resp_tiny, 'at least 32x32')

                # 4. Too large dimensions (> 4096x4096)
                huge = self._make_image_upload('huge.png', fmt='PNG', size=(4100, 100), content_type='image/png')
                resp_huge = self.client_a.post(self.picture_url, {'profile_picture': huge})
                self.assertEqual(resp_huge.status_code, 200)
                self.assertContains(resp_huge, 'must not exceed 4096x4096')

                # 5. Oversized payload (> 5 MB)
                oversized = SimpleUploadedFile('big.jpg', b'\xff\xd8\xff' + (b'0' * (5 * 1024 * 1024 + 10)), content_type='image/jpeg')
                resp_big = self.client_a.post(self.picture_url, {'profile_picture': oversized})
                self.assertEqual(resp_big.status_code, 200)
                self.assertContains(resp_big, '5 MB or smaller')

    def test_account_deletion_confirmation_reauth_and_hard_delete_cascade(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                # Seed dependent objects: preference, profile picture, nested folders, photo, tag
                UserPreference.objects.create(user=self.user_a, theme='light')
                avatar = self._make_image_upload('avatar.jpg', fmt='JPEG', size=(120, 120), content_type='image/jpeg')
                self.client_a.post(self.picture_url, {'profile_picture': avatar})
                profile = UserProfile.objects.get(user=self.user_a)
                avatar_name = profile.profile_picture.name
                avatar_storage = profile.profile_picture.storage

                root_folder = Folder.objects.create(owner=self.user_a, name='Root')
                child_folder = Folder.objects.create(owner=self.user_a, name='Child', parent=root_folder)
                tag = Tag.objects.create(owner=self.user_a, name='portrait')
                photo_file = self._make_image_upload('pic.jpg', fmt='JPEG', size=(100, 100), content_type='image/jpeg')
                photo = Photo.objects.create(
                    owner=self.user_a,
                    folder=child_folder,
                    original_file=photo_file,
                    original_filename='pic.jpg',
                    file_format='JPEG',
                    file_size=100,
                    width=100,
                    height=100,
                )
                photo.tags.add(tag)
                photo_name = photo.original_file.name
                photo_storage = photo.original_file.storage
                self.assertTrue(avatar_storage.exists(avatar_name))
                self.assertTrue(photo_storage.exists(photo_name))

                # Step 1: GET separate confirmation screen
                resp_confirm_page = self.client_a.get(self.delete_url)
                self.assertEqual(resp_confirm_page.status_code, 200)
                self.assertContains(resp_confirm_page, 'Confirm Account Deletion')

                # Missing confirmation checkbox -> rejected
                resp_no_check = self.client_a.post(self.delete_url, {
                    'current_password': self.password,
                    'confirm_username': 'alice',
                })
                self.assertEqual(resp_no_check.status_code, 200)
                self.assertTrue(self.UserModel.objects.filter(id=self.user_a.id).exists())

                # Wrong confirmation username -> rejected
                resp_wrong_user = self.client_a.post(self.delete_url, {
                    'current_password': self.password,
                    'confirm_username': 'wrongname',
                    'confirm_delete': 'on',
                })
                self.assertEqual(resp_wrong_user.status_code, 200)
                self.assertTrue(self.UserModel.objects.filter(id=self.user_a.id).exists())

                # Wrong current password -> rejected
                resp_wrong_pw = self.client_a.post(self.delete_url, {
                    'current_password': 'NotThePassword1!',
                    'confirm_username': 'alice',
                    'confirm_delete': 'on',
                })
                self.assertEqual(resp_wrong_pw.status_code, 200)
                self.assertTrue(self.UserModel.objects.filter(id=self.user_a.id).exists())

                # Valid confirmation + reauth performs hard deletion & cleanup
                user_a_id = self.user_a.id
                resp_deleted = self.client_a.post(self.delete_url, {
                    'current_password': self.password,
                    'confirm_username': 'alice',
                    'confirm_delete': 'on',
                }, follow=True)
                self.assertEqual(resp_deleted.status_code, 200)
                self.assertRedirects(resp_deleted, self.login_url)
                self.assertFalse(self.UserModel.objects.filter(id=user_a_id).exists())
                self.assertFalse(UserPreference.objects.filter(user_id=user_a_id).exists())
                self.assertFalse(UserProfile.objects.filter(user_id=user_a_id).exists())
                self.assertFalse(Folder.objects.filter(owner_id=user_a_id).exists())
                self.assertFalse(Photo.objects.filter(owner_id=user_a_id).exists())
                self.assertFalse(Tag.objects.filter(owner_id=user_a_id).exists())
                self.assertFalse(avatar_storage.exists(avatar_name))
                self.assertFalse(photo_storage.exists(photo_name))

                # User B remains completely unaffected
                self.assertTrue(self.UserModel.objects.filter(id=self.user_b.id).exists())

    def test_rate_limiting_on_repeated_failed_password_attempts(self):
        for _ in range(5):
            resp = self.client_a.post(self.password_url, {
                'old_password': 'WrongPassword!',
                'new_password1': 'ValidNewPass99!',
                'new_password2': 'ValidNewPass99!',
            })
            self.assertEqual(resp.status_code, 200)

        resp_limited = self.client_a.post(self.password_url, {
            'old_password': self.password,
            'new_password1': 'ValidNewPass99!',
            'new_password2': 'ValidNewPass99!',
        })
        self.assertEqual(resp_limited.status_code, 429)


class CustomUserModelTests(TestCase):
    def test_user_model_has_no_email_field(self):
        User = get_user_model()
        field_names = [f.name for f in User._meta.get_fields()]
        self.assertEqual(User._meta.label, 'accounts.User')
        self.assertNotIn('email', field_names)
        self.assertNotIn('first_name', field_names)
        self.assertNotIn('last_name', field_names)
        self.assertEqual(User.USERNAME_FIELD, 'username')
        self.assertEqual(User.REQUIRED_FIELDS, [])

    def test_register_and_superuser_creation_without_email(self):
        User = get_user_model()
        client = Client()
        register_url = reverse('register')

        resp_get = client.get(register_url)
        self.assertEqual(resp_get.status_code, 200)
        self.assertNotContains(resp_get, 'name="email"')

        resp_post = client.post(register_url, {
            'username': 'noemailuser',
            'password1': 'StrongUserPass123!',
            'password2': 'StrongUserPass123!',
        })
        self.assertEqual(resp_post.status_code, 302)
        self.assertTrue(User.objects.filter(username='noemailuser').exists())

        admin_user = User.objects.create_superuser(username='rootadmin', password='AdminPassword123!')
        self.assertTrue(admin_user.is_staff)
        self.assertTrue(admin_user.is_superuser)

        admin_client = Client()
        self.assertTrue(admin_client.login(username='rootadmin', password='AdminPassword123!'))
        resp_admin_list = admin_client.get(reverse('admin:accounts_user_changelist'))
        self.assertEqual(resp_admin_list.status_code, 200)
        resp_admin_add = admin_client.get(reverse('admin:accounts_user_add'))
        self.assertEqual(resp_admin_add.status_code, 200)
        self.assertNotContains(resp_admin_add, 'name="email"')
        resp_admin_change = admin_client.get(reverse('admin:accounts_user_change', args=[admin_user.id]))
        self.assertEqual(resp_admin_change.status_code, 200)
        self.assertNotContains(resp_admin_change, 'name="email"')

    def test_branding_svg_logo_favicon_and_new_theme_classes(self):
        client = Client()
        login_resp = client.get(reverse('login'))
        self.assertEqual(login_resp.status_code, 200)
        self.assertContains(login_resp, 'rel="icon" type="image/svg+xml"')
        self.assertContains(login_resp, 'img/logo.svg')
        self.assertContains(login_resp, 'class="brand-logo auth-logo"')
        self.assertContains(login_resp, 'btn-solid-accent')
        self.assertNotContains(login_resp, 'brand-badge')
        self.assertNotContains(login_resp, 'btn-solid-amber')

        User = get_user_model()
        user = User.objects.create_user(username='branduser', password='Password123!')
        self.assertTrue(client.login(username='branduser', password='Password123!'))

        for url in [reverse('gallery:index'), reverse('account_settings')]:
            resp = client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertContains(resp, 'rel="icon" type="image/svg+xml"')
            self.assertContains(resp, 'img/logo.svg')
            self.assertNotContains(resp, 'brand-badge')
            self.assertNotContains(resp, 'btn-solid-amber')
            self.assertNotContains(resp, 'btn-outline-amber')


class AdminBrandingTests(TestCase):
    """Verify Django admin site branding matches Sane Gallery without altering admin behavior."""

    def test_admin_site_branding_properties(self):
        from django.contrib import admin

        self.assertEqual(str(admin.site.site_header), 'Sane Gallery')
        self.assertEqual(str(admin.site.site_title), 'Sane Gallery Admin')
        self.assertEqual(str(admin.site.index_title), 'Sane Gallery Administration')

    def test_admin_login_and_index_render_gallery_branding(self):
        client = Client()
        login_resp = client.get(reverse('admin:login'))
        self.assertEqual(login_resp.status_code, 200)
        self.assertContains(login_resp, 'Sane Gallery')
        self.assertContains(login_resp, 'Sane Gallery Admin')
        self.assertNotContains(login_resp, 'Django administration')
        self.assertNotContains(login_resp, 'Django site admin')

        User = get_user_model()
        superuser = User.objects.create_superuser(username='adminbrand', password='AdminPassword123!')
        self.assertTrue(client.login(username='adminbrand', password='AdminPassword123!'))

        index_resp = client.get(reverse('admin:index'))
        self.assertEqual(index_resp.status_code, 200)
        self.assertContains(index_resp, 'Sane Gallery')
        self.assertContains(index_resp, 'Sane Gallery Administration')
        self.assertContains(index_resp, '<title>Sane Gallery Administration | Sane Gallery Admin</title>')
        self.assertNotContains(index_resp, 'Django administration')
        self.assertNotContains(index_resp, 'Django site admin')

    def test_existing_admin_registrations_and_permissions_preserved(self):
        from django.contrib import admin
        from django.contrib.auth.models import Group
        from accounts.models import UserPreference, UserProfile

        User = get_user_model()
        for model in (User, UserPreference, UserProfile, Group):
            self.assertTrue(admin.site.is_registered(model))

        regular_user = User.objects.create_user(username='nonstaffbrand', password='UserPassword123!')
        client = Client()
        self.assertTrue(client.login(username='nonstaffbrand', password='UserPassword123!'))
        resp_nonstaff = client.get(reverse('admin:index'))
        self.assertEqual(resp_nonstaff.status_code, 302)
        self.assertIn(reverse('admin:login'), resp_nonstaff.url)


class UsernameLengthLimitTests(TestCase):
    """Verify the 25-character username limit across registration, settings, admin, and model."""

    def test_model_field_max_length_is_25(self):
        from django.core.exceptions import ValidationError

        User = get_user_model()
        username_field = User._meta.get_field('username')
        self.assertEqual(username_field.max_length, 25)
        self.assertIn('25 characters or fewer', str(username_field.help_text))

        valid_user = User(username='a' * 25)
        valid_user.set_password('StrongPass123!')
        valid_user.full_clean()

        invalid_user = User(username='a' * 26)
        invalid_user.set_password('StrongPass123!')
        with self.assertRaises(ValidationError) as ctx:
            invalid_user.full_clean()
        self.assertIn('username', ctx.exception.message_dict)

    def test_registration_accepts_25_chars_and_rejects_26_chars(self):
        User = get_user_model()
        client = Client()
        register_url = reverse('register')

        # HTML maxlength and help text rendered on registration form
        resp_get = client.get(register_url)
        self.assertEqual(resp_get.status_code, 200)
        self.assertContains(resp_get, 'maxlength="25"')
        self.assertContains(resp_get, '25 characters or fewer')

        # Exactly 25 characters is accepted
        username_25 = 'u' * 25
        resp_ok = client.post(register_url, {
            'username': username_25,
            'password1': 'StrongUserPass123!',
            'password2': 'StrongUserPass123!',
        })
        self.assertEqual(resp_ok.status_code, 302)
        self.assertTrue(User.objects.filter(username=username_25).exists())

        # 26 characters is rejected server-side with clear validation error
        client.logout()
        username_26 = 'v' * 26
        resp_too_long = client.post(register_url, {
            'username': username_26,
            'password1': 'StrongUserPass123!',
            'password2': 'StrongUserPass123!',
        })
        self.assertEqual(resp_too_long.status_code, 200)
        self.assertFalse(User.objects.filter(username=username_26).exists())
        self.assertContains(resp_too_long, 'at most 25 characters')

    def test_registration_preserves_uniqueness_and_format_validation(self):
        User = get_user_model()
        User.objects.create_user(username='existing_user', password='StrongUserPass123!')
        client = Client()
        register_url = reverse('register')

        resp_dup = client.post(register_url, {
            'username': 'existing_user',
            'password1': 'StrongUserPass123!',
            'password2': 'StrongUserPass123!',
        })
        self.assertEqual(resp_dup.status_code, 200)
        self.assertContains(resp_dup, 'already exists')

        resp_bad_chars = client.post(register_url, {
            'username': 'bad user!',
            'password1': 'StrongUserPass123!',
            'password2': 'StrongUserPass123!',
        })
        self.assertEqual(resp_bad_chars.status_code, 200)
        self.assertContains(resp_bad_chars, 'Enter a valid username')
        self.assertFalse(User.objects.filter(username='bad user!').exists())

    def test_username_change_accepts_25_chars_and_rejects_26_chars(self):
        User = get_user_model()
        user = User.objects.create_user(username='short_user', password='StrongUserPass123!')
        other = User.objects.create_user(username='taken_name', password='StrongUserPass123!')
        client = Client()
        self.assertTrue(client.login(username='short_user', password='StrongUserPass123!'))

        # Settings template renders maxlength="25"
        resp_settings = client.get(reverse('account_settings'))
        self.assertEqual(resp_settings.status_code, 200)
        self.assertContains(resp_settings, 'maxlength="25"')

        change_url = reverse('account_change_username')

        # 26 characters rejected server-side with useful error
        resp_long = client.post(change_url, {'username': 'x' * 26})
        self.assertEqual(resp_long.status_code, 200)
        self.assertContains(resp_long, 'at most 25 characters')
        user.refresh_from_db()
        self.assertEqual(user.username, 'short_user')

        # Existing uniqueness (case-insensitive) and format validation still work
        resp_dup = client.post(change_url, {'username': other.username.upper()})
        self.assertEqual(resp_dup.status_code, 200)
        self.assertContains(resp_dup, 'already taken')

        resp_invalid = client.post(change_url, {'username': 'bad name!'})
        self.assertEqual(resp_invalid.status_code, 200)
        self.assertContains(resp_invalid, 'Enter a valid username')

        # Exactly 25 characters is accepted
        username_25 = 'n' * 25
        resp_ok = client.post(change_url, {'username': username_25}, follow=True)
        self.assertEqual(resp_ok.status_code, 200)
        user.refresh_from_db()
        self.assertEqual(user.username, username_25)

    def test_login_template_and_admin_forms_enforce_25_char_limit(self):
        from accounts.forms import CustomAdminUserCreationForm, CustomUserChangeForm

        client = Client()
        resp_login = client.get(reverse('login'))
        self.assertEqual(resp_login.status_code, 200)
        self.assertContains(resp_login, 'maxlength="25"')

        User = get_user_model()
        superuser = User.objects.create_superuser(username='root_checker', password='AdminPassword123!')
        self.assertTrue(client.login(username='root_checker', password='AdminPassword123!'))

        resp_admin_add = client.get(reverse('admin:accounts_user_add'))
        self.assertEqual(resp_admin_add.status_code, 200)
        self.assertContains(resp_admin_add, 'maxlength="25"')

        add_form_ok = CustomAdminUserCreationForm(data={
            'username': 'a' * 25,
            'password1': 'StrongUserPass123!',
            'password2': 'StrongUserPass123!',
        })
        self.assertTrue(add_form_ok.is_valid(), add_form_ok.errors)

        add_form_bad = CustomAdminUserCreationForm(data={
            'username': 'a' * 26,
            'password1': 'StrongUserPass123!',
            'password2': 'StrongUserPass123!',
        })
        self.assertFalse(add_form_bad.is_valid())
        self.assertIn('username', add_form_bad.errors)
        self.assertIn('25', str(add_form_bad.errors['username']))

        change_form_bad = CustomUserChangeForm(instance=superuser, data={'username': 'b' * 26})
        self.assertFalse(change_form_bad.is_valid())
        self.assertIn('username', change_form_bad.errors)
        self.assertIn('25', str(change_form_bad.errors['username']))
