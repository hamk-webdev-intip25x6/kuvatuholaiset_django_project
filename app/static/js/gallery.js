/**
 * Sane Gallery - Main UI & Interaction Script
 */

const sgGettext = (msgid) => (typeof window.gettext === 'function' ? window.gettext(msgid) : msgid);
const sgNgettext = (singular, plural, count) => (
  typeof window.ngettext === 'function'
    ? window.ngettext(singular, plural, count)
    : (count === 1 ? singular : plural)
);
const sgInterpolate = (fmt, params) => {
  if (typeof window.interpolate === 'function') {
    return window.interpolate(fmt, params, true);
  }
  return fmt.replace(/%\(([^)]+)\)s/g, (_m, k) => (params && k in params ? params[k] : ''));
};

document.addEventListener('DOMContentLoaded', () => {
  initTheme();
  initPendingToast();
  initSidebar();
  initBreadcrumbScroll();
  initMobileMenu();
  initQuickFavourites();
  initPhotoSelection();
  initSortDropdown();
  initSearch();
  initMobileFilterDrawer();
  initModals();
  initFolderActions();
  initUploadForm();
});

/* ==========================================================================
   Breadcrumb Horizontal Auto-Scroll & Pointer Drag-to-Scroll
   ========================================================================== */
function initBreadcrumbScroll() {
  const trail = document.querySelector('.breadcrumb-trail');
  if (!trail) {
    return;
  }

  let userScrolled = false;
  let programmaticScroll = false;

  const updateScrollableState = () => {
    trail.classList.toggle('is-scrollable', trail.scrollWidth > trail.clientWidth);
  };

  const scrollToCurrent = () => {
    updateScrollableState();
    if (userScrolled || trail.scrollWidth <= trail.clientWidth) {
      return;
    }

    const current = trail.querySelector('.breadcrumb-current');
    programmaticScroll = true;
    if (!current) {
      trail.scrollLeft = trail.scrollWidth - trail.clientWidth;
    } else {
      const trailRect = trail.getBoundingClientRect();
      const currentRect = current.getBoundingClientRect();
      if (currentRect.width <= trail.clientWidth) {
        trail.scrollLeft = trail.scrollWidth - trail.clientWidth;
      } else {
        trail.scrollLeft = Math.max(0, trail.scrollLeft + (currentRect.left - trailRect.left) - 8);
      }
    }
    requestAnimationFrame(() => {
      programmaticScroll = false;
    });
  };

  trail.addEventListener('scroll', () => {
    if (!programmaticScroll) {
      userScrolled = true;
    }
  }, { passive: true });

  // Prevent native anchor ghost-drag from hijacking horizontal drag scrolling
  trail.addEventListener('dragstart', (e) => {
    e.preventDefault();
  });

  // Pointer/mouse drag-to-scroll (leave native touch scrolling untouched)
  let isPointerDown = false;
  let didDrag = false;
  let startX = 0;
  let startScrollLeft = 0;

  trail.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'touch' || e.button !== 0 || trail.scrollWidth <= trail.clientWidth) {
      return;
    }
    isPointerDown = true;
    didDrag = false;
    startX = e.clientX;
    startScrollLeft = trail.scrollLeft;
  });

  window.addEventListener('pointermove', (e) => {
    if (!isPointerDown) {
      return;
    }
    const dx = e.clientX - startX;
    if (!didDrag && Math.abs(dx) > 4) {
      didDrag = true;
      trail.classList.add('is-dragging');
    }
    if (didDrag) {
      trail.scrollLeft = startScrollLeft - dx;
    }
  });

  const endPointerDrag = () => {
    if (!isPointerDown) {
      return;
    }
    isPointerDown = false;
    trail.classList.remove('is-dragging');
    if (didDrag) {
      setTimeout(() => {
        didDrag = false;
      }, 0);
    }
  };

  window.addEventListener('pointerup', endPointerDrag);
  window.addEventListener('pointercancel', endPointerDrag);

  trail.addEventListener('click', (e) => {
    if (didDrag) {
      e.preventDefault();
      e.stopPropagation();
      didDrag = false;
    }
  }, true);

  scrollToCurrent();
  window.addEventListener('load', scrollToCurrent, { once: true });
  window.addEventListener('resize', updateScrollableState, { passive: true });
}

/* ==========================================================================
   CSRF Helper
   ========================================================================== */
function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== '') {
    const cookies = document.cookie.split(';');
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === (name + '=')) {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

function getCsrfToken() {
  const cookieToken = getCookie('csrftoken');
  if (cookieToken) {
    return cookieToken;
  }
  const domInput = document.querySelector('input[name="csrfmiddlewaretoken"]');
  return domInput ? domInput.value : '';
}

window.getCsrfToken = getCsrfToken;

/* ==========================================================================
   Toast Notifications
   ========================================================================== */
function showToast(message, type = 'info') {
  if (!message) return;
  let container = document.getElementById('toast-container');
  if (!container) {
    container = document.createElement('div');
    container.className = 'toast-container';
    container.id = 'toast-container';
    document.body.appendChild(container);
  }

  const toast = document.createElement('div');
  toast.className = `toast toast-${type}`;
  toast.setAttribute('role', type === 'error' ? 'alert' : 'status');

  const textSpan = document.createElement('span');
  textSpan.textContent = message;

  const dismissBtn = document.createElement('button');
  dismissBtn.type = 'button';
  dismissBtn.className = 'tag-remove-btn';
  dismissBtn.setAttribute('aria-label', 'Dismiss notification');
  dismissBtn.textContent = '×';
  dismissBtn.addEventListener('click', () => toast.remove());

  toast.appendChild(textSpan);
  toast.appendChild(dismissBtn);
  container.appendChild(toast);

  setTimeout(() => {
    toast.style.opacity = '0';
    toast.style.transition = 'opacity 0.4s';
    setTimeout(() => toast.remove(), 400);
  }, 4000);
}

function initPendingToast() {
  try {
    const raw = sessionStorage.getItem('sg_pending_toast');
    if (!raw) return;
    sessionStorage.removeItem('sg_pending_toast');
    const parsed = JSON.parse(raw);
    if (parsed && parsed.message) {
      showToast(parsed.message, parsed.type || 'info');
    }
  } catch (_e) {
    // Ignore storage errors in restricted browser contexts
  }
}

/* ==========================================================================
   Theme Management (Desktop & Mobile with Per-User Persistence)
   ========================================================================== */
function initTheme() {
  const root = document.documentElement;
  const VALID_THEMES = ['dark', 'light'];
  const themeToggleBtn = document.getElementById('theme-toggle-btn');
  const mobileThemeToggleBtn = document.getElementById('mobile-theme-toggle-btn');
  const themeIcon = document.getElementById('theme-icon');
  const mobileThemeIcon = document.getElementById('mobile-theme-icon');
  const mobileThemeLabel = document.getElementById('mobile-theme-label');
  const isAuthenticated = root.getAttribute('data-user-authenticated') === 'true';
  const themeUrl = root.getAttribute('data-theme-url') || '/accounts/theme/';

  function normalizeTheme(value) {
    if (typeof value === 'string') {
      const normalized = value.trim().toLowerCase();
      if (VALID_THEMES.includes(normalized)) {
        return normalized;
      }
    }
    return 'dark';
  }

  const savedTheme = isAuthenticated
    ? normalizeTheme(root.getAttribute('data-theme'))
    : normalizeTheme(localStorage.getItem('sg_theme'));
  applyTheme(savedTheme);

  const toggleHandler = () => {
    const currentTheme = normalizeTheme(root.getAttribute('data-theme'));
    const nextTheme = currentTheme === 'dark' ? 'light' : 'dark';
    applyTheme(nextTheme);

    if (isAuthenticated) {
      fetch(themeUrl, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': getCsrfToken(),
          'X-Requested-With': 'XMLHttpRequest',
        },
        body: JSON.stringify({ theme: nextTheme }),
      })
      .then(res => res.json().then(data => ({ ok: res.ok, data })))
      .then(({ ok, data }) => {
        if (!ok || !data.success) {
          applyTheme((data && data.theme) ? data.theme : currentTheme);
        }
      })
      .catch(() => {
        applyTheme(currentTheme);
      });
    } else {
      localStorage.setItem('sg_theme', nextTheme);
    }
  };

  if (themeToggleBtn) {
    themeToggleBtn.addEventListener('click', toggleHandler);
  }

  if (mobileThemeToggleBtn) {
    mobileThemeToggleBtn.addEventListener('click', toggleHandler);
  }

  function applyTheme(theme) {
    const validTheme = normalizeTheme(theme);
    root.setAttribute('data-theme', validTheme);
    const sunSvg = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"></circle><line x1="12" y1="1" x2="12" y2="3"></line><line x1="12" y1="21" x2="12" y2="23"></line><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line><line x1="1" y1="12" x2="3" y2="12"></line><line x1="21" y1="12" x2="23" y2="12"></line><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line></svg>`;
    const moonSvg = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>`;

    if (themeIcon) {
      themeIcon.innerHTML = (validTheme === 'light') ? moonSvg : sunSvg;
    }
    if (mobileThemeIcon) {
      mobileThemeIcon.innerHTML = (validTheme === 'light') ? moonSvg : sunSvg;
    }
    if (mobileThemeLabel) {
      mobileThemeLabel.textContent = (validTheme === 'light')
        ? sgGettext('SWITCH TO DARK THEME')
        : sgGettext('SWITCH TO LIGHT THEME');
    }
  }
}

/* ==========================================================================
   Sidebar Management (Desktop Collapse & Mobile Drawer)
   ========================================================================== */
function initSidebar() {
  const sidebarToggleBtn = document.getElementById('sidebar-toggle-btn');
  const sidebar = document.getElementById('app-sidebar');
  const sidebarBackdrop = document.getElementById('sidebar-backdrop');
  const foldersHeader = document.getElementById('folders-toggle-header');
  const foldersContainer = document.getElementById('folders-list-container');
  const foldersChevron = document.getElementById('folders-chevron');

  // Restore saved desktop collapse preference
  if (sidebar && sidebarToggleBtn && window.innerWidth > 768) {
    if (localStorage.getItem('sg_sidebar_collapsed') === 'true') {
      sidebar.classList.add('collapsed');
      sidebarToggleBtn.classList.add('active');
      sidebarToggleBtn.setAttribute('aria-expanded', 'false');
    }
  }

  if (sidebarToggleBtn && sidebar) {
    sidebarToggleBtn.addEventListener('click', () => {
      if (window.innerWidth <= 768) {
        // Mobile Drawer Toggle
        sidebar.classList.toggle('open');
        const isSidebarOpen = sidebar.classList.contains('open');
        if (isSidebarOpen && typeof window.sgCloseMobileFilterDrawer === 'function') {
          window.sgCloseMobileFilterDrawer();
        }
        if (sidebarBackdrop) {
          sidebarBackdrop.classList.toggle('show', isSidebarOpen);
        }
      } else {
        // Desktop Sidebar Collapse/Expand
        sidebar.classList.toggle('collapsed');
        const isCollapsed = sidebar.classList.contains('collapsed');
        localStorage.setItem('sg_sidebar_collapsed', isCollapsed ? 'true' : 'false');
        sidebarToggleBtn.classList.toggle('active', isCollapsed);
        sidebarToggleBtn.setAttribute('aria-expanded', (!isCollapsed).toString());
      }
    });
  }

  if (sidebarBackdrop) {
    sidebarBackdrop.addEventListener('click', () => {
      sidebar.classList.remove('open');
      sidebarBackdrop.classList.remove('show');
    });
  }

  // Close mobile sidebar drawer when navigating to a folder or all-media
  if (sidebar) {
    const sidebarNavLinks = sidebar.querySelectorAll('.sidebar-link, .folder-item-left');
    sidebarNavLinks.forEach(link => {
      link.addEventListener('click', () => {
        if (window.innerWidth <= 768) {
          sidebar.classList.remove('open');
          if (sidebarBackdrop) sidebarBackdrop.classList.remove('show');
        }
      });
    });
  }

  initFolderTree();

  if (foldersHeader && foldersContainer) {
    foldersHeader.addEventListener('click', () => {
      const isCollapsed = foldersContainer.style.display === 'none';
      foldersContainer.style.display = isCollapsed ? 'flex' : 'none';
      foldersHeader.setAttribute('aria-expanded', isCollapsed ? 'true' : 'false');
      if (foldersChevron) {
        foldersChevron.style.transform = isCollapsed ? 'rotate(0deg)' : 'rotate(-90deg)';
      }
    });
  }
}

/* ==========================================================================
   Folder Tree Expansion & Keyboard Navigation
   ========================================================================== */
function initFolderTree() {
  const tree = document.getElementById('folders-tree');
  if (!tree) return;

  const STORAGE_KEY = 'sg_expanded_folders';
  let storedExpanded = new Set();
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        storedExpanded = new Set(parsed.map(String));
      }
    }
  } catch (e) {
    storedExpanded = new Set();
  }

  function saveExpandedState() {
    const expandedIds = [];
    tree.querySelectorAll('.folder-toggle-btn[aria-expanded="true"]').forEach(btn => {
      const fid = btn.getAttribute('data-folder-id');
      if (fid) expandedIds.push(fid);
    });
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(expandedIds));
    } catch (e) {
      // Ignore storage quota/privacy mode errors
    }
  }

  function setNodeExpanded(node, expanded, persist = true) {
    if (!node) return;
    const toggleBtn = node.querySelector(':scope > .folder-item > .folder-toggle-btn');
    const childGroup = node.querySelector(':scope > .folder-tree-children');
    if (!toggleBtn || !childGroup) return;

    const val = expanded ? 'true' : 'false';
    toggleBtn.setAttribute('aria-expanded', val);
    toggleBtn.classList.toggle('expanded', expanded);
    node.setAttribute('aria-expanded', val);
    childGroup.hidden = !expanded;
    if (persist) saveExpandedState();
  }

  // Restore saved expanded nodes without collapsing server-expanded active ancestor paths
  tree.querySelectorAll('.folder-tree-node').forEach(node => {
    const fid = node.getAttribute('data-folder-id');
    const toggleBtn = node.querySelector(':scope > .folder-item > .folder-toggle-btn');
    if (toggleBtn && fid && storedExpanded.has(fid)) {
      setNodeExpanded(node, true, false);
    }
  });

  tree.addEventListener('click', (e) => {
    const btn = e.target.closest('.folder-toggle-btn');
    if (!btn) return;
    e.preventDefault();
    e.stopPropagation();
    const node = btn.closest('.folder-tree-node');
    const isExpanded = btn.getAttribute('aria-expanded') === 'true';
    setNodeExpanded(node, !isExpanded, true);
  });

  tree._setNodeExpanded = setNodeExpanded;

  function getVisibleLinks() {
    const links = [];
    tree.querySelectorAll('.folder-item-left').forEach(link => {
      const node = link.closest('.folder-tree-node');
      if (!node) return;
      let ancestorGroup = node.parentElement;
      let hidden = false;
      while (ancestorGroup && ancestorGroup !== tree) {
        if (ancestorGroup.classList.contains('folder-tree-children') && ancestorGroup.hidden) {
          hidden = true;
          break;
        }
        ancestorGroup = ancestorGroup.parentElement;
      }
      if (!hidden) {
        links.push(link);
      }
    });
    return links;
  }

  tree.addEventListener('keydown', (e) => {
    const target = e.target;
    const node = target.closest('.folder-tree-node');
    if (!node) return;

    const isToggleBtn = target.classList.contains('folder-toggle-btn');
    const isLink = target.classList.contains('folder-item-left');
    if (!isToggleBtn && !isLink) return;

    const toggleBtn = node.querySelector(':scope > .folder-item > .folder-toggle-btn');
    const hasChildren = Boolean(toggleBtn);
    const isExpanded = hasChildren && toggleBtn.getAttribute('aria-expanded') === 'true';

    if (e.key === 'ArrowRight') {
      e.preventDefault();
      if (hasChildren && !isExpanded) {
        setNodeExpanded(node, true, true);
      } else if (hasChildren && isExpanded) {
        const firstChildLink = node.querySelector(':scope > .folder-tree-children > .folder-tree-node > .folder-item > .folder-item-left');
        if (firstChildLink) firstChildLink.focus();
      }
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      if (hasChildren && isExpanded) {
        setNodeExpanded(node, false, true);
      } else {
        const parentGroup = node.parentElement;
        if (parentGroup && parentGroup.classList.contains('folder-tree-children')) {
          const parentNode = parentGroup.closest('.folder-tree-node');
          const parentLink = parentNode && parentNode.querySelector(':scope > .folder-item > .folder-item-left');
          if (parentLink) parentLink.focus();
        }
      }
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp' || e.key === 'Home' || e.key === 'End') {
      const visibleLinks = getVisibleLinks();
      if (!visibleLinks.length) return;
      e.preventDefault();
      const currentLink = node.querySelector(':scope > .folder-item > .folder-item-left');
      const idx = visibleLinks.indexOf(currentLink);
      if (e.key === 'Home') {
        visibleLinks[0].focus();
      } else if (e.key === 'End') {
        visibleLinks[visibleLinks.length - 1].focus();
      } else if (e.key === 'ArrowDown') {
        const next = idx >= 0 && idx + 1 < visibleLinks.length ? visibleLinks[idx + 1] : visibleLinks[0];
        next.focus();
      } else if (e.key === 'ArrowUp') {
        const prev = idx > 0 ? visibleLinks[idx - 1] : visibleLinks[visibleLinks.length - 1];
        prev.focus();
      }
    }
  });
}

/* ==========================================================================
   Mobile Burger Menu Drawer Management
   ========================================================================== */
function initMobileMenu() {
  const burgerBtn = document.getElementById('burger-menu-btn');
  const mobileNavMenu = document.getElementById('mobile-nav-menu');
  const mobileBackdrop = document.getElementById('mobile-menu-backdrop');
  const mobileCloseBtn = document.getElementById('mobile-menu-close-btn');
  const mobileUploadBtn = document.getElementById('mobile-upload-btn');
  const mobileAddFolderBtn = document.getElementById('mobile-add-folder-btn');
  const uploadModal = document.getElementById('upload-modal');
  const addFolderModal = document.getElementById('add-folder-modal');

  const openMobileMenu = () => {
    if (typeof window.sgCloseMobileFilterDrawer === 'function') {
      window.sgCloseMobileFilterDrawer();
    }
    if (mobileNavMenu) {
      mobileNavMenu.classList.add('open');
      mobileNavMenu.setAttribute('aria-hidden', 'false');
    }
    if (mobileBackdrop) {
      mobileBackdrop.classList.add('show');
    }
    if (burgerBtn) {
      burgerBtn.setAttribute('aria-expanded', 'true');
    }
  };

  const closeMobileMenu = () => {
    if (mobileNavMenu) {
      mobileNavMenu.classList.remove('open');
      mobileNavMenu.setAttribute('aria-hidden', 'true');
    }
    if (mobileBackdrop) {
      mobileBackdrop.classList.remove('show');
    }
    if (burgerBtn) {
      burgerBtn.setAttribute('aria-expanded', 'false');
    }
  };

  if (burgerBtn) {
    burgerBtn.addEventListener('click', () => {
      const isOpen = mobileNavMenu && mobileNavMenu.classList.contains('open');
      if (isOpen) {
        closeMobileMenu();
      } else {
        openMobileMenu();
      }
    });
  }

  if (mobileCloseBtn) {
    mobileCloseBtn.addEventListener('click', closeMobileMenu);
  }

  if (mobileBackdrop) {
    mobileBackdrop.addEventListener('click', closeMobileMenu);
  }

  // Close on Escape key
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeMobileMenu();
    }
  });

  // Mobile Upload action
  if (mobileUploadBtn && uploadModal) {
    mobileUploadBtn.addEventListener('click', () => {
      closeMobileMenu();
      openUploadModal();
    });
  }

  // Mobile Add Folder action
  if (mobileAddFolderBtn) {
    mobileAddFolderBtn.addEventListener('click', () => {
      closeMobileMenu();
      openAddFolderModal();
    });
  }

  // Auto-close on viewport resize to desktop
  window.addEventListener('resize', () => {
    if (window.innerWidth > 768) {
      closeMobileMenu();
    }
  });
}

/* ==========================================================================
   Quick Favourite Action on Photo Grid Cards
   ========================================================================== */
function initQuickFavourites() {
  const favBtns = document.querySelectorAll('.photo-card-fav-btn');

  favBtns.forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      e.preventDefault();

      const photoId = btn.getAttribute('data-photo-id');
      if (!photoId) return;

      btn.disabled = true;

      fetch(`/gallery/photo/${photoId}/favourite/`, {
        method: 'POST',
        headers: {
          'X-CSRFToken': getCsrfToken(),
          'X-Requested-With': 'XMLHttpRequest',
        }
      })
      .then(res => res.json())
      .then(data => {
        btn.disabled = false;
        if (data.success) {
          const isFav = data.is_favourite;
          btn.classList.toggle('active', isFav);
          const star = btn.querySelector('.photo-card-fav-star');
          if (star) {
            star.setAttribute('fill', isFav ? 'currentColor' : 'none');
          }
          btn.setAttribute('title', isFav ? 'Remove from favourites' : 'Add to favourites');
          btn.setAttribute('aria-label', isFav ? sgGettext('Remove from favourites') : sgGettext('Add to favourites'));

          const card = btn.closest('.photo-card');
          if (card) {
            card.setAttribute('data-favourite', isFav ? 'true' : 'false');
          }

          // Update tab favourites count if present
          const favCountEl = document.getElementById('tab-fav-count');
          if (favCountEl) {
            let currentCount = parseInt(favCountEl.textContent, 10) || 0;
            favCountEl.textContent = isFav ? currentCount + 1 : Math.max(0, currentCount - 1);
          }

          // If on Favourites tab and un-favourited, smoothly remove card
          const isFavTabActive = document.querySelector('.gallery-tab#tab-favourites.active');
          if (isFavTabActive && !isFav && card) {
            card.style.transition = 'all 0.25s ease';
            card.style.opacity = '0';
            card.style.transform = 'scale(0.92)';
            setTimeout(() => {
              card.remove();
              const remaining = document.querySelectorAll('.photo-card').length;
              const itemsCountEl = document.querySelector('.items-count-text');
              if (itemsCountEl) {
                itemsCountEl.textContent = sgInterpolate(
                  sgNgettext('1 photo', '%(count)s photos', remaining),
                  { count: remaining }
                );
              }
              document.dispatchEvent(new CustomEvent('sg:photos-changed'));
            }, 250);
          }

          // Keep LightboxViewer in sync if open or loaded
          if (window.sgViewer && window.sgViewer.photos) {
            const p = window.sgViewer.photos.find(item => item.id == photoId);
            if (p) p.isFavourite = isFav;
          }
        }
      })
      .catch(err => {
        btn.disabled = false;
        console.error('Failed to toggle favourite:', err);
      });
    });
  });
}

/* ==========================================================================
   Photo Grid Selection Mode
   ========================================================================== */
function initPhotoSelection() {
  const mainGrid = document.getElementById('main-photo-grid');
  const selectBtn = document.getElementById('photo-select-mode-btn');
  const selectAllBtn = document.getElementById('photo-select-all-btn');
  const clearAllBtn = document.getElementById('photo-clear-all-btn');
  const moveSelectedBtn = document.getElementById('photo-move-selected-btn');
  const deleteSelectedBtn = document.getElementById('photo-delete-selected-btn');
  const cancelBtn = document.getElementById('photo-select-cancel-btn');
  const countEl = document.getElementById('photo-selection-count');

  if (!mainGrid || !selectBtn || !cancelBtn) {
    return;
  }

  const getDisplayedCards = () => Array.from(mainGrid.querySelectorAll('.photo-card'));

  const updateCount = () => {
    const cards = getDisplayedCards();
    const totalCount = cards.length;
    const selectedCount = cards.filter(card => card.classList.contains('is-selected')).length;
    const isSelecting = mainGrid.classList.contains('is-selecting');
    if (countEl) {
      countEl.textContent = sgInterpolate(sgGettext('%(count)s SELECTED'), { count: selectedCount });
    }
    if (selectAllBtn) {
      selectAllBtn.disabled = totalCount === 0;
      selectAllBtn.setAttribute('aria-pressed', (totalCount > 0 && selectedCount === totalCount) ? 'true' : 'false');
    }
    if (clearAllBtn) {
      clearAllBtn.disabled = selectedCount === 0;
    }
    if (moveSelectedBtn) {
      moveSelectedBtn.hidden = !isSelecting || selectedCount === 0;
      moveSelectedBtn.disabled = !isSelecting || selectedCount === 0;
    }
    if (deleteSelectedBtn) {
      deleteSelectedBtn.hidden = !isSelecting || selectedCount === 0;
      deleteSelectedBtn.disabled = !isSelecting || selectedCount === 0;
    }
    document.dispatchEvent(new CustomEvent('sg:selection-changed', {
      detail: { isSelecting, selectedCount, totalCount },
    }));
  };

  const setCardSelected = (card, isSelected) => {
    if (!card) return;
    card.classList.toggle('is-selected', isSelected);
    card.setAttribute('data-selected', isSelected ? 'true' : 'false');
    const checkboxBtn = card.querySelector('.photo-card-select-btn');
    if (checkboxBtn) {
      checkboxBtn.setAttribute('aria-checked', isSelected ? 'true' : 'false');
    }
  };

  const toggleCardSelection = (card) => {
    if (!card) return;
    setCardSelected(card, !card.classList.contains('is-selected'));
    updateCount();
  };

  const selectAllDisplayed = () => {
    if (!mainGrid.classList.contains('is-selecting')) {
      return;
    }
    getDisplayedCards().forEach(card => setCardSelected(card, true));
    updateCount();
  };

  const clearAllSelections = () => {
    getDisplayedCards().forEach(card => setCardSelected(card, false));
    updateCount();
  };

  const enterSelectionMode = () => {
    const wasSelectBtnFocused = document.activeElement === selectBtn;
    mainGrid.classList.add('is-selecting');
    mainGrid.querySelectorAll('.photo-card-select-btn').forEach(btn => {
      btn.hidden = false;
    });
    selectBtn.hidden = true;
    selectBtn.setAttribute('aria-pressed', 'true');
    if (selectAllBtn) selectAllBtn.hidden = false;
    if (clearAllBtn) clearAllBtn.hidden = false;
    cancelBtn.hidden = false;
    if (countEl) countEl.hidden = false;
    updateCount();
    if (wasSelectBtnFocused) {
      const nextTarget = (selectAllBtn && !selectAllBtn.hidden) ? selectAllBtn : cancelBtn;
      if (nextTarget) nextTarget.focus();
    }
  };

  const exitSelectionMode = (restoreFocus = false) => {
    getDisplayedCards().forEach(card => {
      setCardSelected(card, false);
      const btn = card.querySelector('.photo-card-select-btn');
      if (btn) btn.hidden = true;
    });
    mainGrid.classList.remove('is-selecting');
    if (selectAllBtn) {
      selectAllBtn.hidden = true;
      selectAllBtn.setAttribute('aria-pressed', 'false');
    }
    if (clearAllBtn) clearAllBtn.hidden = true;
    cancelBtn.hidden = true;
    if (countEl) countEl.hidden = true;
    selectBtn.hidden = false;
    selectBtn.setAttribute('aria-pressed', 'false');
    updateCount();
    if (restoreFocus) {
      selectBtn.focus();
    }
  };

  selectBtn.addEventListener('click', enterSelectionMode);
  if (selectAllBtn) {
    selectAllBtn.addEventListener('click', selectAllDisplayed);
  }
  if (clearAllBtn) {
    clearAllBtn.addEventListener('click', clearAllSelections);
  }
  cancelBtn.addEventListener('click', () => exitSelectionMode(true));

  mainGrid.addEventListener('click', (e) => {
    if (!mainGrid.classList.contains('is-selecting')) {
      return;
    }
    if (e.target.closest('.photo-card-fav-btn')) {
      return;
    }
    const card = e.target.closest('.photo-card');
    if (!card) {
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    toggleCardSelection(card);
  }, true);

  mainGrid.addEventListener('keydown', (e) => {
    if (!mainGrid.classList.contains('is-selecting')) {
      return;
    }
    if (e.target.classList.contains('photo-card') && (e.key === 'Enter' || e.key === ' ')) {
      e.preventDefault();
      toggleCardSelection(e.target);
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !mainGrid.classList.contains('is-selecting')) {
      return;
    }
    const lightbox = document.getElementById('lightbox-modal');
    const openModal = document.querySelector('.modal-backdrop.show');
    const filterDrawer = document.getElementById('mobile-filter-drawer');
    if ((lightbox && lightbox.classList.contains('active')) || openModal || (filterDrawer && filterDrawer.classList.contains('open'))) {
      return;
    }
    exitSelectionMode(true);
  });

  document.addEventListener('sg:photos-changed', updateCount);
  initMovePhotosModal(mainGrid, moveSelectedBtn, exitSelectionMode);
  initDeletePhotosModal(mainGrid, deleteSelectedBtn, exitSelectionMode);
}

function submitSelectionBulkJson(url, payload, fallbackError) {
  return fetch(url, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-CSRFToken': getCsrfToken(),
      'X-Requested-With': 'XMLHttpRequest',
    },
    body: JSON.stringify(payload),
  }).then(async (res) => {
    let data = null;
    try {
      data = await res.json();
    } catch (_e) {
      data = null;
    }
    if (res.ok && data && data.success) {
      return { ok: true, data };
    }
    const errMsg = (data && data.error)
      ? data.error
      : (res.status === 403
        ? sgGettext('Security verification (CSRF) failed. Please refresh the page and try again.')
        : sgInterpolate(sgGettext('%(message)s (HTTP %(status)s).'), { message: fallbackError, status: res.status }));
    return { ok: false, error: errMsg };
  });
}

function completeBulkSelectionSuccess(successMsg) {
  try {
    sessionStorage.setItem('sg_pending_toast', JSON.stringify({ message: successMsg, type: 'success' }));
  } catch (_e) {
    // Ignore storage errors
  }
  showToast(successMsg, 'success');
  window.location.reload();
}

function trapModalTabFocus(modal, e) {
  const focusables = Array.from(modal.querySelectorAll('button:not(:disabled)')).filter(el => el.offsetParent !== null);
  if (focusables.length === 0) return;
  const first = focusables[0];
  const last = focusables[focusables.length - 1];
  if (e.shiftKey && document.activeElement === first) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}

/* ==========================================================================
   Destination Folder Picker Modal (Bulk Photo Move)
   ========================================================================== */
function initMovePhotosModal(mainGrid, moveSelectedBtn, exitSelectionMode) {
  const modal = document.getElementById('move-photos-modal');
  const closeBtn = document.getElementById('move-photos-close');
  const cancelBtn = document.getElementById('move-photos-cancel');
  const confirmBtn = document.getElementById('move-photos-confirm-btn');
  const errorBanner = document.getElementById('move-photos-error');
  const destinationLabel = document.getElementById('move-destination-label');
  const tree = document.getElementById('move-folder-tree');

  if (!modal || !moveSelectedBtn || !confirmBtn) {
    return;
  }

  let selectedDestinationId = null;
  let lastFocusedBeforeModal = null;
  let isSubmitting = false;

  const getSelectedPhotoIds = () => (
    Array.from(mainGrid.querySelectorAll('.photo-card.is-selected'))
      .map(card => parseInt(card.getAttribute('data-photo-id'), 10))
      .filter(id => Number.isInteger(id) && id > 0)
  );

  const clearError = () => {
    if (errorBanner) {
      errorBanner.textContent = '';
      errorBanner.hidden = true;
    }
  };

  const showError = (msg) => {
    if (errorBanner) {
      errorBanner.textContent = msg;
      errorBanner.hidden = false;
    }
  };

  const resetDestinationSelection = () => {
    selectedDestinationId = null;
    if (destinationLabel) {
      destinationLabel.textContent = sgGettext('None selected');
    }
    confirmBtn.disabled = true;
    confirmBtn.textContent = sgGettext('MOVE');
    if (tree) {
      tree.querySelectorAll('.move-folder-option-btn').forEach(btn => {
        btn.classList.remove('is-selected');
        btn.setAttribute('aria-pressed', 'false');
        const node = btn.closest('.move-folder-node');
        if (node) node.setAttribute('aria-selected', 'false');
      });
    }
  };

  const setNodeExpanded = (node, expanded) => {
    if (!node) return;
    const toggleBtn = node.querySelector(':scope > .move-folder-row > .move-folder-toggle-btn');
    const childGroup = node.querySelector(':scope > .move-folder-children');
    if (!toggleBtn || !childGroup) return;
    childGroup.hidden = !expanded;
    toggleBtn.classList.toggle('expanded', expanded);
    toggleBtn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    node.setAttribute('aria-expanded', expanded ? 'true' : 'false');
  };

  const openModal = () => {
    const selectedIds = getSelectedPhotoIds();
    if (selectedIds.length === 0) {
      return;
    }
    lastFocusedBeforeModal = document.activeElement;
    clearError();
    resetDestinationSelection();
    modal.classList.add('show');

    const firstTarget = (tree && tree.querySelector('.move-folder-option-btn')) || cancelBtn || closeBtn;
    if (firstTarget) {
      setTimeout(() => firstTarget.focus(), 30);
    }
  };

  const closeModal = () => {
    if (isSubmitting || !modal.classList.contains('show')) {
      return;
    }
    modal.classList.remove('show');
    clearError();
    resetDestinationSelection();
    if (lastFocusedBeforeModal && typeof lastFocusedBeforeModal.focus === 'function' && document.contains(lastFocusedBeforeModal)) {
      lastFocusedBeforeModal.focus();
    } else if (moveSelectedBtn && !moveSelectedBtn.hidden) {
      moveSelectedBtn.focus();
    }
  };

  moveSelectedBtn.addEventListener('click', openModal);
  if (closeBtn) closeBtn.addEventListener('click', closeModal);
  if (cancelBtn) cancelBtn.addEventListener('click', closeModal);

  modal.addEventListener('click', (e) => {
    if (e.target === modal) {
      closeModal();
    }
  });

  if (tree) {
    tree.addEventListener('click', (e) => {
      if (isSubmitting) return;
      const toggleBtn = e.target.closest('.move-folder-toggle-btn');
      if (toggleBtn) {
        const node = toggleBtn.closest('.move-folder-node');
        const isExpanded = toggleBtn.getAttribute('aria-expanded') === 'true';
        setNodeExpanded(node, !isExpanded);
        return;
      }

      const optionBtn = e.target.closest('.move-folder-option-btn');
      if (optionBtn) {
        const folderId = parseInt(optionBtn.getAttribute('data-folder-id'), 10);
        if (!Number.isInteger(folderId) || folderId <= 0) return;

        tree.querySelectorAll('.move-folder-option-btn').forEach(btn => {
          btn.classList.remove('is-selected');
          btn.setAttribute('aria-pressed', 'false');
          const n = btn.closest('.move-folder-node');
          if (n) n.setAttribute('aria-selected', 'false');
        });

        optionBtn.classList.add('is-selected');
        optionBtn.setAttribute('aria-pressed', 'true');
        const activeNode = optionBtn.closest('.move-folder-node');
        if (activeNode) activeNode.setAttribute('aria-selected', 'true');

        selectedDestinationId = folderId;
        if (destinationLabel) {
          destinationLabel.textContent = optionBtn.getAttribute('data-folder-path') || optionBtn.textContent.trim();
        }
        confirmBtn.disabled = false;
        clearError();
      }
    });

    tree.addEventListener('keydown', (e) => {
      const node = e.target.closest('.move-folder-node');
      if (!node) return;
      const toggleBtn = node.querySelector(':scope > .move-folder-row > .move-folder-toggle-btn');
      if (e.key === 'ArrowRight' && toggleBtn && toggleBtn.getAttribute('aria-expanded') !== 'true') {
        e.preventDefault();
        setNodeExpanded(node, true);
      } else if (e.key === 'ArrowLeft' && toggleBtn && toggleBtn.getAttribute('aria-expanded') === 'true') {
        e.preventDefault();
        setNodeExpanded(node, false);
      }
    });
  }

  // Focus trap & Escape handling inside Move Photos Modal
  document.addEventListener('keydown', (e) => {
    if (!modal.classList.contains('show')) {
      return;
    }
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      closeModal();
      return;
    }
    if (e.key === 'Tab') {
      trapModalTabFocus(modal, e);
    }
  });

  // Final Move confirmation (only triggered when Move button is explicitly activated)
  confirmBtn.addEventListener('click', () => {
    if (isSubmitting || !selectedDestinationId) {
      return;
    }
    const imageIds = getSelectedPhotoIds();
    if (imageIds.length === 0) {
      showError(sgGettext('Select at least one photo to move.'));
      return;
    }

    const moveUrl = modal.getAttribute('data-move-url') || '/photos/move/';
    const destId = selectedDestinationId;
    isSubmitting = true;
    modal.setAttribute('aria-busy', 'true');
    confirmBtn.disabled = true;
    confirmBtn.textContent = sgGettext('MOVING...');
    if (cancelBtn) cancelBtn.disabled = true;
    if (closeBtn) closeBtn.disabled = true;
    clearError();

    const restoreIdleState = () => {
      isSubmitting = false;
      modal.removeAttribute('aria-busy');
      confirmBtn.disabled = !selectedDestinationId;
      confirmBtn.textContent = sgGettext('MOVE');
      if (cancelBtn) cancelBtn.disabled = false;
      if (closeBtn) closeBtn.disabled = false;
    };

    submitSelectionBulkJson(
      moveUrl,
      { image_ids: imageIds, destination_folder_id: destId },
      sgGettext('Failed to move selected photos'),
    )
    .then(({ ok, data, error }) => {
      if (ok) {
        const movedTotal = data.moved_count || imageIds.length;
        const successMsg = data.message || sgInterpolate(
          sgNgettext('Moved %(count)s photo.', 'Moved %(count)s photos.', movedTotal),
          { count: movedTotal },
        );
        const currentFolderParam = new URLSearchParams(window.location.search).get('folder');
        if (currentFolderParam && currentFolderParam !== 'all' && currentFolderParam !== String(destId)) {
          (data.moved_ids || imageIds).forEach(id => {
            const card = mainGrid.querySelector(`.photo-card[data-photo-id="${id}"]`);
            if (card) card.remove();
          });
        }
        restoreIdleState();
        closeModal();
        if (typeof exitSelectionMode === 'function') {
          exitSelectionMode(false);
        }
        completeBulkSelectionSuccess(successMsg);
      } else {
        restoreIdleState();
        showError(error);
      }
    })
    .catch(() => {
      restoreIdleState();
      showError(sgGettext('Network error moving selected photos. Please try again.'));
    });
  });
}

/* ==========================================================================
   Bulk Delete Selected Photos Confirmation Modal
   ========================================================================== */
function initDeletePhotosModal(mainGrid, deleteSelectedBtn, exitSelectionMode) {
  const modal = document.getElementById('delete-photos-modal');
  const closeBtn = document.getElementById('delete-photos-close');
  const cancelBtn = document.getElementById('delete-photos-cancel');
  const confirmBtn = document.getElementById('delete-photos-confirm-btn');
  const messageEl = document.getElementById('delete-photos-message');
  const errorBanner = document.getElementById('delete-photos-error');

  if (!modal || !deleteSelectedBtn || !confirmBtn) {
    return;
  }

  let isSubmitting = false;
  let lastFocusedBeforeModal = null;

  const getSelectedPhotoIds = () => (
    Array.from(mainGrid.querySelectorAll('.photo-card.is-selected'))
      .map(card => parseInt(card.getAttribute('data-photo-id'), 10))
      .filter(id => Number.isInteger(id) && id > 0)
  );

  const clearError = () => {
    if (errorBanner) {
      errorBanner.textContent = '';
      errorBanner.hidden = true;
    }
  };

  const showError = (msg) => {
    if (errorBanner) {
      errorBanner.textContent = msg;
      errorBanner.hidden = false;
    }
  };

  const openModal = () => {
    const selectedIds = getSelectedPhotoIds();
    if (selectedIds.length === 0) return;

    lastFocusedBeforeModal = document.activeElement;
    clearError();
    if (messageEl) {
      messageEl.textContent = sgInterpolate(
        sgNgettext(
          'Permanently delete %(count)s selected photo? This removes the original files, previews, and thumbnails from storage and cannot be undone.',
          'Permanently delete %(count)s selected photos? This removes the original files, previews, and thumbnails from storage and cannot be undone.',
          selectedIds.length,
        ),
        { count: selectedIds.length },
      );
    }
    confirmBtn.disabled = false;
    confirmBtn.textContent = sgGettext('DELETE');
    modal.classList.add('show');
    if (cancelBtn) {
      setTimeout(() => cancelBtn.focus(), 30);
    }
  };

  const closeModal = () => {
    if (isSubmitting || !modal.classList.contains('show')) return;
    modal.classList.remove('show');
    clearError();
    if (lastFocusedBeforeModal && typeof lastFocusedBeforeModal.focus === 'function' && document.contains(lastFocusedBeforeModal)) {
      lastFocusedBeforeModal.focus();
    } else if (!deleteSelectedBtn.hidden) {
      deleteSelectedBtn.focus();
    }
  };

  deleteSelectedBtn.addEventListener('click', openModal);
  if (closeBtn) closeBtn.addEventListener('click', closeModal);
  if (cancelBtn) cancelBtn.addEventListener('click', closeModal);

  modal.addEventListener('click', (e) => {
    if (e.target === modal) {
      closeModal();
    }
  });

  document.addEventListener('keydown', (e) => {
    if (!modal.classList.contains('show')) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      closeModal();
      return;
    }
    if (e.key === 'Tab') {
      trapModalTabFocus(modal, e);
    }
  });

  confirmBtn.addEventListener('click', () => {
    if (isSubmitting) return;
    const imageIds = getSelectedPhotoIds();
    if (imageIds.length === 0) {
      showError(sgGettext('Select at least one photo to delete.'));
      return;
    }

    const deleteUrl = modal.getAttribute('data-delete-url') || '/photos/delete/';
    isSubmitting = true;
    modal.setAttribute('aria-busy', 'true');
    confirmBtn.disabled = true;
    confirmBtn.textContent = sgGettext('DELETING...');
    if (cancelBtn) cancelBtn.disabled = true;
    if (closeBtn) closeBtn.disabled = true;
    clearError();

    const restoreIdleState = () => {
      isSubmitting = false;
      modal.removeAttribute('aria-busy');
      confirmBtn.disabled = false;
      confirmBtn.textContent = sgGettext('DELETE');
      if (cancelBtn) cancelBtn.disabled = false;
      if (closeBtn) closeBtn.disabled = false;
    };

    submitSelectionBulkJson(
      deleteUrl,
      { image_ids: imageIds },
      sgGettext('Failed to delete selected photos'),
    )
    .then(({ ok, data, error }) => {
      if (ok) {
        const deletedTotal = data.deleted_count || imageIds.length;
        const successMsg = data.message || sgInterpolate(
          sgNgettext('Deleted %(count)s photo.', 'Deleted %(count)s photos.', deletedTotal),
          { count: deletedTotal },
        );
        (data.deleted_ids || imageIds).forEach(id => {
          const card = mainGrid.querySelector(`.photo-card[data-photo-id="${id}"]`);
          if (card) card.remove();
        });
        restoreIdleState();
        closeModal();
        if (typeof exitSelectionMode === 'function') {
          exitSelectionMode(false);
        }
        completeBulkSelectionSuccess(successMsg);
      } else {
        restoreIdleState();
        showError(error);
      }
    })
    .catch(() => {
      restoreIdleState();
      showError(sgGettext('Network error deleting selected photos. Please try again.'));
    });
  });
}

/* ==========================================================================
   Sort Dropdown Menu
   ========================================================================== */
function initSortDropdown() {
  const sortToggleBtn = document.getElementById('sort-menu-btn');
  const sortDropdown = document.getElementById('sort-dropdown-menu');

  if (!sortToggleBtn || !sortDropdown) return;

  const setExpanded = (expanded) => {
    sortDropdown.classList.toggle('show', expanded);
    sortToggleBtn.setAttribute('aria-expanded', expanded ? 'true' : 'false');
  };

  sortToggleBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    setExpanded(!sortDropdown.classList.contains('show'));
  });

  document.addEventListener('click', (e) => {
    if (!sortDropdown.contains(e.target) && !sortToggleBtn.contains(e.target)) {
      setExpanded(false);
    }
  });

  // Handle Sort Options Click
  const sortOptions = sortDropdown.querySelectorAll('.sort-option');
  sortOptions.forEach(opt => {
    opt.addEventListener('click', (e) => {
      e.preventDefault();
      const sortKey = opt.getAttribute('data-sort');
      const url = new URL(window.location);
      url.searchParams.set('sort', sortKey);
      url.searchParams.delete('page');
      window.location = url.toString();
    });
  });

  // Handle Asc / Desc buttons
  const dirButtons = sortDropdown.querySelectorAll('.sort-dir-btn');
  dirButtons.forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const dir = btn.getAttribute('data-dir');
      const url = new URL(window.location);
      url.searchParams.set('direction', dir);
      url.searchParams.delete('page');
      window.location = url.toString();
    });
  });
}

/* ==========================================================================
   Live Search
   ========================================================================== */
function initSearch() {
  const searchForm = document.getElementById('gallery-search-form');
  const searchInput = document.getElementById('gallery-search-input');
  const scopeSelect = document.getElementById('gallery-search-scope');
  const addFilterBtn = document.getElementById('gallery-search-add-btn');
  const filterMatchSelect = document.getElementById('gallery-filter-match');
  if (!searchInput) return;

  function navigateWithSearch() {
    const query = searchInput.value.trim();
    const url = new URL(window.location);
    const hasFilterTerms = url.searchParams.has('f');
    if (query) {
      url.searchParams.set('q', query);
    } else {
      url.searchParams.delete('q');
    }
    if (scopeSelect && (query || hasFilterTerms)) {
      url.searchParams.set('scope', scopeSelect.value);
    } else if (!hasFilterTerms) {
      url.searchParams.delete('scope');
    }
    url.searchParams.delete('page');
    window.location = url.toString();
  }

  function navigateWithAddedFilter() {
    const term = searchInput.value.trim();
    if (!term) {
      searchInput.focus();
      return;
    }

    const url = new URL(window.location);
    const existingTerms = url.searchParams.getAll('f');
    const isDuplicate = existingTerms.some(
      existing => existing.trim().toLowerCase() === term.toLowerCase()
    );
    if (!isDuplicate) {
      url.searchParams.append('f', term);
    }
    url.searchParams.delete('q');
    if (scopeSelect) {
      url.searchParams.set('scope', scopeSelect.value);
    }
    url.searchParams.delete('page');
    window.location = url.toString();
  }

  function navigateWithFilterMatch() {
    const url = new URL(window.location);
    url.searchParams.set('match', filterMatchSelect.value);
    url.searchParams.delete('page');
    window.location = url.toString();
  }

  if (searchForm) {
    searchForm.addEventListener('submit', (e) => {
      e.preventDefault();
      navigateWithSearch();
    });
  } else {
    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        navigateWithSearch();
      }
    });
  }

  if (scopeSelect) {
    scopeSelect.addEventListener('change', () => {
      const url = new URL(window.location);
      if (searchInput.value.trim() || url.searchParams.has('f')) {
        navigateWithSearch();
      }
    });
  }

  if (addFilterBtn) {
    addFilterBtn.addEventListener('click', navigateWithAddedFilter);
  }

  if (filterMatchSelect) {
    filterMatchSelect.addEventListener('change', navigateWithFilterMatch);
  }
}

/* ==========================================================================
   Mobile Top-Entry Filter & Controls Drawer + Persistent Bottom Button
   ========================================================================== */
function initMobileFilterDrawer() {
  const toggleBtn = document.getElementById('mobile-filter-toggle-btn');
  const drawer = document.getElementById('mobile-filter-drawer');
  const drawerBody = document.getElementById('mobile-filter-drawer-body');
  const backdrop = document.getElementById('mobile-filter-backdrop');
  const closeBtn = document.getElementById('mobile-filter-close-btn');
  const btnLabel = document.getElementById('mobile-filter-btn-label');
  const activeBadge = document.getElementById('mobile-filter-active-badge');
  const toolbarPrimary = document.getElementById('toolbar-primary');
  const toolbarControls = document.getElementById('toolbar-controls');
  const toolbarSecondary = document.getElementById('toolbar-secondary');
  const scrollPane = document.getElementById('gallery-scroll-pane');
  const mainContent = toolbarPrimary ? toolbarPrimary.closest('.main-content') : null;

  if (!toggleBtn || !drawer || !drawerBody || !toolbarPrimary || !toolbarControls || !toolbarSecondary || !mainContent) {
    return;
  }

  const mobileMq = typeof window.matchMedia === 'function' ? window.matchMedia('(max-width: 768px)') : null;
  const isMobileViewport = () => (mobileMq ? mobileMq.matches : window.innerWidth <= 768);

  let isOpen = false;
  let lastFocusedBeforeOpen = null;

  function isSelectionActive() {
    const mainGrid = document.getElementById('main-photo-grid');
    return Boolean(mainGrid && mainGrid.classList.contains('is-selecting'));
  }

  function updateSelectScrollClearance() {
    if (!scrollPane) return;
    if (!isMobileViewport() || !drawer.classList.contains('open') || !isSelectionActive()) {
      scrollPane.style.paddingTop = '';
      return;
    }
    const drawerHeight = drawer.offsetHeight || 0;
    const scrollTopEdge = typeof scrollPane.getBoundingClientRect === 'function'
      ? (scrollPane.getBoundingClientRect().top || 0)
      : 0;
    const overlap = Math.max(0, Math.ceil(drawerHeight - scrollTopEdge));
    scrollPane.style.paddingTop = `${12 + overlap}px`;
  }

  function updateSelectModeState() {
    const selecting = isSelectionActive();
    drawer.classList.toggle('is-selecting', selecting);
    if (backdrop) {
      backdrop.classList.toggle('is-selecting', selecting);
    }
    updateSelectScrollClearance();
    if (typeof requestAnimationFrame === 'function') {
      requestAnimationFrame(updateSelectScrollClearance);
    }
  }

  function updateActiveIndicator() {
    if (!activeBadge) return;
    const mainGrid = document.getElementById('main-photo-grid');
    const isSelecting = Boolean(mainGrid && mainGrid.classList.contains('is-selecting'));
    const selectedCount = isSelecting ? mainGrid.querySelectorAll('.photo-card.is-selected').length : 0;
    const searchInput = document.getElementById('gallery-search-input');
    const hasSearch = Boolean(searchInput && searchInput.value.trim());
    const favTab = document.getElementById('tab-favourites');
    const isFavActive = Boolean(favTab && favTab.classList.contains('active'));

    if (isSelecting) {
      activeBadge.textContent = String(selectedCount);
      activeBadge.hidden = false;
    } else if (hasSearch || isFavActive) {
      const activeCount = (hasSearch ? 1 : 0) + (isFavActive ? 1 : 0);
      activeBadge.textContent = String(activeCount);
      activeBadge.hidden = false;
    } else {
      activeBadge.textContent = '';
      activeBadge.hidden = true;
    }
  }

  function setDrawerState(open, restoreFocus = true) {
    if (open && !isMobileViewport()) {
      return;
    }
    const wasOpen = isOpen || drawer.classList.contains('open');
    if (open) {
      // Close competing mobile drawers before opening
      const sidebar = document.getElementById('app-sidebar');
      const sidebarBackdrop = document.getElementById('sidebar-backdrop');
      if (sidebar && sidebar.classList.contains('open')) {
        sidebar.classList.remove('open');
        if (sidebarBackdrop) sidebarBackdrop.classList.remove('show');
      }
      const mobileNavMenu = document.getElementById('mobile-nav-menu');
      const mobileBackdrop = document.getElementById('mobile-menu-backdrop');
      const burgerBtn = document.getElementById('burger-menu-btn');
      if (mobileNavMenu && mobileNavMenu.classList.contains('open')) {
        mobileNavMenu.classList.remove('open');
        mobileNavMenu.setAttribute('aria-hidden', 'true');
        if (mobileBackdrop) mobileBackdrop.classList.remove('show');
        if (burgerBtn) burgerBtn.setAttribute('aria-expanded', 'false');
      }

      lastFocusedBeforeOpen = document.activeElement;
      isOpen = true;
      drawer.classList.add('open');
      drawer.setAttribute('aria-hidden', 'false');
      if (backdrop) {
        backdrop.classList.add('show');
        backdrop.setAttribute('aria-hidden', 'false');
      }
      toggleBtn.classList.add('is-open');
      toggleBtn.setAttribute('aria-expanded', 'true');
      toggleBtn.setAttribute('aria-label', sgGettext('Close filters and controls'));
      if (btnLabel) {
        btnLabel.textContent = sgGettext('CLOSE FILTERS');
      }
      updateSelectModeState();

      const focusTarget = isSelectionActive()
        ? (document.getElementById('photo-select-all-btn') || document.getElementById('photo-select-cancel-btn'))
        : closeBtn;
      if (focusTarget && !focusTarget.hidden && typeof focusTarget.focus === 'function') {
        setTimeout(() => {
          if (isOpen) {
            focusTarget.focus({ preventScroll: true });
          }
        }, 20);
      }
    } else {
      if (!wasOpen) {
        return;
      }
      isOpen = false;
      drawer.classList.remove('open');
      drawer.setAttribute('aria-hidden', 'true');
      if (backdrop) {
        backdrop.classList.remove('show');
        backdrop.setAttribute('aria-hidden', 'true');
      }
      toggleBtn.classList.remove('is-open');
      toggleBtn.setAttribute('aria-expanded', 'false');
      toggleBtn.setAttribute('aria-label', sgGettext('Open filters and controls'));
      if (btnLabel) {
        btnLabel.textContent = sgGettext('FILTERS');
      }
      updateSelectScrollClearance();

      if (restoreFocus && isMobileViewport()) {
        if (
          drawer.contains(document.activeElement) ||
          document.activeElement === toggleBtn ||
          document.activeElement === document.body
        ) {
          if (typeof toggleBtn.focus === 'function') {
            toggleBtn.focus({ preventScroll: true });
          }
        } else if (
          lastFocusedBeforeOpen &&
          document.contains(lastFocusedBeforeOpen) &&
          !drawer.contains(lastFocusedBeforeOpen) &&
          lastFocusedBeforeOpen.offsetParent !== null &&
          typeof lastFocusedBeforeOpen.focus === 'function'
        ) {
          lastFocusedBeforeOpen.focus({ preventScroll: true });
        } else if (typeof toggleBtn.focus === 'function') {
          toggleBtn.focus({ preventScroll: true });
        }
      }
      lastFocusedBeforeOpen = null;
    }
  }

  function syncControlsPlacement() {
    if (isMobileViewport()) {
      if (toolbarControls.parentElement !== drawerBody) {
        drawerBody.appendChild(toolbarControls);
      }
      if (toolbarSecondary.parentElement !== drawerBody) {
        drawerBody.appendChild(toolbarSecondary);
      }
    } else {
      setDrawerState(false, false);
      if (toolbarControls.parentElement !== toolbarPrimary) {
        toolbarPrimary.appendChild(toolbarControls);
      }
      if (toolbarSecondary.parentElement !== mainContent) {
        if (scrollPane && scrollPane.parentElement === mainContent) {
          mainContent.insertBefore(toolbarSecondary, scrollPane);
        } else {
          mainContent.appendChild(toolbarSecondary);
        }
      }
    }
    updateSelectModeState();
  }

  window.sgCloseMobileFilterDrawer = () => setDrawerState(false, false);

  syncControlsPlacement();
  updateActiveIndicator();
  updateSelectModeState();

  toggleBtn.addEventListener('click', () => {
    setDrawerState(!drawer.classList.contains('open'), true);
  });

  if (closeBtn) {
    closeBtn.addEventListener('click', () => setDrawerState(false, true));
  }

  if (backdrop) {
    backdrop.addEventListener('click', () => setDrawerState(false, true));
  }

  document.addEventListener('keydown', (e) => {
    if (e.key !== 'Escape' || !drawer.classList.contains('open')) {
      return;
    }
    const lightbox = document.getElementById('lightbox-modal');
    const openModal = document.querySelector('.modal-backdrop.show');
    const mobileNavMenu = document.getElementById('mobile-nav-menu');
    const openFolderMenu = document.querySelector('.folder-actions-dropdown:not([hidden])');
    if (
      (lightbox && lightbox.classList.contains('active')) ||
      openModal ||
      (mobileNavMenu && mobileNavMenu.classList.contains('open')) ||
      openFolderMenu
    ) {
      return;
    }
    e.preventDefault();
    setDrawerState(false, true);
  });

  document.addEventListener('sg:selection-changed', () => {
    updateActiveIndicator();
    updateSelectModeState();
  });
  document.addEventListener('sg:photos-changed', () => {
    updateActiveIndicator();
    updateSelectModeState();
  });

  if (typeof ResizeObserver === 'function') {
    const drawerResizeObserver = new ResizeObserver(() => {
      updateSelectScrollClearance();
    });
    drawerResizeObserver.observe(drawer);
  }

  const searchInput = document.getElementById('gallery-search-input');
  if (searchInput) {
    searchInput.addEventListener('input', updateActiveIndicator);
  }

  if (mobileMq && typeof mobileMq.addEventListener === 'function') {
    mobileMq.addEventListener('change', syncControlsPlacement);
  }
  window.addEventListener('resize', syncControlsPlacement, { passive: true });
}

/* ==========================================================================
   Modals Management
   ========================================================================== */
function openAddFolderModal() {
  const addFolderModal = document.getElementById('add-folder-modal');
  const errorBanner = document.getElementById('add-folder-error');
  const input = document.getElementById('folder-name-input');
  const parentSelect = document.getElementById('folder-parent-select');

  if (!addFolderModal) return;
  if (errorBanner) {
    errorBanner.textContent = '';
    errorBanner.hidden = true;
  }
  if (input) input.value = '';
  if (parentSelect) parentSelect.value = '';
  addFolderModal.classList.add('show');
  if (input) {
    setTimeout(() => input.focus(), 50);
  }
}

function clearUploadError() {
  const errorBanner = document.getElementById('upload-error');
  const dropzone = document.getElementById('upload-dropzone');
  const fileInput = document.getElementById('upload-file-input');

  if (errorBanner) {
    errorBanner.textContent = '';
    errorBanner.hidden = true;
  }
  if (dropzone) {
    dropzone.classList.remove('has-error');
  }
  if (fileInput) {
    fileInput.removeAttribute('aria-invalid');
    fileInput.removeAttribute('aria-describedby');
  }
}

function openUploadModal() {
  const uploadModal = document.getElementById('upload-modal');
  const uploadSubmitBtn = document.getElementById('upload-submit-btn');
  const fileInput = document.getElementById('upload-file-input');

  if (!uploadModal) return;
  clearUploadError();
  if (uploadSubmitBtn) {
    uploadSubmitBtn.disabled = false;
    uploadSubmitBtn.textContent = sgGettext('UPLOAD FILES');
  }
  uploadModal.classList.add('show');
  if (fileInput) {
    setTimeout(() => fileInput.focus(), 50);
  }
}

function initModals() {
  // Add Folder Modal (Header + Sidebar triggers)
  const addFolderBtn = document.getElementById('add-folder-btn');
  const sidebarAddFolderBtn = document.getElementById('sidebar-add-folder-btn');
  const addFolderModal = document.getElementById('add-folder-modal');
  const addFolderClose = document.getElementById('add-folder-close');
  const addFolderCancel = document.getElementById('add-folder-cancel');
  const sidebar = document.getElementById('app-sidebar');
  const sidebarBackdrop = document.getElementById('sidebar-backdrop');

  if (addFolderBtn && addFolderModal) {
    addFolderBtn.addEventListener('click', openAddFolderModal);
  }

  if (sidebarAddFolderBtn && addFolderModal) {
    sidebarAddFolderBtn.addEventListener('click', () => {
      if (window.innerWidth <= 768 && sidebar) {
        sidebar.classList.remove('open');
        if (sidebarBackdrop) sidebarBackdrop.classList.remove('show');
      }
      openAddFolderModal();
    });
  }

  const closeFolderModal = () => addFolderModal && addFolderModal.classList.remove('show');
  if (addFolderClose) addFolderClose.addEventListener('click', closeFolderModal);
  if (addFolderCancel) addFolderCancel.addEventListener('click', closeFolderModal);

  // Upload Modal
  const uploadBtn = document.getElementById('upload-modal-btn');
  const uploadModal = document.getElementById('upload-modal');
  const uploadClose = document.getElementById('upload-close');
  const uploadCancel = document.getElementById('upload-cancel');

  if (uploadBtn && uploadModal) {
    uploadBtn.addEventListener('click', openUploadModal);
  }

  const closeUploadModal = () => {
    if (uploadModal) uploadModal.classList.remove('show');
    clearUploadError();
  };
  if (uploadClose) uploadClose.addEventListener('click', closeUploadModal);
  if (uploadCancel) uploadCancel.addEventListener('click', closeUploadModal);

  const closeDeleteModal = () => {
    const delModal = document.getElementById('delete-folder-modal');
    if (delModal) delModal.classList.remove('show');
  };
  const delClose = document.getElementById('delete-folder-close');
  const delCancel = document.getElementById('delete-folder-cancel');
  if (delClose) delClose.addEventListener('click', closeDeleteModal);
  if (delCancel) delCancel.addEventListener('click', closeDeleteModal);

  const closeRenameModal = () => {
    const renameModal = document.getElementById('rename-folder-modal');
    if (renameModal) renameModal.classList.remove('show');
  };
  const renameClose = document.getElementById('rename-folder-close');
  const renameCancel = document.getElementById('rename-folder-cancel');
  if (renameClose) renameClose.addEventListener('click', closeRenameModal);
  if (renameCancel) renameCancel.addEventListener('click', closeRenameModal);

  const closeAddChildModal = () => {
    const addChildModal = document.getElementById('add-child-folder-modal');
    if (addChildModal) addChildModal.classList.remove('show');
  };
  const addChildClose = document.getElementById('add-child-folder-close');
  const addChildCancel = document.getElementById('add-child-folder-cancel');
  if (addChildClose) addChildClose.addEventListener('click', closeAddChildModal);
  if (addChildCancel) addChildCancel.addEventListener('click', closeAddChildModal);

  // Close modals on escape key
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeFolderModal();
      closeUploadModal();
      closeDeleteModal();
      closeRenameModal();
      closeAddChildModal();
    }
  });
}

/* ==========================================================================
   Folder CRUD Actions
   ========================================================================== */
function initFolderActions() {
  // Add Folder Form (inline UI validation error + redirect on success)
  const addFolderForm = document.getElementById('add-folder-form');
  const addFolderError = document.getElementById('add-folder-error');
  const folderNameInput = document.getElementById('folder-name-input');

  if (addFolderForm) {
    addFolderForm.addEventListener('submit', (e) => {
      e.preventDefault();
      if (addFolderError) {
        addFolderError.textContent = '';
        addFolderError.hidden = true;
      }

      fetch(addFolderForm.action, {
        method: 'POST',
        headers: {
          'X-CSRFToken': getCsrfToken(),
          'X-Requested-With': 'XMLHttpRequest',
        },
        body: new FormData(addFolderForm),
      })
      .then(res => res.json().then(data => ({ ok: res.ok, data })))
      .then(({ ok, data }) => {
        if (ok && data && data.success) {
          window.location = `/?folder=${encodeURIComponent(data.id)}`;
        } else {
          const message = (data && data.error) ? data.error : sgGettext('Please provide a valid folder name.');
          if (addFolderError) {
            addFolderError.textContent = message;
            addFolderError.hidden = false;
          }
          if (folderNameInput) {
            folderNameInput.focus();
          }
        }
      })
      .catch(() => {
        if (addFolderError) {
          addFolderError.textContent = sgGettext('Network error creating folder. Please try again.');
          addFolderError.hidden = false;
        }
      });
    });
  }

  // Folder Delete Buttons (Safe Non-Empty Confirmation Flow)
  const deleteModal = document.getElementById('delete-folder-modal');
  const deleteTitle = document.getElementById('delete-folder-title');
  const deleteMessage = document.getElementById('delete-folder-message');
  const deleteError = document.getElementById('delete-folder-error');
  const deleteConfirmBtn = document.getElementById('delete-folder-confirm-btn');
  let pendingDeleteState = null;

  function performFolderDelete(folderId, confirmRecursive) {
    return fetch(`/gallery/folder/${folderId}/delete/`, {
      method: 'POST',
      headers: {
        'X-CSRFToken': getCsrfToken(),
        'Content-Type': 'application/json',
        'X-Requested-With': 'XMLHttpRequest',
      },
      body: JSON.stringify({ confirm_recursive: Boolean(confirmRecursive) }),
    }).then(res => res.json().then(data => ({ status: res.status, ok: res.ok, data })));
  }

  function openDeleteConfirmationModal(state) {
    pendingDeleteState = state;
    if (!deleteModal) return;
    if (deleteError) {
      deleteError.textContent = '';
      deleteError.hidden = true;
    }
    if (state.requiresRecursive) {
      if (deleteTitle) deleteTitle.textContent = sgGettext('CONFIRM RECURSIVE DELETE');
      if (deleteMessage) {
        const subLabel = sgInterpolate(
          sgNgettext('%(count)s subfolder', '%(count)s subfolders', state.childCount),
          { count: state.childCount },
        );
        const phoLabel = sgInterpolate(
          sgNgettext('%(count)s photo', '%(count)s photos', state.photoCount),
          { count: state.photoCount },
        );
        deleteMessage.textContent = sgInterpolate(
          sgGettext('Folder "%(name)s" is not empty (%(subfolders)s, %(photos)s). Deleting it will permanently delete all nested subfolders and photos.'),
          { name: state.folderName, subfolders: subLabel, photos: phoLabel },
        );
      }
      if (deleteConfirmBtn) deleteConfirmBtn.textContent = sgGettext('DELETE EVERYTHING');
    } else {
      if (deleteTitle) deleteTitle.textContent = sgGettext('DELETE FOLDER');
      if (deleteMessage) {
        deleteMessage.textContent = sgInterpolate(
          sgGettext('Are you sure you want to delete empty folder "%(name)s"?'),
          { name: state.folderName },
        );
      }
      if (deleteConfirmBtn) deleteConfirmBtn.textContent = sgGettext('DELETE FOLDER');
    }
    deleteModal.classList.add('show');
    if (deleteConfirmBtn) {
      setTimeout(() => deleteConfirmBtn.focus(), 50);
    }
  }

  if (deleteConfirmBtn) {
    deleteConfirmBtn.addEventListener('click', () => {
      if (!pendingDeleteState) return;
      const { folderId, folderName, requiresRecursive } = pendingDeleteState;
      deleteConfirmBtn.disabled = true;
      performFolderDelete(folderId, requiresRecursive)
        .then(({ ok, data }) => {
          deleteConfirmBtn.disabled = false;
          if (ok && data && data.success) {
            window.location = data.parent_id ? `/?folder=${encodeURIComponent(data.parent_id)}` : '/';
          } else if (data && data.requires_confirmation) {
            openDeleteConfirmationModal({
              folderId,
              folderName,
              requiresRecursive: true,
              childCount: data.child_folder_count || 0,
              photoCount: data.photo_count || 0,
            });
          } else if (deleteError) {
            deleteError.textContent = (data && data.error) ? data.error : sgGettext('Failed to delete folder.');
            deleteError.hidden = false;
          }
        })
        .catch(() => {
          deleteConfirmBtn.disabled = false;
          if (deleteError) {
            deleteError.textContent = sgGettext('Network error deleting folder.');
            deleteError.hidden = false;
          }
        });
    });
  }

  const foldersContainer = document.getElementById('folders-list-container');
  const foldersTree = document.getElementById('folders-tree');

  function validateFolderNameClient(rawName) {
    const trimmed = (rawName || '').trim().replace(/\s+/g, ' ');
    if (!trimmed || trimmed.length > 255) {
      return { valid: false, error: sgGettext('Please provide a valid folder name.') };
    }
    if (
      trimmed.includes('/') ||
      trimmed.includes('\\') ||
      trimmed === '.' ||
      trimmed === '..' ||
      /^[A-Za-z]:/.test(trimmed)
    ) {
      return { valid: false, error: sgGettext('Folder name cannot be a filesystem path or contain path separators.') };
    }
    return { valid: true, name: trimmed };
  }

  function createSvgEl(tag, attrs) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
    return el;
  }

  function buildFolderIconSvg(size = 15) {
    const svg = createSvgEl('svg', {
      class: 'folder-icon',
      width: size,
      height: size,
      viewBox: '0 0 24 24',
      fill: 'none',
      stroke: 'currentColor',
      'stroke-width': '2',
      'stroke-linecap': 'round',
      'stroke-linejoin': 'round',
      'aria-hidden': 'true',
    });
    svg.appendChild(createSvgEl('path', {
      d: 'M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z',
    }));
    return svg;
  }

  function buildSidebarFolderNode(folderId, folderName, depth) {
    const li = document.createElement('li');
    li.className = 'folder-tree-node';
    li.setAttribute('role', 'treeitem');
    li.setAttribute('aria-selected', 'false');
    li.setAttribute('data-folder-id', String(folderId));
    li.setAttribute('data-depth', String(depth));

    const itemDiv = document.createElement('div');
    itemDiv.className = 'folder-item';

    const spacer = document.createElement('span');
    spacer.className = 'folder-toggle-spacer';
    spacer.setAttribute('aria-hidden', 'true');
    itemDiv.appendChild(spacer);

    const link = document.createElement('a');
    link.href = `/?folder=${encodeURIComponent(folderId)}`;
    link.className = 'folder-item-left';
    link.appendChild(buildFolderIconSvg(15));
    const nameSpan = document.createElement('span');
    nameSpan.className = 'folder-name';
    nameSpan.title = folderName;
    nameSpan.textContent = folderName;
    link.appendChild(nameSpan);
    itemDiv.appendChild(link);

    const wrap = document.createElement('div');
    wrap.className = 'folder-actions-menu-wrap';

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'folder-actions-btn';
    trigger.setAttribute('data-folder-id', String(folderId));
    trigger.setAttribute('aria-haspopup', 'menu');
    trigger.setAttribute('aria-expanded', 'false');
    trigger.setAttribute('aria-controls', `folder-actions-menu-${folderId}`);
    trigger.setAttribute('aria-label', sgInterpolate(sgGettext('Open actions for %(name)s'), { name: folderName }));
    trigger.title = sgInterpolate(sgGettext('Open actions for %(name)s'), { name: folderName });
    const dotsSvg = createSvgEl('svg', { width: 14, height: 14, viewBox: '0 0 24 24', fill: 'currentColor', 'aria-hidden': 'true' });
    [5, 12, 19].forEach(cy => dotsSvg.appendChild(createSvgEl('circle', { cx: 12, cy, r: 2 })));
    trigger.appendChild(dotsSvg);
    wrap.appendChild(trigger);

    const dropdown = document.createElement('div');
    dropdown.className = 'folder-actions-dropdown';
    dropdown.id = `folder-actions-menu-${folderId}`;
    dropdown.setAttribute('role', 'menu');
    dropdown.setAttribute('aria-label', sgInterpolate(sgGettext('Actions for %(name)s'), { name: folderName }));
    dropdown.hidden = true;

    const makeMenuItem = (extraClass, label, iconBuilder) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = `folder-action-menu-item ${extraClass}`;
      btn.setAttribute('role', 'menuitem');
      btn.setAttribute('data-folder-id', String(folderId));
      btn.setAttribute('data-folder-name', folderName);
      btn.appendChild(iconBuilder());
      const span = document.createElement('span');
      span.textContent = label;
      btn.appendChild(span);
      return btn;
    };

    dropdown.appendChild(makeMenuItem('folder-action-add-child add-child-folder-btn', sgGettext('Add child folder'), () => {
      const svg = createSvgEl('svg', { width: 13, height: 13, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
      svg.appendChild(createSvgEl('path', { d: 'M22 19a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h5l2 3h9a2 2 0 0 1 2 2z' }));
      svg.appendChild(createSvgEl('line', { x1: 12, y1: 11, x2: 12, y2: 17 }));
      svg.appendChild(createSvgEl('line', { x1: 9, y1: 14, x2: 15, y2: 14 }));
      return svg;
    }));
    dropdown.appendChild(makeMenuItem('folder-action-rename rename-folder-btn', sgGettext('Rename'), () => {
      const svg = createSvgEl('svg', { width: 13, height: 13, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
      svg.appendChild(createSvgEl('path', { d: 'M12 20h9' }));
      svg.appendChild(createSvgEl('path', { d: 'M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z' }));
      return svg;
    }));
    dropdown.appendChild(makeMenuItem('folder-action-delete delete-folder-btn', sgGettext('Delete'), () => {
      const svg = createSvgEl('svg', { width: 13, height: 13, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
      svg.appendChild(createSvgEl('polyline', { points: '3 6 5 6 21 6' }));
      svg.appendChild(createSvgEl('path', { d: 'M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2' }));
      return svg;
    }));

    wrap.appendChild(dropdown);
    itemDiv.appendChild(wrap);
    li.appendChild(itemDiv);
    return li;
  }

  function insertChildFolderIntoSidebarBranch(parentId, folderId, folderName) {
    if (!foldersTree) return;
    const parentNode = foldersTree.querySelector(`.folder-tree-node[data-folder-id="${parentId}"]`);
    if (!parentNode) return;

    const parentDepth = parseInt(parentNode.getAttribute('data-depth') || '0', 10);
    const parentItem = parentNode.querySelector(':scope > .folder-item');
    if (parentItem) {
      const existingSpacer = parentItem.querySelector(':scope > .folder-toggle-spacer');
      if (existingSpacer) {
        const toggleBtn = document.createElement('button');
        toggleBtn.type = 'button';
        toggleBtn.className = 'folder-toggle-btn expanded';
        toggleBtn.setAttribute('data-folder-id', String(parentId));
        toggleBtn.setAttribute('aria-expanded', 'true');
        toggleBtn.setAttribute('aria-controls', `folder-children-${parentId}`);
        const parentTitle = parentItem.querySelector('.folder-name');
        const parentLabel = parentTitle ? parentTitle.textContent.trim() : sgGettext('folder');
        toggleBtn.setAttribute('aria-label', sgInterpolate(sgGettext('Toggle %(name)s subfolders'), { name: parentLabel }));
        toggleBtn.title = sgGettext('Expand or collapse subfolders');
        const chevSvg = createSvgEl('svg', { class: 'folder-toggle-chevron', width: 12, height: 12, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 2.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
        chevSvg.appendChild(createSvgEl('polyline', { points: '9 18 15 12 9 6' }));
        toggleBtn.appendChild(chevSvg);
        existingSpacer.replaceWith(toggleBtn);
      }
    }

    let childGroup = parentNode.querySelector(':scope > .folder-tree-children');
    if (!childGroup) {
      childGroup = document.createElement('ul');
      childGroup.className = 'folder-tree-children';
      childGroup.id = `folder-children-${parentId}`;
      childGroup.setAttribute('role', 'group');
      parentNode.appendChild(childGroup);
    }

    const newNode = buildSidebarFolderNode(folderId, folderName, parentDepth + 1);
    const newKey = folderName.toLowerCase();
    const existingNodes = Array.from(childGroup.querySelectorAll(':scope > .folder-tree-node'));
    const insertBeforeNode = existingNodes.find(existing => {
      const nameEl = existing.querySelector(':scope > .folder-item > .folder-item-left > .folder-name');
      const existingName = nameEl ? nameEl.textContent.trim().toLowerCase() : '';
      return existingName.localeCompare(newKey) > 0;
    });
    if (insertBeforeNode) {
      childGroup.insertBefore(newNode, insertBeforeNode);
    } else {
      childGroup.appendChild(newNode);
    }

    if (typeof foldersTree._setNodeExpanded === 'function') {
      foldersTree._setNodeExpanded(parentNode, true, true);
    } else {
      childGroup.hidden = false;
      parentNode.setAttribute('aria-expanded', 'true');
    }
  }

  function insertChildFolderIntoMainGridIfOpen(parentId, folderId, folderName) {
    const scrollPane = document.getElementById('gallery-scroll-pane');
    if (!scrollPane) return;
    const activeFolderId = scrollPane.getAttribute('data-active-folder-id') || '';
    if (activeFolderId !== String(parentId)) {
      return;
    }

    const emptyState = scrollPane.querySelector('.empty-gallery-state');
    if (emptyState) {
      emptyState.remove();
    }

    let section = scrollPane.querySelector('.child-folders-section');
    let grid = document.getElementById('child-folders-grid');
    if (!section || !grid) {
      section = document.createElement('section');
      section.className = 'child-folders-section';
      section.setAttribute('aria-label', sgGettext('Subfolders'));

      const header = document.createElement('div');
      header.className = 'child-folders-header';
      header.textContent = sgInterpolate(sgGettext('SUBFOLDERS (%(count)s)'), { count: 0 });
      section.appendChild(header);

      grid = document.createElement('div');
      grid.className = 'folder-grid';
      grid.id = 'child-folders-grid';
      section.appendChild(grid);

      const photoGrid = document.getElementById('main-photo-grid');
      if (photoGrid) {
        scrollPane.insertBefore(section, photoGrid);
      } else {
        scrollPane.appendChild(section);
      }
    }

    const card = document.createElement('a');
    card.href = `/?folder=${encodeURIComponent(folderId)}`;
    card.className = 'folder-card';
    card.setAttribute('data-folder-id', String(folderId));

    const iconSpan = document.createElement('span');
    iconSpan.className = 'folder-card-icon';
    iconSpan.setAttribute('aria-hidden', 'true');
    iconSpan.appendChild(buildFolderIconSvg(18));

    const bodySpan = document.createElement('span');
    bodySpan.className = 'folder-card-body';
    const nameSpan = document.createElement('span');
    nameSpan.className = 'folder-card-name';
    nameSpan.title = folderName;
    nameSpan.textContent = folderName;
    const metaSpan = document.createElement('span');
    metaSpan.className = 'folder-card-meta';
    metaSpan.textContent = `${sgGettext('FOLDER')} · ${sgInterpolate(sgNgettext('1 photo', '%(count)s photos', 0), { count: 0 })}`;
    bodySpan.appendChild(nameSpan);
    bodySpan.appendChild(metaSpan);

    const chevSvg = createSvgEl('svg', { class: 'folder-card-chevron', width: 14, height: 14, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', 'stroke-width': 2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
    chevSvg.appendChild(createSvgEl('polyline', { points: '9 18 15 12 9 6' }));

    card.appendChild(iconSpan);
    card.appendChild(bodySpan);
    card.appendChild(chevSvg);

    const newKey = folderName.toLowerCase();
    const existingCards = Array.from(grid.querySelectorAll('.folder-card'));
    const insertBeforeCard = existingCards.find(c => {
      const n = c.querySelector('.folder-card-name');
      return (n ? n.textContent.trim().toLowerCase() : '').localeCompare(newKey) > 0;
    });
    if (insertBeforeCard) {
      grid.insertBefore(card, insertBeforeCard);
    } else {
      grid.appendChild(card);
    }

    const headerEl = section.querySelector('.child-folders-header');
    if (headerEl) {
      headerEl.textContent = sgInterpolate(
        sgGettext('SUBFOLDERS (%(count)s)'),
        { count: grid.querySelectorAll('.folder-card').length },
      );
    }
  }

  const closeAllFolderMenus = (restoreFocusToTrigger = false) => {
    let focusedTrigger = null;
    document.querySelectorAll('.folder-actions-dropdown:not([hidden])').forEach(menu => {
      menu.hidden = true;
      menu.classList.remove('open-up');
      const wrap = menu.closest('.folder-actions-menu-wrap');
      const trigger = wrap && wrap.querySelector('.folder-actions-btn');
      const item = menu.closest('.folder-item');
      if (item) item.classList.remove('menu-open');
      if (trigger) {
        trigger.setAttribute('aria-expanded', 'false');
        if (restoreFocusToTrigger && wrap && wrap.contains(document.activeElement)) {
          focusedTrigger = trigger;
        }
      }
    });
    if (focusedTrigger) {
      focusedTrigger.focus();
    }
  };

  if (foldersTree) {
    foldersTree.addEventListener('click', (e) => {
      const btn = e.target.closest('.folder-actions-btn');
      if (!btn) return;
      e.preventDefault();
      e.stopPropagation();

      const wrap = btn.closest('.folder-actions-menu-wrap');
      const dropdown = wrap && wrap.querySelector('.folder-actions-dropdown');
      const item = btn.closest('.folder-item');
      if (!dropdown) return;

      const isCurrentlyOpen = !dropdown.hidden;
      closeAllFolderMenus(false);
      if (isCurrentlyOpen) {
        return;
      }

      dropdown.classList.remove('open-up');
      dropdown.hidden = false;
      btn.setAttribute('aria-expanded', 'true');
      if (item) item.classList.add('menu-open');

      if (foldersContainer) {
        const containerRect = foldersContainer.getBoundingClientRect();
        const menuRect = dropdown.getBoundingClientRect();
        if (menuRect.bottom > containerRect.bottom - 4) {
          dropdown.classList.add('open-up');
        }
      }

      if (e.detail === 0) {
        const firstItem = dropdown.querySelector('[role="menuitem"]');
        if (firstItem) firstItem.focus();
      }
    });

    foldersTree.addEventListener('keydown', (e) => {
      const btn = e.target.closest('.folder-actions-btn');
      if (btn && e.key === 'ArrowDown') {
        e.preventDefault();
        e.stopPropagation();
        const wrap = btn.closest('.folder-actions-menu-wrap');
        const dropdown = wrap && wrap.querySelector('.folder-actions-dropdown');
        if (dropdown && dropdown.hidden) {
          btn.click();
        }
        const firstItem = dropdown && dropdown.querySelector('[role="menuitem"]');
        if (firstItem) firstItem.focus();
      }
    });
  }

  document.addEventListener('click', (e) => {
    if (!e.target.closest('.folder-actions-menu-wrap')) {
      closeAllFolderMenus(false);
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      const openMenu = document.querySelector('.folder-actions-dropdown:not([hidden])');
      if (openMenu) {
        e.preventDefault();
        e.stopPropagation();
        closeAllFolderMenus(true);
      }
    }
  });

  const handleDeleteFolderBtnClick = (btn) => {
    closeAllFolderMenus(false);
    const folderId = btn.getAttribute('data-folder-id');
    const folderName = btn.getAttribute('data-folder-name');

    if (!deleteModal) {
      if (confirm(sgInterpolate(sgGettext('Delete folder "%(name)s"?'), { name: folderName }))) {
        performFolderDelete(folderId, false).then(({ ok, data }) => {
          if (ok && data.success) {
            window.location = '/';
          } else if (data && data.requires_confirmation) {
            if (confirm(`${data.error}\n\n${sgGettext('Proceed with recursive deletion?')}`)) {
              performFolderDelete(folderId, true).then(({ ok: ok2, data: d2 }) => {
                if (ok2 && d2.success) window.location = '/';
              });
            }
          }
        });
      }
      return;
    }

    openDeleteConfirmationModal({
      folderId,
      folderName,
      requiresRecursive: false,
      childCount: 0,
      photoCount: 0,
    });
  };

  if (foldersTree) {
    foldersTree.addEventListener('click', (e) => {
      const delBtn = e.target.closest('.delete-folder-btn');
      if (!delBtn) return;
      e.preventDefault();
      e.stopPropagation();
      handleDeleteFolderBtnClick(delBtn);
    });
  }

  // Rename Folder Modal & In-Place UI Updates
  const renameModal = document.getElementById('rename-folder-modal');
  const renameForm = document.getElementById('rename-folder-form');
  const renameInput = document.getElementById('rename-folder-name-input');
  const renameError = document.getElementById('rename-folder-error');
  const renameSubmitBtn = document.getElementById('rename-folder-submit-btn');
  const renameCancelBtn = document.getElementById('rename-folder-cancel');
  const renameCloseBtn = document.getElementById('rename-folder-close');

  if (renameModal && renameForm && renameInput) {
    let activeRenameFolderId = null;
    let isRenaming = false;
    let lastFocusedBeforeRename = null;

    const clearRenameError = () => {
      if (renameError) {
        renameError.textContent = '';
        renameError.hidden = true;
      }
    };

    const showRenameError = (msg) => {
      if (renameError) {
        renameError.textContent = msg;
        renameError.hidden = false;
      }
    };

    const closeRenameModalAndRestoreFocus = () => {
      if (isRenaming || !renameModal.classList.contains('show')) return;
      renameModal.classList.remove('show');
      clearRenameError();
      activeRenameFolderId = null;
      if (lastFocusedBeforeRename && typeof lastFocusedBeforeRename.focus === 'function' && document.contains(lastFocusedBeforeRename)) {
        lastFocusedBeforeRename.focus();
      }
    };

    const updateFolderNameInDom = (folderId, newName) => {
      const idStr = String(folderId);
      const sidebarNode = document.querySelector(`.folder-tree-node[data-folder-id="${idStr}"]`);
      if (sidebarNode) {
        const nameEl = sidebarNode.querySelector(':scope > .folder-item > .folder-item-left > .folder-name');
        if (nameEl) {
          nameEl.textContent = newName;
          nameEl.setAttribute('title', newName);
        }
        const actionsBtn = sidebarNode.querySelector(':scope > .folder-item .folder-actions-btn');
        if (actionsBtn) {
          actionsBtn.setAttribute('aria-label', sgInterpolate(sgGettext('Open actions for %(name)s'), { name: newName }));
          actionsBtn.setAttribute('title', sgInterpolate(sgGettext('Open actions for %(name)s'), { name: newName }));
        }
        const dropdown = sidebarNode.querySelector(':scope > .folder-item .folder-actions-dropdown');
        if (dropdown) {
          dropdown.setAttribute('aria-label', sgInterpolate(sgGettext('Actions for %(name)s'), { name: newName }));
        }
        sidebarNode.querySelectorAll(':scope > .folder-item .rename-folder-btn, :scope > .folder-item .delete-folder-btn').forEach(btn => {
          btn.setAttribute('data-folder-name', newName);
        });
      }

      // Update breadcrumb ancestor or current folder if in active path
      document.querySelectorAll(`.breadcrumb-ancestor[data-folder-id="${idStr}"], .breadcrumb-current[data-folder-id="${idStr}"]`).forEach(el => {
        el.textContent = newName.toUpperCase();
        if (el.classList.contains('breadcrumb-current')) {
          document.title = `${newName} — ${sgGettext('Sane Gallery')}`;
        }
      });

      // Update main-content folder card and destination picker option if present
      document.querySelectorAll(`#child-folders-grid .folder-card[data-folder-id="${idStr}"] .folder-card-name`).forEach(el => {
        el.textContent = newName;
        el.setAttribute('title', newName);
      });
      document.querySelectorAll(`#move-folder-tree .move-folder-option-btn[data-folder-id="${idStr}"] .move-folder-option-name`).forEach(el => {
        el.textContent = newName;
      });
    };

    if (foldersTree) {
      foldersTree.addEventListener('click', (e) => {
        const btn = e.target.closest('.rename-folder-btn');
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();

        const wrap = btn.closest('.folder-actions-menu-wrap');
        const trigger = wrap && wrap.querySelector('.folder-actions-btn');
        lastFocusedBeforeRename = trigger || btn;
        closeAllFolderMenus(false);

        activeRenameFolderId = btn.getAttribute('data-folder-id');
        const currentName = btn.getAttribute('data-folder-name') || '';

        clearRenameError();
        renameForm.action = `/gallery/folder/${encodeURIComponent(activeRenameFolderId)}/update/`;
        renameInput.value = currentName;
        if (renameSubmitBtn) {
          renameSubmitBtn.disabled = false;
          renameSubmitBtn.textContent = sgGettext('RENAME');
        }
        renameModal.classList.add('show');
        setTimeout(() => {
          renameInput.focus();
          renameInput.select();
        }, 30);
      });
    }

    if (renameCancelBtn) renameCancelBtn.addEventListener('click', closeRenameModalAndRestoreFocus);
    if (renameCloseBtn) renameCloseBtn.addEventListener('click', closeRenameModalAndRestoreFocus);
    renameModal.addEventListener('click', (e) => {
      if (e.target === renameModal) {
        closeRenameModalAndRestoreFocus();
      }
    });

    renameForm.addEventListener('submit', (e) => {
      e.preventDefault();
      if (isRenaming || !activeRenameFolderId) return;

      const check = validateFolderNameClient(renameInput.value);
      if (!check.valid) {
        showRenameError(check.error);
        renameInput.focus();
        return;
      }
      const trimmedName = check.name;

      isRenaming = true;
      clearRenameError();
      if (renameSubmitBtn) {
        renameSubmitBtn.disabled = true;
        renameSubmitBtn.textContent = sgGettext('RENAMING...');
      }
      if (renameCancelBtn) renameCancelBtn.disabled = true;

      const formData = new FormData();
      formData.append('name', trimmedName);

      fetch(renameForm.action, {
        method: 'POST',
        headers: {
          'X-CSRFToken': getCsrfToken(),
          'X-Requested-With': 'XMLHttpRequest',
        },
        body: formData,
      })
      .then(async (res) => {
        let data = null;
        try {
          data = await res.json();
        } catch (_e) {
          data = null;
        }
        return { ok: res.ok, status: res.status, data };
      })
      .then(({ ok, status, data }) => {
        isRenaming = false;
        if (renameSubmitBtn) {
          renameSubmitBtn.disabled = false;
          renameSubmitBtn.textContent = sgGettext('RENAME');
        }
        if (renameCancelBtn) renameCancelBtn.disabled = false;

        if (ok && data && data.success) {
          const updatedName = data.name || trimmedName;
          const updatedId = data.id || activeRenameFolderId;
          updateFolderNameInDom(updatedId, updatedName);
          closeRenameModalAndRestoreFocus();
          showToast(sgInterpolate(sgGettext("Folder renamed to '%(name)s'."), { name: updatedName }), 'success');
        } else {
          const msg = (data && data.error)
            ? data.error
            : (status === 403
              ? sgGettext('Security verification (CSRF) failed. Please refresh the page and try again.')
              : sgGettext('Failed to rename folder.'));
          showRenameError(msg);
          renameInput.focus();
        }
      })
      .catch(() => {
        isRenaming = false;
        if (renameSubmitBtn) {
          renameSubmitBtn.disabled = false;
          renameSubmitBtn.textContent = sgGettext('RENAME');
        }
        if (renameCancelBtn) renameCancelBtn.disabled = false;
        showRenameError(sgGettext('Network error renaming folder. Please try again.'));
        renameInput.focus();
      });
    });
  }

  // Add Child Folder Modal & Live Branch/Grid Refresh (No Auto-Navigation)
  const addChildModal = document.getElementById('add-child-folder-modal');
  const addChildForm = document.getElementById('add-child-folder-form');
  const addChildParentInput = document.getElementById('child-folder-parent-input');
  const addChildParentLabel = document.getElementById('add-child-folder-parent-name');
  const addChildNameInput = document.getElementById('child-folder-name-input');
  const addChildError = document.getElementById('add-child-folder-error');
  const addChildSubmitBtn = document.getElementById('add-child-folder-submit-btn');
  const addChildCancelBtn = document.getElementById('add-child-folder-cancel');
  const addChildCloseBtn = document.getElementById('add-child-folder-close');

  if (addChildModal && addChildForm && addChildParentInput && addChildNameInput) {
    let isCreatingChild = false;
    let lastFocusedBeforeAddChild = null;

    const clearAddChildError = () => {
      if (addChildError) {
        addChildError.textContent = '';
        addChildError.hidden = true;
      }
    };

    const showAddChildError = (msg) => {
      if (addChildError) {
        addChildError.textContent = msg;
        addChildError.hidden = false;
      }
    };

    const closeAddChildModalAndRestoreFocus = () => {
      if (isCreatingChild || !addChildModal.classList.contains('show')) return;
      addChildModal.classList.remove('show');
      clearAddChildError();
      addChildParentInput.value = '';
      addChildNameInput.value = '';
      if (lastFocusedBeforeAddChild && typeof lastFocusedBeforeAddChild.focus === 'function' && document.contains(lastFocusedBeforeAddChild)) {
        lastFocusedBeforeAddChild.focus();
      }
    };

    if (foldersTree) {
      foldersTree.addEventListener('click', (e) => {
        const btn = e.target.closest('.add-child-folder-btn');
        if (!btn) return;
        e.preventDefault();
        e.stopPropagation();

        const wrap = btn.closest('.folder-actions-menu-wrap');
        const trigger = wrap && wrap.querySelector('.folder-actions-btn');
        lastFocusedBeforeAddChild = trigger || btn;
        closeAllFolderMenus(false);

        const parentId = btn.getAttribute('data-folder-id') || '';
        const parentName = btn.getAttribute('data-folder-name') || '';

        clearAddChildError();
        addChildParentInput.value = parentId;
        if (addChildParentLabel) {
          addChildParentLabel.textContent = parentName;
        }
        addChildNameInput.value = '';
        if (addChildSubmitBtn) {
          addChildSubmitBtn.disabled = false;
          addChildSubmitBtn.textContent = sgGettext('CREATE FOLDER');
        }
        addChildModal.classList.add('show');
        setTimeout(() => addChildNameInput.focus(), 30);
      });
    }

    if (addChildCancelBtn) addChildCancelBtn.addEventListener('click', closeAddChildModalAndRestoreFocus);
    if (addChildCloseBtn) addChildCloseBtn.addEventListener('click', closeAddChildModalAndRestoreFocus);
    addChildModal.addEventListener('click', (e) => {
      if (e.target === addChildModal) {
        closeAddChildModalAndRestoreFocus();
      }
    });

    addChildForm.addEventListener('submit', (e) => {
      e.preventDefault();
      if (isCreatingChild) return;

      const parentId = (addChildParentInput.value || '').trim();
      if (!parentId) {
        showAddChildError(sgGettext('Selected parent folder does not exist.'));
        return;
      }

      const check = validateFolderNameClient(addChildNameInput.value);
      if (!check.valid) {
        showAddChildError(check.error);
        addChildNameInput.focus();
        return;
      }

      isCreatingChild = true;
      clearAddChildError();
      if (addChildSubmitBtn) {
        addChildSubmitBtn.disabled = true;
        addChildSubmitBtn.textContent = sgGettext('CREATING...');
      }
      if (addChildCancelBtn) addChildCancelBtn.disabled = true;

      const formData = new FormData();
      formData.append('name', check.name);
      formData.append('parent', parentId);

      fetch(addChildForm.action, {
        method: 'POST',
        headers: {
          'X-CSRFToken': getCsrfToken(),
          'X-Requested-With': 'XMLHttpRequest',
        },
        body: formData,
      })
      .then(async (res) => {
        let data = null;
        try {
          data = await res.json();
        } catch (_e) {
          data = null;
        }
        return { ok: res.ok, status: res.status, data };
      })
      .then(({ ok, status, data }) => {
        isCreatingChild = false;
        if (addChildSubmitBtn) {
          addChildSubmitBtn.disabled = false;
          addChildSubmitBtn.textContent = sgGettext('CREATE FOLDER');
        }
        if (addChildCancelBtn) addChildCancelBtn.disabled = false;

        if (ok && data && data.success) {
          const createdId = data.id;
          const createdName = data.name || check.name;
          const createdParentId = data.parent_id || parentId;
          insertChildFolderIntoSidebarBranch(createdParentId, createdId, createdName);
          insertChildFolderIntoMainGridIfOpen(createdParentId, createdId, createdName);
          closeAddChildModalAndRestoreFocus();
          showToast(sgInterpolate(sgGettext("Child folder '%(name)s' created."), { name: createdName }), 'success');
        } else {
          const msg = (data && data.error)
            ? data.error
            : (status === 403
              ? sgGettext('Security verification (CSRF) failed. Please refresh the page and try again.')
              : sgGettext('Please provide a valid folder name.'));
          showAddChildError(msg);
          addChildNameInput.focus();
        }
      })
      .catch(() => {
        isCreatingChild = false;
        if (addChildSubmitBtn) {
          addChildSubmitBtn.disabled = false;
          addChildSubmitBtn.textContent = sgGettext('CREATE FOLDER');
        }
        if (addChildCancelBtn) addChildCancelBtn.disabled = false;
        showAddChildError(sgGettext('Network error creating child folder. Please try again.'));
        addChildNameInput.focus();
      });
    });
  }
}

/* ==========================================================================
   Upload Form & Drag and Drop
   ========================================================================== */
function initUploadForm() {
  const dropzone = document.getElementById('upload-dropzone');
  const fileInput = document.getElementById('upload-file-input');
  const selectedFilesContainer = document.getElementById('selected-files-list');
  const uploadSubmitBtn = document.getElementById('upload-submit-btn');
  const uploadForm = document.getElementById('upload-form');
  const uploadError = document.getElementById('upload-error');

  if (!dropzone || !fileInput) return;

  function showUploadError(message) {
    if (uploadError) {
      uploadError.textContent = message;
      uploadError.hidden = false;
    }
    dropzone.classList.add('has-error');
    fileInput.setAttribute('aria-invalid', 'true');
    fileInput.setAttribute('aria-describedby', 'upload-error');
  }

  function getUploadLimitError(files) {
    const selectedFiles = Array.from(files || []);
    const maxFiles = Number(fileInput.dataset.maxFiles);
    const maxFileSize = Number(fileInput.dataset.maxFileSize);
    const maxTotalSize = Number(fileInput.dataset.maxTotalSize);

    if (selectedFiles.length > maxFiles) {
      return sgInterpolate(sgGettext('You can upload at most %(max_files)s files at once.'), {
        max_files: maxFiles,
      });
    }

    const oversizedFile = selectedFiles.find(file => file.size > maxFileSize);
    if (oversizedFile) {
      return sgInterpolate(sgGettext('%(filename)s exceeds the per-image upload limit of %(max_size)s MB.'), {
        filename: oversizedFile.name,
        max_size: Math.floor(maxFileSize / (1024 * 1024)),
      });
    }

    const totalSize = selectedFiles.reduce((sum, file) => sum + file.size, 0);
    if (totalSize > maxTotalSize) {
      return sgInterpolate(sgGettext('The total size of files in one upload cannot exceed %(max_size)s MB.'), {
        max_size: Math.floor(maxTotalSize / (1024 * 1024)),
      });
    }
    return '';
  }

  dropzone.addEventListener('click', (e) => {
    if (e.target !== fileInput) {
      fileInput.click();
    }
  });

  ['dragenter', 'dragover'].forEach(eventName => {
    dropzone.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.add('drag-over');
    }, false);
  });

  ['dragleave', 'drop'].forEach(eventName => {
    dropzone.addEventListener(eventName, (e) => {
      e.preventDefault();
      e.stopPropagation();
      dropzone.classList.remove('drag-over');
    }, false);
  });

  dropzone.addEventListener('drop', (e) => {
    const dt = e.dataTransfer;
    if (dt && dt.files && dt.files.length > 0) {
      fileInput.files = dt.files;
      clearUploadError();
      renderFileList(dt.files);
      const limitError = getUploadLimitError(dt.files);
      if (limitError) showUploadError(limitError);
    }
  });

  fileInput.addEventListener('change', () => {
    clearUploadError();
    renderFileList(fileInput.files);
    const limitError = getUploadLimitError(fileInput.files);
    if (limitError) showUploadError(limitError);
  });

  function renderFileList(files) {
    if (!selectedFilesContainer) return;
    selectedFilesContainer.innerHTML = '';
    if (!files || files.length === 0) return;

    const summary = document.createElement('div');
    summary.style.fontSize = '12px';
    summary.style.fontWeight = '600';
    summary.style.color = 'var(--text-primary)';
    summary.style.marginBottom = '6px';
    summary.textContent = sgInterpolate(
      sgNgettext('%(count)s file selected:', '%(count)s files selected:', files.length),
      { count: files.length },
    );
    selectedFilesContainer.appendChild(summary);

    const list = document.createElement('div');
    list.style.maxHeight = '120px';
    list.style.overflowY = 'auto';
    list.style.fontSize = '11px';
    list.style.color = 'var(--text-secondary)';

    Array.from(files).slice(0, 10).forEach(file => {
      const item = document.createElement('div');
      item.textContent = `• ${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
      list.appendChild(item);
    });

    if (files.length > 10) {
      const more = document.createElement('div');
      more.textContent = sgInterpolate(sgGettext('... and %(count)s more.'), { count: files.length - 10 });
      list.appendChild(more);
    }

    selectedFilesContainer.appendChild(list);
  }

  if (uploadForm && uploadSubmitBtn) {
    uploadForm.addEventListener('submit', (e) => {
      if (!fileInput.files || fileInput.files.length === 0) {
        e.preventDefault();
        showUploadError(sgGettext('Please select at least one image file to upload.'));
        fileInput.focus();
        return;
      }

      const limitError = getUploadLimitError(fileInput.files);
      if (limitError) {
        e.preventDefault();
        showUploadError(limitError);
        fileInput.focus();
        return;
      }
      clearUploadError();
      uploadSubmitBtn.disabled = true;
      uploadSubmitBtn.textContent = sgGettext('UPLOADING...');
    });
  }
}
