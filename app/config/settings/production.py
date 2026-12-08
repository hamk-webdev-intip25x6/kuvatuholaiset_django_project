import os
from .base import *

DEBUG = False

# Serve collected static files from this App Service instance.
MIDDLEWARE = [
    *MIDDLEWARE[:1],
    'whitenoise.middleware.WhiteNoiseMiddleware',
    *MIDDLEWARE[1:],
]

# ==============================================================================
# Azure Key Vault Readiness
# ==============================================================================
# In Azure App Service (Linux), sensitive values should be injected as App
# Settings backed by Azure Key Vault references, e.g.:
#   @Microsoft.KeyVault(SecretUri=https://<vault-name>.vault.azure.net/secrets/<secret-name>/)
#
# Expected Environment Variables -> Recommended Azure Key Vault Secret Names:
#   SECRET_KEY                      -> django-secret-key
#   DB_HOST                         -> db-host
#   DB_NAME                         -> db-name
#   DB_USER                         -> db-user
#   DB_PASSWORD                     -> db-password
#   AZURE_STORAGE_ACCOUNT_NAME      -> azure-storage-account-name
#   AZURE_STORAGE_CONTAINER         -> azure-storage-container
#   AZURE_STORAGE_BLOB_ENDPOINT     -> azure-storage-blob-endpoint
#   AZURE_STORAGE_ACCOUNT_KEY       -> azure-storage-account-key (omit with Managed Identity)
#   AZURE_STORAGE_CONNECTION_STRING -> azure-storage-connection-string (optional)
# ==============================================================================

SECRET_KEY = os.getenv('SECRET_KEY')
if not SECRET_KEY:
    # Fail fast if SECRET_KEY is missing in production
    raise ValueError("SECRET_KEY environment variable is required in production.")

allowed_hosts_env = os.getenv('ALLOWED_HOSTS', '')
ALLOWED_HOSTS = [h.strip() for h in allowed_hosts_env.split(',') if h.strip()]

# Database configuration: support PostgreSQL on Azure (Flexible Server)
db_name = os.getenv('DB_NAME')
if db_name:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': db_name,
            'USER': os.getenv('DB_USER', ''),
            'PASSWORD': os.getenv('DB_PASSWORD', ''),
            'HOST': os.getenv('DB_HOST', ''),
            'PORT': os.getenv('DB_PORT', '5432'),
            'OPTIONS': {
                'sslmode': 'require',
            }
        }
    }
else:
    # Local fallback file for offline production testing
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'production.sqlite3',
        }
    }

# ==============================================================================
# Azure Blob Storage Configuration (User-Uploaded Media)
# ==============================================================================
# Production does NOT use local filesystem media storage (MEDIA_ROOT = None).
# All uploaded originals, previews, thumbnails, and profile pictures are stored
# in Azure Blob Storage via django-storages.
#
# Azure Portal Values Required (supply via environment variables / Key Vault):
# 1. AZURE_STORAGE_ACCOUNT_NAME (django-storages: AZURE_ACCOUNT_NAME)
#    Where in Azure Portal: Storage account -> Overview -> Storage account name
#    Example: my-storage-account
#
# 2. AZURE_STORAGE_CONTAINER (django-storages: AZURE_CONTAINER)
#    Where in Azure Portal: Storage account -> Data storage -> Containers -> Container name
#    Example: media
#
# 3. AZURE_STORAGE_BLOB_ENDPOINT (and optional AZURE_CUSTOM_DOMAIN)
#    Where in Azure Portal: Storage account -> Settings -> Endpoints -> Primary Blob service endpoint
#    Example: https://your-storage-account.blob.core.windows.net
#
# 4. Authentication (choose one; never hardcode credentials):
#    - Managed Identity (recommended future upgrade): leave AZURE_STORAGE_ACCOUNT_KEY
#      and AZURE_STORAGE_CONNECTION_STRING unset, assign "Storage Blob Data Contributor"
#      RBAC role to the App Service Managed Identity, and set:
#      AZURE_TOKEN_CREDENTIAL = DefaultAzureCredential() (via azure-identity).
#    - Storage Account Key (via Key Vault): set AZURE_STORAGE_ACCOUNT_KEY.
# ==============================================================================

MEDIA_ROOT = None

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

# django-storages AzureStorage settings
AZURE_ACCOUNT_NAME = AZURE_STORAGE_ACCOUNT_NAME
AZURE_CONTAINER = AZURE_STORAGE_CONTAINER

# Optional credentials read exclusively from environment / Key Vault (None when using Managed Identity)
AZURE_ACCOUNT_KEY = os.getenv('AZURE_STORAGE_ACCOUNT_KEY') or os.getenv('AZURE_ACCOUNT_KEY') or None
AZURE_CONNECTION_STRING = os.getenv('AZURE_STORAGE_CONNECTION_STRING') or os.getenv('AZURE_CONNECTION_STRING') or None

# Optional custom domain or Azure CDN hostname (without protocol scheme).
# Example endpoint in Azure Portal: https://your-storage-account.blob.core.windows.net
# Leave empty/None when serving private blobs via signed SAS URLs (AZURE_URL_EXPIRATION_SECS).
_raw_custom_domain = os.getenv('AZURE_CUSTOM_DOMAIN', '').strip()
if _raw_custom_domain in ('', 'REPLACE_WITH_BLOB_ENDPOINT'):
    AZURE_CUSTOM_DOMAIN = None
else:
    AZURE_CUSTOM_DOMAIN = _raw_custom_domain.replace('https://', '').replace('http://', '').rstrip('/')

AZURE_SSL = True
AZURE_OVERWRITE_FILES = False

# Time-limited signed SAS URL expiration (seconds) for private blob container access.
_exp_secs = os.getenv('AZURE_URL_EXPIRATION_SECS', '3600').strip()
AZURE_URL_EXPIRATION_SECS = int(_exp_secs) if _exp_secs.isdigit() and int(_exp_secs) > 0 else None

if AZURE_STORAGE_BLOB_ENDPOINT not in ('', 'REPLACE_WITH_BLOB_ENDPOINT') and AZURE_CONTAINER != 'REPLACE_WITH_CONTAINER_NAME':
    MEDIA_URL = f"{AZURE_STORAGE_BLOB_ENDPOINT.rstrip('/')}/{AZURE_CONTAINER}/"
elif AZURE_ACCOUNT_NAME != 'REPLACE_WITH_STORAGE_ACCOUNT_NAME' and AZURE_CONTAINER != 'REPLACE_WITH_CONTAINER_NAME':
    MEDIA_URL = f"https://{AZURE_ACCOUNT_NAME}.blob.core.windows.net/{AZURE_CONTAINER}/"

STORAGES = {
    'default': {
        'BACKEND': 'storages.backends.azure_storage.AzureStorage',
    },
    'staticfiles': {
        'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage',
    },
}

# Transport & HTTPS Security for Azure
SECURE_SSL_REDIRECT = os.getenv('SECURE_SSL_REDIRECT', 'True').lower() in ('true', '1')
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = False
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_BROWSER_XSS_FILTER = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
