# AGENTS.md

## Project Overview
- **Project Name:** Sane Gallery (Web Edition)
- **Goal:** Build a multi-user, responsive web photo gallery in **Django** modeled after the dark/light studio UI of the reference screenshots. Users can register, log in, organize photos into folders, upload **JPEG, PNG, RAW, and GIF** images with automatic JPEG thumbnail/preview generation, manage descriptions and tags (including Favourites), search/filter/sort media, and inspect images in an interactive lightbox with zoom, loupe, and rotation controls.
- **Target Environments:** Desktop (Chrome, Firefox) and Mobile (Android Chrome, iOS Safari) across common viewport widths (`360px` mobile up to `2560px` desktop).

## Tech Stack & Dependencies
- **Backend:** Python 3.11+, Django 5.x
- **Database:** SQLite for local development (structured cleanly for PostgreSQL compatibility)
- **Image & RAW Processing:**
  - `Pillow` — JPEG/PNG/GIF validation, EXIF orientation normalization (`ImageOps.exif_transpose`), EXIF timestamp extraction, web-scaled preview generation, and JPEG thumbnail creation.
  - `rawpy` + `numpy` — Decoding camera RAW formats (`.cr2`, `.nef`, `.arw`, `.dng`, `.orf`, `.rw2`, `.raf`) into RGB arrays for `Pillow` JPEG preview/thumbnail generation.
- **Frontend:** Django Templates + Semantic HTML5 + Vanilla CSS (CSS Custom Properties for Dark/Light themes, CSS Grid/Flexbox) + Vanilla ES6+ JavaScript (no heavy frontend build step required; keep deployment simple and reliable).

## Repository Structure
```text
├── requirements.txt         # Points to requirements/development.txt
├── requirements/
│   ├── base.txt             # Shared dependencies (Django, Pillow, rawpy, numpy, exifread)
│   ├── development.txt      # Dev/test dependencies (pytest, pytest-django)
│   └── production.txt       # Production dependencies (gunicorn, psycopg2, django-storages[azure])
├── .env.example             # Environment template for local & Azure configuration
├── AGENTS.md                # Agent instructions, architecture rules & workflow standards
├── HISTORY.md               # Mandatory AI agent change, intent & rationale history log
├── PLAN.md                  # Milestone tracker & architectural decision log
├── README.md                # Project documentation, quickstart & ERD
└── app/                     # Dedicated Django application subdirectory
    ├── manage.py
    ├── config/              # Django project root orchestration
    │   ├── urls.py          # Root URL router
    │   ├── wsgi.py          # WSGI entrypoint with apps/ path injection
    │   ├── asgi.py          # ASGI entrypoint with apps/ path injection
    │   └── settings/        # Modular settings package
    │       ├── __init__.py  # Auto-loads development or production based on environment
    │       ├── base.py      # Shared settings, installed apps, apps/ sys.path injection
    │       ├── development.py # Local SQLite & debug configuration
    │       └── production.py  # Azure production security, PostgreSQL, SSL, HSTS, secure cookies
    ├── apps/                # Scalable domain application package
    │   ├── __init__.py
    │   ├── accounts/        # User registration, login, logout views & templates
    │   └── gallery/         # Core models, upload/RAW pipeline, folder/photo/tag views & JSON endpoints
    │       ├── models.py    # Folder, Photo, Tag models with UUID user-partitioned upload paths
    │       ├── services/
    │       │   ├── image_processor.py # RAW decoding, EXIF parsing, thumbnail & preview generation
    │       │   └── storage_service.py # UUID path generators & O(1) media security validation
    │       ├── forms.py     # Validated upload, folder, and metadata forms
    │       ├── views.py     # Gallery views, JSON endpoints & protected media serving
    │       └── tests/       # Unit & integration tests (auth, isolation, uploads, sorting/filtering)
    ├── static/
    │   ├── css/
    │   │   ├── tokens.css   # Dark & Light theme CSS variables, typography, spacing
    │   │   └── gallery.css  # Responsive sidebar, grid, dropdowns, lightbox, auth pages
    │   └── js/
    │       ├── gallery.js   # Sidebar drawer, theme toggle, live filter/sort, upload & tag actions
    │       └── viewer.js    # Lightbox modal: zoom, loupe, rotate CCW/CW, pan, touch & keyboard support
    ├── media/               # User media directory (local development)
    │   └── users/<user_id>/ # Strict per-user partitioning: originals/, previews/, thumbnails/
    └── templates/
        ├── base.html
        ├── accounts/        # login.html, register.html
        └── gallery/         # index.html, partials (grid, lightbox, modals)
```

## UI & Visual Design Specifications (Reference Parity)
Match the clean, high-contrast studio interface shown in the project screenshots:
1. **Color System (`static/css/tokens.css`):**
   - **Dark Mode (Default):** Main canvas `#181818`, top bar & sidebar `#222222`, cards & dropdowns `#2A2A2A`, borders `#333333`, primary text `#F3F4F6`, muted text `#9CA3AF`, primary accent `#F59E0B` (amber/orange).
   - **Light Mode (Toggleable via header sun/moon button, persisted in `localStorage`):** Main canvas `#F5F5F5`, sidebar `#E5E7EB`, cards `#FFFFFF`, borders `#D1D5DB`, primary text `#111827`, muted text `#4B5563`, primary accent `#D97706` / `#F59E0B`.
   - Maintain WCAG AA contrast ratios in both themes.
2. **Header Bar:**
   - Left: Amber square logo badge (`SG`) + uppercase title `SANE GALLERY` + muted subtitle `CLOUD MEDIA` (or `WEB GALLERY`).
   - Right: Sidebar collapse/drawer toggle button, Dark/Light theme toggle button, `+ ADD FOLDER` amber-outlined button, `+ UPLOAD` button, and logged-in user badge with a **POST** `Logout` button.
3. **Left Sidebar (`LIBRARY` & `FOLDERS`):**
   - `LIBRARY` section with `ALL MEDIA` item and total photo count.
   - Collapsible `FOLDERS` list showing user folders, active folder highlighted with a `3px` left amber border, and a delete icon per folder (with confirmation prompt).
   - Bottom status footer showing visible photo count (e.g., `23 PHOTOS`).
   - On screens `< 768px`, collapse the sidebar into a slide-over overlay drawer triggered by the header sidebar toggle button.
4. **Toolbar & Grid:**
   - Sub-header bar with uppercase breadcrumb (`LIBRARY > CHOOSE A FOLDER`, `LIBRARY > ALL MEDIA`, or `LIBRARY > <FOLDER_NAME>`).
   - Right controls: `FILTER MEDIA` search input (searches filename, description, and tags), tag/favourites filter selector (`ALL PHOTOS`, `FAVOURITES`, or specific tags), and sort dropdown menu (`NAME`, `DATE CREATED`, `DATE MODIFIED`, `METADATA DATE`, `SIZE` + `ASCENDING` / `DESCENDING` toggle).
   - Responsive CSS Grid (`repeat(auto-fill, minmax(210px, 1fr))` on desktop, `minmax(150px, 1fr)` on mobile) with dark/light card frames, top-left media/favourite indicator, consistent aspect-ratio JPEG thumbnail, and filename footer.
5. **Lightbox Image Viewer:**
   - Full-viewport modal overlay with top-right `X` close button and previous/next navigation buttons.
   - Bottom control bar matching reference layout:
     - `ZOOM` slider (`1.0x` to `4.0x` with live readout) + drag-to-pan when zoomed.
     - `LOUPE` slider (`1.0x` to `4.0x` magnifier lens that tracks pointer hover or touch drag on the image; includes an off/`1.0x` default so it never obstructs touch scrolling unless enabled).
     - `Rotate CCW (-90°)` button, `Rotate CW (+90°)` button, and `RESET` button.
     - Filename + collapsible/side **Info & Tags Drawer** allowing the user to view dates (`Date Added`, `Date Created`, `Date Modified`, `Metadata Date`), dimensions, file format/size, edit text `Description`, toggle `Favourite`, add/remove custom `Tags`, download original, or `Delete` the photo.

## Multimodal Input & Cross-Browser Rules
- **Never rely on a single input modality:**
  - Every action reachable by keyboard shortcut (e.g., `Esc` to close lightbox, `ArrowLeft`/`ArrowRight` to step images, `+/-` to zoom) **must** also have visible, clickable/tappable on-screen buttons and sliders.
  - Never hide essential actions (like delete, favourite, or tag editing) behind hover-only states; make them accessible on touch devices (`min-height: 44px; min-width: 44px` tap targets).
  - Support both mouse drag and single-finger touch pan when zoomed in the lightbox, without breaking page scroll when the lightbox is closed.
  - Ensure iOS Safari compatibility (`100dvh` instead of `100vh` for full-screen modals, standard image elements, `font-size: 16px` on mobile inputs to prevent auto-zoom).

## Security & Data Integrity Guardrails
- **Authentication:** Use `django.contrib.auth`. All gallery views, media downloads/previews, and JSON endpoints must require `@login_required` / `LoginRequiredMixin`.
- **Self-Service Registration:** Provide `/accounts/register/` using `UserCreationForm` (never require `/admin` to create users).
- **Logout:** Must use `<form method="post" action="{% url 'logout' %}">` with `{% csrf_token %}`.
- **Strict Ownership Isolation:** Every database query for `Folder`, `Photo`, or `Tag` must scope by `owner=request.user`. Never expose raw unauthenticated `/media/` paths if private isolation is expected—serve or validate ownership cleanly, and return `404` for objects owned by other users.
- **Upload Validation:** Enforce an allowlist of extensions (`.jpg`, `.jpeg`, `.png`, `.gif`, `.cr2`, `.nef`, `.arw`, `.dng`, `.orf`, `.rw2`, `.raf`) and verify file headers using `Pillow` or `rawpy` before saving. Reject corrupted or non-image files with clear user feedback.
- **CSRF & XSS:** Include CSRF tokens on all POST/DELETE fetch requests; never use `|safe` on user-supplied filenames, descriptions, or tags.

## Workflow & Verification Rules
1. Read `PLAN.md` at the start of every task and execute the next unchecked milestone step-by-step.
2. Run `python app/manage.py check` and `python app/manage.py test` (or run inside `app/`) after every backend or model change.
3. Keep `PLAN.md` checkboxes and the **Decision & Progress Log** up to date as milestones are completed.
4. **Mandatory History Tracking (`HISTORY.md`):** Every AI agent working on this codebase MUST update `HISTORY.md` upon every change. The log entry must document:
   - **User Directive & Intent Reflection:** What the user asked and what requirements were established.
   - **Actions Taken:** Exact details of files created, modified, or moved, along with migrations and tests executed.
   - **Architectural & Security Rationale:** Why each change was made and how it preserves system security and scalability.
   Never skip updating `HISTORY.md`. It serves as the permanent audit trail for human maintainers.