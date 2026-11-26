import os
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from django.db.models.signals import post_delete
from django.dispatch import receiver
from gallery.services.storage_service import (
    upload_original_to,
    upload_preview_to,
    upload_thumbnail_to,
)


class Folder(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='folders')
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ('owner', 'name')
        ordering = ['name']

    def __str__(self):
        return f"{self.name} ({self.owner.username})"


class Tag(models.Model):
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='tags')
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
    owner = models.ForeignKey(User, on_delete=models.CASCADE, related_name='photos')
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
