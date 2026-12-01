import os
from collections import deque
from django.conf import settings
from django.db import models, transaction
from django.db.models import F, Q
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.db.models.signals import post_delete
from django.dispatch import receiver
from gallery.services.storage_service import (
    upload_original_to,
    upload_preview_to,
    upload_thumbnail_to,
)


def validate_folder_name(raw_name):
    """Trim and validate a folder name, rejecting empty values and filesystem paths."""
    name = (raw_name or '').strip()
    if not name:
        raise ValidationError({'name': 'Folder name cannot be empty.'})
    if (
        '/' in name
        or '\\' in name
        or '\x00' in name
        or name in ('.', '..')
        or (len(name) >= 2 and name[1] == ':' and name[0].isalpha())
    ):
        raise ValidationError({'name': 'Folder name cannot be a filesystem path or contain path separators.'})
    return name


class Folder(models.Model):
    MAX_DEPTH = 10

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='folders')
    parent = models.ForeignKey(
        'self',
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name='children',
    )
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        indexes = [
            models.Index(fields=['owner', 'parent', 'name'], name='folder_owner_parent_name_idx'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(parent__isnull=True) | ~Q(parent=F('id')),
                name='folder_prevent_self_parent',
            ),
            models.UniqueConstraint(
                fields=['owner', 'name'],
                condition=Q(parent__isnull=True),
                name='unique_root_folder_name_per_owner',
            ),
            models.UniqueConstraint(
                fields=['owner', 'parent', 'name'],
                condition=Q(parent__isnull=False),
                name='unique_child_folder_name_per_parent',
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.owner.username})"

    def get_ancestors(self):
        """Return ancestor folders ordered from root down to immediate parent."""
        ancestors = []
        visited = set()
        if self.pk is not None:
            visited.add(self.pk)
        current_id = self.parent_id
        steps = 0
        while current_id is not None and steps < self.MAX_DEPTH + 2:
            if current_id in visited:
                break
            visited.add(current_id)
            parent_obj = Folder.objects.only('id', 'owner_id', 'parent_id', 'name').filter(pk=current_id).first()
            if parent_obj is None:
                break
            ancestors.append(parent_obj)
            current_id = parent_obj.parent_id
            steps += 1
        ancestors.reverse()
        return ancestors

    def get_depth(self):
        """Return 0-based nesting depth (0 for top-level folders)."""
        return len(self.get_ancestors())

    def _max_descendant_offset(self):
        """Return maximum number of levels below this folder using bounded BFS."""
        if self.pk is None:
            return 0
        visited = {self.pk}
        frontier = [self.pk]
        levels = 0
        while frontier and levels < self.MAX_DEPTH + 1:
            child_ids = list(
                Folder.objects.filter(parent_id__in=frontier, owner_id=self.owner_id)
                .values_list('id', flat=True)
            )
            next_frontier = []
            for cid in child_ids:
                if cid not in visited:
                    visited.add(cid)
                    next_frontier.append(cid)
            if not next_frontier:
                break
            levels += 1
            frontier = next_frontier
        return levels

    def validate_hierarchy(self):
        """Enforce same-owner parent, no self-parenting, no cycles, and max depth."""
        if not self.parent_id:
            return

        if self.pk is not None and self.parent_id == self.pk:
            raise ValidationError({'parent': 'A folder cannot be its own parent.'})

        parent_obj = Folder.objects.only('id', 'owner_id', 'parent_id').filter(pk=self.parent_id).first()
        if parent_obj is None:
            raise ValidationError({'parent': 'Selected parent folder does not exist.'})

        if self.owner_id is not None and parent_obj.owner_id != self.owner_id:
            raise ValidationError({'parent': 'Parent and child folders must belong to the same user.'})

        visited = set()
        if self.pk is not None:
            visited.add(self.pk)

        current = parent_obj
        ancestor_count = 0
        while current is not None:
            if current.pk in visited:
                raise ValidationError({'parent': 'Circular folder ancestry is not allowed.'})
            if self.owner_id is not None and current.owner_id != self.owner_id:
                raise ValidationError({'parent': 'Parent and child folders must belong to the same user.'})
            visited.add(current.pk)
            ancestor_count += 1
            if ancestor_count >= self.MAX_DEPTH:
                raise ValidationError({'parent': f'Maximum folder nesting depth ({self.MAX_DEPTH}) exceeded.'})
            if current.parent_id is None:
                break
            current = Folder.objects.only('id', 'owner_id', 'parent_id').filter(pk=current.parent_id).first()

        if self.pk is not None:
            descendant_offset = self._max_descendant_offset()
            if ancestor_count + descendant_offset >= self.MAX_DEPTH:
                raise ValidationError({'parent': f'Maximum folder nesting depth ({self.MAX_DEPTH}) exceeded.'})

    def clean(self):
        super().clean()
        self.name = validate_folder_name(self.name)

        self.validate_hierarchy()

        if self.owner_id is not None:
            dup_qs = Folder.objects.filter(
                owner_id=self.owner_id,
                parent_id=self.parent_id,
                name__iexact=self.name,
            )
            if self.pk is not None:
                dup_qs = dup_qs.exclude(pk=self.pk)
            if dup_qs.exists():
                raise ValidationError({'name': f"Folder '{self.name}' already exists."})

    def save(self, *args, **kwargs):
        update_fields = kwargs.get('update_fields')
        should_validate_hierarchy = (
            update_fields is None
            or any(f in update_fields for f in ('parent', 'parent_id', 'owner', 'owner_id'))
        )
        if should_validate_hierarchy:
            self.validate_hierarchy()
        super().save(*args, **kwargs)

    def is_empty(self):
        """Return True only if the folder has neither direct photos nor child folders."""
        return not self.photos.exists() and not self.children.exists()

    def get_subtree_folder_ids(self):
        """Return BFS-ordered folder IDs starting with self.id (bounded against cycles)."""
        if self.pk is None:
            return []
        ordered_ids = [self.pk]
        visited = {self.pk}
        queue = deque([self.pk])
        while queue:
            batch = []
            while queue:
                batch.append(queue.popleft())
            child_ids = list(
                Folder.objects.filter(parent_id__in=batch, owner_id=self.owner_id)
                .values_list('id', flat=True)
            )
            for cid in child_ids:
                if cid not in visited:
                    visited.add(cid)
                    ordered_ids.append(cid)
                    queue.append(cid)
        return ordered_ids

    def get_subtree_counts(self):
        """Return (descendant_folder_count, total_photo_count) for this folder subtree."""
        folder_ids = self.get_subtree_folder_ids()
        descendant_count = max(0, len(folder_ids) - 1)
        photo_count = Photo.objects.filter(owner_id=self.owner_id, folder_id__in=folder_ids).count()
        return descendant_count, photo_count

    def delete_subtree(self):
        """Safely delete this folder and all descendant folders & photos bottom-up."""
        folder_ids = self.get_subtree_folder_ids()
        with transaction.atomic():
            folders_by_id = Folder.objects.in_bulk(folder_ids)
            for fid in reversed(folder_ids):
                folder_obj = folders_by_id.get(fid)
                if folder_obj is not None:
                    folder_obj.delete()
        return len(folder_ids)


class Tag(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='tags')
    name = models.CharField(max_length=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('owner', 'name')
        ordering = ['name']

    def save(self, *args, **kwargs):
        self.name = self.name.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Photo(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='photos')
    folder = models.ForeignKey(Folder, on_delete=models.CASCADE, related_name='photos', null=True, blank=True)
    original_file = models.FileField(upload_to=upload_original_to)
    preview_image = models.ImageField(upload_to=upload_preview_to, null=True, blank=True)
    thumbnail = models.ImageField(upload_to=upload_thumbnail_to, null=True, blank=True)
    original_filename = models.CharField(max_length=255)
    file_format = models.CharField(max_length=20)  # JPEG, PNG, RAW, GIF
    file_size = models.BigIntegerField(default=0)  # bytes
    width = models.PositiveIntegerField(default=0)
    height = models.PositiveIntegerField(default=0)
    description = models.TextField(blank=True, default='')
    is_favourite = models.BooleanField(default=False)
    tags = models.ManyToManyField(Tag, blank=True, related_name='photos')
    date_added = models.DateTimeField(auto_now_add=True)
    date_modified = models.DateTimeField(auto_now=True)
    date_created = models.DateTimeField(default=timezone.now)
    metadata_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-date_added']

    def __str__(self):
        return f"{self.original_filename} ({self.owner.username})"

    @property
    def file_size_formatted(self):
        bytes_size = self.file_size
        if bytes_size < 1024:
            return f"{bytes_size} B"
        elif bytes_size < 1024 * 1024:
            return f"{bytes_size / 1024:.1f} KB"
        elif bytes_size < 1024 * 1024 * 1024:
            return f"{bytes_size / (1024 * 1024):.1f} MB"
        else:
            return f"{bytes_size / (1024 * 1024 * 1024):.2f} GB"

    @property
    def dimensions_formatted(self):
        if self.width and self.height:
            return f"{self.width} × {self.height}"
        return "Unknown"


@receiver(post_delete, sender=Photo)
def auto_delete_photo_files_on_delete(sender, instance, **kwargs):
    """Deletes files from filesystem when corresponding Photo object is deleted."""
    for field in [instance.original_file, instance.preview_image, instance.thumbnail]:
        if field and hasattr(field, 'path') and os.path.isfile(field.path):
            try:
                os.remove(field.path)
            except Exception:
                pass
