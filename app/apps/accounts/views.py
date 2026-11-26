import json
from django.shortcuts import render, redirect
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib import messages
from django.http import JsonResponse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import ThemePreferenceForm
from .models import UserPreference


def register_view(request):
    if request.user.is_authenticated:
        return redirect('gallery:index')

    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, f"Welcome to Sane Gallery, {user.username}!")
            return redirect('gallery:index')
        else:
            messages.error(request, "Please correct the errors below.")
    else:
        form = UserCreationForm()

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
            'error': 'Invalid theme preference.',
            'theme': current_theme,
            'default_theme': UserPreference.DEFAULT_THEME,
        },
        status=400,
    )
