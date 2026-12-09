import io
from PIL import Image
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from gallery.models import Folder, Photo

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class InternationalizationConfigAndSelectorTests(TestCase):
    """Verify Django i18n configuration, set_language safety, and accessible selectors."""

    def setUp(self):
        self.user = User.objects.create_user(username='i18n_user', password='StrongPass!123')
        self.client = Client()
        self.login_url = reverse('login')
        self.register_url = reverse('register')
        self.index_url = reverse('gallery:index')
        self.set_language_url = reverse('set_language')

    def test_i18n_settings_and_middleware_configured(self):
        self.assertTrue(settings.USE_I18N)
        self.assertEqual(settings.LANGUAGE_CODE, 'en')
        lang_codes = [code for code, _label in settings.LANGUAGES]
        self.assertIn('en', lang_codes)
        self.assertIn('fi', lang_codes)
        self.assertIn('sv', lang_codes)
        self.assertGreater(len(settings.LOCALE_PATHS), 0)

        mw = list(settings.MIDDLEWARE)
        self.assertIn('django.middleware.locale.LocaleMiddleware', mw)
        self.assertLess(
            mw.index('django.contrib.sessions.middleware.SessionMiddleware'),
            mw.index('django.middleware.locale.LocaleMiddleware'),
        )
        self.assertLess(
            mw.index('django.middleware.locale.LocaleMiddleware'),
            mw.index('django.middleware.common.CommonMiddleware'),
        )

    def test_language_selector_present_on_login_register_and_main_navbar(self):
        # 1. Sign-in view
        resp_login = self.client.get(self.login_url)
        self.assertEqual(resp_login.status_code, 200)
        self.assertContains(resp_login, f'action="{self.set_language_url}"')
        self.assertContains(resp_login, 'id="login-lang-select"')
        self.assertContains(resp_login, 'class="lang-globe-icon"')
        self.assertContains(resp_login, 'for="login-lang-select"')
        self.assertContains(resp_login, '<html lang="en"')

        # 2. Registration view
        resp_register = self.client.get(self.register_url)
        self.assertEqual(resp_register.status_code, 200)
        self.assertContains(resp_register, f'action="{self.set_language_url}"')
        self.assertContains(resp_register, 'id="register-lang-select"')
        self.assertContains(resp_register, 'class="lang-globe-icon"')
        self.assertContains(resp_register, 'for="register-lang-select"')

        # 3. Main gallery navbar (desktop + mobile drawer)
        self.client.force_login(self.user)
        resp_gallery = self.client.get(self.index_url)
        self.assertEqual(resp_gallery.status_code, 200)
        self.assertContains(resp_gallery, 'id="header-lang-select"')
        self.assertContains(resp_gallery, 'id="mobile-lang-select"')
        self.assertContains(resp_gallery, 'class="lang-globe-icon"')
        self.assertContains(resp_gallery, 'English (EN)')
        self.assertContains(resp_gallery, 'Suomi (FI)')
        self.assertContains(resp_gallery, 'Svenska (SV)')
        self.assertContains(resp_gallery, 'selected="selected"')

    def test_set_language_requires_csrf_and_blocks_open_redirects(self):
        csrf_client = Client(enforce_csrf_checks=True)
        resp_no_csrf = csrf_client.post(self.set_language_url, {'language': 'fi', 'next': '/'})
        self.assertEqual(resp_no_csrf.status_code, 403)

        # Unsafe external redirect targets must NOT be followed
        for malicious_next in ('https://evil.example/phish', '//evil.example/steal', 'http://127.0.0.1.evil.com/'):
            resp = self.client.post(self.set_language_url, {'language': 'fi', 'next': malicious_next})
            self.assertEqual(resp.status_code, 302)
            self.assertEqual(resp['Location'], '/')

    def test_set_language_preserves_current_page_and_query_params(self):
        self.client.force_login(self.user)
        folder = Folder.objects.create(owner=self.user, name='MyVacation')
        next_path = f"{self.index_url}?folder={folder.id}&q=beach&scope=descendants"

        resp = self.client.post(self.set_language_url, {'language': 'fi', 'next': next_path}, follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertRedirects(resp, next_path)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'fi')
        self.assertContains(resp, '<html lang="fi"')
        self.assertContains(resp, '<option value="fi" selected="selected">')

        # Switch to Swedish and preserve URL
        resp_sv = self.client.post(self.set_language_url, {'language': 'sv', 'next': next_path}, follow=True)
        self.assertRedirects(resp_sv, next_path)
        self.assertEqual(self.client.cookies[settings.LANGUAGE_COOKIE_NAME].value, 'sv')
        self.assertContains(resp_sv, '<html lang="sv"')
        self.assertContains(resp_sv, '<option value="sv" selected="selected">')


@override_settings(SECURE_SSL_REDIRECT=False)
class LocalizationTranslationsAndPluralizationTests(TestCase):
    """Verify translated templates, Python validation/error messages, plurals, JS catalog, and DB isolation."""

    def setUp(self):
        self.user = User.objects.create_user(username='nordic_user', password='StrongPass!123')
        self.client = Client()

    def _create_photo(self, folder, filename):
        img = Image.new('RGB', (64, 64), color=(100, 140, 180))
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        upload = SimpleUploadedFile(filename, buf.getvalue(), content_type='image/jpeg')
        return Photo.objects.create(
            owner=self.user,
            folder=folder,
            original_file=upload,
            original_filename=filename,
            file_format='JPEG',
            file_size=len(buf.getvalue()),
            width=64,
            height=64,
        )

    def test_finnish_and_swedish_translations_across_views_and_errors(self):
        # 1. Finnish login & registration pages
        self.client.post(reverse('set_language'), {'language': 'fi', 'next': '/'})
        resp_login_fi = self.client.get(reverse('login'))
        self.assertContains(resp_login_fi, 'Kirjaudu yksityiseen kuvatyötilaasi')
        self.assertContains(resp_login_fi, 'Käyttäjänimi')
        self.assertContains(resp_login_fi, 'Salasana')
        self.assertContains(resp_login_fi, 'KIRJAUDU SISÄÄN')

        resp_reg_fi = self.client.get(reverse('register'))
        self.assertContains(resp_reg_fi, 'Luo tili')
        self.assertContains(resp_reg_fi, 'LUO TILI')

        # Authenticated Finnish gallery & validation error
        self.client.force_login(self.user)
        resp_gallery_fi = self.client.get(reverse('gallery:index'))
        self.assertContains(resp_gallery_fi, 'KIRJASTO')
        self.assertContains(resp_gallery_fi, 'KANSIOT')
        self.assertContains(resp_gallery_fi, 'UUSI KANSIO')
        self.assertContains(resp_gallery_fi, 'LÄHETÄ TIEDOSTOT')
        self.assertContains(resp_gallery_fi, 'Enintään 30 tiedostoa latausta kohden')

        resp_bad_folder_fi = self.client.post(
            reverse('gallery:folder_create'),
            {'name': ''},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_bad_folder_fi.status_code, 400)
        self.assertEqual(resp_bad_folder_fi.json()['error'], 'Anna kelvollinen kansion nimi.')

        # 2. Switch to Swedish
        self.client.post(reverse('set_language'), {'language': 'sv', 'next': '/'})
        resp_gallery_sv = self.client.get(reverse('gallery:index'))
        self.assertContains(resp_gallery_sv, 'BIBLIOTEK')
        self.assertContains(resp_gallery_sv, 'MAPPAR')
        self.assertContains(resp_gallery_sv, 'NY MAPP')
        self.assertContains(resp_gallery_sv, 'LADDA UPP FILER')
        self.assertContains(resp_gallery_sv, 'Högst 30 filer per uppladdning')

        resp_bad_upload_sv = self.client.post(
            reverse('gallery:photo_upload'),
            {},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_bad_upload_sv.status_code, 400)
        self.assertEqual(resp_bad_upload_sv.json()['error'], 'Inga filer valda för uppladdning.')

    def test_photo_count_pluralization_in_english_finnish_and_swedish(self):
        self.client.force_login(self.user)
        parent = Folder.objects.create(owner=self.user, name='AlbumOne')
        child = Folder.objects.create(owner=self.user, name='SubAlbum', parent=parent)
        self._create_photo(child, 'photo_01.jpg')

        # 1 photo (singular) in EN, FI, SV
        for lang, expected_singular in [('en', '1 photo'), ('fi', '1 kuva'), ('sv', '1 foto')]:
            self.client.post(reverse('set_language'), {'language': lang, 'next': '/'})
            resp = self.client.get(f"{reverse('gallery:index')}?folder={parent.id}")
            self.assertContains(resp, expected_singular)

        # Add 9 more photos -> 10 photos (plural) in EN, FI, SV
        for i in range(2, 11):
            self._create_photo(child, f'photo_{i:02d}.jpg')

        for lang, expected_plural in [('en', '10 photos'), ('fi', '10 kuvaa'), ('sv', '10 foton')]:
            self.client.post(reverse('set_language'), {'language': lang, 'next': '/'})
            resp = self.client.get(f"{reverse('gallery:index')}?folder={parent.id}")
            self.assertContains(resp, expected_plural)

    def test_user_defined_names_are_never_translated(self):
        self.client.force_login(self.user)
        # User defines folder & file names that happen to look like UI words
        folder = Folder.objects.create(owner=self.user, name='Folders')
        self._create_photo(folder, 'Library_Upload_Test.jpg')

        self.client.post(reverse('set_language'), {'language': 'fi', 'next': '/'})
        resp = self.client.get(f"{reverse('gallery:index')}?folder={folder.id}")
        self.assertContains(resp, 'Library_Upload_Test.jpg')
        # Sidebar/folder name preserves exact user string 'Folders' alongside translated UI labels
        self.assertContains(resp, '>Folders<')
        self.assertContains(resp, 'KIRJASTO')

    def test_javascript_catalog_serves_translated_strings(self):
        self.client.post(reverse('set_language'), {'language': 'fi', 'next': '/'})
        resp_fi = self.client.get(reverse('javascript-catalog'))
        self.assertEqual(resp_fi.status_code, 200)
        body_fi = resp_fi.content.decode('utf-8')
        self.assertIn('UPLOADING...', body_fi)
        self.assertIn('L\\u00c4HETET\\u00c4\\u00c4N...', body_fi)
        self.assertIn('Voit ladata kerralla enint\\u00e4\\u00e4n', body_fi)
        self.assertIn('1 kuva', body_fi)
        self.assertIn('%(count)s kuvaa', body_fi)

        self.client.post(reverse('set_language'), {'language': 'sv', 'next': '/'})
        resp_sv = self.client.get(reverse('javascript-catalog'))
        self.assertEqual(resp_sv.status_code, 200)
        body_sv = resp_sv.content.decode('utf-8')
        self.assertIn('LADDAR UPP...', body_sv)
        self.assertIn('Du kan ladda upp h\\u00f6gst', body_sv)
        self.assertIn('1 foto', body_sv)
        self.assertIn('%(count)s foton', body_sv)
