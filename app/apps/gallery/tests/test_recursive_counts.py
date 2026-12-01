import io
import json
import re
import tempfile
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from gallery.models import Folder, Photo
from gallery.services.folder_tree import attach_recursive_photo_counts, build_folder_tree

User = get_user_model()


def _make_jpeg_file(name='sample.jpg', color='blue'):
    img = Image.new('RGB', (24, 24), color=color)
    buf = io.BytesIO()
    img.save(buf, format='JPEG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/jpeg')


def _extract_folder_card_counts(html):
    """Return {folder_id: count_int} parsed from #child-folders-grid cards."""
    counts = {}
    cards = re.findall(
        r'<a[^>]*class="folder-card[^"]*"[^>]*data-folder-id="(\d+)"[^>]*>(.*?)</a>',
        html,
        re.S,
    )
    for fid_str, body in cards:
        m = re.search(r'FOLDER\s*&middot;\s*(\d+)\s+PHOTO', body, re.IGNORECASE)
        if m:
            counts[int(fid_str)] = int(m.group(1))
    return counts


class RecursiveFolderPhotoCountTests(TestCase):
    def setUp(self):
        self.alice = User.objects.create_user(username='alice', password='Password123!')
        self.bob = User.objects.create_user(username='bob', password='Password123!')
        self.client_a = Client()
        self.client_b = Client()
        self.assertTrue(self.client_a.login(username='alice', password='Password123!'))
        self.assertTrue(self.client_b.login(username='bob', password='Password123!'))
        self.index_url = reverse('gallery:index')

    def _create_photo(self, owner, folder, filename):
        return Photo.objects.create(
            owner=owner,
            folder=folder,
            original_file=_make_jpeg_file(filename),
            original_filename=filename,
            file_format='JPEG',
            file_size=128,
            width=24,
            height=24,
        )

    def test_recursive_counts_across_main1_child1_child2_and_empty_folder(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                main1 = Folder.objects.create(owner=self.alice, name='main1')
                child1 = Folder.objects.create(owner=self.alice, name='child1', parent=main1)
                child2 = Folder.objects.create(owner=self.alice, name='child2', parent=child1)
                empty_dir = Folder.objects.create(owner=self.alice, name='empty_dir', parent=main1)

                for i in range(10):
                    self._create_photo(self.alice, child2, f'c2_{i}.jpg')

                # Root shows main1 with 10 photos
                resp_root = self.client_a.get(self.index_url)
                self.assertEqual(resp_root.status_code, 200)
                root_counts = _extract_folder_card_counts(resp_root.content.decode('utf-8'))
                self.assertEqual(root_counts[main1.id], 10)

                # Inside main1 shows child1 with 10 photos and empty_dir with 0
                resp_main1 = self.client_a.get(f"{self.index_url}?folder={main1.id}")
                main1_counts = _extract_folder_card_counts(resp_main1.content.decode('utf-8'))
                self.assertEqual(main1_counts[child1.id], 10)
                self.assertEqual(main1_counts[empty_dir.id], 0)

                # Inside child1 shows child2 with 10 photos
                resp_child1 = self.client_a.get(f"{self.index_url}?folder={child1.id}")
                child1_counts = _extract_folder_card_counts(resp_child1.content.decode('utf-8'))
                self.assertEqual(child1_counts[child2.id], 10)

                # Add 4 direct photos to child1 -> child1=14, main1=14, child2=10
                for i in range(4):
                    self._create_photo(self.alice, child1, f'c1_{i}.jpg')

                self.assertEqual(_extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))[main1.id], 14)
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(f"{self.index_url}?folder={main1.id}").content.decode('utf-8'))[child1.id], 14)
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(f"{self.index_url}?folder={child1.id}").content.decode('utf-8'))[child2.id], 10)

    def test_max_depth_truncated_tree_and_bounded_query_count(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                parent = None
                chain = []
                for depth in range(Folder.MAX_DEPTH):
                    f = Folder.objects.create(owner=self.alice, name=f'D{depth}', parent=parent)
                    chain.append(f)
                    parent = f

                self._create_photo(self.alice, chain[0], 'd0.jpg')
                self._create_photo(self.alice, chain[4], 'd4.jpg')
                self._create_photo(self.alice, chain[-1], 'd9.jpg')

                # Constant query count in grid view regardless of 10-level depth
                with self.assertNumQueries(7):
                    resp = self.client_a.get(self.index_url)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(_extract_folder_card_counts(resp.content.decode('utf-8'))[chain[0].id], 3)

                # Truncated tree fallback still counts deep descendants accurately in 2 aggregate queries
                tree_data = build_folder_tree(self.alice, active_folder=chain[0], max_folders=2)
                self.assertTrue(tree_data['truncated'])
                self.assertEqual(tree_data['recursive_counts'][chain[0].id], 3)

                # attach_recursive_photo_counts uses exactly 2 SQL queries (no N+1, no Photo row fetches)
                with self.assertNumQueries(2):
                    counts = attach_recursive_photo_counts(self.alice, [chain[0], chain[4], chain[-1]])
                self.assertEqual(counts[chain[0].id], 3)
                self.assertEqual(counts[chain[4].id], 2)
                self.assertEqual(counts[chain[-1].id], 1)

    def test_corrupted_cycle_protection_and_cross_user_isolation(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                root = Folder.objects.create(owner=self.alice, name='SafeRoot')
                a = Folder.objects.create(owner=self.alice, name='NodeA', parent=root)
                b = Folder.objects.create(owner=self.alice, name='NodeB', parent=a)
                bob_root = Folder.objects.create(owner=self.bob, name='SafeRoot')

                self._create_photo(self.alice, a, 'a1.jpg')
                self._create_photo(self.alice, b, 'b1.jpg')
                self._create_photo(self.bob, bob_root, 'bob1.jpg')
                self._create_photo(self.bob, bob_root, 'bob2.jpg')

                # Inject corrupted cycle a -> b -> a via raw SQL update
                Folder.objects.filter(pk=a.pk).update(parent=b.pk)

                # Must terminate cleanly, never double-count beyond the 2 photos in the cycle, and exclude Bob's photos
                tree_data = build_folder_tree(self.alice)
                self.assertIn(tree_data['recursive_counts'][a.id], (1, 2))
                self.assertIn(tree_data['recursive_counts'][b.id], (1, 2))
                self.assertLessEqual(tree_data['recursive_counts'][a.id], 2)
                self.assertLessEqual(tree_data['recursive_counts'][b.id], 2)

                # attach_recursive_photo_counts ignores unauthorized folders owned by Bob
                counts_alice = attach_recursive_photo_counts(self.alice, [bob_root])
                self.assertEqual(counts_alice, {})

                # Bob only sees his own 2 photos
                resp_bob = self.client_b.get(self.index_url)
                self.assertEqual(_extract_folder_card_counts(resp_bob.content.decode('utf-8'))[bob_root.id], 2)

    def test_counts_update_across_uploads_failures_retries_moves_deletes_and_bulk_ops(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                main1 = Folder.objects.create(owner=self.alice, name='main1')
                child1 = Folder.objects.create(owner=self.alice, name='child1', parent=main1)
                child2 = Folder.objects.create(owner=self.alice, name='child2', parent=child1)
                other_main = Folder.objects.create(owner=self.alice, name='other_main')

                upload_url = reverse('gallery:photo_upload')

                # 1. Failed upload leaves counts at 0
                bad_file = SimpleUploadedFile('bad.jpg', b'corrupted-bytes', content_type='image/jpeg')
                self.client_a.post(upload_url, {'folder': child2.id, 'files': [bad_file]})
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))[main1.id], 0)

                # 2. Retried valid upload (2 files) updates child2, child1, main1 to 2
                self.client_a.post(upload_url, {
                    'folder': child2.id,
                    'files': [_make_jpeg_file('u1.jpg'), _make_jpeg_file('u2.jpg')],
                })
                p1 = Photo.objects.get(owner=self.alice, original_filename='u1.jpg')
                p2 = Photo.objects.get(owner=self.alice, original_filename='u2.jpg')
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))[main1.id], 2)
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(f"{self.index_url}?folder={main1.id}").content.decode('utf-8'))[child1.id], 2)

                # 3. Bulk move 1 photo from child2 to other_main -> main1=1, other_main=1
                resp_move = self.client_a.post(
                    reverse('gallery:photo_bulk_move'),
                    data=json.dumps({'image_ids': [p1.id], 'destination_folder_id': other_main.id}),
                    content_type='application/json',
                )
                self.assertEqual(resp_move.status_code, 200)
                root_counts = _extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))
                self.assertEqual(root_counts[main1.id], 1)
                self.assertEqual(root_counts[other_main.id], 1)

                # 4. Move folder child1 (with descendant child2 + p2) from main1 to other_main -> main1=0, other_main=2
                resp_move_folder = self.client_a.post(
                    reverse('gallery:folder_update', kwargs={'pk': child1.id}),
                    {'name': 'child1', 'parent': other_main.id},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_move_folder.status_code, 200)
                root_counts = _extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))
                self.assertEqual(root_counts[main1.id], 0)
                self.assertEqual(root_counts[other_main.id], 2)

                # 5. Create empty subfolder -> counts stay unchanged, empty folder shows 0
                resp_new = self.client_a.post(
                    reverse('gallery:folder_create'),
                    {'name': 'new_empty', 'parent': main1.id},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_new.status_code, 200)
                new_id = resp_new.json()['id']
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(f"{self.index_url}?folder={main1.id}").content.decode('utf-8'))[new_id], 0)

                # 6. Single photo delete (p1 in other_main) -> other_main=1
                self.assertEqual(self.client_a.post(reverse('gallery:photo_delete', kwargs={'pk': p1.id})).status_code, 200)
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))[other_main.id], 1)

                # 7. Bulk delete remaining photo (p2 in child2) -> other_main=0
                self.assertEqual(
                    self.client_a.post(
                        reverse('gallery:photo_bulk_delete'),
                        data=json.dumps({'image_ids': [p2.id]}),
                        content_type='application/json',
                    ).status_code,
                    200,
                )
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))[other_main.id], 0)

                # 8. Delete folder subtree (child1 -> child2) with new photo inside child2
                self._create_photo(self.alice, child2, 'temp.jpg')
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))[other_main.id], 1)
                self.assertEqual(
                    self.client_a.post(
                        reverse('gallery:folder_delete', kwargs={'pk': child1.id}),
                        data=json.dumps({'confirm_recursive': True}),
                        content_type='application/json',
                    ).status_code,
                    200,
                )
                self.assertEqual(_extract_folder_card_counts(self.client_a.get(self.index_url).content.decode('utf-8'))[other_main.id], 0)
