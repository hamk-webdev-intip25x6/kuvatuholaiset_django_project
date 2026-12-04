import io
from datetime import timedelta
from urllib.parse import parse_qs
from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from PIL import Image

from gallery.models import Folder, Photo, Tag

User = get_user_model()


class SortingAndFilteringTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='tester', password='Password123!')
        self.client = Client()
        self.client.login(username='tester', password='Password123!')
        self.folder = Folder.objects.create(owner=self.user, name='MainFolder')

        # Create tag
        self.tag_nature = Tag.objects.create(owner=self.user, name='nature')
        self.tag_car = Tag.objects.create(owner=self.user, name='car')

        now = timezone.now()

        # Dummy upload helper
        def make_photo(filename, size, is_fav, date_created, metadata_date, tags, desc=""):
            img = Image.new('RGB', (100, 100))
            buf = io.BytesIO()
            img.save(buf, format='JPEG')
            buf.seek(0)
            f = SimpleUploadedFile(filename, buf.read(), content_type="image/jpeg")
            p = Photo.objects.create(
                owner=self.user,
                folder=self.folder,
                original_file=f,
                original_filename=filename,
                file_format='JPEG',
                file_size=size,
                width=100,
                height=100,
                is_favourite=is_fav,
                date_created=date_created,
                metadata_date=metadata_date,
                description=desc,
            )
            for t in tags:
                p.tags.add(t)
            return p

        self.p1 = make_photo('alpha.jpg', 100, True, now - timedelta(days=3), now - timedelta(days=10), [self.tag_car], "Fast red drift racer")
        self.p2 = make_photo('beta.jpg', 500, False, now - timedelta(days=1), now - timedelta(days=2), [self.tag_nature], "Mountain landscape sunset")
        self.p3 = make_photo('gamma.jpg', 300, True, now - timedelta(days=2), None, [self.tag_car, self.tag_nature], "Track day event")

    def test_search_by_filename(self):
        resp = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&q=alpha")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context['photos']), 1)
        self.assertEqual(resp.context['photos'][0].original_filename, 'alpha.jpg')

    def test_search_by_description(self):
        resp = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&q=drift")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context['photos']), 1)
        self.assertEqual(resp.context['photos'][0].original_filename, 'alpha.jpg')

    def test_search_by_tag(self):
        resp = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&q=nature")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context['photos']), 2)

    def test_multiple_search_filters_support_all_and_any_matching(self):
        base_url = reverse('gallery:index')
        params = f'folder={self.folder.id}&f=car&f=nature'

        all_resp = self.client.get(f'{base_url}?{params}&match=all')
        self.assertEqual(all_resp.status_code, 200)
        self.assertEqual(
            [photo.original_filename for photo in all_resp.context['photos']],
            ['gamma.jpg'],
        )

        any_resp = self.client.get(f'{base_url}?{params}&match=any')
        self.assertEqual(any_resp.status_code, 200)
        self.assertEqual(
            {photo.original_filename for photo in any_resp.context['photos']},
            {'alpha.jpg', 'beta.jpg', 'gamma.jpg'},
        )
        self.assertEqual(len(any_resp.context['active_filter_chips']), 2)

        remove_first = parse_qs(any_resp.context['active_filter_chips'][0]['remove_query'])
        remove_second = parse_qs(any_resp.context['active_filter_chips'][1]['remove_query'])
        self.assertEqual(remove_first['f'], ['nature'])
        self.assertEqual(remove_first['match'], ['any'])
        self.assertEqual(remove_second['f'], ['car'])
        self.assertEqual(remove_second['match'], ['any'])

        clear_params = parse_qs(any_resp.context['clear_search_query'])
        self.assertNotIn('f', clear_params)
        self.assertNotIn('match', clear_params)
        self.assertEqual(clear_params['folder'], [str(self.folder.id)])

    def test_search_filter_controls_are_rendered(self):
        response = self.client.get(
            f'{reverse("gallery:index")}?folder={self.folder.id}&f=car&f=nature'
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="gallery-search-add-btn"')
        self.assertContains(response, 'id="gallery-filter-match"')
        self.assertContains(response, 'id="gallery-filters-clear-btn"')
        self.assertContains(response, 'class="filter-chip"')

    def test_filter_favourite(self):
        resp = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&favourite=1")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.context['photos']), 2)
        for p in resp.context['photos']:
            self.assertTrue(p.is_favourite)

    def test_sort_by_name_asc_and_desc(self):
        # Ascending
        resp_asc = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&sort=name&direction=asc")
        names_asc = [p.original_filename for p in resp_asc.context['photos']]
        self.assertEqual(names_asc, ['alpha.jpg', 'beta.jpg', 'gamma.jpg'])

        # Descending
        resp_desc = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&sort=name&direction=desc")
        names_desc = [p.original_filename for p in resp_desc.context['photos']]
        self.assertEqual(names_desc, ['gamma.jpg', 'beta.jpg', 'alpha.jpg'])

    def test_sort_by_size(self):
        # Ascending
        resp_asc = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&sort=size&direction=asc")
        sizes_asc = [p.file_size for p in resp_asc.context['photos']]
        self.assertEqual(sizes_asc, [100, 300, 500])

        # Descending
        resp_desc = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&sort=size&direction=desc")
        sizes_desc = [p.file_size for p in resp_desc.context['photos']]
        self.assertEqual(sizes_desc, [500, 300, 100])

    def test_sort_by_date_created(self):
        resp_asc = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&sort=date_created&direction=asc")
        names_asc = [p.original_filename for p in resp_asc.context['photos']]
        self.assertEqual(names_asc, ['alpha.jpg', 'gamma.jpg', 'beta.jpg'])

    def test_sort_by_metadata_date(self):
        resp_asc = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&sort=metadata_date&direction=asc")
        self.assertEqual(resp_asc.status_code, 200)
        # alpha.jpg has oldest metadata date
        self.assertEqual(resp_asc.context['photos'][0].original_filename, 'alpha.jpg')

    def test_tabs_counts_and_rendering(self):
        # When viewing the chosen folder
        resp = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['tab_all_count'], 3)
        self.assertEqual(resp.context['tab_fav_count'], 2)
        self.assertContains(resp, 'id="tab-all-media"')
        self.assertContains(resp, 'id="tab-favourites"')
        self.assertContains(resp, 'photo-card-fav-btn')
        self.assertContains(resp, 'burger-menu-btn')

        # When viewing favourites tab inside that folder
        resp_fav = self.client.get(f"{reverse('gallery:index')}?folder={self.folder.id}&favourite=1")
        self.assertEqual(resp_fav.status_code, 200)
        self.assertEqual(len(resp_fav.context['photos']), 2)
        self.assertEqual(resp_fav.context['tab_all_count'], 3)
        self.assertEqual(resp_fav.context['tab_fav_count'], 2)

    def test_quick_favourite_toggle_api(self):
        # p2 is initially not favourite
        self.assertFalse(self.p2.is_favourite)
        resp = self.client.post(reverse('gallery:photo_toggle_favourite', kwargs={'pk': self.p2.id}))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['success'])
        self.assertTrue(data['is_favourite'])

        self.p2.refresh_from_db()
        self.assertTrue(self.p2.is_favourite)

        # Toggle back to False
        resp2 = self.client.post(reverse('gallery:photo_toggle_favourite', kwargs={'pk': self.p2.id}))
        self.assertEqual(resp2.status_code, 200)
        self.assertFalse(resp2.json()['is_favourite'])
        self.p2.refresh_from_db()
        self.assertFalse(self.p2.is_favourite)
