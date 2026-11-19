# HISTORY.md - AI Agent Change & Decision Log

This log provides a human-readable, chronological record of all changes, directives, and architectural decisions made by AI agents working on this codebase.

---

## [2026-11-19] - Project Structure Scalability & Secure Partitioned Storage

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - The user requested restructuring the project so that all Django applications (`accounts`, `gallery`) are neatly organized inside an `apps/` directory, anticipating additional apps in the future.
  - The user required the highest possible security standard for image storage on an Azure-hosted environment, ensuring that no user can access another user's photos unless authenticated into their own account.
  - The user requested dynamic, UUID-based user-partitioned storage paths for all uploaded media.
  - The user emphasized adhering to Django folder structure best practices (referencing Sizan Mahmud's scalable architecture guide: modular settings, split requirements, service-layer isolation).
  - The user required a persistent `HISTORY.md` file to track all AI agent actions, reflections, and rationales, with this requirement strictly enforced in `AGENTS.md`.

### 2. Actions Taken (What Was Done)
1. **Reorganized Applications into `apps/`:**
   - Created top-level `apps/` package (`apps/__init__.py`).
   - Moved `accounts/` to `apps/accounts/`.
   - Moved `gallery/` to `apps/gallery/`.
   - Configured `sys.path.insert(0, str(APPS_DIR))` in `base.py`, `manage.py`, `config/wsgi.py`, and `config/asgi.py` to allow clean, idiomatic imports (`from gallery.models import ...`) without breaking migration history or app labels.
2. **Modularized Settings (`config/settings/`):**
   - Created `config/settings/` package containing:
     - `__init__.py`: Dynamic environment selector defaulting to development.
     - `base.py`: Shared apps, middleware, password validators, templates, and `sys.path` injection.
     - `development.py`: Local SQLite database, `DEBUG = True`, permissive local development hosts.
     - `production.py`: Azure production security hardening (`DEBUG = False`, Azure PostgreSQL configuration, `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SESSION_COOKIE_HTTPONLY`, `X_FRAME_OPTIONS = 'DENY'`, HSTS with subdomains and preload).
   - Removed legacy monolithic `config/settings.py`.
3. **Split Requirements & Environment Template:**
   - Created `requirements/base.txt`, `requirements/development.txt`, and `requirements/production.txt` (with `gunicorn`, `psycopg2`, and `django-storages[azure]`).
   - Updated root `requirements.txt` to point to `requirements/development.txt`.
   - Created `.env.example` with comprehensive environment variable templates for local and Azure deployments.
4. **Dynamic UUID User-Partitioned Storage Logic:**
   - Created `apps/gallery/services/storage_service.py` implementing:
     - `generate_user_media_path()`: Produces `users/<user_id>/<subfolder>/YYYY/MM/<random_uuid4_hex><ext>`.
     - Model path callables: `upload_original_to`, `upload_preview_to`, and `upload_thumbnail_to`.
     - `validate_user_media_access()`: High-performance $O(1)$ partition isolation, null-byte rejection, and path traversal protection.
   - Updated `Photo` model in `apps/gallery/models.py` to bind these upload callables to `original_file`, `preview_image`, and `thumbnail`.
   - Generated and applied database migration `apps/gallery/migrations/0002_alter_photo_original_file_alter_photo_preview_image_and_more.py`.
5. **Hardened Protected Media Serving:**
   - Refactored `protected_media_serve` in `apps/gallery/views.py`:
     - Checks user partition immediately (`users/<user_id>/...`), rejecting cross-tenant attempts in $O(1)$ time without querying the database or filesystem.
     - Validates normalized realpath with `os.path.commonpath` against `MEDIA_ROOT` to prevent path traversal attacks (`..`).
     - Verifies database ownership against `owner=request.user`.
6. **Test Suite Expansion & Verification:**
   - Added assertions and new test cases in `apps/gallery/tests/test_auth_isolation.py` and `apps/gallery/tests/test_uploads.py` verifying:
     - Media files strictly upload to `users/<user_id>/...` with UUID filenames.
     - User A can view their own media (HTTP 200).
     - User B is blocked with HTTP 404 when attempting to access User A's media.
     - Path traversal attempts (`..`) are rejected with HTTP 404.
   - All 26 unit and integration tests ran and passed (100% OK).

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Why `apps/` with `sys.path`?** Grouping apps keeps the repository root uncluttered as new features are added (e.g. sharing, albums, payments). Injecting `apps/` into `sys.path` allows clean imports without rewriting existing import statements or risking Django app label conflicts in migration tables.
- **Why UUIDs instead of original filenames on disk?** User-uploaded filenames frequently contain special characters, spaces, or duplicate names. Random 128-bit UUID hex strings guarantee filesystem safety, zero collisions, and zero URL predictability, while the human-readable name is securely stored in `original_filename` for display and download.
- **Why user-partitioned paths (`users/<user_id>/...`)?** Storing media under per-user directories makes calculating storage quotas (`du -sh media/users/<id>/`), isolating data exports, performing GDPR deletions, and configuring Azure storage tiering straightforward.
- **Why $O(1)$ partition checking before DB queries?** In a multi-tenant application, bots or malicious users might attempt to enumerate media URLs. Inspecting `users/<id>/` immediately rejects cross-user requests before hitting the database, eliminating denial-of-service query spikes.
- **Why split settings?** Mixing production security headers (`SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`) into local development breaks HTTP workflows on localhost. Splitting `base.py`, `development.py`, and `production.py` ensures local development remains smooth while Azure deployments are locked down by default.


---

## [2026-11-19] - GitHub Actions CI Workflow Modernization

### 1. User Directive & Intent Reflection
- **What the user asked:** The user asked whether they should make changes to their GitHub Actions CI workflow (`.github/workflows/django.yml`), noting that it was failing to execute properly.
- **Problem diagnosis:** The workflow matrix was testing against Python versions `[3.7, 3.8, 3.9]`. However, this project is built on **Django 5.x**, which strictly requires Python 3.10 or newer. Installing Django 5 and modern `numpy` (`>=1.26`) fails immediately on Python 3.7–3.9. Additionally, `actions/setup-python@v3` was outdated and lacked dependency caching.

### 2. Actions Taken (What Was Done)
- Modified `.github/workflows/django.yml`:
  - Updated the test matrix from `[3.7, 3.8, 3.9]` to modern supported versions: `["3.10", "3.11", "3.12"]` (properly string-quoted to prevent YAML floating-point truncation).
  - Upgraded `actions/setup-python` from `@v3` to `@v5`.
  - Enabled pip dependency caching via `cache: 'pip'` to accelerate CI pipeline execution.
  - Injected explicit `SECRET_KEY` and `DJANGO_SETTINGS_MODULE` environment variables into the test execution step to ensure consistent test execution in headless CI runners.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Django 5.x Compatibility:** Django 5.0 completely dropped support for Python 3.7, 3.8, and 3.9. Running CI on unsupported versions guarantees a fatal build failure at the `pip install` stage.
- **Pip Caching:** Caching wheel downloads significantly shortens GitHub Actions runtimes, particularly for heavy packages with C-extensions like `rawpy`, `Pillow`, and `numpy`.
- **String Quoting in YAML:** In YAML syntax, unquoted `3.10` is parsed as the floating-point number `3.1`, which causes `actions/setup-python` to attempt to install Python 3.1 from 2009. Quoting as `"3.10"` prevents this parser bug.
