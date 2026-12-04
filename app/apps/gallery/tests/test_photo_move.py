import io
import json
import os
import tempfile
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from gallery.models import Folder, Photo

User = get_user_model()


class PhotoBulkMoveTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username='alice', password='Password123!')
        self.user_b = User.objects.create_user(username='bob', password='Password123!')
        self.client_a = Client()
        self.client_b = Client()
        self.assertTrue(self.client_a.login(username='alice', password='Password123!'))
        self.assertTrue(self.client_b.login(username='bob', password='Password123!'))

        self.src_folder = Folder.objects.create(owner=self.user_a, name='Source')
        self.dest_folder = Folder.objects.create(owner=self.user_a, name='Destination')
        self.bob_folder = Folder.objects.create(owner=self.user_b, name='BobFolder')
        self.move_url = reverse('gallery:photo_bulk_move')
        self.login_url = reverse('login')

    def _create_photo(self, owner, folder, filename):
        img = Image.new('RGB', (40, 40), color='green')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        uploaded = SimpleUploadedFile(filename, buf.read(), content_type='image/jpeg')
        return Photo.objects.create(
            owner=owner,
            folder=folder,
            original_file=uploaded,
            original_filename=filename,
            file_format='JPEG',
            file_size=128,
            width=40,
            height=40,
        )

    def _post_json(self, client, payload):
        return client.post(
            self.move_url,
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_requires_authentication_post_method_and_csrf(self):
        anon = Client()
        resp_anon = self._post_json(anon, {'image_ids': [1], 'destination_folder_id': self.dest_folder.id})
        self.assertEqual(resp_anon.status_code, 302)
        self.assertIn(self.login_url, resp_anon.url)

        for method_name in ('get', 'put', 'patch', 'delete'):
            resp_method = getattr(self.client_a, method_name)(self.move_url)
            self.assertEqual(resp_method.status_code, 405)

        csrf_client = Client(enforce_csrf_checks=True)
        self.assertTrue(csrf_client.login(username='alice', password='Password123!'))
        resp_no_csrf = self._post_json(
            csrf_client,
            {'image_ids': [1], 'destination_folder_id': self.dest_folder.id},
        )
        self.assertEqual(resp_no_csrf.status_code, 403)

    def test_rejects_invalid_content_type_and_malformed_payloads(self):
        # Non-JSON form POST rejected
        resp_form = self.client_a.post(
            self.move_url,
            {'image_ids': [1], 'destination_folder_id': self.dest_folder.id},
        )
        self.assertEqual(resp_form.status_code, 400)
        self.assertFalse(resp_form.json()['success'])

        # Malformed JSON rejected
        resp_bad_json = self.client_a.post(
            self.move_url,
            data='{not-valid-json',
            content_type='application/json',
        )
        self.assertEqual(resp_bad_json.status_code, 400)

        # Invalid payload shapes/types rejected
        bad_payloads = [
            [],
            {},
            {'image_ids': [], 'destination_folder_id': self.dest_folder.id},
            {'image_ids': '1,2', 'destination_folder_id': self.dest_folder.id},
            {'image_ids': [True], 'destination_folder_id': self.dest_folder.id},
            {'image_ids': [-1], 'destination_folder_id': self.dest_folder.id},
            {'image_ids': ['1'], 'destination_folder_id': self.dest_folder.id},
            {'image_ids': [1], 'destination_folder_id': None},
            {'image_ids': [1], 'destination_folder_id': True},
            {'image_ids': [1], 'destination_folder_id': 0},
            {'image_ids': [1], 'destination_folder_id': str(self.dest_folder.id)},
        ]
        for payload in bad_payloads:
            resp = self._post_json(self.client_a, payload)
            self.assertEqual(resp.status_code, 400, f"Expected 400 for payload {payload!r}")
            self.assertFalse(resp.json()['success'])

    def test_bulk_move_success_and_query_efficiency(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                p1 = self._create_photo(self.user_a, self.src_folder, 'one.jpg')
                p2 = self._create_photo(self.user_a, self.src_folder, 'two.jpg')
                p3 = self._create_photo(self.user_a, self.src_folder, 'three.jpg')
                p_other = self._create_photo(self.user_a, self.src_folder, 'stay.jpg')

                csrf_client = Client(enforce_csrf_checks=True)
                login_get = csrf_client.get(reverse('login'))
                csrf_token = login_get.cookies[settings.CSRF_COOKIE_NAME].value
                csrf_client.post(reverse('login'), {
                    'username': 'alice',
                    'password': 'Password123!',
                    'csrfmiddlewaretoken': csrf_token,
                })
                current_csrf = csrf_client.cookies[settings.CSRF_COOKIE_NAME].value

                # Constant query count regardless of photo batch size (no per-photo ownership query)
                with self.assertNumQueries(7):
                    resp = csrf_client.post(
                        self.move_url,
                        data=json.dumps({
                            'image_ids': [p1.id, p2.id, p3.id, p2.id],
                            'destination_folder_id': self.dest_folder.id,
                        }),
                        content_type='application/json',
                        HTTP_X_CSRFTOKEN=current_csrf,
                    )

                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertTrue(data['success'])
                self.assertEqual(data['moved_count'], 3)
                self.assertEqual(data['moved_ids'], [p1.id, p2.id, p3.id])
                self.assertEqual(data['destination_folder_id'], self.dest_folder.id)
                self.assertEqual(data['destination_folder_name'], 'Destination')

                for p in (p1, p2, p3):
                    p.refresh_from_db()
                    self.assertEqual(p.folder_id, self.dest_folder.id)

                p_other.refresh_from_db()
                self.assertEqual(p_other.folder_id, self.src_folder.id)

    def test_prevents_partial_moves_and_enforces_ownership_isolation(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                p_a1 = self._create_photo(self.user_a, self.src_folder, 'a1.jpg')
                p_a2 = self._create_photo(self.user_a, self.src_folder, 'a2.jpg')
                p_b1 = self._create_photo(self.user_b, self.bob_folder, 'b1.jpg')

                # 1. Nonexistent photo mixed with valid photo -> no partial move
                resp_missing = self._post_json(
                    self.client_a,
                    {'image_ids': [p_a1.id, 999999], 'destination_folder_id': self.dest_folder.id},
                )
                self.assertEqual(resp_missing.status_code, 404)
                p_a1.refresh_from_db()
                self.assertEqual(p_a1.folder_id, self.src_folder.id)

                # 2. Another user's photo mixed with own photos -> no partial move
                resp_cross_photo = self._post_json(
                    self.client_a,
                    {'image_ids': [p_a1.id, p_a2.id, p_b1.id], 'destination_folder_id': self.dest_folder.id},
                )
                self.assertEqual(resp_cross_photo.status_code, 404)
                p_a1.refresh_from_db()
                p_a2.refresh_from_db()
                p_b1.refresh_from_db()
                self.assertEqual(p_a1.folder_id, self.src_folder.id)
                self.assertEqual(p_a2.folder_id, self.src_folder.id)
                self.assertEqual(p_b1.folder_id, self.bob_folder.id)

                # 3. Another user's destination folder rejected -> no move
                resp_cross_dest = self._post_json(
                    self.client_a,
                    {'image_ids': [p_a1.id], 'destination_folder_id': self.bob_folder.id},
                )
                self.assertEqual(resp_cross_dest.status_code, 404)
                p_a1.refresh_from_db()
                self.assertEqual(p_a1.folder_id, self.src_folder.id)

                # 4. Nonexistent destination folder rejected -> no move
                resp_missing_dest = self._post_json(
                    self.client_a,
                    {'image_ids': [p_a1.id], 'destination_folder_id': 999999},
                )
                self.assertEqual(resp_missing_dest.status_code, 404)
                p_a1.refresh_from_db()
                self.assertEqual(p_a1.folder_id, self.src_folder.id)

    def test_source_and_destination_grids_update_after_bulk_move(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                nested_dest = Folder.objects.create(owner=self.user_a, name='NestedDest', parent=self.dest_folder)
                p1 = self._create_photo(self.user_a, self.src_folder, 'move_me_1.jpg')
                p2 = self._create_photo(self.user_a, self.src_folder, 'move_me_2.jpg')
                p_stay = self._create_photo(self.user_a, self.src_folder, 'keep_me.jpg')

                resp = self._post_json(
                    self.client_a,
                    {'image_ids': [p1.id, p2.id], 'destination_folder_id': nested_dest.id},
                )
                self.assertEqual(resp.status_code, 200)
                self.assertTrue(resp.json()['success'])

                index_url = reverse('gallery:index')
                src_resp = self.client_a.get(f"{index_url}?folder={self.src_folder.id}")
                self.assertEqual(src_resp.status_code, 200)
                src_html = src_resp.content.decode('utf-8')
                self.assertNotIn('move_me_1.jpg', src_html)
                self.assertNotIn('move_me_2.jpg', src_html)
                self.assertIn('keep_me.jpg', src_html)

                dest_resp = self.client_a.get(f"{index_url}?folder={nested_dest.id}")
                self.assertEqual(dest_resp.status_code, 200)
                dest_html = dest_resp.content.decode('utf-8')
                self.assertIn('move_me_1.jpg', dest_html)
                self.assertIn('move_me_2.jpg', dest_html)
                self.assertNotIn('keep_me.jpg', dest_html)


class PhotoBulkDeleteTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username='del_alice', password='Password123!')
        self.user_b = User.objects.create_user(username='del_bob', password='Password123!')
        self.client_a = Client()
        self.client_b = Client()
        self.assertTrue(self.client_a.login(username='del_alice', password='Password123!'))
        self.assertTrue(self.client_b.login(username='del_bob', password='Password123!'))

        self.folder_a = Folder.objects.create(owner=self.user_a, name='AliceFolder')
        self.folder_b = Folder.objects.create(owner=self.user_b, name='BobFolder')
        self.delete_url = reverse('gallery:photo_bulk_delete')
        self.login_url = reverse('login')

    def _create_photo(self, owner, folder, filename):
        img = Image.new('RGB', (40, 40), color='red')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        uploaded = SimpleUploadedFile(filename, buf.read(), content_type='image/jpeg')
        return Photo.objects.create(
            owner=owner,
            folder=folder,
            original_file=uploaded,
            original_filename=filename,
            file_format='JPEG',
            file_size=128,
            width=40,
            height=40,
        )

    def _post_json(self, client, payload):
        return client.post(
            self.delete_url,
            data=json.dumps(payload),
            content_type='application/json',
        )

    def test_requires_authentication_post_method_and_csrf(self):
        anon = Client()
        resp_anon = self._post_json(anon, {'image_ids': [1]})
        self.assertEqual(resp_anon.status_code, 302)
        self.assertIn(self.login_url, resp_anon.url)

        for method_name in ('get', 'put', 'patch', 'delete'):
            resp_method = getattr(self.client_a, method_name)(self.delete_url)
            self.assertEqual(resp_method.status_code, 405)

        csrf_client = Client(enforce_csrf_checks=True)
        self.assertTrue(csrf_client.login(username='del_alice', password='Password123!'))
        resp_no_csrf = self._post_json(csrf_client, {'image_ids': [1]})
        self.assertEqual(resp_no_csrf.status_code, 403)

    def test_rejects_invalid_payloads_and_content_type(self):
        resp_form = self.client_a.post(self.delete_url, {'image_ids': [1]})
        self.assertEqual(resp_form.status_code, 400)

        for bad_payload in [
            [],
            {},
            {'image_ids': []},
            {'image_ids': '1'},
            {'image_ids': [True]},
            {'image_ids': [0]},
            {'image_ids': [-5]},
        ]:
            resp = self._post_json(self.client_a, bad_payload)
            self.assertEqual(resp.status_code, 400)
            self.assertFalse(resp.json()['success'])

    def test_bulk_delete_removes_photos_and_files_atomically(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                p1 = self._create_photo(self.user_a, self.folder_a, 'd1.jpg')
                p2 = self._create_photo(self.user_a, self.folder_a, 'd2.jpg')
                p_keep = self._create_photo(self.user_a, self.folder_a, 'keep.jpg')
                name1 = p1.original_file.name
                name2 = p2.original_file.name
                name_keep = p_keep.original_file.name
                storage = p1.original_file.storage

                csrf_client = Client(enforce_csrf_checks=True)
                login_get = csrf_client.get(reverse('login'))
                csrf_token = login_get.cookies[settings.CSRF_COOKIE_NAME].value
                csrf_client.post(reverse('login'), {
                    'username': 'del_alice',
                    'password': 'Password123!',
                    'csrfmiddlewaretoken': csrf_token,
                })
                current_csrf = csrf_client.cookies[settings.CSRF_COOKIE_NAME].value

                resp = csrf_client.post(
                    self.delete_url,
                    data=json.dumps({'image_ids': [p1.id, p2.id, p1.id]}),
                    content_type='application/json',
                    HTTP_X_CSRFTOKEN=current_csrf,
                )
                self.assertEqual(resp.status_code, 200)
                data = resp.json()
                self.assertTrue(data['success'])
                self.assertEqual(data['deleted_count'], 2)
                self.assertEqual(data['deleted_ids'], [p1.id, p2.id])

                self.assertFalse(Photo.objects.filter(id__in=[p1.id, p2.id]).exists())
                self.assertTrue(Photo.objects.filter(id=p_keep.id).exists())
                self.assertFalse(storage.exists(name1))
                self.assertFalse(storage.exists(name2))
                self.assertTrue(storage.exists(name_keep))

    def test_prevents_partial_delete_and_enforces_ownership_isolation(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                p_a = self._create_photo(self.user_a, self.folder_a, 'a_stay.jpg')
                p_b = self._create_photo(self.user_b, self.folder_b, 'b_stay.jpg')

                resp_missing = self._post_json(self.client_a, {'image_ids': [p_a.id, 999999]})
                self.assertEqual(resp_missing.status_code, 404)
                self.assertTrue(Photo.objects.filter(id=p_a.id).exists())

                resp_cross = self._post_json(self.client_a, {'image_ids': [p_a.id, p_b.id]})
                self.assertEqual(resp_cross.status_code, 404)
                self.assertTrue(Photo.objects.filter(id=p_a.id).exists())
                self.assertTrue(Photo.objects.filter(id=p_b.id).exists())
