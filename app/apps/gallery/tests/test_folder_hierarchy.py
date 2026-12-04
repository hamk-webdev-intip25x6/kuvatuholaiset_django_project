import io
import json
import os
import re
import tempfile
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from PIL import Image

from gallery.forms import FolderForm
from gallery.models import Folder, Photo
from gallery.services.folder_tree import build_folder_tree

User = get_user_model()


class FolderHierarchyModelAndValidationTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username='alice', password='Password123!')
        self.user_b = User.objects.create_user(username='bob', password='Password123!')

    def test_create_top_level_and_multi_level_child_folders(self):
        root = Folder.objects.create(owner=self.user_a, name='Trips')
        year = Folder.objects.create(owner=self.user_a, name='2026', parent=root)
        city = Folder.objects.create(owner=self.user_a, name='Tokyo', parent=year)
        day = Folder.objects.create(owner=self.user_a, name='Day1', parent=city)

        self.assertIsNone(root.parent)
        self.assertEqual(root.get_depth(), 0)
        self.assertEqual(year.get_depth(), 1)
        self.assertEqual(city.get_depth(), 2)
        self.assertEqual(day.get_depth(), 3)
        self.assertEqual([f.id for f in day.get_ancestors()], [root.id, year.id, city.id])
        self.assertEqual(list(root.children.all()), [year])

    def test_same_name_allowed_under_different_parents_but_blocked_among_siblings(self):
        p1 = Folder.objects.create(owner=self.user_a, name='2025')
        p2 = Folder.objects.create(owner=self.user_a, name='2026')
        c1 = Folder.objects.create(owner=self.user_a, name='Raw', parent=p1)
        c2 = Folder.objects.create(owner=self.user_a, name='Raw', parent=p2)
        self.assertNotEqual(c1.id, c2.id)

        # Duplicate sibling under the same parent fails clean() and DB unique constraint
        dup = Folder(owner=self.user_a, name='raw', parent=p1)
        with self.assertRaises(ValidationError):
            dup.full_clean()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Folder.objects.create(owner=self.user_a, name='Raw', parent=p1)

        # Duplicate top-level folder (NULL parent) fails DB unique constraint too
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Folder.objects.create(owner=self.user_a, name='2025', parent=None)

    def test_cross_user_parent_assignment_blocked(self):
        folder_a = Folder.objects.create(owner=self.user_a, name='AliceRoot')

        # Model create/save & clean block cross-user parent
        with self.assertRaises(ValidationError):
            Folder.objects.create(owner=self.user_b, name='BobChild', parent=folder_a)

        bad_child = Folder(owner=self.user_b, name='BobChild', parent=folder_a)
        with self.assertRaises(ValidationError):
            bad_child.full_clean()

        # Form blocks cross-user parent
        form = FolderForm(
            data={'name': 'BobChild', 'parent': folder_a.id},
            user=self.user_b,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('parent', form.errors)

    def test_self_parenting_blocked_at_model_form_and_db_levels(self):
        folder = Folder.objects.create(owner=self.user_a, name='SelfRef')

        folder.parent = folder
        with self.assertRaises(ValidationError):
            folder.full_clean()
        with self.assertRaises(ValidationError):
            folder.save()

        folder.refresh_from_db()
        self.assertIsNone(folder.parent)

        # Form rejects self-parenting
        form = FolderForm(
            data={'name': 'SelfRef', 'parent': folder.id},
            instance=folder,
            user=self.user_a,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('parent', form.errors)

        # Database CHECK constraint rejects direct SQL UPDATE self-parenting
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Folder.objects.filter(pk=folder.pk).update(parent=folder.pk)

    def test_circular_ancestry_blocked_at_every_depth(self):
        a = Folder.objects.create(owner=self.user_a, name='A')
        b = Folder.objects.create(owner=self.user_a, name='B', parent=a)
        c = Folder.objects.create(owner=self.user_a, name='C', parent=b)
        d = Folder.objects.create(owner=self.user_a, name='D', parent=c)

        # 2-node cycle: A -> B -> A
        a.parent = b
        with self.assertRaises(ValidationError):
            a.full_clean()
        with self.assertRaises(ValidationError):
            a.save()

        # Deep cycle: A -> B -> C -> D -> A
        a.refresh_from_db()
        a.parent = d
        with self.assertRaises(ValidationError):
            a.full_clean()
        with self.assertRaises(ValidationError):
            a.save()

        # Mid-tree cycle: B -> C -> D -> B
        b.parent = d
        with self.assertRaises(ValidationError):
            b.full_clean()

        # Form excludes descendants and blocks forged descendant parent
        a.refresh_from_db()
        form = FolderForm(
            data={'name': 'A', 'parent': d.id},
            instance=a,
            user=self.user_a,
        )
        self.assertFalse(form.is_valid())
        self.assertIn('parent', form.errors)

    def test_max_depth_limit_enforced_and_tree_builder_is_bounded(self):
        parent = None
        created = []
        for level in range(Folder.MAX_DEPTH):
            f = Folder.objects.create(owner=self.user_a, name=f'L{level}', parent=parent)
            created.append(f)
            parent = f

        # Exceeding MAX_DEPTH fails
        with self.assertRaises(ValidationError):
            Folder.objects.create(owner=self.user_a, name='TooDeep', parent=parent)

        # Bounded tree builder respects max_folders and keeps active folder ancestors visible
        deepest = created[-1]
        tree_data = build_folder_tree(self.user_a, active_folder=deepest, max_folders=3)
        self.assertTrue(tree_data['truncated'])
        self.assertEqual(tree_data['total_count'], Folder.MAX_DEPTH)
        option_ids = [o['id'] for o in tree_data['options']]
        for ancestor in created:
            self.assertIn(ancestor.id, option_ids)

    def test_case_insensitive_and_whitespace_normalized_uniqueness_at_model_and_db_levels(self):
        root = Folder.objects.create(owner=self.user_a, name='  Summer   Trips  ')
        self.assertEqual(root.name, 'Summer Trips')

        # Irrelevant whitespace and case variations collide in root (even bypassing clean())
        for dup_name in ('summer trips', 'SUMMER   TRIPS', '  Summer\tTrips  '):
            with self.assertRaises(IntegrityError):
                with transaction.atomic():
                    Folder.objects.create(owner=self.user_a, name=dup_name)

        # Child folders collide case-insensitively and whitespace-normalized under the same parent
        child = Folder.objects.create(owner=self.user_a, name='Day 1', parent=root)
        self.assertEqual(child.name, 'Day 1')
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Folder.objects.create(owner=self.user_a, name='day   1', parent=root)

        # Parent and child may share the same display name because identities use DB foreign keys
        same_as_parent = Folder.objects.create(owner=self.user_a, name='Summer Trips', parent=root)
        self.assertNotEqual(same_as_parent.id, root.id)
        self.assertEqual(same_as_parent.parent_id, root.id)

    def test_move_to_blocks_cycles_unsaved_parent_and_sibling_collisions_atomically(self):
        root = Folder.objects.create(owner=self.user_a, name='RootA')
        child = Folder.objects.create(owner=self.user_a, name='ChildA', parent=root)
        grand = Folder.objects.create(owner=self.user_a, name='GrandA', parent=child)
        other_root = Folder.objects.create(owner=self.user_a, name='RootB')
        Folder.objects.create(owner=self.user_a, name='childa', parent=other_root)

        # Moving beneath self or descendant fails with ValidationError and preserves parent
        with self.assertRaises(ValidationError):
            root.move_to(grand)
        root.refresh_from_db()
        self.assertIsNone(root.parent_id)

        # Unsaved parent rejected cleanly
        unsaved = Folder(owner=self.user_a, name='UnsavedParent')
        with self.assertRaises(ValidationError):
            child.move_to(unsaved)
        child.refresh_from_db()
        self.assertEqual(child.parent_id, root.id)

        # Moving child into other_root where 'childa' already exists fails cleanly and rolls back
        with self.assertRaises(ValidationError):
            child.move_to(other_root)
        child.refresh_from_db()
        self.assertEqual(child.parent_id, root.id)

    def test_defensive_traversal_terminates_even_if_corrupted_cycle_injected(self):
        a = Folder.objects.create(owner=self.user_a, name='CycleA')
        b = Folder.objects.create(owner=self.user_a, name='CycleB', parent=a)
        # Simulate corrupted DB state via direct SQL UPDATE bypassing save()
        Folder.objects.filter(pk=a.pk).update(parent=b.pk, tree_path='')
        Folder.objects.filter(pk=b.pk).update(tree_path='')
        a.refresh_from_db()
        b.refresh_from_db()

        # Traversals must terminate cleanly without infinite recursion
        ancestors = a.get_ancestors()
        self.assertLessEqual(len(ancestors), Folder.MAX_DEPTH + 2)
        subtree_ids = a.get_subtree_folder_ids()
        self.assertEqual(set(subtree_ids), {a.id, b.id})
        tree_data = build_folder_tree(self.user_a, active_folder=a)
        self.assertIsInstance(tree_data['tree'], list)


class FolderHierarchyViewAndDeletionTests(TestCase):
    def setUp(self):
        self.user_a = User.objects.create_user(username='alice', password='Password123!')
        self.user_b = User.objects.create_user(username='bob', password='Password123!')
        self.client_a = Client()
        self.client_b = Client()
        self.assertTrue(self.client_a.login(username='alice', password='Password123!'))
        self.assertTrue(self.client_b.login(username='bob', password='Password123!'))
        self.index_url = reverse('gallery:index')
        self.create_url = reverse('gallery:folder_create')

    def _create_photo(self, owner, folder, filename='sample.jpg'):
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

    def test_create_top_level_and_child_folders_via_views(self):
        resp_root = self.client_a.post(
            self.create_url,
            {'name': 'Projects'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_root.status_code, 200)
        root_id = resp_root.json()['id']
        self.assertIsNone(resp_root.json()['parent_id'])

        resp_child = self.client_a.post(
            self.create_url,
            {'name': 'Studio', 'parent': root_id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_child.status_code, 200)
        child_data = resp_child.json()
        self.assertEqual(child_data['parent_id'], root_id)

        child = Folder.objects.get(id=child_data['id'], owner=self.user_a)
        self.assertEqual(child.parent_id, root_id)

    def test_expansion_rendering_and_selected_folder_states(self):
        root = Folder.objects.create(owner=self.user_a, name='Travel')
        sub = Folder.objects.create(owner=self.user_a, name='Europe', parent=root)
        leaf = Folder.objects.create(owner=self.user_a, name='Finland', parent=sub)
        sibling = Folder.objects.create(owner=self.user_a, name='OtherRoot')
        Folder.objects.create(owner=self.user_a, name='OtherChild', parent=sibling)

        # Default view: parents with children render collapsed (aria-expanded="false")
        resp_default = self.client_a.get(self.index_url)
        self.assertEqual(resp_default.status_code, 200)
        self.assertContains(resp_default, 'role="tree"')
        self.assertContains(resp_default, 'role="treeitem"')
        self.assertContains(resp_default, 'role="group"')
        self.assertContains(resp_default, f'aria-controls="folder-children-{root.id}"')
        self.assertContains(resp_default, 'aria-expanded="false"')

        # Selecting leaf auto-expands its ancestor chain and marks leaf active/selected
        resp_leaf = self.client_a.get(f"{self.index_url}?folder={leaf.id}")
        self.assertEqual(resp_leaf.status_code, 200)
        html = resp_leaf.content.decode('utf-8')
        self.assertRegex(
            html,
            rf'<button[^>]*class="folder-toggle-btn[^"]*"[^>]*data-folder-id="{root.id}"[^>]*aria-expanded="true"',
        )
        self.assertRegex(
            html,
            rf'<button[^>]*class="folder-toggle-btn[^"]*"[^>]*data-folder-id="{sub.id}"[^>]*aria-expanded="true"',
        )
        self.assertRegex(
            html,
            rf'<button[^>]*class="folder-toggle-btn[^"]*"[^>]*data-folder-id="{sibling.id}"[^>]*aria-expanded="false"',
        )
        self.assertRegex(
            html,
            rf'<li[^>]*aria-selected="true"[^>]*data-folder-id="{leaf.id}"',
        )
        self.assertRegex(
            html,
            rf'<a[^>]*href="{re.escape(self.index_url)}\?folder={leaf.id}"[^>]*aria-current="page"',
        )
        self.assertContains(resp_leaf, 'TRAVEL')
        self.assertContains(resp_leaf, 'EUROPE')
        self.assertContains(resp_leaf, 'FINLAND')

    def test_safe_deletion_behavior_empty_nonempty_and_recursive(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                empty_folder = Folder.objects.create(owner=self.user_a, name='Empty')
                parent = Folder.objects.create(owner=self.user_a, name='Parent')
                child = Folder.objects.create(owner=self.user_a, name='Child', parent=parent)
                grandchild = Folder.objects.create(owner=self.user_a, name='Grandchild', parent=child)
                photo = self._create_photo(self.user_a, grandchild, 'deep.jpg')
                photo_name = photo.original_file.name
                storage = photo.original_file.storage
                self.assertTrue(storage.exists(photo_name))

                # 1. Empty folder deletes without confirm_recursive
                resp_empty = self.client_a.post(
                    reverse('gallery:folder_delete', kwargs={'pk': empty_folder.id}),
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_empty.status_code, 200)
                self.assertFalse(Folder.objects.filter(id=empty_folder.id).exists())

                # 2. Raw ORM delete on parent with children is blocked by PROTECT
                with self.assertRaises(ProtectedError):
                    parent.delete()

                # 3. HTTP delete on non-empty folder without confirm_recursive is refused (409)
                resp_refused = self.client_a.post(
                    reverse('gallery:folder_delete', kwargs={'pk': parent.id}),
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_refused.status_code, 409)
                payload = resp_refused.json()
                self.assertFalse(payload['success'])
                self.assertTrue(payload['requires_confirmation'])
                self.assertEqual(payload['child_folder_count'], 2)
                self.assertEqual(payload['photo_count'], 1)
                self.assertTrue(Folder.objects.filter(id=parent.id).exists())
                self.assertTrue(Photo.objects.filter(id=photo.id).exists())

                # 4. Non-empty folder with single direct photo also requires confirm_recursive
                resp_grand_refused = self.client_a.post(
                    reverse('gallery:folder_delete', kwargs={'pk': grandchild.id}),
                    follow=True,
                )
                self.assertEqual(resp_grand_refused.status_code, 200)
                self.assertContains(resp_grand_refused, 'is not empty')
                self.assertTrue(Folder.objects.filter(id=grandchild.id).exists())

                # 5. Explicit confirm_recursive deletes entire subtree, photos, and disk files
                resp_confirmed = self.client_a.post(
                    reverse('gallery:folder_delete', kwargs={'pk': parent.id}),
                    data=json.dumps({'confirm_recursive': True}),
                    content_type='application/json',
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_confirmed.status_code, 200)
                self.assertTrue(resp_confirmed.json()['success'])
                self.assertEqual(resp_confirmed.json()['deleted_folders'], 3)
                self.assertFalse(Folder.objects.filter(id__in=[parent.id, child.id, grandchild.id]).exists())
                self.assertFalse(Photo.objects.filter(id=photo.id).exists())
                self.assertFalse(storage.exists(photo_name))

    def test_authorization_and_cross_user_isolation_for_hierarchy_endpoints(self):
        alice_root = Folder.objects.create(owner=self.user_a, name='AliceSecret')
        alice_child = Folder.objects.create(owner=self.user_a, name='AliceChild', parent=alice_root)

        # Anonymous user redirected to login
        anon = Client()
        for url in [
            self.index_url,
            self.create_url,
            reverse('gallery:folder_update', kwargs={'pk': alice_root.id}),
            reverse('gallery:folder_delete', kwargs={'pk': alice_root.id}),
        ]:
            resp = anon.post(url, {'name': 'X'}) if url != self.index_url else anon.get(url)
            self.assertEqual(resp.status_code, 302)

        # Bob cannot view Alice's folder
        resp_view = self.client_b.get(f"{self.index_url}?folder={alice_child.id}")
        self.assertEqual(resp_view.status_code, 404)

        # Bob cannot create a subfolder under Alice's folder
        resp_create = self.client_b.post(
            self.create_url,
            {'name': 'Hijack', 'parent': alice_root.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_create.status_code, 400)
        self.assertFalse(Folder.objects.filter(owner=self.user_b, name='Hijack').exists())

        # Bob cannot update/reparent Alice's folder
        resp_upd = self.client_b.post(
            reverse('gallery:folder_update', kwargs={'pk': alice_child.id}),
            {'name': 'Hacked', 'parent': ''},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_upd.status_code, 404)
        alice_child.refresh_from_db()
        self.assertEqual(alice_child.name, 'AliceChild')
        self.assertEqual(alice_child.parent_id, alice_root.id)

        # Bob cannot delete Alice's folder (even with confirm_recursive=True)
        resp_del = self.client_b.post(
            reverse('gallery:folder_delete', kwargs={'pk': alice_root.id}),
            {'confirm_recursive': 'true'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_del.status_code, 404)
        self.assertTrue(Folder.objects.filter(id=alice_root.id).exists())

        # Alice cannot create a cycle via folder_update endpoint
        resp_cycle = self.client_a.post(
            reverse('gallery:folder_update', kwargs={'pk': alice_root.id}),
            {'name': 'AliceSecret', 'parent': alice_child.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_cycle.status_code, 400)
        alice_root.refresh_from_db()
        self.assertIsNone(alice_root.parent_id)

    def test_library_root_breadcrumb_navigation_and_isolation(self):
        root_a = Folder.objects.create(owner=self.user_a, name='Trips')
        child_a = Folder.objects.create(owner=self.user_a, name='Japan', parent=root_a)
        leaf_a = Folder.objects.create(owner=self.user_a, name='Kyoto', parent=child_a)
        Folder.objects.create(owner=self.user_b, name='BobPrivate')

        # Nested folder renders clickable Library root link alongside existing ancestor links
        resp_leaf = self.client_a.get(f"{self.index_url}?folder={leaf_a.id}")
        self.assertEqual(resp_leaf.status_code, 200)
        html_leaf = resp_leaf.content.decode('utf-8')
        self.assertRegex(
            html_leaf,
            rf'<a[^>]*href="{re.escape(self.index_url)}"[^>]*class="breadcrumb-root"[^>]*>\s*LIBRARY\s*</a>',
        )
        self.assertRegex(
            html_leaf,
            rf'<a[^>]*href="{re.escape(self.index_url)}\?folder={root_a.id}"[^>]*class="breadcrumb-ancestor"',
        )
        self.assertRegex(
            html_leaf,
            rf'<a[^>]*href="{re.escape(self.index_url)}\?folder={child_a.id}"[^>]*class="breadcrumb-ancestor"',
        )
        self.assertRegex(
            html_leaf,
            rf'<span[^>]*class="breadcrumb-current"[^>]*data-folder-id="{leaf_a.id}"[^>]*>KYOTO</span>',
        )

        # All Media view also renders clickable Library root link
        resp_all = self.client_a.get(f"{self.index_url}?folder=all")
        self.assertEqual(resp_all.status_code, 200)
        self.assertRegex(
            resp_all.content.decode('utf-8'),
            rf'<a[^>]*href="{re.escape(self.index_url)}"[^>]*class="breadcrumb-root"[^>]*>\s*LIBRARY\s*</a>',
        )

        # Following the Library root link opens authenticated user's media root without exposing other users' folders
        resp_root = self.client_a.get(self.index_url)
        self.assertEqual(resp_root.status_code, 200)
        self.assertIsNone(resp_root.context['active_folder'])
        self.assertFalse(resp_root.context['all_media_mode'])
        self.assertContains(resp_root, 'CHOOSE A FOLDER')
        self.assertContains(resp_root, 'Trips')
        self.assertNotContains(resp_root, 'BobPrivate')

    def test_long_nested_breadcrumb_renders_single_line_scrollable_container(self):
        parent = None
        folders = []
        long_names = [
            'Archive_2026_Collection',
            'International_Expeditions',
            'Northern_Hemisphere_Scandinavia',
            'Winter_Photography_Sessions_Long_Folder_Name_Check',
        ]
        for name in long_names:
            parent = Folder.objects.create(owner=self.user_a, name=name, parent=parent)
            folders.append(parent)

        leaf = folders[-1]
        resp = self.client_a.get(f"{self.index_url}?folder={leaf.id}")
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')

        self.assertIn('<nav class="breadcrumb-trail" aria-label="Breadcrumb">', html)
        self.assertIn(f'<a href="{self.index_url}" class="breadcrumb-root" draggable="false">LIBRARY</a>', html)
        for ancestor in folders[:-1]:
            self.assertRegex(
                html,
                rf'<a[^>]*href="{re.escape(self.index_url)}\?folder={ancestor.id}"[^>]*class="breadcrumb-ancestor"[^>]*data-folder-id="{ancestor.id}"[^>]*draggable="false">{re.escape(ancestor.name.upper())}</a>',
            )
        self.assertRegex(
            html,
            rf'<span[^>]*class="breadcrumb-current"[^>]*data-folder-id="{leaf.id}"[^>]*>{re.escape(leaf.name.upper())}</span>',
        )

    def test_immediate_child_folders_displayed_in_main_content_and_isolated(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                parent = Folder.objects.create(owner=self.user_a, name='Expeditions')
                child_empty = Folder.objects.create(owner=self.user_a, name='EmptyChild', parent=parent)
                child_with_photo = Folder.objects.create(owner=self.user_a, name='ActiveChild', parent=parent)
                grandchild = Folder.objects.create(owner=self.user_a, name='DeepGrandchild', parent=child_with_photo)
                bob_folder = Folder.objects.create(owner=self.user_b, name='BobHiddenFolder')

                self._create_photo(self.user_a, parent, 'parent_shot.jpg')
                self._create_photo(self.user_a, child_with_photo, 'child_shot.jpg')

                # 1. Opening Parent shows immediate children (including empty) + Parent's photo, but NOT grandchild or Bob's folder
                resp_parent = self.client_a.get(f"{self.index_url}?folder={parent.id}")
                self.assertEqual(resp_parent.status_code, 200)
                html_parent = resp_parent.content.decode('utf-8')
                grid_match = re.search(r'<div class="folder-grid" id="child-folders-grid">(.*?)</div>\s*</section>', html_parent, re.S)
                self.assertIsNotNone(grid_match)
                child_grid_html = grid_match.group(1)

                self.assertIn(f'href="{self.index_url}?folder={child_empty.id}"', child_grid_html)
                self.assertIn('EmptyChild', child_grid_html)
                self.assertIn('0 photos', child_grid_html.lower())
                self.assertIn(f'href="{self.index_url}?folder={child_with_photo.id}"', child_grid_html)
                self.assertIn('ActiveChild', child_grid_html)
                self.assertIn('1 photo', child_grid_html.lower())
                self.assertNotIn('DeepGrandchild', child_grid_html)
                self.assertNotIn('BobHiddenFolder', html_parent)
                self.assertIn('parent_shot.jpg', html_parent)
                self.assertIn('id="main-photo-grid"', html_parent)

                # 2. Opening ActiveChild reveals DeepGrandchild as an immediate child folder card
                resp_child = self.client_a.get(f"{self.index_url}?folder={child_with_photo.id}")
                self.assertEqual(resp_child.status_code, 200)
                html_child = resp_child.content.decode('utf-8')
                self.assertIn(f'href="{self.index_url}?folder={grandchild.id}"', html_child)
                self.assertIn('DeepGrandchild', html_child)
                self.assertIn('child_shot.jpg', html_child)

                # 3. Folder with child folders and 0 direct photos still shows child folder cards without empty-photo banner
                parent_no_photos = Folder.objects.create(owner=self.user_a, name='ContainerOnly')
                sub_only = Folder.objects.create(owner=self.user_a, name='NestedEmpty', parent=parent_no_photos)
                resp_container = self.client_a.get(f"{self.index_url}?folder={parent_no_photos.id}")
                self.assertEqual(resp_container.status_code, 200)
                html_container = resp_container.content.decode('utf-8')
                self.assertIn(f'href="{self.index_url}?folder={sub_only.id}"', html_container)
                self.assertIn('NestedEmpty', html_container)
                self.assertNotIn('NO PHOTOS IN THIS FOLDER', html_container)

                # 4. Leaf folder with no children and no photos keeps empty state
                resp_empty = self.client_a.get(f"{self.index_url}?folder={child_empty.id}")
                self.assertEqual(resp_empty.status_code, 200)
                self.assertNotIn('id="child-folders-grid"', resp_empty.content.decode('utf-8'))
                self.assertContains(resp_empty, 'NO PHOTOS IN THIS FOLDER')

                # 5. User B cannot view User A's folder or its child cards
                resp_bob = self.client_b.get(f"{self.index_url}?folder={parent.id}")
                self.assertEqual(resp_bob.status_code, 404)
                self.assertFalse(Folder.objects.filter(id=bob_folder.id, parent=parent).exists())

                # 6. Library root shows all main (top-level) folders for User A, not nested children or Bob's folders
                resp_root = self.client_a.get(self.index_url)
                self.assertEqual(resp_root.status_code, 200)
                html_root = resp_root.content.decode('utf-8')
                root_grid_match = re.search(r'<div class="folder-grid" id="child-folders-grid">(.*?)</div>\s*</section>', html_root, re.S)
                self.assertIsNotNone(root_grid_match)
                root_grid_html = root_grid_match.group(1)

                self.assertIn('FOLDERS (2)', html_root)
                self.assertIn(f'href="{self.index_url}?folder={parent.id}"', root_grid_html)
                self.assertIn('Expeditions', root_grid_html)
                self.assertIn(f'href="{self.index_url}?folder={parent_no_photos.id}"', root_grid_html)
                self.assertIn('ContainerOnly', root_grid_html)
                self.assertNotIn('EmptyChild', root_grid_html)
                self.assertNotIn('ActiveChild', root_grid_html)
                self.assertNotIn('DeepGrandchild', root_grid_html)
                self.assertNotIn('BobHiddenFolder', html_root)
                self.assertNotIn('Select a folder in the sidebar to inspect its media.', html_root)

                # 7. Library root for a user with no folders still shows empty-state prompt
                user_c = User.objects.create_user(username='charlie', password='Password123!')
                client_c = Client()
                self.assertTrue(client_c.login(username='charlie', password='Password123!'))
                resp_c_root = client_c.get(self.index_url)
                self.assertEqual(resp_c_root.status_code, 200)
                self.assertNotIn('id="child-folders-grid"', resp_c_root.content.decode('utf-8'))
                self.assertContains(resp_c_root, 'Select a folder in the sidebar to inspect its media.')


class PhotoSelectionModeUiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='selector', password='Password123!')
        self.client = Client()
        self.assertTrue(self.client.login(username='selector', password='Password123!'))
        self.folder = Folder.objects.create(owner=self.user, name='SelectFolder')
        self.empty_folder = Folder.objects.create(owner=self.user, name='EmptySelectFolder')
        self.index_url = reverse('gallery:index')

    def _create_photo(self, filename='sel.jpg'):
        img = Image.new('RGB', (40, 40), color='blue')
        buf = io.BytesIO()
        img.save(buf, format='JPEG')
        buf.seek(0)
        uploaded = SimpleUploadedFile(filename, buf.read(), content_type='image/jpeg')
        return Photo.objects.create(
            owner=self.user,
            folder=self.folder,
            original_file=uploaded,
            original_filename=filename,
            file_format='JPEG',
            file_size=128,
            width=40,
            height=40,
        )

    def test_selection_mode_controls_hidden_initially_and_absent_when_empty(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                p1 = self._create_photo('one.jpg')
                p2 = self._create_photo('two.jpg')
                nested = Folder.objects.create(owner=self.user, name='NestedDest', parent=self.folder)
                other_user = User.objects.create_user(username='otherpicker', password='Password123!')
                other_folder = Folder.objects.create(owner=other_user, name='OtherUserSecretFolder')

                resp = self.client.get(f"{self.index_url}?folder={self.folder.id}")
                self.assertEqual(resp.status_code, 200)
                html = resp.content.decode('utf-8')

                # Select button is visible; Select All, Clear All, Move Selected, Delete Selected, Cancel, and selected count start hidden
                self.assertIn('id="photo-select-mode-btn"', html)
                self.assertRegex(html, r'<button[^>]*id="photo-select-all-btn"[^>]*\bhidden\b')
                self.assertRegex(html, r'<button[^>]*id="photo-clear-all-btn"[^>]*\bhidden\b')
                self.assertRegex(html, r'<button[^>]*id="photo-move-selected-btn"[^>]*\bhidden\b[^>]*\bdisabled\b')
                self.assertRegex(html, r'<button[^>]*id="photo-delete-selected-btn"[^>]*\bhidden\b[^>]*\bdisabled\b')
                self.assertRegex(html, r'<button[^>]*id="photo-select-cancel-btn"[^>]*\bhidden\b')
                self.assertRegex(html, r'<span[^>]*id="photo-selection-count"[^>]*\bhidden\b')

                # Destination folder picker and bulk delete confirmation modals render cleanly
                self.assertIn('id="move-photos-modal"', html)
                self.assertIn('id="delete-photos-modal"', html)
                self.assertIn('role="dialog"', html)
                self.assertRegex(html, r'<button[^>]*id="move-photos-confirm-btn"[^>]*\bdisabled\b')
                self.assertIn(f'data-folder-id="{self.folder.id}"', html)
                self.assertIn(f'data-folder-id="{nested.id}"', html)
                self.assertIn('NestedDest', html)
                self.assertNotIn(f'data-folder-id="{other_folder.id}"', html)
                self.assertNotIn('OtherUserSecretFolder', html)

                # Selection checkboxes exist on each photo card but start hidden and unchecked
                for photo in (p1, p2):
                    self.assertRegex(
                        html,
                        rf'<button[^>]*class="photo-card-select-btn"[^>]*role="checkbox"[^>]*aria-checked="false"[^>]*data-photo-id="{photo.id}"[^>]*\bhidden\b',
                    )

                # Empty folder does not render Select, Select All, Clear All, Move Selected, or Delete Selected buttons
                resp_empty = self.client.get(f"{self.index_url}?folder={self.empty_folder.id}")
                self.assertEqual(resp_empty.status_code, 200)
                empty_html = resp_empty.content.decode('utf-8')
                self.assertNotIn('id="photo-select-mode-btn"', empty_html)
                self.assertNotIn('id="photo-select-all-btn"', empty_html)
                self.assertNotIn('id="photo-clear-all-btn"', empty_html)
                self.assertNotIn('id="photo-move-selected-btn"', empty_html)
                self.assertNotIn('id="photo-delete-selected-btn"', empty_html)

    def test_sidebar_folder_three_dot_action_menu_replaces_direct_trash_icon(self):
        resp = self.client.get(self.index_url)
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')

        for folder in (self.folder, self.empty_folder):
            self.assertRegex(
                html,
                rf'<button[^>]*class="folder-actions-btn"[^>]*data-folder-id="{folder.id}"[^>]*aria-haspopup="menu"[^>]*aria-expanded="false"[^>]*aria-label="Open actions for {re.escape(folder.name)}"',
            )
            self.assertRegex(
                html,
                rf'<div[^>]*class="folder-actions-dropdown"[^>]*id="folder-actions-menu-{folder.id}"[^>]*role="menu"[^>]*\bhidden\b',
            )
            self.assertRegex(
                html,
                rf'<button[^>]*class="folder-action-menu-item folder-action-add-child add-child-folder-btn"[^>]*role="menuitem"[^>]*data-folder-id="{folder.id}"[^>]*data-folder-name="{re.escape(folder.name)}"',
            )
            self.assertRegex(
                html,
                rf'<button[^>]*class="folder-action-menu-item folder-action-rename rename-folder-btn"[^>]*role="menuitem"[^>]*data-folder-id="{folder.id}"[^>]*data-folder-name="{re.escape(folder.name)}"',
            )
            self.assertRegex(
                html,
                rf'<button[^>]*class="folder-action-menu-item folder-action-delete delete-folder-btn"[^>]*role="menuitem"[^>]*data-folder-id="{folder.id}"[^>]*data-folder-name="{re.escape(folder.name)}"',
            )

        self.assertIn('id="rename-folder-modal"', html)
        self.assertIn('id="add-child-folder-modal"', html)
        # Direct standalone trash icon button should no longer be rendered outside the dropdown menu
        self.assertNotIn('aria-label="Delete folder ', html)

    def test_rename_folder_endpoint_validation_authorization_and_contents(self):
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                parent = Folder.objects.create(owner=self.user, name='Trips')
                sibling = Folder.objects.create(owner=self.user, name='Existing', parent=parent)
                target = Folder.objects.create(owner=self.user, name='Kyoto', parent=parent)
                photo = self._create_photo('temple.jpg')
                photo.folder = target
                photo.save(update_fields=['folder'])

                update_url = reverse('gallery:folder_update', kwargs={'pk': target.id})

                # 1. Anonymous, GET, and missing CSRF rejected
                anon = Client()
                self.assertEqual(anon.post(update_url, {'name': 'Osaka'}).status_code, 302)
                self.assertEqual(self.client.get(update_url).status_code, 405)

                csrf_client = Client(enforce_csrf_checks=True)
                self.assertTrue(csrf_client.login(username='selector', password='Password123!'))
                self.assertEqual(csrf_client.post(update_url, {'name': 'Osaka'}).status_code, 403)

                # 2. Unauthorized user cannot rename another user's folder
                other_user = User.objects.create_user(username='intruder', password='Password123!')
                other_client = Client()
                self.assertTrue(other_client.login(username='intruder', password='Password123!'))
                resp_other = other_client.post(
                    update_url,
                    {'name': 'Stolen'},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_other.status_code, 404)
                target.refresh_from_db()
                self.assertEqual(target.name, 'Kyoto')

                # 3. Empty, oversized, duplicate sibling, and filesystem path names rejected
                for bad_name in [
                    '',
                    '   ',
                    'x' * 256,
                    'existing',
                    '/etc/passwd',
                    'C:\\Windows\\System32',
                    'sub/folder',
                    'sub\\folder',
                    '..',
                    '.',
                ]:
                    resp_bad = self.client.post(
                        update_url,
                        {'name': bad_name},
                        HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                    )
                    self.assertEqual(resp_bad.status_code, 400, f"Expected 400 for name {bad_name!r}")
                    self.assertFalse(resp_bad.json()['success'])
                    target.refresh_from_db()
                    self.assertEqual(target.name, 'Kyoto')

                # 4. Valid rename trims whitespace, preserves parent & photo contents, and updates breadcrumb
                resp_ok = self.client.post(
                    update_url,
                    {'name': '  Kyoto Spring  '},
                    HTTP_X_REQUESTED_WITH='XMLHttpRequest',
                )
                self.assertEqual(resp_ok.status_code, 200)
                data = resp_ok.json()
                self.assertTrue(data['success'])
                self.assertEqual(data['name'], 'Kyoto Spring')
                self.assertEqual(data['parent_id'], parent.id)

                target.refresh_from_db()
                self.assertEqual(target.name, 'Kyoto Spring')
                self.assertEqual(target.parent_id, parent.id)
                photo.refresh_from_db()
                self.assertEqual(photo.folder_id, target.id)
                self.assertEqual(sibling.name, 'Existing')

                # Breadcrumb exposes data-folder-id for live updates and renders updated name
                resp_page = self.client.get(f"{self.index_url}?folder={target.id}")
                self.assertEqual(resp_page.status_code, 200)
                page_html = resp_page.content.decode('utf-8')
                self.assertIn(f'data-folder-id="{parent.id}"', page_html)
                self.assertIn(f'<span class="breadcrumb-current" data-folder-id="{target.id}">KYOTO SPRING</span>', page_html)

    def test_folder_update_blocks_descendant_move_and_sibling_name_collision(self):
        root = Folder.objects.create(owner=self.user, name='Archive')
        child = Folder.objects.create(owner=self.user, name='2025', parent=root)
        grand = Folder.objects.create(owner=self.user, name='Raw', parent=child)
        other_root = Folder.objects.create(owner=self.user, name='Exports')
        Folder.objects.create(owner=self.user, name='2025', parent=other_root)

        update_root_url = reverse('gallery:folder_update', kwargs={'pk': root.id})
        resp_cycle = self.client.post(
            update_root_url,
            {'name': 'Archive', 'parent': grand.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_cycle.status_code, 400)
        self.assertFalse(resp_cycle.json()['success'])
        root.refresh_from_db()
        self.assertIsNone(root.parent_id)

        update_child_url = reverse('gallery:folder_update', kwargs={'pk': child.id})
        resp_dup_move = self.client.post(
            update_child_url,
            {'name': '  2025  ', 'parent': other_root.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_dup_move.status_code, 400)
        self.assertFalse(resp_dup_move.json()['success'])
        child.refresh_from_db()
        self.assertEqual(child.parent_id, root.id)

    def test_add_child_folder_endpoint_validation_authorization_and_grids(self):
        parent = Folder.objects.create(owner=self.user, name='Projects')
        existing_child = Folder.objects.create(owner=self.user, name='ExistingChild', parent=parent)
        other_user = User.objects.create_user(username='other_creator', password='Password123!')
        other_folder = Folder.objects.create(owner=other_user, name='OtherRoot')

        create_url = reverse('gallery:folder_create')

        # 1. Anonymous, GET, and missing CSRF rejected
        anon = Client()
        self.assertEqual(anon.post(create_url, {'name': 'Child', 'parent': parent.id}).status_code, 302)
        self.assertEqual(self.client.get(create_url).status_code, 405)

        csrf_client = Client(enforce_csrf_checks=True)
        self.assertTrue(csrf_client.login(username='selector', password='Password123!'))
        self.assertEqual(csrf_client.post(create_url, {'name': 'Child', 'parent': parent.id}).status_code, 403)

        # 2. Unauthorized parent folder rejected
        resp_unauth = self.client.post(
            create_url,
            {'name': 'HijackChild', 'parent': other_folder.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_unauth.status_code, 400)
        self.assertFalse(Folder.objects.filter(owner=self.user, name='HijackChild').exists())

        # 3. Empty, oversized, duplicate sibling, and filesystem path names rejected
        for bad_name in [
            '',
            '   ',
            'x' * 256,
            'existingchild',
            '/etc/passwd',
            'C:\\Windows',
            'nested/path',
            'nested\\path',
            '..',
            '.',
        ]:
            resp_bad = self.client.post(
                create_url,
                {'name': bad_name, 'parent': parent.id},
                HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            )
            self.assertEqual(resp_bad.status_code, 400, f"Expected 400 for name {bad_name!r}")
            self.assertFalse(resp_bad.json()['success'])

        self.assertEqual(Folder.objects.filter(owner=self.user, parent=parent).count(), 1)
        self.assertEqual(existing_child.parent_id, parent.id)

        # 4. Valid child creation trims name and appears in sidebar + open parent's main content grid
        resp_ok = self.client.post(
            create_url,
            {'name': '  Drafts 2026  ', 'parent': parent.id},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp_ok.status_code, 200)
        payload = resp_ok.json()
        self.assertTrue(payload['success'])
        self.assertEqual(payload['name'], 'Drafts 2026')
        self.assertEqual(payload['parent_id'], parent.id)

        created = Folder.objects.get(id=payload['id'], owner=self.user)
        self.assertEqual(created.parent_id, parent.id)

        parent_page = self.client.get(f"{self.index_url}?folder={parent.id}")
        self.assertEqual(parent_page.status_code, 200)
        html = parent_page.content.decode('utf-8')
        self.assertIn(f'data-active-folder-id="{parent.id}"', html)
        self.assertIn(f'href="/?folder={created.id}"', html)
        self.assertIn('Drafts 2026', html)

    def test_deep_sidebar_tree_preserves_hierarchy_and_clean_accessible_names(self):
        l1 = Folder.objects.create(owner=self.user, name='Folder')
        l2 = Folder.objects.create(owner=self.user, name='Folder 2', parent=l1)
        l3 = Folder.objects.create(owner=self.user, name='Folder 3', parent=l2)
        l4 = Folder.objects.create(owner=self.user, name='Folder 4', parent=l3)
        l5 = Folder.objects.create(owner=self.user, name='Folder 5', parent=l4)

        resp = self.client.get(f"{self.index_url}?folder={l5.id}")
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode('utf-8')

        # Hierarchy is preserved (all 5 depths + expanded parent toggles + three-dot buttons)
        for depth, folder in enumerate((l1, l2, l3, l4, l5)):
            self.assertRegex(
                html,
                rf'<li[^>]*class="folder-tree-node"[^>]*data-folder-id="{folder.id}"[^>]*data-depth="{depth}"',
            )
            self.assertIn(f'aria-label="Open actions for {folder.name}"', html)
            # Accessible folder name contains no decorative '>' text prefix
            self.assertRegex(
                html,
                rf'<span[^>]*class="folder-name"[^>]*>{re.escape(folder.name)}</span>',
            )

        for parent in (l1, l2, l3, l4):
            self.assertRegex(
                html,
                rf'<button[^>]*class="folder-toggle-btn[^"]*"[^>]*data-folder-id="{parent.id}"[^>]*aria-expanded="true"',
            )
