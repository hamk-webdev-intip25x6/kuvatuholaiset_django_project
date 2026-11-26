/**
 * Sane Gallery - Lightbox Viewer Script
 * Features: Zoom (1.0x-4.0x) + Drag Pan, Loupe Magnifier Lens, CCW/CW Rotation, Reset,
 * Keyboard shortcuts, Touch gestures, Metadata & Tagging drawer.
 */

class LightboxViewer {
  constructor() {
    this.modal = document.getElementById('lightbox-modal');
    this.stage = document.getElementById('lightbox-image-stage');
    this.mainImg = document.getElementById('lightbox-main-img');
    this.viewport = document.getElementById('lightbox-viewport');
    this.loupeLens = document.getElementById('loupe-lens');
    this.closeBtn = document.getElementById('lightbox-close-btn');
    this.prevBtn = document.getElementById('lightbox-prev-btn');
    this.nextBtn = document.getElementById('lightbox-next-btn');

    // Bottom controls
    this.zoomSlider = document.getElementById('lightbox-zoom-slider');
    this.zoomReadout = document.getElementById('lightbox-zoom-readout');
    this.loupeSlider = document.getElementById('lightbox-loupe-slider');
    this.loupeReadout = document.getElementById('lightbox-loupe-readout');
    this.rotateCcwBtn = document.getElementById('lightbox-rotate-ccw-btn');
    this.rotateCwBtn = document.getElementById('lightbox-rotate-cw-btn');
    this.resetBtn = document.getElementById('lightbox-reset-btn');

    // Sub-bar elements
    this.filenameLabel = document.getElementById('lightbox-filename-label');
    this.favToggleBtn = document.getElementById('lightbox-fav-toggle-btn');
    this.favStarIcon = document.getElementById('lightbox-fav-star-icon');
    this.infoToggleBtn = document.getElementById('lightbox-info-toggle-btn');
    this.downloadBtn = document.getElementById('lightbox-download-btn');
    this.deleteBtn = document.getElementById('lightbox-delete-btn');

    // Info drawer
    this.infoDrawer = document.getElementById('lightbox-info-drawer');
    this.drawerCloseBtn = document.getElementById('drawer-close-btn');
    this.descInput = document.getElementById('drawer-description-input');
    this.descSaveBtn = document.getElementById('drawer-desc-save-btn');
    this.tagInput = document.getElementById('drawer-tag-input');
    this.tagAddBtn = document.getElementById('drawer-tag-add-btn');
    this.tagsContainer = document.getElementById('drawer-tags-container');

    // State
    this.photos = [];
    this.currentIndex = -1;
    this.currentPhoto = null;
    this.zoomLevel = 1.0;
    this.loupeLevel = 1.0;
    this.rotation = 0;
    this.panX = 0;
    this.panY = 0;
    this.isPanning = false;
    this.startX = 0;
    this.startY = 0;

    this.init();
  }

  init() {
    if (!this.modal) return;

    // Collect all photo cards on the page
    this.refreshPhotoList();

    // Event listeners
    if (this.closeBtn) this.closeBtn.addEventListener('click', () => this.close());
    if (this.prevBtn) this.prevBtn.addEventListener('click', () => this.prev());
    if (this.nextBtn) this.nextBtn.addEventListener('click', () => this.next());

    // Controls
    if (this.zoomSlider) {
      this.zoomSlider.addEventListener('input', (e) => {
        this.setZoom(parseFloat(e.target.value));
      });
    }

    if (this.loupeSlider) {
      this.loupeSlider.addEventListener('input', (e) => {
        this.setLoupe(parseFloat(e.target.value));
      });
    }

    if (this.rotateCcwBtn) {
      this.rotateCcwBtn.addEventListener('click', () => this.rotate(-90));
    }

    if (this.rotateCwBtn) {
      this.rotateCwBtn.addEventListener('click', () => this.rotate(90));
    }

    if (this.resetBtn) {
      this.resetBtn.addEventListener('click', () => this.resetTransform());
    }

    // Panning events
    this.initPanning();

    // Loupe pointer tracking
    this.initLoupe();

    // Keyboard navigation
    this.initKeyboard();

    // Sub-bar actions
    if (this.favToggleBtn) {
      this.favToggleBtn.addEventListener('click', () => this.toggleFavourite());
    }

    if (this.infoToggleBtn) {
      this.infoToggleBtn.addEventListener('click', () => this.toggleDrawer());
    }

    if (this.drawerCloseBtn) {
      this.drawerCloseBtn.addEventListener('click', () => this.toggleDrawer(false));
    }

    if (this.descSaveBtn) {
      this.descSaveBtn.addEventListener('click', () => this.saveDescription());
    }

    if (this.tagAddBtn) {
      this.tagAddBtn.addEventListener('click', () => this.addTag());
    }

    if (this.tagInput) {
      this.tagInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
          e.preventDefault();
          this.addTag();
        }
      });
    }

    if (this.deleteBtn) {
      this.deleteBtn.addEventListener('click', () => this.deleteCurrentPhoto());
    }
  }

  refreshPhotoList() {
    const cards = document.querySelectorAll('.photo-card');
    this.photos = Array.from(cards).map(card => ({
      id: parseInt(card.getAttribute('data-photo-id')),
      filename: card.getAttribute('data-filename'),
      previewUrl: card.getAttribute('data-preview-url'),
      isFavourite: card.getAttribute('data-favourite') === 'true',
    }));

    cards.forEach((card, idx) => {
      card.addEventListener('click', () => {
        this.open(idx);
      });
    });
  }

  open(index) {
    if (index < 0 || index >= this.photos.length) return;
    this.currentIndex = index;
    this.currentPhoto = this.photos[index];
    this.resetTransform();

    this.modal.classList.add('active');
    document.body.style.overflow = 'hidden';

    this.loadImage(this.currentPhoto);
  }

  close() {
    this.modal.classList.remove('active');
    this.toggleDrawer(false);
    document.body.style.overflow = '';
  }

  prev() {
    if (this.photos.length <= 1) return;
    this.currentIndex = (this.currentIndex - 1 + this.photos.length) % this.photos.length;
    this.currentPhoto = this.photos[this.currentIndex];
    this.resetTransform();
    this.loadImage(this.currentPhoto);
  }

  next() {
    if (this.photos.length <= 1) return;
    this.currentIndex = (this.currentIndex + 1) % this.photos.length;
    this.currentPhoto = this.photos[this.currentIndex];
    this.resetTransform();
    this.loadImage(this.currentPhoto);
  }

  loadImage(photo) {
    if (!photo) return;
    if (this.filenameLabel) this.filenameLabel.textContent = photo.filename;

    if (this.downloadBtn) {
      this.downloadBtn.href = `/gallery/photo/${photo.id}/download/`;
    }

    this.mainImg.src = photo.previewUrl;
    this.mainImg.alt = photo.filename;

    this.updateFavouriteUI(photo.isFavourite);

    // Fetch full metadata for info drawer
    fetch(`/gallery/photo/${photo.id}/data/`)
      .then(res => res.json())
      .then(data => {
        this.populateDrawer(data);
      })
      .catch(err => console.error('Error fetching photo data:', err));
  }

  updateFavouriteUI(isFav) {
    if (!this.favStarIcon || !this.favToggleBtn) return;
    if (isFav) {
      this.favToggleBtn.classList.add('active-favourite');
      this.favStarIcon.setAttribute('fill', 'currentColor');
    } else {
      this.favToggleBtn.classList.remove('active-favourite');
      this.favStarIcon.setAttribute('fill', 'none');
    }
    if (this.currentPhoto) {
      this.currentPhoto.isFavourite = isFav;
      const card = document.querySelector(`.photo-card[data-photo-id="${this.currentPhoto.id}"]`);
      if (card) {
        card.setAttribute('data-favourite', isFav ? 'true' : 'false');
        
        // Update quick favourite button on thumbnail card
        const favBtn = card.querySelector('.photo-card-fav-btn');
        if (favBtn) {
          favBtn.classList.toggle('active', isFav);
          const star = favBtn.querySelector('.photo-card-fav-star');
          if (star) star.setAttribute('fill', isFav ? 'currentColor' : 'none');
          favBtn.setAttribute('title', isFav ? 'Remove from favourites' : 'Add to favourites');
          favBtn.setAttribute('aria-label', isFav ? 'Remove from favourites' : 'Add to favourites');
        }

        // Keep legacy badge in sync if present
        let favBadge = card.querySelector('.photo-card-favourite-badge');
        if (isFav && !favBadge) {
          favBadge = document.createElement('div');
          favBadge.className = 'photo-card-favourite-badge';
          favBadge.innerHTML = `<svg width="12" height="12" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" stroke-width="2"><polygon points="12 2 15.09 8.26 22 9.27 17 14.14 18.18 21.02 12 17.77 5.82 21.02 7 14.14 2 9.27 8.91 8.26 12 2"></polygon></svg>`;
          card.querySelector('.photo-card-thumb-wrap').appendChild(favBadge);
        } else if (!isFav && favBadge) {
          favBadge.remove();
        }

        // Update tab favourites count if visible
        const favCountEl = document.getElementById('tab-fav-count');
        if (favCountEl) {
          let currentCount = parseInt(favCountEl.textContent, 10) || 0;
          favCountEl.textContent = isFav ? currentCount + 1 : Math.max(0, currentCount - 1);
        }
      }
    }
  }

  setZoom(val) {
    this.zoomLevel = Math.max(1.0, Math.min(4.0, val));
    if (this.zoomSlider) this.zoomSlider.value = this.zoomLevel;
    if (this.zoomReadout) this.zoomReadout.textContent = `${this.zoomLevel.toFixed(1)}x`;

    if (this.zoomLevel === 1.0) {
      this.panX = 0;
      this.panY = 0;
    }
    this.updateStageTransform();
  }

  setLoupe(val) {
    this.loupeLevel = Math.max(1.0, Math.min(4.0, val));
    if (this.loupeSlider) this.loupeSlider.value = this.loupeLevel;
    if (this.loupeReadout) this.loupeReadout.textContent = `${this.loupeLevel.toFixed(1)}x`;

    if (this.loupeLevel <= 1.0) {
      this.loupeLens.style.display = 'none';
    }
  }

  rotate(deltaDeg) {
    this.rotation = (this.rotation + deltaDeg) % 360;
    this.updateStageTransform();
  }

  resetTransform() {
    this.zoomLevel = 1.0;
    this.loupeLevel = 1.0;
    this.rotation = 0;
    this.panX = 0;
    this.panY = 0;

    if (this.zoomSlider) this.zoomSlider.value = 1.0;
    if (this.zoomReadout) this.zoomReadout.textContent = '1.0x';
    if (this.loupeSlider) this.loupeSlider.value = 1.0;
    if (this.loupeReadout) this.loupeReadout.textContent = '1.0x';
    if (this.loupeLens) this.loupeLens.style.display = 'none';

    this.updateStageTransform();
  }

  updateStageTransform() {
    if (!this.stage) return;
    this.stage.style.transform = `translate(${this.panX}px, ${this.panY}px) scale(${this.zoomLevel}) rotate(${this.rotation}deg)`;
  }

  initPanning() {
    if (!this.viewport) return;

    // Mouse drag
    this.viewport.addEventListener('mousedown', (e) => {
      if (this.zoomLevel <= 1.0 || e.target === this.closeBtn || this.loupeLevel > 1.0) return;
      this.isPanning = true;
      this.startX = e.clientX - this.panX;
      this.startY = e.clientY - this.panY;
      this.viewport.classList.add('panning');
      e.preventDefault();
    });

    window.addEventListener('mousemove', (e) => {
      if (!this.isPanning) return;
      this.panX = e.clientX - this.startX;
      this.panY = e.clientY - this.startY;
      this.updateStageTransform();
    });

    window.addEventListener('mouseup', () => {
      if (this.isPanning) {
        this.isPanning = false;
        this.viewport.classList.remove('panning');
      }
    });

    // Touch gesture pan
    this.viewport.addEventListener('touchstart', (e) => {
      if (this.zoomLevel <= 1.0 || e.touches.length !== 1 || this.loupeLevel > 1.0) return;
      this.isPanning = true;
      const touch = e.touches[0];
      this.startX = touch.clientX - this.panX;
      this.startY = touch.clientY - this.panY;
    }, { passive: true });

    this.viewport.addEventListener('touchmove', (e) => {
      if (!this.isPanning || e.touches.length !== 1) return;
      const touch = e.touches[0];
      this.panX = touch.clientX - this.startX;
      this.panY = touch.clientY - this.startY;
      this.updateStageTransform();
    }, { passive: true });

    this.viewport.addEventListener('touchend', () => {
      this.isPanning = false;
    });
  }

  initLoupe() {
    if (!this.viewport || !this.loupeLens) return;

    const handlePointerMove = (clientX, clientY) => {
      if (this.loupeLevel <= 1.0) {
        this.loupeLens.style.display = 'none';
        return;
      }

      const rect = this.mainImg.getBoundingClientRect();
      if (
        clientX < rect.left ||
        clientX > rect.right ||
        clientY < rect.top ||
        clientY > rect.bottom
      ) {
        this.loupeLens.style.display = 'none';
        return;
      }

      this.loupeLens.style.display = 'block';

      const lensWidth = this.loupeLens.offsetWidth || 170;
      const lensHeight = this.loupeLens.offsetHeight || 170;

      // Position lens center over cursor
      const lensX = clientX - (lensWidth / 2);
      const lensY = clientY - (lensHeight / 2);
      this.loupeLens.style.left = `${lensX}px`;
      this.loupeLens.style.top = `${lensY}px`;

      // Calculate relative position within the image
      const relX = (clientX - rect.left) / rect.width;
      const relY = (clientY - rect.top) / rect.height;

      // Set magnified background image
      const bgWidth = rect.width * this.loupeLevel;
      const bgHeight = rect.height * this.loupeLevel;
      const bgX = -(relX * bgWidth - (lensWidth / 2));
      const bgY = -(relY * bgHeight - (lensHeight / 2));

      this.loupeLens.style.backgroundImage = `url('${this.mainImg.src}')`;
      this.loupeLens.style.backgroundSize = `${bgWidth}px ${bgHeight}px`;
      this.loupeLens.style.backgroundPosition = `${bgX}px ${bgY}px`;
    };

    this.viewport.addEventListener('mousemove', (e) => {
      handlePointerMove(e.clientX, e.clientY);
    });

    this.viewport.addEventListener('mouseleave', () => {
      this.loupeLens.style.display = 'none';
    });

    this.viewport.addEventListener('touchmove', (e) => {
      if (this.loupeLevel > 1.0 && e.touches.length === 1) {
        const touch = e.touches[0];
        handlePointerMove(touch.clientX, touch.clientY);
      }
    }, { passive: true });
  }

  initKeyboard() {
    document.addEventListener('keydown', (e) => {
      if (!this.modal.classList.contains('active')) return;
      // Don't intercept typing in inputs
      if (['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) return;

      switch (e.key) {
        case 'Escape':
          this.close();
          break;
        case 'ArrowLeft':
          this.prev();
          break;
        case 'ArrowRight':
          this.next();
          break;
        case '+':
        case '=':
          this.setZoom(this.zoomLevel + 0.5);
          break;
        case '-':
        case '_':
          this.setZoom(this.zoomLevel - 0.5);
          break;
        case '0':
          this.resetTransform();
          break;
        case 'r':
        case 'R':
          this.rotate(90);
          break;
        case 'f':
        case 'F':
          this.toggleFavourite();
          break;
        case 'i':
        case 'I':
          this.toggleDrawer();
          break;
      }
    });
  }

  toggleDrawer(forceState) {
    if (!this.infoDrawer) return;
    const shouldOpen = forceState !== undefined ? forceState : !this.infoDrawer.classList.contains('open');
    if (shouldOpen) {
      this.infoDrawer.classList.add('open');
    } else {
      this.infoDrawer.classList.remove('open');
    }
  }

  populateDrawer(data) {
    document.getElementById('meta-date-added').textContent = data.date_added || '-';
    document.getElementById('meta-date-created').textContent = data.date_created || '-';
    document.getElementById('meta-date-modified').textContent = data.date_modified || '-';
    document.getElementById('meta-metadata-date').textContent = data.metadata_date || 'None';
    document.getElementById('meta-format').textContent = data.file_format || '-';
    document.getElementById('meta-dimensions').textContent = data.dimensions_formatted || '-';
    document.getElementById('meta-size').textContent = data.file_size_formatted || '-';
    document.getElementById('meta-folder').textContent = data.folder_name || '-';

    if (this.descInput) this.descInput.value = data.description || '';

    this.renderTags(data.tags || []);
  }

  renderTags(tags) {
    if (!this.tagsContainer) return;
    this.tagsContainer.innerHTML = '';
    tags.forEach(tagName => {
      const chip = document.createElement('div');
      chip.className = 'tag-chip';
      chip.innerHTML = `
        <span>#${tagName}</span>
        <button type="button" class="tag-remove-btn" data-tag="${tagName}" title="Remove tag">×</button>
      `;
      chip.querySelector('.tag-remove-btn').addEventListener('click', () => {
        this.removeTag(tagName);
      });
      this.tagsContainer.appendChild(chip);
    });
  }

  addTag() {
    if (!this.tagInput || !this.currentPhoto) return;
    const newTag = this.tagInput.value.trim().toLowerCase();
    if (!newTag) return;

    // Get existing tags
    const existingTags = Array.from(this.tagsContainer.querySelectorAll('.tag-chip span'))
      .map(el => el.textContent.replace('#', '').trim());

    if (!existingTags.includes(newTag)) {
      existingTags.push(newTag);
      this.updateTagsOnServer(existingTags);
    }
    this.tagInput.value = '';
  }

  removeTag(tagToRemove) {
    if (!this.currentPhoto) return;
    const existingTags = Array.from(this.tagsContainer.querySelectorAll('.tag-chip span'))
      .map(el => el.textContent.replace('#', '').trim())
      .filter(t => t !== tagToRemove);

    this.updateTagsOnServer(existingTags);
  }

  updateTagsOnServer(tagList) {
    const formData = new FormData();
    formData.append('description', this.descInput ? this.descInput.value : '');
    formData.append('tags', tagList.join(','));

    fetch(`/gallery/photo/${this.currentPhoto.id}/update/`, {
      method: 'POST',
      headers: {
        'X-CSRFToken': (window.getCsrfToken ? window.getCsrfToken() : ''),
        'X-Requested-With': 'XMLHttpRequest',
      },
      body: formData,
    })
    .then(res => res.json())
    .then(data => {
      if (data.success) {
        this.renderTags(data.tags);
      }
    })
    .catch(err => console.error('Failed to update tags:', err));
  }

  saveDescription() {
    if (!this.currentPhoto) return;
    const existingTags = Array.from(this.tagsContainer.querySelectorAll('.tag-chip span'))
      .map(el => el.textContent.replace('#', '').trim());

    const formData = new FormData();
    formData.append('description', this.descInput ? this.descInput.value.trim() : '');
    formData.append('tags', existingTags.join(','));

    fetch(`/gallery/photo/${this.currentPhoto.id}/update/`, {
      method: 'POST',
      headers: {
        'X-CSRFToken': (window.getCsrfToken ? window.getCsrfToken() : ''),
        'X-Requested-With': 'XMLHttpRequest',
      },
      body: formData,
    })
    .then(res => res.json())
    .then(data => {
      if (data.success) {
        if (this.descSaveBtn) {
          const origText = this.descSaveBtn.textContent;
          this.descSaveBtn.textContent = 'SAVED!';
          setTimeout(() => { this.descSaveBtn.textContent = origText; }, 1500);
        }
      }
    })
    .catch(err => console.error('Failed to save description:', err));
  }

  toggleFavourite() {
    if (!this.currentPhoto) return;
    fetch(`/gallery/photo/${this.currentPhoto.id}/favourite/`, {
      method: 'POST',
      headers: {
        'X-CSRFToken': (window.getCsrfToken ? window.getCsrfToken() : ''),
        'X-Requested-With': 'XMLHttpRequest',
      }
    })
    .then(res => res.json())
    .then(data => {
      if (data.success) {
        this.updateFavouriteUI(data.is_favourite);
      }
    })
    .catch(err => console.error('Failed to toggle favourite:', err));
  }

  deleteCurrentPhoto() {
    if (!this.currentPhoto) return;
    if (confirm(`Are you sure you want to delete "${this.currentPhoto.filename}"?`)) {
      fetch(`/gallery/photo/${this.currentPhoto.id}/delete/`, {
        method: 'POST',
        headers: {
          'X-CSRFToken': (window.getCsrfToken ? window.getCsrfToken() : ''),
          'X-Requested-With': 'XMLHttpRequest',
        }
      })
      .then(res => res.json())
      .then(data => {
        if (data.success) {
          window.location.reload();
        }
      })
      .catch(err => console.error('Failed to delete photo:', err));
    }
  }
}

// Instantiate viewer
document.addEventListener('DOMContentLoaded', () => {
  window.sgViewer = new LightboxViewer();
});
