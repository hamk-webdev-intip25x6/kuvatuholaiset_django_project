import os
from .base import *

DEBUG = True

SECRET_KEY = os.environ.get(
    'SECRET_KEY',
    'django-insecure-pdic09)i2qk88xmrfm4(m_od+u1+tbichsrzjal5vj$twus##e'
)

ALLOWED_HOSTS = ['*']

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# Media Storage: local filesystem by default for offline dev/tests;
# set USE_AZURE_STORAGE=True in .env to test against Azure Blob Storage locally.
USE_AZURE_STORAGE = os.getenv('USE_AZURE_STORAGE', 'False').lower() in ('true', '1', 'yes')

if USE_AZURE_STORAGE:
    AZURE_STORAGE_ACCOUNT_NAME = os.getenv(
        'AZURE_STORAGE_ACCOUNT_NAME',
        os.getenv('AZURE_ACCOUNT_NAME', 'REPLACE_WITH_STORAGE_ACCOUNT_NAME'),
    )
    AZURE_STORAGE_CONTAINER = os.getenv(
        'AZURE_STORAGE_CONTAINER',
        os.getenv('AZURE_CONTAINER', 'REPLACE_WITH_CONTAINER_NAME'),
    )
    AZURE_STORAGE_BLOB_ENDPOINT = os.getenv(
        'AZURE_STORAGE_BLOB_ENDPOINT',
        'REPLACE_WITH_BLOB_ENDPOINT',
    )
    AZURE_ACCOUNT_NAME = AZURE_STORAGE_ACCOUNT_NAME
    AZURE_CONTAINER = AZURE_STORAGE_CONTAINER
    AZURE_ACCOUNT_KEY = os.getenv('AZURE_STORAGE_ACCOUNT_KEY') or os.getenv('AZURE_ACCOUNT_KEY') or None
    AZURE_CONNECTION_STRING = os.getenv('AZURE_STORAGE_CONNECTION_STRING') or os.getenv('AZURE_CONNECTION_STRING') or None

    _raw_custom_domain = os.getenv('AZURE_CUSTOM_DOMAIN', '').strip()
    if _raw_custom_domain in ('', 'REPLACE_WITH_BLOB_ENDPOINT'):
        AZURE_CUSTOM_DOMAIN = None
    else:
        AZURE_CUSTOM_DOMAIN = _raw_custom_domain.replace('https://', '').replace('http://', '').rstrip('/')

    AZURE_SSL = True
    AZURE_OVERWRITE_FILES = False
    _exp_secs = os.getenv('AZURE_URL_EXPIRATION_SECS', '3600').strip()
    AZURE_URL_EXPIRATION_SECS = int(_exp_secs) if _exp_secs.isdigit() and int(_exp_secs) > 0 else None

    STORAGES = {
        **STORAGES,
        'default': {
            'BACKEND': 'storages.backends.azure_storage.AzureStorage',
        },
    }
else:
    MEDIA_ROOT = BASE_DIR / 'media'
