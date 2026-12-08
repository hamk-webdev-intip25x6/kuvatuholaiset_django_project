from django.apps import apps
from django.conf import settings
from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.db import models
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from gallery.services.storage_service import upload_profile_picture_to


class UserManager(BaseUserManager):
    """Manager for custom username-only User model (no email field)."""

    use_in_migrations = True

    def _create_user(self, username, password, **extra_fields):
        if not username:
            raise ValueError(_('The given username must be set'))
        GlobalUserModel = apps.get_model(
            self.model._meta.app_label, self.model._meta.object_name
        )
        username = GlobalUserModel.normalize_username(username)
        user = self.model(username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, username, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', False)
        extra_fields.setdefault('is_superuser', False)
        return self._create_user(username, password, **extra_fields)

    def create_superuser(self, username, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)

        if extra_fields.get('is_staff') is not True:
            raise ValueError(_('Superuser must have is_staff=True.'))
        if extra_fields.get('is_superuser') is not True:
            raise ValueError(_('Superuser must have is_superuser=True.'))

        return self._create_user(username, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    """Custom user model authenticated by username and password without an email field."""

    MAX_USERNAME_LENGTH = 25
    username_validator = UnicodeUsernameValidator()

    username = models.CharField(
        _('username'),
        max_length=MAX_USERNAME_LENGTH,
        unique=True,
        help_text=_('Required. 25 characters or fewer. Letters, digits and @/./+/-/_ only.'),
        validators=[username_validator],
        error_messages={
            'unique': _('A user with that username already exists.'),
        },
    )
    is_staff = models.BooleanField(
        _('staff status'),
        default=False,
        help_text=_('Designates whether the user can log into this admin site.'),
    )
    is_active = models.BooleanField(
        _('active'),
        default=True,
        help_text=_(
            'Designates whether this user should be treated as active. '
            'Unselect this instead of deleting accounts.'
        ),
    )
    date_joined = models.DateTimeField(_('date joined'), default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = 'username'
    REQUIRED_FIELDS = []

    class Meta:
        verbose_name = _('user')
        verbose_name_plural = _('users')

    def get_full_name(self):
        return self.username

    def get_short_name(self):
        return self.username

    def __str__(self):
        return self.username


class UserPreference(models.Model):
    """Per-user UI preferences (currently colour scheme)."""

    THEME_DARK = 'dark'
    THEME_LIGHT = 'light'
    DEFAULT_THEME = THEME_DARK

    THEME_CHOICES = [
        (THEME_DARK, _('Dark')),
        (THEME_LIGHT, _('Light')),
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
