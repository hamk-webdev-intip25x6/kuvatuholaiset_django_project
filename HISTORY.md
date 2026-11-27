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


---

## [2026-11-21] - Mobile Burger Menu, Desktop Sidebar Collapse & Tabbed Favourites UI

### 1. User Directive & Intent Reflection
- **Mobile scaling & header button overflow:**
  - On mobile phone viewports, the user could not access the logoff button because it overflowed off the right edge of the screen, and the upload button was partially cut off.
  - Requirement: Implement a clean burger menu when the page is scaled to mobile resolution so that the user retains full access to all features (Upload, Add Folder, Theme Toggle, Logoff, User Info).
- **Desktop & mobile sidebar toggle:**
  - The sidebar toggle button only worked on mobile phone scaling.
  - Requirement: Allow the user to hide and show the left sidebar on desktop on demand as well.
- **Favourites discoverability, tab controls & quicker favouriting:**
  - The favourites filter was difficult to find because it was hidden behind a single toggle button labeled "PHOTOS" that changed its text to "FAVOURITES" when clicked.
  - Requirement: Implement dedicated `ALL` and `FAVOURITES` tabs directly on top of the image thumbnail list, allowing the user to switch between showing all photos or only favourites inside the chosen folder (or All Media), and provide a quicker way to favourite photos.

### 2. Actions Taken (What Was Done)
1. **Responsive Header & Mobile Burger Navigation Drawer:**
   - Updated `templates/gallery/partials/header.html`:
     - Grouped desktop header controls into `.header-desktop-actions` (hidden on `<= 768px`).
     - Added `#burger-menu-btn` visible only on mobile screens (`<= 768px`).
     - Implemented slide-out mobile drawer `#mobile-nav-menu` with backdrop `#mobile-menu-backdrop`.
     - Provided accessible buttons inside the drawer for `UPLOAD` (`#mobile-upload-btn`), `ADD FOLDER` (`#mobile-add-folder-btn`), `SWITCH THEME` (`#mobile-theme-toggle-btn`), and a secure POST `LOGOFF` form (`.mobile-logout-form`).
2. **Desktop Sidebar Collapse Support:**
   - Modified `static/css/gallery.css` to add smooth margin-left collapse transitions for `.sidebar`:
     - `@media (min-width: 769px) { .sidebar.collapsed { margin-left: -240px; } }`
   - Updated `initSidebar()` in `static/js/gallery.js`:
     - Clicking `#sidebar-toggle-btn` on screens `> 768px` toggles `.collapsed` on `.sidebar`, smoothly hiding or revealing it on demand and saving the preference in `localStorage.setItem('sg_sidebar_collapsed')`.
     - Clicking `#sidebar-toggle-btn` on screens `<= 768px` toggles the mobile drawer `.open` and backdrop.
     - Automatically closes the mobile drawer when folder navigation links are clicked.
3. **Tabbed Favourites & All Views:**
   - Updated `apps/gallery/views.py`:
     - Computed `tab_all_count` and `tab_fav_count` scoped to the current folder or search scope before applying `favourite_filter`.
     - Passed `tab_all_count` and `tab_fav_count` into template context.
   - Replaced old single toggle button in `templates/gallery/partials/toolbar.html` with `.gallery-tabs-container`:
     - `ALL` tab (`#tab-all-media`) with badge showing total count.
     - `FAVOURITES` tab (`#tab-favourites`) with gold star icon and badge showing favourite count.
     - Preserves folder selection, search queries (`q`), and sort preferences across tab switches.
4. **Quick 1-Click Favouriting on Thumbnails:**
   - Updated `templates/gallery/partials/grid.html` to place an interactive `<button type="button" class="photo-card-fav-btn">` on every photo thumbnail.
   - Implemented `initQuickFavourites()` in `static/js/gallery.js`:
     - Clicking the star button intercepts the event (`e.stopPropagation()`, `e.preventDefault()`) so the Lightbox modal does not open.
     - Asynchronously POSTs to `/gallery/photo/<id>/favourite/` using `csrftoken`.
     - Instantly toggles the star fill, updates `data-favourite`, updates the `#tab-fav-count` badge, and syncs with `window.sgViewer`.
     - If un-favourited while on the `FAVOURITES` tab, smoothly animates the card's removal and updates the item counter.
   - Updated `viewer.js` to ensure toggles inside the Lightbox viewer keep the grid's `.photo-card-fav-btn` and tab counts in sync.
5. **Automated Test Suite Expansion:**
   - Added unit tests in `apps/gallery/tests/test_sorting_filtering.py`:
     - `test_tabs_counts_and_rendering`: Verifies `tab_all_count` and `tab_fav_count` calculations and HTML presence of tabs and quick favourite buttons.
     - `test_quick_favourite_toggle_api`: Verifies POST favourite toggling from False to True and back to False.
   - Ran `python manage.py test`: All 28 tests passing (100% OK).

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Elimination of Horizontal Overflow:** Small mobile viewports (e.g. 360px–414px) cannot accommodate desktop action buttons (`+ ADD FOLDER`, `+ UPLOAD`, user badge, logout) side-by-side in a 56px header. Placing these inside a slide-out drawer preserves clean branding and guarantees touch targets meet accessibility standards (`>= 44px`).
- **Negative Margin Desktop Sidebar Animation:** Using `margin-left: -240px;` on a flex child allows the `.main-content` pane to dynamically expand to 100% viewport width with hardware-accelerated CSS transitions, avoiding layout reflows or absolute positioning hacks.
- **Tab Segmented Control vs. Toggle Button:** A single button alternating between "PHOTOS" and "FAVOURITES" causes confusion regarding the current viewing state vs. the target action. An explicit tab strip showing `ALL (X)` and `FAVOURITES (Y)` makes the current scope unmistakable and provides instant affordance.
- **Event Propagation Guard for Card Actions:** Clicking a favourite star must not trigger the card's container `click` handler which opens the Lightbox. `e.stopPropagation()` and `e.preventDefault()` isolate the action cleanly, giving users high-efficiency curation.


---

## [2026-11-26] - Move Django Project Beneath Dedicated `app/` Subdirectory

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Move the Django project (`manage.py`, `config/`, `apps/`, `templates/`, `static/`) beneath a dedicated `app/` subdirectory while keeping `.git/`, `.gitignore`, `AGENTS.md`, `README.md`, `requirements.txt` / `requirements/`, and CI/environment configuration at the repository root.
  - Update all affected paths, CI/CD workflows, and documentation without changing application behavior, renaming Django apps or database tables, generating unnecessary migrations, or exposing secrets.

### 2. Actions Taken (What Was Done)
1. **Relocated Django Project Files into `app/`:**
   - Moved `manage.py`, `config/`, `apps/`, `templates/`, and `static/` into `app/`.
   - Moved untracked local runtime `db.sqlite3` and `media/` into `app/` to align with `BASE_DIR` (`app/`).
2. **Updated Configuration & CI/CD Paths:**
   - Updated `.github/workflows/django.yml` to execute `python manage.py test` with `working-directory: app` while keeping `pip install -r requirements.txt` at the repository root.
   - Added `staticfiles/` to `.gitignore` and clarified comments in `.env.example` and `app/config/settings/base.py`.
3. **Updated Documentation & Logs:**
   - Updated `README.md`, `AGENTS.md`, `PLAN.md`, and `HISTORY.md` to reflect the `app/` project layout and command invocation paths.
4. **Verification:**
   - Ran Django system checks, migration check (`makemigrations --check --dry-run`), staticfile resolution check, and the full 28-test suite from `app/` and repository root (`python app/manage.py ...`).

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Clean Separation of Repository Root vs. Application Root:** Isolating Django source, templates, and static assets under `app/` keeps the repository root clean for packaging, documentation, environment templates, and CI/CD or infrastructure files.
- **Zero Behavior or Schema Drift:** Because `manage.py`, `wsgi.py`, `asgi.py`, and `config/settings/base.py` compute `BASE_DIR` relative to `__file__`, `BASE_DIR` and `APPS_DIR` automatically resolve to `app/` and `app/apps/`, preserving `config.settings`, `accounts`, and `gallery` module paths, URL routing, and migration history unchanged.


---

## [2026-11-26] - Per-User Colour Scheme Persistence (`dark`, `light`, `system`)

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Persist the selected colour scheme (`dark`, `light`, or `system`) independently for each authenticated user in the database rather than relying solely on shared browser `localStorage`.
  - Ensure User A's preference never affects User B, apply the saved preference immediately after login and on initial render without visual flashing, keep anonymous browser-local fallback isolated so it cannot overwrite an authenticated user's preference, validate updates with CSRF protection and authentication, and fall back safely to the default (`dark`) on invalid values.

### 2. Actions Taken (What Was Done)
1. **Per-User Preference Model & Migration (`app/apps/accounts/`):**
   - Added `UserPreference` model in `app/apps/accounts/models.py` (`OneToOneField` to `AUTH_USER_MODEL`, `theme` choices `dark`/`light`/`system`, default `dark`, plus `normalize_theme` and `get_theme_for_user` safe fallback helpers).
   - Registered `UserPreference` in `app/apps/accounts/admin.py`.
   - Generated and applied `app/apps/accounts/migrations/0001_initial.py`.
2. **Validated Endpoint & Context Processor:**
   - Added `ThemePreferenceForm` in `app/apps/accounts/forms.py`.
   - Added `@login_required` + `@require_POST` view `theme_preference_view` at `/accounts/theme/` (`name='theme_preference'`) in `app/apps/accounts/views.py` and `urls.py`.
   - Added `accounts.context_processors.theme_preference` in `app/apps/accounts/context_processors.py` and registered it in `app/config/settings/base.py`.
3. **Zero-Flash Templates, UI Controls & Isolated JS:**
   - Updated `app/templates/base.html` to render `data-theme`, `data-theme-preference`, `data-user-authenticated`, and `data-theme-url` on `<html>`, with a synchronous `<head>` script resolving `dark`/`light`/`system` without reading `localStorage` when authenticated.
   - Updated `app/templates/gallery/partials/header.html`, `app/templates/accounts/login.html`, `app/templates/accounts/register.html`, `app/static/css/gallery.css`, and `app/static/js/gallery.js` to support `dark`, `light`, and `system` selection across desktop, mobile drawer, and anonymous auth pages.
4. **Tests:**
   - Added 5 tests in `app/apps/accounts/tests.py` covering multi-user isolation, logout/login persistence, unauthorized and CSRF-protected updates, invalid value fallback, and anonymous fallback behavior.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Server-Rendered Attributes + Synchronous `<head>` Script:** Rendering `data-theme` on `<html>` server-side prevents theme flash for `dark`/`light`, while resolving `system` synchronously in `<head>` via `matchMedia` avoids post-paint flashes.
- **Strict Separation of Auth vs. Anonymous Storage:** When authenticated, neither `<head>` nor `gallery.js` reads or writes `localStorage.sg_theme`, guaranteeing anonymous browser-local choices never overwrite an authenticated user's persisted theme.


---

## [2026-11-26] - Restore Original Sun/Moon Theme Toggle UI (`dark` / `light` Only)

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Revert the 3-way `dark` / `light` / `system` dropdown and extra buttons back to the original sun/moon icon toggle button (`#theme-toggle-btn` and `#mobile-theme-toggle-btn`) supporting only `dark` and `light` modes.
  - Keep per-user database persistence so each user's selected theme is remembered across logins.

### 2. Actions Taken (What Was Done)
1. **Restricted `UserPreference` to `dark` / `light`:**
   - Removed `system` mode from `app/apps/accounts/models.py` (`VALID_THEMES = {'dark', 'light'}`), simplified `app/apps/accounts/context_processors.py`, and regenerated `app/apps/accounts/migrations/0001_initial.py`.
2. **Restored Original UI Markup & Styling:**
   - Reverted `app/templates/gallery/partials/header.html`, `app/templates/accounts/login.html`, `app/templates/accounts/register.html`, and `app/static/css/gallery.css` back to the original sun/moon icon toggle buttons (`#theme-toggle-btn`, `#mobile-theme-toggle-btn`) with no dropdown or auth-page theme buttons.
   - Updated `app/templates/base.html` and `app/static/js/gallery.js` so toggling the sun/moon icon switches between `dark` and `light` and persists via `POST /accounts/theme/` for authenticated users (and `localStorage` for anonymous users).
3. **Updated Tests & Verified:**
   - Updated `app/apps/accounts/tests.py` to test `dark`/`light` per-user persistence, rejection of `system`/invalid values, and preservation of the original icon buttons.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **UI Consistency:** Preserves the exact original studio header and mobile drawer toggle controls while retaining secure, isolated per-user theme persistence on the backend.


---

## [2026-11-26] - Add New Folder Button to Left Sidebar

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Add an accessible New Folder button immediately above/in the left-hand folder list while preserving existing New Folder buttons (`#add-folder-btn`, `#mobile-add-folder-btn`).
  - Reuse the existing folder-creation endpoint, form, and modal without introducing a second workflow.
  - Ensure keyboard accessibility, visible focus states, auth/CSRF/validation protections, and UI-rendered validation errors (never raw JSON).

### 2. Actions Taken (What Was Done)
1. **Sidebar & Modal Markup (`app/templates/gallery/partials/`):**
   - Updated `sidebar.html` to split the `FOLDERS` section header into a native `<button>` collapse toggle (`#folders-toggle-header`) and a sibling `#sidebar-add-folder-btn` (`NEW FOLDER`) button immediately above `#folders-list-container`.
   - Updated `modals.html` to add `id="add-folder-form"` and an inline `#add-folder-error` alert banner (`role="alert"`) inside `#add-folder-modal`.
2. **Focus Styles & Shared JS Workflow (`app/static/css/gallery.css`, `app/static/js/gallery.js`):**
   - Added `.sidebar-add-folder-btn`, `.folders-header-toggle`, `.form-error-banner`, and `:focus-visible` outlines (`2px solid var(--accent)`).
   - Extracted `openAddFolderModal()` in `gallery.js` so `#add-folder-btn`, `#mobile-add-folder-btn`, and `#sidebar-add-folder-btn` share one workflow, and wired `#add-folder-form` to display validation/duplicate errors in `#add-folder-error` and redirect to `/?folder=<id>` on success.
3. **Automated Tests:**
   - Added `app/apps/gallery/tests/test_folders.py` (5 tests) covering sidebar button visibility, preserved header/mobile buttons, anonymous access & CSRF enforcement, successful creation, invalid names rendered in UI rather than raw JSON, and per-user case-insensitive duplicate rules.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Sibling `<button>` Elements Instead of Nested Interactive Controls:** Making the folder list toggle and New Folder action sibling buttons avoids nested interactive elements and prevents clicking New Folder from collapsing the folder list.
- **Single Workflow Reuse:** Sharing `openAddFolderModal()` and `folder_create` avoids duplicate endpoints or forms while supporting both JS-enhanced inline modal error feedback and plain HTML form redirect-with-toast fallback.


---

## [2026-11-26] - Hierarchical Child-Folder Support & Accessible Nested Tree

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Add hierarchical child-folder support to `Folder` (optional single `parent` folder, same-owner restriction, prevention of self-parenting and circular ancestry at every depth, safe deletion behavior for non-empty folders, and preservation of existing top-level folders across migration).
  - Render folders as an accessible nested tree in the left sidebar with expand/collapse controls, keyboard navigation, `aria-expanded` state, clear active folder selection, and a bounded loading strategy for large folder sets without combining the task with folder search.

### 2. Actions Taken (What Was Done)
1. **Schema, Constraints & Migration (`app/apps/gallery/models.py`, `app/apps/gallery/migrations/0003_folder_hierarchy.py`, `app/apps/gallery/admin.py`):**
   - Added nullable self-referential `Folder.parent` (`on_delete=models.PROTECT`, `related_name='children'`) with `MAX_DEPTH = 10`.
   - Replaced `unique_together = ('owner', 'name')` with `folder_owner_parent_name_idx`, `CheckConstraint` (`folder_prevent_self_parent`), and two partial `UniqueConstraint`s (`unique_root_folder_name_per_owner` for `parent__isnull=True` and `unique_child_folder_name_per_parent` for `parent__isnull=False`).
   - Implemented `validate_hierarchy()`, `clean()`, `save()` hierarchy checks, `get_ancestors()`, `get_depth()`, `is_empty()`, `get_subtree_folder_ids()`, `get_subtree_counts()`, and `delete_subtree()`.
   - Updated `FolderAdmin` in `admin.py`.
2. **Bounded Tree Service (`app/apps/gallery/services/folder_tree.py`):**
   - Implemented `build_folder_tree()` fetching at most `MAX_TREE_FOLDERS = 500` folders in a single flat query, ensuring `active_folder` and its ancestors are included and expanded, and assembling the tree iteratively up to `MAX_FOLDER_DEPTH = 10`.
3. **Forms, Views & URLs (`app/apps/gallery/forms.py`, `app/apps/gallery/views.py`, `app/apps/gallery/urls.py`):**
   - Updated `FolderForm` to accept `user`, scope `parent` choices to `owner=user` (excluding self/descendants when editing), and validate parent ownership and self-parenting.
   - Updated `index_view` to supply `folder_tree`, `folder_options`, `active_folder_ancestors`, and truncation metadata.
   - Updated `folder_create`, added `folder_update` (`/folder/<pk>/update/` and `/gallery/folder/<pk>/update/`), and hardened `folder_delete` to refuse non-empty folders (HTTP `409` JSON / HTML error redirect) unless `confirm_recursive` is explicitly confirmed.
   - Scoped default upload folder lookup in `photo_upload` to `parent=None`.
4. **Accessible Nested Tree UI & Modals (`app/templates/gallery/partials/`, `app/static/css/gallery.css`, `app/static/js/gallery.js`):**
   - Added `folder_tree_node.html` and updated `sidebar.html`, `toolbar.html`, and `modals.html` (`#folder-parent-select`, hierarchical upload folder options, and `#delete-folder-modal`).
   - Added tree indentation, chevron rotation, focus styles, and mobile touch sizing in `gallery.css`.
   - Implemented `initFolderTree()` (expand/collapse state, `aria-expanded` sync, `localStorage` persistence preserving active ancestor expansion, and `ArrowRight`/`ArrowLeft`/`ArrowDown`/`ArrowUp`/`Home`/`End` keyboard navigation) and two-step recursive delete confirmation in `gallery.js`.
5. **Automated Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added 10 comprehensive tests covering top-level & multi-level child folders, sibling vs cross-parent naming, cross-user parent rejection, self-parenting (model, form, DB `CheckConstraint`), circular ancestry at multiple depths, max depth & bounded tree truncation, expansion rendering & selected folder states, safe empty/non-empty/recursive deletion with disk file cleanup, and authorization.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **`on_delete=models.PROTECT` + Explicit Recursive Confirmation:** Prevents accidental silent cascade deletion of nested subfolders/photos while supporting atomic bottom-up subtree deletion (`delete_subtree`) when explicitly confirmed by the user.
- **Partial `UniqueConstraint`s for `parent` NULL Handling:** SQLite and PostgreSQL treat `NULL` values as distinct in standard multi-column unique constraints; splitting into conditional unique constraints for root vs child folders enforces uniqueness at the database level across both SQLite and PostgreSQL.
- **Bounded Single-Query Iterative Tree Assembly:** Avoids N+1 recursive SQL queries and unbounded recursion on large datasets while keeping active folder ancestor paths visible and expanded.


---

## [2026-11-26] - Authenticated Account Settings Area

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Implement an authenticated account settings area using Django's built-in authentication system with separate forms and actions for: changing username, changing password (using Django's built-in `PasswordChangeForm`, password validators, and `update_session_auth_hash`), uploading/replacing/removing a profile picture (server-side type/size/dimension validation via Pillow without trusting filename or browser MIME type, stored via Django's configured storage backend with cleanup on replace/remove), and hard-deleting the account (requiring current password reauthentication plus a separate confirmation step).

### 2. Actions Taken (What Was Done)
1. **Profile Model & Storage (`app/apps/accounts/models.py`, `app/apps/accounts/migrations/0002_userprofile.py`, `app/apps/accounts/admin.py`, `app/apps/gallery/services/storage_service.py`):**
   - Added `UserProfile` (`OneToOneField` to `settings.AUTH_USER_MODEL`, `on_delete=models.CASCADE`, `related_name='profile'`) with `profile_picture` `ImageField` using `upload_profile_picture_to` (`users/<user_id>/profile/YYYY/MM/<uuid><ext>`).
   - Added `delete_picture_file()` and `post_delete` signal cleanup using Django's configured storage backend (`field.storage`).
   - Updated `protected_media_serve` in `app/apps/gallery/views.py` to verify ownership for `UserProfile.profile_picture` alongside `Photo`, and updated `accounts/context_processors.py` to expose `user_profile`.
2. **Forms, Rate Limiting & Views (`app/apps/accounts/forms.py`, `app/apps/accounts/rate_limit.py`, `app/apps/accounts/views.py`, `app/apps/accounts/urls.py`):**
   - Added `UsernameChangeForm`, `ProfilePictureForm` (5 MB max, `32..4096` px bounds, `.jpg`/`.jpeg`/`.png`/`.webp` extension + Pillow `verify()` + format verification + EXIF transpose + JPEG re-encoding), and `AccountDeleteForm` (`current_password`, `confirm_username`, `confirm_delete`).
   - Added cache-backed rate limiting (`accounts/rate_limit.py`) returning HTTP `429` on repeated failed password attempts or action bursts.
   - Added `@login_required` views for `/accounts/settings/`, `/accounts/settings/username/`, `/accounts/settings/password/`, `/accounts/settings/picture/`, `/accounts/settings/picture/remove/`, and `/accounts/settings/delete/` (separate confirmation screen on GET, reauthenticated hard deletion on POST cleaning nested `Folder` trees bottom-up before `user.delete()` and `logout(request)`).
3. **Templates & Styling (`app/templates/accounts/settings.html`, `app/templates/accounts/confirm_delete.html`, `app/templates/gallery/partials/header.html`, `app/static/css/gallery.css`):**
   - Built studio-themed settings and delete-confirmation pages with accessible labels, `role="alert"` inline errors, Django `messages`, and mobile touch targets.
   - Linked header username/avatar and mobile drawer menu to `/accounts/settings/`.
4. **Tests (`app/apps/accounts/tests.py`):**
   - Added `AccountSettingsTests` covering auth/CSRF/method boundaries, username updates & validation, Django password validation & session retention, profile picture upload/replace/remove/isolation/rejections, two-step account deletion with cascade & storage cleanup, and rate limiting.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Bottom-Up Folder Cleanup Before `user.delete()`:** Because `Folder.parent` uses `on_delete=models.PROTECT`, cleaning user folder subtrees bottom-up inside `transaction.atomic()` prior to `user.delete()` prevents `ProtectedError` on hard deletion while ensuring `Photo` and `UserProfile` `post_delete` signals remove all media files from storage.
- **Pillow Re-Encoding & `protected_media_serve` Integration:** Never trusts client filenames or MIME types, strips metadata chunks by re-encoding avatars to JPEG, stores via Django's configured storage backend, and protects `/media/users/<id>/profile/...` behind the same $O(1)$ partition and DB ownership checks used by gallery photos.


---

## [2026-11-26] - Fix GIF Animation Delivery & Strengthen GIF Upload Security

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Trace the full image pipeline to determine why uploaded GIFs did not animate and fix the issue without weakening upload security.
  - Ensure accepted GIF uploads retain animation, static images remain unchanged, malformed or excessive GIFs are safely rejected, and tests cover multi-frame, single-frame, oversized, and malformed `.gif` uploads.

### 2. Actions Taken (What Was Done)
1. **Root Cause Identified:**
   - Although `Photo.original_file` preserved the uploaded `.gif`, `image_processor.py` collapsed GIFs to frame 0 via `prepare_rgb_image()` (`.convert('RGB')`) and saved both `preview_image` and `thumbnail` as static JPEGs (`format='JPEG'`, `target_ext='.jpg'`), while `grid.html` (`data-preview-url`), `photo_detail_json` (`preview_url`), and `viewer.js` always served `photo.preview_image.url` instead of `photo.original_file.url`.
2. **GIF Processing & Delivery Fix (`app/apps/gallery/services/image_processor.py`, `app/apps/gallery/views.py`, `app/templates/gallery/partials/grid.html`):**
   - Added explicit `GIF` branch in `process_image_file()` validating format header (`detected_format == 'GIF'`), size (`MAX_GIF_BYTES = 25 MB`), dimensions (`MAX_GIF_DIMENSION = 4096`), frame count (`MAX_GIF_FRAMES = 500`), decoded pixel budget (`MAX_GIF_TOTAL_PIXELS = 150_000_000`), and full frame-by-frame integrity via `ImageSequence.Iterator` + `frame.load()`.
   - Also enforced `detected_format == file_format` for static `JPEG`/`PNG` uploads.
   - Kept grid thumbnails intentionally static JPEGs (`400x400`), set `preview_content = None` for GIFs, rewound `uploaded_file.seek(0)` before returning, and updated `grid.html` (`data-preview-url`) and `photo_detail_json` (`preview_url`) to serve `photo.original_file.url` (`Content-Type: image/gif`) for GIFs while keeping static image handling unchanged.
3. **Automated Tests (`app/apps/gallery/tests/test_uploads.py`):**
   - Added `GifAnimationAndSecurityTests` covering multi-frame GIF upload & animated serving (`n_frames == 3`, `Content-Type: image/gif`), single-frame GIF upload, oversized dimension/frame-count/byte-size animated GIF rejection, and malformed/disguised `.gif` rejection.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Serve Original Animated GIF in Lightbox + Keep Static JPEG Thumbnails:** Preserves exact original frame timing, loop count, disposal methods, and transparency in the full-size viewer without rewriting `storage_service.py` thumbnail paths or inflating grid bandwidth with large animated GIF thumbnails.
- **Frame-by-Frame Validation & Pixel Budget:** Protects server memory against decompression bombs or truncated streams hidden after frame 0 without weakening extension or header validation.


---

## [2026-11-26] - Fix Empty Upload Form Submission & Content Negotiation

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Fix the upload modal behavior when submitting without selecting files so browsers prevent empty submission with an accessible inline error associated with the file input while keeping the user on the current page.
  - Fix server-side validation and content negotiation so normal HTML form POSTs receive a rendered error/redirect with a Django message rather than raw JSON, while requests explicitly expecting JSON still receive a 400 JSON response, preserving CSRF protection and successful uploads.

### 2. Actions Taken (What Was Done)
1. **Server-Side Form & Content Negotiation (`app/apps/gallery/forms.py`, `app/apps/gallery/views.py`):**
   - Fixed `MultipleFileField.clean()` so `required=True` rejects empty file lists (`[]`) cleanly and wired `PhotoUploadForm` into `photo_upload`.
   - Fixed `_is_ajax_or_json` and `photo_upload` so normal `multipart/form-data` browser form submissions are NOT treated as JSON requests; empty HTML POSTs set `messages.error` and redirect back to the originating page/folder, while requests with `X-Requested-With: XMLHttpRequest` or `Accept: application/json` receive `JsonResponse({'success': False, 'error': ...}, status=400)`.
2. **Client-Side Validation & Accessibility (`app/templates/gallery/partials/modals.html`, `app/static/css/gallery.css`, `app/static/js/gallery.js`):**
   - Added `#upload-error` (`class="form-error-banner"`, `role="alert"`, `hidden`) inside `#upload-modal` and replaced `display: none` on `#upload-file-input` with `.sr-only-file-input` + `.dropzone-area:focus-within` / `.has-error` styling so `#upload-file-input` can receive keyboard focus and link to `#upload-error` via `aria-describedby` and `aria-invalid="true"`.
   - Updated `initUploadForm()` and added `openUploadModal()` / `clearUploadError()` in `gallery.js` to block empty submissions with `e.preventDefault()`, display the inline alert, focus `#upload-file-input`, and keep the submit button enabled until valid files are selected.
3. **Automated Tests (`app/apps/gallery/tests/test_uploads.py`):**
   - Added `UploadValidationAndAuthTests` covering modal markup, empty normal HTML POST (redirect + Django message, no raw JSON), empty AJAX/`Accept: application/json` POST (400 JSON), successful upload, missing CSRF token rejection (`403`), and anonymous user redirect (`302`).

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Content Negotiation via Explicit JSON Signals:** Checking `'multipart/form-data' in request.content_type` caused standard HTML file-upload forms to receive raw JSON errors. Restricting JSON responses to `X-Requested-With: XMLHttpRequest`, `application/json` content-type, or `Accept: application/json` aligns with standard browser/fetch semantics.
- **`.sr-only-file-input` Instead of `display: none`:** Browsers cannot focus `display: none` inputs; visually hiding the `<input type="file">` with screen-reader clipping allows native keyboard tabbing, `fileInput.focus()` on validation failure, and visible `:focus-within` feedback on the dropzone without nested interactive roles.


---

## [2026-11-26] - Security Audit of CSRF Handling, Session Cookies & Clickjacking

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Audit CSRF configuration, `SESSION_COOKIE_HTTPONLY` vs `CSRF_COOKIE_HTTPONLY`, AJAX/fetch CSRF token retrieval, unsafe HTTP method handling, `@csrf_exempt` usage, template `csrf_token` coverage, `XFrameOptionsMiddleware` / `X_FRAME_OPTIONS`, and production `Secure` / `SameSite` cookie flags.
  - Fix only confirmed defects, add security regression tests, and run `check`, `check --deploy`, and tests.

### 2. Actions Taken (What Was Done)
1. **Dynamic CSRF Token Helper (`app/static/js/gallery.js`, `app/static/js/viewer.js`):**
   - Replaced stale script-load `const csrftoken = getCookie('csrftoken')` with `getCsrfToken()` (exposed on `window.getCsrfToken`), reading the `csrftoken` cookie dynamically at request time with a DOM fallback (`input[name="csrfmiddlewaretoken"]`), and updated all `fetch()` calls in `gallery.js` and `viewer.js` to call it.
2. **Explicit Production Cookie Defaults & Safe-Method Hardening (`app/config/settings/production.py`, `app/apps/gallery/views.py`, `app/apps/accounts/views.py`):**
   - Explicitly declared `CSRF_COOKIE_HTTPONLY = False` and `CSRF_COOKIE_SAMESITE = 'Lax'` in `production.py` alongside `SESSION_COOKIE_HTTPONLY = True` and `SESSION_COOKIE_SAMESITE = 'Lax'`.
   - Added `@require_safe` to `photo_download` and `protected_media_serve` and `@require_http_methods(['GET', 'POST'])` to `register_view`.
3. **Security Regression Tests (`app/apps/gallery/tests/test_security_audit.py`):**
   - Added 5 regression tests covering middleware/cookie settings across dev & prod, `X-Frame-Options: DENY` headers, `HttpOnly` session cookies, CSRF `403` enforcement across `POST`/`PUT`/`PATCH`/`DELETE` on all mutating endpoints, `405` on unsafe methods to read-only/POST-only routes, and `csrfmiddlewaretoken` presence in all POST forms.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Dynamic Request-Time CSRF Resolution:** Reading `getCookie('csrftoken')` (with DOM fallback) per request rather than caching a module-level constant avoids stale-token `403` failures after login/session rotation and cleanly supports both `CSRF_COOKIE_HTTPONLY = False` and DOM-token fallback.
- **Explicit Safe-Method Decorators on Download/Media Views:** Complements `CsrfViewMiddleware` by ensuring read-only file-serving endpoints reject non-GET/HEAD requests with `405`.


---

## [2026-11-27] - Update README ER Diagram to Match Current Database Schema

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Verify whether the ER diagram in `README.md` was still relevant and accurate against the current codebase, and update it to match the current schema.

### 2. Actions Taken (What Was Done)
1. **Updated Mermaid ERD (`README.md`):**
   - Added `UserPreference` (`id`, `user_id`, `theme`, `updated_at`) and `UserProfile` (`id`, `user_id`, `profile_picture`, `updated_at`) with `OneToOne` (`||--o|`) relationships to `User`.
   - Added `parent_id` (nullable FK) to `Folder` and the self-referential hierarchy relationship (`Folder |o--o{ Folder : "parent of"`).
   - Updated `Folder |o--o{ Photo` cardinality to reflect `Photo.folder` being nullable, aligned PK/FK types to `bigint` (`BigAutoField`), and marked nullable fields (`profile_picture`, `parent_id`, `folder_id`, `preview_image`, `thumbnail`, `metadata_date`).

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Documentation Accuracy:** Keeps the architectural documentation in `README.md` synchronized with `app/apps/accounts/models.py` (`UserPreference`, `UserProfile`) and `app/apps/gallery/models.py` (hierarchical `Folder.parent` and optional `Photo.folder`) without altering any application models or migrations.
