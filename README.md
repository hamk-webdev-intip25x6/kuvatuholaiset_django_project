# Sane Gallery (Web Edition)

A responsive, multi-user Django photo gallery for organizing, searching, and viewing JPEG, PNG, GIF, and camera RAW images. It includes nested folders, tags and favourites, EXIF metadata, private per-user media storage, and an interactive lightbox.

---

## Architecture & Database Schema

### Entity-Relationship Diagram (ERD)

The diagram reflects the current Django models. File fields store a storage key in the database; the file contents live in the configured storage backend. Django creates the join tables for the many-to-many relationships shown here.

```mermaid
erDiagram
    User ||--o| UserPreference : "has"
    User ||--o| UserProfile : "has"
    User ||--o{ Folder : "owns"
    User ||--o{ Photo : "owns"
    User ||--o{ Tag : "owns"
    Folder |o--o{ Folder : "parent / children"
    Folder |o--o{ Photo : "contains"
    Photo }o--o{ Tag : "tagged with"
    User }o--o{ AuthGroup : "member of"
    User }o--o{ AuthPermission : "has"
    AuthGroup }o--o{ AuthPermission : "grants"
    AuthContentType ||--o{ AuthPermission : "describes"

    User {
        bigint id PK
        string username UK "max 25"
        string password "hashed"
        datetime last_login "nullable"
        boolean is_superuser
        boolean is_staff
        boolean is_active
        datetime date_joined
    }

    UserPreference {
        bigint id PK
        bigint user_id FK "unique"
        string theme "dark or light"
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
        string tree_path "materialized path"
        datetime created_at
        datetime updated_at
    }

    Tag {
        bigint id PK
        bigint owner_id FK
        string name "max 100; unique per owner"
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
        string camera_make
        string camera_model
        string lens_make
        string lens_model
        string focal_length
        string aperture
        string exposure_time
        string iso_speed
    }

    AuthGroup {
        bigint id PK
        string name UK
    }

    AuthPermission {
        bigint id PK
        string name
        bigint content_type_id FK
        string codename
    }

    AuthContentType {
        bigint id PK
        string app_label
        string model
    }
```

`Folder.parent` is protected from deletion while children exist. Folder depth is limited to 10; `tree_path` supports descendant queries. `Photo.folder` is optional, and each user’s root folder names and sibling folder names are unique case-insensitively. A photo can have multiple tags, and tags are owned by one user.

---

## Features

1. **Accounts & Tenant Isolation:**
   - Username/password registration at `/accounts/register/` and login at `/accounts/login/`; the custom user model has no email field.
   - POST-only logout with CSRF protection, plus account settings for changing username/password, managing a profile picture, and deleting the account.
   - All gallery data and media access are scoped to the owning user.
   - UUID-based per-user paths separate originals, thumbnails, previews, and profile pictures. Development uses local storage by default; production uses Azure Blob Storage.

2. **Folders, Search & Photo Management:**
   - Nested folders support up to 10 levels, with case-insensitive unique sibling names, descendant counts, and folder-scoped or descendant-scoped search.
   - Search supports multiple terms with “includes all” and “includes one” matching across filenames, descriptions, and tags; photo results are paginated and matching folders are shown alongside them.
   - Filter by favourites or tags, sort by name, date created, date modified, metadata date, or size in either direction, and select photos for bulk move or delete.
   - Edit descriptions and tags, toggle favourites, download originals, and delete photos.

3. **Image & Camera RAW Pipeline:**
   - Supports **JPEG, PNG, GIF**, and Camera RAW formats: **.CR2, .NEF, .ARW, .DNG, .ORF, .RW2, .RAF**.
   - Per submission: at most **30 files**, **50 MiB per file**, and **300 MiB total**. GIFs additionally have 25 MiB, 4096-pixel dimension, 500-frame, and 150-million decoded-pixel limits.
   - Decodes RAW sensors using `rawpy` and `numpy`, applies EXIF orientation, and records capture time and camera/lens metadata when available.
   - JPEG previews are generated at up to `1920x1920`; grid thumbnails are up to `400x400`. GIFs retain animation in the lightbox and use a static JPEG thumbnail instead of a preview.
   - Originals are retained. Deleting a photo or account removes associated objects through the configured storage backend.

4. **Studio UI, Viewer & Localization:**
   - Sage-green visual identity with dark/light themes. Authenticated users’ theme choice is saved to their account; anonymous visitors’ choice is stored in browser `localStorage`.
   - Responsive sidebar and mobile navigation, accessible selection controls, and a mobile filter drawer.
   - Lightbox supports zoom/pan, loupe, rotation, animated GIFs, metadata/tags, and on-demand full-resolution image loading.
   - Interface translations are available in English, Finnish, and Swedish.

5. **Application Structure & Deployment:**
   - Dedicated `app/` Django project directory containing `manage.py`, `config/`, `apps/`, `templates/`, and `static/`.
   - Domain apps live in `app/apps/accounts` and `app/apps/gallery`; settings are split into base, development, and production modules.
   - SQLite and local media storage are used for development. Production settings support PostgreSQL, Azure Blob Storage for media, and WhiteNoise for collected static assets.
   - Dependencies are split across `requirements/base.txt`, `development.txt`, and `production.txt`.

---

## Getting Started

### 1. Requirements & Dependencies
- Python 3.10+
- Django 5.x
- Pillow, rawpy, numpy, exifread

From the repository root, install development dependencies:
```bash
pip install -r requirements.txt
```
This installs `requirements/development.txt` via the root requirements file.

### 2. Environment Configuration
Copy the template `.env.example` to `.env` for local development:
```bash
cp .env.example .env
```
The checked-in values are for local development only; set a unique secret key and configure production settings through environment variables or Azure Key Vault.

### 3. Database Migrations
Run Django management commands from the `app/` subdirectory (or pass `app/manage.py` from the repository root):
```bash
cd app
python manage.py migrate
```

### 4. Seed Demo Data (Optional)
Populate the database with sample folders and generated photos:
```bash
python manage.py seed_demo
```
This command creates `demo` / `demo1234` and `admin` / `admin1234` superuser accounts. Use it only in a local development database; never use these credentials in a deployed environment.

### 5. Run Development Server
```bash
python manage.py runserver 127.0.0.1:8000
```
Visit `http://127.0.0.1:8000/` in your browser.

### 6. Production Configuration
Set `DJANGO_SETTINGS_MODULE=config.settings.production`, provide a strong `SECRET_KEY` and `ALLOWED_HOSTS`, and configure the database and Azure Blob Storage environment variables documented in `.env.example`. Production uses PostgreSQL when `DB_NAME` is set and Azure Blob Storage for user media. Collect static files with `python app/manage.py collectstatic --noinput`; the Azure App Service catalog-compilation command below also runs migrations and collects static assets.

### 7. Azure App Service Translation Catalogs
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
