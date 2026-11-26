from django.conf import settings
from django.db import models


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
