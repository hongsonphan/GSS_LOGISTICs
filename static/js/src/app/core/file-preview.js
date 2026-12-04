// ==========================================================================
// XEM TRƯỚC TỆP ĐÍNH KÈM NGAY TRONG TRANG (không cần tải về)
// Dùng chung cho chat và công việc: openFilePreview(items, index)
// item = { url, name, size, by, at, canDelete, onDelete: async () => boolean }
// Ảnh: xem/phóng to; PDF: khung nhúng; txt/csv: hiện chữ; loại khác (Word, Excel, zip...): chỉ có nút Tải.
// ==========================================================================
const FILE_PREVIEW_IMAGE_RE = /\.(png|jpe?g|gif|webp)$/i;
const FILE_PREVIEW_TEXT_RE = /\.(txt|csv)$/i;
const FILE_PREVIEW_TEXT_MAX = 200 * 1024;

const filePreviewState = { items: [], idx: 0, zoom: false, token: 0 };

function fileKindOf(name) {
    const n = String(name || '');
    if (FILE_PREVIEW_IMAGE_RE.test(n)) return 'image';
    if (/\.pdf$/i.test(n)) return 'pdf';
    if (FILE_PREVIEW_TEXT_RE.test(n)) return 'text';
    return 'other';
}

function _fpEsc(v) {
    return typeof escapeHtml === 'function' ? escapeHtml(v) : String(v == null ? '' : v).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function _fpFormatSize(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
    return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

function _fpEnsureModal() {
    let el = document.getElementById('modal-file-preview');
    if (el) return el;
    el = document.createElement('div');
    el.id = 'modal-file-preview';
    el.className = 'fixed inset-0 z-[10000] hidden flex items-center justify-center p-3 bg-slate-900/70 backdrop-blur-xs';
    el.setAttribute('role', 'dialog');
    el.setAttribute('aria-modal', 'true');
    el.innerHTML = `
        <div class="bg-white rounded-2xl shadow-2xl border border-slate-200 w-full max-w-5xl max-h-[calc(100vh-24px)] flex flex-col overflow-hidden">
            <div class="bg-teal-800 px-4 py-3 flex items-center justify-between gap-3 text-white shrink-0">
                <div class="min-w-0">
                    <h4 id="fp-title" class="font-bold text-xs truncate"></h4>
                    <p id="fp-sub" class="text-[10.5px] text-teal-200 truncate"></p>
                </div>
                <div class="flex items-center gap-1 shrink-0">
                    <button type="button" id="fp-prev" onclick="filePreviewStep(-1)" class="p-1.5 hover:bg-teal-700 rounded-lg text-teal-100 cursor-pointer" aria-label="Tệp trước"><i class="ph-bold ph-caret-left text-base"></i></button>
                    <span id="fp-counter" class="text-[11px] text-teal-200 tabular-nums"></span>
                    <button type="button" id="fp-next" onclick="filePreviewStep(1)" class="p-1.5 hover:bg-teal-700 rounded-lg text-teal-100 cursor-pointer" aria-label="Tệp sau"><i class="ph-bold ph-caret-right text-base"></i></button>
                    <button type="button" onclick="closeFilePreview()" class="p-1.5 hover:bg-teal-700 rounded-lg text-teal-100 hover:text-white cursor-pointer ml-1" aria-label="Đóng"><i class="ph-bold ph-x text-lg"></i></button>
                </div>
            </div>
            <div id="fp-media" class="flex-1 min-h-0 overflow-auto bg-slate-100 flex items-center justify-center"></div>
            <div class="px-4 py-3 border-t border-slate-100 bg-slate-50 flex flex-wrap items-center justify-between gap-2 shrink-0">
                <button type="button" id="fp-delete" onclick="filePreviewDelete()" class="hidden px-3 min-h-[44px] lg:min-h-[36px] bg-white hover:bg-rose-50 text-rose-700 border border-rose-300 rounded-xl text-xs font-bold cursor-pointer inline-flex items-center gap-1.5"><i class="ph-bold ph-trash"></i> Gỡ tệp</button>
                <div class="flex items-center gap-2 ml-auto">
                    <a id="fp-download" href="#" download class="px-3 min-h-[44px] lg:min-h-[36px] bg-teal-700 hover:bg-teal-800 text-white rounded-xl text-xs font-bold inline-flex items-center gap-1.5"><i class="ph-bold ph-download-simple"></i> Tải về</a>
                    <button type="button" onclick="closeFilePreview()" class="px-3 min-h-[44px] lg:min-h-[36px] bg-white hover:bg-slate-100 text-slate-700 border border-slate-200 rounded-xl text-xs font-bold cursor-pointer">Đóng</button>
                </div>
            </div>
        </div>`;
    el.addEventListener('click', e => { if (e.target === el) closeFilePreview(); });
    document.body.appendChild(el);
    document.addEventListener('keydown', e => {
        const modal = document.getElementById('modal-file-preview');
        if (!modal || modal.classList.contains('hidden')) return;
        if (e.key === 'Escape') { e.stopPropagation(); closeFilePreview(); }
        else if (e.key === 'ArrowLeft') filePreviewStep(-1);
        else if (e.key === 'ArrowRight') filePreviewStep(1);
    }, true);
    return el;
}

function openFilePreview(items, index = 0) {
    const list = (items || []).filter(it => it && it.url);
    if (!list.length) return;
    filePreviewState.items = list;
    filePreviewState.idx = Math.min(Math.max(index, 0), list.length - 1);
    _fpEnsureModal().classList.remove('hidden');
    _fpRender();
}

function closeFilePreview() {
    const el = document.getElementById('modal-file-preview');
    if (el) {
        el.classList.add('hidden');
        const media = document.getElementById('fp-media');
        if (media) media.innerHTML = '';  // dừng PDF/ảnh đang tải
    }
    filePreviewState.items = [];
}

function filePreviewStep(delta) {
    const n = filePreviewState.items.length;
    if (n < 2) return;
    filePreviewState.idx = (filePreviewState.idx + delta + n) % n;
    _fpRender();
}

function _fpRender() {
    const it = filePreviewState.items[filePreviewState.idx];
    if (!it) return;
    const token = ++filePreviewState.token;
    filePreviewState.zoom = false;
    const kind = fileKindOf(it.name || it.url);
    const sub = [it.by, it.at, it.size ? _fpFormatSize(it.size) : ''].filter(Boolean).join(' · ');
    const set = (id, text) => { const e = document.getElementById(id); if (e) e.textContent = text; };
    set('fp-title', it.name || 'Tệp đính kèm');
    set('fp-sub', sub);
    const n = filePreviewState.items.length;
    set('fp-counter', n > 1 ? `${filePreviewState.idx + 1}/${n}` : '');
    ['fp-prev', 'fp-next'].forEach(id => document.getElementById(id)?.classList.toggle('hidden', n < 2));
    const dl = document.getElementById('fp-download');
    if (dl) { dl.href = it.url + (String(it.url).includes('?') ? '&' : '?') + 'dl=1'; dl.setAttribute('download', it.name || ''); }
    document.getElementById('fp-delete')?.classList.toggle('hidden', !it.canDelete);

    const media = document.getElementById('fp-media');
    const url = _fpEsc(it.url);
    const name = _fpEsc(it.name || '');
    if (kind === 'image') {
        media.innerHTML = `<img id="fp-img" src="${url}" alt="${name}" class="max-w-full max-h-[70vh] object-contain cursor-zoom-in" onclick="filePreviewToggleZoom()">`;
    } else if (kind === 'pdf') {
        media.innerHTML = `<iframe src="${url}" title="${name}" class="w-full h-[70vh] border-0 bg-white"></iframe>`;
    } else if (kind === 'text') {
        media.innerHTML = '<div class="p-6 text-xs text-slate-400"><i class="ph ph-spinner ph-spin"></i> Đang tải nội dung...</div>';
        fetch(it.url, { credentials: 'same-origin' }).then(r => r.ok ? r.text() : Promise.reject(r.status)).then(text => {
            if (token !== filePreviewState.token) return;
            const cut = text.length > FILE_PREVIEW_TEXT_MAX;
            media.innerHTML = `<pre class="w-full h-[70vh] overflow-auto p-4 text-[11.5px] leading-relaxed text-slate-800 bg-white whitespace-pre-wrap break-words">${_fpEsc(cut ? text.slice(0, FILE_PREVIEW_TEXT_MAX) : text)}${cut ? '\n\n… (đã cắt bớt, tải về để xem đủ)' : ''}</pre>`;
        }).catch(() => {
            if (token === filePreviewState.token) media.innerHTML = '<div class="p-6 text-xs text-rose-600">Không mở được nội dung tệp.</div>';
        });
    } else {
        media.innerHTML = `<div class="p-10 text-center space-y-2">
            <i class="ph-bold ph-file text-4xl text-slate-400"></i>
            <p class="text-xs font-bold text-slate-700">${name}</p>
            <p class="text-[11px] text-slate-500">Loại tệp này chưa xem trước được. Bấm <strong>Tải về</strong> để mở bằng ứng dụng trên máy.</p>
        </div>`;
    }
}

function filePreviewToggleZoom() {
    const img = document.getElementById('fp-img');
    if (!img) return;
    filePreviewState.zoom = !filePreviewState.zoom;
    img.classList.toggle('max-w-full', !filePreviewState.zoom);
    img.classList.toggle('max-h-[70vh]', !filePreviewState.zoom);
    img.classList.toggle('cursor-zoom-in', !filePreviewState.zoom);
    img.classList.toggle('cursor-zoom-out', filePreviewState.zoom);
}

async function filePreviewDelete() {
    const it = filePreviewState.items[filePreviewState.idx];
    if (!it || !it.canDelete || typeof it.onDelete !== 'function') return;
    const ok = await showConfirmModal({
        type: 'danger',
        title: 'Gỡ tệp đính kèm',
        message: `Gỡ "${it.name || 'tệp này'}" khỏi nội dung? Tệp được ẩn khỏi mọi người và ghi nhật ký; bản lưu trong hệ thống không bị xóa.`,
        confirmText: 'Gỡ tệp',
        icon: 'ph-bold ph-trash text-2xl'
    });
    if (!ok) return;
    const done = await it.onDelete();
    if (!done) return;
    filePreviewState.items.splice(filePreviewState.idx, 1);
    if (!filePreviewState.items.length) { closeFilePreview(); return; }
    filePreviewState.idx = Math.min(filePreviewState.idx, filePreviewState.items.length - 1);
    _fpRender();
}

window.openFilePreview = openFilePreview;
window.closeFilePreview = closeFilePreview;
window.filePreviewStep = filePreviewStep;
window.filePreviewDelete = filePreviewDelete;
window.filePreviewToggleZoom = filePreviewToggleZoom;
window.fileKindOf = fileKindOf;
