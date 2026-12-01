"""H4 – Bảng lương: chính sách, tính phiếu lương, vòng đời kỳ lương, hạch toán sổ cái, file chuyển khoản.

Bất biến tiền (CLAUDE.md #3): mọi số tiền của phiếu do `compute_slip` tính một nơi, bằng Decimal, làm tròn từng khoản
đến đồng (ROUND_HALF_UP). Tổng kỳ = tổng phiếu (`refresh_totals`), không nhập tay.
Thực lĩnh = Thu nhập – BH người lao động – Đoàn phí – Thuế TNCN – Hoàn tạm ứng – Khấu trừ khác (KHÔNG chặn ở 0:
phiếu âm bị cảnh báo và không cho qua bước "Đã kiểm tra").
"""
import csv
import datetime
import io
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.utils import timezone

from apps.personnel import attendance as att
from apps.personnel import contracts
from apps.personnel.hr_service import HRError
from apps.personnel.models import (
    Employee, EmployeeDependent, PayrollPeriod, PayrollPolicy, PayrollSlip, PayrollSlipLine, PayrollStatus, SlipLineKind,
    TaxBracket, TaxResidentType,
)

ZERO = Decimal('0')
VALID_METHODS = ('BANK_TRANSFER', 'CASH')


def r0(value):
    return Decimal(value).quantize(Decimal('1'), rounding=ROUND_HALF_UP)


# ----------------------------------------------------------------------------- chính sách
_DEFAULT_BASIS = ("Mặc định tạo sẵn, CHƯA XÁC NHẬN: giảm trừ gia cảnh theo Nghị quyết 110/2025/UBTVQH15, tỷ lệ bảo hiểm theo Luật BHXH 2024, "
                  "trần = 20 × lương cơ sở 2.340.000 đ. Kế toán đối chiếu quy định hiện hành rồi bấm Xác nhận.")
_BRACKETS_7 = [(5_000_000, '0.05'), (10_000_000, '0.10'), (18_000_000, '0.15'), (32_000_000, '0.20'),
               (52_000_000, '0.25'), (80_000_000, '0.30'), (None, '0.35')]
_BRACKETS_5 = [(10_000_000, '0.05'), (30_000_000, '0.15'), (60_000_000, '0.25'), (100_000_000, '0.30'), (None, '0.35')]


def ensure_default_policies(company=None):
    """Tạo 2 chính sách mặc định (chưa xác nhận) nếu công ty chưa có chính sách nào."""
    if PayrollPolicy.objects.exists():
        return
    for eff, name, brackets in ((datetime.date(2026, 1, 1), 'Chính sách lương 2026 (biểu thuế 7 bậc)', _BRACKETS_7),
                                (datetime.date(2026, 7, 1), 'Chính sách lương từ 01/07/2026 (biểu thuế 5 bậc)', _BRACKETS_5)):
        p = PayrollPolicy.objects.create(
            name=name, effective_date=eff, standard_days=Decimal('26.0'), personal_relief=15_500_000,
            dependent_relief=6_200_000, max_insurance_salary=46_800_000, legal_basis=_DEFAULT_BASIS)
        for i, (upper, rate) in enumerate(brackets, 1):
            TaxBracket.objects.create(policy=p, level=i, upper_bound=upper, rate=Decimal(rate))


def policy_for(to_date):
    ensure_default_policies()
    p = PayrollPolicy.objects.filter(effective_date__lte=to_date).order_by('-effective_date').first()
    if p is None:
        raise HRError(f'Chưa có chính sách lương hiệu lực đến {to_date:%d/%m/%Y}. Thêm chính sách ở tab Chính sách lương.')
    return p


def validate_brackets(brackets):
    """brackets: [(upper|None, rate)] theo thứ tự bậc."""
    if not brackets:
        raise HRError('Biểu thuế phải có ít nhất một bậc.')
    prev = Decimal('0')
    for i, (upper, rate) in enumerate(brackets):
        if not (Decimal('0') <= Decimal(rate) <= Decimal('1')):
            raise HRError('Thuế suất phải trong khoảng 0–100%.')
        last = i == len(brackets) - 1
        if last and upper is not None:
            raise HRError('Bậc cuối cùng phải không giới hạn (để trống ngưỡng trên).')
        if not last:
            if upper is None or Decimal(upper) <= prev:
                raise HRError('Ngưỡng trên của các bậc phải tăng dần.')
            prev = Decimal(upper)


def progressive_tax(taxable, brackets):
    tax, lower = ZERO, ZERO
    for b in brackets:
        upper = b.upper_bound
        if taxable <= lower:
            break
        top = taxable if upper is None else min(taxable, upper)
        tax += (top - lower) * b.rate
        if upper is None or taxable <= upper:
            break
        lower = upper
    return r0(tax)


# ----------------------------------------------------------------------------- tính phiếu (hàm thuần)
def compute_slip(inp, policy, brackets):
    """inp: base_salary, insurance_salary, allowance, subsidy, probation_rate, is_si, is_taxable, is_union, resident,
    std_days, paid_days, ot_hours, dependents, earning_lines [(amount, non_taxable)], advance, other_deduction.
    Trả dict các cột tiền / công của PayrollSlip."""
    d = lambda k: Decimal(str(inp.get(k) or 0))
    base, std = d('base_salary'), d('std_days')
    if std <= 0:
        raise HRError('Số ngày công chuẩn phải lớn hơn 0.')
    prob = d('probation_rate') / Decimal('100')
    time_salary = r0(base * d('paid_days') * prob / std)
    mult = policy.overtime_multiplier
    ot_pay = r0(base / std / Decimal('8') * d('ot_hours') * mult)
    ot_exempt = r0(ot_pay * (mult - 1) / mult) if mult > 1 else ZERO
    extra = sum((Decimal(a) for a, _n in inp.get('earning_lines', [])), ZERO)
    extra_exempt = sum((min(Decimal(n), Decimal(a)) for a, n in inp.get('earning_lines', [])), ZERO)
    allowance, subsidy = d('allowance'), d('subsidy')
    gross = time_salary + ot_pay + allowance + subsidy + extra
    exempt = subsidy + ot_exempt + extra_exempt

    ins_base = ZERO
    if inp.get('is_si'):
        ins_base = d('insurance_salary') or base
        if policy.max_insurance_salary > 0:
            ins_base = min(ins_base, policy.max_insurance_salary)
    bhxh_e, bhyt_e, bhtn_e = (r0(ins_base * policy.bhxh_employee), r0(ins_base * policy.bhyt_employee), r0(ins_base * policy.bhtn_employee))
    bhxh_r, bhyt_r, bhtn_r = (r0(ins_base * policy.bhxh_employer), r0(ins_base * policy.bhyt_employer), r0(ins_base * policy.bhtn_employer))
    union_e = r0(ins_base * policy.union_employee) if inp.get('is_union') and ins_base > 0 else ZERO
    union_r = r0(ins_base * policy.union_employer)
    ins_emp = bhxh_e + bhyt_e + bhtn_e

    personal = dep_relief = taxable = pit = ZERO
    deps = int(inp.get('dependents') or 0)
    chargeable = max(ZERO, gross - exempt)
    if inp.get('is_taxable'):
        kind = inp.get('resident') or TaxResidentType.RESIDENT
        if kind == TaxResidentType.CASUAL_10:
            if chargeable >= policy.casual_threshold:
                taxable, pit = chargeable, r0(chargeable * policy.casual_rate)
        elif kind == TaxResidentType.NON_RESIDENT:
            taxable, pit = chargeable, r0(chargeable * policy.non_resident_rate)
        else:
            personal, dep_relief = policy.personal_relief, policy.dependent_relief * deps
            taxable = max(ZERO, chargeable - ins_emp - personal - dep_relief)
            pit = progressive_tax(taxable, brackets)

    advance, other = d('advance'), d('other_deduction')
    net = gross - ins_emp - union_e - pit - advance - other
    warnings = []
    if net < 0:
        warnings.append('Thực lĩnh âm: kiểm tra khoản trừ / công.')
    return dict(
        time_salary=time_salary, overtime_pay=ot_pay, extra_earnings=extra, gross_income=gross, insurance_base=ins_base,
        bhxh_employee=bhxh_e, bhyt_employee=bhyt_e, bhtn_employee=bhtn_e, union_employee=union_e,
        bhxh_employer=bhxh_r, bhyt_employer=bhyt_r, bhtn_employer=bhtn_r, union_employer=union_r,
        dependents_count=deps, personal_relief_amount=personal, dependent_relief_amount=dep_relief,
        exempt_income=exempt, taxable_income=taxable, pit_amount=pit, advance_deductions=advance, other_deductions=other,
        net_salary=net, _warnings=warnings)


def _line_inputs(slip):
    earn, adv, oth = [], ZERO, ZERO
    for ln in slip.lines.filter(is_deleted=False):
        if ln.kind == SlipLineKind.EARNING:
            earn.append((ln.amount, ln.non_taxable_amount))
        elif ln.kind == SlipLineKind.ADVANCE:
            adv += ln.amount
        else:
            oth += ln.amount
    return earn, adv, oth


def _apply(slip, policy, brackets):
    earn, adv, oth = _line_inputs(slip)
    out = compute_slip(dict(
        base_salary=slip.base_salary, insurance_salary=slip.insurance_salary, allowance=slip.allowance_amount,
        subsidy=slip.subsidy_amount, probation_rate=slip.probation_rate, is_si=slip.is_social_insurance,
        is_taxable=slip.is_taxable, is_union=slip.is_union_member, resident=slip.tax_resident_type,
        std_days=slip.standard_days, paid_days=slip.paid_days, ot_hours=slip.overtime_hours,
        dependents=slip.dependents_count or 0,
        earning_lines=earn, advance=adv, other_deduction=oth), policy, brackets)
    warnings = out.pop('_warnings')
    if not slip.bank_account:
        warnings.append('Chưa có số tài khoản ngân hàng.')
    for k, v in out.items():
        setattr(slip, k, v)
    slip.warnings = warnings


# ----------------------------------------------------------------------------- kỳ lương
def create_period(year, month):
    start, end = att.month_range(year, month)
    code = f'{year:04d}-{month:02d}'
    if PayrollPeriod.all_objects.filter(period_code=code).exists():
        raise HRError(f'Kỳ lương {code} đã tồn tại.')
    return PayrollPeriod.objects.create(period_code=code, name=f'Bảng lương tháng {month:02d}/{year}', from_date=start, to_date=end)


def _dependents(emp, from_d, to_d):
    from django.db.models import Q
    return EmployeeDependent.objects.filter(employee=emp, start_date__lte=to_d).filter(
        Q(end_date__isnull=True) | Q(end_date__gte=from_d)).count()


@transaction.atomic
def calculate(period, assume_full_attendance=False):
    period = PayrollPeriod.objects.select_for_update().get(pk=period.pk)
    if period.status != PayrollStatus.DRAFT:
        raise HRError(f"Kỳ lương đang ở trạng thái '{period.get_status_display()}': chỉ tính lại khi còn Dự thảo.")
    policy = policy_for(period.to_date)
    brackets = list(policy.brackets.all())
    if not brackets:
        raise HRError('Chính sách lương chưa có biểu thuế TNCN.')

    plan, no_contract, no_attendance = [], [], []
    for emp in Employee.objects.filter(is_active=True):
        if emp.join_date and emp.join_date > period.to_date or (emp.resign_date and emp.resign_date < period.from_date):
            continue
        terms = contracts.terms_for_period(emp, period.from_date, period.to_date)
        if terms is None:
            no_contract.append(emp.code)
            continue
        a = att.summary(emp, period.from_date, period.to_date)
        if a['days_recorded'] == 0:
            if not assume_full_attendance:
                no_attendance.append(emp.code)
                continue
            a['paid_days'], a['overtime_hours'] = policy.standard_days, ZERO
        plan.append((emp, terms, a))
    if no_attendance:
        raise HRError('Chưa chấm công tháng này cho: ' + ', '.join(no_attendance[:15]) +
                      ('…' if len(no_attendance) > 15 else '') + '. Hãy chấm công hoặc tính với tuỳ chọn "coi như đủ công".')

    keep = set()
    for emp, terms, a in plan:
        slip = PayrollSlip.all_objects.filter(period=period, employee=emp).first() or PayrollSlip(period=period, employee=emp)
        slip.is_deleted, slip.deleted_at = False, None
        slip.contract = terms['contract']
        slip.employee_code, slip.employee_name = emp.code, emp.full_name
        slip.department, slip.role = emp.department, emp.role
        slip.bank_account, slip.bank_name, slip.bank_beneficiary = emp.bank_account, emp.bank_name, emp.bank_beneficiary
        slip.base_salary, slip.insurance_salary = terms['base_salary'], terms['insurance_salary']
        slip.allowance_amount, slip.subsidy_amount = terms['allowance_amount'], terms['subsidy_amount']
        slip.probation_rate = terms['probation_rate']
        slip.is_social_insurance, slip.is_taxable, slip.is_union_member = terms['is_social_insurance'], terms['is_taxable'], terms['is_union_member']
        slip.tax_resident_type = terms['tax_resident_type']
        slip.standard_days, slip.paid_days, slip.overtime_hours = policy.standard_days, a['paid_days'], a['overtime_hours']
        slip.dependents_count = _dependents(emp, period.from_date, period.to_date)
        if slip.pk is None:
            slip.save()
        _apply(slip, policy, brackets)
        slip.save()
        keep.add(slip.pk)
    for slip in PayrollSlip.objects.filter(period=period).exclude(pk__in=keep):
        slip.delete()  # xoá mềm phiếu của người không còn thuộc kỳ
    period.policy = policy
    period.save(update_fields=['policy', 'updated_at'])
    refresh_totals(period)
    return {'period': period, 'skipped_no_contract': no_contract}


def refresh_totals(period):
    qs = PayrollSlip.objects.filter(period=period)
    s = lambda f: sum((getattr(x, f) for x in qs), ZERO)
    period.total_employees = qs.count()
    period.total_gross = s('gross_income')
    period.total_insurance_employee = s('bhxh_employee') + s('bhyt_employee') + s('bhtn_employee')
    period.total_union_employee = s('union_employee')
    period.total_insurance_employer = s('bhxh_employer') + s('bhyt_employer') + s('bhtn_employer')
    period.total_union_employer = s('union_employer')
    period.total_pit = s('pit_amount')
    period.total_deductions = s('advance_deductions') + s('other_deductions')
    period.total_net = s('net_salary')
    period.save(update_fields=['total_employees', 'total_gross', 'total_insurance_employee', 'total_union_employee',
                               'total_insurance_employer', 'total_union_employer', 'total_pit', 'total_deductions',
                               'total_net', 'updated_at'])


# ----------------------------------------------------------------------------- khoản điều chỉnh trên phiếu
@transaction.atomic
def add_line(slip, kind, name, amount, non_taxable=0):
    slip = PayrollSlip.objects.select_for_update().select_related('period').get(pk=slip.pk)
    if slip.period.status != PayrollStatus.DRAFT:
        raise HRError('Chỉ thêm khoản điều chỉnh khi kỳ lương còn Dự thảo.')
    if kind not in SlipLineKind.values:
        raise HRError('Loại khoản không hợp lệ.')
    if not (name or '').strip():
        raise HRError('Cần nhập tên khoản.')
    amount, non_taxable = Decimal(str(amount or 0)), Decimal(str(non_taxable or 0))
    if amount <= 0 or amount != amount.to_integral_value():
        raise HRError('Số tiền phải là số nguyên dương (đồng).')
    if kind != SlipLineKind.EARNING:
        non_taxable = ZERO
    if non_taxable < 0 or non_taxable > amount:
        raise HRError('Phần không chịu thuế phải từ 0 đến số tiền của khoản.')
    line = PayrollSlipLine.objects.create(slip=slip, kind=kind, name=name.strip()[:120], amount=amount, non_taxable_amount=non_taxable)
    _recompute_slip(slip)
    return line


@transaction.atomic
def remove_line(line):
    slip = PayrollSlip.objects.select_for_update().select_related('period').get(pk=line.slip_id)
    if slip.period.status != PayrollStatus.DRAFT:
        raise HRError('Chỉ xoá khoản điều chỉnh khi kỳ lương còn Dự thảo.')
    line.delete()
    _recompute_slip(slip)


def _recompute_slip(slip):
    period = slip.period
    policy = period.policy or policy_for(period.to_date)
    _apply(slip, policy, list(policy.brackets.all()))
    slip.save()
    refresh_totals(period)


# ----------------------------------------------------------------------------- vòng đời
_FLOW = {PayrollStatus.DRAFT: [PayrollStatus.REVIEWED], PayrollStatus.REVIEWED: [PayrollStatus.DRAFT, PayrollStatus.LOCKED],
         PayrollStatus.LOCKED: [PayrollStatus.REVIEWED, PayrollStatus.PAID], PayrollStatus.PAID: []}


@transaction.atomic
def change_status(period, new_status, payment_method='', paid_date=None):
    from apps.ledger import posting
    period = PayrollPeriod.objects.select_for_update().get(pk=period.pk)
    if new_status not in _FLOW.get(period.status, []):
        raise HRError(f"Không chuyển được từ '{period.get_status_display()}' sang '{PayrollStatus(new_status).label}'.")
    slips = list(PayrollSlip.objects.filter(period=period))
    if new_status == PayrollStatus.REVIEWED and period.status == PayrollStatus.DRAFT:
        if not slips:
            raise HRError('Kỳ lương chưa có phiếu: hãy bấm Tính lương trước.')
        bad = [s.employee_code for s in slips if s.net_salary < 0]
        if bad:
            raise HRError('Còn phiếu có thực lĩnh âm: ' + ', '.join(bad[:10]))
    if new_status == PayrollStatus.LOCKED:
        if not period.policy or not period.policy.is_confirmed:
            raise HRError('Chính sách lương áp dụng chưa được kế toán xác nhận: xác nhận ở tab Chính sách lương trước khi chốt sổ.')
        period.locked_at = timezone.now()
    if new_status == PayrollStatus.PAID:
        if payment_method not in VALID_METHODS:
            raise HRError('Chọn hình thức chi trả: chuyển khoản hoặc tiền mặt.')
        day = paid_date or timezone.localdate()
        if day < period.to_date:
            raise HRError('Ngày chi trả không được trước ngày cuối kỳ lương.')
        period.paid_at, period.payment_method = day, payment_method
        PayrollSlip.objects.filter(period=period).update(is_paid=True, payment_date=day, payment_method=payment_method)
    if new_status == PayrollStatus.REVIEWED and period.status == PayrollStatus.LOCKED:
        period.locked_at = None
    period.status = new_status
    period.save()
    # Sổ cái: bút toán chi phí lương khi chốt, bút toán chi trả khi trả (xoá khi mở lại)
    if new_status in (PayrollStatus.LOCKED, PayrollStatus.PAID):
        posting.post('payroll_accrual', period)
    if new_status == PayrollStatus.PAID:
        posting.post('payroll_payment', period)
    if new_status in (PayrollStatus.REVIEWED, PayrollStatus.DRAFT):
        posting.remove('payroll_accrual', period)
    return period


# ----------------------------------------------------------------------------- xuất file
def bank_export_csv(period):
    if period.status not in (PayrollStatus.LOCKED, PayrollStatus.PAID):
        raise HRError('Chỉ xuất file chuyển khoản khi kỳ lương đã chốt sổ.')
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['STT', 'Mã NV', 'Họ tên', 'Chủ tài khoản', 'Số tài khoản', 'Ngân hàng', 'Số tiền', 'Nội dung'])
    n = 0
    for s in PayrollSlip.objects.filter(period=period).order_by('employee_code'):
        if s.net_salary <= 0:
            continue
        n += 1
        w.writerow([n, s.employee_code, s.employee_name, s.bank_beneficiary or s.employee_name, s.bank_account, s.bank_name,
                    int(s.net_salary), f'Luong {period.period_code} {s.employee_code}'])
    return '﻿' + buf.getvalue()
