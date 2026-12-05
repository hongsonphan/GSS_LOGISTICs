// ==============================================================================
// TAB "CHỨNG TỪ" CỦA ĐIỀU VẬN: kho ảnh/chứng từ tài xế gửi về (docs/17-file-management.md)
// API: /api/documents/{files,tree,summary,missing,options,zip,settings}/ ; quyền phân hệ 'documents'
// ==============================================================================
const docState = {
    optionsLoaded: false, node: { month: '', bl: '', cont: '' }, page: 1, pageSize: 60, total: 0,
    items: [], openIdx: -1, searchTimer: null, busy: false, viewer: null,
    view: (() => { try { return localStorage.getItem('gss_doc_view') === 'grid' ? 'grid' : 'list'; } catch (e) { return 'list'; } })()
};

const DOC_REVIEW_UI = {
    pending: { text: 'Chờ đối chiếu', cls: 'text-amber-700', icon: 'ph-hourglass-medium' },
    verified: { text: 'Đã duyệt', cls: 'text-emerald-700', icon: 'ph-check-circle' },
    rejected: { text: 'Cần bổ sung', cls: 'text-rose-700', icon: 'ph-arrow-u-up-left' },
    replaced: { text: 'Đã thay thế', cls: 'text-slate-500', icon: 'ph-arrows-clockwise' }
};

// Cột của dạng bảng: bật/tắt trong nút "Cột" (nhớ theo trình duyệt). Thứ tự = thứ tự hiển thị.
const DOC_COLS = [
    { key: 'stt', label: 'STT', def: true, head: 'w-12 text-center', cell: (it, i) => `<td class="px-3 py-1.5 text-center text-slate-500 tabular-nums">${(docState.page - 1) * docState.pageSize + i + 1}</td>` },
    { key: 'cont', label: 'Số cont', def: true, head: '', cell: it => `<td class="px-3 py-1.5 font-mono font-bold text-slate-800">${docEsc(it.cont || '—')}</td>` },
    { key: 'trip', label: 'Mã chuyến', def: true, head: '', cell: it => `<td class="px-3 py-1.5 font-mono text-slate-600">${docEsc(it.trip_code)}</td>` },
    { key: 'type', label: 'Loại chứng từ', def: true, head: '', cell: it => `<td class="px-3 py-1.5 font-bold text-slate-900">${docEsc(it.type_label)}</td>` },
    { key: 'thumb', label: 'Hình', def: true, head: 'w-14', cell: it => `<td class="px-3 py-1.5"><div class="w-10 h-10 rounded-md bg-slate-100 border border-slate-200 flex items-center justify-center overflow-hidden">${docThumb(it, 'w-full h-full', 'text-lg')}</div></td>` },
    { key: 'at', label: 'Giờ gửi', def: true, head: '', cell: it => `<td class="px-3 py-1.5 text-slate-600 tabular-nums whitespace-nowrap">${docEsc(docFormatTime(it.at))}</td>` },
    { key: 'stage', label: 'Chặng', def: true, head: '', cell: it => `<td class="px-3 py-1.5 text-slate-700">${docEsc(it.stage_label || '—')}</td>` },
    { key: 'review', label: 'Trạng thái', def: true, head: '', cell: it => `<td class="px-3 py-1.5 text-xs">${docBadge(it)}</td>` },
    { key: 'bl', label: 'Số B/L', def: false, head: '', cell: it => `<td class="px-3 py-1.5 font-mono text-slate-700">${docEsc(it.bl || '—')}</td>` },
    { key: 'customer', label: 'Khách hàng', def: false, head: '', cell: it => `<td class="px-3 py-1.5 text-slate-700">${docEsc(it.customer || '—')}</td>` },
    { key: 'vendor', label: 'Nhà xe', def: false, head: '', cell: it => `<td class="px-3 py-1.5 text-slate-700">${docEsc(it.vendor || '—')}</td>` },
    { key: 'by', label: 'Người gửi', def: false, head: '', cell: it => `<td class="px-3 py-1.5 text-slate-700">${docEsc(it.by || '—')}</td>` },
    { key: 'taken', label: 'Giờ chụp', def: false, head: '', cell: it => `<td class="px-3 py-1.5 text-slate-600 whitespace-nowrap">${docEsc(it.taken_at || '—')}</td>` },
    { key: 'gps', label: 'Vị trí GPS', def: false, head: '', cell: it => `<td class="px-3 py-1.5 text-slate-600 whitespace-nowrap">${it.gps && it.gps.lat != null ? docEsc(it.gps.lat + ', ' + it.gps.lng) : '—'}</td>` },
    { key: 'size', label: 'Dung lượng', def: false, head: '', cell: it => `<td class="px-3 py-1.5 text-slate-600 tabular-nums whitespace-nowrap">${docEsc(docFormatBytes(it.size))}</td>` },
    { key: 'reason', label: 'Lý do trả lại', def: false, head: '', cell: it => `<td class="px-3 py-1.5 text-rose-700">${docEsc(it.reject_reason || '')}</td>` }
];

function docVisibleCols() {
    let saved = null;
    try { saved = JSON.parse(localStorage.getItem('gss_doc_cols') || 'null'); } catch (e) { saved = null; }
    const on = Array.isArray(saved) ? new Set(saved) : new Set(DOC_COLS.filter(c => c.def).map(c => c.key));
    const cols = DOC_COLS.filter(c => on.has(c.key));
    return cols.length ? cols : DOC_COLS.filter(c => c.def);
}

function docThumb(it, box, iconCls) {
    if (it.archived) return `<i class="ph-bold ph-archive ${iconCls} text-slate-400"></i>`;
    if (docIsImage(it.url)) return `<img src="${docEsc(it.url)}" alt="${docEsc(it.title)}" loading="lazy" class="${box} object-cover">`;
    return `<i class="ph-bold ph-file-pdf ${iconCls} text-rose-600"></i>`;
}

function docBadge(it) {
    const ui = DOC_REVIEW_UI[it.review] || DOC_REVIEW_UI.pending;
    return `<span class="font-bold ${ui.cls} whitespace-nowrap"><i class="ph-bold ${ui.icon}"></i> ${it.archived ? 'Đã nén lưu trữ' : ui.text}</span>`;
}

function toggleDocColsMenu(ev) {
    if (ev) ev.stopPropagation();
    const m = document.getElementById('doc-cols-menu');
    if (!m) return;
    const on = new Set(docVisibleCols().map(c => c.key));
    m.innerHTML = '<div class="px-3 py-2 text-xs font-bold uppercase tracking-wider text-slate-500 border-b border-slate-100">Hiển thị cột</div>' +
        DOC_COLS.map(c => `<label class="flex items-center gap-2 px-3 py-1.5 text-sm text-slate-800 hover:bg-slate-50 cursor-pointer"><input type="checkbox" class="accent-teal-700" ${on.has(c.key) ? 'checked' : ''} onchange="setDocCol('${c.key}', this.checked)"><span>${docEsc(c.label)}</span></label>`).join('') +
        '<button type="button" onclick="resetDocCols()" class="w-full text-left px-3 py-2 text-xs font-bold text-teal-700 hover:bg-slate-50 border-t border-slate-100 cursor-pointer">Về mặc định</button>';
    m.classList.toggle('hidden');
}

function setDocCol(key, checked) {
    const on = new Set(docVisibleCols().map(c => c.key));
    if (checked) on.add(key); else on.delete(key);
    if (!on.size) on.add('cont');
    try { localStorage.setItem('gss_doc_cols', JSON.stringify(DOC_COLS.filter(c => on.has(c.key)).map(c => c.key))); } catch (e) { /* bỏ qua */ }
    renderDocGrid();
}

function resetDocCols() {
    try { localStorage.removeItem('gss_doc_cols'); } catch (e) { /* bỏ qua */ }
    renderDocGrid();
    const m = document.getElementById('doc-cols-menu');
    if (m) m.classList.add('hidden');
}

document.addEventListener('click', ev => {
    const m = document.getElementById('doc-cols-menu');
    if (m && !m.classList.contains('hidden') && !ev.target.closest('#doc-cols-menu')) m.classList.add('hidden');
});

function docToast(type, msg) { if (typeof showToast === 'function') showToast(type, docEsc(msg)); }
function docEsc(v) { return escapeHtml(v == null ? '' : String(v)); }
function docVal(id) { return (document.getElementById(id)?.value || '').trim(); }
function docIsImage(url) { return /\.(jpe?g|png|gif|webp)(\?|$)/i.test(url || ''); }
function docIsPdf(url) { return /\.pdf(\?|$)/i.test(url || ''); }

function docFormatBytes(n) {
    n = Number(n) || 0;
    if (n < 1024) return n + ' B';
    if (n < 1048576) return (n / 1024).toFixed(0) + ' KB';
    if (n < 1073741824) return (n / 1048576).toFixed(1).replace('.', ',') + ' MB';
    return (n / 1073741824).toFixed(2).replace('.', ',') + ' GB';
}

function docFormatTime(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    return isNaN(d) ? '' : d.toLocaleString('vi-VN', { hour12: false });
}

// ---------------------------------------------------------------- tham số lọc
function docParams(withNode = true, extra = {}) {
    const p = new URLSearchParams();
    const set = (k, v) => { if (v) p.set(k, v); };
    set('customer', docVal('doc-f-customer'));
    set('vendor', docVal('doc-f-vendor'));
    set('type', docVal('doc-f-type'));
    set('stage', docVal('doc-f-stage'));
    set('verify', docVal('doc-f-verify'));
    set('date_from', docVal('doc-f-from'));
    set('date_to', docVal('doc-f-to'));
    set('q', docVal('doc-f-q'));
    if (withNode) { set('month', docState.node.month); set('bl', docState.node.bl); set('cont', docState.node.cont); }
    Object.entries(extra).forEach(([k, v]) => p.set(k, v));
    return p.toString();
}

async function docGet(path, query) {
    const res = await fetchWithAuth('/api/documents/' + path + '/' + (query ? '?' + query : ''));
    if (res.status === 403) throw new Error('Bạn không có quyền xem Quản lý Chứng từ. Liên hệ Ban Giám Đốc để được cấp quyền.');
    const out = await res.json().catch(() => ({}));
    if (!res.ok || out.success === false) throw new Error(out.message || `Máy chủ phản hồi lỗi ${res.status}`);
    return out.data;
}

// ---------------------------------------------------------------- nạp tab
async function loadDispatchDocumentsTab() {
    try {
        if (!docState.optionsLoaded) {
            const o = await docGet('options');
            const fill = (id, list, all) => {
                const el = document.getElementById(id);
                if (el) el.innerHTML = `<option value="">${all}</option>` + (list || []).map(x => `<option value="${docEsc(x.key)}">${docEsc(x.label)}</option>`).join('');
            };
            fill('doc-f-customer', o.customers, 'Tất cả khách hàng');
            fill('doc-f-vendor', o.vendors, 'Tất cả nhà xe');
            fill('doc-f-type', o.types, 'Tất cả loại chứng từ');
            fill('doc-f-stage', o.stages, 'Tất cả chặng');
            docState.optionsLoaded = true;
        }
    } catch (e) {
        docShowGridMessage(e.message, true);
        return;
    }
    document.querySelectorAll('[data-doc-view]').forEach(b => {
        const on = b.getAttribute('data-doc-view') === docState.view;
        b.classList.toggle('bg-teal-50', on); b.classList.toggle('text-teal-800', on); b.classList.toggle('text-slate-600', !on);
    });
    docState.page = 1;
    await refreshDocs(true);
}

async function refreshDocs(reloadTree) {
    const grid = document.getElementById('doc-grid');
    if (!grid) return;
    grid.innerHTML = '<div class="col-span-full p-8 text-center text-slate-500 text-sm"><i class="ph ph-spinner animate-spin text-2xl text-teal-600 block mb-2"></i>Đang tải chứng từ...</div>';
    try {
        const jobs = [docGet('files', docParams(true, { page: docState.page })), docGet('summary', docParams(true))];
        if (reloadTree) jobs.push(docGet('tree', docParams(false)));
        const [files, summary, tree] = await Promise.all(jobs);
        docState.items = files.items || [];
        docState.total = files.total || 0;
        docState.pageSize = files.page_size || 60;
        renderDocGrid();
        renderDocSummary(summary);
        if (tree) renderDocTree(tree);
        renderDocSelected();
    } catch (e) {
        docShowGridMessage(e.message || 'Không thể kết nối máy chủ.', true);
    }
}

function docShowGridMessage(msg, isError) {
    const grid = document.getElementById('doc-grid');
    if (!grid) return;
    grid.innerHTML = `<div class="col-span-full p-8 text-center ${isError ? 'text-rose-700' : 'text-slate-500'} text-sm font-bold"><i class="ph-bold ${isError ? 'ph-warning-circle' : 'ph-folder-simple-dashed'} text-3xl block mb-2"></i>${docEsc(msg)}</div>`;
}

// ---------------------------------------------------------------- KPI
function renderDocSummary(s) {
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.innerText = v; };
    set('doc-kpi-files', (s.files || 0).toLocaleString('vi-VN'));
    set('doc-kpi-size', docFormatBytes(s.size_bytes));
    set('doc-kpi-pending', (s.pending || 0).toLocaleString('vi-VN'));
    set('doc-kpi-rejected', (s.rejected || 0).toLocaleString('vi-VN'));
    set('doc-kpi-missing', (s.missing || 0).toLocaleString('vi-VN'));
    set('doc-missing-count', `(${s.missing || 0})`);
    set('doc-showing', `Hiển thị: ${docState.items.length} / ${(s.files || 0).toLocaleString('vi-VN')}`);
}

// ---------------------------------------------------------------- cây thư mục
function renderDocTree(tree) {
    const box = document.getElementById('doc-tree');
    if (!box) return;
    if (!tree.length) {
        box.innerHTML = '<div class="px-4 py-6 text-center text-xs font-bold text-slate-500">Chưa có chứng từ nào</div>';
        return;
    }
    const n = docState.node;
    const rowCls = on => 'w-full text-left flex items-center justify-between gap-2 px-2 py-1 rounded-lg text-[13px] cursor-pointer ' + (on ? 'bg-teal-50 text-teal-900 font-bold' : 'text-slate-700 hover:bg-slate-100');
    box.innerHTML = tree.map(m => {
        const openM = n.month === m.month;
        return `<details class="px-2" ${openM ? 'open' : ''}>
            <summary class="flex items-center justify-between gap-2 px-2 py-1.5 cursor-pointer text-[13px] font-bold text-slate-800 hover:bg-slate-100 rounded-lg">
                <span class="flex items-center gap-1.5"><i class="ph-bold ph-calendar-blank text-teal-700"></i>${docEsc(m.month.replace('_', '/').split('/').reverse().join('/'))}</span>
                <span class="text-xs text-slate-500 tabular-nums">${m.count}</span>
            </summary>
            <div class="pl-3">` + m.bls.map(b => {
            const onB = openM && n.bl === b.bl && !n.cont;
            const openB = openM && n.bl === b.bl;
            return `<details ${openB ? 'open' : ''}>
                <summary class="${rowCls(onB)}" data-doc-node="${docEsc(m.month)}|${docEsc(b.bl)}|">
                    <span class="flex items-center gap-1.5 min-w-0"><i class="ph-bold ph-folder text-amber-600"></i><span class="truncate font-mono">${docEsc(b.label)}</span></span>
                    <span class="text-xs text-slate-500 tabular-nums">${b.count}</span>
                </summary>
                <div class="pl-4">` + b.conts.map(c => {
                const onC = openM && n.bl === b.bl && n.cont === c.cont;
                return `<button type="button" class="${rowCls(onC)}" data-doc-node="${docEsc(m.month)}|${docEsc(b.bl)}|${docEsc(c.cont)}">
                        <span class="flex items-center gap-1.5 min-w-0"><i class="ph-bold ph-package text-slate-500"></i><span class="truncate font-mono">${docEsc(c.label)}</span></span>
                        <span class="text-xs text-slate-500 tabular-nums">${c.count}</span>
                    </button>`;
            }).join('') + `</div></details>`;
        }).join('') + `</div></details>`;
    }).join('');
}

document.addEventListener('click', ev => {
    const el = ev.target.closest && ev.target.closest('[data-doc-node]');
    if (!el) return;
    const [month, bl, cont] = el.getAttribute('data-doc-node').split('|');
    selectDocNode(month, bl, cont);
});

function selectDocNode(month, bl, cont) {
    docState.node = { month: month || '', bl: bl || '', cont: cont || '' };
    docState.page = 1;
    refreshDocs(true);
}

function renderDocSelected() {
    const n = docState.node;
    const box = document.getElementById('doc-selected');
    if (box) {
        const lbl = x => (x === '__none__' ? '(chưa có)' : x);
        const parts = [n.month && n.month.replace('_', '/'), n.bl && lbl(n.bl), n.cont && lbl(n.cont)].filter(Boolean);
        box.innerHTML = `<i class="ph-bold ph-folder-open text-teal-700"></i><span class="font-mono">${docEsc(parts.length ? parts.join('  ›  ') : 'Tất cả chứng từ')}</span>`;
    }
    const realBl = n.bl && n.bl !== '__none__';
    const realCont = n.cont && n.cont !== '__none__';
    [['doc-zip-bl', realBl], ['doc-zip-cont', realCont]].forEach(([id, show]) => {
        const b = document.getElementById(id);
        if (b) { b.classList.toggle('hidden', !show); b.classList.toggle('inline-flex', !!show); }
    });
}

// ---------------------------------------------------------------- lưới ảnh
function renderDocGrid() {
    const grid = document.getElementById('doc-grid');
    if (!grid) return;
    const pages = Math.max(1, Math.ceil(docState.total / docState.pageSize));
    const info = document.getElementById('doc-page-info');
    if (info) info.innerText = `${docState.total.toLocaleString('vi-VN')} file · Trang ${docState.page} / ${pages}`;
    const prev = document.getElementById('doc-prev');
    const next = document.getElementById('doc-next');
    if (prev) prev.disabled = docState.page <= 1;
    if (next) next.disabled = docState.page >= pages;
    if (!docState.items.length) {
        docShowGridMessage('Chưa có chứng từ nào khớp bộ lọc.', false);
        return;
    }
    const thumbOf = docThumb, badge = docBadge;
    if (docState.view === 'grid') {
        grid.className = 'flex-1 min-h-0 overflow-auto p-3 grid gap-2 content-start auto-rows-max grid-cols-3 sm:grid-cols-4 lg:grid-cols-6 2xl:grid-cols-8';
        grid.innerHTML = docState.items.map((it, i) => `<button type="button" onclick="openDocViewer(${i})" class="self-start w-full text-left rounded-lg border border-slate-200 bg-white overflow-hidden hover:border-teal-500 cursor-pointer" title="${docEsc(it.type_label)} · ${docEsc(it.cont || it.trip_code)}">
            <div class="h-16 bg-slate-100 flex items-center justify-center overflow-hidden">${thumbOf(it, 'w-full h-full', 'text-2xl')}</div>
            <div class="px-2 py-1.5 space-y-0.5">
                <div class="text-xs font-bold text-slate-900 truncate">${docEsc(it.type_label)}</div>
                <div class="text-[11px] font-mono text-slate-600 truncate">${docEsc(it.cont || it.trip_code)}</div>
                <div class="text-[11px]">${badge(it)}</div>
            </div>
        </button>`).join('');
        return;
    }
    // Dạng bảng (mặc định): mỗi chứng từ một dòng, cột bật/tắt được, bấm dòng để xem preview
    const cols = docVisibleCols();
    grid.className = 'flex-1 min-h-0 overflow-auto';
    grid.innerHTML = `<table class="w-full text-sm border-collapse">
        <thead class="sticky top-0 z-10 bg-slate-100 text-xs font-bold uppercase tracking-wider text-slate-500">
            <tr>${cols.map(c => `<th class="px-3 py-2 text-left ${c.head}">${docEsc(c.label)}</th>`).join('')}</tr>
        </thead>
        <tbody class="divide-y divide-slate-100">` + docState.items.map((it, i) => `<tr onclick="openDocViewer(${i})" class="cursor-pointer hover:bg-teal-50/40 bg-white">${cols.map(c => c.cell(it, i)).join('')}</tr>`).join('') + '</tbody></table>';
}

function setDocView(v) {
    docState.view = v === 'grid' ? 'grid' : 'list';
    try { localStorage.setItem('gss_doc_view', docState.view); } catch (e) { /* bỏ qua */ }
    document.querySelectorAll('[data-doc-view]').forEach(b => {
        const on = b.getAttribute('data-doc-view') === docState.view;
        b.classList.toggle('bg-teal-50', on); b.classList.toggle('text-teal-800', on); b.classList.toggle('text-slate-600', !on);
    });
    renderDocGrid();
}

function goDocPage(delta) {
    const pages = Math.max(1, Math.ceil(docState.total / docState.pageSize));
    const next = docState.page + delta;
    if (next < 1 || next > pages) return;
    docState.page = next;
    refreshDocs(false);
}

// ---------------------------------------------------------------- bộ lọc
function applyDocFilters() { docState.page = 1; refreshDocs(true); }
function debounceDocSearch() {
    clearTimeout(docState.searchTimer);
    docState.searchTimer = setTimeout(applyDocFilters, 300);
}
function resetDocFilters() {
    ['doc-f-customer', 'doc-f-vendor', 'doc-f-type', 'doc-f-stage', 'doc-f-verify', 'doc-f-from', 'doc-f-to', 'doc-f-q'].forEach(id => { const el = document.getElementById(id); if (el) el.value = ''; });
    docState.node = { month: '', bl: '', cont: '' };
    applyDocFilters();
}
function quickDocVerify(v) {
    const el = document.getElementById('doc-f-verify');
    if (el) el.value = v;
    applyDocFilters();
}

// ---------------------------------------------------------------- xem file + duyệt
// Danh sách đang xem trong cửa sổ preview: kho chứng từ (mặc định) hoặc chứng từ của một chuyến (mở từ trang chi tiết chuyến)
function docViewerItems() { return docState.viewer ? docState.viewer.items : docState.items; }

function openTripDocViewer(rows, idx, onChange) {
    docState.viewer = { items: rows || [], onChange: onChange || null };
    openDocViewer(idx || 0);
}

function openDocViewer(i) {
    const it = docViewerItems()[i];
    if (!it) return;
    docState.openIdx = i;
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.innerText = v; };
    set('docv-title', `${it.type_label} · ${it.stage_label || 'Chứng từ'}`);
    set('docv-sub', `${it.trip_code} · ${it.cont || 'chưa có số cont'} · B/L ${it.bl}`);
    const media = document.getElementById('docv-media');
    if (docIsImage(it.url)) media.innerHTML = `<img src="${docEsc(it.url)}" alt="${docEsc(it.title)}" class="max-w-full max-h-[70vh] object-contain">`;
    else media.innerHTML = `<iframe src="${docEsc(it.url)}" title="${docEsc(it.title)}" class="w-full h-[70vh] border-0"></iframe>`;
    const open = document.getElementById('docv-open');
    if (open) { open.href = it.url || '#'; open.classList.toggle('hidden', !it.url); }
    const ui = DOC_REVIEW_UI[it.review] || DOC_REVIEW_UI.pending;
    const gps = it.gps && it.gps.lat != null ? `<a class="text-teal-700 font-bold hover:underline" target="_blank" rel="noopener" href="https://www.google.com/maps?q=${encodeURIComponent(it.gps.lat + ',' + it.gps.lng)}">${docEsc(it.gps.lat)}, ${docEsc(it.gps.lng)}</a>` : '<span class="text-slate-500">Không có</span>';
    const rows = [
        ['Mã chuyến', `<span class="font-mono font-bold">${docEsc(it.trip_code)}</span>`], ['Khách hàng', docEsc(it.customer || '—')], ['Nhà xe', docEsc(it.vendor || '—')],
        ['Giờ gửi', docEsc(docFormatTime(it.at))], ['Giờ chụp', docEsc(it.taken_at || '—')], ['Người gửi', docEsc(it.by || '—')], ['Vị trí GPS', gps],
        ['Dung lượng', docEsc(docFormatBytes(it.size))],
        ...(it.archived ? [['Lưu trữ', `<span class="font-bold text-slate-700"><i class="ph-bold ph-archive"></i> Đã nén vào gói B/L ${docEsc(it.archive_bl)}</span>`]] : []),
        ['Trạng thái', `<span class="font-bold ${ui.cls}"><i class="ph-bold ${ui.icon}"></i> ${ui.text}</span>`]
    ];
    if (it.reject_reason) rows.push(['Lý do trả lại', `<span class="font-bold text-rose-700">${docEsc(it.reject_reason)}</span>`]);
    document.getElementById('docv-meta').innerHTML = rows.map(([k, v]) => `<div><dt class="text-xs font-bold uppercase tracking-wider text-slate-500">${k}</dt><dd class="text-sm text-slate-900 font-semibold mt-0.5">${v}</dd></div>`).join('');
    document.getElementById('docv-reject-box')?.classList.add('hidden');
    const reason = document.getElementById('docv-reason');
    if (reason) reason.value = '';
    document.getElementById('docv-reason-err')?.classList.add('hidden');
    const m = document.getElementById('modal-doc-viewer');
    if (m) m.classList.remove('hidden');
}

function closeDocViewer() { closeModal('modal-doc-viewer'); docState.openIdx = -1; docState.viewer = null; }

function stepDocViewer(delta) {
    const i = docState.openIdx + delta;
    if (i >= 0 && i < docViewerItems().length) openDocViewer(i);
}

async function submitDocReview(action) {
    const it = docViewerItems()[docState.openIdx];
    if (!it || !it.id || docState.busy) return;
    const box = document.getElementById('docv-reject-box');
    const err = document.getElementById('docv-reason-err');
    let reason = '';
    if (action === 'reject') {
        if (box.classList.contains('hidden')) {   // lần bấm đầu: mở ô lý do
            box.classList.remove('hidden');
            document.getElementById('docv-reason')?.focus();
            return;
        }
        reason = docVal('docv-reason');
        if (reason.length < 5) {
            err.innerText = 'Cần nhập lý do trả lại (ít nhất 5 ký tự).';
            err.classList.remove('hidden');
            document.getElementById('docv-reason')?.focus();
            docToast('warning', 'Cần nhập lý do trả lại.');
            return;
        }
    }
    const btn = document.getElementById(action === 'approve' ? 'docv-btn-approve' : 'docv-btn-reject');
    docState.busy = true;
    if (btn) btn.disabled = true;
    try {
        const res = await fetchWithAuth(`/api/documents/files/${it.id}/review/`, { method: 'POST', body: JSON.stringify({ action, reason }) });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || out.success === false) throw new Error(out.message || 'Không thực hiện được.');
        docToast('success', out.message || 'Đã cập nhật chứng từ.');
        const idx = docState.openIdx;
        if (docState.viewer) {   // mở từ chi tiết chuyến: cập nhật tại chỗ rồi làm mới trang chuyến
            it.review = action === 'approve' ? 'verified' : 'rejected';
            it.verified = action === 'approve';
            it.reject_reason = action === 'approve' ? '' : reason;
            openDocViewer(idx);
            if (typeof docState.viewer.onChange === 'function') docState.viewer.onChange();
        } else {
            await refreshDocs(false);
            if (docState.items[idx]) openDocViewer(idx); else closeDocViewer();
        }
    } catch (e) {
        docToast('danger', e.message || 'Không thực hiện được.');
    } finally {
        docState.busy = false;
        if (btn) btn.disabled = false;
    }
}

// Hoàn tất đối chiếu một chuyến: duyệt hết chứng từ đang chờ (chặn khi còn yêu cầu bổ sung hoặc thiếu chứng từ bắt buộc)
async function completeTripDocReview(tripCode, onDone) {
    if (docState.busy) return;
    docState.busy = true;
    try {
        const res = await fetchWithAuth(`/api/documents/trips/${encodeURIComponent(tripCode)}/complete-review/`, { method: 'POST', body: '{}' });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || out.success === false) throw new Error(out.message || 'Không hoàn tất đối chiếu được.');
        docToast('success', out.message || 'Đã hoàn tất đối chiếu.');
        if (typeof onDone === 'function') onDone();
    } catch (e) {
        docToast('danger', e.message || 'Không hoàn tất đối chiếu được.');
    } finally {
        docState.busy = false;
    }
}

// ---------------------------------------------------------------- tải zip
async function downloadDocZip(kind) {
    const n = docState.node;
    const key = kind === 'bl' ? n.bl : n.cont;
    if (!key || key === '__none__') return;
    const btn = document.getElementById(kind === 'bl' ? 'doc-zip-bl' : 'doc-zip-cont');
    if (btn) btn.disabled = true;
    try {
        const q = new URLSearchParams(kind === 'bl' ? { bl: key } : { cont: key, ...(n.bl && n.bl !== '__none__' ? { bl: n.bl } : {}) });
        const res = await fetchWithAuth('/api/documents/zip/?' + q.toString());
        if (!res.ok) {
            const out = await res.json().catch(() => ({}));
            throw new Error(out.message || 'Không tải được file zip.');
        }
        const blob = await res.blob();
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `chung-tu-${key}.zip`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 10000);
        docToast('success', 'Đã tải file zip chứng từ.');
    } catch (e) {
        docToast('danger', e.message || 'Không tải được file zip.');
    } finally {
        if (btn) btn.disabled = false;
    }
}

// ---------------------------------------------------------------- thiếu chứng từ
async function openDocMissingModal() {
    const body = document.getElementById('docm-body');
    document.getElementById('modal-doc-missing')?.classList.remove('hidden');
    if (!body) return;
    body.innerHTML = '<tr><td colspan="5" class="px-4 py-8 text-center text-slate-500 text-sm">Đang tải...</td></tr>';
    try {
        const rows = await docGet('missing');
        body.innerHTML = rows.length ? rows.map(r => `<tr class="hover:bg-teal-50/30">
            <td class="px-4 py-2 font-mono font-bold text-teal-800">${docEsc(r.trip_code)}</td>
            <td class="px-4 py-2 font-mono">${docEsc(r.bl)}</td>
            <td class="px-4 py-2 font-mono">${docEsc(r.cont)}</td>
            <td class="px-4 py-2">${docEsc(r.customer)}</td>
            <td class="px-4 py-2 font-bold text-rose-700"><i class="ph-bold ph-warning"></i> ${docEsc(r.stage_label)}</td></tr>`).join('')
            : '<tr><td colspan="5" class="px-4 py-8 text-center text-emerald-700 text-sm font-bold"><i class="ph-bold ph-check-circle"></i> Không có chặng nào thiếu chứng từ.</td></tr>';
    } catch (e) {
        body.innerHTML = `<tr><td colspan="5" class="px-4 py-8 text-center text-rose-700 text-sm font-bold">${docEsc(e.message)}</td></tr>`;
    }
}

// ---------------------------------------------------------------- cài đặt nén lưu trữ
async function openDocSettingsModal() {
    try {
        const s = await docGet('settings');
        document.getElementById('docs-archive-enabled').checked = !!s.archive_enabled;
        document.getElementById('docs-archive-months').value = s.archive_after_months;
        document.getElementById('docs-archive-err')?.classList.add('hidden');
        document.getElementById('modal-doc-settings')?.classList.remove('hidden');
    } catch (e) {
        docToast('danger', e.message);
    }
}

async function saveDocSettings() {
    const months = parseInt(docVal('docs-archive-months'), 10);
    const err = document.getElementById('docs-archive-err');
    if (!(months >= 1 && months <= 120)) {
        err.innerText = 'Số tháng từ 1 đến 120.';
        err.classList.remove('hidden');
        document.getElementById('docs-archive-months')?.focus();
        docToast('warning', 'Số tháng nén lưu trữ từ 1 đến 120.');
        return;
    }
    err.classList.add('hidden');
    const btn = document.getElementById('docs-settings-save');
    if (btn) btn.disabled = true;
    try {
        const res = await fetchWithAuth('/api/documents/settings/', {
            method: 'PUT', body: JSON.stringify({ archive_after_months: months, archive_enabled: document.getElementById('docs-archive-enabled').checked })
        });
        const out = await res.json().catch(() => ({}));
        if (!res.ok || out.success === false) throw new Error(out.message || 'Không lưu được cài đặt.');
        docToast('success', out.message || 'Đã lưu cài đặt.');
        closeModal('modal-doc-settings');
    } catch (e) {
        docToast('danger', e.message || 'Không lưu được cài đặt.');
    } finally {
        if (btn) btn.disabled = false;
    }
}
