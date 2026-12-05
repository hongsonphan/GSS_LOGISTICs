// Thanh điều hành chuyến theo 7 bước GSS (nguồn: trip.workflow từ /api/trips/<mã>/, thao tác qua /api/gss/trips/<mã>/...).
// Trạng thái chỉ đổi ở máy chủ (gss_workflow); giao diện chỉ hiển thị bước kế tiếp và gửi yêu cầu.
let tripWorkflowBusy = false;

function renderTripWorkflowBar(trip) {
    const wf = trip && trip.workflow;
    const label = document.getElementById('dispatcher-next-step-label');
    const title = document.getElementById('dispatcher-next-action-title');
    const desc = document.getElementById('dispatcher-next-action-desc');
    const btns = document.getElementById('dispatcher-next-action-btns');
    if (!wf || !title || !btns) return;
    const esc = (v) => escapeHtml(String(v == null ? '' : v));
    const total = (trip.timeline || []).length || 7;
    const doneCount = (trip.timeline || []).filter(i => i.done).length;

    if (wf.cancelled) {
        if (label) label.innerText = 'Đã hủy';
        title.innerText = 'Chuyến đã hủy';
        if (desc) desc.innerText = 'Chuyến không còn được điều vận.';
        btns.innerHTML = '';
        return;
    }
    const act = wf.action;
    if (!act) {
        if (label) label.innerText = `Hoàn tất ${total}/${total}`;
        title.innerText = 'Đã hạ rỗng - chuyến hoàn tất';
        if (desc) desc.innerText = 'Mọi bước đã xong. Doanh thu, công nợ và bảng kê được ghi nhận theo bước này.';
        btns.innerHTML = '';
        return;
    }
    if (label) label.innerText = `Bước ${doneCount + 1}/${total}`;
    title.innerText = act.label;
    const parts = [];
    if (act.needs_files) parts.push(`Cần ít nhất 1 chứng từ "${esc(trip.timeline.find(i => i.code === act.to)?.stage_label || act.stage)}" (đã có ${act.files || 0}, tối đa ${wf.max_files} file).`);
    if (act.needs_container_number) parts.push('Chưa có số container, hãy nhập khi nhận hàng.');
    if (desc) desc.innerText = parts.join(' ') || 'Điều độ có thể xác nhận thay tài xế nếu tài xế báo qua điện thoại hoặc bộ đàm.';

    let html = '';
    if (act.needs_container_number) {
        html += '<input id="wf-container-number" type="text" maxlength="30" placeholder="Số container" class="px-3 py-2 rounded-xl border border-slate-300 text-xs font-mono uppercase w-40">';
    }
    if (act.allows_swap) {
        html += '<input id="wf-swap-number" type="text" maxlength="30" placeholder="Đổi số cont (nếu có)" class="px-3 py-2 rounded-xl border border-slate-300 text-xs font-mono uppercase w-40">'
            + '<input id="wf-swap-reason" type="text" maxlength="200" placeholder="Lý do đổi cont" class="px-3 py-2 rounded-xl border border-slate-300 text-xs w-44">';
    }
    if (act.needs_files) {
        html += `<label class="px-3.5 py-2 rounded-xl border border-teal-300 bg-teal-50 hover:bg-teal-100 text-teal-800 font-bold text-xs flex items-center gap-1.5 cursor-pointer font-heading">
            <i class="ph-bold ph-camera"></i> Tải chứng từ
            <input type="file" id="wf-upload" class="hidden" multiple accept="image/*,application/pdf" onchange="tripWorkflowUpload('${esc(act.stage)}', this)">
        </label>`;
    }
    html += `<button type="button" onclick="tripWorkflowAdvance('${esc(act.to)}')" class="px-4 py-2 rounded-xl bg-teal-700 hover:bg-teal-800 text-white font-bold text-xs flex items-center gap-1.5 shadow-xs transition-all cursor-pointer font-heading">
        <i class="ph-bold ph-check-circle"></i> Xác nhận: ${esc(act.label)}</button>`;
    btns.innerHTML = html;
}

async function tripWorkflowUpload(stage, input) {
    if (!currentActiveTripCode || !input.files.length || tripWorkflowBusy) return;
    tripWorkflowBusy = true;
    try {
        const fd = new FormData();
        fd.append('stage', stage);
        Array.from(input.files).forEach(f => fd.append('files', f));
        const res = await fetchWithAuth(`/api/gss/trips/${encodeURIComponent(currentActiveTripCode)}/attachments/`, { method: 'POST', body: fd });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            showToast('success', data.message || 'Đã tải chứng từ.');
            await viewTripDetail(currentActiveTripCode, false);
        } else {
            showToast('danger', data.message || data.error || 'Không tải được chứng từ.');
        }
    } catch (err) {
        console.error('tripWorkflowUpload', err);
        showToast('danger', 'Lỗi kết nối máy chủ');
    } finally {
        tripWorkflowBusy = false;
    }
}

async function tripWorkflowAdvance(to) {
    if (!currentActiveTripCode || tripWorkflowBusy) return;
    const body = { to };
    const cont = document.getElementById('wf-container-number');
    if (cont && cont.value.trim()) body.fields = { container_number: cont.value.trim() };
    const swapNo = document.getElementById('wf-swap-number');
    if (swapNo && swapNo.value.trim()) {
        body.swap = { new_number: swapNo.value.trim(), reason: (document.getElementById('wf-swap-reason')?.value || '').trim() };
    }
    tripWorkflowBusy = true;
    try {
        const res = await fetchWithAuth(`/api/gss/trips/${encodeURIComponent(currentActiveTripCode)}/step/`, { method: 'POST', body: JSON.stringify(body) });
        const data = await res.json().catch(() => ({}));
        if (res.ok && data.success) {
            showToast('success', data.message || 'Đã cập nhật bước.', 'Cập nhật tiến độ');
            if (data.warning) showToast('warning', data.warning);
            await viewTripDetail(currentActiveTripCode, false);
            if (typeof loadTripsData === 'function') loadTripsData();
        } else {
            showToast('danger', data.message || data.error || 'Không thể chuyển bước.');
        }
    } catch (err) {
        console.error('tripWorkflowAdvance', err);
        showToast('danger', 'Lỗi kết nối máy chủ');
    } finally {
        tripWorkflowBusy = false;
    }
}
window.tripWorkflowAdvance = tripWorkflowAdvance;
window.tripWorkflowUpload = tripWorkflowUpload;
