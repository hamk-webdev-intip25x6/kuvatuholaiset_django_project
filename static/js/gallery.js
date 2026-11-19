/**
 * Sane Gallery - Main UI & Interaction Script
 */

document.addEventListener('DOMContentLoaded', () => {
  initTheme();
  initSidebar();
  initSortDropdown();
  initSearch();
  initModals();
  initFolderActions();
  initUploadForm();
});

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

const csrftoken = getCookie('csrftoken');

/* ==========================================================================
   Theme Management
   ========================================================================== */
function initTheme() {
  const themeToggleBtn = document.getElementById('theme-toggle-btn');
  const themeIcon = document.getElementById('theme-icon');
  
  const savedTheme = localStorage.getItem('sg_theme') || 'dark';
  applyTheme(savedTheme);

  if (themeToggleBtn) {
    themeToggleBtn.addEventListener('click', () => {
      const currentTheme = document.documentElement.getAttribute('data-theme') || 'dark';
      const nextTheme = currentTheme === 'dark' ? 'light' : 'dark';
      applyTheme(nextTheme);
      localStorage.setItem('sg_theme', nextTheme);
    });
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute('data-theme', theme);
    if (themeIcon) {
      if (theme === 'light') {
        // Show moon icon in light mode
        themeIcon.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"></path></svg>`;
      } else {
        // Show sun icon in dark mode
        themeIcon.innerHTML = `<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="5"></circle><line x1="12" y1="1" x2="12" y2="3"></line><line x1="12" y1="21" x2="12" y2="23"></line><line x1="4.22" y1="4.22" x2="5.64" y2="5.64"></line><line x1="18.36" y1="18.36" x2="19.78" y2="19.78"></line><line x1="1" y1="12" x2="3" y2="12"></line><line x1="21" y1="12" x2="23" y2="12"></line><line x1="4.22" y1="19.78" x2="5.64" y2="18.36"></line><line x1="18.36" y1="5.64" x2="19.78" y2="4.22"></line></svg>`;
      }
    }
  }
}

/* ==========================================================================
   Sidebar Management (Desktop & Mobile Drawer)
   ========================================================================== */
function initSidebar() {
  const sidebarToggleBtn = document.getElementById('sidebar-toggle-btn');
  const sidebar = document.getElementById('app-sidebar');
  const sidebarBackdrop = document.getElementById('sidebar-backdrop');
  const foldersHeader = document.getElementById('folders-toggle-header');
  const foldersContainer = document.getElementById('folders-list-container');
  const foldersChevron = document.getElementById('folders-chevron');

  if (sidebarToggleBtn && sidebar) {
    sidebarToggleBtn.addEventListener('click', () => {
      sidebar.classList.toggle('open');
      if (sidebarBackdrop) {
        sidebarBackdrop.classList.toggle('show', sidebar.classList.contains('open'));
      }
    });
  }

  if (sidebarBackdrop) {
    sidebarBackdrop.addEventListener('click', () => {
      sidebar.classList.remove('open');
      sidebarBackdrop.classList.remove('show');
    });
  }

  if (foldersHeader && foldersContainer) {
    foldersHeader.addEventListener('click', () => {
      const isCollapsed = foldersContainer.style.display === 'none';
      foldersContainer.style.display = isCollapsed ? 'flex' : 'none';
      if (foldersChevron) {
        foldersChevron.style.transform = isCollapsed ? 'rotate(0deg)' : 'rotate(-90deg)';
      }
    });
  }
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

  let debounceTimer;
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
function initModals() {
  // Add Folder Modal
  const addFolderBtn = document.getElementById('add-folder-btn');
  const addFolderModal = document.getElementById('add-folder-modal');
  const addFolderClose = document.getElementById('add-folder-close');
  const addFolderCancel = document.getElementById('add-folder-cancel');

  if (addFolderBtn && addFolderModal) {
    addFolderBtn.addEventListener('click', () => {
      addFolderModal.classList.add('show');
      const input = document.getElementById('folder-name-input');
      if (input) setTimeout(() => input.focus(), 50);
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
    uploadBtn.addEventListener('click', () => {
      uploadModal.classList.add('show');
    });
  }

  const closeUploadModal = () => uploadModal && uploadModal.classList.remove('show');
  if (uploadClose) uploadClose.addEventListener('click', closeUploadModal);
  if (uploadCancel) uploadCancel.addEventListener('click', closeUploadModal);

  // Close modals on escape key
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      closeFolderModal();
      closeUploadModal();
    }
  });
}

/* ==========================================================================
   Folder CRUD Actions
   ========================================================================== */
function initFolderActions() {
  // Folder Delete Buttons
  const deleteBtns = document.querySelectorAll('.delete-folder-btn');
  deleteBtns.forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();

      const folderId = btn.getAttribute('data-folder-id');
      const folderName = btn.getAttribute('data-folder-name');

      if (confirm(`Are you sure you want to delete folder "${folderName}" and all its photos?`)) {
        fetch(`/gallery/folder/${folderId}/delete/`, {
          method: 'POST',
          headers: {
            'X-CSRFToken': csrftoken,
            'Content-Type': 'application/json',
            'X-Requested-With': 'XMLHttpRequest',
          }
        })
        .then(res => res.json())
        .then(data => {
          if (data.success) {
            window.location = '/';
          } else {
            alert(data.error || 'Failed to delete folder.');
          }
        })
        .catch(err => alert('Network error deleting folder: ' + err));
      }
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

  if (!dropzone || !fileInput) return;

  dropzone.addEventListener('click', () => fileInput.click());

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
      renderFileList(dt.files);
    }
  });

  fileInput.addEventListener('change', () => {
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
    uploadForm.addEventListener('submit', () => {
      uploadSubmitBtn.disabled = true;
      uploadSubmitBtn.textContent = 'UPLOADING...';
    });
  }
}
