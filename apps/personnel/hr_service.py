"""Nghiệp vụ H5: nghỉ phép, tuyển dụng, tài sản cấp phát.

Trạng thái đơn nghỉ / ứng viên / tài sản chỉ đổi qua các hàm ở đây (không gán trực tiếp trong view).
"""
import datetime
from decimal import Decimal

from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from apps.personnel.models import (
    AssetAssignment, AssetStatus, Candidate, CandidateStage, CompanyAsset, JobOpening, JobOpeningStatus,
    LeaveRequest, LeaveStatus, LeaveType,
)


class HRError(Exception):
    """Lỗi nghiệp vụ nhân sự: thông điệp tiếng Việt, trả 400 cho người dùng."""


# ----------------------------------------------------------------------------- Nghỉ phép
def leave_days(start, end, half_day=False):
    if end < start:
        raise HRError('Ngày kết thúc không được trước ngày bắt đầu.')
    if half_day:
        if start != end:
            raise HRError('Nghỉ nửa ngày chỉ áp dụng khi bắt đầu và kết thúc cùng một ngày.')
        return Decimal('0.5')
    return Decimal((end - start).days + 1)


@transaction.atomic
def create_leave(employee, leave_type, start, end, half_day=False, reason=''):
    if leave_type not in LeaveType.values:
        raise HRError('Loại nghỉ không hợp lệ.')
    days = leave_days(start, end, half_day)
    if days > 60:
        raise HRError('Đơn nghỉ quá 60 ngày: vui lòng tách đơn hoặc liên hệ nhân sự.')
    overlap = LeaveRequest.objects.filter(
        employee=employee, status__in=[LeaveStatus.PENDING, LeaveStatus.APPROVED],
        start_date__lte=end, end_date__gte=start)
    if overlap.exists():
        raise HRError('Đã có đơn nghỉ (chờ duyệt hoặc đã duyệt) trùng khoảng thời gian này.')
    return LeaveRequest.objects.create(employee=employee, leave_type=leave_type, start_date=start, end_date=end,
                                       half_day=half_day, days=days, reason=(reason or '').strip())


@transaction.atomic
def review_leave(req, reviewer, action, note=''):
    req = LeaveRequest.objects.select_for_update().get(pk=req.pk)
    if req.status != LeaveStatus.PENDING:
        raise HRError(f"Đơn đang ở trạng thái '{req.get_status_display()}', không thể duyệt / từ chối.")
    if reviewer is not None and reviewer.pk == req.employee_id:
        raise HRError('Không thể tự duyệt đơn nghỉ của chính mình.')
    if action not in ('approve', 'reject'):
        raise HRError('Thao tác không hợp lệ.')
    if action == 'reject' and not (note or '').strip():
        raise HRError('Cần ghi lý do khi từ chối đơn.')
    req.status = LeaveStatus.APPROVED if action == 'approve' else LeaveStatus.REJECTED
    req.reviewed_by = reviewer
    req.reviewed_at = timezone.now()
    req.review_note = (note or '').strip()[:255]
    req.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'review_note', 'updated_at'])
    return req


@transaction.atomic
def cancel_leave(req, actor, is_hr=False):
    req = LeaveRequest.objects.select_for_update().get(pk=req.pk)
    own = actor is not None and actor.pk == req.employee_id
    if not (own or is_hr):
        raise HRError('Chỉ người tạo đơn hoặc nhân sự mới được huỷ đơn.')
    if req.status == LeaveStatus.PENDING:
        pass
    elif req.status == LeaveStatus.APPROVED:
        if not is_hr:
            raise HRError('Đơn đã duyệt: liên hệ nhân sự để huỷ.')
        if req.start_date < timezone.localdate():
            raise HRError('Đơn đã bắt đầu / đã qua: không thể huỷ.')
    else:
        raise HRError(f"Đơn đang ở trạng thái '{req.get_status_display()}', không thể huỷ.")
    req.status = LeaveStatus.CANCELLED
    req.save(update_fields=['status', 'updated_at'])
    return req


def leave_summary(year, employee=None):
    """Tổng ngày nghỉ ĐÃ DUYỆT trong năm theo nhân viên và loại nghỉ (đơn vắt qua năm tính theo ngày bắt đầu)."""
    qs = LeaveRequest.objects.filter(status=LeaveStatus.APPROVED, start_date__year=year)
    if employee is not None:
        qs = qs.filter(employee=employee)
    rows = qs.values('employee_id', 'employee__code', 'employee__full_name', 'leave_type').annotate(total=Sum('days'))
    out = {}
    for r in rows:
        e = out.setdefault(r['employee_id'], {'employee_id': r['employee_id'], 'code': r['employee__code'],
                                              'full_name': r['employee__full_name'], 'by_type': {}, 'total': Decimal('0')})
        e['by_type'][r['leave_type']] = r['total']
        e['total'] += r['total']
    return sorted(out.values(), key=lambda x: x['code'])


# ----------------------------------------------------------------------------- Tuyển dụng
_STAGE_ORDER = [CandidateStage.NEW, CandidateStage.SCREENING, CandidateStage.INTERVIEW, CandidateStage.OFFER, CandidateStage.HIRED]


@transaction.atomic
def move_candidate(candidate, stage):
    c = Candidate.objects.select_for_update().get(pk=candidate.pk)
    if stage not in CandidateStage.values:
        raise HRError('Giai đoạn không hợp lệ.')
    if c.stage in (CandidateStage.HIRED, CandidateStage.REJECTED):
        raise HRError(f"Ứng viên đã ở trạng thái '{c.get_stage_display()}', không đổi được nữa.")
    if stage != CandidateStage.REJECTED and _STAGE_ORDER.index(stage) < _STAGE_ORDER.index(c.stage):
        raise HRError('Không lùi giai đoạn tuyển dụng; nếu nhập sai hãy loại ứng viên và tạo lại.')
    if stage == CandidateStage.HIRED and c.stage != CandidateStage.OFFER:
        raise HRError("Chỉ ứng viên ở giai đoạn 'Đề nghị nhận việc' mới chuyển sang 'Đã nhận việc'.")
    c.stage = stage
    c.save(update_fields=['stage', 'updated_at'])
    return c


def set_opening_status(opening, status):
    if status not in JobOpeningStatus.values:
        raise HRError('Trạng thái vị trí không hợp lệ.')
    opening.status = status
    opening.closed_date = timezone.localdate() if status == JobOpeningStatus.CLOSED else None
    opening.save(update_fields=['status', 'closed_date', 'updated_at'])
    return opening


# ----------------------------------------------------------------------------- Tài sản cấp phát
@transaction.atomic
def assign_asset(asset, employee, assigned_date=None, condition=''):
    a = CompanyAsset.objects.select_for_update().get(pk=asset.pk)
    if a.status != AssetStatus.IN_STOCK:
        raise HRError(f"Tài sản '{a.code}' đang ở trạng thái '{a.get_status_display()}', không thể cấp phát.")
    if not employee.is_active:
        raise HRError('Không cấp phát cho nhân sự đã ngưng công tác.')
    a.status = AssetStatus.ASSIGNED
    a.save(update_fields=['status', 'updated_at'])
    return AssetAssignment.objects.create(asset=a, employee=employee, assigned_date=assigned_date or timezone.localdate(),
                                          condition_out=(condition or '').strip()[:255])


@transaction.atomic
def return_asset(asset, returned_date=None, condition='', lost=False):
    a = CompanyAsset.objects.select_for_update().get(pk=asset.pk)
    cur = AssetAssignment.objects.filter(asset=a, returned_date__isnull=True).first()
    if a.status != AssetStatus.ASSIGNED or cur is None:
        raise HRError(f"Tài sản '{a.code}' không đang được cấp phát.")
    day = returned_date or timezone.localdate()
    if day < cur.assigned_date:
        raise HRError('Ngày thu hồi không được trước ngày cấp phát.')
    cur.returned_date = day
    cur.condition_in = (condition or '').strip()[:255]
    cur.save(update_fields=['returned_date', 'condition_in', 'updated_at'])
    a.status = AssetStatus.LOST if lost else AssetStatus.IN_STOCK
    a.save(update_fields=['status', 'updated_at'])
    return cur


def employee_holds_assets(employee):
    return AssetAssignment.objects.filter(employee=employee, returned_date__isnull=True).exists()
