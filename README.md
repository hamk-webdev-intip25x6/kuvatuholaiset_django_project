# Sane Gallery (Web Edition)

A high-performance, responsive Django web photo gallery application modeled after a professional dark/light studio interface. Supports multi-user isolation, folder hierarchy, multi-file uploads (JPEG, PNG, GIF, and camera RAW), automatic thumbnail & web preview generation, metadata/EXIF tracking, live search, multi-field sorting, and an interactive Lightbox viewer with zoom, loupe magnifier, and rotation controls.

---

## Architecture & Database Schema

### Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    User ||--o| UserPreference : "has"
    User ||--o| UserProfile : "has"
    User ||--o{ Folder : "owns"
    User ||--o{ Photo : "owns"
    User ||--o{ Tag : "owns"
    Folder |o--o{ Folder : "parent of"
    Folder |o--o{ Photo : "contains"
    Photo }o--o{ Tag : "tagged with"

    User {
        bigint id PK
        string username
        string password
    }

    UserPreference {
        bigint id PK
        bigint user_id FK "unique"
        string theme
        datetime updated_at
    }

    UserProfile {
        bigint id PK
        bigint user_id FK "unique"
        file profile_picture "nullable"
        datetime updated_at
    }

    Folder {
        bigint id PK
        bigint owner_id FK
        bigint parent_id FK "nullable"
        string name
        datetime created_at
        datetime updated_at
    }

    Tag {
        bigint id PK
        bigint owner_id FK
        string name
        datetime created_at
    }

    Photo {
        bigint id PK
        bigint owner_id FK
        bigint folder_id FK "nullable"
        file original_file
        file preview_image "nullable"
        file thumbnail "nullable"
        string original_filename
        string file_format
        bigint file_size
        int width
        int height
        text description
        boolean is_favourite
        datetime date_added
        datetime date_modified
        datetime date_created
        datetime metadata_date "nullable"
    }
```

---

## Features

1. **Authentication & Multi-Tenant Isolation:**
   - User registration at `/accounts/register/` and login at `/accounts/login/`.
   - POST-only logout with CSRF protection.
   - Strict object-level ownership: users cannot view, edit, download, or query another user's folders, photos, or tags.
   - **Dynamic UUID-Partitioned Media Storage:** Media files are partitioned per user (`media/users/<user_id>/...`) using cryptographically secure random UUID tokens to prevent URL sniffing and filesystem collisions.
   - **Hardened Protected Media Serving:** Fast $O(1)$ partition isolation, path traversal guards, and database ownership verification before serving media files.

2. **Scalable Folder Structure & Service Architecture:**
   - Dedicated `app/` Django project directory containing `manage.py`, `config/`, `apps/`, `templates/`, and `static/`.
   - Scalable `app/apps/` directory housing domain modules (`app/apps/accounts`, `app/apps/gallery`).
   - Modular settings (`app/config/settings/base.py`, `development.py`, `production.py`) for local development and hardened Azure cloud deployment.
   - Dedicated service layer (`app/apps/gallery/services/` for `image_processor.py` and `storage_service.py`).
   - Split dependencies at the repository root (`requirements/base.txt`, `development.txt`, `production.txt`).
   - Permanent agent change tracking via `HISTORY.md`.

2. **Image & Camera RAW Pipeline:**
   - Supports **JPEG, PNG, GIF**, and Camera RAW formats: **.CR2, .NEF, .ARW, .DNG, .ORF, .RW2, .RAF**.
   - Per-upload limits: at most **30 files**, **50 MB per image**, and **300 MB total**; these limits apply to each upload submission, not the user's library.
   - Decodes RAW sensors using `rawpy` and `numpy`.
   - Normalizes orientation via `ImageOps.exif_transpose()`.
   - Extracts EXIF `DateTimeOriginal` / `DateTimeDigitized` into `metadata_date`.
   - Automatically generates web previews (max `1920x1920`) and thumbnails (max `400x400`) while preserving original uncompressed files.
   - Cascade cleanup: deleting photos or folders removes associated files from disk automatically.

3. **Studio UI Shell & Parity:**
   - Dark mode (default) and Light mode theme toggle with `localStorage` persistence.
   - Header with `SG` badge, search bar, `+ ADD FOLDER`, `+ UPLOAD`, and user profile actions.
   - Left sidebar with `ALL MEDIA` summary, collapsible `FOLDERS` list with active left amber border, delete folder button, and item counter.
   - Mobile responsive drawer slide-over layout (`< 768px`).

4. **Search, Filtering & Sorting:**
   - Search across filename, description, and tags with query persistence.
   - Quick filter by `FAVOURITES`.
   - Dropdown menu sorting by:
     - `NAME`
     - `DATE CREATED`
     - `DATE MODIFIED`
     - `METADATA DATE`
     - `SIZE`
     - `ASCENDING` / `DESCENDING` toggle.

5. **Interactive Lightbox Viewer:**
   - Full-viewport modal with keyboard shortcuts (`Esc`, `←`, `→`, `+`, `-`, `0`, `R`, `F`, `I`).
   - `ZOOM` slider (`1.0x` - `4.0x`) with drag-to-pan and touch gesture support.
   - `LOUPE` magnifier lens slider (`1.0x` - `4.0x`) that tracks cursor/touch pointer.
   - Counter-Clockwise (`-90°`) and Clockwise (`+90°`) image rotation with `RESET` button.
   - Slide-out Metadata & Tagging drawer allowing live edits of description and tags.

---

## Getting Started

### 1. Requirements & Dependencies
- Python 3.10+
- Django 5.x
- Pillow, rawpy, numpy, exifread

Install development dependencies:
```bash
pip install -r requirements.txt
```
*(Or install modular requirements directly: `pip install -r requirements/development.txt` or `requirements/production.txt`)*

### 2. Environment Configuration
Copy the template `.env.example` to `.env` and set your preferred settings:
```bash
cp .env.example .env
```

### 3. Database Migrations
Run Django management commands from the `app/` subdirectory (or pass `app/manage.py` from the repository root):
```bash
cd app
python manage.py migrate
```

### 4. Seed Demo Data (Optional)
Populate the database with a test user (`demo` / `demo1234`), sample folders (`jpgs`, `NEWCARPIX`), and photos matching the reference screenshots:
```bash
python manage.py seed_demo
```

### 5. Run Development Server
```bash
python manage.py runserver 127.0.0.1:8000
```
Visit `http://127.0.0.1:8000/` in your browser.

### 6. Azure App Service Translation Catalogs
The Finnish and Swedish `.po` source catalogs are compiled into `.mo` files during builds. For Azure App Service Oryx, include the compiler in the `POST_BUILD_COMMAND` App Setting before migrations and static collection:
```bash
python app/compile_locales.py && DJANGO_SETTINGS_MODULE=config.settings.production python app/manage.py migrate --noinput && DJANGO_SETTINGS_MODULE=config.settings.production python app/manage.py collectstatic --noinput
```
Keep `SCM_DO_BUILD_DURING_DEPLOYMENT=true` enabled so Oryx runs the post-build command on deployment. The compiled `.mo` files are generated artifacts and are intentionally not committed.

---

## Running Automated Tests
Run the test suite covering authentication, multi-tenant isolation, uploads, RAW conversion, image transforms, search, sorting, UUID user partitioning, and path traversal defenses (from `app/`):
```bash
cd app
python manage.py test
```
Or from the repository root:
```bash
python app/manage.py test
```
