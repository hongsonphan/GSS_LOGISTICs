// --- Người phụ thuộc (giảm trừ gia cảnh) trong hồ sơ nhân sự ---
let currentDependentsEmployeeId = null;
let currentDependents = [];

function _depEl(id) { return document.getElementById(id); }

function hideEmployeeDependents() {
    currentDependentsEmployeeId = null;
    currentDependents = [];
    const card = _depEl('emp-dependents-card');
    if (card) card.classList.add('hidden');
}

async function loadEmployeeDependents(empId) {
    const card = _depEl('emp-dependents-card');
    if (!card) return;
    currentDependentsEmployeeId = empId;
    card.classList.remove('hidden');
    try {
        const res = await fetchWithAuth(`/api/personnel/employees/${empId}/dependents/`);
        if (res.status === 403) {
            // Không có quyền Nhân sự: ẩn cả mục, không lộ dữ liệu
            card.classList.add('hidden');
            return;
        }
        const data = res.ok ? await res.json() : { results: [] };
        currentDependents = data.results || [];
    } catch (err) {
        console.error('Lỗi tải người phụ thuộc:', err);
        currentDependents = [];
    }
    renderEmployeeDependents();
}

function renderEmployeeDependents() {
    const tbody = _depEl('emp-dependents-tbody');
    const count = _depEl('emp-dependents-current-count');
    if (!tbody) return;
    const current = currentDependents.filter(d => d.is_current).length;
    if (count) count.innerText = current;
    if (!currentDependents.length) {
        tbody.innerHTML = '<tr><td colspan="7" class="p-5 text-center text-slate-400 font-medium">Chưa khai báo người phụ thuộc.</td></tr>';
        return;
    }
    tbody.innerHTML = currentDependents.map(d => `
        <tr class="border-b border-slate-200 hover:bg-slate-50">
            <td class="py-2 px-3 font-bold text-slate-900">${escapeHtml(d.full_name)}</td>
            <td class="py-2 px-3 text-slate-700">${escapeHtml(d.relationship_label || d.relationship)}</td>
            <td class="py-2 px-3 font-mono text-xs">${escapeHtml(d.national_id || '—')}</td>
            <td class="py-2 px-3 font-mono text-xs">${escapeHtml(d.tax_id || '—')}</td>
            <td class="py-2 px-3 font-mono text-xs tabular-nums">${escapeHtml(d.start_date || '')} → ${escapeHtml(d.end_date || 'nay')}</td>
            <td class="py-2 px-3 text-center text-xs font-bold ${d.is_current ? 'text-emerald-700' : 'text-slate-400'}">${d.is_current ? 'Đang giảm trừ' : 'Hết hiệu lực'}</td>
            <td class="py-2 px-3 text-center">
                <button type="button" onclick="deleteEmployeeDependent('${d.public_id}')" class="px-2.5 py-1 bg-transparent hover:bg-rose-600 text-rose-700 hover:text-white border border-rose-600 rounded-lg text-xs font-bold transition-all cursor-pointer">Xoá</button>
            </td>
        </tr>`).join('');
}

async function addEmployeeDependent() {
    if (!currentDependentsEmployeeId) return;
    const v = id => (_depEl(id)?.value || '').trim();
    const payload = {
        full_name: v('dep-full-name'),
        relationship: v('dep-relationship') || 'CHILD',
        national_id: v('dep-national-id'),
        tax_id: v('dep-tax-id'),
        date_of_birth: v('dep-dob') || null,
        start_date: v('dep-start-date'),
        end_date: v('dep-end-date') || null,
    };
    if (!payload.full_name || !payload.start_date) {
        showToast('warning', 'Nhập họ tên và tháng bắt đầu giảm trừ.', 'Thiếu thông tin');
        return;
    }
    try {
        const res = await fetchWithAuth(`/api/personnel/employees/${currentDependentsEmployeeId}/dependents/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
            const err = data.errors ? Object.entries(data.errors).map(([k, x]) => `${k}: ${x}`).join('; ') : (data.message || 'Không thể lưu.');
            throw new Error(err);
        }
        ['dep-full-name', 'dep-national-id', 'dep-tax-id', 'dep-dob', 'dep-start-date', 'dep-end-date'].forEach(i => { if (_depEl(i)) _depEl(i).value = ''; });
        showToast('success', data.message || 'Đã thêm người phụ thuộc.', 'Thành công');
        await loadEmployeeDependents(currentDependentsEmployeeId);
    } catch (err) {
        showToast('error', err.message || 'Không thể lưu người phụ thuộc.', 'Lỗi');
    }
}

async function deleteEmployeeDependent(publicId) {
    if (!currentDependentsEmployeeId || !publicId) return;
    const ok = await showConfirmModal({
        title: 'Xoá người phụ thuộc',
        message: 'Bản ghi được lưu vết và chuyển sang xoá mềm. Tiếp tục?',
        confirmText: 'Xoá',
        cancelText: 'Huỷ bỏ',
        type: 'danger'
    });
    if (!ok) return;
    try {
        const res = await fetchWithAuth(`/api/personnel/employees/${currentDependentsEmployeeId}/dependents/${publicId}/`, { method: 'DELETE' });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) throw new Error(data.message || 'Không thể xoá.');
        showToast('success', data.message || 'Đã xoá người phụ thuộc.', 'Thành công');
        await loadEmployeeDependents(currentDependentsEmployeeId);
    } catch (err) {
        showToast('error', err.message, 'Lỗi');
    }
}

window.loadEmployeeDependents = loadEmployeeDependents;
window.hideEmployeeDependents = hideEmployeeDependents;
window.addEmployeeDependent = addEmployeeDependent;
window.deleteEmployeeDependent = deleteEmployeeDependent;
