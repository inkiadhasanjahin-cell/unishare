(function () {
    // ── DOM refs ──────────────────────────────────────────
    const dropZone          = document.getElementById('dropZone');
    const fileInput         = document.getElementById('fileInput');
    const selectBtn         = document.getElementById('selectFilesBtn');
    const fileListContainer = document.getElementById('fileList');
    const fileCountSpan     = document.getElementById('fileCount');
    const uploadProgress    = document.getElementById('uploadProgress');
    const progressFill      = document.getElementById('progressFill');
    const progressText      = document.getElementById('progressText');
    const clearAllBtn       = document.getElementById('clearAllBtn');

    const API_BASE = window.location.origin;

    let currentShareFileId   = null;
    let currentShareFileName = null;

    // ── Inject styles ─────────────────────────────────────
    const style = document.createElement('style');
    style.textContent = `
        .upload-progress {
            margin-top: 1rem; padding: 1rem;
            background: #f0f7ff; border-radius: 1rem;
        }
        .progress-bar {
            width: 100%; height: 8px; background: #d4e2fc;
            border-radius: 4px; overflow: hidden; margin-bottom: 0.5rem;
        }
        .progress-fill {
            height: 100%; background: #1e4f8a;
            transition: width 0.3s ease; width: 0%;
        }
        #progressText { font-size: 0.9rem; color: #1e4f8a; }
        .clear-btn:hover {
            background: #f0f7ff !important;
            border-color: #ff4444 !important;
            color: #ff4444 !important;
        }
        .drop-zone > i,
        .drop-zone > h3,
        .drop-zone > p { pointer-events: none; }
    `;
    document.head.appendChild(style);

    // ── Helpers ───────────────────────────────────────────
    function formatFileSize(bytes) {
        if (!bytes || bytes === 0) return '0 B';
        const k = 1024;
        const sizes = ['B', 'KB', 'MB', 'GB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + ' ' + sizes[i];
    }

    function getFileIconClass(fileName) {
        const ext = fileName.split('.').pop().toLowerCase();
        if (['jpg','jpeg','png','gif','svg','webp'].includes(ext)) return 'fa-file-image';
        if (['pdf'].includes(ext))                                  return 'fa-file-pdf';
        if (['doc','docx','txt','rtf','odt'].includes(ext))         return 'fa-file-lines';
        if (['xls','xlsx','csv'].includes(ext))                     return 'fa-file-excel';
        if (['ppt','pptx'].includes(ext))                           return 'fa-file-powerpoint';
        if (['zip','rar','7z','tar','gz'].includes(ext))            return 'fa-file-zipper';
        if (['mp3','wav','ogg','flac'].includes(ext))               return 'fa-file-audio';
        if (['mp4','avi','mov','mkv'].includes(ext))                return 'fa-file-video';
        if (['js','html','css','py','java','cpp','json'].includes(ext)) return 'fa-file-code';
        return 'fa-file';
    }

    function showToast(message, type) {
        const div = document.createElement('div');
        div.style.cssText = `
            position: fixed; top: 20px; right: 20px;
            background: ${type === 'error' ? '#e74c3c' : '#1a7a3c'};
            color: white; padding: 0.8rem 1.2rem;
            border-radius: 10px; z-index: 9999;
            font-size: 0.9rem;
            box-shadow: 0 4px 12px rgba(0,0,0,0.2);
            max-width: 300px;
        `;
        div.textContent = message;
        document.body.appendChild(div);
        setTimeout(() => div.remove(), 3500);
    }

    // ── User info ─────────────────────────────────────────
    async function loadUserInfo() {
        try {
            const res = await fetch(`${API_BASE}/api/auth/me`);
            if (res.status === 401) { window.location.href = '/login'; return; }
            const user = await res.json();

            const usernameEl    = document.getElementById('usernameDisplay');
            const storageFillEl = document.getElementById('storageFill');
            const storageTextEl = document.getElementById('storageText');
            const adminLinkEl   = document.getElementById('adminLink');

            if (usernameEl) usernameEl.textContent = user.username;

            if (storageFillEl && storageTextEl) {
                const pct = user.storage_limit > 0
                    ? Math.min(100, Math.round((user.storage_used / user.storage_limit) * 100))
                    : 0;
                storageFillEl.style.width = pct + '%';
                storageTextEl.textContent =
                    formatFileSize(user.storage_used) + ' / ' + formatFileSize(user.storage_limit);
            }

            if (adminLinkEl && user.is_admin) adminLinkEl.style.display = 'flex';
        } catch (err) {
            console.error('Failed to load user info:', err);
            window.location.href = '/login';
        }
    }

    // ── Logout ────────────────────────────────────────────
    window.doLogout = async function () {
        try { await fetch(`${API_BASE}/api/auth/logout`, { method: 'POST' }); } catch {}
        window.location.href = '/login';
    };

    // ── Load files ────────────────────────────────────────
    async function loadFiles() {
        try {
            const res = await fetch(`${API_BASE}/api/files`);
            if (res.status === 401) { window.location.href = '/login'; return; }
            const files = await res.json();
            fileListContainer.innerHTML = '';
            if (!Array.isArray(files) || files.length === 0) {
                showEmptyPlaceholder();
            } else {
                files.forEach(file => fileListContainer.appendChild(createFileItem(file)));
            }
            updateFileCount();
        } catch (err) {
            console.error('Error loading files:', err);
            showToast('Failed to load files', 'error');
        }
    }

    // ── Create file item ──────────────────────────────────
    function createFileItem(fileData) {
        const fileName   = fileData.original_name || fileData.name || 'Unknown';
        const fileSize   = fileData.size || 0;
        const fileId     = fileData.id;
        const storedName = fileData.stored_name;
        const fileDate   = fileData.date || (fileData.uploaded_at
            ? new Date(fileData.uploaded_at * 1000).toLocaleString() : '');
        const owner = fileData.owner || '';

        const itemDiv = document.createElement('div');
        itemDiv.className = 'file-item';
        itemDiv.dataset.id = fileId;

        itemDiv.innerHTML = `
            <span class="file-icon">
                <i class="fas ${getFileIconClass(fileName)}"></i>
            </span>
            <div class="file-info">
                <div class="file-name">${fileName}</div>
                <div class="file-meta">
                    <i class="fas fa-circle"></i> ${formatFileSize(fileSize)}
                    <i class="fas fa-circle" style="opacity:0.3"></i> ${fileDate}
                    ${owner ? `<i class="fas fa-circle" style="opacity:0.3"></i>
                    <i class="fas fa-user" style="font-size:0.6rem"></i> ${owner}` : ''}
                </div>
            </div>
            <div class="file-actions">
                <button class="icon-btn btn-share" title="Share file">
                    <i class="fas fa-share-alt"></i>
                </button>
                <button class="icon-btn btn-download" title="Download">
                    <i class="fas fa-download"></i>
                </button>
                <button class="icon-btn btn-delete" title="Delete">
                    <i class="fas fa-trash"></i>
                </button>
            </div>
        `;

        itemDiv.querySelector('.btn-share').addEventListener('click', (e) => {
            e.stopPropagation();
            openShareModal(fileId, fileName);
        });

        itemDiv.querySelector('.btn-download').addEventListener('click', (e) => {
            e.stopPropagation();
            window.location.href = `${API_BASE}/api/download/${storedName}`;
        });

        itemDiv.querySelector('.btn-delete').addEventListener('click', (e) => {
            e.stopPropagation();
            deleteFile(fileId, itemDiv);
        });

        return itemDiv;
    }

    // ── Upload ────────────────────────────────────────────
    async function uploadFiles(files) {
        if (!files || files.length === 0) return;

        const formData = new FormData();
        Array.from(files).forEach(f => formData.append('files', f));

        uploadProgress.style.display = 'block';
        progressFill.style.width = '10%';
        progressText.textContent = 'Uploading...';

        try {
            const res = await fetch(`${API_BASE}/api/upload`, {
                method: 'POST',
                body: formData
            });

            // Catch redirect to login (non-JSON response)
            const contentType = res.headers.get('content-type') || '';
            if (!contentType.includes('application/json')) {
                if (res.status === 401 || res.redirected) {
                    window.location.href = '/login';
                    return;
                }
                throw new Error('Unexpected server response');
            }

            const result = await res.json();

            if (res.ok && result.success) {
                progressFill.style.width = '100%';
                progressText.textContent = `Uploaded ${result.files.length} file(s)!`;
                await loadFiles();
                await loadUserInfo();
                setTimeout(() => {
                    uploadProgress.style.display = 'none';
                    progressFill.style.width = '0%';
                }, 2000);
            } else {
                throw new Error(result.error || 'Upload failed');
            }
        } catch (err) {
            console.error('Upload error:', err);
            progressText.textContent = 'Upload failed: ' + err.message;
            progressFill.style.width = '0%';
            showToast('Upload failed: ' + err.message, 'error');
            setTimeout(() => { uploadProgress.style.display = 'none'; }, 3500);
        }
    }

    // ── Delete ────────────────────────────────────────────
    async function deleteFile(fileId, fileElement) {
        if (!confirm('Delete this file?')) return;
        try {
            const res    = await fetch(`${API_BASE}/api/delete/${fileId}`, { method: 'DELETE' });
            const result = await res.json();
            if (result.success) {
                fileElement.remove();
                updateFileCount();
                if (fileListContainer.querySelectorAll('.file-item').length === 0) {
                    showEmptyPlaceholder();
                }
                await loadUserInfo();
                showToast('File deleted', 'success');
            } else {
                showToast(result.error || 'Failed to delete file', 'error');
            }
        } catch (err) {
            console.error('Delete error:', err);
            showToast('Failed to delete file', 'error');
        }
    }

    // ── Clear all ─────────────────────────────────────────
    async function clearAllFiles() {
        if (!confirm('Delete ALL your files? This cannot be undone.')) return;
        try {
            const res    = await fetch(`${API_BASE}/api/clear`, { method: 'POST' });
            const result = await res.json();
            if (result.success) {
                await loadFiles();
                await loadUserInfo();
                showToast('All files cleared', 'success');
            } else {
                showToast(result.error || 'Failed to clear files', 'error');
            }
        } catch (err) {
            console.error('Clear error:', err);
            showToast('Failed to clear files', 'error');
        }
    }

    // ── Share modal ───────────────────────────────────────
    function openShareModal(fileId, fileName) {
        currentShareFileId   = fileId;
        currentShareFileName = fileName;

        const modal      = document.getElementById('shareModal');
        const nameEl     = document.getElementById('shareModalFileName');
        const usernameEl = document.getElementById('shareUsername');
        const feedbackEl = document.getElementById('shareFeedback');

        if (!modal) { showToast('Share modal not found', 'error'); return; }
        if (nameEl)     nameEl.textContent = fileName;
        if (usernameEl) usernameEl.value   = '';
        if (feedbackEl) {
            feedbackEl.className   = 'modal-feedback';
            feedbackEl.textContent = '';
        }

        modal.classList.add('open');
    }

    window.closeShareModal = function () {
        const modal = document.getElementById('shareModal');
        if (modal) modal.classList.remove('open');
        currentShareFileId = null;
    };

    window.generateShareLink = async function () {
        if (!currentShareFileId) return;
        try {
            const res  = await fetch(`${API_BASE}/api/share/link/${currentShareFileId}`, { method: 'POST' });
            const data = await res.json();
            if (data.success) {
                try {
                    await navigator.clipboard.writeText(data.share_link);
                    showModalFeedback('Link copied to clipboard! Valid for 7 days.', 'success');
                } catch {
                    // Clipboard blocked — show link instead
                    showModalFeedback('Link: ' + data.share_link, 'success');
                }
            } else {
                showModalFeedback(data.error || 'Failed to generate link', 'error');
            }
        } catch (err) {
            console.error('Share link error:', err);
            showModalFeedback('Connection error', 'error');
        }
    };

    window.shareToUser = async function () {
        const usernameEl = document.getElementById('shareUsername');
        const username   = usernameEl ? usernameEl.value.trim() : '';
        if (!username)           return showModalFeedback('Please enter a username', 'error');
        if (!currentShareFileId) return;
        try {
            const res  = await fetch(`${API_BASE}/api/share/user/${currentShareFileId}`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ username })
            });
            const data = await res.json();
            if (data.success) {
                showModalFeedback(data.message, 'success');
                if (usernameEl) usernameEl.value = '';
            } else {
                showModalFeedback(data.error || 'Failed to share', 'error');
            }
        } catch (err) {
            console.error('Share to user error:', err);
            showModalFeedback('Connection error', 'error');
        }
    };

    function showModalFeedback(msg, type) {
        const el = document.getElementById('shareFeedback');
        if (!el) return;
        el.textContent = msg;
        el.className   = `modal-feedback ${type}`;
    }

    // Close share modal when clicking outside
    const shareModal = document.getElementById('shareModal');
    if (shareModal) {
        shareModal.addEventListener('click', function (e) {
            if (e.target === this) window.closeShareModal();
        });
    }

    // ── UI helpers ────────────────────────────────────────
    function showEmptyPlaceholder() {
        const div = document.createElement('div');
        div.className = 'empty-files';
        div.innerHTML = `
            <i class="fas fa-share-from-square"></i>
            <p>No shared files yet — upload something!</p>
        `;
        fileListContainer.appendChild(div);
    }

    function updateFileCount() {
        const count = fileListContainer.querySelectorAll('.file-item').length;
        fileCountSpan.textContent = count + (count === 1 ? ' item' : ' items');
    }

    // ── Drag & drop ───────────────────────────────────────
    ['dragenter', 'dragover', 'dragleave', 'drop'].forEach(ev => {
        dropZone.addEventListener(ev, e => { e.preventDefault(); e.stopPropagation(); });
    });

    dropZone.addEventListener('dragover',  () => dropZone.classList.add('dragover'));
    dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
    dropZone.addEventListener('drop', (e) => {
        dropZone.classList.remove('dragover');
        if (e.dataTransfer.files.length > 0) uploadFiles(e.dataTransfer.files);
    });

    // ── File picker ───────────────────────────────────────
    // Drop zone background click — only if not clicking a button
    dropZone.addEventListener('click', (e) => {
        if (!e.target.closest('button')) {
            fileInput.click();
        }
    });

    // Choose files button — stop propagation so drop zone click doesn't also fire
    selectBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        e.preventDefault();
        fileInput.click();
    });

    fileInput.addEventListener('change', (e) => {
        if (e.target.files.length > 0) uploadFiles(e.target.files);
        fileInput.value = '';
    });

    // ── Clear all button ──────────────────────────────────
    if (clearAllBtn) clearAllBtn.addEventListener('click', clearAllFiles);

    // ── Init ──────────────────────────────────────────────
    loadUserInfo();
    loadFiles();

})();