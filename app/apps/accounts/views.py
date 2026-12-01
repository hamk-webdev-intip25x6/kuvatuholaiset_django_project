import json
from django.shortcuts import render, redirect
from django.contrib.auth import login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_GET, require_POST, require_http_methods

from gallery.models import Folder
from .forms import (
    AccountDeleteForm,
    CustomUserCreationForm,
    ProfilePictureForm,
    ThemePreferenceForm,
    UsernameChangeForm,
)
from .models import UserPreference, UserProfile
from .rate_limit import is_rate_limited, record_rate_limit_hit, reset_rate_limit


@require_http_methods(['GET', 'POST'])
def register_view(request):
    if request.user.is_authenticated:
        return redirect('gallery:index')

    if request.method == 'POST':
        form = CustomUserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, _("Welcome to Sane Gallery, %(username)s!") % {'username': user.username})
            return redirect('gallery:index')
        else:
            messages.error(request, _("Please correct the errors below."))
    else:
        form = CustomUserCreationForm()

    return render(request, 'accounts/register.html', {'form': form})


def _extract_theme_payload(request):
    """Parse theme update payload from JSON body or standard POST form data."""
    if request.content_type == 'application/json':
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
            if isinstance(payload, dict):
                return payload
        except (UnicodeDecodeError, json.JSONDecodeError):
            return {}
    return request.POST


def _wants_json(request):
    return (
        request.headers.get('x-requested-with') == 'XMLHttpRequest'
        or request.content_type == 'application/json'
        or 'application/json' in request.headers.get('accept', '')
    )


@login_required
@require_POST
def theme_preference_view(request):
    """Persist colour scheme preference ('dark' or 'light') for request.user."""
    data = _extract_theme_payload(request)
    raw_theme = data.get('theme')
    normalized_data = {
        'theme': raw_theme.strip().lower() if isinstance(raw_theme, str) else raw_theme
    }
    form = ThemePreferenceForm(normalized_data)

    if form.is_valid():
        theme = form.cleaned_data['theme']
        UserPreference.objects.update_or_create(
            user=request.user,
            defaults={'theme': theme},
        )
        if _wants_json(request):
            return JsonResponse({'success': True, 'theme': theme})

        next_url = request.POST.get('next', '')
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            return redirect(next_url)
        return redirect('gallery:index')

    current_theme = UserPreference.get_theme_for_user(request.user)
    return JsonResponse(
        {
            'success': False,
            'error': _('Invalid theme preference.'),
            'theme': current_theme,
            'default_theme': UserPreference.DEFAULT_THEME,
        },
        status=400,
    )


def _build_settings_context(
    request,
    *,
    username_form=None,
    password_form=None,
    picture_form=None,
):
    profile = UserProfile.objects.filter(user=request.user).first()
    return {
        'profile': profile,
        'username_form': username_form or UsernameChangeForm(user=request.user),
        'password_form': password_form or PasswordChangeForm(user=request.user),
        'picture_form': picture_form or ProfilePictureForm(),
    }


@login_required
@require_GET
def account_settings_view(request):
    """Render the authenticated user's account settings dashboard."""
    return render(request, 'accounts/settings.html', _build_settings_context(request))


@login_required
@require_POST
def change_username_view(request):
    """Update the authenticated user's username."""
    if is_rate_limited('username', request.user.id, limit=15, window_seconds=300):
        messages.error(request, _("Too many username change attempts. Please wait a few minutes and try again."))
        return render(
            request,
            'accounts/settings.html',
            _build_settings_context(request, username_form=UsernameChangeForm(request.POST, user=request.user)),
            status=429,
        )

    record_rate_limit_hit('username', request.user.id, window_seconds=300)
    form = UsernameChangeForm(request.POST, user=request.user)
    if form.is_valid():
        new_username = form.cleaned_data['username']
        request.user.username = new_username
        request.user.save(update_fields=['username'])
        messages.success(request, _("Your username has been updated to '%(username)s'.") % {'username': new_username})
        return redirect('account_settings')

    messages.error(request, _("Could not update username. Please check the errors below."))
    return render(
        request,
        'accounts/settings.html',
        _build_settings_context(request, username_form=form),
    )


@login_required
@require_POST
def change_password_view(request):
    """Change password using Django's built-in PasswordChangeForm and keep session active."""
    if is_rate_limited('password_fail', request.user.id, limit=5, window_seconds=300):
        messages.error(request, _("Too many failed password attempts. Please wait a few minutes before trying again."))
        return render(
            request,
            'accounts/settings.html',
            _build_settings_context(request, password_form=PasswordChangeForm(user=request.user)),
            status=429,
        )

    form = PasswordChangeForm(user=request.user, data=request.POST)
    if form.is_valid():
        user = form.save()
        update_session_auth_hash(request, user)
        reset_rate_limit('password_fail', request.user.id)
        messages.success(request, _("Your password has been changed successfully."))
        return redirect('account_settings')

    if 'old_password' in form.errors:
        record_rate_limit_hit('password_fail', request.user.id, window_seconds=300)

    messages.error(request, _("Could not change password. Please correct the errors below."))
    return render(
        request,
        'accounts/settings.html',
        _build_settings_context(request, password_form=form),
    )


@login_required
@require_POST
def update_profile_picture_view(request):
    """Upload or replace the authenticated user's profile picture via configured storage."""
    if is_rate_limited('picture', request.user.id, limit=20, window_seconds=300):
        messages.error(request, _("Too many profile picture upload attempts. Please wait a few minutes and try again."))
        return render(
            request,
            'accounts/settings.html',
            _build_settings_context(request),
            status=429,
        )

    record_rate_limit_hit('picture', request.user.id, window_seconds=300)
    form = ProfilePictureForm(request.POST, request.FILES)
    if form.is_valid():
        profile, _created = UserProfile.objects.get_or_create(user=request.user)
        old_name = profile.profile_picture.name if profile.profile_picture else ''
        content_file = form.cleaned_data['profile_picture']

        profile.profile_picture.save(content_file.name, content_file, save=False)
        profile.save()

        if old_name and old_name != profile.profile_picture.name:
            profile.delete_picture_file(old_name=old_name)

        messages.success(request, _("Your profile picture has been updated."))
        return redirect('account_settings')

    messages.error(request, _("Could not update profile picture. Please check the errors below."))
    return render(
        request,
        'accounts/settings.html',
        _build_settings_context(request, picture_form=form),
    )


@login_required
@require_POST
def remove_profile_picture_view(request):
    """Detach and delete the authenticated user's stored profile picture."""
    profile = UserProfile.objects.filter(user=request.user).first()
    if profile and profile.profile_picture:
        old_name = profile.profile_picture.name
        profile.profile_picture = None
        profile.save(update_fields=['profile_picture', 'updated_at'])
        profile.delete_picture_file(old_name=old_name)
        messages.success(request, _("Your profile picture has been removed."))
    else:
        messages.info(request, _("No profile picture is currently set."))
    return redirect('account_settings')


@login_required
@require_http_methods(['GET', 'POST'])
def delete_account_view(request):
    """
    Separate confirmation step and hard-deletion handler for the authenticated user account.
    Requires valid current password, matching username confirmation, and explicit checkbox confirmation.
    """
    if request.method == 'GET':
        form = AccountDeleteForm(user=request.user)
        return render(request, 'accounts/confirm_delete.html', {'form': form})

    if is_rate_limited('delete_fail', request.user.id, limit=5, window_seconds=300):
        messages.error(request, _("Too many failed deletion attempts. Please wait a few minutes before trying again."))
        return render(
            request,
            'accounts/confirm_delete.html',
            {'form': AccountDeleteForm(user=request.user)},
            status=429,
        )

    form = AccountDeleteForm(request.POST, user=request.user)
    if form.is_valid():
        user = request.user
        user_id = user.id
        with transaction.atomic():
            # Delete folder subtrees bottom-up first because Folder.parent uses on_delete=PROTECT
            for root_folder in Folder.objects.filter(owner=user, parent__isnull=True):
                root_folder.delete_subtree()
            # Safety pass for any remaining folders
            for remaining_folder in list(Folder.objects.filter(owner=user)):
                remaining_folder.delete_subtree()
            user.delete()

        logout(request)
        reset_rate_limit('delete_fail', user_id)
        messages.success(request, _("Your account and all associated data have been permanently deleted."))
        return redirect('login')

    if 'current_password' in form.errors:
        record_rate_limit_hit('delete_fail', request.user.id, window_seconds=300)

    messages.error(request, _("Account deletion could not be confirmed. Please correct the errors below."))
    return render(request, 'accounts/confirm_delete.html', {'form': form})
