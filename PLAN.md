# PLAN.md

## Objective
Build and verify **Sane Gallery**, a responsive, secure Django web application for uploading, organizing, tagging, searching, sorting, and viewing bitmap and RAW images across desktop and mobile browsers, closely matching the provided reference UI screenshots.

## Scope & Success Criteria
- **In Scope:**
  - User registration (public signup), login, and logout via Django authentication.
  - Per-user folder management (create, list, switch, delete) + `ALL MEDIA` aggregate view.
  - Multi-file upload supporting **JPEG, PNG, RAW, and GIF** with automatic JPEG thumbnail (`400px`) and web-optimized preview (`1600px`) generation, plus original file retention.
  - Metadata tracking (`date_added`, `date_created`, `date_modified`, `metadata_date` from EXIF, file size, dimensions, editable description).
  - Tagging system including built-in **Favourite** status and custom user tags, with live search and tag filtering.
  - Sorting by **Name**, **Date Created**, **Date Modified**, **Metadata Date**, and **Size** in **Ascending** or **Descending** order.
  - Interactive Lightbox Viewer with **Zoom**, **Loupe**, **Rotate CCW/CW**, **Reset**, and metadata/tag editing.
  - Dark & Light theme switcher and responsive layout tested across desktop and mobile viewports.
- **Out of Scope:**
  - Public unauthenticated galleries, video transcoding, or external cloud OAuth providers.
- **Done Criteria:**
  - All automated tests pass (`python manage.py test`), zero console/template errors, verified responsive behavior on desktop & mobile viewports, and database/architecture documentation ready for the grading report.

---

## Phase 1: Project Setup & Normalized Database Architecture
- [x] Initialize Django project (`config`), `accounts` app, and `gallery` app with `requirements.txt` (`Django`, `Pillow`, `rawpy`, `numpy`).
- [x] Configure `settings.py` (media/static paths, secure session/CSRF settings, login/logout redirect URLs, file upload size limits).
- [x] Design and implement normalized models in `gallery/models.py`:
  - `Folder`: `owner` (`ForeignKey(User)`), `name`, `created_at`, `updated_at` (unique constraint on `(owner, name)`).
  - `Tag`: `owner` (`ForeignKey(User)`), `name` (normalized lowercase), `created_at` (unique constraint on `(owner, name)`).
  - `Photo`: `owner` (`ForeignKey(User)`), `folder` (`ForeignKey(Folder, on_delete=models.CASCADE)`), `original_file`, `preview_image` (JPEG), `thumbnail` (JPEG), `original_filename`, `file_format` (`JPEG`, `PNG`, `RAW`, `GIF`), `file_size` (bytes), `width`, `height`, `description` (TextField), `is_favourite` (BooleanField), `tags` (`ManyToManyField(Tag)`), `date_added` (`auto_now_add=True`), `date_modified` (`auto_now=True`), `date_created` (DateTimeField), `metadata_date` (DateTimeField, nullable).
- [x] Create and run initial migrations; verify admin registration for debugging.

## Phase 2: Authentication & Access Control
- [x] Build public user registration view and template (`/accounts/register/`) using Django `UserCreationForm` with automatic login or redirect to login.
- [x] Build styled login template (`/accounts/login/`) matching the dark/light studio aesthetic (high contrast, centered card, `SG` badge).
- [x] Wire POST-only logout (`/accounts/logout/`) and enforce `@login_required` across all gallery routes and endpoints.
- [x] Add object-level ownership helpers so no user can view, download, tag, or delete another user's folders or photos.

## Phase 3: Image Upload, RAW Decoding & EXIF Pipeline
- [x] Implement `gallery/services/image_processor.py`:
  - Validate file extension and magic bytes/headers for JPEG, PNG, GIF, and camera RAW formats (`.cr2`, `.nef`, `.arw`, `.dng`, `.orf`, `.rw2`, `.raf`).
  - Decode RAW files via `rawpy` (`postprocess(use_camera_wb=True)`) into RGB `Pillow` images.
  - Apply `ImageOps.exif_transpose()` for standard images so portrait photos orient properly.
  - Extract EXIF `DateTimeOriginal` / `DateTimeDigitized` into `metadata_date` and fallback `date_created`.
  - Generate and save compressed JPEG `thumbnail` (`max 400x400`) and `preview_image` (`max 1920x1920`) while keeping `original_file` intact.
- [x] Build multi-file upload endpoint/form allowing users to upload multiple images at once into a chosen folder with clear error messages for unsupported/corrupt files.
- [x] Implement safe file deletion signals/methods so deleting a `Photo` or `Folder` removes associated original, preview, and thumbnail files from disk.

## Phase 4: Studio UI Shell, Filtering & Sorting
- [x] Build `base.html` and `static/css/tokens.css` + `gallery.css` implementing:
  - Dark mode (default) and Light mode theme toggle with `localStorage` persistence.
  - Top header bar (`SG SANE GALLERY`, sidebar toggle, theme toggle, `+ ADD FOLDER`, `+ UPLOAD`, user/logout).
  - Left sidebar (`LIBRARY -> ALL MEDIA` with count, collapsible `FOLDERS` list with active amber left border and folder delete icon, bottom item counter) + mobile slide-over drawer behavior.
  - Empty state (`CHOOSE A FOLDER` / `No photos in this folder yet`) matching screenshot reference.
- [x] Implement backend query filtering & sorting in `gallery/views.py`:
  - Filter by `folder` (or `all`), `q` (`FILTER MEDIA` matching filename, description, or tag name), `favourite=1`, and `tag=<name>`.
  - Sort by `name`, `date_created`, `date_modified`, `metadata_date`, or `size` with `asc` / `desc` direction, preserving active filter/sort state in URL query parameters.
- [x] Build interactive dropdown menu matching the reference screenshot (`NAME`, `DATE CREATED`, `DATE MODIFIED`, `METADATA DATE`, `SIZE` + `ASCENDING` / `DESCENDING`).

## Phase 5: Interactive Lightbox Viewer, Tagging & Metadata Management
- [x] Build the modal Lightbox Viewer (`static/js/viewer.js` + template markup):
  - Display web preview image with next/previous navigation and `X` close button.
  - Implement **Zoom** slider (`1.0x`–`4.0x`) + mouse drag and single-finger touch pan when zoomed.
  - Implement **Loupe** magnification slider (`1.0x`–`4.0x`) with pointer-tracking circular magnifier lens.
  - Implement **Rotate CCW (-90°)**, **Rotate CW (+90°)**, and **Reset** controls.
- [x] Add Photo Inspector / Metadata & Tagging endpoints + UI panel:
  - Toggle `Favourite` status (`is_favourite`) with instant UI feedback.
  - Add/remove custom tags (`Tag` autocomplete/chips) and edit text `Description`.
  - Display read-only metadata (`Date Added`, `Date Created`, `Date Modified`, `Metadata Date`, `Format`, `Dimensions`, `File Size`) and `Delete Photo` button with confirmation.

## Phase 6: Cross-Browser QA, Automated Tests & Report Artifacts
- [x] Write automated Django tests in `gallery/tests/` covering:
  - User registration, login, and POST logout.
  - Cross-user privacy/isolation (User B cannot access User A's folders, photos, or tags).
  - Upload & thumbnail generation for JPEG, PNG, GIF, and a sample RAW/DNG fixture.
  - Search, tag filtering, and ascending/descending sorting across all 5 sort fields.
- [x] Perform responsive & input-modality audit across desktop (`1440x900`) and mobile (`390x844`) viewports: verify touch targets (`>= 44px`), non-hover accessibility, contrast in both Dark and Light themes, and zero horizontal overflow.
- [x] Generate `README.md` with setup instructions, architecture overview, and an ASCII/Mermaid ER diagram of `User`, `Folder`, `Photo`, and `Tag` for the final course report and presentation.

## Phase 7: Scalable Architecture, Split Settings & Dynamic UUID Partitioning
- [x] Reorganize Django applications into `apps/` package (`apps/accounts/`, `apps/gallery/`) and configure `sys.path` in `base.py`, `manage.py`, `wsgi.py`, and `asgi.py`.
- [x] Modularize settings into `config/settings/` package (`base.py`, `development.py`, `production.py`) for clean Azure deployment and split dependencies into `requirements/`.
- [x] Implement `apps/gallery/services/storage_service.py` with dynamic UUID user-partitioned paths (`users/<user_id>/originals/%Y/%m/<uuid><ext>`).
- [x] Update `Photo` model callables and apply database migrations.
- [x] Harden `protected_media_serve` with $O(1)$ partition isolation, null-byte rejection, and path traversal guards.
- [x] Create `HISTORY.md` tracking all agent changes and enforce mandatory updates in `AGENTS.md`.
- [x] Add unit tests for UUID path structure, user access isolation, and traversal prevention (26/26 tests passing).

## Phase 8: Mobile Responsiveness, Burger Navigation Drawer, Desktop Sidebar Collapse & Tabbed Favourites
- [x] Implement responsive mobile burger navigation drawer (`#burger-menu-btn`, `#mobile-nav-menu`, backdrop) housing upload, add folder, theme toggle, and logoff with zero horizontal overflow on small mobile screens.
- [x] Enhance sidebar toggle button to support both mobile drawer slide-out and desktop collapse/expand (`.sidebar.collapsed` with negative margin transition) with preference persistence in `localStorage`.
- [x] Replace confusing single "PHOTOS / FAVOURITES" toggle button with dedicated `ALL` and `FAVOURITES` tabs on top of the image thumbnail list, displaying accurate scope counts (`tab_all_count`, `tab_fav_count`).
- [x] Implement quick 1-click favourite toggle button on all photo cards in the thumbnail grid, stopping propagation, performing AJAX state update, and syncing with Lightbox and tab counter without opening the modal.
- [x] Add automated unit tests covering tab counts, view rendering, and quick favourite toggle API (28/28 tests passing).

## Phase 9: Scoped Folder & Descendant Search with Pagination
- [x] Document materialized-path (`Folder.tree_path`) descendant lookup strategy, expected limits (`MAX_DEPTH = 10`, `max_length = 255`), and composite DB indexes before schema changes.
- [x] Add `Folder.tree_path`, composite `Folder`/`Photo` indexes, and a backfill migration (`0004`).
- [x] Extend `index_view` (via `services/search_service.py`) to support global search, selected-folder-only (`scope=folder`) search, and selected-folder-plus-descendants (`scope=descendants`) search across both folders and media, plus `Paginator` pagination preserving query parameters.
- [x] Update toolbar search form/scope selector, clearly distinguished folder vs media search results, empty-search state, and pagination navigation controls.
- [x] Add automated tests covering current-folder-only, nested descendants, sibling exclusion, cross-user exclusion, empty folder, invalid folder, pagination, and `MAX_DEPTH` hierarchy.

## Phase 10: Built-In Internationalization & Localization (EN, FI, SV)
- [x] Configure `USE_I18N`, `LANGUAGE_CODE`, `LANGUAGES` (`en`, `fi`, `sv`), `LOCALE_PATHS`, `LocaleMiddleware`, `i18n` context processor, `/i18n/setlang/`, and `/jsi18n/` (`JavaScriptCatalog`).
- [x] Create accessible language selector partial (`partials/language_selector.html`) with globe icon, visible label, current language indicator, keyboard/mobile support, CSRF, and safe `next` URL handling across the main navbar, mobile drawer, sign-in, registration, and account settings views.
- [x] Mark Python strings (`gettext`/`gettext_lazy`/`ngettext`), templates (`{% trans %}`/`{% blocktrans count ... %}`), and JavaScript UI/validation/progress strings while keeping user-defined database values untouched.
- [x] Create and compile `fi` and `sv` `.po`/`.mo` catalogs (`django` & `djangojs` domains) via pure-Python `app/compile_locales.py` and add automated i18n tests (`test_i18n.py`).

## Phase 11: Mobile Folder Filtering Interface (Bottom Toggle & Top-Entry Drawer)
- [x] Remove search, search-scope (`scope`), sort, filter tabs (`ALL`/`FAVOURITES`), and selection controls from above the folder-content list on mobile (`<= 768px`) while preserving desktop and larger tablet layouts unchanged.
- [x] Add persistent bottom-anchored toggle button (`#mobile-filter-toggle-btn`) with safe-area inset handling (`viewport-fit=cover`, `env(safe-area-inset-*)`), `aria-expanded` state, color/icon transitions, and active filter/selection badge.
- [x] Add top-entry scrollable drawer (`#mobile-filter-drawer`) housing all folder-listing controls via responsive DOM reparenting (preserving live input/selection/sort state), dedicated close button, backdrop click, `Escape` key handling, and logical focus restoration.
- [x] Support compact selection-only mode inside the open mobile drawer (`is-selecting` hides drawer header, search/scope/sort, tabs, and backdrop blur/darkening while adding dynamic top scroll clearance so all photos remain tappable, restoring normal drawer state on `CANCEL`).
- [x] Update `fi` and `sv` locale catalogs (`django` & `djangojs`) and add automated Django + Vanilla JS behavioral tests (`test_mobile_filter_drawer.py`).

---

## Phase 12: Multi-Term Keyword & Tag Filters
- [x] Add entered search text as a separate filter condition while preserving existing filters and search scope.
- [x] Support “INCLUDES ALL” (AND) and “INCLUDES ONE” (OR) matching across photo names, descriptions, and tags.
- [x] Allow individual filter removal and clearing all search terms, preserving unrelated folder, sort, and gallery state.
- [x] Style the controls for desktop and mobile, localize labels, and cover matching, removal, clear-all, and rendered controls with regression tests.

## Phase 13: Admin & Media Access Isolation
- [x] Remove Django admin registration for gallery media and related Folder/Tag models.
- [x] Enforce media path partition and database ownership checks for staff as well as regular users.
- [x] Test that gallery model admin URLs return 404 and cross-owner media/download access is denied.

## Phase 14: Loupe & Image Viewer Lifecycle
- [x] Attach loupe pointer/touch listeners only while active and remove listeners, lens styles, and state on close, reset, navigation, and viewer dismissal.
- [x] Dismiss the viewer or loupe on external navigation, application overlays/state changes, image changes, and page lifecycle transitions.
- [x] Restore prior page scrolling and focus when the viewer closes; prevent duplicate loupe listeners across repeated open/close cycles.
- [x] Establish predictable stacking tiers for drawers, viewer controls, navigation, dialogs, and toasts, and verify markup/styles and lifecycle behavior.

## Phase 15: High-Contrast Viewer Close Control
- [x] Match the close button's translucent backdrop and border to the previous/next navigation controls so it remains visible over bright and dark images.
- [x] Provide a 48px touch target, descriptive translated accessible label, and clearly visible keyboard-focus indicator.
- [x] Add regression coverage for the close button's rendered label, high-contrast styling, touch target, and focus treatment.

## Phase 16: Short-Viewport Mobile Overlay Scrolling
- [x] Make mobile navigation, gallery dialogs, and image-viewer control surfaces scroll vertically when their content exceeds available viewport height.
- [x] Preserve reachability of controls, touch scrolling, safe-area padding, and horizontal overflow containment.
- [x] Add CSS contract coverage for viewport-based sizing, touch scrolling, safe-area insets, and horizontal overflow behavior.

## Phase 17: Azure Blob Storage Media Migration & Key Vault Readiness
- [x] Perform complete impact analysis of all media storage, `MEDIA_ROOT`, `MEDIA_URL`, `.path`, `os.path`, `pathlib`, file open/delete, templates, JS, forms, signals, and management commands.
- [x] Update `requirements.txt` and `requirements/production.txt` with `django-storages` and `azure-storage-blob`, and document Azure Key Vault secret names and placeholder env vars in `.env.example`.
- [x] Configure `STORAGES["default"]` in `config/settings/production.py` (and opt-in `USE_AZURE_STORAGE` in `development.py`) using `storages.backends.azure_storage.AzureStorage` with placeholder settings, `MEDIA_ROOT = None` in production, and Key Vault/Managed Identity readiness.
- [x] Replace local filesystem media assumptions (`.path`, `os.path.isfile`, `os.remove`, `open(local_path)`, `MEDIA_ROOT` realpath checks) in `storage_service.py`, `gallery/models.py` (`post_delete`), `gallery/views.py` (`photo_download`, `protected_media_serve`), and `image_processor.py` (`try...finally` temp cleanup) with Django's storage API.
- [x] Update storage assertions in existing tests and add `test_azure_storage_migration.py` covering settings, placeholders, Key Vault overrides, cloud object storage lifecycle without `.path`/`MEDIA_ROOT`, and RAW temp cleanup.

## Phase 18: Image Metadata Injection Hardening
- [x] Normalize untrusted uploaded filenames and bound/clean EXIF text before storing it.
- [x] Render metadata and tag values as text, keep derivative images free of embedded EXIF, and add regression tests for hostile metadata and filename input.

## Phase 19: Azure HTTPS Proxy Awareness
- [x] Configure Django to recognize Azure's forwarded HTTPS scheme while retaining secure redirects.
- [x] Add a regression assertion for the production proxy setting.

## Phase 20: Serve Static Assets Locally on Azure App Service
- [x] Keep production staticfiles storage on the App Service filesystem, separate from Blob-backed user media.
- [x] Add WhiteNoise middleware and its production dependency to serve collected static files.
- [x] Add regression coverage for local static storage, middleware order, and the production dependency.

## Phase 21: Load Full-Resolution Originals from Azure Blob
- [x] Load original image URLs through the viewer's image element instead of cross-origin `fetch()`, avoiding unnecessary Blob CORS requirements.
- [x] Preserve the preview and show an error if the original image fails to load; cancel pending handlers when changing or closing photos.
- [x] Add regression coverage for the full-resolution image-loading path.

## Phase 22: Compile Translation Catalogs During Deployment
- [x] Compile ignored `.mo` catalogs during CI before Django's localization tests.
- [x] Document the locale compiler in Azure Oryx's `POST_BUILD_COMMAND` so deployed template and JavaScript translations are available.

## Phase 23: Enforce Per-Upload File and Size Limits
- [x] Reject submissions exceeding 30 files, 50 MiB per file, or 300 MiB total before processing or saving any image.
- [x] Mirror limits in the upload UI and localize the guidance and validation errors.
- [x] Add regression coverage for exceeding and exactly meeting the limits; document that limits are per submission, not library-wide.

## Decision & Progress Log
- **Per-Upload Limits:** Enforce 30 files, 50 MiB per image, and 300 MiB total in `PhotoUploadForm.clean_files()` before the upload view processes anything. Render the same byte limits into the upload input for client-side early feedback; these are per-request limits and do not constrain stored library size.
- **Deployment Translation Catalogs:** Keep `.po` files as tracked locale sources and generate ignored `.mo` runtime catalogs with `app/compile_locales.py`. Run the compiler as part of CI and Azure Oryx post-build; Django can still translate core strings such as “Password” from its own catalogs even if app catalogs are absent.
- **Full-Resolution Azure Images:** Load full-resolution originals by changing the lightbox image element's `src`, rather than calling JavaScript `fetch()` and converting a response Blob to an object URL. Cross-origin image display does not require CORS, while `fetch()` does; keep the preview if the original fails and cancel pending load handlers on photo changes/close.
- **Azure Local Static Files:** Keep `STORAGES["staticfiles"]` on local `STATIC_ROOT` and serve collected assets through WhiteNoise in production. Azure Blob Storage remains configured only for user-uploaded media; run `collectstatic` as part of deployment so each App Service instance has the assets locally.
- **Azure HTTPS Proxy Awareness:** Configure `SECURE_PROXY_SSL_HEADER` for Azure's `X-Forwarded-Proto` so Django recognizes requests originally received over HTTPS and does not redirect them repeatedly.
- **Image Metadata Injection Hardening:** Limit EXIF values to expected text/numeric fields, strip control and bidirectional override characters from user-controlled text, sanitize filenames used for display/download, re-encode JPEG previews/thumbnails without carrying original metadata, and use DOM `textContent` for metadata and tag display. Added regression tests for hostile EXIF strings, derivative metadata stripping, and filename path/control/bidi handling.
- **Azure Blob Storage Migration & Key Vault Readiness:** Configured Django 5.x `STORAGES["default"]` with `storages.backends.azure_storage.AzureStorage` in `production.py` (`MEDIA_ROOT = None`) and optional `USE_AZURE_STORAGE` in `development.py`. Preserved the exact `users/<user_id>/<subfolder>/YYYY/MM/<uuid><ext>` key hierarchy and `.url` rendering in templates/JSON without touching template markup or JS. Eliminated all `.path`, `os.path.isfile`, `os.remove`, and `open(local_path)` media dependencies across `storage_service.py`, `gallery/models.py`, and `gallery/views.py` in favor of `default_storage` / `field.storage` (`exists`, `open`, `delete`), added `django-storages` + `azure-storage-blob` to `requirements.txt`, and documented placeholder Azure Portal settings and Azure Key Vault secret names.
- **Short-Viewport Overlay Scrolling:** Constrain overlay surfaces using `vh` fallbacks and `dvh`-relative limits, make overflowing content vertically scrollable with touch momentum, and include safe-area padding. Contain horizontal overflow at each surface rather than using orientation- or device-specific layouts.
- **Viewer Close Button:** Reuse the lightbox navigation background/border tokens so the close control has a consistent, image-independent surface in both themes. Keep the 48px target and use a contrasting focus ring plus a second backdrop-colored ring for keyboard visibility.
- **Loupe & Viewer Lifecycle:** Keep the magnifier DOM node inside the viewer, but attach its pointer/touch listeners only while magnification is enabled. Explicit cleanup resets its styles and active state; viewer dismissal restores prior body overflow, scroll position, and focus. External clicks, app overlays, photo-list changes, navigation, and page hiding dismiss stale viewer state.
- **Overlay Layering:** Use deterministic tiers: gallery drawers (up to 410), viewer (1000 with internal controls), mobile navigation (1100), dialogs (1200), and toasts (2000). Lifecycle handlers close the viewer when unrelated overlays open instead of depending on stacking to hide a stale lens.
- **Gallery Admin & Staff Media Isolation:** Keep Gallery models available to application views and the database, but do not register them with Django admin. Treat staff as ordinary owners at protected media endpoints: user-partition validation and matching Photo/UserProfile ownership are both required before a file is served.
- **Multi-Term Search Filter Semantics:** Repeated `f` URL parameters represent independent case-insensitive terms. “INCLUDES ALL” chains owner-scoped photo predicates so every term must match a filename, description, or tag; “INCLUDES ONE” ORs those predicates. URL-backed chips support removal one at a time, and CLEAR removes all search text/terms while retaining the current folder and other gallery state.
- **Initial Plan:** Chose Django Templates + Vanilla CSS/JS over a separate SPA bundler to maximize reliability, keep server-side auth/CSRF simple, and ensure fast rendering on both desktop and mobile browsers.
- **RAW Support Strategy:** Use `rawpy` to convert camera RAW files into RGB buffers on upload so `Pillow` can produce fast JPEG previews/thumbnails while preserving the original RAW file on disk.
- **Storage & Cleanup:** Added Django `post_delete` signals for `Photo` model so that deleting photos or folders safely removes original, preview, and thumbnail files from the filesystem.
- **Ownership Isolation:** Implemented `protected_media_serve` to restrict media file access strictly to photo owners, preventing unauthenticated or cross-tenant URL probing.
- **Folder Scalability:** Grouped all domain apps into `apps/` with Python path registration, allowing arbitrary future app additions without cluttering the project root or breaking migration namespaces.
- **Modular Settings & Azure Hardening:** Split settings into `base.py`, `development.py`, and `production.py` to enable strict Azure security configurations (SSL redirects, HSTS, Secure cookies, PostgreSQL support) without impacting local dev.
- **User Partitioning & UUID Media Storage:** Moved media storage from flat date directories to `users/<user_id>/<subfolder>/YYYY/MM/<uuid>.<ext>` to guarantee complete user data isolation, prevent collisions, eliminate directory traversal, and allow $O(1)$ fast media access validation.
- **Agent Auditability:** Created `HISTORY.md` and added a permanent mandate in `AGENTS.md` requiring all AI agents to log directives, actions, and architectural rationale on every change.
- **Testing:** Expanded test suite to 28 unit and integration tests covering auth, multi-tenant isolation, uploads, RAW conversion, image transforms, search, sorting, UUID user partitioning, path traversal defenses, tab counts, and quick favourite API (100% Pass).
- **GitHub Actions CI Modernization:** Updated `.github/workflows/django.yml` to target supported Python versions (`["3.10", "3.11", "3.12"]`) for Django 5.x and enabled pip wheel caching with `actions/setup-python@v5`.
- **Mobile Usability & Navigation Overhaul:** Eliminated mobile header horizontal overflow by creating a dedicated slide-out burger navigation drawer for Upload, Add Folder, Theme Toggle, and Logoff.
- **Bidirectional Sidebar Control:** Enabled on-demand hiding and showing of the left sidebar on desktop (`margin-left: -240px;`) while maintaining the existing mobile slide-over drawer behavior.
- **Clear Media Scope Tabs & Quick Favourites:** Removed the counter-intuitive toggle button in favor of prominent `ALL` and `FAVOURITES` tabs directly above the image list, and introduced instant 1-click star buttons directly on thumbnail cards.
- **Dedicated `app/` Subdirectory Layout:** Moved Django project files (`manage.py`, `config/`, `apps/`, `templates/`, `static/`) beneath `app/` while keeping repository-level metadata, dependencies (`requirements.txt`, `requirements/`), `.env.example`, and `.github/workflows/django.yml` at the repository root.
- **Per-User Colour Scheme Persistence:** Added `UserPreference` (`dark`, `light`) in `accounts/models.py`, context processor `accounts.context_processors.theme_preference`, CSRF-protected `POST /accounts/theme/` endpoint validated via `ThemePreferenceForm`, synchronous `<head>` theme initialization (zero flash), and isolated anonymous browser-local fallback while preserving the original sun/moon toggle icon buttons.
- **Sidebar New Folder Action:** Added a keyboard-accessible `NEW FOLDER` button (`#sidebar-add-folder-btn`) directly in the left sidebar's `FOLDERS` header row, reusing `#add-folder-modal`, `FolderForm`, and `folder_create` with visible focus indicators and inline modal error display.
- **Hierarchical Child-Folder Support:** Added self-referential `Folder.parent` (`on_delete=models.PROTECT`, `related_name='children'`), DB `CheckConstraint` preventing self-parenting, partial `UniqueConstraint`s for root and per-parent sibling uniqueness, model/form validation blocking cross-user parents, cycles at any depth, and depth > 10, safe recursive deletion requiring explicit confirmation for non-empty folders, bounded single-query tree builder (`MAX_TREE_FOLDERS=500`, `MAX_FOLDER_DEPTH=10`), and an accessible WAI-ARIA nested sidebar tree with keyboard navigation (`ArrowUp`/`ArrowDown`/`ArrowLeft`/`ArrowRight`/`Home`/`End`) and `aria-expanded` state.
- **Authenticated Account Settings Area:** Added `UserProfile` (`profile_picture` stored via Django's configured storage backend under `users/<user_id>/profile/`), `UsernameChangeForm`, Django's `PasswordChangeForm` with `update_session_auth_hash`, server-validated `ProfilePictureForm` (Pillow header/format/dimension/size checks + EXIF-safe re-encoding + old-file cleanup on replace/remove), two-step reauthenticated `AccountDeleteForm` + hard-deletion view (`delete_account_view` cleaning up nested folders bottom-up before `user.delete()`), cache-backed rate limiting on sensitive actions, and studio settings/confirmation templates.
- **Animated GIF Support & Security Hardening:** Documented that grid thumbnails remain static JPEGs (`400x400`) while omitting static JPEG preview generation for GIFs and serving `photo.original_file.url` (`Content-Type: image/gif`) in the Lightbox (`grid.html` `data-preview-url` and `photo_detail_json` `preview_url`). Enforced PIL format-matching (`GIF`, `JPEG`, `PNG`) plus GIF byte-size (`25 MB`), dimension (`4096x4096`), frame-count (`500`), and total decoded pixel budget (`150M`) limits with full frame-by-frame validation.
- **Empty Upload Form Validation & Content Negotiation:** Prevented empty upload submission in `gallery.js` with accessible inline error banner (`#upload-error`) and focus/ARIA association on `#upload-file-input`; fixed `MultipleFileField.clean()` and `photo_upload` to use `PhotoUploadForm` and proper content negotiation (`X-Requested-With` / `Accept: application/json` instead of matching `multipart/form-data`) so normal HTML POSTs redirect with a Django message while JSON requests return `400` JSON.
- **CSRF, Cookie & Clickjacking Security Audit:** Verified `CsrfViewMiddleware` and `XFrameOptionsMiddleware` (`X_FRAME_OPTIONS='DENY'`) across all routes and forms; made `CSRF_COOKIE_HTTPONLY = False` and `CSRF_COOKIE_SAMESITE = 'Lax'` explicit in `production.py`, replaced stale module-level `csrftoken` references in `gallery.js` and `viewer.js` with a dynamic `getCsrfToken()` helper (reading `csrftoken` cookie with `[name=csrfmiddlewaretoken]` DOM fallback), enforced `@require_safe` on `photo_download`/`protected_media_serve` and `@require_http_methods(['GET', 'POST'])` on `register_view`, and added regression tests in `test_security_audit.py`.
- **Username-Only Custom User Model (No Email Field):** Replaced Django's default `auth.User` (`AbstractUser`) with a custom `accounts.User` model (`AbstractBaseUser` + `PermissionsMixin`, `AUTH_USER_MODEL = 'accounts.User'`) containing only username/password authentication and permission fields—removing the unused `email` column from both the database schema and the `README.md` ER diagram—alongside `CustomUserCreationForm`, `CustomUserChangeForm`, `UserAdmin`, updated `settings.AUTH_USER_MODEL` / `get_user_model()` references, and migrated local SQLite data.
- **Visual Overhaul (SVG Logo, Favicon & Sage-Green Theme System):** Replaced the orange `SG` brand badge and favicon with `static/img/logo.svg` (`#243E36` / `#7BA882`), refactored `static/css/tokens.css` around `#0A100D` (dark mode surface scale), `#D6D5C9` (light mode surface scale), `#7CA982` primary accent, and `#243E36` deep accent, migrated all hardcoded orange/gray values in `static/css/gallery.css`, renamed `.btn-solid-amber`/`.btn-outline-amber` to `.btn-solid-accent`/`.btn-outline-accent` across all templates, and verified WCAG AA contrast across both themes.
- **Descendant Search Strategy & Index Justification:** Standard Django ORM adjacency lists (`Folder.parent`) cannot express arbitrary-depth descendant filtering in a single portable SQL query across SQLite and PostgreSQL without raw SQL recursive CTEs or per-level/per-node queries. Selected a bounded **Materialized Path** column (`Folder.tree_path`, formatted as `/<root_id>/.../<self_id>/`, `max_length=255`) maintained on create/reparent inside `Folder.save()` (`transaction.atomic()` + single-statement `Concat`/`Substr` subtree rewrite). Expected limits: `Folder.MAX_DEPTH = 10` (up to 10 IDs per path, max 201 chars with 64-bit IDs, fitting `max_length=255`), write amplification bounded to reparented subtrees (rare compared to reads), and substring search (`icontains`) rather than full-text indexing. Added composite indexes `folder_owner_tree_path_idx` (`owner, tree_path`), `folder_owner_name_idx` (`owner, name`), `photo_owner_folder_created_idx` (`owner, folder, -date_created`), `photo_owner_created_idx` (`owner, -date_created`), and `photo_owner_fav_created_idx` (`owner, is_favourite, -date_created`) matching actual `owner`-scoped subtree, folder, favourite, and paginated sort queries.
- **Folder Hierarchy Loop Prevention & Normalized Naming (KISS):** Enforced transactional hierarchy validation inside `Folder.save()` (`with transaction.atomic():`) and `Folder.move_to()`, added unsaved-parent rejection and BFS depth cap (`MAX_DEPTH + 2`), upgraded sibling `UniqueConstraint`s to functional `Lower('name')` constraints without extra schema columns (`0005`), and normalized folder names via `normalize_folder_name()` (trimming leading/trailing whitespace and collapsing internal whitespace runs). Sibling comparison within the same parent is documented as case-insensitive and whitespace-normalized, while parent and child folders may share a display name because folder identity uses database primary/foreign keys (`id`/`parent_id`).
- **Recursive Folder Photo Counts & Trade-Offs:** `build_folder_tree()` and `attach_recursive_photo_counts()` compute recursive subtree photo counts dynamically via `Count('photos')` / `values('folder_id').annotate(c=Count('id'))` + iterative post-order traversal (`_compute_recursive_counts()`) with `active_path` cycle protection and `MAX_FOLDER_DEPTH` bounds. Trade-off: avoids denormalized ancestor counter columns (which grow the schema and risk stale drift on failed/retried uploads or concurrent moves), avoids per-folder N+1 queries, and never loads `Photo` objects; uses 0 extra queries in the standard non-truncated tree (`<= 500` folders) and 2 lightweight aggregate SQL queries when truncated or scoped separately, at the cost of linear `O(N)` in-memory summation over the user's folder graph.
- **Built-In Internationalization & Localization Architecture:** Configured Django's `LocaleMiddleware` (between `SessionMiddleware` and `CommonMiddleware`), `LANGUAGES` (`en`, `fi`, `sv`, extensible via `LOCALE_PATHS`), `django.conf.urls.i18n` (`set_language` POST view with CSRF + open-redirect protection via `url_has_allowed_host_and_scheme`), and `JavaScriptCatalog` (`/jsi18n/`) so Vanilla JS (`gallery.js`, `viewer.js`) uses standard `gettext`/`ngettext`/`interpolate` without adding any frontend framework. Added `app/compile_locales.py` to compile UTF-8 `.po` files into standard GNU `.mo` binary catalogs (including `Plural-Forms`) cleanly without external GNU gettext binaries on Windows.
- **Mobile Folder Filtering Drawer (Single-Source DOM Reparenting):** On mobile viewports (`<= 768px`), `.toolbar-controls` and `.toolbar-secondary` are hidden from above `.gallery-scroll-pane` via CSS and reparented by `initMobileFilterDrawer()` into a fixed top-entry, vertically scrollable drawer (`#mobile-filter-drawer`) toggled by a persistent bottom-anchored pill button (`#mobile-filter-toggle-btn`) with `viewport-fit=cover` safe-area inset spacing. Reparenting the single existing DOM subtrees avoids duplicate element IDs, keeps every event listener intact, preserves unsaved search/scope/selection state across drawer open/close and mobile-desktop resizing, and leaves desktop (`>= 769px`) rendering untouched.
