"""Máy trạng thái điều vận GSS: Nhận cont → Giao hàng → Hạ rỗng.

READY → ARRIVED_AT_PICKUP → LOADED_ON_VEHICLE* → ARRIVED_AT_DELIVERY → UNLOADED* → RETURNING_EMPTY → EMPTY_RETURNED*
(* cần ≥ 1 chứng từ của chặng tương ứng, tối đa 10 file/chặng).

- Chỉ đi tiến từng bước. Điều vận (nhân viên) được lùi/nhảy bước hoặc bỏ qua chứng từ, nhưng phải có lý do và được ghi vết.
- Tài xế (qua link/QR) chỉ đi tiến đúng bước kế tiếp và phải đủ chứng từ.
- Mỗi lần chuyển ghi `TrackingEventLog` cùng giao dịch và đồng bộ một chiều sang `TripStatus` cũ để báo cáo/kế toán chạy tiếp.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.dispatch.models import DispatchTrip, TripStatus

STEPS = ['READY', 'ARRIVED_AT_PICKUP', 'LOADED_ON_VEHICLE', 'ARRIVED_AT_DELIVERY', 'UNLOADED', 'RETURNING_EMPTY', 'EMPTY_RETURNED']
STEP_LABELS = {
    'READY': 'Đã Phát lệnh Điều độ', 'ARRIVED_AT_PICKUP': 'Đã đến nơi nhận', 'LOADED_ON_VEHICLE': 'Đã lên xe (đã nhận cont/hàng)',
    'ARRIVED_AT_DELIVERY': 'Đã đến nơi giao', 'UNLOADED': 'Đã hạ xe / giao xong', 'RETURNING_EMPTY': 'Đang đi hạ rỗng',
    'EMPTY_RETURNED': 'Đã hạ rỗng', 'CANCELLED': 'Đã hủy',
}
# Bước hoàn tất của chặng → chặng chứng từ bắt buộc
EVIDENCE_STAGE = {'LOADED_ON_VEHICLE': 'PICKUP', 'UNLOADED': 'DELIVERY', 'EMPTY_RETURNED': 'EMPTY_RETURN'}
STAGE_LABELS = {'PICKUP': 'Nhận cont/hàng', 'DELIVERY': 'Giao hàng', 'EMPTY_RETURN': 'Hạ rỗng'}
TIMESTAMP_FIELD = {
    'ARRIVED_AT_PICKUP': 'arrived_pickup_at', 'LOADED_ON_VEHICLE': 'loaded_at', 'ARRIVED_AT_DELIVERY': 'arrived_delivery_at',
    'UNLOADED': 'unloaded_at', 'RETURNING_EMPTY': 'empty_returning_at', 'EMPTY_RETURNED': 'empty_returned_at',
}
LEGACY_STATUS = {
    'READY': TripStatus.DRAFT, 'ARRIVED_AT_PICKUP': TripStatus.ACCEPTED, 'LOADED_ON_VEHICLE': TripStatus.CONTAINER_PICKED,
    'ARRIVED_AT_DELIVERY': TripStatus.AT_WAREHOUSE, 'UNLOADED': TripStatus.DELIVERED,
    'RETURNING_EMPTY': TripStatus.RETURNING_EMPTY, 'EMPTY_RETURNED': TripStatus.COMPLETED, 'CANCELLED': TripStatus.CANCELLED,
}
# Mốc tài chính theo 7 bước: ghi doanh thu/công nợ/bảng kê khách và quyết toán nhà xe ở bước 7 (đủ POD + EIR);
# quyết toán tài xế (mô hình đội xe nội bộ) được phép từ bước 5 (đã dỡ hàng, có POD).
REVENUE_STEP = 'EMPTY_RETURNED'
DRIVER_SETTLE_STEPS = ('UNLOADED', 'RETURNING_EMPTY', 'EMPTY_RETURNED')
MAX_FILES_PER_STAGE = 10
VENDOR_EDITABLE_STEPS = {'READY', 'ARRIVED_AT_PICKUP'}


def step_labels_for(shipment_type):
    """Chuẩn hóa nhãn các mốc trạng thái trực quan theo loại hàng (Nhập / Xuất / Nội địa)."""
    st = str(shipment_type or 'IMPORT').upper()
    if st == 'EXPORT':
        return {
            'READY': 'Đã Phát Lệnh',
            'ARRIVED_AT_PICKUP': 'Đến bãi lấy cont',
            'LOADED_ON_VEHICLE': 'Lấy Cont Rỗng',
            'ARRIVED_AT_DELIVERY': 'Đến Nhà máy',
            'UNLOADED': 'Đã đóng hàng',
            'RETURNING_EMPTY': 'Đang đi hạ cont',
            'EMPTY_RETURNED': 'Đã hạ Cont',
            'CANCELLED': 'Đã hủy',
        }
    elif st == 'DOMESTIC':
        return {
            'READY': 'Đã Phát Lệnh',
            'ARRIVED_AT_PICKUP': 'Đến nơi nhận',
            'LOADED_ON_VEHICLE': 'Đã nhận',
            'ARRIVED_AT_DELIVERY': 'Đến nơi giao',
            'UNLOADED': 'Đã giao',
            'RETURNING_EMPTY': 'Đang hoàn tất',
            'EMPTY_RETURNED': 'Đã hoàn tất',
            'CANCELLED': 'Đã hủy',
        }
    else:  # IMPORT
        return {
            'READY': 'Đã Phát Lệnh',
            'ARRIVED_AT_PICKUP': 'Đến cảng nhận',
            'LOADED_ON_VEHICLE': 'Đã nhận cont cảng',
            'ARRIVED_AT_DELIVERY': 'Đến kho',
            'UNLOADED': 'Đã giao',
            'RETURNING_EMPTY': 'Đang đi hạ rỗng',
            'EMPTY_RETURNED': 'Hạ rỗng',
            'CANCELLED': 'Đã hủy',
        }


# Loại chứng từ BẮT BUỘC của mỗi chặng (qua được bước khi có ít nhất 1 file loại này, chưa bị trả lại)
REQUIRED_DOC_TYPE = {'PICKUP': 'EIR_PICKUP', 'DELIVERY': 'POD', 'EMPTY_RETURN': 'EIR_DROPOFF'}
# Loại tài xế được chọn ở mỗi chặng (loại đầu tiên là loại bắt buộc); hóa đơn và file booking chỉ do văn phòng tải
STAGE_DOC_TYPES = {
    'PICKUP': ['EIR_PICKUP', 'SEAL_IMAGE', 'CONTAINER_CHECK', 'WEIGHT_TICKET'],
    'DELIVERY': ['POD', 'SEAL_IMAGE', 'WEIGHT_TICKET', 'INCIDENT_PHOTO'],
    'EMPTY_RETURN': ['EIR_DROPOFF', 'CONTAINER_CHECK', 'INCIDENT_PHOTO'],
}


def stage_total_count(trip, stage):
    """Tổng file của chặng (mọi loại, kể cả bị trả lại): dùng cho giới hạn tối đa mỗi chặng."""
    from apps.documents.models import TripDocument
    return TripDocument.objects.filter(trip=trip, workflow_stage=stage, is_deleted=False).exclude(file_path='').count()


def stage_file_count(trip, stage):
    """Số file ĐẠT YÊU CẦU của chặng: đúng loại bắt buộc và không bị trả lại (bị trả lại thì phải bổ sung)."""
    from apps.documents.models import TripDocument
    qs = TripDocument.objects.filter(trip=trip, workflow_stage=stage, is_deleted=False, reject_reason='').exclude(file_path='')
    required = REQUIRED_DOC_TYPE.get(stage)
    if required:
        qs = qs.filter(document_type=required)
    return qs.count()


def next_step(current):
    if current not in STEPS:
        return None
    i = STEPS.index(current)
    return STEPS[i + 1] if i + 1 < len(STEPS) else None


def available_action(trip):
    """Bước kế tiếp mà tài xế có thể bấm, kèm điều kiện còn thiếu (để giao diện hiển thị)."""
    nxt = next_step(trip.step_status)
    if not nxt:
        return None
    stage = EVIDENCE_STAGE.get(nxt)
    have = stage_file_count(trip, stage) if stage else None
    labels = step_labels_for(getattr(trip, 'shipment_type', 'IMPORT'))
    return {
        'to': nxt, 'label': labels.get(nxt, STEP_LABELS.get(nxt, nxt)), 'needs_files': bool(stage), 'stage': stage,
        'files': have, 'ready': (not stage) or have >= 1,
        'needs_container_number': nxt == 'LOADED_ON_VEHICLE' and not trip.container_number,
        'allows_swap': nxt == 'EMPTY_RETURNED',
    }


def _guards(trip, target):
    """Các chốt chặn bổ sung của module khác (hàng lẻ có Seal...). Ném ValidationError nếu chưa đạt."""
    from apps.qr_tracking import service as qr_service
    qr_service.guard_step(trip, target)


@transaction.atomic
def advance(trip, target, *, user=None, actor_label='', reason='', fields=None, swap=None, force=False, by_vendor=False):
    """Chuyển chuyến sang bước `target`. `user` có khi do nhân viên thao tác; `force` chỉ có hiệu lực với nhân viên.

    fields: {'container_number','seal_number'} bổ sung khi nhận cont. swap: {'new_number','reason'} khi hạ rỗng.
    """
    staff = bool(user is not None and getattr(user, 'is_authenticated', False))
    trip = DispatchTrip.objects.select_for_update().get(pk=trip.pk)
    cur = trip.step_status
    reason = (reason or '').strip()
    if target not in STEPS:
        raise ValidationError('Bước đích không hợp lệ.')
    if cur == 'CANCELLED':
        raise ValidationError('Chuyến đã hủy.')
    if target == cur:
        raise ValidationError('Chuyến đang ở bước này rồi.')
    ci, ti = STEPS.index(cur), STEPS.index(target)
    backward, skipping = ti < ci, ti > ci + 1
    if backward:
        raise ValidationError(f'Không được phép chuyển ngược lại trạng thái của bước trước (từ "{STEP_LABELS.get(cur, cur)}" về "{STEP_LABELS.get(target, target)}"). Hành trình vận chuyển chỉ được đi tiến theo đúng trình tự.')
    if skipping and not (staff and force):
        raise ValidationError('Phải đi lần lượt từng bước kế tiếp.')
    if skipping and staff and len(reason) < 5:
        raise ValidationError('Cần nhập lý do khi nhảy bước hoặc bỏ qua kiểm tra.')

    overridden = []
    if not backward:
        if fields:
            for key in ('container_number', 'seal_number'):
                val = (fields.get(key) or '').strip().upper()
                if val:
                    setattr(trip, key, val)
        stage = EVIDENCE_STAGE.get(target)
        if stage:
            n = stage_file_count(trip, stage)
            if n < 1:
                if staff and force:
                    overridden.append(f'bỏ qua chứng từ chặng {STAGE_LABELS[stage]}')
                elif by_vendor:
                    overridden.append(f'điều độ nhà xe cập nhật thay tài xế (bổ sung chứng từ chặng {STAGE_LABELS[stage]} sau)')
                elif staff and (trip.subcontractor_id or trip.vendor_allocation_id):
                    overridden.append(f'điều độ cập nhật thay tài xế vendor (bổ sung chứng từ chặng {STAGE_LABELS[stage]} sau)')
                else:
                    raise ValidationError(f'Phải đính kèm ít nhất 1 chứng từ chặng "{STAGE_LABELS[stage]}" (tối đa {MAX_FILES_PER_STAGE} file) trước khi chuyển bước.')
        if target == 'LOADED_ON_VEHICLE' and not (trip.container_number or '').strip():
            if (staff and force) or by_vendor:
                overridden.append('thiếu số container')
            else:
                raise ValidationError('Chưa có số container, hãy nhập số cont khi nhận hàng.')
        if not (staff and force):
            _guards(trip, target)
        if target == 'EMPTY_RETURNED':
            _apply_swap(trip, swap)

    now = timezone.now()
    if backward:
        for step in STEPS[ti + 1:]:
            if step in TIMESTAMP_FIELD:
                setattr(trip, TIMESTAMP_FIELD[step], None)
        if cur == 'EMPTY_RETURNED':  # mở lại chuyến đã hoàn tất: bỏ dấu hoàn tất và dữ liệu đổi vỏ / street-turn
            trip.actual_end_time = None
            trip.return_container_number, trip.is_container_swapped, trip.container_swap_reason = '', False, ''
            trip.is_street_turn, trip.street_turn_booking, trip.street_turn_reason = False, None, ''
    if target in TIMESTAMP_FIELD:
        setattr(trip, TIMESTAMP_FIELD[target], now)
    if target == 'ARRIVED_AT_PICKUP' and not trip.actual_start_time:
        trip.actual_start_time = now
    if target == 'EMPTY_RETURNED':
        trip.actual_end_time = now
    trip.step_status = target
    trip.status = LEGACY_STATUS[target]
    trip.save()

    from core.models import TrackingEventLog
    label = actor_label or (user.get_username() if staff else ('Điều độ nhà xe' if by_vendor else 'tài xế qua link/QR'))
    TrackingEventLog.objects.create(
        trip=trip, event_type=f'STEP_{target}', title=f'{STEP_LABELS[target]}',
        description=reason, event_time=now,
        metadata={'from': cur, 'to': target, 'by': label, 'backward': backward, 'overridden': overridden,
                  'swapped': trip.is_container_swapped, 'return_container_number': trip.return_container_number})
    if target in ('UNLOADED', 'EMPTY_RETURNED'):
        from apps.gss.legs import on_step  # trạng thái chặng (Leg) theo bước hành trình
        on_step(trip, target)
        try:
            from apps.gss.journey import auto_delivery_note_for_trip
            auto_delivery_note_for_trip(trip)
        except Exception:
            import logging
            logging.getLogger(__name__).warning('auto_delivery_note_for_trip failed for %s', trip.trip_code, exc_info=True)
    if target == 'EMPTY_RETURNED':
        from apps.gss.pricing import on_trip_completed  # tự áp biểu giá khi hoàn tất (lỗi chỉ ghi log)
        on_trip_completed(trip)
    return trip


def _apply_swap(trip, swap):
    """Đổi số cont khi hạ rỗng: giữ cả số lúc nhận/giao và số thực tế hạ rỗng; lý do bắt buộc."""
    swap = swap or {}
    new_no = (swap.get('new_number') or '').strip().upper().replace(' ', '')
    if not new_no or new_no == (trip.container_number or '').upper():
        trip.return_container_number, trip.is_container_swapped, trip.container_swap_reason = '', False, ''
        return
    why = (swap.get('reason') or '').strip()
    if len(why) < 3:
        raise ValidationError('Cần nhập lý do khi đổi số cont hạ rỗng.')
    from apps.dispatch.vendor_service import iso6346_valid
    if len(new_no) > 30:
        raise ValidationError('Số cont hạ rỗng quá dài.')
    in_use = DispatchTrip.objects.filter(is_deleted=False, container_number__iexact=new_no).exclude(pk=trip.pk) \
        .exclude(step_status__in=['EMPTY_RETURNED', 'CANCELLED']).first()
    if in_use:
        raise ValidationError(f'Số cont {new_no} đang dùng ở chuyến {in_use.trip_code}.')
    trip.return_container_number = new_no
    trip.is_container_swapped = True
    trip.container_swap_reason = why[:255]
    trip._swap_warning = None if iso6346_valid(new_no) else 'Số cont hạ rỗng không khớp số kiểm tra ISO 6346.'


def swap_label(trip):
    if trip.is_container_swapped and trip.return_container_number:
        return f'🔄 Đổi vỏ hạ: {trip.container_number} ➔ {trip.return_container_number}'
    return ''


def cancel(trip, *, user, reason):
    if not (user and user.is_authenticated):
        raise ValidationError('Chỉ nhân viên điều vận được hủy chuyến.')
    if len((reason or '').strip()) < 5:
        raise ValidationError('Cần nhập lý do hủy.')
    with transaction.atomic():
        trip = DispatchTrip.objects.select_for_update().get(pk=trip.pk)
        cur = trip.step_status
        if cur == 'CANCELLED':
            raise ValidationError('Chuyến đã hủy trước đó.')
        if cur in STEPS and STEPS.index(cur) >= STEPS.index('ARRIVED_AT_PICKUP'):
            raise ValidationError(f'Chuyến xe đã bắt đầu chạy ({STEP_LABELS.get(cur, cur)}), không thể hủy chuyến.')
        trip.step_status, trip.status = 'CANCELLED', TripStatus.CANCELLED
        trip.save()
        from core.models import TrackingEventLog
        TrackingEventLog.objects.create(trip=trip, event_type='STEP_CANCELLED', title='Hủy chuyến', description=reason,
                                        metadata={'by': user.get_username()})
        if trip.booking_order_id:
            # Hủy chuyến làm giảm số cont đã điều: đồng bộ tiến độ/trạng thái booking (về Chờ điều xe khi còn 0).
            from apps.dispatch.vendor_service import sync_booking_progress
            sync_booking_progress(trip.booking_order)
    return trip
