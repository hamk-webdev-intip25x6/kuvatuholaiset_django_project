from .models import UserPreference


def theme_preference(request):
    """Provide the authenticated user's validated theme preference to templates."""
    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        return {
            'initial_theme': UserPreference.get_theme_for_user(user),
        }

    return {
        'initial_theme': UserPreference.DEFAULT_THEME,
    }
