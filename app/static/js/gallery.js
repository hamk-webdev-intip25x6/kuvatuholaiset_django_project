/**
 * Sane Gallery - Main UI & Interaction Script
 */

document.addEventListener('DOMContentLoaded', () => {
  initTheme();
  initSidebar();
  initBreadcrumbScroll();
  initMobileMenu();
  initQuickFavourites();
  initSortDropdown();
  initSearch();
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
      mobileThemeLabel.textContent = (validTheme === 'light') ? 'SWITCH TO DARK THEME' : 'SWITCH TO LIGHT THEME';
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
        if (sidebarBackdrop) {
          sidebarBackdrop.classList.toggle('show', sidebar.classList.contains('open'));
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

  tree.querySelectorAll('.folder-toggle-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      const node = btn.closest('.folder-tree-node');
      const isExpanded = btn.getAttribute('aria-expanded') === 'true';
      setNodeExpanded(node, !isExpanded, true);
    });
  });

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
          btn.setAttribute('aria-label', isFav ? 'Remove from favourites' : 'Add to favourites');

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
              if (itemsCountEl) itemsCountEl.textContent = `${remaining} ITEMS`;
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
   Sort Dropdown Menu
   ========================================================================== */
function initSortDropdown() {
  const sortToggleBtn = document.getElementById('sort-menu-btn');
  const sortDropdown = document.getElementById('sort-dropdown-menu');

  if (!sortToggleBtn || !sortDropdown) return;

  sortToggleBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    sortDropdown.classList.toggle('show');
  });

  document.addEventListener('click', (e) => {
    if (!sortDropdown.contains(e.target) && e.target !== sortToggleBtn) {
      sortDropdown.classList.remove('show');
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
      window.location = url.toString();
    });
  });
}

/* ==========================================================================
   Live Search
   ========================================================================== */
function initSearch() {
  const searchInput = document.getElementById('gallery-search-input');
  if (!searchInput) return;

  searchInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      const query = searchInput.value.trim();
      const url = new URL(window.location);
      if (query) {
        url.searchParams.set('q', query);
      } else {
        url.searchParams.delete('q');
      }
      window.location = url.toString();
    }
  });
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
    uploadSubmitBtn.textContent = 'UPLOAD FILES';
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

  // Close modals on escape key
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeFolderModal();
      closeUploadModal();
      closeDeleteModal();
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
          const message = (data && data.error) ? data.error : 'Please provide a valid folder name.';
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
          addFolderError.textContent = 'Network error creating folder. Please try again.';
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
      if (deleteTitle) deleteTitle.textContent = 'CONFIRM RECURSIVE DELETE';
      if (deleteMessage) {
        deleteMessage.textContent =
          `Folder "${state.folderName}" is not empty (${state.childCount} subfolder(s), ${state.photoCount} photo(s)). ` +
          'Deleting it will permanently delete all nested subfolders and photos.';
      }
      if (deleteConfirmBtn) deleteConfirmBtn.textContent = 'DELETE EVERYTHING';
    } else {
      if (deleteTitle) deleteTitle.textContent = 'DELETE FOLDER';
      if (deleteMessage) {
        deleteMessage.textContent = `Are you sure you want to delete empty folder "${state.folderName}"?`;
      }
      if (deleteConfirmBtn) deleteConfirmBtn.textContent = 'DELETE FOLDER';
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
            deleteError.textContent = (data && data.error) ? data.error : 'Failed to delete folder.';
            deleteError.hidden = false;
          }
        })
        .catch(() => {
          deleteConfirmBtn.disabled = false;
          if (deleteError) {
            deleteError.textContent = 'Network error deleting folder.';
            deleteError.hidden = false;
          }
        });
    });
  }

  const deleteBtns = document.querySelectorAll('.delete-folder-btn');
  deleteBtns.forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();

      const folderId = btn.getAttribute('data-folder-id');
      const folderName = btn.getAttribute('data-folder-name');

      if (!deleteModal) {
        if (confirm(`Delete folder "${folderName}"?`)) {
          performFolderDelete(folderId, false).then(({ ok, data }) => {
            if (ok && data.success) {
              window.location = '/';
            } else if (data && data.requires_confirmation) {
              if (confirm(`${data.error}\n\nProceed with recursive deletion?`)) {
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
    });
  });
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
    }
  });

  fileInput.addEventListener('change', () => {
    if (fileInput.files && fileInput.files.length > 0) {
      clearUploadError();
    }
    renderFileList(fileInput.files);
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
    summary.textContent = `${files.length} file(s) selected:`;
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
      more.textContent = `... and ${files.length - 10} more.`;
      list.appendChild(more);
    }

    selectedFilesContainer.appendChild(list);
  }

  if (uploadForm && uploadSubmitBtn) {
    uploadForm.addEventListener('submit', (e) => {
      if (!fileInput.files || fileInput.files.length === 0) {
        e.preventDefault();
        if (uploadError) {
          uploadError.textContent = 'Please select at least one image file to upload.';
          uploadError.hidden = false;
        }
        dropzone.classList.add('has-error');
        fileInput.setAttribute('aria-invalid', 'true');
        fileInput.setAttribute('aria-describedby', 'upload-error');
        fileInput.focus();
        return;
      }
      clearUploadError();
      uploadSubmitBtn.disabled = true;
      uploadSubmitBtn.textContent = 'UPLOADING...';
    });
  }
}
