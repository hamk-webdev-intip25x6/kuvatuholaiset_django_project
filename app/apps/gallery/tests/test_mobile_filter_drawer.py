import io
import pathlib
import re
import tempfile
from PIL import Image
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils.translation import override as translation_override

from gallery.models import Folder, Photo

User = get_user_model()


@override_settings(SECURE_SSL_REDIRECT=False)
class MobileFilterDrawerTemplateAndCssTests(TestCase):
    """Verify mobile filter/controls drawer markup, safe-area support, i18n, and desktop preservation."""

    def setUp(self):
        self.user = User.objects.create_user(username='mobile_user', password='StrongPass!123')
        self.client = Client()
        self.client.force_login(self.user)
        self.folder = Folder.objects.create(owner=self.user, name='MobileAlbum')
        self.index_url = reverse('gallery:index')

    def _create_photo(self, folder, filename):
        img = Image.new('RGB', (48, 48), color=(40, 120, 90))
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
            width=48,
            height=48,
        )

    def test_folder_page_renders_mobile_filter_drawer_and_preserves_desktop_controls(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self._create_photo(self.folder, 'sample.jpg')

                resp = self.client.get(f"{self.index_url}?folder={self.folder.id}")
                self.assertEqual(resp.status_code, 200)
                html = resp.content.decode('utf-8')

                # Viewport enables safe-area-inset env() variables
                self.assertIn('viewport-fit=cover', html)

                # Persistent bottom button + ARIA state attributes
                self.assertIn('id="mobile-filter-toggle-btn"', html)
                self.assertIn('aria-expanded="false"', html)
                self.assertIn('aria-controls="mobile-filter-drawer"', html)

                # Top-entry drawer & backdrop & dedicated close button
                self.assertIn('id="mobile-filter-drawer"', html)
                self.assertIn('id="mobile-filter-drawer-body"', html)
                self.assertIn('id="mobile-filter-close-btn"', html)
                self.assertIn('id="mobile-filter-backdrop"', html)

                # All existing desktop folder-listing controls remain intact
                self.assertIn('id="toolbar-primary"', html)
                self.assertIn('id="toolbar-controls"', html)
                self.assertIn('id="toolbar-secondary"', html)
                self.assertIn('id="gallery-search-form"', html)
                self.assertIn('id="gallery-search-input"', html)
                self.assertIn('id="gallery-search-add-btn"', html)
                self.assertIn('id="gallery-search-scope"', html)
                self.assertIn('id="loupe-lens" aria-hidden="true"', html)
                self.assertIn('id="sort-menu-btn"', html)
                self.assertIn('id="sort-dropdown-menu"', html)
                self.assertIn('id="tab-all-media"', html)
                self.assertIn('id="tab-favourites"', html)
                self.assertIn('id="photo-select-mode-btn"', html)

    def test_lightbox_close_button_has_accessible_label_and_high_contrast_styles(self):
        with translation_override('en'):
            resp = self.client.get(self.index_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'aria-label="Close image viewer"')

        css_path = pathlib.Path(settings.BASE_DIR) / 'static' / 'css' / 'gallery.css'
        css_text = css_path.read_text(encoding='utf-8')
        close_rule = re.search(r'\.lightbox-close-btn\s*\{([^}]+)\}', css_text)
        self.assertIsNotNone(close_rule)
        close_styles = close_rule.group(1)
        self.assertIn('background: var(--lightbox-nav-bg);', close_styles)
        self.assertIn('border: 1px solid var(--lightbox-nav-border);', close_styles)
        self.assertIn('width: 48px;', close_styles)
        self.assertIn('height: 48px;', close_styles)
        self.assertIn('.lightbox-close-btn:focus-visible', css_text)
        self.assertIn('box-shadow: 0 0 0 4px var(--lightbox-nav-bg);', css_text)

    def test_mobile_filter_drawer_css_contract(self):
        css_path = pathlib.Path(settings.BASE_DIR) / 'static' / 'css' / 'gallery.css'
        css_text = css_path.read_text(encoding='utf-8')

        # Hidden on desktop, enabled in <= 768px mobile media query
        self.assertIn('.mobile-filter-drawer', css_text)
        self.assertIn('.toolbar-primary > .toolbar-controls', css_text)
        self.assertIn('.main-content > .toolbar-secondary', css_text)
        self.assertIn('env(safe-area-inset-bottom', css_text)
        self.assertIn('env(safe-area-inset-top', css_text)
        self.assertIn('transform: translateY(-105%)', css_text)
        self.assertIn('transform: translateY(0)', css_text)
        self.assertIn('overflow-y: auto', css_text)
        self.assertIn('.mobile-filter-backdrop.show.is-selecting', css_text)
        self.assertIn('.mobile-filter-drawer.is-selecting .mobile-filter-drawer-header', css_text)
        self.assertIn('.mobile-filter-drawer.is-selecting .toolbar-controls', css_text)
        self.assertIn('.mobile-filter-drawer.is-selecting .gallery-tabs-container', css_text)
        self.assertIn('white-space: nowrap;', css_text)
        self.assertIn('.lightbox-viewport.loupe-active', css_text)
        self.assertIn('.loupe-lens.is-visible', css_text)
        self.assertIn('z-index: 1100;', css_text)
        self.assertIn('z-index: 1101;', css_text)
        self.assertIn('z-index: 1200;', css_text)

    def test_mobile_overlays_scroll_with_touch_and_respect_safe_areas(self):
        css_path = pathlib.Path(settings.BASE_DIR) / 'static' / 'css' / 'gallery.css'
        css_text = css_path.read_text(encoding='utf-8')

        selectors = (
            '.mobile-menu-drawer',
            '.mobile-filter-drawer-body',
            '.modal-backdrop',
            '.modal-card',
            '.lightbox-bottom-bar',
            '.lightbox-info-drawer',
        )
        rules = {}
        for selector in selectors:
            rule = re.search(re.escape(selector) + r'\s*\{([^{}]*)\}', css_text)
            self.assertIsNotNone(rule, selector)
            rules[selector] = rule.group(1)
            self.assertIn('overflow-x: hidden;', rules[selector], selector)
            self.assertIn('overflow-y: auto;', rules[selector], selector)
            self.assertIn('-webkit-overflow-scrolling: touch;', rules[selector], selector)

        safe_area_insets = {
            '.mobile-menu-drawer': ('top', 'right', 'bottom', 'left'),
            '.modal-backdrop': ('top', 'right', 'bottom', 'left'),
            '.modal-card': ('top', 'bottom'),
            '.lightbox-bottom-bar': ('right', 'bottom', 'left'),
            '.lightbox-info-drawer': ('top', 'right', 'bottom', 'left'),
        }
        for selector, insets in safe_area_insets.items():
            for inset in insets:
                self.assertIn(f'env(safe-area-inset-{inset}, 0px)', rules[selector], selector)

        self.assertIn('max-height: 100dvh;', rules['.mobile-menu-drawer'])
        self.assertIn('max-height: calc(100dvh', rules['.modal-card'])
        self.assertIn('max-height: 45dvh;', rules['.lightbox-bottom-bar'])

    def test_mobile_filter_drawer_i18n_translations(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                self._create_photo(self.folder, 'nordic.jpg')

                self.client.post(reverse('set_language'), {'language': 'fi', 'next': '/'})
                resp_fi = self.client.get(f"{self.index_url}?folder={self.folder.id}")
                self.assertContains(resp_fi, 'SUODATTIMET JA SÄÄTIMET')
                self.assertContains(resp_fi, 'SUODATTIMET')
                self.assertContains(resp_fi, 'LAJITTELU')
                filtered_fi = self.client.get(
                    f"{self.index_url}?folder={self.folder.id}&f=black&f=white"
                )
                self.assertContains(filtered_fi, 'SISÄLTÄÄ KAIKKI')
                self.assertContains(filtered_fi, 'Poista suodatin black')

                js_fi = self.client.get(reverse('javascript-catalog')).content.decode('utf-8')
                self.assertIn('SULJE SUODATTIMET', js_fi)

                self.client.post(reverse('set_language'), {'language': 'sv', 'next': '/'})
                resp_sv = self.client.get(f"{self.index_url}?folder={self.folder.id}")
                self.assertContains(resp_sv, 'FILTER OCH KONTROLLER')
                self.assertContains(resp_sv, 'SORTERING')
                filtered_sv = self.client.get(
                    f"{self.index_url}?folder={self.folder.id}&f=black&f=white&match=any"
                )
                self.assertContains(filtered_sv, 'INNEHÅLLER MINST EN')
                self.assertContains(filtered_sv, 'Ta bort filter black')

                js_sv = self.client.get(reverse('javascript-catalog')).content.decode('utf-8')
                self.assertIn('ST\\u00c4NG FILTER', js_sv)
