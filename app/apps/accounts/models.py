from django.conf import settings
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from gallery.services.storage_service import upload_profile_picture_to


class UserPreference(models.Model):
    """Per-user UI preferences (currently colour scheme)."""

    THEME_DARK = 'dark'
    THEME_LIGHT = 'light'
    DEFAULT_THEME = THEME_DARK

    THEME_CHOICES = [
        (THEME_DARK, 'Dark'),
        (THEME_LIGHT, 'Light'),
    ]
    VALID_THEMES = {THEME_DARK, THEME_LIGHT}

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='preference',
    )
    theme = models.CharField(
        max_length=16,
        choices=THEME_CHOICES,
        default=DEFAULT_THEME,
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username} ({self.theme})"

    @classmethod
    def normalize_theme(cls, value):
        """Return a valid theme value or fall back safely to the default."""
        if isinstance(value, str):
            normalized = value.strip().lower()
            if normalized in cls.VALID_THEMES:
                return normalized
        return cls.DEFAULT_THEME

    @classmethod
    def get_theme_for_user(cls, user):
        """Return the authenticated user's saved theme or safe default."""
        if not user or not user.is_authenticated:
            return cls.DEFAULT_THEME
        saved = (
            cls.objects.filter(user=user)
            .values_list('theme', flat=True)
            .first()
        )
        return cls.normalize_theme(saved)


class UserProfile(models.Model):
    """Per-user profile extension storing optional avatar via configured media storage."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    profile_picture = models.ImageField(
        upload_to=upload_profile_picture_to,
        null=True,
        blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile ({self.user.username})"

    def delete_picture_file(self, old_name=None):
        """Remove a stored profile picture file through Django's configured storage backend."""
        target_name = old_name if old_name is not None else (self.profile_picture.name if self.profile_picture else '')
        if not target_name:
            return
        storage = self.profile_picture.storage
        try:
            if storage.exists(target_name):
                storage.delete(target_name)
        except Exception:
            pass


@receiver(post_delete, sender=UserProfile)
def auto_delete_profile_picture_on_delete(sender, instance, **kwargs):
    """Ensure profile picture files are removed from storage when UserProfile is deleted."""
    instance.delete_picture_file()
