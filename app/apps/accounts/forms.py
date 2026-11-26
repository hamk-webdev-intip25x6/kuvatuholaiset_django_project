from django import forms
from .models import UserPreference


class ThemePreferenceForm(forms.Form):
    """Validated form for updating a user's colour scheme preference."""

    theme = forms.ChoiceField(choices=UserPreference.THEME_CHOICES)
