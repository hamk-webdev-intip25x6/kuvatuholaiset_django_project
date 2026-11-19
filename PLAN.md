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

---

## Decision & Progress Log
- **Initial Plan:** Chose Django Templates + Vanilla CSS/JS over a separate SPA bundler to maximize reliability, keep server-side auth/CSRF simple, and ensure fast rendering on both desktop and mobile browsers.
- **RAW Support Strategy:** Use `rawpy` to convert camera RAW files into RGB buffers on upload so `Pillow` can produce fast JPEG previews/thumbnails while preserving the original RAW file on disk.
- **Storage & Cleanup:** Added Django `post_delete` signals for `Photo` model so that deleting photos or folders safely removes original, preview, and thumbnail files from the filesystem.
- **Ownership Isolation:** Implemented `protected_media_serve` to restrict media file access strictly to photo owners, preventing unauthenticated or cross-tenant URL probing.
- **Testing:** Implemented 23 comprehensive unit and integration tests covering authentication, multi-tenant isolation, uploads, RAW conversion, image transforms, search, and sorting.
