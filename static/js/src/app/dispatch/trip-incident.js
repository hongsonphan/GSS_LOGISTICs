// Báo sự cố hiện trường từ trang chi tiết chuyến (ghi vào nhật ký hành trình, không đổi bước điều vận).
function openSimIncidentModal() {
    const modal = document.getElementById('modal-sim-incident');
    if (modal) modal.classList.remove('hidden-view');
}

function closeSimIncidentModal() {
    const modal = document.getElementById('modal-sim-incident');
    if (modal) modal.classList.add('hidden-view');
}

async function submitSimIncident(e) {
    e.preventDefault();
    if (!currentActiveTripCode) return;

    const incType = document.getElementById('sim-inc-type')?.value;
    const incDesc = document.getElementById('sim-inc-desc')?.value;

    try {
        const res = await fetchWithAuth(`/api/trips/${currentActiveTripCode}/milestones/`, {
            method: 'POST',
            body: JSON.stringify({
                milestone: 'INCIDENT_REPORTED',
                notes: `[SỰ CỐ: ${incType}] ${incDesc}`
            })
        });
        const data = await res.json();
        if (res.ok && data.success) {
            closeSimIncidentModal();
            showToast('warning', 'Đã ghi nhận cảnh báo sự cố khẩn cấp và gửi thông báo tới Điều Độ!', 'Báo Sự Cố Thành Công');
            await viewTripDetail(currentActiveTripCode);
            if (typeof loadTripsData === 'function') {
                loadTripsData();
            }
        } else {
            showToast('danger', data.message || data.error || 'Không thể gửi báo cáo sự cố');
        }
    } catch (err) {
        console.error('Error submitting incident:', err);
        showToast('danger', 'Lỗi kết nối máy chủ');
    }
}
