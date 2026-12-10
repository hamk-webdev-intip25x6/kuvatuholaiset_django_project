# HISTORY.md - AI Agent Change & Decision Log

This log provides a human-readable, chronological record of all changes, directives, and architectural decisions made by AI agents working on this codebase.

---

## [2026-12-10] - Refresh README and Entity-Relationship Diagram

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - "Check if the README and Entity relationship diagram are up to date. If they aren't or are incorrect in other ways, fix the mistakes and missing things."

### 2. Actions Taken (What Was Done)
- Updated `README.md` to reflect the current account, folder, photo, tag, preference, and profile models, including Django permission relationships, camera metadata, optional photo folders, materialized folder paths, and storage-backed file fields.
- Corrected stale UI and behavior descriptions, and documented current multi-term search, pagination, bulk actions, account settings, localization, upload/GIF constraints, theme persistence, storage backends, and deployment configuration.
- Clarified that the predictable demo accounts created by `seed_demo` are for local development only.
- No application code or migrations were changed; no database schema changes were needed.
- Validation: attempted `python app/manage.py check` and `python app/manage.py makemigrations --check --dry-run`; Django is not installed in the environment, so these checks could not run. No dependencies were installed for this documentation-only change.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- Used the current models, migrations, routes, settings, and service behavior as the source of truth so the ERD describes the implemented schema rather than only the original plan.
- Documented external storage separately from database file keys, and distinguished authenticated database-backed preferences from anonymous browser-local preferences to avoid overstating or misrepresenting persistence and media behavior.
- Kept this change documentation-only: the identified gaps were stale or missing descriptions, not defects in the application schema.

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


---

## [2026-11-27] - Make Root "Library" Breadcrumb Clickable

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Make the root breadcrumb (`LIBRARY`) clickable so clicking or activating it with the keyboard navigates to the root of the authenticated user's media library via the existing folder navigation mechanism, preserving ownership isolation and existing nested breadcrumb links.

### 2. Actions Taken (What Was Done)
1. **Updated Breadcrumb Markup (`app/templates/gallery/partials/toolbar.html`):**
   - Changed the breadcrumb container to `<nav class="breadcrumb-trail" aria-label="Breadcrumb">`, added `aria-hidden="true"` to separators, and replaced `<span class="breadcrumb-root">LIBRARY</span>` with `<a href="{% url 'gallery:index' %}" class="breadcrumb-root">LIBRARY</a>`.
2. **Unified Clickable Breadcrumb & Focus Styles (`app/static/css/gallery.css`):**
   - Unified `.breadcrumb-root` and `.breadcrumb-ancestor` styling with pointer cursor, hover accent/underline indicator, and `:focus-visible` outline for keyboard navigation.
3. **Added Regression Test (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added `test_library_root_breadcrumb_navigation_and_isolation` verifying the clickable `LIBRARY` link from nested folders and `ALL MEDIA`, preservation of ancestor breadcrumb links, and strict per-user folder isolation at the media root.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Reuse Existing Server-Derived Navigation:** Linking directly to `{% url 'gallery:index' %}` reuses `@login_required index_view`, which derives all folder and media queries exclusively from `request.user` without accepting any client-supplied user ID or root path.
- **Native Anchor Accessibility:** Using a standard `<a href>` element provides native keyboard activation (`Enter`), assistive technology link semantics, and consistent styling alongside `.breadcrumb-ancestor` links without extra JavaScript or third-party dependencies.


---

## [2026-11-27] - Mobile-Friendly Single-Line Scrollable Breadcrumb Layout

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Improve the breadcrumb layout on narrow mobile screens (`320px`, `375px`, `430px`) so it stays on a single horizontally scrollable line without wrapping individual items or causing page-level horizontal overflow, preserves click/keyboard navigation, and initially scrolls to show the current folder.

### 2. Actions Taken (What Was Done)
1. **CSS Layout & Overflow Containment (`app/static/css/gallery.css`):**
   - Added `min-width: 0` on `.app-body`, `.main-content`, `.toolbar-primary`, and `.breadcrumb-trail` plus `width: 100%; max-width: 100vw` on `.app-container` so long folder paths cannot widen the page.
   - Configured `.breadcrumb-trail` with `flex-wrap: nowrap`, `overflow-x: auto`, `overflow-y: hidden`, `-webkit-overflow-scrolling: touch`, `overscroll-behavior-x: contain`, `scroll-padding-inline: 12px`, and `scrollbar-width: thin`.
   - Set `flex-shrink: 0; white-space: nowrap` on `.breadcrumb-root`, `.breadcrumb-ancestor`, `.breadcrumb-separator`, and `.breadcrumb-current` so individual segments never wrap or compress.
   - Inside `@media (max-width: 768px)`, wrapped `.toolbar-primary` so `.breadcrumb-trail` spans the full row width (`flex: 1 1 100%; width: 100%`) above `.toolbar-controls`, with `min-height: 32px` tap-friendly inline-flex links.
2. **Initial Scroll to Current Folder (`app/static/js/gallery.js`):**
   - Added `initBreadcrumbScroll()` on `DOMContentLoaded` to scroll `.breadcrumb-trail` to reveal `.breadcrumb-current` when the trail overflows horizontally (handling both normal deep paths and single very long folder names).
3. **Added Test (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added `test_long_nested_breadcrumb_renders_single_line_scrollable_container` verifying deep long-name breadcrumb rendering and links.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Flex `min-width: 0` + Dedicated Mobile Row:** Without `min-width: 0` and wrapping `.toolbar-primary` on mobile, the search/sort controls squeeze `.breadcrumb-trail` down to ~100px at `320px` width or allow long segments to trigger page overflow. Giving the breadcrumb its own full-width row on mobile preserves all toolbar controls while letting users touch-scroll long paths horizontally.
- **Minimal Vanilla JS Auto-Scroll:** CSS alone cannot reliably initialize horizontal scroll position to the trailing end without RTL side effects, so a small `DOMContentLoaded` check aligns `.breadcrumb-current` into view on load without interfering with subsequent manual or keyboard scrolling.


---

## [2026-11-27] - Fix Mobile Breadcrumb Touch Panning, Drag-to-Scroll & Static Cache Busting

### 1. User Directive & Intent Reflection
- **What the user reported:**
  - On mobile, the breadcrumb trail was still not drag/touch scrollable and only showed ~2-3 folders.

### 2. Actions Taken (What Was Done)
1. **CSS Touch Panning & Mobile Typography (`app/static/css/gallery.css`):**
   - Added `flex-shrink: 0` on `.toolbar-primary`, `touch-action: pan-x`, `user-select: none`, and `.is-scrollable`/`.is-dragging` grab cursors on `.breadcrumb-trail`, plus `-webkit-user-drag: none` on `.breadcrumb-root, .breadcrumb-ancestor`.
   - Tightened mobile breadcrumb sizing (`font-size: 11px`, `letter-spacing: 0.8px`, `gap: 6px`, `min-height: 36px` tap targets) inside `@media (max-width: 768px)`.
2. **Prevented Link Ghost-Drag & Added Pointer Drag-to-Scroll (`app/templates/gallery/partials/toolbar.html`, `app/static/js/gallery.js`):**
   - Added `draggable="false"` on breadcrumb `<a>` links and `dragstart` prevention in JS.
   - Enhanced `initBreadcrumbScroll()` with pointer/mouse drag-to-scroll (preserving native touch scrolling and click navigation) and a `load` fallback scroll to `.breadcrumb-current` if layout settles after `DOMContentLoaded`.
3. **Static Asset Cache Busting (`app/templates/base.html`):**
   - Appended `?v=20261127b` to `tokens.css`, `gallery.css`, and `gallery.js` so mobile browsers fetch the updated styles and scripts immediately instead of serving cached pre-edit assets.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Explicit `touch-action: pan-x` + No Native Link Drag:** Inside `overflow: hidden` shell containers, `<a>` tags without `touch-action: pan-x` and `draggable="false"` can intercept horizontal drag gestures on mobile and pointer devices. Handling pointer drag for non-touch inputs while leaving native touch panning enabled ensures smooth scrolling across both real phones and browser device emulators.


---

## [2026-11-27] - Display Immediate Child Folder Cards in Main Content Area

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Display the current folder's immediate child folders in the main library content area alongside or directly before the image grid using visually distinct folder cards, without recursively showing deeper descendants, duplicate DB queries, or cross-user folders.

### 2. Actions Taken (What Was Done)
1. **Reused Existing Single-Query Tree Data (`app/apps/gallery/services/folder_tree.py`, `app/apps/gallery/views.py`):**
   - Extended `build_folder_tree()` to return `active_children` directly from the already-fetched, `owner=user`-scoped, `photo_count`-annotated `children_map` (with a single `owner=user, parent=active_folder` fallback only if `truncated` is True).
   - Passed `child_folders` into `index_view` context with zero additional database queries in normal operation.
2. **Added Child Folder Grid Partial & Styling (`app/templates/gallery/partials/child_folders.html`, `app/templates/gallery/index.html`, `app/static/css/gallery.css`, `app/templates/base.html`):**
   - Created `child_folders.html` rendering `<a href="{% url 'gallery:index' %}?folder={{ child.id }}" class="folder-card">` cards inside `#child-folders-grid` directly before `#main-photo-grid` (and suppressing the empty-photo placeholder when subfolders are present).
   - Styled `.folder-grid` and `.folder-card` with a 3px amber left border, amber-tinted folder icon badge, folder name, `FOLDER · N PHOTOS` metadata, chevron, hover/focus-visible states, and responsive mobile columns (`minmax(140px, 1fr)`).
   - Bumped `gallery.css` cache-busting query string in `base.html` to `?v=20261127c`.
3. **Added Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added `test_immediate_child_folders_displayed_in_main_content_and_isolated` covering immediate children (including empty folders), exclusion of grandchildren, photo grid coexistence, container-only folders without direct photos, leaf empty state, and cross-user 404 isolation.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Zero-Duplicate-Query Reuse:** `build_folder_tree()` already queries all user folders with `Count('photos')` annotated, so extracting `active_children` there avoids an extra `Folder` query on every folder page load while keeping strict `owner=user` isolation.
- **Dedicated Section Directly Before `#main-photo-grid`:** Keeps `viewer.js`'s `.photo-card` collection and `#main-photo-grid` behavior untouched while providing a distinct, responsive, keyboard-navigable folder card layout on both desktop and mobile.


---

## [2026-11-27] - Show Top-Level Folders in Main Content Area at Library Root

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Display all main (top-level) folders—without nested child folders—directly in the main content area when viewing the Library root (`/`), instead of only showing the empty-state prompt to choose a folder.

### 2. Actions Taken (What Was Done)
1. **Exposed Top-Level Folders Without Extra Queries (`app/apps/gallery/services/folder_tree.py`, `app/apps/gallery/views.py`):**
   - Added `root_folders` (`parent_id=None`, `owner=user`, `photo_count` annotated) to `build_folder_tree()`'s return dict using the existing `children_map` (with a `parent__isnull=True` fallback only when `truncated` is `True`).
   - Updated `index_view` to set `child_folders` to `tree_data['root_folders']` at the Library root (`not active_folder and not all_media_mode`), `tree_data['active_children']` inside a folder, and `[]` in `ALL MEDIA` mode.
2. **Contextual Section Heading (`app/templates/gallery/partials/child_folders.html`):**
   - Updated header and `aria-label` to render `FOLDERS (N)` at the Library root and `SUBFOLDERS (N)` inside a folder; users with zero folders continue to see `empty_state.html`.
3. **Extended Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Extended `test_immediate_child_folders_displayed_in_main_content_and_isolated` to verify that top-level folders appear at `/` while nested children and other users' folders are excluded, and that a user with zero folders still receives the empty-state prompt.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Zero Duplicate Queries & Unified Card UI:** Reuses the exact same `build_folder_tree()` data, `child_folders.html` card grid, and ownership scoping so navigating from `LIBRARY` root into any folder and its subfolders is visually and structurally consistent across desktop and mobile.


---

## [2026-11-27] - Fix Mobile Vertical Scrolling & Narrow-Viewport Overflow on Account Settings

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Identify why the account-settings page cannot be vertically scrolled on mobile and fix it with the smallest CSS/template change without breaking desktop layout or gallery scrolling.

### 2. Actions Taken (What Was Done)
1. **Identified Root Cause:**
   - Global `body` CSS set `height: 100dvh; overflow: hidden;` (intended for the fixed-shell gallery view), while `.settings-page` and `.settings-main` had no internal scroll container, clipping everything below `100dvh` on mobile and shorter viewports.
   - Additionally, `.settings-page .top-header` did not wrap on `320px–375px` viewports and `.settings-card` / `.form-input` lacked `min-width: 0` containment.
2. **Enabled Document Scrolling on Account Settings (`app/templates/base.html`, `app/templates/accounts/settings.html`, `app/templates/accounts/confirm_delete.html`, `app/static/css/gallery.css`):**
   - Added `{% block body_class %}{% endblock %}` on `<body>` in `base.html`, opted `settings.html` and `confirm_delete.html` into `scrollable-page`, and added `body.scrollable-page { height: auto; min-height: 100dvh; overflow-x: hidden; overflow-y: auto; }` in `gallery.css`.
   - Added `min-width: 0` / `width: 100%` containment on `.settings-main`, `.settings-container`, `.settings-card`, and mobile `.settings-card .form-input`, plus responsive header wrapping for `.settings-page .top-header` inside `@media (max-width: 768px)`.
   - Bumped `gallery.css` cache-busting query string in `base.html` to `?v=20261127d`.
3. **Updated Tests (`app/apps/accounts/tests.py`):**
   - Asserted `class="scrollable-page"` on `settings.html` and `confirm_delete.html` and verified `gallery:index` does not receive it.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Document Scrolling Over Nested Scroll Containers:** Using `body.scrollable-page` preserves `body { height: 100dvh; overflow: hidden; }` for the gallery shell while allowing native document scrolling on account settings so mobile keyboards smoothly scroll focused inputs into view without fixed headers obstructing lower fields.


---

## [2026-11-27] - Fix Mobile Lightbox Zoom Resolution & Progressive Original Upgrade

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Implement the smallest fix for blurry mobile Lightbox zoom compared to the crisp Loupe magnifier, without loading original images in the thumbnail grid.

### 2. Actions Taken (What Was Done)
1. **Crisp Zoom Sizing Without Compositor Texture Upscaling (`app/static/css/gallery.css`, `app/static/js/viewer.js`):**
   - Removed `will-change: transform;` from `.lightbox-image-stage` and added `max-height: 78dvh` plus explicit `image-orientation: from-image` on `.lightbox-main-img` and `.loupe-lens`.
   - Updated `LightboxViewer.updateStageTransform()` so zooming (`zoomLevel > 1.0`) scales `#lightbox-main-img`'s CSS layout dimensions (`width`/`height`) relative to its `1x` viewport-fitted size rather than applying GPU `transform: scale()`, allowing mobile browsers to rasterize directly from the full decoded image bitmap while preserving pan/rotation transforms and accurate Loupe coordinates.
2. **Progressive Original-Resolution Upgrade in Lightbox (`app/static/js/viewer.js`, `app/templates/base.html`):**
   - Updated `LightboxViewer.loadImage()` with stale-request guards (`requestedPhotoId`) and an off-screen `Image()` preloader that swaps `this.mainImg.src` to `data.original_url` for `JPEG`/`PNG` photos once downloaded (keeping the grid on `400×400` thumbnails and `RAW` photos on `preview_image`).
   - Bumped `gallery.css` and `viewer.js` cache-busting query strings in `base.html` to `?v=20261127e`.
3. **Added Test (`app/apps/gallery/tests/test_uploads.py`):**
   - Added `LightboxImageSourceTests` verifying the grid serves `photo.thumbnail.url` (`400×400`) while `photo_detail_json` exposes both `preview_url` and `original_url`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Layout Dimension Zooming vs `transform: scale()`:** `will-change: transform` + `transform: scale()` caches `#lightbox-image-stage` as a `1x` mobile-width GPU texture and upscales it blurrily, whereas sizing `#lightbox-main-img` matches the Loupe's `background-size` rasterization path at native device resolution.
- **Flicker-Free Preload Upgrade:** Preloading `original_url` in an off-screen `Image` keeps the fast `1920px` preview visible with no blank flash while delivering full original detail when available.


---

## [2026-11-27] - Disable Automatic Full-Resolution Original Loading in Lightbox

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Confirm whether the Lightbox auto-loads full-resolution originals and disable that behavior because it makes image loading sluggier.

### 2. Actions Taken (What Was Done)
1. **Removed Background Original Preload (`app/static/js/viewer.js`, `app/templates/base.html`):**
   - Removed the `originalLoader` preload and `original_url` swap from `LightboxViewer.loadImage()` so the viewer strictly loads `photo.previewUrl` (`preview_image`, or `original_file` for GIFs) while preserving the `requestedPhotoId` stale-request guard and crisp layout-dimension zoom (`updateStageTransform()`).
   - Bumped `viewer.js` cache-busting query string in `base.html` to `?v=20261127f`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Fast Lightbox Navigation Without Heavy Original Transfers:** Keeping `mainImg.src` on the `1920×1920` web preview avoids downloading multi-megabyte original files when browsing photos, while layout-dimension zooming still resolves mobile zoom blurriness.


---

## [2026-11-27] - On-Demand "Load Full-Resolution Image" Button in Lightbox

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Add an on-demand "Load full-resolution image" button to the Lightbox viewer that requests the protected original image only when clicked, disables and shows a loading state while keeping the preview visible, swaps in the original while preserving zoom controls, shows active state when loaded, and displays a helpful error without breaking the viewer on failure.

### 2. Actions Taken (What Was Done)
1. **Added Button & Status Banner (`app/templates/gallery/partials/lightbox.html`, `app/static/css/gallery.css`, `app/templates/base.html`):**
   - Added `#lightbox-fullres-btn` (`LOAD FULL-RESOLUTION`, `aria-label="Load full-resolution image"`) and `#lightbox-status-msg` (`role="alert"`, `hidden`) inside `.lightbox-bottom-bar`.
   - Added `.lightbox-btn:focus-visible`, `.lightbox-btn.is-loading`, `.lightbox-btn.is-active`, and `.lightbox-status-msg` styles, and bumped `gallery.css` / `viewer.js` cache-busting query strings to `?v=20261127g`.
2. **Implemented Explicit Fetch & Decode Flow (`app/static/js/viewer.js`):**
   - Added `loadFullResolution()`, `setFullResButtonState()`, `showStatusError()`, `clearStatusMessage()`, and `revokeObjectUrl()` on `LightboxViewer`.
   - Fetches `data.original_url` via `fetch(originalUrl, { credentials: 'same-origin' })` only when requested, decodes via `Image` + object URL before replacing `mainImg.src` (preserving `zoomLevel`, `panX`, `panY`, `rotation`, and updating the Loupe if active), blocks duplicate requests while loading or active, and keeps the preview visible with an error message on failure or RAW files.
3. **Extended Tests (`app/apps/gallery/tests/test_uploads.py`):**
   - Extended `LightboxImageSourceTests` to verify `#lightbox-fullres-btn` and `#lightbox-status-msg` markup and confirm protected `original_url` serving returns `200` for the owner and `404` for another user.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Single-Request Protected Fetch + Object URL:** Fetching `original_url` once via `fetch` with same-origin credentials enforces `protected_media_serve` ownership checks, captures HTTP failure codes for clear user feedback, avoids duplicate network fetches when assigning `mainImg.src`, and cleanly revokes object URLs on photo change or modal close.


---

## [2026-11-27] - Add Photo Selection Mode to Image Grid

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Add a photo-selection mode to the folder image grid with a "Select" button above the grid, per-photo selection controls hidden until selection mode starts, visual selected-card distinction, live selected count, and a "Cancel" button that clears selections and restores normal Lightbox viewing, without adding any move API.

### 2. Actions Taken (What Was Done)
1. **Toolbar & Grid Card Markup (`app/templates/gallery/partials/toolbar.html`, `app/templates/gallery/partials/grid.html`):**
   - Added `#photo-select-mode-btn` (`SELECT`), `#photo-select-cancel-btn` (`CANCEL`, initially `hidden`), and `#photo-selection-count` (`0 SELECTED`, initially `hidden`) in `.toolbar-secondary-right` when `photos` are present.
   - Added `.photo-card-select-btn` (`role="checkbox"`, `aria-checked="false"`, initially `hidden`) to each `.photo-card`.
2. **Selection Styling (`app/static/css/gallery.css`, `app/templates/base.html`):**
   - Added `.selection-toggle-btn`, `.selection-cancel-btn`, `.selection-count-text`, `.photo-card-select-btn`, `.photo-card.is-selected` (amber outline/border, subtle amber thumbnail overlay, tinted footer, checked amber checkbox), and `:focus-visible` outlines.
   - Bumped `gallery.css`, `gallery.js`, and `viewer.js` cache-busting query strings in `base.html` to `?v=20261127h`.
3. **Selection & Viewer Guard Logic (`app/static/js/gallery.js`, `app/static/js/viewer.js`):**
   - Added `initPhotoSelection()` in `gallery.js` supporting click, keyboard (`Enter`/`Space` on selection buttons or cards, `Escape` to cancel), live count updates, and `Cancel` reset.
   - Added `isSelectionModeActive()` guard in `LightboxViewer.refreshPhotoList()` so clicking cards or checkboxes during selection mode never opens the Lightbox while normal viewing outside selection mode stays unchanged.
4. **Added Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added `PhotoSelectionModeUiTests` verifying initial hidden state of selection controls, checkbox attributes per photo card, and omission on empty folders.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Capture-Phase Grid Delegation + Viewer Mode Guard:** Handling selection clicks at `#main-photo-grid` in capture phase alongside `isSelectionModeActive()` in `LightboxViewer` guarantees selection toggles never accidentally open the Lightbox on touch or desktop while keeping `.photo-card-fav-btn` and normal Lightbox viewing intact.


---

## [2026-11-27] - Extend Photo Selection Mode with Select All & Clear All

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Extend photo-selection mode with `Select All` (selecting every photo currently displayed in the open folder without selecting hidden/child/other-user items) and `Clear All` (deselecting all photos while staying in selection mode), keeping `Cancel` and empty-folder safety intact.

### 2. Actions Taken (What Was Done)
1. **Added Toolbar Controls (`app/templates/gallery/partials/toolbar.html`, `app/static/css/gallery.css`, `app/templates/base.html`):**
   - Added `#photo-select-all-btn` (`SELECT ALL`) and `#photo-clear-all-btn` (`CLEAR ALL`, initially `hidden` and `disabled`) in `.toolbar-secondary-right` alongside `#photo-select-cancel-btn`.
   - Added `.selection-action-btn` styles (`:hover:not(:disabled)`, `:disabled`, `[aria-pressed="true"]`, `:focus-visible`, and mobile `min-height: 32px`) and bumped `gallery.css` / `gallery.js` cache-busting query strings in `base.html` to `?v=20261127i`.
2. **Implemented Select All & Clear All Logic (`app/static/js/gallery.js`):**
   - Updated `initPhotoSelection()` with `selectAllDisplayed()` and `clearAllSelections()` scoped strictly to `mainGrid.querySelectorAll('.photo-card')`.
   - Updated `updateCount()` to keep `selectedCount` accurate without duplicates, toggle `aria-pressed` on `Select All` when all displayed photos are selected vs manually deselected, and disable `Clear All` when `0` photos are selected.
3. **Extended Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Extended `PhotoSelectionModeUiTests` to verify `photo-select-all-btn` and `photo-clear-all-btn` initial hidden state and omission on empty folders.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **DOM-Scoped Selection State:** Querying only `.photo-card` elements inside `#main-photo-grid` guarantees `Select All` acts exclusively on the authenticated user's currently rendered photos (excluding child folder cards, other pages, filtered-out photos, and other users' libraries), while `Clear All` clears selection without leaving selection mode.


---

## [2026-11-27] - Implement Atomic Bulk Photo Move Backend Endpoint

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Implement the backend operation for moving multiple selected photos into another folder using JSON `{ "image_ids": [...], "destination_folder_id": ... }` following existing Django URL, view, CSRF, and authorization conventions, executing atomically with zero partial moves and without per-image ownership queries (no folder-picker UI yet).

### 2. Actions Taken (What Was Done)
1. **Added URL Route (`app/apps/gallery/urls.py`):**
   - Added `photos/move/` (`name='photo_bulk_move'`) and optional `gallery/photos/move/` alias pointing to `views.photo_bulk_move`.
2. **Implemented `photo_bulk_move` (`app/apps/gallery/views.py`):**
   - Decorated with `@login_required` and `@require_POST` (using Django's standard `CsrfViewMiddleware`).
   - Validated `application/json` content-type, JSON object body, non-empty list of positive integer `image_ids` (rejecting booleans/strings/negatives), and positive integer `destination_folder_id`.
   - Wrapped destination folder ownership check, single-query `id__in` + `owner=request.user` photo ownership/existence verification, and bulk `.update(folder=destination_folder, date_modified=timezone.now())` inside `transaction.atomic()` to prevent partial moves and return structured JSON.
3. **Added Tests (`app/apps/gallery/tests/test_photo_move.py`):**
   - Added `PhotoBulkMoveTests` covering auth (`302`), method checks (`405`), CSRF enforcement (`403`), malformed/invalid JSON & types (`400`), bulk move success + `assertNumQueries`, partial-move prevention, and cross-user isolation (`404`).

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Single-Query Ownership Verification + Atomic Bulk Update:** Checking `Photo.objects.filter(id__in=unique_ids, owner=request.user).values_list('id', flat=True)` against `len(unique_ids)` inside `transaction.atomic()` avoids $O(N)$ per-photo queries and guarantees all-or-nothing atomicity before executing a single SQL `UPDATE`.


---

## [2026-11-27] - Fix Hidden State Specificity for Selection Toolbar Controls

### 1. User Directive & Intent Reflection
- **What the user reported:**
  - `Select All`, `Clear All`, and `Cancel` buttons were visible even before `Select` was clicked and selection mode was active.

### 2. Actions Taken (What Was Done)
1. **Added Explicit `[hidden]` CSS Rule (`app/static/css/gallery.css`, `app/templates/base.html`):**
   - Added `display: none;` for `.selection-toggle-btn[hidden]`, `.selection-action-btn[hidden]`, `.selection-cancel-btn[hidden]`, and `.selection-count-text[hidden]` so `display: inline-flex;` on the class selectors no longer overrides the HTML `hidden` attribute.
   - Bumped `gallery.css` cache-busting query string in `base.html` to `?v=20261127j`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **CSS Specificity:** Class selectors like `.selection-action-btn { display: inline-flex; }` override the browser user-agent `[hidden] { display: none; }` rule unless `[hidden]` is explicitly matched in author CSS.


---

## [2026-11-27] - Add Destination-Folder Picker Modal for Bulk Photo Move

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Add a "Move selected" button when at least one photo is selected, opening an accessible folder-picker dialog reusing existing modal and folder-tree patterns to browse nested authorized folders, display the selected destination, disable Move until a valid destination is chosen, preserve selection on Cancel/Escape, and execute the move only when Move is confirmed.

### 2. Actions Taken (What Was Done)
1. **Added Toolbar Trigger & Folder-Picker Modal (`app/templates/gallery/partials/toolbar.html`, `app/templates/gallery/partials/modals.html`, `app/templates/gallery/partials/move_folder_tree_node.html`):**
   - Added `#photo-move-selected-btn` (`MOVE SELECTED`, initially `hidden` and `disabled`) in `.toolbar-secondary-right`.
   - Added `#move-photos-modal` (`role="dialog"`, `aria-modal="true"`, `aria-labelledby="move-photos-title"`) with `#move-destination-summary`, recursive `move_folder_tree_node.html` tree reusing `folder_tree` (`owner=request.user`), and `CANCEL` / `MOVE` (initially `disabled`) actions.
2. **Added Picker Styling & Interactive Focus/Tree Logic (`app/static/css/gallery.css`, `app/static/js/gallery.js`, `app/templates/base.html`):**
   - Added `.selection-move-btn` and `.move-folder-*` styles in `gallery.css` and bumped `gallery.css` / `gallery.js` cache-busting query strings in `base.html` to `?v=20261127k`.
   - Updated `initPhotoSelection()` and added `initMovePhotosModal()` in `gallery.js` with nested folder expand/collapse (`click`, `ArrowRight`/`ArrowLeft`), destination selection highlighting, `Tab`/`Shift+Tab` focus trap, `Escape` closing without exiting selection mode or clearing selected photos, focus restoration to `#photo-move-selected-btn`, and `POST /photos/move/` submission only when `MOVE` is activated.
3. **Extended Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Extended `PhotoSelectionModeUiTests` to verify `#photo-move-selected-btn`, `#move-photos-modal`, nested authorized destination folders, disabled initial `MOVE` button, and exclusion of other users' folders.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Reuse `folder_tree` & Existing `.modal-backdrop` Pattern:** Rendering `folder_tree` inside the same modal architecture used across the app ensures strict `owner=request.user` isolation, consistent studio styling, zero duplicate DB queries, and clear separation between picking a destination and confirming the bulk move.


---

## [2026-11-27] - Connect Bulk Move Confirmation Flow & Success/Error Feedback

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Connect the photo-selection UI and destination-folder picker to `POST /photos/move/` with CSRF protection, single-flight loading lock, success state cleanup (removing moved photos / refreshing folder, clearing selection mode, closing picker, displaying success feedback), and recoverable failure handling that preserves the selection and shows useful errors.

### 2. Actions Taken (What Was Done)
1. **Enhanced Bulk-Move Submission & Feedback (`app/static/js/gallery.js`, `app/templates/base.html`):**
   - Added safe DOM toast helpers `showToast()` and `initPendingToast()` (persisting post-reload confirmation across `window.location.reload()` via `sessionStorage` with `textContent` escaping).
   - Wired `exitSelectionMode` into `initMovePhotosModal()`, disabled close/cancel/folder-tree clicks (`aria-busy="true"`) while `isSubmitting` is active, parsed JSON and non-JSON (`403`/HTTP) errors cleanly without clearing selected photos on failure, and on success removed moved cards, exited selection mode, closed the picker modal, displayed the success toast, and reloaded the current folder.
   - Bumped `gallery.js` cache-busting query string in `base.html` to `?v=20261127l`.
2. **Extended Integration Tests (`app/apps/gallery/tests/test_photo_move.py`):**
   - Added `test_source_and_destination_grids_update_after_bulk_move` verifying moved photos are removed from the source folder grid and appear in the nested destination folder grid after `POST /photos/move/`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Clean State Synchronization + Persistent Success Toast:** Removing moved cards, exiting selection mode, closing the modal, and persisting the success toast across reload gives immediate feedback while ensuring sidebar counts, subfolder card counts, `ALL`/`FAVOURITES` tab counts, and Lightbox photo lists reflect the committed database state.


---

## [2026-11-27] - Implement Bulk Photo Deletion via Selection Mode

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Implement bulk image deletion via the same photo-selection menu.

### 2. Actions Taken (What Was Done)
1. **Backend Endpoint & Shared Validation (`app/apps/gallery/urls.py`, `app/apps/gallery/views.py`):**
   - Extracted `_parse_bulk_photo_json()` to share JSON content-type, object, and positive-integer `image_ids` validation between `photo_bulk_move` and `photo_bulk_delete`.
   - Added `photo_bulk_delete` (`POST /photos/delete/`, `name='photo_bulk_delete'`, plus `/gallery/photos/delete/` alias) decorated with `@login_required` and `@require_POST`, verifying single-query `id__in` + `owner=request.user` ownership inside `transaction.atomic()` to prevent partial deletes while firing `post_delete` file cleanup signals.
2. **Selection Toolbar, Confirmation Modal & JS (`app/templates/gallery/partials/toolbar.html`, `app/templates/gallery/partials/modals.html`, `app/static/css/gallery.css`, `app/static/js/gallery.js`, `app/templates/base.html`):**
   - Added `#photo-delete-selected-btn` (`DELETE SELECTED`, visible/enabled when `>= 1` photo is selected) and `#delete-photos-modal` confirmation dialog.
   - Extracted shared `submitSelectionBulkJson()`, `completeBulkSelectionSuccess()`, and `trapModalTabFocus()` helpers in `gallery.js` and added `initDeletePhotosModal()` with focus management, `Escape`/`Cancel` state preservation, loading lock, recoverable error handling, and success toast + reload.
   - Bumped `gallery.css` and `gallery.js` cache-busting query strings in `base.html` to `?v=20261127m`.
3. **Tests (`app/apps/gallery/tests/test_photo_move.py`, `app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added `PhotoBulkDeleteTests` covering auth (`302`), methods (`405`), CSRF (`403`), invalid JSON (`400`), atomic deletion + disk file removal, and partial-delete/ownership isolation (`404`); extended `PhotoSelectionModeUiTests` for the delete button and modal markup.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Shared Validation & Atomic Signal-Safe Deletion:** Reusing `_parse_bulk_photo_json()` and `submitSelectionBulkJson()` eliminates duplication between bulk move and bulk delete, while `QuerySet.delete()` inside `transaction.atomic()` guarantees all-or-nothing DB deletion and removes orphaned media files from disk via `Photo` `post_delete` signals.


---

## [2026-11-27] - Replace Sidebar Folder Trash Icon with Three-Dot Action Menu

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Replace each sidebar folder's directly visible trash icon with a persistent three-dot action button (`Open actions for [folder name]`) that opens a compact dropdown menu containing the existing `Delete` action, keeping only one menu open at a time, closing on outside click or `Escape`, and never navigating into the folder.

### 2. Actions Taken (What Was Done)
1. **Updated Sidebar Folder Template (`app/templates/gallery/partials/folder_tree_node.html`):**
   - Replaced the direct trash icon button with `.folder-actions-menu-wrap` containing `.folder-actions-btn` (`aria-haspopup="menu"`, `aria-expanded="false"`, `aria-label="Open actions for {{ node.folder.name }}"`) and `.folder-actions-dropdown` (`role="menu"`, initially `hidden`) holding the `.delete-folder-btn` (`role="menuitem"`, `Delete`).
2. **Added Persistent Menu & Truncation-Safe Styles (`app/static/css/gallery.css`, `app/templates/base.html`):**
   - Replaced `.delete-folder-btn` styles with `.folder-actions-menu-wrap` (`flex-shrink: 0`), persistent `.folder-actions-btn` (`28px` desktop, `36px` mobile), `.folder-actions-dropdown` (including `.open-up` flip and `[hidden]` rule), `.folder-action-menu-item`, and `.folder-item.menu-open` stacking.
   - Bumped `gallery.css` and `gallery.js` cache-busting query strings in `base.html` to `?v=20261127n`.
3. **Added Single-Menu Toggle & Keyboard Logic (`app/static/js/gallery.js`):**
   - Wired `.folder-actions-btn` click and `ArrowDown` handlers in `initFolderActions()` with `closeAllFolderMenus()`, outside-click dismissal, `Escape` dismissal with focus restoration, bottom-edge `.open-up` flip inside `#folders-list-container`, and automatic menu dismissal before opening `#delete-folder-modal`.
4. **Added Test (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added `test_sidebar_folder_three_dot_action_menu_replaces_direct_trash_icon` verifying the three-dot trigger attributes, hidden menu container, `Delete` menuitem, and removal of the direct trash button.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Sibling Menu Wrapper + `flex-shrink: 0`:** Keeping `.folder-actions-menu-wrap` as a `flex-shrink: 0` sibling of `.folder-item-left` (`min-width: 0`) ensures long folder names truncate cleanly without pushing the three-dot trigger out of the sidebar and prevents menu clicks from triggering folder link navigation.


---

## [2026-11-27] - Add "Rename Folder" Action to Sidebar Three-Dot Menu

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Add a "Rename folder" action to each sidebar folder's three-dot menu reusing the existing `folder_update` endpoint, enforcing auth/ownership, trimming, length, duplicate, and anti-filesystem-path validation, and updating the sidebar and breadcrumb in-place without a full page reload.

### 2. Actions Taken (What Was Done)
1. **Shared Folder Name & Path Validation (`app/apps/gallery/models.py`, `app/apps/gallery/forms.py`, `app/apps/gallery/views.py`):**
   - Added `validate_folder_name()` in `models.py` (used by `Folder.clean()` and `FolderForm.clean_name()`) to trim names and reject empty values, `/`, `\`, null bytes, `.`, `..`, and Windows drive prefixes.
   - Updated `_folder_form_error_message()` and `folder_update()` (`POST /folder/<pk>/update/`) to surface path validation errors and handle `None` safely while preserving `parent_id`, auth, ownership (`owner=request.user`), and duplicate/length checks.
2. **Rename Menu Item, Modal & Live DOM Updates (`app/templates/gallery/partials/folder_tree_node.html`, `app/templates/gallery/partials/modals.html`, `app/templates/gallery/partials/toolbar.html`, `app/static/js/gallery.js`, `app/templates/base.html`):**
   - Added `.rename-folder-btn` (`Rename`) inside `.folder-actions-dropdown`, `#rename-folder-modal` prefilled with the current folder name, and `data-folder-id` attributes on `.breadcrumb-ancestor` / `.breadcrumb-current`.
   - Implemented rename form submission in `initFolderActions()` updating the sidebar node, active/ancestor breadcrumbs, `document.title`, main-content folder cards, and destination picker names in-place with a success toast.
   - Bumped `gallery.js` cache-busting query string in `base.html` to `?v=20261127o`.
3. **Added Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added `test_rename_folder_endpoint_validation_authorization_and_contents` verifying auth/CSRF/ownership, trimming, empty/oversized/duplicate/filesystem-path rejections, content preservation, and breadcrumb attributes.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Reuse `folder_update` + Centralized Name Validator:** Reusing `POST /gallery/folder/<pk>/update/` and sharing `validate_folder_name()` between `Folder` and `FolderForm` guarantees consistent security and validation across create and rename flows without duplicating endpoints.


---

## [2026-11-27] - Add "Add Child Folder" Action to Sidebar Three-Dot Menu

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Add an "Add child folder" action to each sidebar folder's three-dot menu opening a focused form for the new folder name with that folder pre-set as its parent, reusing `folder_create`, validating/trimming names and blocking unsafe paths/duplicates/unauthorized parents, and refreshing the affected sidebar branch (and open parent grid) without navigating away.

### 2. Actions Taken (What Was Done)
1. **Menu Item & Modal (`app/templates/gallery/partials/folder_tree_node.html`, `app/templates/gallery/partials/modals.html`, `app/templates/gallery/index.html`, `app/static/css/gallery.css`):**
   - Added `.add-child-folder-btn` (`Add child folder`, `role="menuitem"`) to `.folder-actions-dropdown`.
   - Added `#add-child-folder-modal` showing the target parent folder name, `#child-folder-parent-input`, `#child-folder-name-input`, `#add-child-folder-error`, `CANCEL`, and `CREATE FOLDER`.
   - Added `data-active-folder-id` to `#gallery-scroll-pane` in `index.html`.
2. **Delegated Sidebar Tree Actions & In-Place Branch/Grid Refresh (`app/static/js/gallery.js`, `app/templates/base.html`):**
   - Switched sidebar folder toggle/menu/action listeners to event delegation on `#folders-tree` so dynamically added nodes immediately support expand/collapse and three-dot actions (`Add child folder`, `Rename`, `Delete`).
   - Added `#add-child-folder-form` submission to `POST /gallery/folder/create/` using `validateFolderNameClient()`, inserting the new child node alphabetically into the parent's sidebar branch (upgrading leaf spacers to toggle buttons and expanding the branch), inserting a `.folder-card` into `#child-folders-grid` if the parent folder is open, and showing a success toast without navigating away.
   - Bumped `gallery.css` and `gallery.js` cache-busting query strings in `base.html` to `?v=20261127p`.
3. **Added Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Extended `test_sidebar_folder_three_dot_action_menu_replaces_direct_trash_icon` and added `test_add_child_folder_endpoint_validation_authorization_and_grids`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Reuse `folder_create` + Safe DOM Branch Insertion:** Reusing `POST /gallery/folder/create/` inherits `FolderForm` parent ownership filtering, `validate_folder_name()`, duplicate checks, and `MAX_DEPTH` limits, while building new sidebar/grid DOM nodes with `document.createElement` + `textContent` refreshes the UI in-place without navigation or XSS risk.


---

## [2026-11-27] - Cap Sidebar Folder Indentation at Level 3 & Add Deep-Level CSS Indicator

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Cap sidebar folder-tree visual indentation at nesting level 3 while preserving the real nested hierarchy and expand/collapse controls, and display a CSS-generated leading `>`-style indicator on level 4 and deeper without adding decorative text to accessible folder names or widening the sidebar.

### 2. Actions Taken (What Was Done)
1. **CSS Indentation Cap & Leading Indicator (`app/static/css/gallery.css`, `app/templates/base.html`):**
   - Reset `padding-left`, `margin-left`, and `border-left` on `.folder-tree-children .folder-tree-children .folder-tree-children` so levels 4 and deeper align at the same maximum indentation as level 3.
   - Added a CSS border-drawn `>` chevron `::before` pseudo-element (`content: ""`) on level 4+ `.folder-item-left` nodes (highlighted in `--accent` when active) so screen readers do not announce decorative characters.
   - Bumped `gallery.css` cache-busting query string in `base.html` to `?v=20261127q`.
2. **Added Test (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added `test_deep_sidebar_tree_preserves_hierarchy_and_clean_accessible_names` verifying 5-level nested DOM structure, `aria-expanded="true"` parent toggles, three-dot action buttons, and clean accessible folder names.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Pure CSS Nesting Cap + Empty-Content Chevron:** Capping indentation via nested `.folder-tree-children` selectors preserves the exact DOM tree, expand/collapse behavior, and `240px` sidebar width (keeping `.folder-actions-btn` visible even at `320px` viewports), while a `content: ""` border-drawn chevron remains silent to assistive technologies.


---

## [2026-12-01] - Remove Unnecessary `email` Field via Custom Username-Only `User` Model

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Pointed out the `email` field on `User` in the `README.md` ER diagram, asked whether it is a mandatory Django feature, and requested removing it if not.
  - Note: While `email` is not mandatory in Django, Django's default `auth.User` (`AbstractUser`) defines `email` (`first_name`, `last_name`) on the `auth_user` table even when unused. Removing it cleanly from both the model/database schema and the ER diagram required switching to a custom `User` model (`AbstractBaseUser` + `PermissionsMixin`).

### 2. Actions Taken (What Was Done)
1. **Custom Username-Only User Model & Auth Setting (`app/apps/accounts/models.py`, `app/config/settings/base.py`):**
   - Added `UserManager` (`create_user`, `create_superuser`) and `User(AbstractBaseUser, PermissionsMixin)` with `username`, `password`, `is_staff`, `is_active`, `is_superuser`, `date_joined`, `last_login`, `USERNAME_FIELD = 'username'`, `REQUIRED_FIELDS = []`, and no `email` field.
   - Set `AUTH_USER_MODEL = 'accounts.User'` in `app/config/settings/base.py`.
2. **Forms, Views, Admin & Gallery References (`app/apps/accounts/forms.py`, `app/apps/accounts/views.py`, `app/apps/accounts/admin.py`, `app/apps/gallery/models.py`, `app/apps/gallery/management/commands/seed_demo.py`, `app/apps/gallery/tests/*.py`):**
   - Added `CustomUserCreationForm` (`BaseUserCreationForm`) and `CustomUserChangeForm` (`UserChangeForm`) bound to `accounts.User` and wired `register_view` to `CustomUserCreationForm`.
   - Registered `User` in `accounts/admin.py` with a custom `UserAdmin` omitting `email`, `first_name`, and `last_name`.
   - Replaced direct `django.contrib.auth.models.User` imports in `gallery/models.py` (using `settings.AUTH_USER_MODEL`), `seed_demo.py`, and gallery tests (using `get_user_model()`).
3. **Migrations & Local Database Migration (`app/apps/accounts/migrations/0001_initial.py`, `app/db.sqlite3`):**
   - Updated `accounts/migrations/0001_initial.py` to create `accounts.User` before `UserPreference` (depending on `auth.0012_alter_user_first_name_max_length`) and verified `makemigrations --check --dry-run` reports no pending changes.
   - Migrated local `app/db.sqlite3` from `auth_user` to `accounts_user` while preserving all existing user, preference, profile, folder, tag, and photo records and verifying `PRAGMA foreign_key_check`.
4. **Documentation & Regression Tests (`README.md`, `PLAN.md`, `app/apps/accounts/tests.py`):**
   - Removed `string email` from the `User` entity in the `README.md` ER diagram.
   - Added tests in `app/apps/accounts/tests.py` confirming `User` has no `email` field, registration/login/admin work without email, and `createsuperuser` requires no email.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Custom `AbstractBaseUser` + `PermissionsMixin` vs. Docs-Only Edit:** Simply deleting `email` from `README.md` while leaving `auth.User` in place would leave an unused `email` column in the database and cause the ER diagram to drift from the schema. Defining `accounts.User` without `email` aligns the actual SQLite/PostgreSQL schema, Django forms/admin, and ER diagram while keeping full Django password hashing, permissions, sessions, and `UserCreationForm` behavior intact.


---

## [2026-12-01] - Visual Overhaul: SVG Logo, Favicon & Sage-Green Dark/Light Theme

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Replace the orange/black `SG` brand badge in the navbar (and auth/settings headers) with the provided `.svg` logo (`#243E36` / `#7CA982`) and set it as the browser `<link rel="icon">` favicon.
  - Refactor the entire theme in CSS tokens: `#7CA982` primary accent, `#243E36` secondary/deep accent, `#0A100D` dark mode base with a green-tinted elevated surface scale, and `#D6D5C9` light mode base with a warm-neutral surface scale.
  - Migrate all buttons, active indicators, inputs, lightbox/drawer surfaces, and borders away from leftover orange/gray hex values while maintaining WCAG AA contrast across both Dark and Light modes.

### 2. Actions Taken (What Was Done)
1. **Branding & Favicon (`app/static/img/logo.svg`, `app/templates/base.html`, `app/templates/gallery/partials/header.html`, `app/templates/accounts/*.html`):**
   - Added `app/static/img/logo.svg` and wired `<link rel="icon" type="image/svg+xml" href="{% static 'img/logo.svg' %}?v=20261201a">` in `base.html`.
   - Replaced all `.brand-badge` `SG` elements in `header.html` (navbar and mobile drawer fallback), `settings.html`, `login.html`, `register.html`, and `confirm_delete.html` with `.brand-logo` `<img>` tags rendering `logo.svg`.
   - Bumped `tokens.css` and `gallery.css` cache-busting query strings in `base.html` to `?v=20261201a`.
2. **Theme Tokens & CSS Migration (`app/static/css/tokens.css`, `app/static/css/gallery.css`, templates):**
   - Refactored `tokens.css` with `#0A100D`-derived dark surfaces (`#111A15`, `#15201A`, `#18241E`, `#1D2C24`, `#0E1612`, `#26382F`, `#354D41`), `#D6D5C9`-derived light surfaces (`#C8C7BA`, `#E8E7DD`, `#ECEBE2`, `#F1F0E8`, `#F2F1E9`, `#A6A596`), `#7CA982` solid fill (`--accent-fill`) with `#0A100D` text (`--on-accent`, 7.19:1 contrast), and accessible accent ink/border tokens (`#7CA982` in dark mode, `#243E36` in light mode).
   - Replaced all hardcoded orange/gray hex colors in `gallery.css` (including the Lightbox, loupe, sliders, info drawer, tag chips, and photo card overlays) with the new `#0A100D` / `#7CA982` / `#243E36` palette, defined `--border-light` and `--danger-fill` for WCAG AA danger buttons, and renamed `.btn-solid-amber` / `.btn-outline-amber` to `.btn-solid-accent` / `.btn-outline-accent` across CSS and templates.
3. **Verification (`app/apps/accounts/tests.py`):**
   - Added `test_branding_svg_logo_favicon_and_new_theme_classes` verifying favicon, SVG logo rendering, and removal of old `brand-badge` / `*-amber` classes, and verified WCAG AA contrast ratios via Python luminance checks.
4. **Refined `#0A100D` Dark Mode Neutral-Obsidian Scale (`app/static/css/tokens.css`, `app/static/css/gallery.css`, `app/templates/base.html`):**
   - Adjusted elevated dark surfaces (`#121815`, `#171d1a`, `#1b211e`, `#212724`, `#0d1310`, `#272e2a`, `#37403b`) and neutral off-white/gray text tokens (`#f0f2f1`, `#aeb5b1`, `#868e89`) to add neutral luminance offsets from `#0a100d` instead of amplifying green chroma, keeping `#7ca982` / `#243e36` exclusively as clean accents.
5. **Pure Neutral Gray Surface & Text Scale (`app/static/css/tokens.css`, `app/static/css/gallery.css`, `app/templates/base.html`):**
   - Switched dark and light backgrounds, navbars, sidebars, cards, inputs, borders, and text tokens to pure neutral grays (Dark: `#121212` canvas, `#1b1b1b` surface, `#222222` card, `#262626` elevated, `#2c2c2c` hover, `#303030` border, `#f3f3f3`/`#b3b3b3`/`#969696` text; Light: `#ebebeb` canvas, `#dfdfdf` surface, `#ffffff` card, `#f5f5f5` hover, `#bdbdbd` border, `#121212`/`#383838`/`#525252` text) while keeping `#7ca982` and `#243e36` green accents unchanged and verifying WCAG 2.1 AA contrast (`>= 4.74:1` on all text/surface pairs).
6. **Warm Vanilla Light Mode Surfaces (`app/static/css/tokens.css`, `app/templates/base.html`):**
   - Updated Light Mode whites/light surfaces from stark grays to eye-friendly warm vanilla tones (`#f3efe4` canvas, `#e7e1d2` surface, `#faf7ef` card, `#fbf9f3` elevated, `#f5f1e6` card hover, `#fdfbf6` input, `#c8c0ae` border, `#181614`/`#3c3833`/`#57524a` warm-charcoal text) while keeping Dark Mode pure neutral grays and `#7ca982`/`#243e36` accents intact (`>= 5.47:1` WCAG 2.1 AA contrast across all pairs).

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Separating `--accent-fill` (`#7CA982`) from Light Mode `--accent` (`#243E36`):** While `#0A100D` text on solid `#7CA982` buttons achieves 7.19:1 contrast in both modes, `#7CA982` text/borders directly on `#D6D5C9` or `#C8C7BA` light surfaces only reach ~1.6–1.8:1. Using `#243E36` (the logo's deep green) for light-mode outlined buttons, links, focus rings, and active borders preserves the exact brand palette while exceeding 6.7:1 WCAG AA contrast across all surfaces.


---

## [2026-12-01] - High-Contrast Selected Folder Row & Light Mode Fill Contrast Fix

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Increase contrast on the currently selected sidebar folder background colour (shown in Light Mode screenshot where the faint sage tint barely differed from the sidebar surface).
  - Fix low contrast on Light Mode elements using `#6B9971` (and light sage fill `#7CA982`) against white/light backgrounds.

### 2. Actions Taken (What Was Done)
1. **Replaced Low-Contrast Light Mode Fill Tokens (`app/static/css/tokens.css`):**
   - Updated Light Mode `--accent-fill` from `#7ca982` to `#243e36`, `--accent-fill-hover` from `#6b9971` to `#192d27`, and `--on-accent` from `#0c0c0c` to `#faf7ef` (achieving `>= 8.86:1` against `#e7e1d2`–`#ffffff` surfaces and `>= 10.79:1` text contrast).
   - Added `--on-accent-hover-bg`, `--accent-on-dark` (`#7ca982`), and `--active-row-border` (`#7ca982` in Light Mode, `#243e36` in Dark Mode) in both theme blocks, and updated Light Mode `--accent-tint` to `rgba(36, 62, 54, 0.14)`.
2. **High-Contrast Selected Folder & Sidebar States (`app/static/css/gallery.css`, `app/templates/base.html`):**
   - Updated `.folder-item.active`, `.sidebar-link.active`, and `.move-folder-option-btn.is-selected` to use `background-color: var(--accent-fill)` and `color: var(--on-accent)` with `--active-row-border`, ensuring child toggle/action buttons, count badges, level-4+ `::before` chevrons, and `:focus-visible` outlines remain high-contrast in both Dark and Light modes.
   - Switched dark-overlay photo card badges/buttons (`.photo-card-favourite-badge`, `.photo-card-fav-btn`, `.photo-card-select-btn:hover`) to `--accent-on-dark` so they remain crisp over `rgba(18, 18, 18, ...)` overlays in Light Mode.
   - Bumped `tokens.css` and `gallery.css` cache-busting query strings in `app/templates/base.html` to `?v=20261201e`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Eliminating `#6B9971` / `#7CA982` Fills on Light Surfaces:** On Light Mode `#faf7ef` / `#f3efe4` / `#e7e1d2` surfaces, `#7CA982` (`2.05–2.67:1`) and `#6B9971` (`2.51–3.27:1`) failed WCAG UI/text contrast. Switching Light Mode `--accent-fill` / `--accent-fill-hover` to the brand's deep green `#243E36` / `#192D27` with `#FAF7EF` text achieves AAA contrast while preserving `#7CA982` strictly for Dark Mode fills and dark-overlay icons (`--accent-on-dark`).
- **Clear Selected Folder Distinction:** Replacing the faint `--accent-tint` background on `.folder-item.active` (`1.16:1` vs sidebar) with `--accent-fill` (`8.86:1` in Light Mode, `6.44:1` in Dark Mode) makes the active folder immediately identifiable across both themes.


---

## [2026-12-01] - Theme-Aware Lightbox Viewer & Info Drawer

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Update the Lightbox image viewer and its info drawer so that when Light Mode is enabled, the viewer uses the Light Mode colour scheme instead of remaining stuck in hardcoded dark colors.

### 2. Actions Taken (What Was Done)
1. **Added Lightbox & Status Tint Tokens (`app/static/css/tokens.css`):**
   - Defined `--lightbox-backdrop`, `--lightbox-bar-bg`, `--lightbox-nav-bg`, `--lightbox-nav-hover-bg`, `--lightbox-nav-border`, `--lightbox-slider-track`, `--lightbox-img-shadow`, `--lightbox-loupe-shadow`, `--lightbox-drawer-shadow`, `--danger-tint`, `--danger-border`, and `--success-tint` for both Dark Mode and Light Mode (preserving Dark Mode appearance unchanged while theming Light Mode in `#f3efe4`/`#e7e1d2`/`#faf7ef`/`#243e36`/`#181614`).
2. **Migrated Lightbox & Drawer CSS to Theme Variables (`app/static/css/gallery.css`, `app/templates/base.html`):**
   - Replaced all hardcoded dark-mode hex and rgba values across `.lightbox-modal`, `.lightbox-close-btn`, `.lightbox-nav-btn`, `.lightbox-main-img`, `.loupe-lens`, `.lightbox-bottom-bar`, `.control-label`, `.control-readout`, `.range-slider`, `.lightbox-btn`, `.lightbox-status-msg`, `.lightbox-sub-bar`, `.lightbox-filename`, `.lightbox-action-btn`, `.lightbox-info-drawer`, `.drawer-header`, `.metadata-key`, `.metadata-val`, `.tag-chip`, and `.tag-remove-btn` with CSS custom properties.
   - Bumped `tokens.css` and `gallery.css` cache-busting query strings in `app/templates/base.html` to `?v=20261201f`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Tokenized Theme Parity:** Migrating the Lightbox and its info drawer from hardcoded `#1b1b1b`/`#f3f3f3`/`#7ca982` values to `tokens.css` variables keeps Dark Mode visually identical while ensuring Light Mode automatically inherits warm-vanilla surfaces and deep-green/charcoal WCAG AA contrast across every control, slider, tag chip, and status message.


---

## [2026-12-01] - Scoped Folder & Descendant Search, Materialized Path & Pagination

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Extend search so users can search globally across their library, within a selected folder only, or within a selected folder and all of its descendants.
  - Ensure strict ownership isolation, clear distinction between matching folder names and matching media in results, preservation of pagination and query parameters across result pages, safe handling of empty queries and invalid folder IDs, ORM-only filtering with justified database indexes (no per-folder recursive queries or Python-side filtering), and documented strategy/limits before implementation.

### 2. Actions Taken (What Was Done)
1. **Strategy Documentation & Schema/Index Migration (`PLAN.md`, `app/apps/gallery/models.py`, `app/apps/gallery/migrations/0004_folder_tree_path_folder_folder_owner_tree_path_idx_and_more.py`):**
   - Documented the bounded materialized-path strategy (`Folder.tree_path`, formatted `/<root_id>/.../<self_id>/`, `max_length=255`, `MAX_DEPTH=10`) and index justification in `PLAN.md` before schema edits.
   - Added `Folder.tree_path`, `Folder._build_tree_path()`, `Folder.get_subtree_queryset()`, automatic atomic `Concat`/`Substr` descendant path synchronization in `Folder.save()`, and migration `0004` with `RunPython` backfill for existing folders.
   - Added composite indexes `folder_owner_tree_path_idx` (`owner, tree_path`), `folder_owner_name_idx` (`owner, name`), `photo_owner_folder_created_idx` (`owner, folder, -date_created`), `photo_owner_created_idx` (`owner, -date_created`), and `photo_owner_fav_created_idx` (`owner, is_favourite, -date_created`).
2. **Search & Pagination Service + View (`app/apps/gallery/services/search_service.py`, `app/apps/gallery/views.py`):**
   - Created `search_service.py` implementing `resolve_folder_context()` (raising `Http404` for non-numeric, `<= 0`, overflow, missing, or cross-user folder IDs), `normalize_search_scope()` (`folder`, `descendants`, `all`), `build_scoped_search_querysets()` (owner-scoped ORM queries across folders and photos), `apply_photo_sorting()` (deterministic ID tie-breaker), `paginate_queryset()` (`Paginator`, default 24 per page), and `build_query_string()`.
   - Wired `search_service.py` into `index_view` so global search works from Library root and `ALL MEDIA`, and folder search supports both `scope=folder` and `scope=descendants`.
3. **Search UI, Result Distinction & Pagination Controls (`app/templates/gallery/partials/toolbar.html`, `child_folders.html`, `grid.html`, `empty_state.html`, `pagination.html`, `index.html`, `app/static/js/gallery.js`, `app/static/css/gallery.css`, `app/templates/base.html`):**
   - Converted toolbar search into `#gallery-search-form` with clear link, `#gallery-search-scope` selector (`THIS FOLDER & SUBFOLDERS` / `THIS FOLDER ONLY`) when inside a folder, submit button, and URL-encoded tab links preserving `q` and `scope`.
   - Separated search results into `MATCHING FOLDERS` (`data-result-type="folder"`, parent hint) and `MATCHING MEDIA` (`data-result-type="media"`, folder name tag), added `NO MATCHING RESULTS` empty state, and added `pagination.html` preserving search/scope/filter/sort parameters across pages.
4. **Tests (`app/apps/gallery/tests/test_search_scope.py`):**
   - Added 9 tests covering global search, current-folder-only (`scope=folder`), nested descendants (`scope=descendants`), folder vs media distinction, sibling/parent exclusion and `/id/` prefix boundaries, cross-user exclusion, empty folder & whitespace queries, invalid/overflow folder IDs, pagination & query preservation, `MAX_DEPTH=10` hierarchy with constant query count (`assertNumQueries(12)`), and subtree reparenting path sync.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Materialized Path (`tree_path`) Over Per-Folder Queries or Raw Recursive CTEs:** Django's ORM cannot express arbitrary-depth adjacency-list traversal portably across SQLite and PostgreSQL without raw SQL or depth-by-depth/per-node queries. Storing `/<id>/.../` paths capped by `MAX_DEPTH=10` allows single-query prefix lookups (`tree_path__startswith`) in pure ORM, avoids `/1/` vs `/10/` prefix collisions via trailing slashes, and maintains strict `owner=user` isolation.


---

## [2026-12-01] - Harden Folder Hierarchy Loop Prevention & Normalized Sibling Naming

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Inspect project structure, models/relationships, upload storage flow, folder photo counts, and view synchronicity first.
  - Ensure the folder hierarchy can never contain loops (no self-parenting, no moving beneath descendants, transactional parent updates, defensive cycle & max-depth bounds on traversals, database FK identity rather than name).
  - Normalize sibling folder names within the same parent (trimming leading/trailing whitespace, collapsing irrelevant internal whitespace, documenting case-insensitive comparison, enforcing DB-level uniqueness without bloating the schema via KISS).

### 2. Actions Taken (What Was Done)
1. **Hardened Folder Model & Functional DB Constraints (`app/apps/gallery/models.py`, `app/apps/gallery/migrations/0005_remove_folder_unique_root_folder_name_per_owner_and_more.py`):**
   - Added `normalize_folder_name()` (`' '.join((raw_name or '').split())`) used by `validate_folder_name()` and `Folder.save()` so leading/trailing and consecutive internal whitespace are collapsed consistently.
   - Upgraded `unique_root_folder_name_per_owner` and `unique_child_folder_name_per_parent` to functional `Lower('name')` partial `UniqueConstraint`s without adding extra database columns.
   - Moved `validate_hierarchy()` inside `with transaction.atomic():` in `Folder.save()`, added unsaved-parent rejection, added `Folder.move_to(new_parent)`, and added an explicit `MAX_DEPTH + 2` loop bound in `get_subtree_folder_ids()`'s BFS fallback alongside `visited`.
2. **Form, View & Client Normalization (`app/apps/gallery/forms.py`, `app/apps/gallery/views.py`, `app/static/js/gallery.js`, `app/templates/base.html`):**
   - Added explicit descendant subtree check in `FolderForm.clean_parent()`.
   - Wrapped `folder_create` and `folder_update` saves in `transaction.atomic()` with clean `ValidationError`/`IntegrityError` 400 error responses.
   - Updated `validateFolderNameClient()` in `gallery.js` to collapse whitespace runs and bumped `gallery.js` cache-busting param to `?v=20261201i`.
3. **Tests (`app/apps/gallery/tests/test_folder_hierarchy.py`):**
   - Added tests for DB-level case-insensitive & whitespace-normalized sibling uniqueness, parent/child shared display names with distinct DB IDs, atomic `move_to()` rollback on cycle/unsaved-parent/sibling-collision, defensive traversal termination on injected SQL cycles, and `folder_update` descendant-move/collision rejection.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Functional `Lower('name')` `UniqueConstraint` (KISS):** Enforces case-insensitive sibling uniqueness directly in SQLite and PostgreSQL without adding redundant `normalized_name` columns or bloating the table.
- **Transactional Validation:** Moving `validate_hierarchy()` inside `Folder.save()`'s `transaction.atomic()` block and wrapping view mutations prevents concurrent requests from interleaving checks and creating parent-child cycles.


---

## [2026-12-01] - Recursive Folder Photo Counts in Grid & Tree Views

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Fix folder photo counts in the grid view (and folder tree/cards) so each folder displays the total count of photos stored directly in it plus all nested descendant folders (counting each photo once, empty folders showing `0`).
  - Avoid per-folder N+1 queries, avoid loading `Photo` objects when only counts are needed, protect traversal against corrupted cyclic data, preserve user authorization boundaries, document performance trade-offs, and ensure counts stay accurate across uploads, failed/retried uploads, deletes, moves, folder moves/deletes, and bulk operations.

### 2. Actions Taken (What Was Done)
1. **Bottom-Up Recursive Count Aggregation (`app/apps/gallery/services/folder_tree.py`):**
   - Added `_compute_recursive_counts()` performing iterative post-order traversal with `active_path`, `seen_children`, and `MAX_FOLDER_DEPTH` cycle/depth guards so each folder and photo is counted at most once.
   - Updated `build_folder_tree()` to aggregate recursive counts from the single `Count('photos')` folder query (`0` extra queries when non-truncated) and expose `recursive_counts` and `folders_flat`.
   - Added `attach_recursive_photo_counts(user, target_folders)` for truncated trees (`> 500` folders) or independent folder sets, executing 2 owner-scoped SQL aggregate queries (`values_list('id', 'parent_id')` and `Photo.objects...values('folder_id').annotate(c=Count('id'))`) without loading `Photo` models.
2. **View Wiring (`app/apps/gallery/views.py`):**
   - Updated `index_view` to reuse `tree_data['recursive_counts']` for `folders` and search `child_folders` (falling back to `attach_recursive_photo_counts()` when truncated), eliminating redundant queries while showing recursive counts on all folder cards.
3. **Documentation & Tests (`PLAN.md`, `app/apps/gallery/tests/test_recursive_counts.py`):**
   - Documented the dynamic aggregation trade-off vs maintained counters in `PLAN.md` and `folder_tree.py`.
   - Added comprehensive tests covering nested `main1 -> child1 -> child2` totals (`10` and `14`), empty folders (`0`), `MAX_DEPTH=10` hierarchies, truncated trees, constant query counts, corrupted SQL cycles, cross-user isolation, and updates after uploads, failed/retried uploads, single/bulk photo moves, single/bulk photo deletes, folder creation/deletion, and moving a folder subtree.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Dynamic Single-Pass Aggregation Over Maintained Counters:** Computing recursive counts from SQL `Count` aggregates avoids adding extra schema columns and eliminates stale count drift on failed uploads, retries, or bulk/folder moves, while keeping total query count constant (`O(1)` queries regardless of folder count or hierarchy depth).


---

## [2026-12-01] - Replace `GO` Text Button with Left-Side Search Icon Submit Button

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Replace the `GO` search submit button with a search icon button positioned directly on the left side of the search input field.

### 2. Actions Taken (What Was Done)
1. **Toolbar Markup (`app/templates/gallery/partials/toolbar.html`):**
   - Moved `#gallery-search-submit-btn` (`type="submit"`, `aria-label="Search"`) to the left side of `#gallery-search-input` inside `.search-wrapper`, rendering the magnifying-glass SVG icon instead of `GO` and removing the redundant static `.search-icon`.
2. **Styling & Cache Busting (`app/static/css/gallery.css`, `app/templates/base.html`):**
   - Styled `.search-submit-btn` as a compact icon button (`30x30px` desktop, `36px` mobile min-height) with hover/focus states, adjusted `.search-input` padding/width (`195px`, `235px` on focus) so the placeholder fits cleanly, and bumped `gallery.css` query string to `?v=20261201j`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Clean Studio Layout + Multimodal Accessibility:** Placing the magnifying-glass `<button type="submit">` directly on the left of the search field avoids duplicating icons or cluttering the right side with `GO`, while keeping mouse, touch, and keyboard search submission intact.


---

## [2026-12-01] - Django Internationalization & Localization (English, Finnish, Swedish)

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Add built-in Django i18n/l10n supporting English (`en`), Finnish (`fi`), and Swedish (`sv`), structured so additional languages can be added easily.
  - Configure `LocaleMiddleware`, Django's built-in language selection view (`set_language`), `gettext`/`gettext_lazy`/`ngettext` in Python, `{% trans %}`/`{% blocktrans %}` (with pluralization for photo counts like `"1 photo"` vs `"10 photos"`) in templates, and translatable JS messages without a JS framework.
  - Provide an accessible language selector (globe icon + visible label, showing current language, keyboard accessible, mobile-friendly, flag-free, safe `next` return URL without open redirects) in the main navbar, sign-in view, and registration view, while keeping user-defined DB strings untranslated.

### 2. Actions Taken (What Was Done)
1. **Settings & URL Routing (`app/config/settings/base.py`, `app/config/urls.py`):**
   - Set `LANGUAGE_CODE = 'en'`, `LANGUAGES = [('en', _('English')), ('fi', _('Finnish')), ('sv', _('Swedish'))]`, `LOCALE_PATHS = [BASE_DIR / 'locale']`, inserted `LocaleMiddleware` after `SessionMiddleware` and before `CommonMiddleware`, and added `django.template.context_processors.i18n`.
   - Mounted `/i18n/` (`django.conf.urls.i18n`) and `/jsi18n/` (`JavaScriptCatalog`) in `app/config/urls.py`.
2. **Accessible Language Selector (`app/templates/partials/language_selector.html`, `app/static/css/gallery.css`):**
   - Created a reusable CSRF-protected POST selector with a globe SVG icon, visible `Language` label, native `<select>` displaying local language names + codes (`English (EN)`, `Suomi (FI)`, `Svenska (SV)`), `<noscript>` fallback submit button, focus-visible styling, and `next={{ request.get_full_path }}`.
   - Integrated into desktop header and mobile burger drawer (`header.html`), login (`accounts/login.html`), registration (`accounts/register.html`), account settings (`accounts/settings.html`), and account delete confirmation (`accounts/confirm_delete.html`).
3. **Python, Templates & Vanilla JS Marking:**
   - Updated `accounts/{models,forms,views}.py`, `gallery/{models,forms,views}.py`, and `gallery/services/{image_processor,search_service}.py` to use `gettext`/`gettext_lazy`/`ngettext` (using Django error codes in `_folder_form_error_message()` so folder error routing stays language-independent).
   - Updated `base.html` (`<html lang="{{ LANGUAGE_CODE }}">`, `javascript-catalog` `<script>`), `accounts/*.html`, and `gallery/**/*.html` to use `{% trans %}` and `{% blocktrans count ... %}` (translating `"1 photo"` / `"%(counter)s photos"` across sidebar footer, subfolder cards, and toolbar while keeping user-defined folder/photo/tag/username data untouched).
   - Updated `app/static/js/gallery.js` and `app/static/js/viewer.js` to use `window.gettext`, `window.ngettext`, and `window.interpolate` with safe fallbacks for navigation, folder CRUD, upload progress/errors, bulk actions, and lightbox labels.
4. **Locale Message Files, Pure-Python Compiler & Tests (`app/locale/`, `app/compile_locales.py`, `app/apps/gallery/tests/test_i18n.py`):**
   - Authored complete Finnish (`fi`) and Swedish (`sv`) catalogs (`django.po` and `djangojs.po`) including `Plural-Forms: nplurals=2; plural=(n != 1);` and compiled them to `.mo` via `app/compile_locales.py`.
   - Added automated tests in `app/apps/gallery/tests/test_i18n.py` verifying configuration, selector accessibility on navbar/login/register, CSRF & open-redirect protection on `/i18n/setlang/`, query preservation, `fi`/`sv` UI & validation translations, singular/plural photo counts, `/jsi18n/` catalog output, and untranslated user data preservation.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Built-In Django Stack & Zero Extra Dependencies:** `LocaleMiddleware` + `set_language` + `JavaScriptCatalog` keep authentication, CSRF, and open-redirect hardening (`url_has_allowed_host_and_scheme`) handled by Django core without third-party JS or translation frameworks, while `LOCALE_PATHS` and `app/compile_locales.py` allow future languages to be added cleanly on any OS.


---

## [2026-12-04] - Mobile Folder Filtering Interface (Bottom Toggle & Top-Entry Drawer)

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - On mobile-sized screens (`<= 768px`), remove the filtering controls (`ALL`/`FAVOURITES`, sort menu), search input, search-radius (`scope`) selector, selection controls/actions, and related folder-listing controls from above the folder-content list while keeping desktop and larger tablet layouts unchanged.
  - Replace them with one persistent bottom-anchored button that stays visible during scroll, respects mobile safe-area insets, and clearly communicates open/closed state (`aria-expanded`, background color change, icon swap/rotation).
  - Pressing the button opens a vertically scrollable top-entry drawer within the visible viewport (never extending off the left edge) containing every removed control, preserving control state across open/close, supporting close via button re-press, dedicated close button, backdrop tap, and `Escape`, and moving focus logically on open and close.
  - Strictly use Python/Django, Vanilla JS, HTML, and CSS with no third-party UI or JS/CSS frameworks.

### 2. Actions Taken (What Was Done)
1. **Templates & Markup (`app/templates/base.html`, `app/templates/gallery/index.html`, `app/templates/gallery/partials/toolbar.html`, `app/templates/gallery/partials/mobile_filter_drawer.html`):**
   - Added `viewport-fit=cover` to `<meta name="viewport">` in `base.html` so `env(safe-area-inset-*)` insets work on mobile browsers, and bumped static cache-busting query params (`?v=20261204a`) for `gallery.css` and `gallery.js`.
   - Added stable IDs (`#toolbar-primary`, `#toolbar-controls`, `#toolbar-secondary`) and a mobile-only inline label/chevron inside `#sort-menu-btn` (hidden on desktop) with `aria-expanded` / `aria-controls`.
   - Created `mobile_filter_drawer.html` partial (included at root level in `gallery/index.html`) containing `#mobile-filter-backdrop`, top-entry `#mobile-filter-drawer` (`#mobile-filter-close-btn`, `#mobile-filter-drawer-body`), and persistent bottom `#mobile-filter-toggle-btn` (`aria-expanded`, `aria-controls`, swappable open/close icons, rotating chevron, and `#mobile-filter-active-badge`).
2. **Responsive Styles (`app/static/css/gallery.css`):**
   - Kept `.mobile-filter-backdrop`, `.mobile-filter-drawer`, `.mobile-filter-toggle-btn`, and `.mobile-only-inline` hidden on desktop (`>= 769px`) with zero changes to desktop layout.
   - Inside `@media (max-width: 768px)`:
     - Hid `.toolbar-primary > .toolbar-controls` and `.main-content > .toolbar-secondary` above `.gallery-scroll-pane`, and added safe-area-aware bottom padding to `.gallery-scroll-pane` and `.toast-container`.
     - Styled `.mobile-filter-toggle-btn` as a `position: fixed` bottom pill anchored with `env(safe-area-inset-bottom, 0px)` (`z-index: 410`, above the drawer `z-index: 400` and below modals `z-index: 500` / lightbox `1000`), with distinct closed vs open (`[aria-expanded="true"]` / `.is-open`) background/border/text colors, icon swap, and `180deg` chevron rotation.
     - Styled `.mobile-filter-drawer` (`top: 0; left: 0; right: 0; width: 100%; max-width: 100vw; transform: translateY(-105%); visibility: hidden;`) sliding down to `translateY(0)` when `.open`, capped at `calc(100dvh - 76px - env(safe-area-inset-bottom, 0px))` with vertically scrollable `.mobile-filter-drawer-body` (`overflow-y: auto`), full-width mobile controls (`>= 44px` tap targets, `16px` inputs), and in-flow `.sort-dropdown` (`position: static; width: 100%`) so no menu ever overflows off the left edge.
3. **Vanilla JS Drawer & State Management (`app/static/js/gallery.js`):**
   - Implemented `initMobileFilterDrawer()` using `window.matchMedia('(max-width: 768px)')` to reparent `#toolbar-controls` and `#toolbar-secondary` into `#mobile-filter-drawer-body` on mobile and back to their desktop parents on `> 768px` resize.
   - Wired open/close state transitions, active filter/selection badge updates (`sg:selection-changed`, `sg:photos-changed`, search input), mutual exclusion with mobile sidebar and burger menu, `Escape` key handling (preserving active photo selection mode when closing the filter drawer), backdrop click, dedicated close button, and logical focus movement (`#mobile-filter-close-btn` on open to avoid triggering the mobile keyboard prematurely; restoring focus to `#mobile-filter-toggle-btn` on close).
   - Updated `initSortDropdown()` (`aria-expanded` sync) and `initPhotoSelection()` (focus transfer when `#photo-select-mode-btn` hides and `Escape` deferral while `#mobile-filter-drawer` is open).
4. **Internationalization & Tests (`app/locale/{fi,sv}/LC_MESSAGES/*.po/.mo`, `app/apps/gallery/tests/test_mobile_filter_drawer.py`):**
   - Added Finnish and Swedish translations for all new template and JS strings and compiled `.mo` catalogs with `app/compile_locales.py`.
   - Added Django tests in `test_mobile_filter_drawer.py` verifying markup, ARIA attributes, CSS safe-area/mobile rules, desktop control preservation, and EN/FI/SV localization, alongside Vanilla JS DOM behavioral checks.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Single-Source DOM Reparenting Over Duplicated Controls:** Moving the existing `#toolbar-controls` and `#toolbar-secondary` elements between desktop slots and `#mobile-filter-drawer-body` guarantees unique HTML IDs, preserves all event listeners and live unsaved state (search query, scope, sort dropdown, selection mode & selected items) across drawer open/close and viewport resizing, and prevents desktop regressions.
- **Root-Level Fixed Positioning & Layering (`z-index: 390–410`):** Placing the drawer and bottom toggle button outside `.app-container` avoids stacking-context/overflow trapping while keeping the toggle button above the drawer (`410 > 400`) so it remains reachable to close it, yet below modals (`500`), lightbox (`1000`), and burger drawer (`1005`).
- **Focus on Drawer Close Control on Open:** Moving focus to `#mobile-filter-close-btn` rather than `#gallery-search-input` places keyboard/screen-reader users at the top of the drawer without forcing mobile soft keyboards open when they only want to switch tabs, sort, or toggle selection mode.


---

## [2026-12-04] - Mobile Compact Selection-Mode Drawer & Unblocked Photo Scrolling

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - When `SELECT` is pressed inside the mobile filter drawer, users should not have to close the drawer to tap and select photos.
  - Hide everything outside the selection controls area (drawer header, search/scope/sort, `ALL`/`FAVOURITES` tabs) so only selection count, `SELECT ALL`, `CLEAR ALL`, `MOVE SELECTED`, `DELETE SELECTED`, `CANCEL`, and photo count remain visible.
  - Remove the backdrop blur/darkening below the drawer while selection mode is active so photos are clearly visible and tappable, and ensure top-most photos can be scrolled clear of the drawer and tapped.
  - When `CANCEL` is pressed, return the drawer to its normal full state.

### 2. Actions Taken (What Was Done)
1. **CSS Compact Selection Drawer & Unblocked Backdrop ([app/static/css/gallery.css](file:///C:/Users/Santt/Desktop/joo/jooojooo/kuvatuholaiset_django_project/app/static/css/gallery.css)):**
   - Added `.mobile-filter-backdrop.show.is-selecting { display: none; pointer-events: none; }` so the photo grid is unblurred, undimmed, and directly interactive while the drawer is open in selection mode.
   - Added `.mobile-filter-drawer.is-selecting` rules hiding `.mobile-filter-drawer-header`, `.toolbar-controls`, and `.gallery-tabs-container` and tightening `.mobile-filter-drawer-body` padding so only `.toolbar-secondary-right` selection controls remain visible.
   - Added `white-space: nowrap` to `.mobile-filter-toggle-btn` / `.mobile-filter-btn-label` to prevent `CLOSE FILTERS` from wrapping to two lines.
2. **Dynamic Top Scroll Clearance & State Sync ([app/static/js/gallery.js](file:///C:/Users/Santt/Desktop/joo/jooojooo/kuvatuholaiset_django_project/app/static/js/gallery.js), [app/templates/base.html](file:///C:/Users/Santt/Desktop/joo/jooojooo/kuvatuholaiset_django_project/app/templates/base.html)):**
   - Added `updateSelectModeState()` and `updateSelectScrollClearance()` inside `initMobileFilterDrawer()` (driven by `sg:selection-changed`, `sg:photos-changed`, `ResizeObserver`, and drawer open/close) to toggle `.is-selecting` on the drawer/backdrop and apply dynamic `paddingTop` on `#gallery-scroll-pane` matching `drawer.offsetHeight - scrollPane.getBoundingClientRect().top`, keeping top-most photos uncovered and tappable.
   - Reset `scrollPane.style.paddingTop` and `.is-selecting` immediately when `CANCEL` exits selection mode, when the drawer closes, or when resizing to desktop; updated focus selection when reopening the drawer while selection mode is active; bumped cache-busting query params to `?v=20261204b`.
3. **Tests ([app/apps/gallery/tests/test_mobile_filter_drawer.py](file:///C:/Users/Santt/Desktop/joo/jooojooo/kuvatuholaiset_django_project/app/apps/gallery/tests/test_mobile_filter_drawer.py)):**
   - Extended CSS assertions and Pure-Node behavioral verification for compact selection mode, backdrop removal, dynamic top scroll clearance, and `CANCEL` restoration.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Transform-Independent Height Measurement (`drawer.offsetHeight`):** Measuring `drawer.offsetHeight` instead of `getBoundingClientRect().bottom` prevents stale `0` overlap calculations during the `translateY` opening animation, while `ResizeObserver` adapts clearance automatically as `MOVE SELECTED` / `DELETE SELECTED` buttons appear or wrap.

---

## [2026-12-04] - Additive Multi-Term Search Filters

### 1. User Directive & Intent Reflection
- **What the user asked:** Add an explicit button that turns the current search text into a filter, allow multiple simultaneous text/tag keyword filters with “includes all” or “includes one” matching, and let users remove filters individually or clear them all.

### 2. Actions Taken (What Was Done)
1. **Search Interaction ([app/static/js/gallery.js](./app/static/js/gallery.js)):** Connected the Add control to append the entered term to the repeated `f` URL parameters, clear the standalone query, avoid case-insensitive duplicates, preserve folder search scope, and reset pagination. Connected the match selector to apply the selected mode and made scope changes work when only additive filters are active.
2. **Responsive UI ([app/static/css/gallery.css](./app/static/css/gallery.css)):** Added styling for the Add button, all/one selector, removable filter chips, and clear-all link, including mobile drawer layouts and accessible touch-sized controls.
3. **Localization & Regression Coverage ([app/locale/fi/LC_MESSAGES/django.po](./app/locale/fi/LC_MESSAGES/django.po), [app/locale/sv/LC_MESSAGES/django.po](./app/locale/sv/LC_MESSAGES/django.po), [app/apps/gallery/tests/test_sorting_filtering.py](./app/apps/gallery/tests/test_sorting_filtering.py), [app/apps/gallery/tests/test_mobile_filter_drawer.py](./app/apps/gallery/tests/test_mobile_filter_drawer.py)):** Added Finnish and Swedish labels and tests for AND/OR results, per-filter removal, clear-all state, rendered controls, and translated options.
4. **Plan & Validation:** Recorded Phase 12 in `PLAN.md`; compiled locale catalogs; ran 23 focused gallery search, mobile-filter, and localization tests and all 121 tests via `python app/manage.py test accounts gallery.tests`, along with `python app/manage.py check` and `node --check app/static/js/gallery.js`. (The bare `python app/manage.py test` command discovers no tests because the test modules are nested under app packages.)

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **URL-backed filter state:** Repeated query parameters keep active terms shareable and allow the server-rendered chips to remove one term without losing other filters, folder scope, or sorting.
- **No duplicate matching logic:** The UI uses the existing owner-scoped query implementation for the all/one semantics, avoiding client-side filtering that would conflict with pagination or expose photos outside the current user's scope.
- **Responsive accessible controls:** The Add button and filter chips remain visible and tappable in the mobile drawer, while all user-provided terms continue through Django's normal escaped template rendering.

---

## [2026-12-04] - Remove Gallery Admin Exposure & Enforce Staff Media Ownership

### 1. User Directive & Intent Reflection
- **What the user asked:** Remove Gallery data from Django admin, make sure related admin relationships do not expose it, and verify that normal views, media URLs, and downloads prevent cross-client access by object ID or URL.

### 2. Actions Taken (What Was Done)
1. **Django Admin ([app/apps/gallery/admin.py](./app/apps/gallery/admin.py)):** Removed admin registrations for `Photo`, `Folder`, and `Tag` and their related list/search/filter/raw-ID admin configuration. Models, database tables, public gallery features, and authorized application views remain unchanged.
2. **Protected Media ([app/apps/gallery/services/storage_service.py](./app/apps/gallery/services/storage_service.py), [app/apps/gallery/views.py](./app/apps/gallery/views.py)):** Removed `is_staff` bypasses from the per-user path partition check and final database ownership check. Protected media now requires the requesting user to own the path and its Photo or UserProfile record.
3. **Regression Tests ([app/apps/gallery/tests/test_auth_isolation.py](./app/apps/gallery/tests/test_auth_isolation.py)):** Added checks for staff cross-owner media denial, inaccessible Photo/Folder/Tag admin URLs, and cross-owner downloads. Existing detail-view ownership test remains in place.
4. **Plan & Validation:** Recorded Phase 13 in `PLAN.md`; `python app/manage.py check` passed, 14 targeted isolation tests passed, and all 124 account/gallery tests passed.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **No admin data exposure:** Omitting registration removes Gallery model changelist, detail, and edit routes from Django admin without changing the model or application-level functionality.
- **Staff are not tenant owners:** Staff status is not a grant to client media. Applying the same partition and database ownership checks to staff closes the cross-tenant access path while preserving authenticated access to each user's own media.
- **Defense in depth:** File-path partition validation rejects cross-user media before filesystem access, and the owner-scoped database check ensures only a matching Photo or UserProfile record can authorize serving a file.

---

## [2026-12-04] - Clean Up Loupe & Image Viewer Lifecycle

### 1. User Directive & Intent Reflection
- **What the user asked:** Ensure the loupe/full-resolution viewer is dismissed when its image or application context changes, closes with the preview, does not overlap unrelated overlays, cleans up listeners and temporary state, restores focus/scroll, and remains safe across repeated open/close cycles.

### 2. Actions Taken (What Was Done)
1. **Explicit Loupe Lifecycle ([app/static/js/viewer.js](./app/static/js/viewer.js)):** Added `openLoupe()`/`closeLoupe()` state and listener management, attached mouse/touch tracking only while active, cleaned lens position/background styles and viewport class, and closed the loupe on image navigation, zoom/rotation, drawer opening, viewer close, and app visibility changes.
2. **Viewer & Application Lifecycle ([app/static/js/viewer.js](./app/static/js/viewer.js)):** Dismissed the viewer on outside interactions, external overlays, photo-list changes, history navigation, and page hiding. Closing now revokes the full-resolution object URL, clears the image, restores the prior body overflow and scroll position, and returns focus to the opening photo unless an external interaction is taking over.
3. **Overlay Layers & Markup ([app/static/css/gallery.css](./app/static/css/gallery.css), [app/templates/gallery/partials/lightbox.html](./app/templates/gallery/partials/lightbox.html), [app/templates/base.html](./app/templates/base.html)):** Added an explicit active-lens class, decorative hidden accessibility state, stable drawer/viewer/navigation/dialog/toast stacking tiers, and updated the viewer script cache version.
4. **Regression Coverage ([app/apps/gallery/tests/test_mobile_filter_drawer.py](./app/apps/gallery/tests/test_mobile_filter_drawer.py)):** Asserted initial loupe-hidden markup, active lens styles, and overlay z-index tiers.
5. **Plan & Validation:** Recorded Phase 14 in `PLAN.md`; 21 viewer/mobile tests passed, `python app/manage.py check` and `node --check app/static/js/viewer.js` passed, and a Node lifecycle harness verified navigation cleanup, repeat open/close, outside-click dismissal, focus restoration, and scroll restoration.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Bounded listener lifetime:** Persistent image-viewer controls remain initialized once, while loupe-specific pointer/touch listeners are attached only for active magnification and removed idempotently. This prevents stale lens handlers and duplicate subscriptions.
- **Application-state dismissal:** Capturing outside interactions plus observing app overlay class changes closes stale viewer state before unrelated content is exposed, while internal viewer actions remain usable.
- **Focus and scroll preservation:** The viewer records the opening element, body overflow, and scroll coordinates, then restores them on a normal close; external overlay/navigation transitions retain the new interaction's focus instead.

---

## [2026-12-04] - Make Mobile Overlay Controls Scrollable on Short Viewports

### 1. User Directive & Intent Reflection
- **What the user asked:** Prevent mobile landscape and other short-height layouts from clipping controls behind fixed overlays; keep content vertically scrollable by touch, safe-area-aware, and free of unwanted horizontal scrolling, without targeting particular devices.

### 2. Actions Taken (What Was Done)
1. **Mobile Navigation ([app/static/css/gallery.css](./app/static/css/gallery.css)):** Made the menu drawer viewport-bounded and touch-scrollable, contained horizontal overflow, padded all safe-area edges, and prevented its control groups from shrinking out of reach. Added the safe-area bottom inset to the mobile sidebar.
2. **Dialogs ([app/static/css/gallery.css](./app/static/css/gallery.css)):** Added safe-area padding and vertical touch scrolling to the modal backdrop and cards, with `vh` fallback and `dvh`-based card height limits so modal actions remain reachable.
3. **Image Viewer ([app/static/css/gallery.css](./app/static/css/gallery.css)):** Made the bottom control bar height-aware and vertically scrollable; added safe-area padding, touch scrolling, and horizontal overflow containment to it and the image-info drawer.
4. **Regression Coverage & Cache ([app/apps/gallery/tests/test_mobile_filter_drawer.py](./app/apps/gallery/tests/test_mobile_filter_drawer.py), [app/templates/base.html](./app/templates/base.html)):** Added CSS contract checks for overlay scroll behavior, viewport sizing, safe-area insets, and overflow containment; bumped the gallery stylesheet cache version.
5. **Plan & Validation:** Recorded Phase 16 in `PLAN.md`; all five mobile/viewer tests and Django's system check passed.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Viewport-driven behavior:** Use the available dynamic viewport height and scroll overflow rather than orientation or device-specific breakpoints. This also handles short portrait windows and browser chrome changes.
- **Reachable controls:** Scroll the containing surface rather than hiding or shrinking actions; use touch momentum and safe-area padding to keep content reachable around device insets.
- **Horizontal containment:** Each overlay scrolls vertically while clipping horizontal overflow, preserving the existing page width and responsive behavior.

---

## [2026-12-04] - Improve Image Viewer Close Button Visibility

### 1. User Directive & Intent Reflection
- **What the user asked:** Keep the image-viewer close button visible over both bright and dark photos, provide a touch target of at least 44×44 CSS pixels, an accessible label, clear keyboard focus, and styling consistent with the navigation controls.

### 2. Actions Taken (What Was Done)
1. **Close Control Styling ([app/static/css/gallery.css](./app/static/css/gallery.css), [app/templates/base.html](./app/templates/base.html)):** Matched the close button's translucent background, border, hover state, and 48×48px size to the previous/next controls. Added a dual-tone focus treatment using the theme text and navigation-background tokens, and bumped the stylesheet cache version.
2. **Accessible Label & Localization ([app/templates/gallery/partials/lightbox.html](./app/templates/gallery/partials/lightbox.html), [app/locale/fi/LC_MESSAGES/django.po](./app/locale/fi/LC_MESSAGES/django.po), [app/locale/sv/LC_MESSAGES/django.po](./app/locale/sv/LC_MESSAGES/django.po)):** Set the accessible name to “Close image viewer” and added Finnish and Swedish translations.
3. **Regression Coverage ([app/apps/gallery/tests/test_mobile_filter_drawer.py](./app/apps/gallery/tests/test_mobile_filter_drawer.py)):** Added a test for the rendered accessible name, contrasting surface tokens, 48px target, and focus ring.
4. **Plan & Validation:** Recorded Phase 15 in `PLAN.md`; all four mobile/viewer tests and Django's system check passed, and computed worst-case text contrast against both bright/dark image extremes at 7.62:1 or higher. `compilemessages` could not run because GNU `msgfmt` is not installed; translation source catalogs were updated.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Reliable image contrast:** The existing dark/light navigation tokens provide a semi-opaque surface, border, and appropriately contrasting foreground without relying on blend-mode rendering differences.
- **Accessible interaction:** A 48px control exceeds the requested touch-target minimum; its translated accessible name communicates the action, while the contrasting focus treatment remains visible over either image tone.


---

## [2026-12-04] - Migrate Django Media Storage from Local Filesystem to Azure Blob Storage

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Perform a complete impact analysis of all media storage, `MEDIA_ROOT`, `MEDIA_URL`, `os.path`, `pathlib`, file opening/directory creation, templates, JavaScript, forms, signals, management commands, and image processing before making changes.
  - Replace local filesystem media storage with Azure Blob Storage (`django-storages` and `azure-storage-blob`) so production has zero local disk dependency for user-uploaded files.
  - Preserve existing directory hierarchy (`users/<user_id>/<subfolder>/YYYY/MM/<uuid><ext>`), URL behavior, image/RAW/GIF processing, and template/JS functionality with minimal, surgical changes.
  - Use placeholder settings and environment variables (`os.getenv(...)`) only—never hardcode credentials—with clear Azure Portal instructions and Azure Key Vault / Managed Identity readiness.
  - Update `requirements.txt` and explain why each dependency is required.

### 2. Actions Taken (What Was Done)
1. **Dependencies & Environment Template ([requirements.txt](./requirements.txt), [requirements/production.txt](./requirements/production.txt), [.env.example](./.env.example)):**
   - Added `django-storages>=1.14.0` and `azure-storage-blob>=12.19.0` to `requirements.txt` and `azure-storage-blob>=12.19.0` alongside `django-storages[azure]>=1.14.0` in `requirements/production.txt`.
   - Updated `.env.example` with non-secret placeholder variables (`AZURE_STORAGE_ACCOUNT_NAME`, `AZURE_STORAGE_CONTAINER`, `AZURE_STORAGE_BLOB_ENDPOINT`, `AZURE_CUSTOM_DOMAIN`, `AZURE_STORAGE_ACCOUNT_KEY`, `AZURE_STORAGE_CONNECTION_STRING`, `AZURE_URL_EXPIRATION_SECS`, `USE_AZURE_STORAGE`) and Azure Key Vault secret-name mappings.
2. **Storage Configuration ([app/config/settings/base.py](./app/config/settings/base.py), [app/config/settings/development.py](./app/config/settings/development.py), [app/config/settings/production.py](./app/config/settings/production.py)):**
   - Moved local `MEDIA_ROOT = BASE_DIR / 'media'` out of `base.py` (setting `MEDIA_ROOT = None` in `base.py` and `production.py`), keeping local `FileSystemStorage` in `development.py` when `USE_AZURE_STORAGE` is false and enabling `storages.backends.azure_storage.AzureStorage` when `USE_AZURE_STORAGE=True`.
   - Configured Django 5.x `STORAGES["default"]` to `storages.backends.azure_storage.AzureStorage` in `production.py` with documented placeholders (`REPLACE_WITH_STORAGE_ACCOUNT_NAME`, `REPLACE_WITH_CONTAINER_NAME`, `REPLACE_WITH_BLOB_ENDPOINT`), `os.getenv(...)` lookups, `AZURE_SSL = True`, `AZURE_OVERWRITE_FILES = False`, `AZURE_URL_EXPIRATION_SECS = 3600`, and documentation for Azure Portal values, Managed Identity (`DefaultAzureCredential`), and Key Vault secret names.
3. **Eliminated Local Filesystem Media Dependencies:**
   - **[app/apps/gallery/services/storage_service.py](./app/apps/gallery/services/storage_service.py):** Removed `settings.MEDIA_ROOT`, `os.path.realpath`, `os.path.commonpath`, and `os.path.isfile` from `validate_user_media_access`; now validates path safety, enforces $O(1)$ `users/<user_id>/` partition isolation, and checks existence via `default_storage.exists(normalized_key)`.
   - **[app/apps/gallery/models.py](./app/apps/gallery/models.py):** Updated `auto_delete_photo_files_on_delete` `post_delete` signal to delete files via `field.storage.exists(field.name)` and `field.storage.delete(field.name)` instead of `field.path` / `os.path.isfile` / `os.remove`.
   - **[app/apps/gallery/views.py](./app/apps/gallery/views.py):** Updated `photo_download` to check `storage.exists(photo.original_file.name)` and stream via `photo.original_file.open('rb')`, and updated `protected_media_serve` to stream via `default_storage.open(storage_path, 'rb')` with `mimetypes.guess_type`.
   - **[app/apps/gallery/services/image_processor.py](./app/apps/gallery/services/image_processor.py):** Hardened the `rawpy` temporary scratch fallback with `try...finally` cleanup so ephemeral temp files are always removed even if decoding fails.
4. **Tests & Verification ([app/apps/gallery/tests/test_azure_storage_migration.py](./app/apps/gallery/tests/test_azure_storage_migration.py), [app/apps/gallery/tests/test_uploads.py](./app/apps/gallery/tests/test_uploads.py), [app/apps/gallery/tests/test_photo_move.py](./app/apps/gallery/tests/test_photo_move.py), [app/apps/gallery/tests/test_folder_hierarchy.py](./app/apps/gallery/tests/test_folder_hierarchy.py), [app/apps/accounts/tests.py](./app/apps/accounts/tests.py)):**
   - Replaced `.path` / `os.path.isfile` media assertions in existing tests with storage-agnostic `storage.exists()` and `field.open('rb')`.
   - Added `test_azure_storage_migration.py` covering `requirements.txt`, `production.py` placeholders/Key Vault env vars/`MEDIA_ROOT = None`, `development.py` `USE_AZURE_STORAGE` toggle, full upload/render/download/protected-serve/delete/avatar lifecycle against an in-memory cloud `Storage` backend (where `.path` raises `NotImplementedError`), and RAW temp cleanup.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Django 5.x `STORAGES["default"]`:** Django 5.1+ removed `DEFAULT_FILE_STORAGE`, so configuring `STORAGES["default"]` with `storages.backends.azure_storage.AzureStorage` is the standard, forward-compatible integration with zero custom storage backend code and zero model migrations required.
- **Preserving Hierarchy & URLs:** Existing `upload_to` callables (`users/<user_id>/<subfolder>/YYYY/MM/<uuid><ext>`) already emit POSIX forward-slash keys, which map directly to Azure Blob virtual directories, and templates/JS already consume `.url` dynamically.
- **Zero Local Disk Assumptions:** Removing `.path`, `os.path.isfile`, `os.remove`, `open(local_path)`, and production `MEDIA_ROOT` ensures compatibility with Azure App Service (Linux) ephemeral containers, while `AZURE_URL_EXPIRATION_SECS` supports time-limited SAS URLs on private containers.
- **Secretless & Key Vault Ready:** All sensitive settings read from `os.getenv(...)` with `None` credential defaults when Managed Identity is adopted later.


---

## [2026-12-08] - Customize Django Admin Branding

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Update the Django admin site's visible branding (`site_header`, `site_title`, `index_title`) to match the gallery's existing name (`Sane Gallery`) without inventing a new site name.
  - Follow KISS principles, keep Django admin's default colors, layout, templates, permissions, model registrations, filters, search fields, actions, and navigation behavior unchanged.

### 2. Actions Taken (What Was Done)
1. **Admin Site Branding ([app/config/urls.py](./app/config/urls.py)):**
   - Configured `admin.site.site_header = _('Sane Gallery')`, `admin.site.site_title = _('Sane Gallery Admin')`, and `admin.site.index_title = _('Sane Gallery Administration')` using `django.utils.translation.gettext_lazy`.
2. **Locale Catalogs ([app/locale/fi/LC_MESSAGES/django.po](./app/locale/fi/LC_MESSAGES/django.po), [app/locale/sv/LC_MESSAGES/django.po](./app/locale/sv/LC_MESSAGES/django.po)):**
   - Added Finnish and Swedish translations for `"Sane Gallery Admin"` and `"Sane Gallery Administration"` and compiled `.mo` catalogs with `app/compile_locales.py`.
3. **Tests ([app/apps/accounts/tests.py](./app/apps/accounts/tests.py)):**
   - Added `AdminBrandingTests` verifying `site_header`, `site_title`, and `index_title`, rendered branding on `/admin/login/` and `/admin/`, absence of default `"Django administration"`/`"Django site admin"` branding, and preservation of existing model registrations and non-staff access restrictions.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Minimal Project-Level Configuration:** Setting `admin.site.*` attributes directly in `config/urls.py` avoids custom admin templates, custom `AdminSite` subclasses, or changes to `accounts/admin.py` and `gallery/admin.py`, keeping Django admin's default UI and all existing registrations/permissions untouched.
- **Consistent Existing Brand & i18n:** Reuses the established `Sane Gallery` project name with `gettext_lazy` so multi-language support (`en`, `fi`, `sv`) remains consistent across the site.


---

## [2026-12-08] - Reduce Maximum Username Length to 25 Characters

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Reduce the application-level maximum username length from 150 characters to 25 characters consistently across user creation and username editing workflows.
  - Inspect the active user model first, update the custom user model and generate a migration, update HTML `maxlength` attributes alongside server-side validation, preserve Django's username format and uniqueness checks, verify existing database compatibility before applying DB constraints, and add thorough tests.

### 2. Actions Taken (What Was Done)
1. **Database Compatibility Check:**
   - Inspected existing users in `app/db.sqlite3` (`admin` [5 chars], `sanepanee` [9 chars]) and confirmed 0 users exceed 25 characters.
2. **Custom User Model & Migration ([app/apps/accounts/models.py](./app/apps/accounts/models.py), [app/apps/accounts/migrations/0003_alter_user_username.py](./app/apps/accounts/migrations/0003_alter_user_username.py)):**
   - Added `User.MAX_USERNAME_LENGTH = 25`, updated `User.username` to `max_length=25` and `help_text=_('Required. 25 characters or fewer. Letters, digits and @/./+/-/_ only.')`, and generated/applied `accounts.0003_alter_user_username`.
3. **Forms & Templates ([app/apps/accounts/forms.py](./app/apps/accounts/forms.py), [app/templates/accounts/register.html](./app/templates/accounts/register.html), [app/templates/accounts/settings.html](./app/templates/accounts/settings.html), [app/templates/accounts/login.html](./app/templates/accounts/login.html)):**
   - Updated `UsernameChangeForm.username` to `max_length=User.MAX_USERNAME_LENGTH`.
   - Updated `register.html` to emit `maxlength="{{ field.field.max_length }}"`, `settings.html` to emit `maxlength="{{ username_form.username.field.max_length|default:25 }}"`, and `login.html` to use `maxlength="25"`.
4. **Locale Catalogs ([app/locale/fi/LC_MESSAGES/django.po](./app/locale/fi/LC_MESSAGES/django.po), [app/locale/sv/LC_MESSAGES/django.po](./app/locale/sv/LC_MESSAGES/django.po)):**
   - Updated Finnish and Swedish help-text translations to reference 25 characters and recompiled `.mo` catalogs with `app/compile_locales.py`.
5. **Tests ([app/apps/accounts/tests.py](./app/apps/accounts/tests.py)):**
   - Added `UsernameLengthLimitTests` covering 25-char acceptance, 26-char server-side rejection and error display, HTML `maxlength="25"`, uniqueness/format checks across registration, account settings, and Django admin user forms, and model validation.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Single Source of Truth (`User.MAX_USERNAME_LENGTH`):** Binding `CustomUserCreationForm`, `CustomAdminUserCreationForm`, `CustomUserChangeForm`, `UsernameChangeForm`, and template `maxlength` attributes to the custom `accounts.User` model keeps client-side hints, server-side `MaxLengthValidator(25)`, and database schema synchronized without duplicating validation logic.


---

## [2026-12-08] - Extract and Display Camera EXIF Metadata

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Use Pillow's EXIF support (`Image.getexif()`) during upload to extract camera manufacturer, camera model, lens manufacturer, lens model, focal length, aperture/F-number, exposure time, ISO speed, and original capture date/time when available.
  - Normalize rational/numeric EXIF values into readable text (`f/2.8`, `1/250 s`, `50 mm`, `ISO 400`), store only normalized values in nullable/blank model fields with a Django migration, display them in the existing photo details drawer, hide unavailable fields without showing empty labels or `None`/placeholders, exclude GPS coordinates for privacy, and ensure uploads never fail when EXIF metadata is missing, partial, unsupported, or malformed.

### 2. Actions Taken (What Was Done)
1. **Model & Migration ([app/apps/gallery/models.py](./app/apps/gallery/models.py), [app/apps/gallery/migrations/0002_photo_aperture_photo_camera_make_photo_camera_model_and_more.py](./app/apps/gallery/migrations/0002_photo_aperture_photo_camera_make_photo_camera_model_and_more.py)):**
   - Added `camera_make`, `camera_model`, `lens_make`, `lens_model`, `focal_length`, `aperture`, `exposure_time`, and `iso_speed` (`CharField(..., blank=True, default='')`) to `Photo` alongside existing `metadata_date`, and generated/applied migration `0002`.
2. **EXIF Extraction & Normalization ([app/apps/gallery/services/image_processor.py](./app/apps/gallery/services/image_processor.py)):**
   - Implemented `extract_exif_metadata_from_pil()` using `img.getexif()` and `exif.get_ifd(ExifTags.IFD.Exif)` (explicitly skipping `GPSInfo`) with safe text cleaning, finite-number/zero-denominator guards, readable formatting (`f/2.8`, `1/250 s`, `50 mm`, `ISO 400`), `DateTimeOriginal > DateTimeDigitized > DateTime` capture-date priority, and per-field + outer exception isolation in `process_image_file()`.
3. **Upload, JSON API & Details Drawer ([app/apps/gallery/views.py](./app/apps/gallery/views.py), [app/templates/gallery/partials/lightbox.html](./app/templates/gallery/partials/lightbox.html), [app/static/js/viewer.js](./app/static/js/viewer.js), [app/static/css/gallery.css](./app/static/css/gallery.css), [app/templates/base.html](./app/templates/base.html)):**
   - Saved extracted metadata on `Photo` creation in `photo_upload`, returned normalized values (and empty string instead of `'None'` when `metadata_date` is missing) in `photo_detail_json`, added hidden-by-default metadata rows to `lightbox.html`, added `.metadata-row[hidden] { display: none; }` in `gallery.css`, updated `viewer.js` to show/hide optional metadata rows dynamically, and bumped asset cache versions in `base.html`.
4. **Locale Catalogs & Tests ([app/locale/fi/LC_MESSAGES/django.po](./app/locale/fi/LC_MESSAGES/django.po), [app/locale/sv/LC_MESSAGES/django.po](./app/locale/sv/LC_MESSAGES/django.po), [app/apps/gallery/tests/test_uploads.py](./app/apps/gallery/tests/test_uploads.py)):**
   - Added Finnish and Swedish translations for the new metadata labels and compiled `.mo` catalogs.
   - Added `CameraExifMetadataTests` covering complete EXIF + GPS exclusion, partial EXIF, missing EXIF + GIF, malformed/unexpected EXIF values, and resilience when metadata extraction raises an exception.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Privacy-First Tag Allowlist:** Reading only the specific IFD0 and Exif IFD tags needed by the UI avoids parsing or retaining `GPSInfo` location data or unneeded EXIF blobs.
- **Fault-Isolated Extraction:** Wrapping both the overall extraction and each individual tag normalization ensures a single corrupt tag or unsupported image format cannot abort a valid upload or erase other valid EXIF fields.


---

## [2026-12-08] - Accept Camera MPO-Backed JPEG Files During Upload

### 1. User Directive & Intent Reflection
- **What the user asked:**
  - Fix the `"Invalid JPEG content in 'DSC06837.JPG'."` error occurring when uploading straight-from-camera `.JPG` images (while re-exported/edited copies succeeded).

### 2. Actions Taken (What Was Done)
1. **Root Cause Identified:**
   - Digital cameras (such as Sony `DSC*.JPG`) embed a Multi-Picture Format (`MPF`) APP2 preview marker inside standard `.JPG` files. Pillow detects these files via `MpoImageFile` (`detected_format == 'MPO'`), which failed the strict `detected_format != 'JPEG'` check in `process_image_file()`.
2. **Format Validation Fix ([app/apps/gallery/services/image_processor.py](./app/apps/gallery/services/image_processor.py), [app/apps/accounts/forms.py](./app/apps/accounts/forms.py)):**
   - Added `EXPECTED_PIL_FORMATS = {'JPEG': {'JPEG', 'MPO'}, 'PNG': {'PNG'}}` in `image_processor.py` and `EXPECTED_AVATAR_PIL_FORMATS` in `accounts/forms.py` so `.jpg`/`.jpeg` uploads accept both `'JPEG'` and `'MPO'` Pillow detections while still rejecting mismatched extensions (e.g., PNG bytes in `.jpg` or MPO/JPEG bytes in `.png`).
3. **Regression Tests ([app/apps/gallery/tests/test_uploads.py](./app/apps/gallery/tests/test_uploads.py)):**
   - Added `test_camera_mpo_jpeg_upload_succeeds_and_spoofed_extension_rejected` verifying full upload, EXIF extraction, preview/thumbnail generation for a camera-style `MPO` `.JPG` (`DSC06837.JPG`), and continued rejection of spoofed extensions.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- **Extension-Matched Format Sets:** `MpoImageFile` subclasses `JpegImagePlugin.JpegImageFile` and represents a standard camera JPEG containing an embedded MPF preview image. Allowing `'MPO'` specifically for `.jpg`/`.jpeg` fixes straight-from-camera uploads without weakening header-vs-extension spoofing protection.


---

## [2026-12-08] - Harden Picture Upload Metadata Against Injection

### 1. User Directive & Intent Reflection
- **What the user asked:** Ensure an attacker cannot inject malicious code or similar payloads through uploaded picture metadata, if such a possibility exists.
- **Review result:** The focused security review found no remaining concrete exploitable issue in the current worktree. The review confirmed that user-controlled metadata and tag values are rendered as text rather than HTML.

### 2. Actions Taken (What Was Done)
- Sanitized uploaded filenames by removing directory components, control characters, and bidirectional override characters and enforcing the model-safe length limit; applied the normalized name for processing, storage metadata, and download headers.
- Normalized and length-bounded EXIF text values, kept metadata extraction allowlisted (excluding GPS), re-encoded JPEG previews/thumbnails without copying embedded EXIF, and set `X-Content-Type-Options: nosniff` on protected media and download responses.
- Replaced the dynamic tag-chip HTML interpolation with element creation and `textContent`, and safely quoted loupe image URLs.
- Added regression tests for hostile EXIF strings, removal of EXIF data from derived images, filename path/control/bidi handling, and safe DOM text sinks; recorded the task in `PLAN.md`.
- Validation from `app/`: `python manage.py check` passed, the full suite passed (148 tests), and the upload/security regression modules passed (32 tests).

### 3. Rationale & Architecture Decisions (Why It Was Done)
- Preserve legitimate metadata as plain text rather than stripping markup-like characters; `textContent` prevents it from being interpreted as executable HTML.
- Bound and normalize attacker-controlled values at ingestion, while keeping originals intact and ensuring generated derivatives do not propagate embedded metadata.
- Continue to serve private media through authenticated ownership checks and disable MIME sniffing without changing normal image display behavior.


---

## [2026-12-08] - Fix HTTPS Redirect Loop Behind Azure Proxy

### 1. User Directive & Intent Reflection
- **What the user asked:** Diagnose and resolve the browser's "site redirected you too many times" error after the Azure app began starting.
- **Cause:** Production settings enabled `SECURE_SSL_REDIRECT` but did not tell Django to use the original scheme forwarded by Azure's TLS-terminating proxy.

### 2. Actions Taken (What Was Done)
- Set `SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')` in `app/config/settings/production.py` while retaining `SECURE_SSL_REDIRECT`.
- Added a production-settings regression assertion in `app/apps/gallery/tests/test_security_audit.py`.
- Updated the Azure dependency regression test to verify the root requirements file includes `requirements/production.txt`, matching the production deployment configuration.
- Added Phase 19 to `PLAN.md`. `python manage.py check` passed and the full test suite passed (150 tests) from `app/`.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- Azure terminates client HTTPS at its front end and forwards the request to the app. Django otherwise sees the internal HTTP hop and repeatedly redirects; the forwarded-protocol setting lets Django identify the original HTTPS request without turning off HTTPS redirects or secure cookies.

---

## [2026-12-08] - Serve Static Files Locally on Azure App Service

### 1. User Directive & Intent Reflection
- **What the user asked:** Keep static files on the same App Service instance as the Django site instead of storing them in Azure Blob Storage.

### 2. Actions Taken (What Was Done)
- Kept production `STORAGES["staticfiles"]` on Django's local `StaticFilesStorage` and added WhiteNoise middleware immediately after `SecurityMiddleware`; a runtime smoke test confirmed WhiteNoise serves a file from local `STATIC_ROOT`.
- Added `whitenoise` to `requirements/production.txt` and regression assertions for local `STATIC_ROOT`, static storage, middleware order, and the production dependency.
- Updated Phase 20 and the progress log in `PLAN.md`. `python app/manage.py check` and the production-settings check passed; `python app/manage.py test gallery.tests` passed all 127 tests; `git diff --check` passed.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- Static assets are collected to the app's local `STATIC_ROOT` and served by the application process through WhiteNoise. The default Azure storage backend remains Blob Storage for user media only, preserving existing private-media behavior.

---

## [2026-12-09] - Fix Full-Resolution Azure Blob Image Loading

### 1. User Directive & Intent Reflection
- **What the user asked:** Diagnose why the full-resolution viewer action cannot load/render an original image even though originals and derived images exist in Azure Blob Storage.

### 2. Actions Taken (What Was Done)
- Replaced the full-resolution JavaScript cross-origin `fetch()`/Blob/object-URL flow with direct loading through the lightbox image element, while retaining the existing Azure URL and avoiding a Blob CORS dependency for image display.
- Kept the preview visible until original load succeeds; restore it and show the localized generic load error on failure. Cancel pending image event handlers on photo changes and viewer close.
- Bumped the `viewer.js` asset query version in `base.html` so browsers request the deployed fix instead of a cached script.
- Added a regression assertion in `test_security_audit.py` and recorded Phase 21 in `PLAN.md`. `node --check app/static/js/viewer.js` passed, and the targeted Django tests passed (9 tests); `git diff --check` passed.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- Browser `fetch()` requires CORS permission for cross-origin Blob URLs, whereas rendering an image through an `<img>` element does not require CORS unless the image is read through canvas/pixel APIs. The viewer only displays the original, so direct image loading is simpler and avoids additional Azure CORS configuration.

---

## [2026-12-09] - Compile Translation Catalogs in Deployment Builds

### 1. User Directive & Intent Reflection
- **What the user asked:** Diagnose why application translations work locally but are mostly missing on Azure and another user's computer, with only the password label translated.

### 2. Actions Taken (What Was Done)
- Confirmed `.po` files are tracked but generated `.mo` files are ignored by `.gitignore`; Django requires `.mo` catalogs at runtime. Django's own built-in translations explain why a standard label such as “Password” can still be translated when the application's catalogs are absent.
- Added `python app/compile_locales.py` to GitHub Actions before localization tests and documented adding it before `migrate` and `collectstatic` in Azure's `POST_BUILD_COMMAND`.
- Added Phase 22 and its deployment decision to `PLAN.md`. `python app/compile_locales.py` generated both languages' Django and JavaScript catalogs, all 8 `gallery.tests.test_i18n` tests passed, and `git diff --check` passed.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- Keep editable `.po` sources in version control and generate binary `.mo` catalogs during builds, rather than committing generated binaries. This ensures application template and JavaScript translations exist in the deployed artifact while using the project's existing pure-Python compiler, without adding a gettext system dependency.

---

## [2026-12-09] - Enforce Per-Upload File and Size Limits

### 1. User Directive & Intent Reflection
- **What the user asked:** Limit each upload submission to at most 30 image files, 50 MB per image, and 300 MB total; do not impose a total library quota.

### 2. Actions Taken (What Was Done)
- Added shared upload-limit constants and server-side `PhotoUploadForm.clean_files()` validation, rejecting oversized submissions before image processing or storage writes.
- Added client-side selection/drop/submit checks, displayed the per-upload limits in the upload dialog, and added Finnish/Swedish translations for UI and validation messages.
- Added tests for over-limit and exact-boundary requests and updated README/Phase 23 documentation. `python app/compile_locales.py` completed, all 18 targeted upload/i18n tests passed, `node --check app/static/js/gallery.js` passed, and `git diff --check` passed.

### 3. Rationale & Architecture Decisions (Why It Was Done)
- Validate request batch count and declared uploaded file sizes before processing any image to prevent partial acceptance of an invalid batch. Keep these limits scoped to a single submission; stored photos do not contribute to any cumulative library-size cap.
