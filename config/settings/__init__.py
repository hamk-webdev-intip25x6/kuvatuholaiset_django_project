import os

selected_env = os.environ.get('DJANGO_SETTINGS_MODULE', 'config.settings')

if selected_env in ('config.settings', 'config.settings.development', ''):
    from .development import *
elif selected_env == 'config.settings.production':
    from .production import *
else:
    from .development import *
