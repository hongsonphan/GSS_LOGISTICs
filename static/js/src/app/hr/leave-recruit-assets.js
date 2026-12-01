// --- H5: Nghỉ phép · Tuyển dụng · Tài sản cấp phát (trong phân hệ Hành chính & Nhân sự) ---
const _h5 = id => document.getElementById(id);
const _h5v = id => (_h5(id)?.value || '').trim();

async function _h5Json(url, method = 'GET', body = null) {
    const opt = { method };
    if (body !== null) { opt.headers = { 'Content-Type': 'application/json' }; opt.body = JSON.stringify(body); }
    const res = await fetchWithAuth(url, opt);
    const data = await res.json().catch(() => ({}));
    return { ok: res.ok, status: res.status, data };
}

function _h5Err(r, fallback) {
    const d = r.data || {};
    if (d.errors) return Object.entries(d.errors).map(([k, v]) => `${k}: ${v}`).join('; ');
    return d.message || d.detail || fallback;
}

function _h5Empty(cols, text) {
    return `<tr><td colspan="${cols}" class="p-6 text-center text-slate-400 font-medium">${text}</td></tr>`;
}

const _H5_STATUS_CLASS = {
    PENDING: 'text-amber-700', APPROVED: 'text-emerald-700', REJECTED: 'text-rose-700', CANCELLED: 'text-slate-400',
    OPEN: 'text-emerald-700', ON_HOLD: 'text-amber-700', CLOSED: 'text-slate-400',
    NEW: 'text-slate-700', SCREENING: 'text-blue-700', INTERVIEW: 'text-indigo-700', OFFER: 'text-amber-700', HIRED: 'text-emerald-700',
    IN_STOCK: 'text-emerald-700', ASSIGNED: 'text-blue-700', LOST: 'text-rose-700', RETIRED: 'text-slate-400',
};
const _h5Status = (code, label) => `<span class="font-bold ${_H5_STATUS_CLASS[code] || 'text-slate-700'}">${escapeHtml(label || code)}</span>`;
const _H5_BTN_TONE = {
    teal: 'text-teal-700 hover:bg-teal-600 border-teal-600',
    rose: 'text-rose-700 hover:bg-rose-600 border-rose-600',
    slate: 'text-slate-700 hover:bg-slate-600 border-slate-600',
};
const _h5Btn = (label, fn, tone = 'teal') =>
    `<button type="button" onclick="${fn}" class="px-2.5 py-1 bg-transparent hover:text-white border rounded-lg text-xs font-bold transition-all cursor-pointer ${_H5_BTN_TONE[tone]}">${label}</button>`;

// ============================== NGHỈ PHÉP ==============================
async function loadLeaveRequests() {
    const ySel = _h5('leave-filter-year');
    if (ySel && !ySel.options.length) {
        const y = new Date().getFullYear();
        for (let i = y; i >= y - 2; i--) ySel.add(new Option(String(i), String(i)));
    }
    const q = new URLSearchParams();
    if (_h5v('leave-filter-status')) q.set('status', _h5v('leave-filter-status'));
    if (_h5v('leave-filter-year')) q.set('year', _h5v('leave-filter-year'));
    const r = await _h5Json(`/api/personnel/leave-requests/?${q}`);
    const tbody = _h5('leave-tbody');
    if (!tbody) return;
    const rows = (r.data && r.data.results) || [];
    if (!r.ok || !rows.length) { tbody.innerHTML = _h5Empty(7, 'Không có đơn nghỉ phù hợp.'); return; }
    tbody.innerHTML = rows.map(x => `
        <tr class="border-b border-slate-200 hover:bg-slate-50">
            <td class="py-2.5 px-3.5"><span class="font-mono font-bold text-teal-900">${escapeHtml(x.employee_code)}</span> ${escapeHtml(x.employee_name)}</td>
            <td class="py-2.5 px-3.5">${escapeHtml(x.leave_type_label)}</td>
            <td class="py-2.5 px-3.5 font-mono tabular-nums">${escapeHtml(x.start_date)} → ${escapeHtml(x.end_date)}${x.half_day ? ' (nửa ngày)' : ''}</td>
            <td class="py-2.5 px-3.5 text-right font-mono font-bold tabular-nums">${escapeHtml(String(x.days))}</td>
            <td class="py-2.5 px-3.5 max-w-xs truncate" title="${escapeHtml(x.reason || '')}">${escapeHtml(x.reason || '—')}</td>
            <td class="py-2.5 px-3.5 text-center">${_h5Status(x.status, x.status_label)}${x.review_note ? `<div class="text-[11px] text-slate-400 font-normal">${escapeHtml(x.review_note)}</div>` : ''}</td>
            <td class="py-2.5 px-3.5 text-center"><div class="inline-flex gap-1.5">
                ${x.status === 'PENDING' ? _h5Btn('Duyệt', `reviewLeave('${x.public_id}','approve')`) + _h5Btn('Từ chối', `reviewLeave('${x.public_id}','reject')`, 'rose') : ''}
                ${(x.status === 'PENDING' || x.status === 'APPROVED') ? _h5Btn('Huỷ', `cancelLeave('${x.public_id}')`, 'slate') : ''}
            </div></td>
        </tr>`).join('');
}

async function submitLeaveRequest() {
    const body = {
        leave_type: _h5v('leave-type') || 'ANNUAL', start_date: _h5v('leave-start'), end_date: _h5v('leave-end') || _h5v('leave-start'),
        half_day: !!_h5('leave-half')?.checked, reason: _h5v('leave-reason'),
    };
    if (_h5v('leave-emp-code')) body.employee_code = _h5v('leave-emp-code');
    if (!body.start_date) { showToast('warning', 'Chọn ngày bắt đầu nghỉ.', 'Thiếu thông tin'); return; }
    const r = await _h5Json('/api/personnel/leave-requests/', 'POST', body);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không gửi được đơn nghỉ.'), 'Lỗi'); return; }
    showToast('success', r.data.message, 'Thành công');
    ['leave-emp-code', 'leave-start', 'leave-end', 'leave-reason'].forEach(i => { if (_h5(i)) _h5(i).value = ''; });
    if (_h5('leave-half')) _h5('leave-half').checked = false;
    loadLeaveRequests();
}

async function reviewLeave(pid, action) {
    let note = '';
    if (action === 'reject') {
        note = window.prompt('Lý do từ chối đơn nghỉ:') || '';
        if (!note.trim()) { showToast('warning', 'Cần nhập lý do từ chối.', 'Thiếu thông tin'); return; }
    }
    const r = await _h5Json(`/api/personnel/leave-requests/${pid}/review/`, 'POST', { action, note });
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không xử lý được đơn.'), r.ok ? 'Thành công' : 'Lỗi');
    loadLeaveRequests();
}

async function cancelLeave(pid) {
    const ok = await showConfirmModal({ title: 'Huỷ đơn nghỉ', message: 'Huỷ đơn nghỉ này?', confirmText: 'Huỷ đơn', cancelText: 'Giữ lại', type: 'danger' });
    if (!ok) return;
    const r = await _h5Json(`/api/personnel/leave-requests/${pid}/cancel/`, 'POST', {});
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không huỷ được đơn.'), r.ok ? 'Thành công' : 'Lỗi');
    loadLeaveRequests();
}

// ============================== TUYỂN DỤNG ==============================
let _openings = [];
let _selectedOpening = '';

async function loadRecruitment() {
    const r = await _h5Json('/api/personnel/job-openings/');
    _openings = (r.data && r.data.results) || [];
    const tbody = _h5('opening-tbody');
    if (tbody) {
        tbody.innerHTML = !r.ok || !_openings.length ? _h5Empty(6, 'Chưa có vị trí tuyển dụng.') : _openings.map(o => `
            <tr class="border-b border-slate-200 hover:bg-slate-50 ${_selectedOpening === o.public_id ? 'bg-teal-50/60' : ''}">
                <td class="py-2.5 px-3.5 font-bold text-slate-900">${escapeHtml(o.title)}</td>
                <td class="py-2.5 px-3.5">${escapeHtml(o.department_label)}</td>
                <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${o.headcount}</td>
                <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${o.candidate_count} / ${o.hired_count}</td>
                <td class="py-2.5 px-3.5 text-center">${_h5Status(o.status, o.status_label)}</td>
                <td class="py-2.5 px-3.5 text-center"><div class="inline-flex gap-1.5">
                    ${_h5Btn('Ứng viên', `selectOpening('${o.public_id}')`)}
                    ${o.status !== 'CLOSED' ? _h5Btn('Đóng', `setOpeningStatus('${o.public_id}','CLOSED')`, 'slate') : _h5Btn('Mở lại', `setOpeningStatus('${o.public_id}','OPEN')`)}
                </div></td>
            </tr>`).join('');
    }
    const sel = _h5('cand-opening');
    if (sel) {
        sel.innerHTML = _openings.filter(o => o.status !== 'CLOSED').map(o => `<option value="${o.public_id}">${escapeHtml(o.title)}</option>`).join('');
        if (_selectedOpening && [...sel.options].some(o => o.value === _selectedOpening)) sel.value = _selectedOpening;
    }
    loadCandidates();
}

function selectOpening(pid) {
    _selectedOpening = pid;
    const o = _openings.find(x => x.public_id === pid);
    if (_h5('candidate-opening-label')) _h5('candidate-opening-label').innerText = o ? `· ${o.title}` : '';
    loadRecruitment();
}

async function submitOpening() {
    const body = { title: _h5v('opening-title'), department: _h5v('opening-dept'), headcount: parseInt(_h5v('opening-headcount') || '1', 10) };
    if (!body.title) { showToast('warning', 'Nhập tên vị trí.', 'Thiếu thông tin'); return; }
    const r = await _h5Json('/api/personnel/job-openings/', 'POST', body);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không tạo được vị trí.'), 'Lỗi'); return; }
    _h5('opening-title').value = '';
    showToast('success', r.data.message, 'Thành công');
    loadRecruitment();
}

async function setOpeningStatus(pid, status) {
    const r = await _h5Json(`/api/personnel/job-openings/${pid}/`, 'PUT', { status });
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không cập nhật được.'), r.ok ? 'Thành công' : 'Lỗi');
    loadRecruitment();
}

const _NEXT_STAGE = { NEW: ['SCREENING', 'Sơ loại'], SCREENING: ['INTERVIEW', 'Phỏng vấn'], INTERVIEW: ['OFFER', 'Đề nghị'], OFFER: ['HIRED', 'Nhận việc'] };

async function loadCandidates() {
    const q = _selectedOpening ? `?opening=${_selectedOpening}` : '';
    const r = await _h5Json(`/api/personnel/candidates/${q}`);
    const tbody = _h5('candidate-tbody');
    if (!tbody) return;
    const rows = (r.data && r.data.results) || [];
    if (!r.ok || !rows.length) { tbody.innerHTML = _h5Empty(6, 'Chưa có ứng viên.'); return; }
    tbody.innerHTML = rows.map(c => {
        const next = _NEXT_STAGE[c.stage];
        const closed = c.stage === 'HIRED' || c.stage === 'REJECTED';
        return `<tr class="border-b border-slate-200 hover:bg-slate-50">
            <td class="py-2.5 px-3.5 font-bold text-slate-900">${escapeHtml(c.full_name)}</td>
            <td class="py-2.5 px-3.5">${escapeHtml(c.opening_title)}</td>
            <td class="py-2.5 px-3.5 font-mono">${escapeHtml(c.phone_number || '—')}${c.email ? `<div class="text-[11px] text-slate-500">${escapeHtml(c.email)}</div>` : ''}</td>
            <td class="py-2.5 px-3.5">${escapeHtml(c.source || '—')}</td>
            <td class="py-2.5 px-3.5 text-center">${_h5Status(c.stage, c.stage_label)}</td>
            <td class="py-2.5 px-3.5 text-center"><div class="inline-flex gap-1.5">
                ${!closed && next ? _h5Btn(next[1], `moveCandidate('${c.public_id}','${next[0]}')`) : ''}
                ${!closed ? _h5Btn('Loại', `moveCandidate('${c.public_id}','REJECTED')`, 'rose') : ''}
            </div></td></tr>`;
    }).join('');
}

async function submitCandidate() {
    const body = { opening: _h5v('cand-opening'), full_name: _h5v('cand-name'), phone_number: _h5v('cand-phone'), source: _h5v('cand-source') };
    if (!body.opening || !body.full_name) { showToast('warning', 'Chọn vị trí và nhập họ tên ứng viên.', 'Thiếu thông tin'); return; }
    const r = await _h5Json('/api/personnel/candidates/', 'POST', body);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không thêm được ứng viên.'), 'Lỗi'); return; }
    ['cand-name', 'cand-phone', 'cand-source'].forEach(i => { if (_h5(i)) _h5(i).value = ''; });
    showToast('success', r.data.message, 'Thành công');
    loadRecruitment();
}

async function moveCandidate(pid, stage) {
    const r = await _h5Json(`/api/personnel/candidates/${pid}/`, 'PUT', { stage });
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không đổi được giai đoạn.'), r.ok ? 'Thành công' : 'Lỗi');
    loadRecruitment();
}

// ============================== TÀI SẢN CẤP PHÁT ==============================
async function loadAssets() {
    const q = new URLSearchParams();
    if (_h5v('asset-search')) q.set('q', _h5v('asset-search'));
    if (_h5v('asset-filter-status')) q.set('status', _h5v('asset-filter-status'));
    const r = await _h5Json(`/api/personnel/assets/?${q}`);
    const tbody = _h5('asset-tbody');
    if (!tbody) return;
    const rows = (r.data && r.data.results) || [];
    if (!r.ok || !rows.length) { tbody.innerHTML = _h5Empty(8, 'Chưa có tài sản.'); return; }
    tbody.innerHTML = rows.map(a => `
        <tr class="border-b border-slate-200 hover:bg-slate-50">
            <td class="py-2.5 px-3.5 font-mono font-bold text-teal-900">${escapeHtml(a.code)}</td>
            <td class="py-2.5 px-3.5 font-bold text-slate-900">${escapeHtml(a.name)}</td>
            <td class="py-2.5 px-3.5">${escapeHtml(a.category_label)}</td>
            <td class="py-2.5 px-3.5 font-mono">${escapeHtml(a.serial || '—')}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${Number(a.value).toLocaleString('vi-VN')}</td>
            <td class="py-2.5 px-3.5">${a.holder_code ? `<span class="font-mono font-bold">${escapeHtml(a.holder_code)}</span> ${escapeHtml(a.holder_name)}` : '—'}</td>
            <td class="py-2.5 px-3.5 text-center">${_h5Status(a.status, a.status_label)}</td>
            <td class="py-2.5 px-3.5 text-center"><div class="inline-flex gap-1.5">
                ${a.status === 'IN_STOCK' ? _h5Btn('Cấp phát', `assignAsset('${a.public_id}')`) : ''}
                ${a.status === 'ASSIGNED' ? _h5Btn('Thu hồi', `returnAsset('${a.public_id}', false)`) + _h5Btn('Mất / hỏng', `returnAsset('${a.public_id}', true)`, 'rose') : ''}
            </div></td>
        </tr>`).join('');
}

async function submitAsset() {
    const body = { name: _h5v('asset-name'), category: _h5v('asset-category'), serial: _h5v('asset-serial'), value: _h5v('asset-value') || '0' };
    if (!body.name) { showToast('warning', 'Nhập tên tài sản.', 'Thiếu thông tin'); return; }
    const r = await _h5Json('/api/personnel/assets/', 'POST', body);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không thêm được tài sản.'), 'Lỗi'); return; }
    ['asset-name', 'asset-serial'].forEach(i => { if (_h5(i)) _h5(i).value = ''; });
    showToast('success', r.data.message, 'Thành công');
    loadAssets();
}

async function assignAsset(pid) {
    const code = (window.prompt('Mã nhân sự nhận tài sản (VD: EMP001):') || '').trim();
    if (!code) return;
    const r = await _h5Json(`/api/personnel/assets/${pid}/assign/`, 'POST', { employee_code: code });
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không cấp phát được.'), r.ok ? 'Thành công' : 'Lỗi');
    loadAssets();
}

async function returnAsset(pid, lost) {
    const ok = await showConfirmModal({
        title: lost ? 'Ghi nhận mất / hỏng' : 'Thu hồi tài sản',
        message: lost ? 'Tài sản sẽ chuyển sang trạng thái Mất / hỏng.' : 'Tài sản sẽ về kho.',
        confirmText: 'Xác nhận', cancelText: 'Huỷ bỏ', type: lost ? 'danger' : 'warning'
    });
    if (!ok) return;
    const r = await _h5Json(`/api/personnel/assets/${pid}/return/`, 'POST', { lost });
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không thu hồi được.'), r.ok ? 'Thành công' : 'Lỗi');
    loadAssets();
}

Object.assign(window, {
    loadLeaveRequests, submitLeaveRequest, reviewLeave, cancelLeave,
    loadRecruitment, selectOpening, submitOpening, setOpeningStatus, submitCandidate, moveCandidate,
    loadAssets, submitAsset, assignAsset, returnAsset,
});
