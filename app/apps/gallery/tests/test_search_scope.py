import io
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from gallery.models import Folder, Photo, Tag

User = get_user_model()


class ScopedSearchAndPaginationTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username='alice', password='Password123!')
        self.bob = User.objects.create_user(username='bob', password='Password123!')
        self.client_alice = Client()
        self.client_bob = Client()
        self.assertTrue(self.client_alice.login(username='alice', password='Password123!'))
        self.assertTrue(self.client_bob.login(username='bob', password='Password123!'))
        self.index_url = reverse('gallery:index')

        # Alice's hierarchy:
        # Trips (root)
        #   -> Trips/2026 (child)
        #        -> Trips/2026/Kyoto (grandchild)
        # SiblingRoot (sibling of Trips)
        # EmptyFolder (empty root)
        self.trips = Folder.objects.create(owner=self.alice, name='Trips')
        self.trips_2026 = Folder.objects.create(owner=self.alice, name='Trips 2026', parent=self.trips)
        self.kyoto = Folder.objects.create(owner=self.alice, name='Kyoto Sunset', parent=self.trips_2026)
        self.sibling = Folder.objects.create(owner=self.alice, name='Sibling Archive')
        self.empty_folder = Folder.objects.create(owner=self.alice, name='EmptyFolder')

        # Bob's matching content (must never leak to Alice)
        self.bob_folder = Folder.objects.create(owner=self.bob, name='Bob Sunset')
        self.bob_tag = Tag.objects.create(owner=self.bob, name='sunset')
        self.alice_tag = Tag.objects.create(owner=self.alice, name='sunset')

        base_time = timezone.now()
        self.p_trips = self._make_photo(self.alice, self.trips, 'sunset_root.jpg', base_time - timedelta(minutes=1), tags=[self.alice_tag])
        self.p_child = self._make_photo(self.alice, self.trips_2026, 'sunset_child.jpg', base_time - timedelta(minutes=2), desc='sunset street')
        self.p_grand = self._make_photo(self.alice, self.kyoto, 'shrine_sunset.jpg', base_time - timedelta(minutes=3))
        self.p_sibling = self._make_photo(self.alice, self.sibling, 'sibling_sunset.jpg', base_time - timedelta(minutes=4))
        self.p_bob = self._make_photo(self.bob, self.bob_folder, 'bob_sunset.jpg', base_time, tags=[self.bob_tag], desc='bob sunset')

    def _make_photo(self, owner, folder, filename, date_created, tags=None, desc=''):
        img = Image.new('RGB', (32, 32), color='green')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        uploaded = SimpleUploadedFile(filename, buf.read(), content_type='image/jpeg')
        photo = Photo.objects.create(
            owner=owner,
            folder=folder,
            original_file=uploaded,
            original_filename=filename,
            file_format='JPEG',
            file_size=512,
            width=32,
            height=32,
            description=desc,
            date_created=date_created,
        )
        for tag in (tags or []):
            photo.tags.add(tag)
        return photo

    def test_global_search_from_root_and_all_media(self):
        for query_url in (
            f"{self.index_url}?q=sunset",
            f"{self.index_url}?folder=all&q=sunset",
        ):
            resp = self.client_alice.get(query_url)
            self.assertEqual(resp.status_code, 200)
            photo_ids = {p.id for p in resp.context['photos']}
            folder_ids = {f.id for f in resp.context['child_folders']}
            self.assertEqual(photo_ids, {self.p_trips.id, self.p_child.id, self.p_grand.id, self.p_sibling.id})
            self.assertEqual(folder_ids, {self.kyoto.id})
            self.assertNotIn(self.p_bob.id, photo_ids)
            self.assertNotIn(self.bob_folder.id, folder_ids)
            self.assertContains(resp, 'MATCHING FOLDERS (1)')
            self.assertContains(resp, 'MATCHING MEDIA (4)')

    def test_current_folder_only_scope_excludes_descendants_and_siblings(self):
        resp = self.client_alice.get(f"{self.index_url}?folder={self.trips.id}&q=sunset&scope=folder")
        self.assertEqual(resp.status_code, 200)
        photo_ids = {p.id for p in resp.context['photos']}
        self.assertEqual(photo_ids, {self.p_trips.id})
        self.assertEqual(resp.context['child_folders'], [])
        self.assertNotContains(resp, 'sunset_child.jpg')
        self.assertNotContains(resp, 'shrine_sunset.jpg')
        self.assertNotContains(resp, 'sibling_sunset.jpg')
        self.assertNotContains(resp, 'MATCHING FOLDERS')
        self.assertNotContains(resp, 'data-result-type="folder"')

    def test_nested_descendants_scope_includes_all_descendants_and_distinguishes_folders_and_media(self):
        resp = self.client_alice.get(f"{self.index_url}?folder={self.trips.id}&q=sunset&scope=descendants")
        self.assertEqual(resp.status_code, 200)
        photo_ids = {p.id for p in resp.context['photos']}
        folder_ids = {f.id for f in resp.context['child_folders']}
        self.assertEqual(photo_ids, {self.p_trips.id, self.p_child.id, self.p_grand.id})
        self.assertEqual(folder_ids, {self.kyoto.id})
        self.assertNotIn(self.p_sibling.id, photo_ids)
        self.assertNotIn(self.p_bob.id, photo_ids)
        self.assertContains(resp, 'data-result-type="folder"')
        self.assertContains(resp, 'data-result-type="media"')
        self.assertContains(resp, 'MATCHING FOLDERS (1)')
        self.assertContains(resp, 'MATCHING MEDIA (3)')

    def test_sibling_and_parent_exclusion_and_tree_path_prefix_boundary(self):
        # Searching inside Trips 2026 must exclude parent Trips's direct photo and sibling Archive's photo
        resp = self.client_alice.get(f"{self.index_url}?folder={self.trips_2026.id}&q=sunset&scope=descendants")
        self.assertEqual(resp.status_code, 200)
        photo_ids = {p.id for p in resp.context['photos']}
        self.assertEqual(photo_ids, {self.p_child.id, self.p_grand.id})
        self.assertNotIn(self.p_trips.id, photo_ids)
        self.assertNotIn(self.p_sibling.id, photo_ids)

        # Ensure '/1/' prefix never collides with '/10/' or '/11/' folders
        extra_folders = [Folder.objects.create(owner=self.alice, name=f'ExtraSunset{i}') for i in range(12)]
        for ef in extra_folders:
            self._make_photo(self.alice, ef, f'extra_{ef.id}_sunset.jpg', timezone.now())
        resp_trips = self.client_alice.get(f"{self.index_url}?folder={self.trips.id}&q=sunset&scope=descendants")
        self.assertEqual({p.id for p in resp_trips.context['photos']}, {self.p_trips.id, self.p_child.id, self.p_grand.id})
        self.assertEqual({f.id for f in resp_trips.context['child_folders']}, {self.kyoto.id})

    def test_cross_user_exclusion(self):
        # Alice searching Bob's folder directly gets 404
        resp_forbidden = self.client_alice.get(f"{self.index_url}?folder={self.bob_folder.id}&q=sunset&scope=descendants")
        self.assertEqual(resp_forbidden.status_code, 404)

        # Bob searching globally never sees Alice's folders or photos
        resp_bob = self.client_bob.get(f"{self.index_url}?q=sunset")
        self.assertEqual(resp_bob.status_code, 200)
        self.assertEqual({p.id for p in resp_bob.context['photos']}, {self.p_bob.id})
        self.assertEqual({f.id for f in resp_bob.context['child_folders']}, {self.bob_folder.id})

    def test_empty_folder_and_empty_query_handling(self):
        resp_empty_folder = self.client_alice.get(f"{self.index_url}?folder={self.empty_folder.id}&q=sunset&scope=descendants")
        self.assertEqual(resp_empty_folder.status_code, 200)
        self.assertEqual(len(resp_empty_folder.context['photos']), 0)
        self.assertEqual(resp_empty_folder.context['child_folders'], [])
        self.assertContains(resp_empty_folder, 'NO MATCHING RESULTS')

        # Whitespace-only query in a folder safely renders normal folder contents without error
        resp_blank_q = self.client_alice.get(f"{self.index_url}?folder={self.trips.id}&q=%20%20%20&scope=descendants")
        self.assertEqual(resp_blank_q.status_code, 200)
        self.assertFalse(resp_blank_q.context['is_search_active'])
        self.assertEqual([p.id for p in resp_blank_q.context['photos']], [self.p_trips.id])

        # Empty query at root safely renders root folders
        resp_root_blank = self.client_alice.get(f"{self.index_url}?q=   ")
        self.assertEqual(resp_root_blank.status_code, 200)
        self.assertFalse(resp_root_blank.context['is_search_active'])
        self.assertEqual(len(resp_root_blank.context['photos']), 0)

    def test_invalid_folder_ids_handled_safely(self):
        for bad_folder in ('abc', '-1', '0', '999999999', '999999999999999999999999999999'):
            resp = self.client_alice.get(f"{self.index_url}?folder={bad_folder}&q=sunset&scope=descendants")
            self.assertEqual(resp.status_code, 404)

    @override_settings(GALLERY_PAGE_SIZE=2)
    def test_pagination_preserves_query_and_scope_across_pages(self):
        # Add 2 more matching photos in Kyoto so Trips subtree has 5 matching photos (3 pages at size 2)
        now = timezone.now()
        p4 = self._make_photo(self.alice, self.kyoto, 'sunset_4.jpg', now + timedelta(minutes=1))
        p5 = self._make_photo(self.alice, self.kyoto, 'sunset_5.jpg', now + timedelta(minutes=2))

        url_p1 = f"{self.index_url}?folder={self.trips.id}&q=sunset&scope=descendants&sort=date_created&direction=desc&page=1"
        resp1 = self.client_alice.get(url_p1)
        self.assertEqual(resp1.status_code, 200)
        self.assertTrue(resp1.context['is_paginated'])
        self.assertEqual(resp1.context['photos_count'], 5)
        self.assertEqual(len(resp1.context['photos']), 2)
        self.assertEqual([p.id for p in resp1.context['photos']], [p5.id, p4.id])
        self.assertContains(resp1, f"folder={self.trips.id}")
        self.assertContains(resp1, "q=sunset")
        self.assertContains(resp1, "scope=descendants")
        self.assertContains(resp1, "page=2")

        resp2 = self.client_alice.get(
            f"{self.index_url}?folder={self.trips.id}&q=sunset&scope=descendants&sort=date_created&direction=desc&page=2"
        )
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual([p.id for p in resp2.context['photos']], [self.p_trips.id, self.p_child.id])
        self.assertContains(resp2, "page=3")

        resp3 = self.client_alice.get(
            f"{self.index_url}?folder={self.trips.id}&q=sunset&scope=descendants&sort=date_created&direction=desc&page=3"
        )
        self.assertEqual(resp3.status_code, 200)
        self.assertEqual([p.id for p in resp3.context['photos']], [self.p_grand.id])

        # Invalid page numbers clamp safely without 500
        resp_bad_page = self.client_alice.get(
            f"{self.index_url}?folder={self.trips.id}&q=sunset&scope=descendants&page=notanumber"
        )
        self.assertEqual(resp_bad_page.status_code, 200)
        self.assertEqual(resp_bad_page.context['page_obj'].number, 1)

    def test_max_depth_hierarchy_search_and_reparent_tree_path_sync(self):
        parent = None
        chain = []
        for depth in range(Folder.MAX_DEPTH):
            f = Folder.objects.create(
                owner=self.alice,
                name=f"DepthTarget_{depth}" if depth == Folder.MAX_DEPTH - 1 else f"DepthNode_{depth}",
                parent=parent,
            )
            chain.append(f)
            parent = f

        deepest = chain[-1]
        deep_photo = self._make_photo(self.alice, deepest, 'deep_target_photo.jpg', timezone.now())

        # Searching from root of max-depth chain with descendants scope finds depth-9 folder & photo in constant queries
        with self.assertNumQueries(12):
            resp_desc = self.client_alice.get(
                f"{self.index_url}?folder={chain[0].id}&q=DepthTarget&scope=descendants"
            )
        self.assertEqual(resp_desc.status_code, 200)
        self.assertEqual([f.id for f in resp_desc.context['child_folders']], [deepest.id])

        resp_photo = self.client_alice.get(
            f"{self.index_url}?folder={chain[0].id}&q=deep_target_photo&scope=descendants"
        )
        self.assertEqual(resp_photo.status_code, 200)
        self.assertEqual([p.id for p in resp_photo.context['photos']], [deep_photo.id])

        # Folder-only scope from root of max-depth chain excludes depth-9 descendants
        resp_only = self.client_alice.get(
            f"{self.index_url}?folder={chain[0].id}&q=deep_target_photo&scope=folder"
        )
        self.assertEqual(resp_only.status_code, 200)
        self.assertEqual(len(resp_only.context['photos']), 0)

        # Reparenting a subtree updates descendant tree_paths so search reflects the new parent
        self.trips_2026.parent = self.sibling
        self.trips_2026.save()
        self.kyoto.refresh_from_db()
        self.assertTrue(self.kyoto.tree_path.startswith(self.sibling.tree_path))

        resp_moved = self.client_alice.get(
            f"{self.index_url}?folder={self.sibling.id}&q=shrine_sunset&scope=descendants"
        )
        self.assertEqual(resp_moved.status_code, 200)
        self.assertEqual([p.id for p in resp_moved.context['photos']], [self.p_grand.id])

        resp_old_parent = self.client_alice.get(
            f"{self.index_url}?folder={self.trips.id}&q=shrine_sunset&scope=descendants"
        )
        self.assertEqual(resp_old_parent.status_code, 200)
        self.assertEqual(len(resp_old_parent.context['photos']), 0)
