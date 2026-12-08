import io
import os
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AdminUserCreationForm, BaseUserCreationForm, UserChangeForm
from django.core.files.base import ContentFile
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageOps

from .models import User, UserPreference

MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5 MB
MIN_AVATAR_DIMENSION = 32
MAX_AVATAR_DIMENSION = 4096
TARGET_AVATAR_SIZE = (512, 512)
ALLOWED_AVATAR_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
EXPECTED_AVATAR_PIL_FORMATS = {
    '.jpg': {'JPEG', 'MPO'},
    '.jpeg': {'JPEG', 'MPO'},
    '.png': {'PNG'},
    '.webp': {'WEBP'},
}


class CustomUserCreationForm(BaseUserCreationForm):
    """Registration form bound to the custom username-only User model."""

    class Meta(BaseUserCreationForm.Meta):
        model = User
        fields = ('username',)


class CustomAdminUserCreationForm(AdminUserCreationForm):
    """Admin creation form bound to the custom username-only User model."""

    class Meta(AdminUserCreationForm.Meta):
        model = User
        fields = ('username',)


class CustomUserChangeForm(UserChangeForm):
    """Admin change form bound to the custom username-only User model."""

    class Meta(UserChangeForm.Meta):
        model = User
        fields = '__all__'


class ThemePreferenceForm(forms.Form):
    """Validated form for updating a user's colour scheme preference."""

    theme = forms.ChoiceField(choices=UserPreference.THEME_CHOICES)


class UsernameChangeForm(forms.Form):
    """Validated form for changing an authenticated user's username."""

    username = forms.CharField(
        max_length=User.MAX_USERNAME_LENGTH,
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-input',
            'autocomplete': 'username',
            'placeholder': _('New username'),
        }),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        if user is not None and not self.is_bound:
            self.fields['username'].initial = user.username

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if not username:
            raise forms.ValidationError(_('Username cannot be empty.'))

        UserModel = get_user_model()
        for validator in UserModel._meta.get_field('username').validators:
            validator(username)

        if self.user is not None and username == self.user.username:
            raise forms.ValidationError(_('New username must be different from your current username.'))

        qs = UserModel.objects.filter(username__iexact=username)
        if self.user is not None:
            qs = qs.exclude(pk=self.user.pk)
        if qs.exists():
            raise forms.ValidationError(_('This username is already taken.'))

        return username


class ProfilePictureForm(forms.Form):
    """Server-validated upload form for user profile pictures."""

    profile_picture = forms.FileField(
        required=True,
        widget=forms.ClearableFileInput(attrs={
            'class': 'form-input',
            'accept': '.jpg,.jpeg,.png,.webp',
        }),
    )

    def clean_profile_picture(self):
        uploaded = self.cleaned_data.get('profile_picture')
        if not uploaded:
            raise forms.ValidationError(_('Please select an image file to upload.'))

        if uploaded.size is not None and uploaded.size > MAX_AVATAR_BYTES:
            raise forms.ValidationError(_('Profile picture must be 5 MB or smaller.'))

        filename = getattr(uploaded, 'name', '') or ''
        ext = os.path.splitext(filename)[1].lower()
        if ext not in ALLOWED_AVATAR_EXTENSIONS:
            raise forms.ValidationError(_('Unsupported image extension. Allowed formats: JPEG, PNG, WEBP.'))

        uploaded.seek(0)
        raw_bytes = uploaded.read(MAX_AVATAR_BYTES + 1)
        uploaded.seek(0)

        if not raw_bytes:
            raise forms.ValidationError(_('Uploaded file is empty.'))
        if len(raw_bytes) > MAX_AVATAR_BYTES:
            raise forms.ValidationError(_('Profile picture must be 5 MB or smaller.'))

        try:
            verify_img = Image.open(io.BytesIO(raw_bytes))
            detected_format = (verify_img.format or '').upper()
            verify_img.verify()
        except Exception:
            raise forms.ValidationError(_('Invalid or corrupted image file.'))

        expected_formats = EXPECTED_AVATAR_PIL_FORMATS.get(ext, set())
        if detected_format not in expected_formats:
            raise forms.ValidationError(_('Unsupported image content. Allowed formats: JPEG, PNG, WEBP.'))

        try:
            img = Image.open(io.BytesIO(raw_bytes))
            width, height = img.size
            if width < MIN_AVATAR_DIMENSION or height < MIN_AVATAR_DIMENSION:
                raise forms.ValidationError(
                    _('Profile picture must be at least %(min_w)dx%(min_h)d pixels.')
                    % {'min_w': MIN_AVATAR_DIMENSION, 'min_h': MIN_AVATAR_DIMENSION}
                )
            if width > MAX_AVATAR_DIMENSION or height > MAX_AVATAR_DIMENSION:
                raise forms.ValidationError(
                    _('Profile picture dimensions must not exceed %(max_w)dx%(max_h)d pixels.')
                    % {'max_w': MAX_AVATAR_DIMENSION, 'max_h': MAX_AVATAR_DIMENSION}
                )

            img = ImageOps.exif_transpose(img)
            if img.mode in ('RGBA', 'LA') or (img.mode == 'P' and 'transparency' in img.info):
                alpha_img = img.convert('RGBA')
                bg = Image.new('RGB', alpha_img.size, (31, 31, 31))
                bg.paste(alpha_img, mask=alpha_img.split()[3])
                img = bg
            elif img.mode != 'RGB':
                img = img.convert('RGB')

            img.thumbnail(TARGET_AVATAR_SIZE, Image.Resampling.LANCZOS)
            out = io.BytesIO()
            img.save(out, format='JPEG', quality=88, optimize=True)
        except forms.ValidationError:
            raise
        except Exception:
            raise forms.ValidationError(_('Could not process the uploaded image file.'))

        return ContentFile(out.getvalue(), name='profile.jpg')


class AccountDeleteForm(forms.Form):
    """Explicit reauthentication and confirmation form for permanent account deletion."""

    current_password = forms.CharField(
        required=True,
        widget=forms.PasswordInput(attrs={
            'class': 'form-input',
            'autocomplete': 'current-password',
            'placeholder': _('Enter your current password'),
        }),
    )
    confirm_username = forms.CharField(
        required=True,
        widget=forms.TextInput(attrs={
            'class': 'form-input',
            'autocomplete': 'off',
            'placeholder': _('Type your username to confirm'),
        }),
    )
    confirm_delete = forms.BooleanField(
        required=True,
        label=_('I understand this permanently deletes my account and all uploaded media.'),
    )

    def __init__(self, *args, user=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_current_password(self):
        password = self.cleaned_data.get('current_password') or ''
        if self.user is None or not self.user.check_password(password):
            raise forms.ValidationError(_('Current password is incorrect.'))
        return password

    def clean_confirm_username(self):
        entered = (self.cleaned_data.get('confirm_username') or '').strip()
        if self.user is None or entered != self.user.username:
            raise forms.ValidationError(_('Confirmation username does not match your account username.'))
        return entered
