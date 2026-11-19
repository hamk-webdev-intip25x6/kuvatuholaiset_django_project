# Sane Gallery (Web Edition)

A high-performance, responsive Django web photo gallery application modeled after a professional dark/light studio interface. Supports multi-user isolation, folder hierarchy, multi-file uploads (JPEG, PNG, GIF, and camera RAW), automatic thumbnail & web preview generation, metadata/EXIF tracking, live search, multi-field sorting, and an interactive Lightbox viewer with zoom, loupe magnifier, and rotation controls.

---

## Architecture & Database Schema

### Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    User ||--o{ Folder : "owns"
    User ||--o{ Photo : "owns"
    User ||--o{ Tag : "owns"
    Folder ||--o{ Photo : "contains"
    Photo }o--o{ Tag : "tagged with"

    User {
        int id PK
        string username
        string email
        string password
    }

    Folder {
        int id PK
        int owner_id FK
        string name
        datetime created_at
        datetime updated_at
    }

    Tag {
        int id PK
        int owner_id FK
        string name
        datetime created_at
    }

    Photo {
        int id PK
        int owner_id FK
        int folder_id FK
        file original_file
        file preview_image
        file thumbnail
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
        datetime metadata_date
    }
```

---

## Features

1. **Authentication & Multi-Tenant Isolation:**
   - User registration at `/accounts/register/` and login at `/accounts/login/`.
   - POST-only logout with CSRF protection.
   - Strict object-level ownership: users cannot view, edit, download, or query another user's folders, photos, or tags.
   - Protected media serving: media files are checked against user ownership before streaming.

2. **Image & Camera RAW Pipeline:**
   - Supports **JPEG, PNG, GIF**, and Camera RAW formats: **.CR2, .NEF, .ARW, .DNG, .ORF, .RW2, .RAF**.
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
- Pillow
- rawpy
- numpy

Install dependencies:
```bash
pip install -r requirements.txt
```

### 2. Database Migrations
```bash
python manage.py migrate
```

### 3. Seed Demo Data (Optional)
Populate the database with a test user (`demo` / `demo1234`), sample folders (`jpgs`, `NEWCARPIX`), and 23 photos matching the reference screenshots:
```bash
python manage.py seed_demo
```

### 4. Run Development Server
```bash
python manage.py runserver 127.0.0.1:8000
```
Visit `http://127.0.0.1:8000/` in your browser.

---

## Running Automated Tests
Run the test suite covering authentication, multi-tenant isolation, uploads, RAW conversion, image transforms, search, and sorting:
```bash
python manage.py test
```
Ran 23 tests: **OK (100% Pass)**.
