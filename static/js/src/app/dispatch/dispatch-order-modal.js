// Module Quản lý Trang Lập Lệnh Điều Động & Phân Bổ Vendor (GSS TMS - Dedicated View)

let mdoActiveBookings = [];
let mdoSubcontractors = [];
let mdoCurrentBooking = null;
let mdoCurrentAllocations = [];

async function openDispatchOrderPage(preselectedBookingId = null, updateHistory = true) {
    // Ẩn tất cả các view khác
    document.querySelectorAll('.view').forEach(v => v.classList.add('hidden-view'));
    
    // Mở trang view Lệnh Điều Động
    const orderView = document.getElementById('view-dispatch-order');
    if (orderView) orderView.classList.remove('hidden-view');

    // Ẩn modal cũ nếu còn sót
    const oldModal = document.getElementById('modal-dispatch-order');
    if (oldModal) oldModal.classList.add('hidden');

    // Cập nhật URL sạch trên trình duyệt
    if (updateHistory && window.history && window.history.pushState) {
        const orderPath = preselectedBookingId ? `/dispatch/orders/${preselectedBookingId}` : '/dispatch/orders/new';
        if (window.location.pathname !== orderPath) {
            window.history.pushState({ view: 'dispatch-order', bookingId: preselectedBookingId }, '', orderPath);
        }
    }

    // Reset giao diện
    const resultBox = document.getElementById('mdo-result-box');
    if (resultBox) resultBox.classList.add('hidden');
    const tbody = document.getElementById('mdo-allocations-tbody');
    if (tbody) tbody.innerHTML = '';
    mdoUpdateStats(0, 0);

    // Mặc định ngày hiệu lực
    const today = new Date().toISOString().split('T')[0];
    const next7Days = new Date(Date.now() + 7 * 86400000).toISOString().split('T')[0];
    const fromInp = document.getElementById('mdo-valid-from');
    const toInp = document.getElementById('mdo-valid-to');
    if (fromInp) fromInp.value = today;
    if (toInp) toInp.value = next7Days;

    // Nạp danh sách Nhà xe nếu chưa có
    try {
        const subRes = await fetchWithAuth('/api/master-data/subcontractors/');
        if (subRes.ok) {
            const subData = await subRes.json();
            mdoSubcontractors = (subData.results || subData || []).filter(s => s.is_active !== false);
        }
    } catch (e) {
        console.warn('Không tải được danh sách nhà xe:', e);
    }

    // Nạp danh sách Booking
    const sel = document.getElementById('mdo-select-booking');
    if (sel) {
        sel.innerHTML = '<option value="">-- Đang tải danh sách Booking... --</option>';
        try {
            const res = await fetchWithAuth('/api/bookings/active/');
            if (res.ok) {
                const data = await res.json();
                mdoActiveBookings = data.data || data.results || data || [];
                let html = '<option value="">-- Chọn Booking / Đơn Hàng Cần Lập Lệnh Điều Động --</option>';
                mdoActiveBookings.forEach(b => {
                    const rawCode = b.booking_code || b.booking_number || `BK#${b.id}`;
                    const code = rawCode.startsWith("DD.") ? rawCode : (rawCode.startsWith("BK.") ? `DD.${rawCode}` : `DD.BK.${rawCode}`);
                    const cust = b.customer_name || b.customer || 'Khách hàng';
                    const conts = b.total_containers || 1;
                    const route = `${b.pickup_location || 'A'} -> ${b.delivery_location || 'B'}`;
                    html += `<option value="${b.id}">${code} - ${cust} (${conts} cont, ${route})</option>`;
                });
                sel.innerHTML = html;

                if (preselectedBookingId) {
                    sel.value = String(preselectedBookingId);
                    await onDispatchOrderBookingChanged(preselectedBookingId);
                }
            } else {
                sel.innerHTML = '<option value="">-- Không có Booking nào đang chờ điều xe --</option>';
            }
        } catch (e) {
            sel.innerHTML = '<option value="">-- Lỗi tải danh sách Booking --</option>';
        }
    }
}

function backToDispatchOrders() {
    // Ẩn view Lệnh Điều Động
    const orderView = document.getElementById('view-dispatch-order');
    if (orderView) orderView.classList.add('hidden-view');

    // Mở lại view Điều Vận
    const dispatchView = document.getElementById('view-dieu-van');
    if (dispatchView) dispatchView.classList.remove('hidden-view');

    // Chuyển về tab Lệnh Điều Động và làm mới
    if (typeof switchDispatchViewTab === 'function') switchDispatchViewTab('orders');
    if (typeof loadDispatchOrdersTab === 'function') loadDispatchOrdersTab();

    if (window.history && window.history.pushState) {
        window.history.pushState({ tabId: 'dieu-van' }, '', '/dispatch');
    }
}
window.openDispatchOrderPage = openDispatchOrderPage;
window.backToDispatchOrders = backToDispatchOrders;

// Tương thích ngược gọi openDispatchOrderModal
function openDispatchOrderModal(preselectedBookingId = null) {
    return openDispatchOrderPage(preselectedBookingId, true);
}
window.openDispatchOrderModal = openDispatchOrderModal;

function closeDispatchOrderModal() {
    const orderView = document.getElementById('view-dispatch-order');
    if (orderView && !orderView.classList.contains('hidden-view')) {
        orderView.classList.add('hidden-view');
    }
    const oldModal = document.getElementById('modal-dispatch-order');
    if (oldModal) oldModal.classList.add('hidden');
}
window.closeDispatchOrderModal = closeDispatchOrderModal;

async function onDispatchOrderBookingChanged(bookingId) {
    const summaryCard = document.getElementById('mdo-booking-summary');
    const badge = document.getElementById('mdo-booking-badge');
    const headerCode = document.getElementById('mdo-header-order-code');
    const headerBadge = document.getElementById('mdo-header-status-badge');
    const headerCust = document.getElementById('mdo-header-customer');
    const headerType = document.getElementById('mdo-header-type');
    const headerBL = document.getElementById('mdo-header-bl');
    const tbody = document.getElementById('mdo-allocations-tbody');
    if (tbody) tbody.innerHTML = '';

    if (!bookingId) {
        if (summaryCard) summaryCard.classList.add('hidden');
        if (badge) badge.innerText = 'Đang chọn: --';
        if (headerCode) headerCode.innerText = 'LĐĐ: --';
        if (headerBadge) {
            headerBadge.innerText = 'Chờ điều phối';
            headerBadge.className = 'px-2.5 py-0.5 rounded-lg text-xs font-bold font-heading bg-amber-100 text-amber-800 border border-amber-300';
        }
        mdoCurrentBooking = null;
        mdoUpdateStats(0, 0);
        return;
    }

    // Nạp chi tiết Booking từ API để có đầy đủ thông tin chuẩn Lệnh Điều Động
    let b = mdoActiveBookings.find(x => String(x.id) === String(bookingId)) || null;
    try {
        const detailRes = await fetchWithAuth(`/api/bookings/${bookingId}/`);
        if (detailRes.ok) {
            const detailJson = await detailRes.json();
            b = { ...b, ...detailJson };
        }
    } catch (err) {
        console.warn('Không tải được chi tiết booking qua /api/bookings/:', err);
    }

    if (!b) return;
    mdoCurrentBooking = b;

    if (summaryCard) summaryCard.classList.remove('hidden');
    const rawCode = b.booking_code || b.booking_number || `BK#${b.id}`;
    const code = rawCode.startsWith("DD.") ? rawCode : (rawCode.startsWith("BK.") ? `DD.${rawCode}` : `DD.BK.${rawCode}`);
    if (badge) badge.innerText = `Đang chọn: ${code}`;
    if (headerCode) headerCode.innerText = code;
    if (headerCust) headerCust.innerText = b.customer_name || b.customer || '--';
    if (headerType) headerType.innerText = b.booking_type_display || (b.booking_type === 'EXPORT_FCL' ? 'Kéo Cont Xuất Khẩu' : (b.booking_type === 'IMPORT_FCL' ? 'Kéo Cont Nhập Khẩu' : 'Vận Chuyển Nội Địa'));
    if (headerBL) headerBL.innerText = b.booking_number || b.mbl_number || b.booking_code || '--';

    const totalConts = Number(b.total_containers) || 1;
    const dispatchedConts = Number(b.dispatched_containers) || 0;

    if (headerBadge) {
        if (dispatchedConts >= totalConts) {
            headerBadge.innerText = `Đã phát lệnh đủ (${dispatchedConts}/${totalConts} cont)`;
            headerBadge.className = 'px-2.5 py-0.5 rounded-lg text-xs font-bold font-heading bg-emerald-100 text-emerald-800 border border-emerald-300';
        } else if (dispatchedConts > 0) {
            headerBadge.innerText = `Đang điều phối (${dispatchedConts}/${totalConts} cont)`;
            headerBadge.className = 'px-2.5 py-0.5 rounded-lg text-xs font-bold font-heading bg-sky-100 text-sky-800 border border-sky-300';
        } else {
            headerBadge.innerText = `Chờ điều phối (0/${totalConts} cont)`;
            headerBadge.className = 'px-2.5 py-0.5 rounded-lg text-xs font-bold font-heading bg-amber-100 text-amber-800 border border-amber-300';
        }
    }

    const setT = (id, val) => { const el = document.getElementById(id); if (el) el.innerText = val || '--'; };
    const setH = (id, val) => { const el = document.getElementById(id); if (el) el.innerHTML = val || '--'; };

    // Điền chi tiết Thẻ A (Hồ sơ đơn hàng & Vận đơn)
    setT('mdo-sum-customer', b.customer_name || b.customer);
    setT('mdo-sum-code-bl', `${code} ${b.booking_number ? `(B/L: ${b.booking_number})` : ''}`);
    setT('mdo-sum-type', b.booking_type_display || (b.booking_type === 'EXPORT_FCL' ? 'Kéo Cont Xuất Khẩu' : (b.booking_type === 'IMPORT_FCL' ? 'Kéo Cont Nhập Khẩu' : 'Vận Chuyển Nội Địa')));
    setT('mdo-sum-vessel', (b.shipping_line || '--') + (b.vessel_voyage ? ` / ${b.vessel_voyage}` : ''));
    setT('mdo-sum-cargo', b.commodity || b.actual_cargo_name || 'Hàng tiêu chuẩn');
    setT('mdo-sum-containers', `${totalConts} Cont (${b.container_size || '40HC'})`);
    setT('mdo-sum-price', `${typeof formatNumberVN === 'function' ? formatNumberVN(b.selling_freight_price || 0) : (b.selling_freight_price || 0)} đ`);

    // Điền chi tiết Thẻ B (Lộ trình 3 điểm TMS)
    setT('mdo-sum-pickup', b.pickup_location || 'Cảng Cát Lái');
    setT('mdo-sum-delivery', b.delivery_location || 'Kho khách hàng');
    setT('mdo-sum-dropoff', b.dropoff_location || 'Depot hạ rỗng');
    setT('mdo-sum-route', `${b.pickup_location || 'Điểm 1'} -> ${b.delivery_location || 'Điểm 2'} -> ${b.dropoff_location || 'Điểm 3'}`);

    // Điền chi tiết Thẻ C (Kế hoạch & Hạn lệnh)
    const loadDateStr = b.loading_date ? (typeof formatDateVN === 'function' ? formatDateVN(b.loading_date) : b.loading_date) : '--';
    setT('mdo-sum-loading-date', `${loadDateStr} ${b.loading_time || ''}`);
    const doExpStr = b.do_expiry ? (typeof formatDateVN === 'function' ? formatDateVN(b.do_expiry) : b.do_expiry) : '--';
    setT('mdo-sum-do-expiry', doExpStr);

    const demDays = b.free_time_demurrage || 7;
    const detDays = b.free_time_detention || 7;
    const demExp = b.dem?.expiry ? (typeof formatDateVN === 'function' ? formatDateVN(b.dem.expiry) : b.dem.expiry) : '';
    const detExp = b.det?.expiry ? (typeof formatDateVN === 'function' ? formatDateVN(b.det.expiry) : b.det.expiry) : '';
    setT('mdo-sum-dem', `${demDays} ngày ${demExp ? `(Hạn: ${demExp})` : ''}`);
    setT('mdo-sum-det', `${detDays} ngày ${detExp ? `(Hạn: ${detExp})` : ''}`);

    const notes = [b.destination_notes, b.road_restrictions].filter(Boolean).join(' | ');
    setH('mdo-sum-notes', notes ? `<i class="ph-bold ph-warning text-amber-600 text-xs"></i> <strong class="text-amber-900">Lưu ý:</strong> ${escapeHtml(notes)}` : '<i class="ph-bold ph-check-circle text-teal-600 text-xs"></i> Đường thông thoáng, không có cấm tải.');

    // Nạp ngày hiệu lực mặc định
    const validFromInp = document.getElementById('mdo-valid-from');
    const validToInp = document.getElementById('mdo-valid-to');
    if (validFromInp && b.loading_date) validFromInp.value = b.loading_date;

    // Nạp danh sách các Nhà xe được phân bổ & hiển thị thẻ Link Cổng Nhà Xe
    await mdoReloadAllocationsAndCards(b.id);

    // Nạp danh sách container chi tiết của B/L
    await loadMdoContainers(b.id);
}



function mdoAddAllocationRow(subId = null, count = 1, note = '', isExisting = false, vendorLink = '', allocId = null, allocObj = null) {
    const tbody = document.getElementById('mdo-allocations-tbody');
    if (!tbody) return;

    const rowIdx = tbody.children.length + 1;
    const tr = document.createElement('tr');
    tr.className = 'hover:bg-slate-50 transition-colors'; 
    if (isExisting) {
        tr.dataset.existing = '1';
        if (allocId) tr.dataset.allocId = allocId;
        tr.dataset.origCount = count;
    }

    let subOptions = '<option value="">-- Chọn Nhà xe (Vendor) --</option>';
    mdoSubcontractors.forEach(s => {
        const sel = subId && String(s.id) === String(subId) ? 'selected' : '';
        subOptions += `<option value="${s.id}" ${sel}>${escapeHtml((s.code ? s.code + ' · ' : '') + (s.short_name || s.name))}</option>`;
    });

    tr.innerHTML = `
        <td class="p-2.5 text-center font-bold text-slate-500">${rowIdx}</td>
        <td class="p-2.5">
            <select class="mdo-sub-select w-full h-8.5 px-2.5 bg-white border border-slate-300 rounded-lg text-xs font-bold text-slate-800" ${isExisting ? 'disabled' : ''}>
                ${subOptions}
            </select>
            ${isExisting && allocObj ? `
                <div class="flex items-center gap-1.5 mt-1.5 flex-wrap text-xs font-bold ${(allocObj.filled >= allocObj.allocated_containers && allocObj.allocated_containers > 0) ? 'text-emerald-700' : ((allocObj.filled > 0) ? 'text-sky-700' : 'text-amber-700')}">
                    <i class="ph-bold ${(allocObj.filled >= allocObj.allocated_containers && allocObj.allocated_containers > 0) ? 'ph-check-circle' : ((allocObj.filled > 0) ? 'ph-arrows-clockwise' : 'ph-clock')}"></i>
                    <span>${(allocObj.filled >= allocObj.allocated_containers && allocObj.allocated_containers > 0) ? `Đã khai báo đủ (${allocObj.filled}/${allocObj.allocated_containers} xe)` : ((allocObj.filled > 0) ? `Đang khai báo (${allocObj.filled}/${allocObj.allocated_containers} xe)` : `Chờ Vendor khai báo (0/${allocObj.allocated_containers} xe)`)}</span>
                </div>
            ` : ''}
            ${isExisting && vendorLink ? `
                <div class="flex items-center gap-1.5 mt-2 flex-wrap">
                    <a href="${vendorLink}" target="_blank" 
                        class="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-teal-50 border border-teal-300 text-teal-800 text-[11px] font-bold hover:bg-teal-100 transition-colors shadow-2xs"
                        title="Mở Cổng Nhà Xe để xem giao diện khai báo">
                        <i class="ph-bold ph-arrow-square-out text-teal-700"></i> Cổng Nhà Xe
                    </a>
                    <button type="button" onclick="mdoCopyVendorLink('${vendorLink}')" 
                        class="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 border border-slate-300 text-slate-700 text-[11px] font-bold transition-colors cursor-pointer"
                        title="Sao chép link gửi Zalo cho nhà xe">
                        <i class="ph-bold ph-copy text-slate-600"></i> Copy Link
                    </button>
                    <button type="button" onclick="printDispatchOrderSlip(mdoCurrentBooking?.id, ${subId})" 
                        class="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-white hover:bg-slate-50 border border-slate-300 text-slate-700 text-[11px] font-bold transition-colors cursor-pointer"
                        title="In phiếu lệnh riêng cho nhà xe này (không có cước)">
                        <i class="ph-bold ph-printer text-teal-600"></i> In Phiếu
                    </button>
                </div>
            ` : ''}
        </td>
        <td class="p-2.5 text-center">
            <input type="number" min="1" value="${count}" oninput="mdoRecalcAllocations()" ${isExisting ? 'disabled' : ''}
                class="mdo-count-input w-24 h-8.5 px-2.5 bg-white border border-slate-300 rounded-lg text-xs font-bold text-center text-teal-800 font-heading ${isExisting ? 'bg-slate-100' : ''}">
        </td>
        <td class="p-2.5">
            <input type="text" placeholder="Lưu ý riêng cho nhà xe này..." value="${escapeHtml(note)}"
                class="mdo-note-input w-full h-8.5 px-2.5 bg-white border border-slate-300 rounded-lg text-xs">
        </td>
        <td class="p-2.5 text-center">
            <label class="inline-flex items-center cursor-pointer">
                <input type="checkbox" checked class="mdo-email-chk rounded text-teal-600 focus:ring-teal-500 h-4 w-4">
            </label>
        </td>
        <td class="p-2.5 text-center">
            <button type="button" onclick="mdoRemoveAllocationRow(this)" 
                class="text-slate-400 hover:text-rose-600 p-1 rounded transition-colors cursor-pointer" title="${isExisting ? 'Thu hồi phân bổ này' : 'Xóa dòng này'}">
                <i class="ph-bold ph-trash text-sm"></i>
            </button>
        </td>
    `;

    tbody.appendChild(tr);
    mdoRecalcAllocations();
}

async function mdoRemoveAllocationRow(btn) {
    const tr = btn.closest('tr');
    if (!tr) return;
    if (tr.dataset.existing === '1' && tr.dataset.allocId) {
        if (!confirm('Bạn có chắc chắn muốn thu hồi lệnh phân bổ này của Nhà xe?')) return;
        try {
            const res = await fetchWithAuth(`/api/vendor-allocations/${tr.dataset.allocId}/`, {
                method: 'PATCH',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action: 'revoke' })
            });
            const out = await res.json();
            if (res.ok && out.success) {
                showToast('success', 'Đã thu hồi phân bổ thành công!');
                if (mdoCurrentBooking && typeof onDispatchOrderBookingChanged === 'function') {
                    await onDispatchOrderBookingChanged(mdoCurrentBooking.id);
                } else {
                    tr.remove();
                    mdoRecalcAllocations();
                }
                if (typeof loadDispatchOrdersTab === 'function') loadDispatchOrdersTab();
            } else {
                showToast('danger', out.message || 'Không thể thu hồi phân bổ.');
            }
        } catch (e) {
            showToast('danger', 'Lỗi kết nối khi thu hồi: ' + e.message);
        }
    } else {
        tr.remove();
        mdoRecalcAllocations();
    }
}
window.mdoRemoveAllocationRow = mdoRemoveAllocationRow;



function mdoRecalcAllocations() {

    const total = mdoCurrentBooking ? (Number(mdoCurrentBooking.total_containers) || 1) : 0;

    const inputs = document.querySelectorAll('.mdo-count-input');

    let allocated = 0;

    inputs.forEach(inp => {

        allocated += Number(inp.value) || 0;

    });

    const remaining = total - allocated;

    mdoUpdateStats(allocated, remaining);

}



function mdoUpdateStats(allocated, remaining) {

    const aEl = document.getElementById('mdo-stat-allocated');

    const rEl = document.getElementById('mdo-stat-remaining');

    if (aEl) aEl.innerText = allocated;

    if (rEl) {

        rEl.innerText = remaining;

        rEl.className = remaining < 0 ? 'text-rose-600 font-black' : (remaining === 0 ? 'text-emerald-600 font-black' : 'text-amber-700 font-bold');

    }

}



async function submitDispatchOrderAllocation() {
    if (!mdoCurrentBooking) {
        showToast('warning', 'Vui lòng chọn Booking trước khi phát lệnh.');
        return;
    }

    const rows = document.querySelectorAll('#mdo-allocations-tbody tr');
    // Giao theo từng cont: nhà xe hiện ở dạng thẻ (không có dòng bảng) nhưng vẫn là phiếu hợp lệ để phát lệnh
    const cardAllocs = rows.length ? [] : (mdoCurrentAllocations || []);
    if (!rows.length && !cardAllocs.length) {
        showToast('warning', 'Chưa có nhà xe nào được giao container. Hãy tích chọn cont bên dưới và giao cho nhà xe trước.');
        return;
    }

    const newAllocations = [];
    let hasError = false;

    rows.forEach((tr, i) => {
        if (tr.dataset.existing === '1') {
            // Dòng phân bổ đã có trong CSDL
            return;
        }
        const subId = tr.querySelector('.mdo-sub-select')?.value;
        const count = Number(tr.querySelector('.mdo-count-input')?.value) || 0;
        const note = tr.querySelector('.mdo-note-input')?.value || '';
        const sendEmail = !!tr.querySelector('.mdo-email-chk')?.checked;

        if (!subId) {
            showToast('danger', `Dòng #${i + 1}: Vui lòng chọn Nhà xe.`);
            hasError = true;
            return;
        }
        if (count < 1) {
            showToast('danger', `Dòng #${i + 1}: Số container phân bổ phải lớn hơn 0.`);
            hasError = true;
            return;
        }

        newAllocations.push({ subcontractor_id: Number(subId), allocated_containers: count, note, send_email: sendEmail });
    });

    if (hasError) return;

    const bookingId = mdoCurrentBooking.id;

    // Nhà xe đã được giao cont từ trước (giao theo từng cont): gửi email lệnh + link riêng cho các dòng được tích «Gửi email»
    const existingIds = cardAllocs.map(a => Number(a.subcontractor_id)).filter(Boolean);
    rows.forEach(tr => {
        if (tr.dataset.existing === '1' && tr.querySelector('.mdo-email-chk')?.checked) {
            const sid = Number(tr.querySelector('.mdo-sub-select')?.value);
            if (sid) existingIds.push(sid);
        }
    });
    let sendSummary = null;
    if (existingIds.length) {
        try {
            const res = await fetchWithAuth(`/api/bookings/${bookingId}/send-orders/`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ subcontractor_ids: existingIds }),
            });
            sendSummary = await res.json();
            showToast(res.ok && sendSummary.success ? 'success' : 'warning', sendSummary.message || 'Không gửi được lệnh.', 'Gửi Lệnh Cho Nhà Xe');
        } catch (e) {
            showToast('danger', 'Lỗi kết nối khi gửi email lệnh: ' + e.message);
        }
    }

    // Nếu không có dòng phân bổ mới cần tạo (ví dụ đã chia đủ từ trước)
    if (newAllocations.length === 0) {
        if (!existingIds.length) {
            showToast('info', 'Lệnh đã được lưu. Chưa tích «Gửi email» cho nhà xe nào nên chưa có email nào được gửi.', 'Chưa Gửi Email');
        }
        try {
            const allocRes = await fetchWithAuth(`/api/bookings/${bookingId}/vendor-allocations/`);
            if (allocRes.ok) {
                const allocJson = await allocRes.json();
                const allocData = allocJson.data || {};
                const existingAllocs = allocData.allocations || [];
                mdoCurrentAllocations = existingAllocs;
                mdoRenderPrintVendorMenu();
                if (existingAllocs.length > 0) {
                    const generatedLinks = existingAllocs.map(a => {
                        const link = a.vendor_link || `${window.location.origin}/vendor/${a.token || ''}/`;
                        const subName = escapeHtml(a.subcontractor || 'Nhà xe');
                        return `
                            <div class="p-3 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between gap-3 flex-wrap">
                                <div>
                                    <span class="font-bold text-teal-900">${subName}</span> 
                                    <span class="text-slate-500 font-sans text-xs">(${a.allocated_containers} cont):</span>
                                    <a href="${link}" target="_blank" class="text-teal-700 underline font-mono text-xs ml-1 hover:text-teal-900">${link}</a>
                                </div>
                                <div class="flex items-center gap-1.5">
                                    <a href="${link}" target="_blank" class="px-3 py-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white font-bold text-xs flex items-center gap-1.5 shadow-2xs transition-colors">
                                        <i class="ph-bold ph-arrow-square-out"></i> Mở Cổng Nhà Xe
                                    </a>
                                    <button type="button" onclick="mdoCopyVendorLink('${link}')" class="px-3 py-1.5 rounded-lg bg-white border border-slate-300 hover:bg-slate-100 text-slate-700 font-bold text-xs flex items-center gap-1.5 transition-colors cursor-pointer">
                                        <i class="ph-bold ph-copy"></i> Copy Link
                                    </button>
                                    <button type="button" onclick="printDispatchOrderSlip(mdoCurrentBooking?.id, ${a.subcontractor_id})" class="px-3 py-1.5 rounded-lg bg-white border border-slate-300 hover:bg-slate-100 text-slate-700 font-bold text-xs flex items-center gap-1.5 transition-colors cursor-pointer">
                                        <i class="ph-bold ph-printer text-teal-600"></i> In Phiếu
                                    </button>
                                </div>
                            </div>
                        `;
                    });
                    const resultBox = document.getElementById('mdo-result-box');
                    const linksList = document.getElementById('mdo-links-list');
                    if (resultBox && linksList) {
                        resultBox.classList.remove('hidden');
                        linksList.innerHTML = generatedLinks.join('');
                    }
                }
            }
        } catch (e) {
            console.warn(e);
        }
        if (typeof loadDispatchOrdersTab === 'function') loadDispatchOrdersTab();
        return;
    }

    const btns = [document.getElementById('mdo-btn-submit'), document.getElementById('mdo-btn-submit-top')];
    btns.forEach(b => { if (b) b.disabled = true; });

    try {
        const generatedLinks = [];
        let successCount = 0;

        for (const alloc of newAllocations) {
            const res = await fetchWithAuth(`/api/bookings/${bookingId}/vendor-allocations/`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(alloc)
            });
            const out = await res.json();
            if (res.ok && out.success) {
                successCount++;
                const link = out.link || (out.data && out.data.vendor_link) || `${window.location.origin}/vendor/token/`;
                const subName = escapeHtml(out.data?.subcontractor || 'Nhà xe');
                const emailMsg = out.email ? (out.email.sent ? ' <span class="text-emerald-600 text-xs">[Đã gửi email]</span>' : ` <span class="text-amber-600 text-xs">[Email: ${out.email.message}]</span>`) : '';
                generatedLinks.push(`
                    <div class="p-3 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between gap-3 flex-wrap">
                        <div>
                            <span class="font-bold text-teal-900">${subName}</span> 
                            <span class="text-slate-500 font-sans text-xs">(${alloc.allocated_containers} cont):</span>
                            <a href="${link}" target="_blank" class="text-teal-700 underline font-mono text-xs ml-1 hover:text-teal-900">${link}</a>
                            ${emailMsg}
                        </div>
                        <div class="flex items-center gap-1.5">
                            <a href="${link}" target="_blank" class="px-3 py-1.5 rounded-lg bg-teal-700 hover:bg-teal-800 text-white font-bold text-xs flex items-center gap-1.5 shadow-2xs transition-colors">
                                <i class="ph-bold ph-arrow-square-out"></i> Mở Cổng Nhà Xe
                            </a>
                            <button type="button" onclick="mdoCopyVendorLink('${link}')" class="px-3 py-1.5 rounded-lg bg-white border border-slate-300 hover:bg-slate-100 text-slate-700 font-bold text-xs flex items-center gap-1.5 transition-colors cursor-pointer">
                                <i class="ph-bold ph-copy"></i> Copy Link
                            </button>
                            <button type="button" onclick="printDispatchOrderSlip(mdoCurrentBooking?.id, ${alloc.subcontractor_id})" class="px-3 py-1.5 rounded-lg bg-white border border-slate-300 hover:bg-slate-100 text-slate-700 font-bold text-xs flex items-center gap-1.5 transition-colors cursor-pointer">
                                <i class="ph-bold ph-printer text-teal-600"></i> In Phiếu
                            </button>
                        </div>
                    </div>
                `);
            } else {
                showToast('danger', out.message || 'Lỗi khi chia cont.');
            }
        }

        if (successCount > 0) {
            showToast('success', `Đã phát lệnh điều động thành công cho ${successCount} nhà xe!`, 'Phát Lệnh Thành Công');
            const resultBox = document.getElementById('mdo-result-box');
            const linksList = document.getElementById('mdo-links-list');
            if (resultBox && linksList) {
                resultBox.classList.remove('hidden');
                linksList.innerHTML = generatedLinks.join('');
            }
            if (typeof loadTripsData === 'function') loadTripsData();
            if (typeof loadDispatchOrdersTab === 'function') loadDispatchOrdersTab();
            await onDispatchOrderBookingChanged(bookingId);
        }
    } catch (e) {
        showToast('danger', 'Lỗi kết nối khi phát lệnh: ' + e.message);
    } finally {
        btns.forEach(b => { if (b) b.disabled = false; });
    }
}



function mdoOpenExcelModal() {
    if (!mdoCurrentBooking || !mdoCurrentBooking.id) {
        showToast('warning', 'Vui lòng chọn Booking trước khi nạp file Excel phân bổ.');
        return;
    }
    const modal = document.getElementById('modal-mdo-excel');
    if (modal) modal.classList.remove('hidden');
}

function mdoCloseExcelModal() {
    const modal = document.getElementById('modal-mdo-excel');
    if (modal) modal.classList.add('hidden');
}

function mdoHandleExcelPicked(input) {
    if (input && input.files && input.files[0]) {
        const file = input.files[0];
        mdoCloseExcelModal();
        mdoUploadExcel(file);
    }
}

function mdoDownloadExcelTemplate() {
    if (!mdoCurrentBooking || !mdoCurrentBooking.id) {
        showToast('warning', 'Vui lòng chọn Booking trước khi kết xuất file Excel phân bổ.');
        return;
    }
    window.location.href = `/api/gss/bookings/${mdoCurrentBooking.id}/allocation-template/`;
    showToast('info', 'Đang tải file Excel phân bổ container...', 'Xuất Excel');
}

async function mdoUploadExcel(file) {
    if (!file) return;
    if (!mdoCurrentBooking || !mdoCurrentBooking.id) {
        showToast('warning', 'Vui lòng chọn Booking trước khi nhập file Excel phân bổ.');
        return;
    }
    showToast('info', `Đang đọc và kiểm tra file Excel: ${file.name}...`, 'Nhập Excel');
    const fd = new FormData();
    fd.append('file', file);
    try {
        const res = await fetchWithAuth(`/api/gss/bookings/${mdoCurrentBooking.id}/allocation-import/`, {
            method: 'POST',
            body: fd
        });
        const json = await res.json();
        if (!res.ok) throw new Error(json.message || 'Lỗi kiểm tra file Excel');
        const preview = json.data;
        if (preview.errors > 0) {
            showToast('danger', `File Excel có ${preview.errors} dòng lỗi. Vui lòng kiểm tra lại file.`, 'Lỗi File Excel');
            return;
        }
        if (!preview.token || !preview.changes) {
            showToast('info', 'File Excel không có thay đổi phân bổ nào mới.', 'Không Có Thay Đổi');
            return;
        }
        const commitRes = await fetchWithAuth(`/api/gss/bookings/${mdoCurrentBooking.id}/allocation-import/commit/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: preview.token, reason: 'Nhập Excel phân bổ từ màn hình Lệnh điều động' })
        });
        const commitJson = await commitRes.json();
        if (!commitRes.ok) throw new Error(commitJson.message || 'Lỗi ghi nhận phân bổ');
        showToast('success', commitJson.message || `Đã cập nhật phân bổ thành công ${preview.changes} container!`, 'Nhập Excel Thành Công');
        onDispatchOrderBookingChanged(mdoCurrentBooking.id);
    } catch (e) {
        showToast('danger', e.message || 'Lỗi xử lý file Excel', 'Lỗi Nhập Excel');
    } finally {
        const inp = document.getElementById('mdo-excel-input');
        if (inp) inp.value = '';
    }
}



window.openDispatchOrderModal = openDispatchOrderModal;

window.closeDispatchOrderModal = closeDispatchOrderModal;

window.onDispatchOrderBookingChanged = onDispatchOrderBookingChanged;

window.mdoAddAllocationRow = mdoAddAllocationRow;

window.mdoRecalcAllocations = mdoRecalcAllocations;

window.submitDispatchOrderAllocation = submitDispatchOrderAllocation;

window.mdoDownloadExcelTemplate = mdoDownloadExcelTemplate;

window.mdoUploadExcel = mdoUploadExcel;





// -------------------------------------------------------------

// Quản lý Tabs & Danh Sách Lệnh Điều Động Theo B/L (GSS TMS)

// -------------------------------------------------------------

var currentDispatchTab = 'orders';
var currentOrderGroup = 'ALL'; // Mặc định hiển thị tất cả lệnh để dễ quản lý, có các nhóm Chưa phân bổ / Phân bổ xong / Hoàn thành
var allDispatchBookings = [];
var loadedVcContainers = [];
var vcSearchTimeout = null;

// 5 tab: orders | allocations | journey | vendor-admin | documents (khóa cũ 'vendor-containers' và 'trips' quy về journey)
const DISPATCH_TAB_ICONS = {
    'orders': 'ph-newspaper', 'allocations': 'ph-stack', 'journey': 'ph-navigation-arrow', 'vendor-admin': 'ph-identification-badge', 'documents': 'ph-folders'
};
const DISPATCH_TAB_VIEWS = [
    'dispatch-orders-view', 'dispatch-allocations-view', 'dispatch-vendor-containers-view',
    'dispatch-journey-board-view', 'dispatch-trips-view', 'dispatch-vendor-admin-view', 'dispatch-documents-view'
];

function switchDispatchViewTab(tab) {
    if (tab === 'vendor-containers' || tab === 'trips') tab = 'journey';
    if (!DISPATCH_TAB_ICONS[tab]) tab = 'orders';
    currentDispatchTab = tab;

    const activeCls = 'flex-1 md:flex-initial h-10 px-4 rounded-xl text-xs md:text-sm font-bold font-heading flex items-center justify-center space-x-2 transition-all cursor-pointer border-2 border-indigo-600 bg-indigo-50/70 text-indigo-900 shadow-2xs box-border';
    const inactiveCls = 'flex-1 md:flex-initial h-10 px-4 rounded-xl text-xs md:text-sm font-bold font-heading flex items-center justify-center space-x-2 transition-all cursor-pointer border-2 border-transparent bg-transparent text-slate-600 hover:text-slate-900 hover:bg-slate-100 hover:border-slate-200 box-border';

    Object.keys(DISPATCH_TAB_ICONS).forEach(key => {
        const btn = document.getElementById('btn-dispatch-tab-' + key);
        if (!btn) return;
        const on = key === tab;
        btn.className = on ? activeCls : inactiveCls;
        const ic = btn.querySelector('i');
        if (ic) ic.className = 'ph-bold ' + DISPATCH_TAB_ICONS[key] + ' text-base ' + (on ? 'text-indigo-600' : 'text-slate-500');
    });

    DISPATCH_TAB_VIEWS.forEach(id => {
        const el = document.getElementById(id);
        if (el) { el.classList.add('hidden'); el.classList.remove('flex'); }
    });
    const modebar = document.getElementById('dispatch-journey-modebar');
    if (modebar) { modebar.classList.toggle('hidden', tab !== 'journey'); modebar.classList.toggle('flex', tab === 'journey'); }

    const show = id => { const el = document.getElementById(id); if (el) { el.classList.remove('hidden'); el.classList.add('flex'); } };
    if (tab === 'orders') {
        show('dispatch-orders-view');
        loadDispatchOrdersTab();
    } else if (tab === 'allocations') {
        show('dispatch-allocations-view');
        if (typeof loadAllocationsTab === 'function') loadAllocationsTab();
    } else if (tab === 'journey') {
        if (typeof setJourneyMode === 'function') setJourneyMode(window.currentJourneyMode || 'table');
    } else if (tab === 'documents') {
        show('dispatch-documents-view');
        if (typeof loadDispatchDocumentsTab === 'function') loadDispatchDocumentsTab();
    } else {
        show('dispatch-vendor-admin-view');
        if (typeof loadVendorAdminTab === 'function') loadVendorAdminTab();
    }
}

// =========================================================================
// CHẾ ĐỘ TOÀN MÀN HÌNH (FULLSCREEN) CHO PHÂN HỆ ĐIỀU VẬN (GSS TMS)
// =========================================================================
let isDispatchFullscreen = false;
window.isDispatchFullscreen = false;

function toggleDispatchFullscreen(force) {
    const dispatchView = document.getElementById('view-dieu-van');
    const btnIcon = document.getElementById('btn-fullscreen-dispatch-icon');
    const btnText = document.getElementById('btn-fullscreen-dispatch-text');
    if (!dispatchView) return;

    if (typeof force === 'boolean') {
        isDispatchFullscreen = force;
    } else {
        isDispatchFullscreen = !isDispatchFullscreen;
    }
    window.isDispatchFullscreen = isDispatchFullscreen;

    if (isDispatchFullscreen) {
        dispatchView.classList.add('gss-fullscreen-mode');
        document.body.classList.add('overflow-hidden');
        if (btnIcon) btnIcon.className = 'ph-bold ph-corners-in text-sm text-indigo-700';
        if (btnText) btnText.innerText = 'Thu Gọn (Esc)';

        // Kích hoạt Native Fullscreen API nếu có
        try {
            if (!document.fullscreenElement && !document.webkitFullscreenElement) {
                if (dispatchView.requestFullscreen) {
                    dispatchView.requestFullscreen().catch(() => {});
                } else if (dispatchView.webkitRequestFullscreen) {
                    dispatchView.webkitRequestFullscreen();
                }
            }
        } catch (e) {
            console.warn('Dispatch native fullscreen error:', e);
        }
        if (typeof showToast === 'function') {
            showToast('info', 'Đã mở rộng Điều Vận toàn màn hình. Nhấn phím Esc hoặc nút Thu Gọn để trở lại.');
        }
    } else {
        dispatchView.classList.remove('gss-fullscreen-mode');
        document.body.classList.remove('overflow-hidden');
        if (btnIcon) btnIcon.className = 'ph-bold ph-corners-out text-sm text-indigo-600';
        if (btnText) btnText.innerText = 'Toàn Màn Hình';

        // Thoát native fullscreen nếu đang bật
        try {
            if (document.fullscreenElement || document.webkitFullscreenElement) {
                if (document.exitFullscreen) {
                    document.exitFullscreen().catch(() => {});
                } else if (document.webkitExitFullscreen) {
                    document.webkitExitFullscreen();
                }
            }
        } catch (e) {
            console.warn('Dispatch exit native fullscreen error:', e);
        }
    }
}
window.toggleDispatchFullscreen = toggleDispatchFullscreen;

function onDispatchFullscreenChange() {
    const isNativeFs = !!(document.fullscreenElement || document.webkitFullscreenElement);
    if (!isNativeFs && isDispatchFullscreen) {
        toggleDispatchFullscreen(false);
    }
}
document.addEventListener('fullscreenchange', onDispatchFullscreenChange);
document.addEventListener('webkitfullscreenchange', onDispatchFullscreenChange);

document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape' && isDispatchFullscreen) {
        toggleDispatchFullscreen(false);
    }
});

function isOrderFullyAllocated(b) {
    const total = Number(b.total_containers) || 1;
    const alloc = Number(b.allocated_containers) || 0;
    const disp = Number(b.dispatched_containers) || 0;
    return Boolean(b.is_fully_dispatched || alloc >= total || disp >= total);
}
window.isOrderFullyAllocated = isOrderFullyAllocated;

function isOrderCompleted(b) {
    const total = Number(b.total_containers) || 1;
    const tripsDone = Number(b.trips_completed) || 0;
    // Hoàn thành = các chuyến đã hạ rỗng (máy chủ tính `is_completed`). Không dùng b.status === 'COMPLETED': đó chỉ là "đã điều đủ xe".
    return Boolean(b.is_completed || (tripsDone > 0 && tripsDone >= total));
}
window.isOrderCompleted = isOrderCompleted;

function filterOrderGroup(group) {
    currentOrderGroup = group || 'ALL';
    const btnAll = document.getElementById('filter-order-mode-all');
    const btnPending = document.getElementById('filter-order-mode-pending');
    const btnDispatched = document.getElementById('filter-order-mode-dispatched');
    const btnCompleted = document.getElementById('filter-order-mode-completed');

    const activePill = 'px-3 py-1.5 rounded-lg bg-white text-teal-900 shadow-2xs font-bold transition-all cursor-pointer flex items-center gap-1.5 text-xs';
    const inactivePill = 'px-3 py-1.5 rounded-lg text-slate-600 hover:text-slate-900 font-semibold transition-all cursor-pointer flex items-center gap-1.5 text-xs';

    if (btnAll) btnAll.className = (group === 'ALL') ? activePill : inactivePill;
    if (btnPending) btnPending.className = (group === 'PENDING') ? activePill : inactivePill;
    if (btnDispatched) btnDispatched.className = (group === 'DISPATCHED') ? activePill : inactivePill;
    if (btnCompleted) btnCompleted.className = (group === 'COMPLETED') ? activePill : inactivePill;

    renderDispatchOrdersTable();
}
window.filterOrderGroup = filterOrderGroup;

let dispatchOrdersSearchQuery = '';
function onDispatchOrdersSearch(val) {
    dispatchOrdersSearchQuery = val || '';
    renderDispatchOrdersTable();
}
window.onDispatchOrdersSearch = onDispatchOrdersSearch;

var dispatchOrdersSortColumn = 'id';
var dispatchOrdersSortDirection = 'desc';
var dispatchOrdersColFilters = {
    code: '',
    customer: '',
    route: '',
    cont: '',
    vendor: '',
    dem: '',
    det: '',
    status: ''
};

function sortDispatchOrders(colKey) {
    if (dispatchOrdersSortColumn === colKey) {
        dispatchOrdersSortDirection = (dispatchOrdersSortDirection === 'asc') ? 'desc' : 'asc';
    } else {
        dispatchOrdersSortColumn = colKey;
        dispatchOrdersSortDirection = (['id', 'total_containers', 'allocated_containers', 'free_time_demurrage', 'free_time_detention'].includes(colKey)) ? 'desc' : 'asc';
    }
    updateDispatchOrdersSortIcons();
    renderDispatchOrdersTable();
}
window.sortDispatchOrders = sortDispatchOrders;

function updateDispatchOrdersSortIcons() {
    const cols = ['id', 'booking_code', 'customer_name', 'route', 'total_containers', 'allocated_containers', 'free_time_demurrage', 'free_time_detention', 'status'];
    cols.forEach(col => {
        const iconEl = document.getElementById('sort-icon-orders-' + col);
        if (!iconEl) return;
        if (dispatchOrdersSortColumn === col) {
            iconEl.className = 'ph-bold ' + (dispatchOrdersSortDirection === 'asc' ? 'ph-caret-up text-teal-700' : 'ph-caret-down text-teal-700') + ' text-xs ml-1 inline-block';
        } else {
            iconEl.className = 'ph-bold ph-caret-up-down text-slate-400 text-xs ml-1 inline-block opacity-60';
        }
    });
}
window.updateDispatchOrdersSortIcons = updateDispatchOrdersSortIcons;

function onDispatchOrdersColumnFilter() {
    dispatchOrdersColFilters = {
        code: (document.getElementById('filter-col-code')?.value || '').toLowerCase().trim(),
        bl: (document.getElementById('filter-col-bl')?.value || '').toLowerCase().trim(),
        customer_short: (document.getElementById('filter-col-customer-short')?.value || '').toLowerCase().trim(),
        customer: (document.getElementById('filter-col-customer')?.value || '').toLowerCase().trim(),
        route: (document.getElementById('filter-col-route')?.value || '').toLowerCase().trim(),
        cont: (document.getElementById('filter-col-cont')?.value || '').toLowerCase().trim(),
        vendor: (document.getElementById('filter-col-vendor')?.value || '').toLowerCase().trim(),
        dem: (document.getElementById('filter-col-dem')?.value || '').toLowerCase().trim(),
        det: (document.getElementById('filter-col-det')?.value || '').toLowerCase().trim(),
        status: (document.getElementById('filter-col-status')?.value || '').trim()
    };
    renderDispatchOrdersTable();
}
window.onDispatchOrdersColumnFilter = onDispatchOrdersColumnFilter;

function clearDispatchOrdersFilters() {
    ['filter-col-code', 'filter-col-bl', 'filter-col-customer-short', 'filter-col-customer', 'filter-col-route', 'filter-col-cont', 'filter-col-vendor', 'filter-col-dem', 'filter-col-det'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.value = '';
    });
    const stEl = document.getElementById('filter-col-status');
    if (stEl) stEl.value = '';
    const searchEl = document.getElementById('dispatch-orders-search');
    if (searchEl) searchEl.value = '';
    dispatchOrdersSearchQuery = '';
    dispatchOrdersColFilters = { code: '', bl: '', customer_short: '', customer: '', route: '', cont: '', vendor: '', dem: '', det: '', status: '' };
    renderDispatchOrdersTable();
}
window.clearDispatchOrdersFilters = clearDispatchOrdersFilters;

function renderDispatchOrdersTable() {
    const tbody = document.getElementById('dispatch-orders-tbody');
    if (!tbody) return;

    let filtered = allDispatchBookings || [];

    // 1. Phân nhóm cấp cao (Tất cả, Chưa phân bổ xong, Phân bổ xong, Đã hoàn thành)
    if (currentOrderGroup === 'PENDING') {
        filtered = filtered.filter(b => !isOrderFullyAllocated(b) && !isOrderCompleted(b));
    } else if (currentOrderGroup === 'DISPATCHED') {
        filtered = filtered.filter(b => isOrderFullyAllocated(b) && !isOrderCompleted(b));
    } else if (currentOrderGroup === 'COMPLETED') {
        filtered = filtered.filter(b => isOrderCompleted(b));
    }

    // 2. Tìm kiếm chung (Global Search)
    if (dispatchOrdersSearchQuery) {
        const q = dispatchOrdersSearchQuery.toLowerCase().trim();
        filtered = filtered.filter(b => {
            const code = (b.booking_code || '').toLowerCase();
            const bl = (b.booking_number || '').toLowerCase();
            const cust = (b.customer_name || b.customer || '').toLowerCase();
            const route = `${b.pickup_location || ''} ${b.delivery_location || ''} ${b.dropoff_location || ''}`.toLowerCase();
            const conts = (b.container_list || '').toLowerCase();
            const vendor = (b.vendor_summary || '').toLowerCase();
            const commodity = (b.commodity || '').toLowerCase();
            return code.includes(q) || bl.includes(q) || cust.includes(q) || route.includes(q) || conts.includes(q) || vendor.includes(q) || commodity.includes(q);
        });
    }

    // 3. Lọc theo từng cột (Column Filters)
    if (dispatchOrdersColFilters.code) {
        filtered = filtered.filter(b => (b.booking_code || '').toLowerCase().includes(dispatchOrdersColFilters.code));
    }
    if (dispatchOrdersColFilters.bl) {
        filtered = filtered.filter(b => (b.booking_number || '').toLowerCase().includes(dispatchOrdersColFilters.bl));
    }
    if (dispatchOrdersColFilters.customer_short) {
        filtered = filtered.filter(b => (b.customer_short_name || b.customer_short || b.customer_name || '').toLowerCase().includes(dispatchOrdersColFilters.customer_short));
    }
    if (dispatchOrdersColFilters.customer) {
        filtered = filtered.filter(b => (b.customer_name || b.customer || '').toLowerCase().includes(dispatchOrdersColFilters.customer));
    }
    if (dispatchOrdersColFilters.route) {
        filtered = filtered.filter(b => `${b.pickup_location || ''} ${b.delivery_location || ''} ${b.dropoff_location || ''}`.toLowerCase().includes(dispatchOrdersColFilters.route));
    }
    if (dispatchOrdersColFilters.cont) {
        filtered = filtered.filter(b => String(b.total_containers || '').includes(dispatchOrdersColFilters.cont) || (b.container_size || '').toLowerCase().includes(dispatchOrdersColFilters.cont));
    }
    if (dispatchOrdersColFilters.vendor) {
        filtered = filtered.filter(b => (b.vendor_summary || '').toLowerCase().includes(dispatchOrdersColFilters.vendor));
    }
    if (dispatchOrdersColFilters.dem) {
        filtered = filtered.filter(b => String(b.free_time_demurrage || '').includes(dispatchOrdersColFilters.dem));
    }
    if (dispatchOrdersColFilters.det) {
        filtered = filtered.filter(b => String(b.free_time_detention || '').includes(dispatchOrdersColFilters.det));
    }
    if (dispatchOrdersColFilters.status) {
        const stFilter = dispatchOrdersColFilters.status;
        filtered = filtered.filter(b => {
            const alloc = Number(b.allocated_containers || 0);
            const fullyAlloc = isOrderFullyAllocated(b);
            const comp = isOrderCompleted(b);
            if (stFilter === 'PENDING') return !fullyAlloc && !comp && alloc === 0;
            if (stFilter === 'PARTIAL') return !fullyAlloc && !comp && alloc > 0;
            if (stFilter === 'DISPATCHED') return fullyAlloc && !comp;
            if (stFilter === 'COMPLETED') return comp;
            return true;
        });
    }

    // 4. Sắp xếp (Sorting)
    // Booking Gấp luôn lên đầu (sắp xếp ổn định: giữ nguyên thứ tự trong từng nhóm)
    const rushFirst = () => {
        if (typeof isRushBooking !== 'function') return;
        filtered = filtered.map((b, i) => [b, i]).sort((x, y) => ((isRushBooking(y[0]) ? 1 : 0) - (isRushBooking(x[0]) ? 1 : 0)) || (x[1] - y[1])).map(p => p[0]);
    };
    if (dispatchOrdersSortColumn) {
        const dir = (dispatchOrdersSortDirection === 'asc') ? 1 : -1;
        filtered.sort((a, b) => {
            let va = a[dispatchOrdersSortColumn];
            let vb = b[dispatchOrdersSortColumn];
            if (dispatchOrdersSortColumn === 'route') {
                va = `${a.pickup_location || ''} ${a.delivery_location || ''}`;
                vb = `${b.pickup_location || ''} ${b.delivery_location || ''}`;
            } else if (dispatchOrdersSortColumn === 'customer_short_name') {
                va = a.customer_short_name || a.customer_short || a.customer_name || '';
                vb = b.customer_short_name || b.customer_short || b.customer_name || '';
            } else if (dispatchOrdersSortColumn === 'allocated_containers' || dispatchOrdersSortColumn === 'total_containers' || dispatchOrdersSortColumn === 'free_time_demurrage' || dispatchOrdersSortColumn === 'free_time_detention' || dispatchOrdersSortColumn === 'id') {
                return ((Number(va) || 0) - (Number(vb) || 0)) * dir;
            }
            va = (va || '').toString().toLowerCase();
            vb = (vb || '').toString().toLowerCase();
            return va.localeCompare(vb, 'vi') * dir;
        });
    }

    if (!dispatchOrdersSortColumn || dispatchOrdersSortColumn === 'id' || dispatchOrdersSortColumn === 'loading_date') rushFirst();

    // Cập nhật số lượng hiển thị trên cột filter
    const elFilteredCount = document.getElementById('dispatch-orders-filtered-count');
    if (elFilteredCount) {
        elFilteredCount.innerText = `${filtered.length}/${allDispatchBookings.length} lệnh`;
    }

    if (filtered.length === 0) {
        let msg = 'Không có lệnh điều độ nào phù hợp với bộ lọc hiện tại.';
        if (currentOrderGroup === 'PENDING') {
            msg = 'Tuyệt vời! Hiện không còn lệnh nào chưa phân bổ hoặc phân bổ chưa hết.';
        } else if (currentOrderGroup === 'DISPATCHED') {
            msg = 'Chưa có lệnh nào đã phân bổ xong 100% cont.';
        } else if (currentOrderGroup === 'COMPLETED') {
            msg = 'Chưa có lệnh nào đã hoàn thành vận chuyển.';
        }
        tbody.innerHTML = `
            <tr>
                <td colspan="11" class="p-8 text-center text-slate-400 font-medium">
                    <div class="flex flex-col items-center justify-center space-y-2">
                        <i class="ph-bold ph-tray text-3xl text-slate-300"></i>
                        <span>${msg}</span>
                        <div class="flex items-center gap-2 mt-2">
                            <button type="button" onclick="clearDispatchOrdersFilters()" class="text-xs font-bold text-teal-700 hover:text-teal-900 underline cursor-pointer">
                                Xóa bộ lọc cột
                            </button>
                            <span class="text-slate-300">·</span>
                            <button type="button" onclick="filterOrderGroup('ALL')" class="text-xs font-bold text-indigo-700 hover:text-indigo-900 underline cursor-pointer">
                                Xem tất cả lệnh (${allDispatchBookings.length})
                            </button>
                        </div>
                    </div>
                </td>
            </tr>`;
        return;
    }

    let html = '';
    filtered.forEach((b, idx) => {
        const rawCode = b.booking_code || `BK#${b.id}`;
        const total = Number(b.total_containers) || 1;
        const allocated = Number(b.allocated_containers) || 0;
        const dispatched = Number(b.dispatched_containers) || 0;
        const remaining = Math.max(0, total - allocated);
        const isDispatched = isOrderFullyAllocated(b);
        const isCompleted = isOrderCompleted(b);

        // Chuẩn hóa mã Phiếu Điều độ: DD.[Số Booking] (VD: DD.BK.2611.001)
        const codeDisplay = rawCode.startsWith("DD.") ? rawCode : (rawCode.startsWith("BK.") ? `DD.${rawCode}` : `DD.BK.${rawCode}`);

        // Màu mã Phiếu Điều Độ (trung tính, không chói): Đã phân bổ xong (Xanh), Đang phân bổ (Vàng), Chưa phân bổ (Đỏ)
        let codeColor = 'text-rose-600'; // Chưa phân bổ (đỏ trung tính)
        if (isCompleted || isDispatched) {
            codeColor = 'text-emerald-700'; // Đã phân bổ xong (xanh trung tính)
        } else if (allocated > 0) {
            codeColor = 'text-amber-600'; // Đang phân bổ (vàng trung tính)
        }

        const blDisplay = b.booking_number ? `<span class="font-mono font-bold text-slate-800 text-xs">${escapeHtml(b.booking_number)}</span>` : '<span class="text-slate-400 italic">--</span>';
        const shortCust = escapeHtml(b.customer_short_name || b.customer_short || b.customer_name || '--');
        const cust = escapeHtml(b.customer_name || b.customer || 'Khách hàng');
        const route = `<div class="whitespace-nowrap font-medium text-slate-800 text-xs flex items-center gap-1.5" title="${escapeHtml(b.pickup_location || '')} -> ${escapeHtml(b.delivery_location || '')} -> ${escapeHtml(b.dropoff_location || '')}"><span class="text-teal-700 font-bold" title="1. Lấy cont">${escapeHtml(b.pickup_location || 'Cảng/Depot')}</span> <span class="text-slate-400 font-bold">&rarr;</span> <span class="text-blue-900 font-bold" title="2. Kho đóng/trả">${escapeHtml(b.delivery_location || 'Kho khách')}</span> <span class="text-slate-400 font-bold">&rarr;</span> <span class="text-amber-800 font-bold" title="3. Hạ rỗng">${escapeHtml(b.dropoff_location || 'Depot')}</span></div>`;
        const conts = `<strong class="text-teal-700 font-bold">${total}</strong> <span class="text-slate-500 text-[11px]">Cont (${escapeHtml(b.container_size || '40HC')})</span>`;

        let allocProgress = '';
        if (isCompleted) {
            allocProgress = `<span class="text-sky-700 font-bold flex items-center gap-1"><i class="ph-bold ph-seal-check"></i> Đã hoàn tất (${total}/${total} cont)</span>`;
        } else if (isDispatched) {
            const running = Number(b.trips_running) || 0;
            allocProgress = `<span class="text-emerald-700 font-bold flex items-center gap-1"><i class="ph-bold ph-check-circle"></i> Đã chia đủ ${allocated}/${total} cont${running > 0 ? ` · ${running} đang chạy` : ''}</span>`;
        } else if (allocated > 0) {
            allocProgress = `<span class="text-amber-700 font-bold flex items-center gap-1"><i class="ph-bold ph-arrows-split"></i> Đã chia ${allocated}/${total} (Còn ${remaining})</span>`;
        } else {
            allocProgress = `<span class="text-rose-700 font-bold flex items-center gap-1"><i class="ph-bold ph-clock"></i> Chưa phân bổ (${total} cont)</span>`;
        }

        const vendorDisplay = b.vendor_summary 
            ? `<div class="font-bold text-slate-800 text-xs truncate max-w-[220px]" title="${escapeHtml(b.vendor_summary)}">${escapeHtml(b.vendor_summary)}</div><div class="text-[11px] mt-0.5">${allocProgress}</div>`
            : `<div class="text-xs">${allocProgress}</div>`;

        let statusBadgeHtml = '';
        if (isCompleted) {
            statusBadgeHtml = `<span class="inline-flex items-center gap-1 text-xs font-bold text-sky-700 bg-sky-50 px-2 py-0.5 rounded-md border border-sky-200"><i class="ph-bold ph-seal-check"></i> Đã hoàn thành</span>`;
        } else if (isDispatched) {
            statusBadgeHtml = `<span class="inline-flex items-center gap-1 text-xs font-bold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded-md border border-emerald-200"><i class="ph-bold ph-check-circle"></i> Đã phân bổ đủ</span>`;
        } else if (allocated > 0) {
            statusBadgeHtml = `<span class="inline-flex items-center gap-1 text-xs font-bold text-amber-700 bg-amber-50 px-2 py-0.5 rounded-md border border-amber-200"><i class="ph-bold ph-arrows-split"></i> Đang phân bổ</span>`;
        } else {
            statusBadgeHtml = `<span class="inline-flex items-center gap-1 text-xs font-bold text-rose-700 bg-rose-50 px-2 py-0.5 rounded-md border border-rose-200"><i class="ph-bold ph-clock"></i> Chờ phân bổ</span>`;
        }

        const isRush = typeof isRushBooking === 'function' && isRushBooking(b);
        html += `
        <tr class="${isRush ? 'bg-rose-50 hover:bg-rose-100/80' : 'hover:bg-teal-50/40'} transition-colors">
            <td data-col-key="stt" class="p-2.5 text-center text-slate-400 font-mono text-[11px]">${idx + 1}</td>
            <td data-col-key="dispatch_code" class="p-2.5">
                <strong class="${codeColor} font-bold font-mono text-xs">${codeDisplay}</strong>
            </td>
            <td data-col-key="bl_number" class="p-2.5">${blDisplay}</td>
            <td data-col-key="customer_short" class="p-2.5 font-bold font-heading text-teal-900" title="${escapeHtml(b.customer_name || '')}">${shortCust}</td>
            <td data-col-key="customer" class="p-2.5 text-slate-700 font-medium" title="${escapeHtml(b.customer_name || '')}">${cust}</td>
            <td data-col-key="route" class="p-2.5 min-w-[440px] whitespace-nowrap">${route}</td>
            <td data-col-key="conts" class="p-2.5 text-center">${conts}</td>
            <td data-col-key="vendor" class="p-2.5">${vendorDisplay}</td>
            <td data-col-key="dem" class="p-2.5 text-center font-mono text-[11px] font-bold text-amber-700">${b.free_time_demurrage || 7}</td>
            <td data-col-key="det" class="p-2.5 text-center font-mono text-[11px] font-bold text-sky-700">${b.free_time_detention || 7}</td>
            <td data-col-key="status" class="p-2.5 text-center">
                ${statusBadgeHtml}
            </td>
            <td data-col-key="loading_date" class="p-2.5 whitespace-nowrap" style="display:none">
                ${typeof renderTableDateTimeCell === 'function' ? renderTableDateTimeCell(b.loading_date_display || '-', b.loading_time, isRush) : escapeHtml(b.loading_date_display || '-')}
            </td>
            <td data-col-key="etd" class="p-2.5 whitespace-nowrap" style="display:none">
                ${typeof renderTableDateTimeCell === 'function' ? renderTableDateTimeCell(b.etd ? formatDateVN(b.etd) : '-') : escapeHtml(b.etd || '-')}
            </td>
            <td data-col-key="eta" class="p-2.5 whitespace-nowrap" style="display:none">
                ${typeof renderTableDateTimeCell === 'function' ? renderTableDateTimeCell(b.eta ? formatDateVN(b.eta) : '-') : escapeHtml(b.eta || '-')}
            </td>
            <td data-col-key="customs_declaration_number" class="p-2.5 text-xs font-mono font-bold text-indigo-800 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.customs_declaration_number || '-')}
            </td>
            <td data-col-key="cargo_value" class="p-2.5 text-right font-bold text-slate-900 text-sm tabular-nums whitespace-nowrap" style="display:none">
                ${b.cargo_value ? `${new Intl.NumberFormat('vi-VN').format(Number(b.cargo_value))}` : '-'}
            </td>
            <td data-col-key="invoice_no" class="p-2.5 text-xs font-mono font-semibold text-slate-700 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.invoice_no || '-')}
            </td>
            <td data-col-key="mbl_number" class="p-2.5 text-xs font-mono font-semibold text-slate-800 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.mbl_number || '-')}
            </td>
            <td data-col-key="hbl_number" class="p-2.5 text-xs font-mono font-semibold text-slate-800 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.hbl_number || '-')}
            </td>
            <td data-col-key="supplier_name" class="p-2.5 text-xs font-semibold text-slate-800 truncate max-w-[180px]" style="display:none" title="${escapeHtml(b.supplier_name || '-')}">
                ${escapeHtml(b.supplier_name || '-')}
            </td>
            <td data-col-key="port_of_loading" class="p-2.5 text-xs font-semibold text-teal-800 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.port_of_loading || '-')}
            </td>
            <td data-col-key="port_of_discharge" class="p-2.5 text-xs font-semibold text-blue-800 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.port_of_discharge || '-')}
            </td>
            <td data-col-key="shipping_line" class="p-2.5 text-xs font-bold text-blue-700 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.shipping_line || '-')}
            </td>
            <td data-col-key="vessel_voyage" class="p-2.5 text-xs font-mono text-slate-700 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.vessel_voyage || '-')}
            </td>
            <td data-col-key="commodity" class="p-2.5 text-xs text-slate-700 truncate max-w-[180px]" style="display:none" title="${escapeHtml(b.commodity || '-')}">
                ${escapeHtml(b.commodity || '-')}
            </td>
            <td data-col-key="hs_code" class="p-2.5 text-xs font-mono text-slate-700 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.hs_code || '-')}
            </td>
            <td data-col-key="closing_time" class="p-2.5 text-xs font-mono text-rose-700 font-bold whitespace-nowrap" style="display:none">
                ${escapeHtml(b.closing_time || '-')}
            </td>
            <td data-col-key="si_cutoff" class="p-2.5 text-xs font-mono text-rose-600 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.si_cutoff || '-')}
            </td>
            <td data-col-key="vgm_cutoff" class="p-2.5 text-xs font-mono text-rose-600 whitespace-nowrap" style="display:none">
                ${escapeHtml(b.vgm_cutoff || '-')}
            </td>
            <td data-col-key="notes" class="p-2.5 text-xs text-slate-600 truncate max-w-[200px]" style="display:none" title="${escapeHtml(b.notes || '-')}">
                ${escapeHtml(b.notes || '-')}
            </td>
            <td data-col-key="created_at" class="p-2.5 whitespace-nowrap" style="display:none">
                ${typeof renderTableDateTimeCell === 'function' ? renderTableDateTimeCell(b.created_at || '-') : escapeHtml(b.created_at || '-')}
            </td>
            <td data-col-key="actions" class="p-2.5 text-center">
                <div class="inline-flex items-center gap-1.5 justify-center">
                    <button type="button" onclick="openDispatchOrderPage(${b.id})" 
                        class="px-2.5 py-1 bg-transparent hover:bg-teal-600 text-teal-700 hover:text-white border border-teal-600 rounded-lg text-xs font-bold transition-all inline-flex items-center gap-1 cursor-pointer"
                        title="Xem chi tiết, lập lệnh & điều phối container cho nhà xe">
                        <i class="ph-bold ph-eye"></i>
                        <span>Xem</span>
                    </button>
                    <button type="button" onclick="printDispatchOrderSlip(${b.id})" 
                        class="px-2.5 py-1 bg-transparent hover:bg-slate-700 text-slate-700 hover:text-white border border-slate-600 rounded-lg text-xs font-bold transition-all inline-flex items-center gap-1 cursor-pointer"
                        title="In Phiếu Lệnh Điều Vận">
                        <i class="ph-bold ph-printer"></i>
                        <span>In</span>
                    </button>
                </div>
            </td>
        </tr>`;
    });

    tbody.innerHTML = html;

    if (window.BimTableColumnManager) {
        window.BimTableColumnManager.apply('dispatch-orders-table');
    }
}

async function loadDispatchOrdersTab() {
    const tbody = document.getElementById('dispatch-orders-tbody');
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="10" class="p-6 text-center text-slate-400">Đang tải danh sách Lệnh Điều Động...</td></tr>';

    try {
        const res = await fetchWithAuth('/api/bookings/active/?include_completed=1');
        if (!res.ok) throw new Error('Không thể tải danh sách Lệnh Điều Động');
        const data = await res.json();
        allDispatchBookings = data.data || data.results || data || [];

        // Thống kê phân nhóm
        const totalCount = allDispatchBookings.length;
        const pendingCount = allDispatchBookings.filter(b => !isOrderFullyAllocated(b) && !isOrderCompleted(b)).length;
        const dispatchedCount = allDispatchBookings.filter(b => isOrderFullyAllocated(b) && !isOrderCompleted(b)).length;
        const completedCount = allDispatchBookings.filter(b => isOrderCompleted(b)).length;

        const elAll = document.getElementById('count-orders-all');
        const elPending = document.getElementById('count-orders-pending');
        const elDispatched = document.getElementById('count-orders-dispatched');
        const elCompleted = document.getElementById('count-orders-completed');
        const elTabBadge = document.getElementById('tab-orders-badge');

        if (elAll) elAll.innerText = totalCount;
        if (elPending) elPending.innerText = pendingCount;
        if (elDispatched) elDispatched.innerText = dispatchedCount;
        if (elCompleted) elCompleted.innerText = completedCount;
        if (elTabBadge) elTabBadge.innerText = totalCount;

        updateDispatchOrdersSortIcons();
        renderDispatchOrdersTable();
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="10" class="p-6 text-center text-rose-500 font-bold">Lỗi khi tải Lệnh Điều Động: ${e.message}</td></tr>`;
    }
}

// -------------------------------------------------------------
// TAB 2: VENDOR PHÂN BỔ & GÁN XE (THEO TỪNG CONTAINER)
// -------------------------------------------------------------
async function loadVendorContainersTab() {
    const tbody = document.getElementById('dispatch-vendor-containers-tbody');
    if (!tbody) return;
    tbody.innerHTML = '<tr><td colspan="10" class="p-6 text-center text-slate-400">Đang tải danh sách Container & Tiến độ Vendor...</td></tr>';

    const vendorSel = document.getElementById('filter-vc-vendor');
    const statusSel = document.getElementById('filter-vc-status');
    const searchInp = document.getElementById('filter-vc-search');

    const vId = vendorSel ? vendorSel.value : '';
    const stVal = statusSel ? statusSel.value : 'ALL';
    const qVal = searchInp ? searchInp.value.trim() : '';

    let url = '/api/dispatch/vendor-containers/?';
    if (vId) url += `vendor_id=${encodeURIComponent(vId)}&`;
    if (stVal && stVal !== 'ALL') url += `status=${encodeURIComponent(stVal)}&`;
    if (qVal) url += `q=${encodeURIComponent(qVal)}&`;

    try {
        const res = await fetchWithAuth(url);
        if (!res.ok) throw new Error('Không thể tải dữ liệu Container');
        const resData = await res.json();
        const rows = resData.data || [];
        const stats = resData.stats || {};
        loadedVcContainers = rows;

        // Cập nhật thanh KPI Mini
        const elTotal = document.getElementById('vc-stat-total');
        const elUnassigned = document.getElementById('vc-stat-unassigned');
        const elWaiting = document.getElementById('vc-stat-waiting');
        const elAssigned = document.getElementById('vc-stat-assigned');
        const elInTransit = document.getElementById('vc-stat-intransit');
        const elCompleted = document.getElementById('vc-stat-completed');
        const elTabVcBadge = document.getElementById('tab-vc-badge');

        if (elTotal) elTotal.innerText = stats.total || 0;
        if (elUnassigned) elUnassigned.innerText = stats.unassigned || 0;
        if (elWaiting) elWaiting.innerText = stats.waiting_vehicle || 0;
        if (elAssigned) elAssigned.innerText = stats.assigned || 0;
        if (elInTransit) elInTransit.innerText = stats.in_transit || 0;
        if (elCompleted) elCompleted.innerText = stats.completed || 0;
        if (elTabVcBadge) elTabVcBadge.innerText = stats.total || 0;

        // Cập nhật Dropdown Nhà xe nếu chưa có
        if (vendorSel && vendorSel.options.length <= 1) {
            const vendorMap = new Map();
            rows.forEach(r => {
                if (r.vendor_id && !vendorMap.has(r.vendor_id)) {
                    vendorMap.set(r.vendor_id, (r.vendor_code ? r.vendor_code + ' · ' : '') + (r.vendor_short || r.vendor_name));
                }
            });
            vendorMap.forEach((vName, vIdVal) => {
                const opt = document.createElement('option');
                opt.value = vIdVal;
                opt.innerText = vName;
                vendorSel.appendChild(opt);
            });
        }

        if (rows.length === 0) {
            tbody.innerHTML = '<tr><td colspan="12" class="p-8 text-center text-slate-400 font-medium">Không tìm thấy Container nào phù hợp với bộ lọc.</td></tr>';
            return;
        }

        let html = '';
        rows.forEach((r, idx) => {
            const contDisplay = `
                <div>
                    <strong class="font-mono text-slate-900 font-bold text-xs select-all">${r.container_number}</strong>
                    <div class="text-[11px] text-slate-500 font-mono mt-0.5">
                        <span class="font-bold text-teal-800 bg-teal-50 px-1 py-0.2 rounded border border-teal-200">${r.container_type}</span>
                        ${r.seal_number && r.seal_number !== '--' ? `<span>· Seal: ${r.seal_number}</span>` : ''}
                        ${r.gross_weight_kg ? `<span>· ${(r.gross_weight_kg / 1000).toFixed(1)}T</span>` : ''}
                    </div>
                </div>
            `;

            const lddDisplay = `
                <button type="button" onclick="openDispatchOrderPage(${r.booking_id})"
                    class="font-mono text-xs font-bold text-teal-800 hover:text-teal-950 hover:underline cursor-pointer inline-flex items-center gap-1 text-left"
                    title="Xem Lệnh Điều Động [${escapeHtml(r.dispatch_order_code)}]">
                    <span>${escapeHtml(r.dispatch_order_code)}</span>
                    <i class="ph-bold ph-arrow-square-out text-[11px] text-teal-600"></i>
                </button>
            `;

            let vendorDisplay = '';
            if (r.vendor_id) {
                vendorDisplay = `
                    <div>
                        <span class="px-2 py-0.5 rounded-md bg-teal-50 text-teal-900 border border-teal-200 font-bold text-xs inline-flex items-center gap-1">
                            <i class="ph-bold ph-buildings"></i> ${escapeHtml(r.vendor_short || r.vendor_name)}
                        </span>
                        <div class="text-[11px] text-slate-400 font-mono mt-0.5">${r.vendor_code ? `Mã: ${escapeHtml(r.vendor_code)}` : ''}</div>
                    </div>
                `;
            } else {
                vendorDisplay = `
                    <span class="px-2 py-0.5 rounded-md bg-rose-50 text-rose-700 border border-rose-200 font-bold text-xs inline-flex items-center gap-1">
                        <i class="ph-bold ph-warning-circle"></i> Chưa phân bổ
                    </span>
                `;
            }

            // Phiếu Vận Chuyển (VC): Bỏ badge và bỏ trạng thái (trạng thái hiển thị ở cột hành trình)
            let vcDisplay = '';
            if (r.trip_code) {
                vcDisplay = `
                    <button type="button" onclick="viewTripDetail('${r.trip_code}')"
                        class="font-mono font-bold text-teal-800 hover:text-teal-950 hover:underline cursor-pointer inline-flex items-center gap-1"
                        title="Bấm để xem Chi tiết Phiếu Vận Chuyển [${r.trip_code}]">
                        <span>${r.trip_code}</span>
                        <i class="ph-bold ph-arrow-square-out text-[11px] text-teal-600"></i>
                    </button>
                `;
            } else {
                vcDisplay = `<span class="text-slate-400 italic text-xs">--</span>`;
            }

            // Phương tiện
            let vehicleDisplay = '';
            if (r.tractor_plate && r.tractor_plate !== '--') {
                vehicleDisplay = `
                    <div>
                        <div class="font-bold font-mono text-slate-800 text-xs">${r.tractor_plate}</div>
                        ${r.trailer_plate && r.trailer_plate !== '--' ? `<div class="text-[11px] font-mono text-slate-500">Moóc: ${r.trailer_plate}</div>` : ''}
                    </div>
                `;
            } else {
                vehicleDisplay = `<span class="text-slate-400 italic text-[11px]">Chưa điều xe</span>`;
            }

            // Tài xế
            let driverDisplay = '';
            if (r.driver_name && r.driver_name !== '--') {
                driverDisplay = `
                    <div>
                        <div class="font-bold text-slate-800 text-xs">${r.driver_name}</div>
                        ${r.driver_phone && r.driver_phone !== '--' ? `<a href="tel:${r.driver_phone}" class="text-[11px] font-mono text-teal-700 hover:underline flex items-center gap-1"><i class="ph-bold ph-phone"></i> ${r.driver_phone}</a>` : ''}
                    </div>
                `;
            } else {
                driverDisplay = `<span class="text-slate-400 italic text-[11px]">Chưa gán tài</span>`;
            }

            // Tình trạng vận hành
            let statusBadge = '';
            if (r.status_code === 'UNASSIGNED') {
                statusBadge = `
                    <span class="px-2.5 py-1 rounded-full text-xs font-bold bg-rose-100 text-rose-800 border border-rose-300 inline-flex items-center gap-1.5 shadow-2xs">
                        <span class="w-2 h-2 rounded-full bg-rose-600"></span> Chưa giao Nhà xe
                    </span>
                `;
            } else if (r.status_code === 'WAITING_VEHICLE') {
                statusBadge = `
                    <span class="px-2.5 py-1 rounded-full text-xs font-bold bg-amber-100 text-amber-900 border border-amber-300 inline-flex items-center gap-1.5 shadow-2xs">
                        <span class="w-2 h-2 rounded-full bg-amber-500 animate-pulse"></span> Chờ Vendor gán xe
                    </span>
                `;
            } else if (r.status_code === 'ASSIGNED') {
                statusBadge = `
                    <span class="px-2.5 py-1 rounded-full text-xs font-bold bg-blue-100 text-blue-900 border border-blue-300 inline-flex items-center gap-1.5 shadow-2xs">
                        <span class="w-2 h-2 rounded-full bg-blue-600"></span> Đã gán xe (Chờ chạy)
                    </span>
                `;
            } else if (r.status_code === 'IN_TRANSIT') {
                statusBadge = `
                    <span class="px-2.5 py-1 rounded-full text-xs font-bold bg-emerald-100 text-emerald-900 border border-emerald-300 inline-flex items-center gap-1.5 shadow-2xs">
                        <span class="w-2 h-2 rounded-full bg-emerald-600 animate-ping"></span> Đang trên tuyến
                    </span>
                `;
            } else if (r.status_code === 'EMPTY_RETURNING') {
                statusBadge = `
                    <span class="px-2.5 py-1 rounded-full text-xs font-bold bg-purple-100 text-purple-900 border border-purple-300 inline-flex items-center gap-1.5 shadow-2xs">
                        <span class="w-2 h-2 rounded-full bg-purple-600"></span> Đang hạ bãi rỗng
                    </span>
                `;
            } else {
                statusBadge = `
                    <span class="px-2.5 py-1 rounded-full text-xs font-bold bg-slate-100 text-slate-700 border border-slate-300 inline-flex items-center gap-1.5 shadow-2xs">
                        <i class="ph-bold ph-check-circle text-emerald-600"></i> Đã hoàn thành
                    </span>
                `;
            }

            const freeTime = `
                <div class="text-center text-[11px] text-slate-600">
                    <div>DEM: <strong class="text-slate-800">${r.dem_free_days || 7}</strong></div>
                    <div>DET: <strong class="text-teal-700">${r.det_free_days || 7}</strong></div>
                </div>
            `;

            // Thao tác
            let actions = `
                <div class="inline-flex items-center gap-1 justify-center">
            `;
            if (r.trip_code) {
                actions += `
                    <button type="button" onclick="viewTripDetail('${r.trip_code}')"
                        class="px-2 py-1 bg-white hover:bg-teal-50 text-teal-700 border border-teal-300 rounded-lg text-xs font-bold transition-all inline-flex items-center gap-1 cursor-pointer"
                        title="Xem Chi Tiết Phiếu Vận Chuyển [${r.trip_code}]">
                        <i class="ph-bold ph-eye"></i> <span>Xem</span>
                    </button>
                `;
            } else {
                actions += `
                    <button type="button" onclick="handleViewVcRowMissing('${escapeHtml(r.container_number)}', ${r.booking_id})"
                        class="px-2 py-1 bg-white hover:bg-slate-50 text-slate-500 border border-slate-300 rounded-lg text-xs font-bold transition-all inline-flex items-center gap-1 cursor-pointer"
                        title="Container chưa phát sinh Phiếu VC (chưa gán xe)">
                        <i class="ph-bold ph-eye"></i> <span>Xem</span>
                    </button>
                `;
            }
            if (r.status_code === 'WAITING_VEHICLE') {
                actions += `
                    <button type="button" onclick="remindVendorZalo('${escapeHtml(r.vendor_short || r.vendor_name)}', '${escapeHtml(r.container_number)}', '${escapeHtml(r.dispatch_order_code)}', '${r.portal_token || ''}')"
                        class="px-2 py-1 bg-amber-50 hover:bg-amber-100 text-amber-800 border border-amber-300 rounded-lg text-xs font-bold transition-all inline-flex items-center gap-1 cursor-pointer"
                        title="Gửi nhắc nhở Vendor qua Zalo / Copy thông điệp">
                        <i class="ph-bold ph-chat-teardrop-dots"></i> <span>Nhắc</span>
                    </button>
                `;
            }
            actions += `</div>`;

            const routeDisplay = `
                <div class="font-medium text-slate-800 text-xs whitespace-nowrap flex items-center gap-1.5" title="${escapeHtml(r.pickup_location)} -> ${escapeHtml(r.delivery_location)} -> ${escapeHtml(r.dropoff_location || 'Depot')}">
                    <span class="text-teal-700 font-bold" title="1. Nơi lấy cont">${escapeHtml(r.pickup_location || 'Cảng/Depot')}</span>
                    <span class="text-slate-400 font-bold">&rarr;</span>
                    <span class="text-blue-900 font-bold" title="2. Kho đóng / trả hàng">${escapeHtml(r.delivery_location || 'Kho khách')}</span>
                    <span class="text-slate-400 font-bold">&rarr;</span>
                    <span class="text-amber-800 font-bold" title="3. Depot trả cont rỗng">${escapeHtml(r.dropoff_location || 'Depot rỗng')}</span>
                </div>
            `;
            const journey7Step = (typeof vaRender7StepJourney === 'function') 
                ? vaRender7StepJourney(r.step_status || r.status_code, r.timestamps) 
                : statusBadge;

            html += `
                <tr class="hover:bg-teal-50/30 transition-colors">
                    <td data-col-key="stt" class="p-2.5 text-center text-slate-400 font-mono text-[11px]">${idx + 1}</td>
                    <td data-col-key="trip_code" class="p-2.5">${vcDisplay}</td>
                    <td data-col-key="container" class="p-2.5">${contDisplay}</td>
                    <td data-col-key="dispatch_code" class="p-2.5">${lddDisplay}</td>
                    <td data-col-key="bl_number" class="p-2.5 font-mono font-bold text-slate-800 text-xs">${escapeHtml(r.booking_number || '--')}</td>
                    <td data-col-key="customer_short" class="p-2.5 font-bold font-heading text-teal-900 text-xs" title="${escapeHtml(r.customer_full_name || r.customer_name || '')}">${escapeHtml(r.customer_short_name || r.customer_name || '--')}</td>
                    <td data-col-key="vendor" class="p-2.5">${vendorDisplay}</td>
                    <td data-col-key="vehicle" class="p-2.5">${vehicleDisplay}</td>
                    <td data-col-key="driver" class="p-2.5">${driverDisplay}</td>
                    <td data-col-key="route" class="p-2.5 min-w-[440px] whitespace-nowrap">${routeDisplay}</td>
                    <td data-col-key="journey_step" class="p-2.5 min-w-[340px] text-center">${journey7Step}</td>
                    <td data-col-key="free_time" class="p-2.5 text-center">${freeTime}</td>
                    <td data-col-key="actions" class="p-2.5 text-center">${actions}</td>
                </tr>
            `;
        });

        tbody.innerHTML = html;

        // Đồng bộ và áp dụng trạng thái ẩn/hiện cột
        if (window.BimTableColumnManager) {
            window.BimTableColumnManager.apply('dispatch-vendor-containers-table');
        }
    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="12" class="p-6 text-center text-rose-500 font-bold">Lỗi khi tải danh sách Container: ${e.message}</td></tr>`;
    }
}

function quickFilterVcStatus(st) {
    const statusSel = document.getElementById('filter-vc-status');
    if (statusSel) statusSel.value = st;
    loadVendorContainersTab();
}

function debounceVendorContainersSearch() {
    clearTimeout(vcSearchTimeout);
    const searchInp = document.getElementById('filter-vc-search');
    const clearBtn = document.getElementById('btn-clear-vc-search');
    if (clearBtn && searchInp) {
        if (searchInp.value.trim()) clearBtn.classList.remove('hidden');
        else clearBtn.classList.add('hidden');
    }
    vcSearchTimeout = setTimeout(() => {
        loadVendorContainersTab();
    }, 300);
}

function clearVcSearch() {
    const searchInp = document.getElementById('filter-vc-search');
    const clearBtn = document.getElementById('btn-clear-vc-search');
    if (searchInp) searchInp.value = '';
    if (clearBtn) clearBtn.classList.add('hidden');
    loadVendorContainersTab();
}

async function handleViewVcRowMissing(containerNumber, bookingId) {
    if (typeof showConfirmModal === 'function') {
        const ok = await showConfirmModal({
            title: 'Chưa Phát Sinh Phiếu Vận Chuyển',
            message: `Container <strong>${escapeHtml(containerNumber)}</strong> hiện chưa có Phiếu Vận Chuyển (VC) do Nhà xe chưa gán đầu kéo & tài xế.<br><br>Bạn có muốn mở <strong>Lệnh Điều Động</strong> của lô hàng này để kiểm tra và phân bổ không?`,
            type: 'warning',
            confirmText: 'Mở Lệnh Điều Động',
            cancelText: 'Đóng'
        });
        if (ok && typeof openDispatchOrderPage === 'function') {
            openDispatchOrderPage(bookingId);
        }
    } else if (typeof showToast === 'function') {
        showToast('warning', `Container ${containerNumber} chưa có Phiếu Vận Chuyển (chờ Nhà xe gán xe).`, 'Chưa Có Phiếu VC');
    } else {
        alert(`Container ${containerNumber} chưa có Phiếu Vận Chuyển (chờ Nhà xe gán xe).`);
    }
}
window.handleViewVcRowMissing = handleViewVcRowMissing;

function remindVendorZalo(vendorName, contNumber, lddCode, token) {
    const link = token ? `${window.location.origin}/vendor/${token}/` : `${window.location.origin}/vendor/`;
    const msg = `[Giải Pháp Xanh] Kính gửi Quý Nhà Xe ${vendorName},\nLô hàng ${lddCode} có container ${contNumber} hiện đang CHỜ ĐIỀU XE.\nKính nhờ Quý Nhà Xe truy cập Cổng Khai Báo gán Đầu kéo & Tài xế để kịp tiến độ lấy cont:\n👉 ${link}\nXin cảm ơn!`;
    if (navigator.clipboard) {
        navigator.clipboard.writeText(msg.replace(/\\n/g, '\n'));
        if (typeof showToast === 'function') {
            showToast('success', `Đã sao chép nội dung nhắc nhở ${vendorName} vào bộ nhớ tạm để gửi Zalo!`);
        } else {
            alert(`Đã sao chép nội dung gửi Zalo cho ${vendorName}:\n\n` + msg.replace(/\\n/g, '\n'));
        }
    } else {
        alert(msg.replace(/\\n/g, '\n'));
    }
}

window.switchDispatchViewTab = switchDispatchViewTab;
window.filterOrderGroup = filterOrderGroup;
window.loadDispatchOrdersTab = loadDispatchOrdersTab;
window.loadVendorContainersTab = loadVendorContainersTab;
window.quickFilterVcStatus = quickFilterVcStatus;
window.debounceVendorContainersSearch = debounceVendorContainersSearch;
window.clearVcSearch = clearVcSearch;
window.remindVendorZalo = remindVendorZalo;



let mdoLoadedContainers = [];
let mdoSelectedContIds = new Set();

function toggleMdoFullscreen() {
    const dialog = document.getElementById('modal-dispatch-order-dialog');
    const icon = document.getElementById('icon-mdo-fullscreen');
    if (!dialog) return;
    const isFull = dialog.classList.contains('mdo-fullscreen');
    if (isFull) {
        dialog.classList.remove('mdo-fullscreen', 'fixed', 'inset-0', 'w-screen', 'h-screen', 'rounded-none', 'z-[60]');
        dialog.classList.add('w-full', 'max-w-[97vw]', 'h-[95vh]', 'rounded-2xl');
        if (icon) icon.className = 'ph-bold ph-corners-out text-base';
    } else {
        dialog.classList.remove('w-full', 'max-w-[97vw]', 'h-[95vh]', 'rounded-2xl');
        dialog.classList.add('mdo-fullscreen', 'fixed', 'inset-0', 'w-screen', 'h-screen', 'rounded-none', 'z-[60]');
        if (icon) icon.className = 'ph-bold ph-corners-in text-base';
    }
}
window.toggleMdoFullscreen = toggleMdoFullscreen;

async function loadMdoContainers(bookingId) {
    const tbody = document.getElementById('mdo-containers-tbody');
    const badge = document.getElementById('mdo-containers-count-badge');
    const bulkSelect = document.getElementById('mdo-bulk-vendor-select');
    if (!tbody) return;

    if (bulkSelect) {
        let optHtml = '<option value="">-- Chọn Nhà xe phụ trách --</option>';
        mdoSubcontractors.forEach(s => {
            optHtml += `<option value="${s.id}">${escapeHtml((s.code ? s.code + ' · ' : '') + (s.short_name || s.name))}</option>`;
        });
        bulkSelect.innerHTML = optHtml;
    }

    tbody.innerHTML = '<tr><td colspan="12" class="p-4 text-center text-slate-400">Đang tải danh sách container...</td></tr>';
    mdoSelectedContIds.clear();
    mdoUpdateSelectedBadge();

    try {
        const res = await fetchWithAuth(`/api/gss/bookings/${bookingId}/containers/`);
        if (!res.ok) throw new Error('Không thể tải container');
        const json = await res.json();

        let conts = [];
        if (Array.isArray(json)) {
            conts = json;
        } else if (json && typeof json === 'object') {
            const d = json.data !== undefined ? json.data : json;
            if (Array.isArray(d)) {
                conts = d;
            } else if (d && typeof d === 'object') {
                if (Array.isArray(d.containers)) conts = d.containers;
                else if (Array.isArray(d.results)) conts = d.results;
                else if (Array.isArray(d.items)) conts = d.items;
            }
        }
        if (!Array.isArray(conts)) conts = [];
        mdoLoadedContainers = conts;

        mdoFilterContainers();

    } catch (e) {
        tbody.innerHTML = `<tr><td colspan="12" class="p-4 text-center text-rose-500 font-bold">Lỗi tải container: ${e.message}</td></tr>`;
    }
}

function mdoGetContainerStatusInfo(c) {
    const subName = c.vendor || c.subcontractor_name || (c.subcontractor ? (c.subcontractor.short_name || c.subcontractor.name) : '');
    const hasVendor = !!(c.vendor || c.vendor_id || c.subcontractor_id || c.allocation_id || subName);
    const step = (c.step_status || '').toUpperCase();
    const rawStepLabel = (c.step_label || '').trim();
    const hasPlate = !!(c.tractor_plate || c.assigned_vehicle_plate);

    const STATUS_STYLE = {
        ARRIVED_AT_PICKUP:   { icon: 'ph-map-pin',            cls: 'text-sky-700',     label: 'Đã đến nơi nhận' },
        LOADED_ON_VEHICLE:   { icon: 'ph-package',            cls: 'text-indigo-700',  label: 'Đã lên xe (Nhận cont/hàng)' },
        ARRIVED_AT_DELIVERY: { icon: 'ph-navigation-arrow',   cls: 'text-violet-700',  label: 'Đã đến nơi giao' },
        UNLOADED:            { icon: 'ph-check-square',       cls: 'text-cyan-700',    label: 'Đã hạ xe / Giao xong' },
        RETURNING_EMPTY:     { icon: 'ph-arrow-u-down-left',  cls: 'text-orange-700',  label: 'Đang đi hạ rỗng' },
    };

    if (!hasVendor && !c.trip_code) {
        return {
            code: 'UNASSIGNED',
            hasVendor: false,
            label: 'Chưa phân bổ',
            badgeHtml: '<span class="inline-flex items-center gap-1 text-xs font-medium text-slate-500"><i class="ph-bold ph-clock text-slate-400"></i> Chưa phân bổ</span>'
        };
    }

    if (step === 'CANCELLED') {
        return {
            code: 'CANCELLED',
            hasVendor,
            label: 'Đã hủy',
            badgeHtml: '<span class="inline-flex items-center gap-1 text-xs font-bold text-rose-700"><i class="ph-bold ph-x-circle"></i> Đã hủy</span>'
        };
    }

    if (step === 'EMPTY_RETURNED') {
        return {
            code: 'EMPTY_RETURNED',
            hasVendor,
            label: 'Đã hạ rỗng (Hoàn tất)',
            badgeHtml: '<span class="inline-flex items-center gap-1 text-xs font-bold text-emerald-700"><i class="ph-bold ph-check-circle"></i> Đã hạ rỗng (Hoàn tất)</span>'
        };
    }

    if (STATUS_STYLE[step]) {
        const stCfg = STATUS_STYLE[step];
        const lbl = rawStepLabel || stCfg.label;
        return {
            code: step,
            isInTransit: true,
            hasVendor,
            label: lbl,
            badgeHtml: `<span class="inline-flex items-center gap-1 text-xs font-bold ${stCfg.cls}"><i class="ph-bold ${stCfg.icon}"></i> ${escapeHtml(lbl)}</span>`
        };
    }

    if (c.trip_code || step === 'READY' || rawStepLabel === 'Sẵn sàng') {
        const lbl = (rawStepLabel && rawStepLabel !== 'Sẵn sàng') ? rawStepLabel : 'Đã Phát lệnh Điều độ';
        return {
            code: 'READY',
            hasVendor,
            label: lbl,
            badgeHtml: `<span class="inline-flex items-center gap-1 text-xs font-bold text-teal-700"><i class="ph-bold ph-file-text"></i> ${escapeHtml(lbl)}</span>`
        };
    }

    return {
        code: 'ASSIGNED',
        hasVendor,
        label: 'Đã giao cho Nhà xe',
        badgeHtml: '<span class="inline-flex items-center gap-1 text-xs font-bold text-amber-700"><i class="ph-bold ph-user-check"></i> Đã giao cho Nhà xe</span>'
    };
}

function mdoFilterContainers() {
    const tbody = document.getElementById('mdo-containers-tbody');
    const countBadge = document.getElementById('mdo-containers-count-badge');
    if (!tbody) return;

    const query = (document.getElementById('mdo-cont-filter-search')?.value || '').trim().toLowerCase();
    const rawFilter = document.getElementById('mdo-cont-filter-status')?.value || 'ALL';
    const filterMap = { WAITING_VEHICLE: 'ASSIGNED', ASSIGNED_VEHICLE: 'ASSIGNED', DISPATCHED: 'READY' };
    const statusFilter = filterMap[rawFilter] || rawFilter;

    let filtered = mdoLoadedContainers.filter(c => {
        const st = mdoGetContainerStatusInfo(c);

        if (statusFilter === 'UNASSIGNED' && st.code !== 'UNASSIGNED') return false;
        if (statusFilter === 'ASSIGNED' && st.code !== 'ASSIGNED') return false;
        if (statusFilter === 'READY' && st.code !== 'READY') return false;
        if (statusFilter === 'IN_TRANSIT' && !st.isInTransit) return false;
        if (['ARRIVED_AT_PICKUP', 'LOADED_ON_VEHICLE', 'ARRIVED_AT_DELIVERY', 'UNLOADED', 'RETURNING_EMPTY', 'EMPTY_RETURNED', 'CANCELLED'].includes(statusFilter)) {
            if (st.code !== statusFilter) return false;
        }

        if (!query) return true;
        const text = [
            c.container_number,
            c.seal_number,
            c.vendor,
            c.vendor_code,
            c.subcontractor_name,
            c.tractor_plate,
            c.driver_name,
            c.delivery_address,
            c.container_type,
            c.trip_code,
            st.label
        ].filter(Boolean).join(' ').toLowerCase();
        return text.includes(query);
    });

    if (countBadge) {
        countBadge.innerText = `Hiển thị: ${filtered.length} / ${mdoLoadedContainers.length} container`;
    }

    if (filtered.length === 0) {
        tbody.innerHTML = '<tr><td colspan="12" class="p-6 text-center text-slate-400 font-medium">Không tìm thấy container nào phù hợp bộ lọc.</td></tr>';
        return;
    }

    const b = mdoCurrentBooking || {};
    let html = '';

    filtered.forEach((c, idx) => {
        const isChecked = mdoSelectedContIds.has(String(c.id));
        const subName = c.vendor || c.subcontractor_name || (c.subcontractor ? (c.subcontractor.short_name || c.subcontractor.name) : '');
        const currentSubId = c.vendor_id || c.subcontractor_id || (c.subcontractor ? c.subcontractor.id : '') || (c.allocation ? c.allocation.subcontractor_id : '');
        const isLocked = ['ARRIVED_AT_PICKUP', 'LOADED_ON_VEHICLE', 'ARRIVED_AT_DELIVERY', 'UNLOADED', 'RETURNING_EMPTY', 'EMPTY_RETURNED'].includes(c.step_status);

        let vendorSelectHtml = '';
        if (isLocked) {
            vendorSelectHtml = `<div class="font-bold text-slate-700 text-xs flex items-center gap-1.5" title="Container đang chạy, đã khóa đổi nhà xe"><i class="ph-bold ph-lock-key text-teal-700"></i> ${escapeHtml(subName || 'Chưa phân bổ')}</div>`;
        } else {
            let subOptions = '<option value="">-- Chưa phân bổ --</option>';
            mdoSubcontractors.forEach(s => {
                const sel = (currentSubId && String(s.id) === String(currentSubId)) || (subName && (s.short_name === subName || s.name === subName)) ? 'selected' : '';
                subOptions += `<option value="${s.id}" ${sel}>${escapeHtml((s.code ? s.code + ' · ' : '') + (s.short_name || s.name))}</option>`;
            });
            vendorSelectHtml = `
                <select onchange="mdoChangeSingleContainerVendor(${c.id}, this.value)" 
                    class="w-full h-8 px-2 bg-white hover:bg-teal-50/50 border border-slate-300 hover:border-teal-500 focus:border-teal-600 rounded-lg text-xs font-bold text-teal-900 outline-none transition-colors cursor-pointer"
                    title="Đổi nhà xe trực tiếp cho container này">
                    ${subOptions}
                </select>
            `;
        }

        let actionBtn = '';
        if (currentSubId || subName) {
            if (!isLocked) {
                actionBtn = `
                    <button type="button" onclick="mdoUnassignSingleContainer(${c.id})" 
                        class="px-2 py-1 bg-white hover:bg-rose-50 text-slate-500 hover:text-rose-600 border border-slate-200 hover:border-rose-300 rounded-lg text-xs font-bold transition-colors cursor-pointer" 
                        title="Bỏ phân bổ nhà xe cho container này">
                        <i class="ph-bold ph-x text-xs"></i> Bỏ Gán
                    </button>
                `;
            } else {
                actionBtn = `<span class="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-slate-100 text-slate-600 border border-slate-200" title="Chuyến xe đang/đã chạy trên hành trình, không thể bỏ gán"><i class="ph-bold ph-lock-simple text-xs text-slate-500"></i> Đang chạy</span>`;
            }
        } else {
            actionBtn = `<span class="text-slate-400 text-xs italic">--</span>`;
        }

        const driverVehicle = (c.tractor_plate || c.assigned_vehicle_plate || c.driver_name || c.assigned_driver_name)
            ? `<span class="text-teal-900 font-bold font-mono">${escapeHtml(c.tractor_plate || c.assigned_vehicle_plate || '--')}</span> · <span class="text-slate-700 font-medium">${escapeHtml(c.driver_name || c.assigned_driver_name || '--')}</span>`
            : '<span class="text-slate-400 italic">Chờ Vendor gán</span>';

        const statusBadge = mdoGetContainerStatusInfo(c).badgeHtml;

        const vgm = (c.gross_weight_kg !== null && c.gross_weight_kg !== undefined && c.gross_weight_kg !== '') ? formatVgmKg(c.gross_weight_kg) : (c.vgm_weight ? formatVgmKg(c.vgm_weight) : '--');
        const deliveryLoc = c.delivery_address || b.delivery_location || '--';
        const dropoffLoc = b.dropoff_location || '--';
        const demDetStr = c.dem_expiry ? (typeof formatDateVN === 'function' ? formatDateVN(c.dem_expiry) : c.dem_expiry) : (b.loading_date ? (typeof formatDateVN === 'function' ? formatDateVN(b.loading_date) : b.loading_date) : '--');

        // Cảnh báo số container sai chuẩn ISO 6346
        const isoWarning = (c.iso_valid === false) ? ' <span class="text-amber-600 text-[10px] font-bold">(Sai ISO)</span>' : '';

        html += `
        <tr class="hover:bg-teal-50/30 transition-colors ${isChecked ? 'bg-teal-50/50' : ''}">
            <td class="p-2.5 text-center">
                <input type="checkbox" class="mdo-cont-cb rounded text-teal-600 cursor-pointer disabled:opacity-30 disabled:cursor-not-allowed" value="${c.id}" ${isChecked ? 'checked' : ''} ${isLocked ? 'disabled title="Container đang chạy trên đường, không thể chọn hàng loạt"' : 'onchange="mdoOnContCheckChange(this)"'}>
            </td>
            <td class="p-2.5 text-center text-slate-400 font-mono text-[11px]">${idx + 1}</td>
            <td class="p-2.5 font-bold font-mono text-teal-950">
                ${escapeHtml(c.container_number || '--')}${isoWarning}
            </td>
            <td class="p-2.5 text-center font-bold text-slate-700">${escapeHtml(c.container_type || b.container_size || '40HC')}</td>
            <td class="p-2.5 font-mono text-slate-700">${escapeHtml(c.seal_number || '--')}</td>
            <td class="p-2.5 text-center text-slate-700 font-mono">${vgm}</td>
            <td class="p-2.5 text-slate-700 truncate max-w-[160px]" title="${escapeHtml(deliveryLoc)}">${escapeHtml(deliveryLoc)}</td>
            <td class="p-2.5 text-slate-700 truncate max-w-[160px]" title="${escapeHtml(dropoffLoc)}">${escapeHtml(dropoffLoc)}</td>
            <td class="p-2.5 text-center font-mono text-slate-700">${demDetStr}</td>
            <td class="p-2.5 min-w-[160px]">${vendorSelectHtml}</td>
            <td class="p-2.5 text-xs">${driverVehicle}</td>
            <td class="p-2.5 text-center">${statusBadge}</td>
            <td class="p-2.5 text-center">${actionBtn}</td>
        </tr>`;
    });

    tbody.innerHTML = html;
}
window.mdoFilterContainers = mdoFilterContainers;

function mdoUpdateSelectedBadge() {
    const el = document.getElementById('mdo-cont-selected-count');
    if (el) el.innerText = `Đã chọn: ${mdoSelectedContIds.size} cont`;
}

function mdoToggleSelectAllConts(master) {
    const cbs = document.querySelectorAll('.mdo-cont-cb:not(:disabled)');
    cbs.forEach(cb => {
        cb.checked = master.checked;
        if (master.checked) mdoSelectedContIds.add(String(cb.value));
        else mdoSelectedContIds.delete(String(cb.value));
    });
    mdoUpdateSelectedBadge();
}

function mdoOnContCheckChange(cb) {
    if (cb.checked) mdoSelectedContIds.add(String(cb.value));
    else mdoSelectedContIds.delete(String(cb.value));
    mdoUpdateSelectedBadge();

    const master = document.getElementById('mdo-select-all-conts');
    if (master) {
        const cbs = document.querySelectorAll('.mdo-cont-cb');
        master.checked = cbs.length > 0 && Array.from(cbs).every(c => c.checked);
    }
}

async function mdoAssignBulkContainers() {
    if (!mdoCurrentBooking) {
        showToast('warning', 'Vui lòng chọn Booking trước!');
        return;
    }
    const vendorId = document.getElementById('mdo-bulk-vendor-select')?.value;
    if (!vendorId) {
        showToast('warning', 'Vui lòng chọn Nhà xe (Vendor) cần gán!');
        return;
    }
    const ids = Array.from(mdoSelectedContIds).filter(id => {
        const c = mdoLoadedContainers.find(x => String(x.id) === String(id));
        return !(c && ['ARRIVED_AT_PICKUP', 'LOADED_ON_VEHICLE', 'ARRIVED_AT_DELIVERY', 'UNLOADED', 'RETURNING_EMPTY', 'EMPTY_RETURNED'].includes(c.step_status));
    });
    if (ids.length === 0) {
        showToast('warning', 'Các container đã chọn đang trong quá trình chạy thực tế hoặc chưa chọn container nào khả dụng!');
        return;
    }

    try {
        const res = await fetchWithAuth(`/api/gss/bookings/${mdoCurrentBooking.id}/containers/assign/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                container_ids: ids,
                subcontractor_id: vendorId
            })
        });
        const out = await res.json();
        if (res.ok && out.success) {
            showToast('success', `Đã giao thành công ${out.assigned_count || ids.length} cont cho Nhà xe!`);
            await loadMdoContainers(mdoCurrentBooking.id);
            await onDispatchOrderBookingChanged(mdoCurrentBooking.id);
            if (typeof loadDispatchOrdersTab === 'function') loadDispatchOrdersTab();
        } else {
            showToast('danger', out.message || 'Lỗi khi gán container cho Nhà xe.');
        }
    } catch (e) {
        showToast('danger', 'Lỗi kết nối: ' + e.message);
    }
}

async function mdoUnassignBulkContainers() {
    if (!mdoCurrentBooking) {
        showToast('warning', 'Vui lòng chọn Booking trước!');
        return;
    }
    const ids = Array.from(mdoSelectedContIds).filter(id => {
        const c = mdoLoadedContainers.find(x => String(x.id) === String(id));
        return !(c && ['ARRIVED_AT_PICKUP', 'LOADED_ON_VEHICLE', 'ARRIVED_AT_DELIVERY', 'UNLOADED', 'RETURNING_EMPTY', 'EMPTY_RETURNED'].includes(c.step_status));
    });
    if (ids.length === 0) {
        showToast('warning', 'Các container đã chọn đang chạy trên đường, không thể bỏ phân bổ!');
        return;
    }

    try {
        const res = await fetchWithAuth(`/api/gss/bookings/${mdoCurrentBooking.id}/containers/assign/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                container_ids: ids,
                subcontractor_id: ""
            })
        });
        const out = await res.json();
        if (res.ok && out.success) {
            showToast('success', `Đã bỏ phân bổ ${ids.length} cont!`);
            await loadMdoContainers(mdoCurrentBooking.id);
            await onDispatchOrderBookingChanged(mdoCurrentBooking.id);
            if (typeof loadDispatchOrdersTab === 'function') loadDispatchOrdersTab();
        } else {
            showToast('danger', out.message || 'Lỗi khi bỏ phân bổ container.');
        }
    } catch (e) {
        showToast('danger', 'Lỗi kết nối: ' + e.message);
    }
}
window.mdoUnassignBulkContainers = mdoUnassignBulkContainers;



window.switchDispatchViewTab = switchDispatchViewTab;

window.loadDispatchOrdersTab = loadDispatchOrdersTab;

window.loadMdoContainers = loadMdoContainers;

window.mdoToggleSelectAllConts = mdoToggleSelectAllConts;

window.mdoOnContCheckChange = mdoOnContCheckChange;

window.mdoAssignBulkContainers = mdoAssignBulkContainers;
window.mdoOpenExcelModal = mdoOpenExcelModal;
window.mdoCloseExcelModal = mdoCloseExcelModal;
window.mdoHandleExcelPicked = mdoHandleExcelPicked;
window.mdoDownloadExcelTemplate = mdoDownloadExcelTemplate;
window.mdoUploadExcel = mdoUploadExcel;


function openBookingDetail(bookingId) {
    closeDispatchOrderModal();
    if (typeof viewBookingDetail === 'function') {
        viewBookingDetail(bookingId, true);
    }
}
window.openBookingDetail = openBookingDetail;

document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') {
        const modal = document.getElementById('modal-dispatch-order');
        if (modal && !modal.classList.contains('hidden')) {
            closeDispatchOrderModal();
        }
    }
});


function mdoRenderPrintVendorMenu() {
    const listEl = document.getElementById('mdo-print-vendor-list');
    if (!listEl) return;
    if (!mdoCurrentAllocations || mdoCurrentAllocations.length === 0) {
        listEl.innerHTML = '<div class="px-3.5 py-2 text-xs text-slate-400 italic">Chưa phân bổ cho nhà xe nào</div>';
        return;
    }
    listEl.innerHTML = mdoCurrentAllocations.map(a => `
        <button type="button" onclick="printDispatchOrderSlip(mdoCurrentBooking?.id, ${a.subcontractor_id}); mdoTogglePrintVendorDropdown(false);" 
            class="w-full text-left px-3.5 py-2 hover:bg-teal-50 text-xs font-bold text-slate-700 hover:text-teal-900 flex items-center justify-between transition-colors cursor-pointer">
            <span class="flex items-center gap-1.5"><i class="ph-bold ph-printer text-teal-600"></i> ${escapeHtml(a.subcontractor || 'Nhà xe')}</span>
            <span class="text-[11px] font-bold text-teal-700 bg-teal-50 px-2 py-0.5 rounded-md border border-teal-200">${a.allocated_containers} cont</span>
        </button>
    `).join('');
}
window.mdoRenderPrintVendorMenu = mdoRenderPrintVendorMenu;

function mdoTogglePrintVendorDropdown(forceState = null) {
    const menu = document.getElementById('mdo-print-vendor-menu');
    if (!menu) return;
    if (forceState !== null) {
        if (forceState) menu.classList.remove('hidden');
        else menu.classList.add('hidden');
    } else {
        menu.classList.toggle('hidden');
    }
}
window.mdoTogglePrintVendorDropdown = mdoTogglePrintVendorDropdown;

document.addEventListener('click', function(e) {
    if (!e.target.closest('#mdo-print-vendor-wrapper')) {
        mdoTogglePrintVendorDropdown(false);
    }
});

function mdoCopyVendorLink(link) {
    if (!link) return;
    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(link).then(() => {
            showToast('success', 'Đã sao chép link Cổng Nhà Xe vào clipboard để gửi Zalo/SMS!');
        }).catch(() => {
            prompt('Sao chép liên kết Cổng Nhà Xe:', link);
        });
    } else {
        prompt('Sao chép liên kết Cổng Nhà Xe:', link);
    }
}
window.mdoCopyVendorLink = mdoCopyVendorLink;

function printDispatchOrderSlip(bookingId = null, vendorId = null) {
    const bId = bookingId 
        || (typeof mdoCurrentBooking !== 'undefined' && mdoCurrentBooking?.id) 
        || (typeof currentActiveFullpageBooking !== 'undefined' && currentActiveFullpageBooking?.id)
        || document.getElementById('fullpage-booking-id')?.value
        || document.getElementById('mdo-booking-select')?.value;
    if (!bId) {
        showToast('warning', 'Vui lòng chọn hoặc lưu booking trước khi in lệnh.');
        return;
    }
    let url = `/api/gss/bookings/${bId}/dispatch-order/`;
    if (vendorId) {
        url += `?vendor=${encodeURIComponent(vendorId)}`;
    }
    window.open(url, '_blank', 'noopener');
}
window.printDispatchOrderSlip = printDispatchOrderSlip;


async function mdoRevokeCurrentAllocations() {
    if (!mdoCurrentBooking) return;
    if (!mdoCurrentAllocations || mdoCurrentAllocations.length === 0) {
        showToast('info', 'Booking này hiện chưa có phân bổ nào để thu hồi.');
        return;
    }
    if (!confirm('Bạn có chắc chắn muốn thu hồi toàn bộ phân bổ của booking này không? Các link của nhà xe sẽ bị vô hiệu hóa.')) {
        return;
    }
    try {
        let count = 0;
        for (const a of mdoCurrentAllocations) {
            const res = await fetchWithAuth(`/api/vendor-allocations/${a.id}/`, {
                method: 'PATCH',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ action: 'revoke' })
            });
            if (res.ok) count++;
        }
        showToast('success', `Đã thu hồi thành công ${count} phân bổ của Nhà xe!`);
        await onDispatchOrderBookingChanged(mdoCurrentBooking.id);
        if (typeof loadDispatchOrdersTab === 'function') loadDispatchOrdersTab();
    } catch (e) {
        showToast('danger', 'Lỗi khi thu hồi phân bổ: ' + e.message);
    }
}
window.mdoRevokeCurrentAllocations = mdoRevokeCurrentAllocations;

function mdoRenderVendorCards(allocations, totalConts = 0) {
    const container = document.getElementById('mdo-vendor-cards-list');
    if (!container) return;
    if (!allocations || allocations.length === 0) {
        container.innerHTML = `
            <div class="col-span-full p-4 rounded-xl bg-slate-50 border border-slate-200 text-xs text-slate-500 flex items-center justify-between">
                <div class="flex items-center gap-2">
                    <i class="ph-bold ph-info text-amber-500 text-base"></i>
                    <span>Chưa có Nhà xe nào được gán cho Lệnh Điều Động này. Hãy tick chọn container bên dưới và gán cho Nhà xe.</span>
                </div>
            </div>
        `;
        mdoUpdateStats(0, totalConts);
        return;
    }

    let allocatedTotal = 0;
    const cardsHtml = allocations.map(a => {
        const count = (a.container_mode && a.containers !== undefined) ? Number(a.containers) : (Number(a.allocated_containers) || 0);
        allocatedTotal += count;
        const subName = escapeHtml(a.subcontractor || 'Nhà xe');
        const link = a.vendor_link || `${window.location.origin}/vendor/${a.token || ''}/`;
        const filled = Number(a.filled) || 0;
        const isFilledAll = count > 0 && filled >= count;
        const statusText = isFilledAll 
            ? `<span class="text-emerald-700 font-bold flex items-center gap-1"><i class="ph-bold ph-check-circle"></i> Đã gán đủ (${filled}/${count} xe)</span>`
            : (filled > 0 
                ? `<span class="text-sky-700 font-bold flex items-center gap-1"><i class="ph-bold ph-clock"></i> Đang gán (${filled}/${count} xe)</span>`
                : `<span class="text-amber-700 font-bold flex items-center gap-1"><i class="ph-bold ph-clock"></i> Chờ Nhà xe gán xe (0/${count})</span>`);

        return `
            <div class="p-4 rounded-2xl bg-gradient-to-br from-white to-slate-50/70 border border-teal-200 shadow-2xs hover:shadow-sm transition-all space-y-3">
                <div class="flex items-start justify-between gap-2">
                    <div class="flex items-center gap-2.5">
                        <div class="w-9 h-9 rounded-xl bg-teal-100/70 border border-teal-300 text-teal-800 flex items-center justify-center font-black shrink-0">
                            <i class="ph-bold ph-truck text-lg"></i>
                        </div>
                        <div>
                            <h4 class="font-bold text-slate-900 text-xs font-heading tracking-tight flex items-center gap-1.5">
                                <span>${subName}</span>
                                <span class="text-[11px] font-black text-teal-800 bg-teal-100/70 px-2 py-0.5 rounded-md border border-teal-200">
                                    ${count} Cont
                                </span>
                            </h4>
                            <div class="text-[11px] mt-0.5">${statusText}</div>
                        </div>
                    </div>
                </div>

                <!-- Cụm nút thao tác Cổng Nhà Xe & In Phiếu -->
                <div class="flex items-center gap-2 pt-2 border-t border-slate-100 flex-wrap">
                    <a href="${link}" target="_blank" 
                        class="btn-keep-solid inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-teal-700 hover:bg-teal-800 active:bg-teal-900 text-white text-xs font-bold transition-all shadow-2xs"
                        title="Mở trực tiếp Cổng Nhà Xe trên tab mới">
                        <i class="ph-bold ph-arrow-square-out text-sm text-teal-200"></i>
                        <span>Mở Cổng Nhà Xe</span>
                    </a>
                    <button type="button" onclick="mdoCopyVendorLink('${link}')" 
                        class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-white hover:bg-slate-50 border border-slate-300 text-slate-700 text-xs font-bold transition-colors cursor-pointer shadow-2xs"
                        title="Sao chép link bảo mật để gửi Zalo / SMS cho nhà xe">
                        <i class="ph-bold ph-copy text-slate-500"></i>
                        <span>Copy Link</span>
                    </button>
                    <button type="button" onclick="printDispatchOrderSlip(mdoCurrentBooking?.id, ${a.subcontractor_id})" 
                        class="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-xl bg-white hover:bg-slate-50 border border-slate-300 text-slate-700 text-xs font-bold transition-colors cursor-pointer shadow-2xs"
                        title="In phiếu lệnh riêng cho nhà xe này (không hiện cước)">
                        <i class="ph-bold ph-printer text-teal-700"></i>
                        <span>In Phiếu</span>
                    </button>
                </div>
            </div>
        `;
    }).join('');

    container.innerHTML = cardsHtml;
    mdoUpdateStats(allocatedTotal, Math.max(0, totalConts - allocatedTotal));
}
window.mdoRenderVendorCards = mdoRenderVendorCards;

async function mdoReloadAllocationsAndCards(bookingId) {
    const totalConts = mdoCurrentBooking ? (Number(mdoCurrentBooking.total_containers) || 1) : 1;
    try {
        const allocRes = await fetchWithAuth(`/api/bookings/${bookingId}/vendor-allocations/`);
        if (allocRes.ok) {
            const allocJson = await allocRes.json();
            const allocData = allocJson.data || {};
            const existingAllocs = allocData.allocations || [];
            mdoCurrentAllocations = existingAllocs;
            mdoRenderVendorCards(existingAllocs, totalConts);
            mdoRenderPrintVendorMenu();
        } else {
            mdoRenderVendorCards([], totalConts);
        }
    } catch (e) {
        mdoRenderVendorCards([], totalConts);
    }
}
window.mdoReloadAllocationsAndCards = mdoReloadAllocationsAndCards;

async function mdoChangeSingleContainerVendor(containerId, vendorId) {
    if (!mdoCurrentBooking) return;
    const cont = (mdoLoadedContainers || []).find(c => String(c.id) === String(containerId));
    if (cont && ['ARRIVED_AT_PICKUP', 'LOADED_ON_VEHICLE', 'ARRIVED_AT_DELIVERY', 'UNLOADED', 'RETURNING_EMPTY', 'EMPTY_RETURNED'].includes(cont.step_status)) {
        showToast('warning', 'Container đang trong hành trình chạy thực tế, không thể thay đổi nhà xe hoặc bỏ gán!');
        await loadMdoContainers(mdoCurrentBooking.id);
        return;
    }
    if (cont && (cont.step_status === 'READY' || cont.trip_code)) {
        const actionText = vendorId ? 'đổi nhà xe cho' : 'bỏ gán';
        const ok = confirm(`Container ${cont.container_number || ''} đã phát lệnh điều độ. Việc ${actionText} container này sẽ hủy chuyến điều độ tương ứng. Bạn có chắc chắn muốn tiếp tục?`);
        if (!ok) {
            await loadMdoContainers(mdoCurrentBooking.id);
            return;
        }
    }
    try {
        const res = await fetchWithAuth(`/api/gss/bookings/${mdoCurrentBooking.id}/containers/assign/`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                container_ids: [containerId],
                subcontractor_id: vendorId || null
            })
        });
        const out = await res.json();
        if (res.ok && out.success) {
            showToast('success', out.message || 'Đã cập nhật nhà xe cho container.');
            await loadMdoContainers(mdoCurrentBooking.id);
            await mdoReloadAllocationsAndCards(mdoCurrentBooking.id);
            if (typeof loadDispatchOrdersTab === 'function') loadDispatchOrdersTab();
        } else {
            showToast('danger', out.message || 'Không thể cập nhật nhà xe.');
            await loadMdoContainers(mdoCurrentBooking.id);
        }
    } catch (e) {
        showToast('danger', 'Lỗi kết nối: ' + e.message);
    }
}
window.mdoChangeSingleContainerVendor = mdoChangeSingleContainerVendor;

function mdoUnassignSingleContainer(containerId) {
    return mdoChangeSingleContainerVendor(containerId, null);
}
window.mdoUnassignSingleContainer = mdoUnassignSingleContainer;

// =========================================================================
// CHẾ ĐỘ TOÀN MÀN HÌNH (FULLSCREEN) CHO BẢNG CONTAINER ĐIỀU ĐỘNG (CHUẨN BOOKING)
// =========================================================================
let isMdoTableFullscreen = false;
window.isMdoTableFullscreen = isMdoTableFullscreen;

function toggleMdoContainersTableExpand() {
    const section = document.getElementById('mdo-containers-section') || document.getElementById('mdo-modal-containers-section');
    const tableWrap = document.getElementById('mdo-containers-table-wrapper') || document.getElementById('mdo-modal-containers-table-wrapper');
    const text = document.getElementById('text-mdo-expand-table') || document.getElementById('text-mdo-modal-expand-table');
    const icon = document.getElementById('icon-mdo-expand-table') || document.getElementById('icon-mdo-modal-expand-table');
    if (!section) return;

    isMdoTableFullscreen = !isMdoTableFullscreen;
    window.isMdoTableFullscreen = isMdoTableFullscreen;

    if (isMdoTableFullscreen) {
        section.classList.add('fixed', 'inset-0', 'z-[80]', 'bg-white', 'p-6', 'overflow-hidden', 'flex', 'flex-col', 'm-0', 'rounded-none', 'shadow-2xl');
        section.style.height = '100vh';
        section.style.maxHeight = '100vh';
        document.body.classList.add('overflow-hidden');
        if (icon) icon.className = 'ph-bold ph-corners-in text-sm text-teal-700';
        if (text) text.innerText = 'Thu Gọn (Esc)';
        if (tableWrap) {
            tableWrap.classList.remove('max-h-[500px]', 'max-h-[460px]', 'max-h-80');
            tableWrap.classList.add('flex-1', 'overflow-y-auto', 'max-h-[calc(100vh-210px)]');
        }
        if (typeof showToast === 'function') {
            showToast('info', 'Đã mở rộng toàn màn hình. Nhấn phím Esc hoặc nút Thu Gọn để trở lại.');
        }
    } else {
        section.classList.remove('fixed', 'inset-0', 'z-[80]', 'z-50', 'bg-white', 'p-6', 'overflow-hidden', 'flex', 'flex-col', 'm-0', 'rounded-none', 'shadow-2xl');
        section.style.height = '';
        section.style.maxHeight = '';
        document.body.classList.remove('overflow-hidden');
        if (icon) icon.className = 'ph-bold ph-corners-out text-sm text-teal-600';
        if (text) text.innerText = 'Toàn Màn Hình';
        if (tableWrap) {
            tableWrap.classList.remove('flex-1', 'max-h-[calc(100vh-210px)]');
            if (section.id === 'mdo-modal-containers-section') {
                tableWrap.classList.add('max-h-80');
            } else {
                tableWrap.classList.add('max-h-[500px]');
            }
        }
    }
}
window.toggleMdoContainersTableExpand = toggleMdoContainersTableExpand;

document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape' && isMdoTableFullscreen) {
        toggleMdoContainersTableExpand();
    }
});
