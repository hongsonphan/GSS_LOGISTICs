// --- H2–H4: Hợp đồng · Chấm công · Bảng lương · Chính sách · Đơn nghỉ của tôi ---
// Dùng lại tiện ích _h5* của hr/leave-recruit-assets.js (cùng file app.js).
const _vnd = n => Number(n || 0).toLocaleString('vi-VN');
const _CONTRACT_STATUS_CLASS = { DRAFT: 'text-amber-700', ACTIVE: 'text-emerald-700', TERMINATED: 'text-slate-400' };
Object.assign(_H5_STATUS_CLASS, _CONTRACT_STATUS_CLASS, { REVIEWED: 'text-blue-700', LOCKED: 'text-indigo-700', PAID: 'text-emerald-700' });

// ============================== HỢP ĐỒNG ==============================
let _contractRows = [];
let _appendixContract = null;

async function loadContracts() {
    const q = new URLSearchParams();
    if (_h5v('contract-filter-status')) q.set('status', _h5v('contract-filter-status'));
    if (_h5v('contract-filter-emp')) q.set('employee_code', _h5v('contract-filter-emp'));
    const [r, exp] = await Promise.all([_h5Json(`/api/personnel/contracts/?${q}`), _h5Json('/api/personnel/contracts/expiring/?days=30')]);
    _contractRows = (r.data && r.data.results) || [];
    const box = _h5('contract-expiring-box');
    const soon = (exp.data && exp.data.results) || [];
    if (box) {
        box.classList.toggle('hidden', !soon.length);
        box.innerText = soon.length ? 'Sắp hết hạn (30 ngày): ' + soon.map(x => `${x.employee_code} – ${x.contract_number} (${x.days_left < 0 ? 'quá hạn ' + (-x.days_left) : 'còn ' + x.days_left} ngày)`).join(' · ') : '';
    }
    const tbody = _h5('contract-tbody');
    if (!tbody) return;
    if (!r.ok || !_contractRows.length) { tbody.innerHTML = _h5Empty(8, r.ok ? 'Chưa có hợp đồng.' : _h5Err(r, 'Không tải được hợp đồng.')); return; }
    tbody.innerHTML = _contractRows.map(c => `
        <tr class="border-b border-slate-200 hover:bg-slate-50">
            <td class="py-2.5 px-3.5 font-mono font-bold text-teal-900">${escapeHtml(c.contract_number)}</td>
            <td class="py-2.5 px-3.5"><span class="font-mono font-bold">${escapeHtml(c.employee_code)}</span> ${escapeHtml(c.employee_name)}</td>
            <td class="py-2.5 px-3.5">${escapeHtml(c.type_label)}</td>
            <td class="py-2.5 px-3.5 font-mono tabular-nums">${escapeHtml(c.start_date)} → ${escapeHtml(c.effective_end_date || 'không thời hạn')}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${_vnd(c.base_salary)}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${_vnd(c.total_salary)}</td>
            <td class="py-2.5 px-3.5 text-center">${_h5Status(c.status, c.status_label)}</td>
            <td class="py-2.5 px-3.5 text-center"><div class="inline-flex gap-1.5">
                ${c.status === 'DRAFT' ? _h5Btn('Kích hoạt', `activateContract('${c.public_id}')`) + _h5Btn('Xoá', `deleteContract('${c.public_id}')`, 'rose') : ''}
                ${c.status === 'ACTIVE' ? _h5Btn('Phụ lục', `openAppendices('${c.public_id}')`) + _h5Btn('Chấm dứt', `terminateContract('${c.public_id}')`, 'rose') : ''}
            </div></td>
        </tr>`).join('');
}

async function submitContract() {
    const body = {
        employee_code: _h5v('ct-emp'), contract_type: _h5v('ct-type'), start_date: _h5v('ct-start'), end_date: _h5v('ct-end') || null,
        job_title: _h5v('ct-title'), base_salary: _h5v('ct-base') || 0, insurance_salary: _h5v('ct-ins') || 0,
        allowance_amount: _h5v('ct-allow') || 0, subsidy_amount: _h5v('ct-subsidy') || 0, probation_rate: _h5v('ct-prob') || 100,
        tax_resident_type: _h5v('ct-resident'), is_social_insurance: !!_h5('ct-si')?.checked, is_taxable: !!_h5('ct-tax')?.checked,
        is_union_member: !!_h5('ct-union')?.checked,
    };
    const r = await _h5Json('/api/personnel/contracts/', 'POST', body);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không tạo được hợp đồng.'), 'Lỗi'); return; }
    showToast('success', r.data.message, 'Thành công');
    if (_h5('contract-filter-status')) _h5('contract-filter-status').value = '';
    loadContracts();
}

async function activateContract(pid) {
    const r = await _h5Json(`/api/personnel/contracts/${pid}/activate/`, 'POST', {});
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không kích hoạt được.'), r.ok ? 'Thành công' : 'Lỗi');
    loadContracts();
}

async function deleteContract(pid) {
    const ok = await showConfirmModal({ title: 'Xoá hợp đồng dự thảo', message: 'Xoá hợp đồng dự thảo này?', confirmText: 'Xoá', cancelText: 'Huỷ bỏ', type: 'danger' });
    if (!ok) return;
    const r = await _h5Json(`/api/personnel/contracts/${pid}/`, 'DELETE');
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không xoá được.'), r.ok ? 'Thành công' : 'Lỗi');
    loadContracts();
}

async function terminateContract(pid) {
    const reason = (window.prompt('Lý do chấm dứt hợp đồng:') || '').trim();
    if (!reason) return;
    const date = (window.prompt('Ngày chấm dứt (YYYY-MM-DD):', new Date().toISOString().slice(0, 10)) || '').trim();
    if (!date) return;
    const r = await _h5Json(`/api/personnel/contracts/${pid}/terminate/`, 'POST', { date, reason });
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không chấm dứt được.'), r.ok ? 'Thành công' : 'Lỗi');
    loadContracts();
}

async function openAppendices(pid) {
    _appendixContract = pid;
    const r = await _h5Json(`/api/personnel/contracts/${pid}/`);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không tải được phụ lục.'), 'Lỗi'); return; }
    _h5('appendix-box').classList.remove('hidden');
    _h5('appendix-contract-label').innerText = r.data.contract.contract_number;
    const list = r.data.appendices || [];
    _h5('appendix-list').innerHTML = list.length ? list.map(a => `<div><span class="font-mono font-bold">${escapeHtml(a.appendix_number)}</span> · hiệu lực ${escapeHtml(a.effective_date)} · ${escapeHtml(a.change_summary)}
        ${_h5Btn('Xoá', `deleteAppendix('${a.public_id}')`, 'rose')}</div>`).join('') : 'Chưa có phụ lục.';
    _h5('appendix-box').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

async function submitAppendix() {
    const num = id => (_h5v(id) === '' ? null : _h5v(id));
    const body = {
        effective_date: _h5v('ap-effective'), new_base_salary: num('ap-base'), new_insurance_salary: num('ap-ins'),
        new_allowance_amount: num('ap-allow'), new_subsidy_amount: num('ap-subsidy'), new_end_date: num('ap-end'), change_summary: _h5v('ap-summary'),
    };
    const r = await _h5Json(`/api/personnel/contracts/${_appendixContract}/appendices/`, 'POST', body);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không lập được phụ lục.'), 'Lỗi'); return; }
    showToast('success', r.data.message, 'Thành công');
    ['ap-effective', 'ap-base', 'ap-ins', 'ap-allow', 'ap-subsidy', 'ap-end', 'ap-summary'].forEach(i => { if (_h5(i)) _h5(i).value = ''; });
    openAppendices(_appendixContract);
}

async function deleteAppendix(aid) {
    const r = await _h5Json(`/api/personnel/contracts/${_appendixContract}/appendices/${aid}/`, 'DELETE');
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không xoá được.'), r.ok ? 'Thành công' : 'Lỗi');
    openAppendices(_appendixContract);
}

// ============================== CHẤM CÔNG ==============================
async function loadAttendance() {
    const mEl = _h5('att-month');
    if (mEl && !mEl.value) mEl.value = new Date().toISOString().slice(0, 7);
    const r = await _h5Json(`/api/personnel/attendance/?month=${_h5v('att-month')}`);
    const table = _h5('att-table');
    if (!table) return;
    if (!r.ok) { table.innerHTML = `<tr><td class="p-6 text-slate-400">${escapeHtml(_h5Err(r, 'Không tải được bảng công.'))}</td></tr>`; return; }
    const m = r.data;
    _h5('att-locked-note')?.classList.toggle('hidden', !m.locked);
    _h5('att-legend').innerText = m.codes.map(c => `${c.code} = ${c.label}`).join(' · ');
    const days = Array.from({ length: m.days_in_month }, (_, i) => i + 1);
    const dow = d => new Date(Number(_h5v('att-month').slice(0, 4)), Number(_h5v('att-month').slice(5, 7)) - 1, d).getDay();
    const head = `<tr class="bg-slate-100"><th class="sticky left-0 bg-slate-100 py-2 px-3 text-left font-bold text-slate-700 border border-slate-200">Nhân sự</th>` +
        days.map(d => `<th class="py-2 px-1 w-10 text-center font-bold border border-slate-200 ${dow(d) === 0 ? 'text-rose-600' : 'text-slate-700'}">${d}</th>`).join('') +
        `<th class="py-2 px-3 text-right font-bold text-slate-700 border border-slate-200">Công</th><th class="py-2 px-3 text-right font-bold text-slate-700 border border-slate-200">Tăng ca (giờ)</th></tr>`;
    const body = m.rows.map(row => `<tr><td class="sticky left-0 bg-white py-1.5 px-3 font-bold border border-slate-200"><span class="font-mono text-teal-900">${escapeHtml(row.employee_code)}</span> ${escapeHtml(row.employee_name)}</td>` +
        days.map(d => {
            const cell = row.days[d];
            const v = cell ? cell.code + (Number(cell.ot) > 0 ? '+' + Number(cell.ot) : '') : '';
            return `<td class="p-0 border border-slate-200 ${dow(d) === 0 ? 'bg-rose-50/50' : ''}"><input value="${escapeHtml(v)}" ${m.locked ? 'disabled' : ''} onchange="setAttendanceCell(this,'${row.employee_code}',${d})" class="w-10 h-8 text-center text-xs font-mono font-bold bg-transparent focus:bg-teal-50 focus:outline-hidden"></td>`;
        }).join('') +
        `<td class="py-1.5 px-3 text-right font-mono font-bold border border-slate-200">${escapeHtml(row.paid_days)}</td><td class="py-1.5 px-3 text-right font-mono border border-slate-200">${escapeHtml(row.overtime_hours)}</td></tr>`).join('');
    table.innerHTML = head + body;
}

async function setAttendanceCell(input, empCode, day) {
    const raw = input.value.trim();
    const [code, ot] = raw.split('+');
    const date = `${_h5v('att-month')}-${String(day).padStart(2, '0')}`;
    const r = await _h5Json('/api/personnel/attendance/day/', 'PUT', { employee_code: empCode, date, code: code || '', overtime_hours: ot ? Number(ot) : 0 });
    if (!r.ok) showToast('error', _h5Err(r, 'Không lưu được chấm công.'), 'Lỗi');
    loadAttendance();
}

async function autofillAttendance() {
    const raw = window.prompt('Ngày lễ trong tháng (YYYY-MM-DD, cách nhau dấu phẩy; để trống nếu không có):', '');
    if (raw === null) return;
    const holidays = raw.split(',').map(s => s.trim()).filter(Boolean);
    const r = await _h5Json('/api/personnel/attendance/autofill/', 'POST', { month: _h5v('att-month'), holidays });
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không điền được công.'), r.ok ? 'Thành công' : 'Lỗi');
    loadAttendance();
}

// ============================== BẢNG LƯƠNG ==============================
let _periods = [];
let _currentPeriod = null;
let _currentSlips = [];

async function loadPayroll(selectId) {
    const r = await _h5Json('/api/personnel/payroll-periods/');
    _periods = (r.data && r.data.results) || [];
    const sel = _h5('pay-period-select');
    if (!sel) return;
    sel.innerHTML = _periods.length ? _periods.map(p => `<option value="${p.public_id}">${escapeHtml(p.name)} – ${escapeHtml(p.status_label)}</option>`).join('') : '<option value="">Chưa có kỳ lương</option>';
    const keep = selectId || _currentPeriod?.public_id;
    if (keep && _periods.some(p => p.public_id === keep)) sel.value = keep;
    if (_periods.length) selectPeriod(sel.value); else { _currentPeriod = null; _h5('slip-tbody').innerHTML = _h5Empty(8, 'Tạo kỳ lương để bắt đầu.'); _h5('pay-period-bar')?.classList.add('hidden'); _h5('slip-tfoot').innerHTML = ''; }
}

async function createPayrollPeriod() {
    const month = _h5v('pay-new-month');
    if (!month) { showToast('warning', 'Chọn tháng của kỳ lương.', 'Thiếu thông tin'); return; }
    const r = await _h5Json('/api/personnel/payroll-periods/', 'POST', { month });
    if (!r.ok) { showToast('error', _h5Err(r, 'Không tạo được kỳ lương.'), 'Lỗi'); return; }
    showToast('success', r.data.message, 'Thành công');
    loadPayroll(r.data.data.public_id);
}

async function selectPeriod(pid) {
    if (!pid) return;
    const r = await _h5Json(`/api/personnel/payroll-periods/${pid}/`);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không tải được kỳ lương.'), 'Lỗi'); return; }
    _currentPeriod = r.data.period;
    _currentSlips = r.data.slips || [];
    renderPeriod();
}

function renderPeriod() {
    const p = _currentPeriod;
    const bar = _h5('pay-period-bar');
    if (!p || !bar) return;
    bar.classList.remove('hidden');
    const st = p.status;
    const next = { DRAFT: ['REVIEWED', 'Đánh dấu Đã kiểm tra'], REVIEWED: ['LOCKED', 'Chốt sổ'], LOCKED: ['PAID', 'Ghi nhận Đã chi trả'] }[st];
    bar.innerHTML = `
        <span class="font-bold text-slate-800">${escapeHtml(p.name)}</span> ${_h5Status(st, p.status_label)}
        <span class="text-slate-500">Chính sách: ${escapeHtml(p.policy_name || 'chưa tính')} ${p.policy_name ? (p.policy_confirmed ? '<b class="text-emerald-700">(đã xác nhận)</b>' : '<b class="text-rose-700">(CHƯA xác nhận)</b>') : ''}</span>
        <span class="flex-1"></span>
        ${st === 'DRAFT' ? `<label class="flex items-center gap-1.5 font-bold text-slate-600"><input type="checkbox" id="pay-assume-full"> Coi như đủ công nếu chưa chấm</label>` + _h5Btn('Tính lương', 'calculatePayroll()') + _h5Btn('Xoá kỳ', 'deletePeriod()', 'rose') : ''}
        ${(st === 'REVIEWED' || st === 'LOCKED') ? _h5Btn('Mở lại', `changePeriodStatus('${st === 'REVIEWED' ? 'DRAFT' : 'REVIEWED'}')`, 'slate') : ''}
        ${next ? _h5Btn(next[1], `changePeriodStatus('${next[0]}')`) : ''}
        ${(st === 'LOCKED' || st === 'PAID') ? _h5Btn('Xuất file chuyển khoản', 'exportBank()', 'slate') : ''}`;
    const tbody = _h5('slip-tbody');
    tbody.innerHTML = !_currentSlips.length ? _h5Empty(8, 'Chưa có phiếu lương: bấm Tính lương.') : _currentSlips.map(s => {
        const ins = Number(s.bhxh_employee) + Number(s.bhyt_employee) + Number(s.bhtn_employee);
        const ded = Number(s.advance_deductions) + Number(s.other_deductions);
        return `<tr class="border-b border-slate-200 hover:bg-slate-50">
            <td class="py-2.5 px-3.5"><span class="font-mono font-bold text-teal-900">${escapeHtml(s.employee_code)}</span> ${escapeHtml(s.employee_name)}
                ${(s.warnings || []).length ? `<div class="text-[11px] text-rose-700 font-bold">${escapeHtml(s.warnings.join(' · '))}</div>` : ''}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${escapeHtml(s.paid_days)}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${_vnd(s.gross_income)}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${_vnd(ins)}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${_vnd(s.pit_amount)}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums">${_vnd(ded)}</td>
            <td class="py-2.5 px-3.5 text-right font-mono tabular-nums font-black ${Number(s.net_salary) < 0 ? 'text-rose-700' : 'text-slate-900'}">${_vnd(s.net_salary)}</td>
            <td class="py-2.5 px-3.5 text-center">${_h5Btn('Chi tiết', `openSlip('${s.public_id}')`)}</td></tr>`;
    }).join('');
    _h5('slip-tfoot').innerHTML = _currentSlips.length ? `<tr><td class="py-2.5 px-3.5">TỔNG (${p.total_employees} người)</td><td></td>
        <td class="py-2.5 px-3.5 text-right font-mono">${_vnd(p.total_gross)}</td><td class="py-2.5 px-3.5 text-right font-mono">${_vnd(p.total_insurance_employee)}</td>
        <td class="py-2.5 px-3.5 text-right font-mono">${_vnd(p.total_pit)}</td><td class="py-2.5 px-3.5 text-right font-mono">${_vnd(p.total_deductions)}</td>
        <td class="py-2.5 px-3.5 text-right font-mono">${_vnd(p.total_net)}</td><td></td></tr>
        <tr class="text-[11px] text-slate-500 font-medium"><td colspan="8" class="py-1.5 px-3.5">Doanh nghiệp đóng thêm: BH ${_vnd(p.total_insurance_employer)} · Kinh phí công đoàn ${_vnd(p.total_union_employer)} · Đoàn phí người LĐ ${_vnd(p.total_union_employee)}</td></tr>` : '';
    _h5('slip-detail')?.classList.add('hidden');
}

async function calculatePayroll() {
    const body = { assume_full_attendance: !!_h5('pay-assume-full')?.checked };
    const r = await _h5Json(`/api/personnel/payroll-periods/${_currentPeriod.public_id}/calculate/`, 'POST', body);
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không tính được lương.'), r.ok ? 'Thành công' : 'Lỗi');
    loadPayroll(_currentPeriod.public_id);
}

async function changePeriodStatus(status) {
    const body = { status };
    if (status === 'PAID') {
        const m = (window.prompt('Hình thức chi trả: gõ BANK_TRANSFER (chuyển khoản) hoặc CASH (tiền mặt):', 'BANK_TRANSFER') || '').trim().toUpperCase();
        if (!m) return;
        const d = (window.prompt('Ngày chi trả (YYYY-MM-DD):', new Date().toISOString().slice(0, 10)) || '').trim();
        if (!d) return;
        body.payment_method = m; body.paid_date = d;
    } else {
        const labels = { REVIEWED: 'Đánh dấu đã kiểm tra', LOCKED: 'Chốt sổ (khoá công, lương, hạch toán sổ cái)', DRAFT: 'Mở lại về Dự thảo' };
        const ok = await showConfirmModal({ title: 'Đổi trạng thái kỳ lương', message: `${labels[status] || status}?`, confirmText: 'Đồng ý', cancelText: 'Huỷ bỏ', type: 'warning' });
        if (!ok) return;
    }
    const r = await _h5Json(`/api/personnel/payroll-periods/${_currentPeriod.public_id}/status/`, 'POST', body);
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không đổi được trạng thái.'), r.ok ? 'Thành công' : 'Lỗi');
    loadPayroll(_currentPeriod.public_id);
}

async function deletePeriod() {
    const ok = await showConfirmModal({ title: 'Xoá kỳ lương dự thảo', message: 'Xoá kỳ lương dự thảo này?', confirmText: 'Xoá', cancelText: 'Huỷ bỏ', type: 'danger' });
    if (!ok) return;
    const r = await _h5Json(`/api/personnel/payroll-periods/${_currentPeriod.public_id}/`, 'DELETE');
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không xoá được.'), r.ok ? 'Thành công' : 'Lỗi');
    _currentPeriod = null;
    loadPayroll();
}

function exportBank() {
    window.location.href = `/api/personnel/payroll-periods/${_currentPeriod.public_id}/bank-export/`;
}

async function openSlip(pid) {
    const r = await _h5Json(`/api/personnel/payroll-slips/${pid}/`);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không tải được phiếu lương.'), 'Lỗi'); return; }
    const s = r.data.slip, editable = r.data.period_status === 'DRAFT';
    const row = (label, v, bold) => `<tr class="border-b border-slate-100"><td class="py-1.5 px-3 text-slate-600">${label}</td><td class="py-1.5 px-3 text-right font-mono ${bold ? 'font-black' : ''}">${_vnd(v)}</td></tr>`;
    const lines = (s.lines || []).map(l => `<tr class="border-b border-slate-100"><td class="py-1.5 px-3">${escapeHtml(l.name)} <span class="text-slate-400">(${{ EARNING: 'cộng', ADVANCE: 'hoàn tạm ứng', DEDUCTION: 'trừ' }[l.kind]})</span></td>
        <td class="py-1.5 px-3 text-right font-mono">${_vnd(l.amount)}${Number(l.non_taxable_amount) ? ` <span class="text-slate-400">(miễn thuế ${_vnd(l.non_taxable_amount)})</span>` : ''}</td>
        <td class="py-1.5 px-3 text-center">${editable ? _h5Btn('Xoá', `removeSlipLine('${pid}','${l.public_id}')`, 'rose') : ''}</td></tr>`).join('');
    const box = _h5('slip-detail');
    box.classList.remove('hidden');
    box.innerHTML = `
        <div class="flex items-center justify-between"><div class="text-xs font-bold text-slate-800 uppercase tracking-wider">Phiếu lương ${escapeHtml(s.employee_code)} – ${escapeHtml(s.employee_name)} · kỳ ${escapeHtml(r.data.period_code)}</div>
            <div class="flex gap-1.5">${_h5Btn('In phiếu', `printSlip('${pid}')`, 'slate')}${_h5Btn('Đóng', `document.getElementById('slip-detail').classList.add('hidden')`, 'slate')}</div></div>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4"><table class="text-xs w-full"><tbody>
            ${row('Lương theo công (' + s.paid_days + '/' + s.standard_days + ' công, ' + s.probation_rate + '%)', s.time_salary)}${row('Tăng ca (' + s.overtime_hours + ' giờ)', s.overtime_pay)}
            ${row('Phụ cấp (chịu thuế)', s.allowance_amount)}${row('Trợ cấp (miễn thuế)', s.subsidy_amount)}${row('Khoản cộng khác', s.extra_earnings)}${row('Tổng thu nhập', s.gross_income, true)}
            ${row('BHXH ' + '(người LĐ)', s.bhxh_employee)}${row('BHYT (người LĐ)', s.bhyt_employee)}${row('BHTN (người LĐ)', s.bhtn_employee)}${row('Đoàn phí công đoàn', s.union_employee)}
            ${row('Thu nhập miễn thuế', s.exempt_income)}${row('Giảm trừ bản thân + ' + s.dependents_count + ' người phụ thuộc', Number(s.personal_relief_amount) + Number(s.dependent_relief_amount))}
            ${row('Thu nhập tính thuế', s.taxable_income)}${row('Thuế TNCN', s.pit_amount)}${row('Hoàn tạm ứng', s.advance_deductions)}${row('Khấu trừ khác', s.other_deductions)}
            ${row('THỰC LĨNH', s.net_salary, true)}</tbody></table>
            <div><div class="text-xs font-bold text-slate-700 mb-1">Khoản điều chỉnh thủ công</div>
                <table class="text-xs w-full mb-2"><tbody>${lines || '<tr><td class="py-2 px-3 text-slate-400">Chưa có.</td></tr>'}</tbody></table>
                ${editable ? `<div class="grid grid-cols-12 gap-2">
                    <select id="sl-kind" class="col-span-4 h-9 px-2 text-xs font-bold border border-slate-200 rounded-lg bg-white"><option value="EARNING">Cộng (thưởng, phụ cấp tháng)</option><option value="ADVANCE">Hoàn tạm ứng</option><option value="DEDUCTION">Trừ khác (phạt...)</option></select>
                    <input id="sl-name" placeholder="Tên khoản" class="col-span-4 h-9 px-2 text-xs border border-slate-200 rounded-lg bg-white">
                    <input id="sl-amount" type="number" min="1" placeholder="Số tiền" class="col-span-2 h-9 px-2 text-xs font-mono border border-slate-200 rounded-lg bg-white">
                    <input id="sl-exempt" type="number" min="0" placeholder="Miễn thuế" class="col-span-2 h-9 px-2 text-xs font-mono border border-slate-200 rounded-lg bg-white">
                    <button type="button" onclick="addSlipLine('${pid}')" class="col-span-12 h-9 bg-transparent border border-teal-600 text-teal-700 hover:bg-teal-600 hover:text-white rounded-lg text-xs font-bold transition-all cursor-pointer">Thêm khoản</button></div>` : ''}
            </div></div>`;
    box.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    window._lastSlipForPrint = s;
}

async function addSlipLine(pid) {
    const body = { kind: _h5v('sl-kind'), name: _h5v('sl-name'), amount: _h5v('sl-amount'), non_taxable_amount: _h5v('sl-exempt') || 0 };
    const r = await _h5Json(`/api/personnel/payroll-slips/${pid}/lines/`, 'POST', body);
    if (!r.ok) { showToast('error', _h5Err(r, 'Không thêm được khoản.'), 'Lỗi'); return; }
    await selectPeriod(_currentPeriod.public_id);
    openSlip(pid);
}

async function removeSlipLine(pid, lid) {
    const r = await _h5Json(`/api/personnel/payroll-slips/${pid}/lines/${lid}/`, 'DELETE');
    if (!r.ok) { showToast('error', _h5Err(r, 'Không xoá được.'), 'Lỗi'); return; }
    await selectPeriod(_currentPeriod.public_id);
    openSlip(pid);
}

function printSlip() {
    const s = window._lastSlipForPrint;
    if (!s) return;
    const row = (l, v) => `<tr><td>${l}</td><td style="text-align:right">${_vnd(v)}</td></tr>`;
    const w = window.open('', '_blank');
    if (!w) { showToast('warning', 'Trình duyệt chặn cửa sổ in.', 'In phiếu'); return; }
    w.document.write(`<html><head><title>Phiếu lương ${escapeHtml(s.employee_code)}</title><style>body{font-family:Calibri,Arial,sans-serif;font-size:13px;padding:24px}table{width:100%;border-collapse:collapse}td{border-bottom:1px solid #ddd;padding:4px 6px}h2{margin:0 0 8px}</style></head><body>
        <h2>PHIẾU LƯƠNG – ${escapeHtml(_currentPeriod?.name || '')}</h2><p><b>${escapeHtml(s.employee_name)}</b> (${escapeHtml(s.employee_code)})</p><table>
        ${row('Lương theo công', s.time_salary)}${row('Tăng ca', s.overtime_pay)}${row('Phụ cấp', s.allowance_amount)}${row('Trợ cấp', s.subsidy_amount)}${row('Khoản cộng khác', s.extra_earnings)}${row('<b>Tổng thu nhập</b>', s.gross_income)}
        ${row('BHXH + BHYT + BHTN (người LĐ)', Number(s.bhxh_employee) + Number(s.bhyt_employee) + Number(s.bhtn_employee))}${row('Đoàn phí', s.union_employee)}${row('Thuế TNCN', s.pit_amount)}${row('Hoàn tạm ứng', s.advance_deductions)}${row('Khấu trừ khác', s.other_deductions)}
        ${row('<b>THỰC LĨNH</b>', s.net_salary)}</table><script>window.onload=()=>window.print()<\/script></body></html>`);
    w.document.close();
}

// ============================== CHÍNH SÁCH ==============================
let _policies = [];
const _POLICY_FIELDS = [
    ['name', 'Tên chính sách', 'text', 4], ['effective_date', 'Hiệu lực từ', 'date', 2], ['standard_days', 'Công chuẩn/tháng', 'number', 2],
    ['personal_relief', 'Giảm trừ bản thân', 'number', 2], ['dependent_relief', 'Giảm trừ/người phụ thuộc', 'number', 2],
    ['max_insurance_salary', 'Trần lương đóng BHXH', 'number', 3], ['overtime_multiplier', 'Hệ số tăng ca', 'number', 2],
    ['bhxh_employee', 'BHXH người LĐ', 'number', 2], ['bhyt_employee', 'BHYT người LĐ', 'number', 2], ['bhtn_employee', 'BHTN người LĐ', 'number', 2], ['union_employee', 'Đoàn phí người LĐ', 'number', 2],
    ['bhxh_employer', 'BHXH doanh nghiệp', 'number', 2], ['bhyt_employer', 'BHYT doanh nghiệp', 'number', 2], ['bhtn_employer', 'BHTN doanh nghiệp', 'number', 2], ['union_employer', 'KPCĐ doanh nghiệp', 'number', 2],
    ['casual_rate', 'Thuế vãng lai', 'number', 2], ['casual_threshold', 'Ngưỡng vãng lai', 'number', 2], ['non_resident_rate', 'Thuế không cư trú', 'number', 2],
    ['legal_basis', 'Căn cứ pháp lý / ghi chú', 'text', 12],
];

function _isoFromVn(s) { const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(s || ''); return m ? `${m[3]}-${m[2]}-${m[1]}` : (s || ''); }

async function loadPolicies(selectId) {
    const [r, s] = await Promise.all([_h5Json('/api/personnel/payroll-policies/'), _h5Json('/api/personnel/hr-settings/')]);
    if (s.ok && _h5('set-leave-days')) _h5('set-leave-days').value = s.data.annual_leave_days;
    _policies = (r.data && r.data.results) || [];
    const sel = _h5('policy-select');
    if (!sel) return;
    sel.innerHTML = _policies.map(p => `<option value="${p.public_id}">${escapeHtml(p.name)} – từ ${escapeHtml(p.effective_date)} ${p.is_confirmed ? '(đã xác nhận)' : '(CHƯA xác nhận)'}</option>`).join('');
    if (selectId) sel.value = selectId;
    renderPolicy();
}

function _currentPolicy() { return _policies.find(p => p.public_id === _h5v('policy-select')); }

function renderPolicy() {
    const p = _currentPolicy();
    const form = _h5('policy-form');
    if (!p || !form) return;
    _h5('policy-status').innerHTML = p.is_confirmed ? `<span class="text-emerald-700">Đã xác nhận${p.confirmed_by_name ? ' bởi ' + escapeHtml(p.confirmed_by_name) : ''}</span>` : '<span class="text-rose-700">CHƯA xác nhận – cần kế toán đối chiếu quy định rồi xác nhận</span>';
    form.innerHTML = _POLICY_FIELDS.map(([k, label, type, span]) => `<div class="md:col-span-${span}"><label class="block font-bold text-slate-700 text-xs mb-1">${label}</label>
        <input data-pf="${k}" type="${type}" step="any" value="${escapeHtml(type === 'date' ? _isoFromVn(p[k]) : String(p[k] ?? ''))}" class="w-full h-10 px-3 text-xs ${type === 'number' ? 'font-mono' : ''} border border-slate-200 rounded-xl bg-white"></div>`).join('');
    _h5('policy-brackets').innerHTML = `<div class="text-xs font-bold text-slate-800 uppercase tracking-wider">Biểu thuế TNCN lũy tiến từng phần (thu nhập tính thuế/tháng)</div>` +
        p.brackets.map((b, i) => `<div class="grid grid-cols-12 gap-2 items-center text-xs"><span class="col-span-2 font-bold">Bậc ${b.level}</span>
            <input data-bu="${i}" type="number" placeholder="${b.upper_bound === null ? 'Không giới hạn' : ''}" value="${b.upper_bound ?? ''}" ${b.upper_bound === null ? 'disabled' : ''} class="col-span-5 h-9 px-2 font-mono border border-slate-200 rounded-lg bg-white">
            <input data-br="${i}" type="number" step="any" value="${b.rate}" class="col-span-3 h-9 px-2 font-mono border border-slate-200 rounded-lg bg-white"><span class="col-span-2 text-slate-500">thuế suất (0,05 = 5%)</span></div>`).join('');
}

function _collectPolicy() {
    const out = {};
    document.querySelectorAll('[data-pf]').forEach(el => { out[el.dataset.pf] = el.value; });
    const rows = [];
    document.querySelectorAll('[data-br]').forEach((el, i) => {
        const upper = document.querySelector(`[data-bu="${i}"]`);
        rows.push({ upper_bound: upper && upper.value !== '' ? upper.value : null, rate: el.value });
    });
    out.brackets = rows;
    return out;
}

async function savePolicy() {
    const p = _currentPolicy();
    if (!p) return;
    const r = await _h5Json(`/api/personnel/payroll-policies/${p.public_id}/`, 'PUT', _collectPolicy());
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không lưu được chính sách.'), r.ok ? 'Thành công' : 'Lỗi');
    loadPolicies(p.public_id);
}

async function confirmPolicy() {
    const p = _currentPolicy();
    if (!p) return;
    const ok = await showConfirmModal({ title: 'Xác nhận chính sách lương', message: 'Bạn xác nhận các tỷ lệ, mức giảm trừ và biểu thuế của chính sách này đã đúng quy định hiện hành?', confirmText: 'Xác nhận', cancelText: 'Huỷ bỏ', type: 'warning' });
    if (!ok) return;
    const r = await _h5Json(`/api/personnel/payroll-policies/${p.public_id}/confirm/`, 'POST', {});
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không xác nhận được.'), r.ok ? 'Thành công' : 'Lỗi');
    loadPolicies(p.public_id);
}

async function newPolicyFromCurrent() {
    const p = _currentPolicy();
    if (!p) return;
    const date = (window.prompt('Hiệu lực từ ngày (YYYY-MM-DD) của chính sách mới:') || '').trim();
    if (!date) return;
    const body = _collectPolicy();
    body.effective_date = date;
    body.name = `${p.name} (bản mới từ ${date})`;
    const r = await _h5Json('/api/personnel/payroll-policies/', 'POST', body);
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không thêm được chính sách.'), r.ok ? 'Thành công' : 'Lỗi');
    loadPolicies(r.ok ? r.data.data.public_id : p.public_id);
}

async function saveHRSettings() {
    const r = await _h5Json('/api/personnel/hr-settings/', 'PUT', { annual_leave_days: _h5v('set-leave-days') });
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không lưu được.'), r.ok ? 'Thành công' : 'Lỗi');
}

// ============================== ĐƠN NGHỈ CỦA TÔI (menu Profile) ==============================
function openMyLeaveModal() {
    if (typeof closeUserDropdown === 'function') closeUserDropdown();
    _h5('modal-my-leave')?.classList.remove('hidden');
    loadMyLeave();
}
function closeMyLeaveModal() { _h5('modal-my-leave')?.classList.add('hidden'); }

async function loadMyLeave() {
    const [bal, list] = await Promise.all([_h5Json('/api/personnel/leave-requests/balance/'), _h5Json('/api/personnel/leave-requests/')]);
    const b = _h5('my-leave-balance');
    if (b) b.innerText = bal.ok ? `Năm ${bal.data.year}: được ${bal.data.entitlement} ngày · đã nghỉ ${bal.data.used} · chờ duyệt ${bal.data.pending} · còn ${bal.data.remaining} ngày phép năm` : _h5Err(bal, 'Tài khoản chưa gắn hồ sơ nhân sự.');
    const tbody = _h5('my-leave-tbody');
    const rows = (list.data && list.data.results) || [];
    if (!tbody) return;
    tbody.innerHTML = !list.ok || !rows.length ? _h5Empty(5, 'Bạn chưa có đơn nghỉ nào.') : rows.map(x => `<tr class="border-b border-slate-200">
        <td class="py-2 px-3">${escapeHtml(x.leave_type_label)}</td>
        <td class="py-2 px-3 font-mono tabular-nums">${escapeHtml(x.start_date)} → ${escapeHtml(x.end_date)}${x.half_day ? ' (nửa ngày)' : ''}</td>
        <td class="py-2 px-3 text-right font-mono">${escapeHtml(String(x.days))}</td>
        <td class="py-2 px-3 text-center">${_h5Status(x.status, x.status_label)}${x.review_note ? `<div class="text-[11px] text-slate-400 font-normal">${escapeHtml(x.review_note)}</div>` : ''}</td>
        <td class="py-2 px-3 text-center">${x.status === 'PENDING' ? _h5Btn('Huỷ đơn', `cancelMyLeave('${x.public_id}')`, 'rose') : ''}</td></tr>`).join('');
}

async function submitMyLeave() {
    const body = { leave_type: _h5v('ml-type'), start_date: _h5v('ml-start'), end_date: _h5v('ml-end') || _h5v('ml-start'), half_day: !!_h5('ml-half')?.checked, reason: _h5v('ml-reason') };
    if (!body.start_date) { showToast('warning', 'Chọn ngày bắt đầu nghỉ.', 'Thiếu thông tin'); return; }
    const r = await _h5Json('/api/personnel/leave-requests/', 'POST', body);
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không gửi được đơn.'), r.ok ? 'Thành công' : 'Lỗi');
    if (r.ok) ['ml-start', 'ml-end', 'ml-reason'].forEach(i => { if (_h5(i)) _h5(i).value = ''; });
    loadMyLeave();
}

async function cancelMyLeave(pid) {
    const r = await _h5Json(`/api/personnel/leave-requests/${pid}/cancel/`, 'POST', {});
    showToast(r.ok ? 'success' : 'error', r.ok ? r.data.message : _h5Err(r, 'Không huỷ được đơn.'), r.ok ? 'Thành công' : 'Lỗi');
    loadMyLeave();
}

Object.assign(window, {
    loadContracts, submitContract, activateContract, deleteContract, terminateContract, openAppendices, submitAppendix, deleteAppendix,
    loadAttendance, setAttendanceCell, autofillAttendance,
    loadPayroll, createPayrollPeriod, selectPeriod, calculatePayroll, changePeriodStatus, deletePeriod, exportBank, openSlip, addSlipLine, removeSlipLine, printSlip,
    loadPolicies, renderPolicy, savePolicy, confirmPolicy, newPolicyFromCurrent, saveHRSettings,
    openMyLeaveModal, closeMyLeaveModal, loadMyLeave, submitMyLeave, cancelMyLeave,
});
