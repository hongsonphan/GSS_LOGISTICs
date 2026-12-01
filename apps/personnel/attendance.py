"""H3 – Chấm công theo ngày; tổng hợp công tháng làm căn cứ tính lương.

Ký hiệu: X (đủ công), X/2 (nửa công), CT (công tác), P (phép năm hưởng lương), L (lễ/tết hưởng lương),
Ro (nghỉ không lương), Om (nghỉ ốm, BHXH chi trả - doanh nghiệp không trả lương).
"""
import calendar
import datetime
from decimal import Decimal

from django.db import transaction

from apps.personnel.hr_service import HRError
from apps.personnel.models import DailyAttendance, Employee, LeaveRequest, LeaveStatus, PayrollPeriod, PayrollStatus

CODES = {
    'X': ('Đi làm đủ công', Decimal('1'), 'work'),
    'X/2': ('Nửa công', Decimal('0.5'), 'work'),
    'CT': ('Công tác', Decimal('1'), 'work'),
    'P': ('Phép năm hưởng lương', Decimal('1'), 'paid_leave'),
    'L': ('Lễ / tết hưởng lương', Decimal('1'), 'holiday'),
    'Ro': ('Nghỉ không lương', Decimal('0'), 'unpaid'),
    'Om': ('Nghỉ ốm (BHXH chi trả)', Decimal('0'), 'sick'),
}
_OT_OK = ('X', 'X/2', 'CT')
_LEAVE_CODE = {'ANNUAL': 'P', 'PERSONAL': 'P', 'UNPAID': 'Ro', 'SICK': 'Om', 'MATERNITY': 'Om', 'OTHER': 'Ro'}


def month_range(year, month):
    if not (1 <= month <= 12 and 2000 <= year <= 2100):
        raise HRError('Tháng không hợp lệ.')
    return datetime.date(year, month, 1), datetime.date(year, month, calendar.monthrange(year, month)[1])


def assert_open(day):
    """Không sửa công của ngày thuộc kỳ lương đã chốt / đã chi."""
    closed = PayrollPeriod.objects.filter(from_date__lte=day, to_date__gte=day,
                                          status__in=[PayrollStatus.LOCKED, PayrollStatus.PAID]).first()
    if closed:
        raise HRError(f'Ngày {day:%d/%m/%Y} thuộc kỳ lương {closed.period_code} đã chốt, không sửa chấm công.')


def _check_employee(emp, day):
    if emp.is_deleted:
        raise HRError('Nhân sự đã bị xoá.')
    if emp.join_date and day < emp.join_date:
        raise HRError(f'Ngày {day:%d/%m/%Y} trước ngày vào làm của nhân sự.')
    if emp.resign_date and day > emp.resign_date:
        raise HRError(f'Ngày {day:%d/%m/%Y} sau ngày thôi việc của nhân sự.')


@transaction.atomic
def set_day(emp, day, code, overtime=Decimal('0'), notes=''):
    if code not in CODES:
        raise HRError('Ký hiệu chấm công không hợp lệ.')
    ot = Decimal(str(overtime or 0))
    if ot < 0 or ot > 12:
        raise HRError('Giờ tăng ca phải trong khoảng 0–12 giờ/ngày.')
    if ot > 0 and code not in _OT_OK:
        raise HRError('Chỉ chấm tăng ca vào ngày có đi làm (X, X/2, CT).')
    assert_open(day)
    _check_employee(emp, day)
    row, _ = DailyAttendance.objects.update_or_create(
        employee=emp, work_date=day, defaults={'code': code, 'overtime_hours': ot, 'notes': (notes or '')[:255]})
    return row


@transaction.atomic
def clear_day(emp, day):
    assert_open(day)
    return DailyAttendance.objects.filter(employee=emp, work_date=day).delete()[0]


def summary(emp, from_date, to_date):
    rows = DailyAttendance.objects.filter(employee=emp, work_date__gte=from_date, work_date__lte=to_date)
    s = {'paid_days': Decimal('0'), 'work_days': Decimal('0'), 'paid_leave_days': Decimal('0'), 'holiday_days': Decimal('0'),
         'unpaid_days': Decimal('0'), 'sick_days': Decimal('0'), 'overtime_hours': Decimal('0'), 'days_recorded': 0}
    for r in rows:
        _label, weight, kind = CODES.get(r.code, ('', Decimal('0'), 'unpaid'))
        s['days_recorded'] += 1
        s['paid_days'] += weight
        s['overtime_hours'] += r.overtime_hours
        key = {'work': 'work_days', 'paid_leave': 'paid_leave_days', 'holiday': 'holiday_days',
               'unpaid': 'unpaid_days', 'sick': 'sick_days'}[kind]
        s[key] += weight if kind in ('work', 'paid_leave', 'holiday') else Decimal('1')
    return s


def month_matrix(year, month, employees):
    start, end = month_range(year, month)
    rows = {}
    for r in DailyAttendance.objects.filter(work_date__gte=start, work_date__lte=end, employee__in=employees):
        rows.setdefault(r.employee_id, {})[r.work_date.day] = {'code': r.code, 'ot': str(r.overtime_hours)}
    out = []
    for e in employees:
        days = rows.get(e.pk, {})
        s = {'paid_days': Decimal('0'), 'overtime_hours': Decimal('0')}
        for d in days.values():
            s['paid_days'] += CODES[d['code']][1] if d['code'] in CODES else 0
            s['overtime_hours'] += Decimal(d['ot'])
        out.append({'employee_code': e.code, 'employee_name': e.full_name, 'days': days,
                    'paid_days': str(s['paid_days']), 'overtime_hours': str(s['overtime_hours'])})
    return {'year': year, 'month': month, 'days_in_month': end.day, 'rows': out,
            'codes': [{'code': k, 'label': v[0], 'weight': str(v[1])} for k, v in CODES.items()],
            'locked': PayrollPeriod.objects.filter(from_date__lte=end, to_date__gte=start,
                                                   status__in=[PayrollStatus.LOCKED, PayrollStatus.PAID]).exists()}


@transaction.atomic
def autofill(year, month, holidays=(), employees=None):
    """Điền X cho ngày làm việc (thứ Hai–thứ Bảy) còn trống; ngày lễ điền L; ngày có đơn nghỉ đã duyệt điền theo loại nghỉ.
    Không ghi đè dòng đã có. Chủ nhật bỏ trống."""
    start, end = month_range(year, month)
    assert_open(start)
    assert_open(end)
    holidays = set(holidays)
    employees = employees if employees is not None else Employee.objects.filter(is_active=True)
    leaves = {}
    for lv in LeaveRequest.objects.filter(status=LeaveStatus.APPROVED, start_date__lte=end, end_date__gte=start, half_day=False):
        d = max(lv.start_date, start)
        while d <= min(lv.end_date, end):
            leaves[(lv.employee_id, d)] = _LEAVE_CODE.get(lv.leave_type, 'Ro')
            d += datetime.timedelta(days=1)
    created = 0
    for e in employees:
        have = set(DailyAttendance.objects.filter(employee=e, work_date__gte=start, work_date__lte=end).values_list('work_date', flat=True))
        d = start
        while d <= end:
            if d not in have and d.weekday() != 6:
                try:
                    _check_employee(e, d)
                except HRError:
                    d += datetime.timedelta(days=1)
                    continue
                code = leaves.get((e.pk, d)) or ('L' if d in holidays else 'X')
                DailyAttendance.objects.create(employee=e, work_date=d, code=code)
                created += 1
            d += datetime.timedelta(days=1)
    return created
