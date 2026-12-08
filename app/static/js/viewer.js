/**
 * Sane Gallery - Lightbox Viewer Script
 * Features: Zoom (1.0x-4.0x) + Drag Pan, Loupe Magnifier Lens, CCW/CW Rotation, Reset,
 * Keyboard shortcuts, Touch gestures, Metadata & Tagging drawer.
 */

const viewerGettext = (msgid) => (typeof window.gettext === 'function' ? window.gettext(msgid) : msgid);
const viewerInterpolate = (fmt, params) => {
  if (typeof window.interpolate === 'function') {
    return window.interpolate(fmt, params, true);
  }
  return fmt.replace(/%\(([^)]+)\)s/g, (_m, k) => (params && k in params ? params[k] : ''));
};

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
    this.fullResBtn = document.getElementById('lightbox-fullres-btn');
    this.statusMsg = document.getElementById('lightbox-status-msg');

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
    this.fullResState = 'idle';
    this.activeObjectUrl = null;
    this.detailPromise = null;
    this.loupeActive = false;
    this.loupeListeners = null;
    this.returnFocusElement = null;
    this.previousBodyOverflow = '';
    this.previousScrollPosition = null;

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

    if (this.fullResBtn) {
      this.fullResBtn.addEventListener('click', () => this.loadFullResolution());
    }
    if (this.downloadBtn) {
      this.downloadBtn.addEventListener('click', () => this.closeLoupe());
    }

    // Panning events
    this.initPanning();

    // Loupe pointer tracking
    this.initLoupe();

    // Keyboard navigation
    this.initKeyboard();
    this.initApplicationLifecycle();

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

    if (this.mainImg) {
      this.mainImg.addEventListener('load', () => this.updateStageTransform());
    }

    window.addEventListener('resize', () => {
      if (this.modal.classList.contains('active') && this.zoomLevel > 1.0) {
        this.updateStageTransform();
      }
    }, { passive: true });
  }

  isSelectionModeActive() {
    const mainGrid = document.getElementById('main-photo-grid');
    return Boolean(mainGrid && mainGrid.classList.contains('is-selecting'));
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
        if (this.isSelectionModeActive()) return;
        this.open(idx, card);
      });
    });
  }

  open(index, returnFocusElement = document.activeElement) {
    if (index < 0 || index >= this.photos.length) return;
    this.closeLoupe();
    if (!this.modal.classList.contains('active')) {
      this.returnFocusElement = returnFocusElement;
      this.previousBodyOverflow = document.body.style.overflow;
      this.previousScrollPosition = { x: window.scrollX, y: window.scrollY };
    }

    this.currentIndex = index;
    this.currentPhoto = this.photos[index];
    this.resetTransform();

    this.modal.classList.add('active');
    document.body.style.overflow = 'hidden';
    if (this.closeBtn) this.closeBtn.focus({ preventScroll: true });

    this.loadImage(this.currentPhoto);
  }

  close(restoreFocus = true) {
    const wasActive = this.modal.classList.contains('active');
    this.closeLoupe();
    this.modal.classList.remove('active');
    this.toggleDrawer(false);
    this.revokeObjectUrl();
    this.setFullResButtonState('idle');
    this.clearStatusMessage();
    this.isPanning = false;
    if (this.viewport) this.viewport.classList.remove('panning');
    if (this.mainImg) {
      this.mainImg.removeAttribute('src');
      this.mainImg.alt = '';
    }

    if (!wasActive) return;

    this.currentPhoto = null;
    this.currentIndex = -1;
    this.detailPromise = null;
    document.body.style.overflow = this.previousBodyOverflow;

    if (this.previousScrollPosition) {
      window.scrollTo(this.previousScrollPosition.x, this.previousScrollPosition.y);
      this.previousScrollPosition = null;
    }

    const focusTarget = this.returnFocusElement;
    this.returnFocusElement = null;
    if (
      restoreFocus &&
      focusTarget &&
      focusTarget.isConnected &&
      typeof focusTarget.focus === 'function'
    ) {
      focusTarget.focus({ preventScroll: true });
    }
  }

  prev() {
    if (this.photos.length <= 1) return;
    this.closeLoupe();
    this.currentIndex = (this.currentIndex - 1 + this.photos.length) % this.photos.length;
    this.currentPhoto = this.photos[this.currentIndex];
    this.resetTransform();
    this.loadImage(this.currentPhoto);
  }

  next() {
    if (this.photos.length <= 1) return;
    this.closeLoupe();
    this.currentIndex = (this.currentIndex + 1) % this.photos.length;
    this.currentPhoto = this.photos[this.currentIndex];
    this.resetTransform();
    this.loadImage(this.currentPhoto);
  }

  revokeObjectUrl() {
    if (this.activeObjectUrl) {
      URL.revokeObjectURL(this.activeObjectUrl);
      this.activeObjectUrl = null;
    }
  }

  clearStatusMessage() {
    if (!this.statusMsg) return;
    this.statusMsg.textContent = '';
    this.statusMsg.hidden = true;
  }

  showStatusError(message) {
    if (!this.statusMsg) return;
    this.statusMsg.textContent = message;
    this.statusMsg.hidden = false;
  }

  setFullResButtonState(state) {
    this.fullResState = state;
    if (!this.fullResBtn) return;

    this.fullResBtn.classList.remove('is-loading', 'is-active');
    if (state === 'loading') {
      this.fullResBtn.disabled = true;
      this.fullResBtn.setAttribute('aria-busy', 'true');
      this.fullResBtn.setAttribute('aria-pressed', 'false');
      this.fullResBtn.classList.add('is-loading');
      this.fullResBtn.textContent = viewerGettext('LOADING FULL-RES...');
    } else if (state === 'loaded') {
      this.fullResBtn.disabled = true;
      this.fullResBtn.setAttribute('aria-busy', 'false');
      this.fullResBtn.setAttribute('aria-pressed', 'true');
      this.fullResBtn.classList.add('is-active');
      this.fullResBtn.textContent = viewerGettext('FULL-RES ACTIVE');
    } else {
      this.fullResBtn.disabled = false;
      this.fullResBtn.setAttribute('aria-busy', 'false');
      this.fullResBtn.setAttribute('aria-pressed', 'false');
      this.fullResBtn.textContent = viewerGettext('LOAD FULL-RESOLUTION');
    }
  }

  loadImage(photo) {
    if (!photo) return;
    this.closeLoupe();
    const requestedPhotoId = photo.id;
    if (this.filenameLabel) this.filenameLabel.textContent = photo.filename;

    if (this.downloadBtn) {
      this.downloadBtn.href = `/gallery/photo/${photo.id}/download/`;
    }

    this.revokeObjectUrl();
    this.clearStatusMessage();
    this.clearOptionalMetadataFields();
    this.setFullResButtonState('idle');

    this.mainImg.src = photo.previewUrl;
    this.mainImg.alt = photo.filename;

    this.updateFavouriteUI(photo.isFavourite);

    // Fetch metadata JSON for info drawer (never fetches original image file automatically)
    this.detailPromise = fetch(`/gallery/photo/${photo.id}/data/`)
      .then(res => {
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`);
        }
        return res.json();
      })
      .then(data => {
        if (!this.currentPhoto || this.currentPhoto.id !== requestedPhotoId) {
          return null;
        }
        this.currentPhoto.originalUrl = data.original_url;
        this.currentPhoto.fileFormat = data.file_format;
        this.populateDrawer(data);

        if (data.original_url && data.original_url === photo.previewUrl) {
          this.setFullResButtonState('loaded');
        }
        return data;
      })
      .catch(err => {
        console.error('Error fetching photo data:', err);
        return null;
      });
  }

  async loadFullResolution() {
    if (!this.currentPhoto || this.fullResState === 'loading' || this.fullResState === 'loaded') {
      return;
    }

    const requestedPhotoId = this.currentPhoto.id;
    this.clearStatusMessage();
    this.setFullResButtonState('loading');

    try {
      let originalUrl = this.currentPhoto.originalUrl;
      let fileFormat = this.currentPhoto.fileFormat;

      if (!originalUrl && this.detailPromise) {
        const detailData = await this.detailPromise;
        if (!this.currentPhoto || this.currentPhoto.id !== requestedPhotoId) {
          return;
        }
        if (detailData) {
          originalUrl = detailData.original_url;
          fileFormat = detailData.file_format;
        }
      }

      if (fileFormat === 'RAW') {
        this.setFullResButtonState('error');
        this.showStatusError(viewerGettext('RAW originals cannot be rendered directly in the browser. Use Download to open the original file.'));
        return;
      }

      if (!originalUrl) {
        this.setFullResButtonState('error');
        this.showStatusError(viewerGettext('Original image URL is unavailable for this photo.'));
        return;
      }

      if (originalUrl === this.currentPhoto.previewUrl) {
        this.setFullResButtonState('loaded');
        return;
      }

      const response = await fetch(originalUrl, { credentials: 'same-origin' });
      if (!response.ok) {
        throw new Error(viewerInterpolate(viewerGettext('Unable to load full-resolution image (HTTP %(status)s).'), { status: response.status }));
      }

      const blob = await response.blob();
      if (!this.currentPhoto || this.currentPhoto.id !== requestedPhotoId || !this.modal.classList.contains('active')) {
        return;
      }

      const objectUrl = URL.createObjectURL(blob);
      await new Promise((resolve, reject) => {
        const decoder = new Image();
        decoder.onload = () => resolve();
        decoder.onerror = () => reject(new Error(viewerGettext('The original image could not be decoded by the browser.')));
        decoder.src = objectUrl;
      }).catch(err => {
        URL.revokeObjectURL(objectUrl);
        throw err;
      });

      if (!this.currentPhoto || this.currentPhoto.id !== requestedPhotoId || !this.modal.classList.contains('active')) {
        URL.revokeObjectURL(objectUrl);
        return;
      }

      this.revokeObjectUrl();
      this.activeObjectUrl = objectUrl;
      this.mainImg.src = objectUrl;

      if (this.loupeActive && this.loupeLens && this.loupeLens.classList.contains('is-visible')) {
        const safeUrl = String(objectUrl).replace(/"/g, '%22');
        this.loupeLens.style.backgroundImage = `url("${safeUrl}")`;
      }

      this.setFullResButtonState('loaded');
    } catch (err) {
      if (!this.currentPhoto || this.currentPhoto.id !== requestedPhotoId) {
        return;
      }
      this.setFullResButtonState('error');
      this.showStatusError(err && err.message ? err.message : viewerGettext('Failed to load full-resolution image.'));
    }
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
    this.closeLoupe();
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
    const level = Math.max(1.0, Math.min(4.0, val));
    if (!Number.isFinite(level)) return;
    if (level <= 1.0) {
      this.closeLoupe();
      return;
    }

    this.loupeLevel = level;
    if (this.loupeSlider) this.loupeSlider.value = level;
    if (this.loupeReadout) this.loupeReadout.textContent = `${level.toFixed(1)}x`;
    this.openLoupe();
  }

  rotate(deltaDeg) {
    this.closeLoupe();
    this.rotation = (this.rotation + deltaDeg) % 360;
    this.updateStageTransform();
  }

  resetTransform() {
    this.zoomLevel = 1.0;
    this.rotation = 0;
    this.panX = 0;
    this.panY = 0;

    if (this.zoomSlider) this.zoomSlider.value = 1.0;
    if (this.zoomReadout) this.zoomReadout.textContent = '1.0x';
    this.closeLoupe();

    this.updateStageTransform();
  }

  updateStageTransform() {
    if (!this.stage || !this.mainImg) return;

    if (this.zoomLevel <= 1.0) {
      this.mainImg.style.width = '';
      this.mainImg.style.height = '';
      this.mainImg.style.maxWidth = '';
      this.mainImg.style.maxHeight = '';
      this.stage.style.transform = `translate(${this.panX}px, ${this.panY}px) rotate(${this.rotation}deg)`;
      return;
    }

    const natW = this.mainImg.naturalWidth;
    const natH = this.mainImg.naturalHeight;
    if (natW > 0 && natH > 0) {
      const viewportW = (this.viewport && this.viewport.clientWidth) ? this.viewport.clientWidth : window.innerWidth;
      const viewportH = (this.viewport && this.viewport.clientHeight) ? this.viewport.clientHeight : window.innerHeight;
      const maxW = Math.min(window.innerWidth * 0.9, viewportW);
      const maxH = Math.min(window.innerHeight * 0.78, viewportH);
      const fitScale = Math.min(maxW / natW, maxH / natH, 1);
      const baseW = natW * fitScale;
      const baseH = natH * fitScale;

      this.mainImg.style.maxWidth = 'none';
      this.mainImg.style.maxHeight = 'none';
      this.mainImg.style.width = `${baseW * this.zoomLevel}px`;
      this.mainImg.style.height = `${baseH * this.zoomLevel}px`;
      this.stage.style.transform = `translate(${this.panX}px, ${this.panY}px) rotate(${this.rotation}deg)`;
    } else {
      this.stage.style.transform = `translate(${this.panX}px, ${this.panY}px) scale(${this.zoomLevel}) rotate(${this.rotation}deg)`;
    }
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

    this.loupeListeners = {
      mousemove: (event) => this.updateLoupeLens(event.clientX, event.clientY),
      mouseleave: () => this.hideLoupeLens(),
      touchmove: (event) => {
        if (event.touches.length === 1) {
          const touch = event.touches[0];
          this.updateLoupeLens(touch.clientX, touch.clientY);
        }
      },
      touchend: () => this.hideLoupeLens(),
      touchcancel: () => this.hideLoupeLens(),
    };
  }

  openLoupe() {
    if (this.loupeActive || !this.viewport || !this.loupeLens || !this.modal.classList.contains('active')) return;
    if (!this.loupeListeners) this.initLoupe();
    if (!this.loupeListeners) return;
    this.loupeActive = true;
    this.viewport.classList.add('loupe-active');
    this.viewport.addEventListener('mousemove', this.loupeListeners.mousemove);
    this.viewport.addEventListener('mouseleave', this.loupeListeners.mouseleave);
    this.viewport.addEventListener('touchmove', this.loupeListeners.touchmove, { passive: true });
    this.viewport.addEventListener('touchend', this.loupeListeners.touchend, { passive: true });
    this.viewport.addEventListener('touchcancel', this.loupeListeners.touchcancel, { passive: true });
  }

  closeLoupe() {
    if (this.viewport && this.loupeListeners) {
      this.viewport.removeEventListener('mousemove', this.loupeListeners.mousemove);
      this.viewport.removeEventListener('mouseleave', this.loupeListeners.mouseleave);
      this.viewport.removeEventListener('touchmove', this.loupeListeners.touchmove);
      this.viewport.removeEventListener('touchend', this.loupeListeners.touchend);
      this.viewport.removeEventListener('touchcancel', this.loupeListeners.touchcancel);
      this.viewport.classList.remove('loupe-active');
    }

    this.loupeListeners = null;
    this.loupeActive = false;
    this.loupeLevel = 1.0;
    if (this.loupeSlider) this.loupeSlider.value = 1.0;
    if (this.loupeReadout) this.loupeReadout.textContent = '1.0x';
    this.hideLoupeLens();
  }

  hideLoupeLens() {
    if (!this.loupeLens) return;
    this.loupeLens.classList.remove('is-visible');
    this.loupeLens.style.left = '';
    this.loupeLens.style.top = '';
    this.loupeLens.style.backgroundImage = '';
    this.loupeLens.style.backgroundSize = '';
    this.loupeLens.style.backgroundPosition = '';
  }

  updateLoupeLens(clientX, clientY) {
    if (!this.loupeActive || !this.modal.classList.contains('active')) {
      this.closeLoupe();
      return;
    }

    const rect = this.mainImg.getBoundingClientRect();
    if (
      rect.width <= 0 ||
      rect.height <= 0 ||
      clientX < rect.left ||
      clientX > rect.right ||
      clientY < rect.top ||
      clientY > rect.bottom
    ) {
      this.hideLoupeLens();
      return;
    }

    this.loupeLens.classList.add('is-visible');
    const lensWidth = this.loupeLens.offsetWidth || 170;
    const lensHeight = this.loupeLens.offsetHeight || 170;
    const lensX = clientX - (lensWidth / 2);
    const lensY = clientY - (lensHeight / 2);
    this.loupeLens.style.left = `${lensX}px`;
    this.loupeLens.style.top = `${lensY}px`;

    const relX = (clientX - rect.left) / rect.width;
    const relY = (clientY - rect.top) / rect.height;
    const bgWidth = rect.width * this.loupeLevel;
    const bgHeight = rect.height * this.loupeLevel;
    const bgX = -(relX * bgWidth - (lensWidth / 2));
    const bgY = -(relY * bgHeight - (lensHeight / 2));

    const safeSrc = String(this.mainImg.src).replace(/"/g, '%22');
    this.loupeLens.style.backgroundImage = `url("${safeSrc}")`;
    this.loupeLens.style.backgroundSize = `${bgWidth}px ${bgHeight}px`;
    this.loupeLens.style.backgroundPosition = `${bgX}px ${bgY}px`;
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

  initApplicationLifecycle() {
    const closeForExternalInteraction = (event) => {
      if (
        this.modal.classList.contains('active') &&
        !this.modal.contains(event.target)
      ) {
        this.close(false);
      }
    };
    document.addEventListener('click', closeForExternalInteraction, true);
    document.addEventListener('submit', closeForExternalInteraction, true);

    const closeForApplicationChange = () => this.close(false);
    window.addEventListener('popstate', closeForApplicationChange);
    window.addEventListener('pagehide', closeForApplicationChange);
    document.addEventListener('sg:photos-changed', closeForApplicationChange);
    document.addEventListener('visibilitychange', () => {
      if (document.hidden) this.closeLoupe();
    });

    if (typeof MutationObserver === 'undefined' || !document.body) return;
    const externalOverlaySelector = '.modal-backdrop.show, .mobile-menu-drawer.open, .mobile-filter-drawer.open, .sidebar.open';
    const overlayObserver = new MutationObserver((mutations) => {
      if (!this.modal.classList.contains('active')) return;
      const externalOverlayOpened = mutations.some(({ target }) => (
        !this.modal.contains(target) &&
        target.matches &&
        target.matches(externalOverlaySelector)
      ));
      if (externalOverlayOpened) this.close(false);
    });
    overlayObserver.observe(document.body, {
      attributes: true,
      attributeFilter: ['class'],
      subtree: true,
    });
  }

  toggleDrawer(forceState) {
    if (!this.infoDrawer) return;
    const shouldOpen = forceState !== undefined ? forceState : !this.infoDrawer.classList.contains('open');
    if (shouldOpen) {
      this.closeLoupe();
      this.infoDrawer.classList.add('open');
    } else {
      this.infoDrawer.classList.remove('open');
    }
  }

  setOptionalMetadataField(rowId, valId, value) {
    const rowEl = document.getElementById(rowId);
    const valEl = document.getElementById(valId);
    if (!rowEl || !valEl) return;
    const normalized = typeof value === 'string' ? value.trim() : '';
    if (normalized) {
      valEl.textContent = normalized;
      rowEl.hidden = false;
    } else {
      valEl.textContent = '';
      rowEl.hidden = true;
    }
  }

  getOptionalMetadataFieldMap() {
    return [
      ['meta-row-metadata-date', 'meta-metadata-date', 'metadata_date'],
      ['meta-row-camera-make', 'meta-camera-make', 'camera_make'],
      ['meta-row-camera-model', 'meta-camera-model', 'camera_model'],
      ['meta-row-lens-make', 'meta-lens-make', 'lens_make'],
      ['meta-row-lens-model', 'meta-lens-model', 'lens_model'],
      ['meta-row-focal-length', 'meta-focal-length', 'focal_length'],
      ['meta-row-aperture', 'meta-aperture', 'aperture'],
      ['meta-row-exposure-time', 'meta-exposure-time', 'exposure_time'],
      ['meta-row-iso-speed', 'meta-iso-speed', 'iso_speed'],
    ];
  }

  clearOptionalMetadataFields() {
    this.getOptionalMetadataFieldMap().forEach(([rowId, valId]) => {
      this.setOptionalMetadataField(rowId, valId, '');
    });
  }

  populateDrawer(data) {
    document.getElementById('meta-date-added').textContent = data.date_added || '-';
    document.getElementById('meta-date-created').textContent = data.date_created || '-';
    document.getElementById('meta-date-modified').textContent = data.date_modified || '-';
    document.getElementById('meta-format').textContent = data.file_format || '-';
    document.getElementById('meta-dimensions').textContent = data.dimensions_formatted || '-';
    document.getElementById('meta-size').textContent = data.file_size_formatted || '-';
    document.getElementById('meta-folder').textContent = data.folder_name || '-';

    this.getOptionalMetadataFieldMap().forEach(([rowId, valId, key]) => {
      this.setOptionalMetadataField(rowId, valId, data ? data[key] : '');
    });

    if (this.descInput) this.descInput.value = data.description || '';

    this.renderTags(data.tags || []);
  }

  renderTags(tags) {
    if (!this.tagsContainer) return;
    this.tagsContainer.innerHTML = '';
    tags.forEach(tagName => {
      const chip = document.createElement('div');
      chip.className = 'tag-chip';

      const labelSpan = document.createElement('span');
      labelSpan.textContent = `#${tagName}`;

      const removeBtn = document.createElement('button');
      removeBtn.type = 'button';
      removeBtn.className = 'tag-remove-btn';
      removeBtn.dataset.tag = tagName;
      removeBtn.title = viewerGettext('Remove tag');
      removeBtn.textContent = '×';
      removeBtn.addEventListener('click', () => {
        this.removeTag(tagName);
      });

      chip.appendChild(labelSpan);
      chip.appendChild(removeBtn);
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
          this.descSaveBtn.textContent = viewerGettext('SAVED!');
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
    if (confirm(viewerInterpolate(viewerGettext('Are you sure you want to delete "%(filename)s"?'), { filename: this.currentPhoto.filename }))) {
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
