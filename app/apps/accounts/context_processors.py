from .models import UserPreference, UserProfile


def theme_preference(request):
    """Provide the authenticated user's validated theme preference and profile to templates."""
    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        profile = UserProfile.objects.filter(user=user).only('id', 'profile_picture').first()
        return {
            'initial_theme': UserPreference.get_theme_for_user(user),
            'user_profile': profile,
        }

    return {
        'initial_theme': UserPreference.DEFAULT_THEME,
        'user_profile': None,
    }
