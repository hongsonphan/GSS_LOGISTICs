"""H2 – Hợp đồng lao động và phụ lục. Trạng thái / điều khoản chỉ đổi qua các hàm ở đây.

Quy tắc an toàn cho tiền lương:
- Hợp đồng ĐANG HIỆU LỰC không sửa điều khoản kinh tế (lương, phụ cấp, ngày, cờ BHXH/thuế): muốn đổi phải lập phụ lục.
- Lương kỳ nào dùng điều khoản có hiệu lực tại cuối kỳ (hợp đồng + các phụ lục đến ngày đó).
"""
import datetime
import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.personnel.hr_service import HRError
from apps.personnel.models import ContractAppendix, ContractStatus, ContractType, LaborContract, TaxResidentType

_PREFIX = {ContractType.PROBATION: 'HDTV', ContractType.SEASONAL: 'HDKV'}
_MONEY = ('base_salary', 'insurance_salary', 'allowance_amount', 'subsidy_amount')
_ECONOMIC = _MONEY + ('probation_rate', 'is_social_insurance', 'is_taxable', 'is_union_member', 'tax_resident_type',
                      'start_date', 'end_date', 'contract_type', 'employee')
_FREE = ('job_title', 'working_address', 'notes')


def _dec(value, field, lo=Decimal('0'), hi=None):
    try:
        v = Decimal(str(value if value not in (None, '') else 0))
    except InvalidOperation:
        raise HRError(f'Giá trị "{field}" không hợp lệ.')
    if v < lo or (hi is not None and v > hi):
        raise HRError(f'Giá trị "{field}" phải trong khoảng {lo}–{hi if hi is not None else "∞"}.')
    return v


def next_number(contract_type, year):
    prefix = _PREFIX.get(contract_type, 'HDLD')
    seq = 0
    for num in LaborContract.all_objects.filter(contract_number__startswith=f'{prefix}.{year}.').values_list('contract_number', flat=True):
        m = re.search(r'\.(\d+)$', num)
        if m:
            seq = max(seq, int(m.group(1)))
    return f'{prefix}.{year}.{seq + 1:04d}'


def _clean(data, partial_update=False):
    out = dict(data)
    for f in _MONEY:
        if f in out or not partial_update:
            out[f] = _dec(out.get(f, 0), f)
    if 'probation_rate' in out or not partial_update:
        out['probation_rate'] = _dec(out.get('probation_rate', 100), 'probation_rate', Decimal('0'), Decimal('100'))
    if out.get('tax_resident_type') and out['tax_resident_type'] not in TaxResidentType.values:
        raise HRError('Loại cư trú thuế không hợp lệ.')
    if out.get('contract_type') and out['contract_type'] not in ContractType.values:
        raise HRError('Loại hợp đồng không hợp lệ.')
    return out


def _check_dates(ctype, start, end):
    if start is None:
        raise HRError('Cần nhập ngày bắt đầu hợp đồng.')
    if end is not None and end < start:
        raise HRError('Ngày hết hạn không được trước ngày bắt đầu.')
    if ctype in (ContractType.DEFINITE_TERM, ContractType.PROBATION, ContractType.SEASONAL) and end is None:
        raise HRError('Hợp đồng có thời hạn phải có ngày hết hạn.')
    if ctype == ContractType.INDEFINITE_TERM and end is not None:
        raise HRError('Hợp đồng không xác định thời hạn không có ngày hết hạn.')


def range_end(c):
    """Ngày cuối có hiệu lực của hợp đồng (None = vô thời hạn): ngày chấm dứt, hoặc gia hạn bằng phụ lục, hoặc ngày hết hạn."""
    if c.terminated_date:
        return c.terminated_date
    end = c.end_date
    for a in c.appendices.filter(is_deleted=False, new_end_date__isnull=False).order_by('effective_date', 'created_at'):
        end = a.new_end_date
    return end


@transaction.atomic
def create_contract(employee, data):
    d = _clean(data)
    ctype = d.get('contract_type') or ContractType.DEFINITE_TERM
    _check_dates(ctype, d.get('start_date'), d.get('end_date'))
    if _dec(d['base_salary'], 'base_salary') <= 0:
        raise HRError('Lương chính theo hợp đồng phải lớn hơn 0.')
    sign = d.get('sign_date') or timezone.localdate()
    number = (d.get('contract_number') or '').strip().upper() or next_number(ctype, sign.year)
    if LaborContract.all_objects.filter(contract_number=number).exists():
        raise HRError(f"Số hợp đồng '{number}' đã tồn tại.")
    fields = {k: d[k] for k in _ECONOMIC + _FREE + ('sign_date',) if k in d and k != 'employee'}
    fields.update(contract_type=ctype, sign_date=sign)
    return LaborContract.objects.create(employee=employee, contract_number=number, **fields)


@transaction.atomic
def update_contract(c, data):
    c = LaborContract.objects.select_for_update().get(pk=c.pk)
    d = _clean(data, partial_update=True)
    if c.status == ContractStatus.DRAFT:
        allowed = [k for k in _ECONOMIC + _FREE if k != 'employee']
    else:
        locked = [k for k in _ECONOMIC if k in d and k != 'employee' and str(getattr(c, k)) != str(d[k])]
        if locked:
            raise HRError('Hợp đồng đã có hiệu lực: không sửa điều khoản kinh tế/thời hạn, hãy lập phụ lục điều chỉnh.')
        allowed = list(_FREE)
    for k in allowed:
        if k in d:
            setattr(c, k, d[k])
    _check_dates(c.contract_type, c.start_date, c.end_date)
    if c.base_salary <= 0:
        raise HRError('Lương chính theo hợp đồng phải lớn hơn 0.')
    c.save()
    return c


def _overlaps(c, start, end):
    cs, ce = c.start_date, range_end(c)
    return cs <= (end or datetime.date.max) and (ce or datetime.date.max) >= start


@transaction.atomic
def activate(c):
    c = LaborContract.objects.select_for_update().get(pk=c.pk)
    if c.status != ContractStatus.DRAFT:
        raise HRError(f"Hợp đồng đang ở trạng thái '{c.get_status_display()}', không thể kích hoạt.")
    if not c.employee.is_active:
        raise HRError('Không ký hợp đồng cho nhân sự đã ngưng công tác.')
    for other in LaborContract.objects.filter(employee=c.employee, status=ContractStatus.ACTIVE).exclude(pk=c.pk):
        if _overlaps(other, c.start_date, c.end_date):
            raise HRError(f"Trùng thời gian với hợp đồng đang hiệu lực {other.contract_number}. Chấm dứt hợp đồng đó trước.")
    c.status = ContractStatus.ACTIVE
    c.save(update_fields=['status', 'updated_at'])
    return c


@transaction.atomic
def terminate(c, date, reason):
    c = LaborContract.objects.select_for_update().get(pk=c.pk)
    if c.status != ContractStatus.ACTIVE:
        raise HRError('Chỉ chấm dứt hợp đồng đang hiệu lực.')
    if date is None or date < c.start_date:
        raise HRError('Ngày chấm dứt không hợp lệ.')
    if not (reason or '').strip():
        raise HRError('Cần ghi lý do chấm dứt.')
    c.status = ContractStatus.TERMINATED
    c.terminated_date = date
    c.termination_reason = reason.strip()[:255]
    c.save(update_fields=['status', 'terminated_date', 'termination_reason', 'updated_at'])
    return c


def _used_in_closed_payroll(employee_id, from_date):
    from apps.personnel.models import PayrollSlip, PayrollStatus
    return PayrollSlip.objects.filter(employee_id=employee_id, period__to_date__gte=from_date,
                                      period__status__in=[PayrollStatus.LOCKED, PayrollStatus.PAID]).exists()


@transaction.atomic
def add_appendix(c, data):
    c = LaborContract.objects.select_for_update().get(pk=c.pk)
    if c.status != ContractStatus.ACTIVE:
        raise HRError('Chỉ lập phụ lục cho hợp đồng đang hiệu lực.')
    eff = data.get('effective_date')
    if eff is None or eff < c.start_date:
        raise HRError('Ngày hiệu lực phụ lục phải từ ngày bắt đầu hợp đồng trở đi.')
    end = range_end(c)
    if end is not None and eff > end:
        raise HRError('Ngày hiệu lực phụ lục sau ngày hết hạn hợp đồng.')
    if not (data.get('change_summary') or '').strip():
        raise HRError('Cần ghi nội dung điều chỉnh.')
    if _used_in_closed_payroll(c.employee_id, eff):
        raise HRError('Đã có bảng lương đã chốt từ ngày này: không lập phụ lục có hiệu lực lùi vào kỳ đã chốt.')
    fields = {}
    for f in ('new_base_salary', 'new_insurance_salary', 'new_allowance_amount', 'new_subsidy_amount'):
        if data.get(f) not in (None, ''):
            fields[f] = _dec(data[f], f)
    if data.get('new_probation_rate') not in (None, ''):
        fields['new_probation_rate'] = _dec(data['new_probation_rate'], 'new_probation_rate', Decimal('0'), Decimal('100'))
    if fields.get('new_base_salary') is not None and fields['new_base_salary'] <= 0:
        raise HRError('Lương chính mới phải lớn hơn 0.')
    if data.get('new_end_date'):
        if data['new_end_date'] < eff:
            raise HRError('Ngày hết hạn mới không được trước ngày hiệu lực.')
        fields['new_end_date'] = data['new_end_date']
    if (data.get('new_job_title') or '').strip():
        fields['new_job_title'] = data['new_job_title'].strip()[:100]
    if not [k for k in fields]:
        raise HRError('Phụ lục phải điều chỉnh ít nhất một điều khoản.')
    n = c.appendices.count() + 1
    number = f'{c.contract_number}.PL{n}'
    while ContractAppendix.all_objects.filter(appendix_number=number).exists():
        n += 1
        number = f'{c.contract_number}.PL{n}'
    return ContractAppendix.objects.create(contract=c, appendix_number=number, effective_date=eff,
                                           change_summary=data['change_summary'].strip(), **fields)


@transaction.atomic
def remove_appendix(a):
    if _used_in_closed_payroll(a.contract.employee_id, a.effective_date):
        raise HRError('Phụ lục đã được dùng trong bảng lương đã chốt: không xoá.')
    a.delete()


def terms_at(contract, on_date):
    """Điều khoản của hợp đồng tại một ngày = hợp đồng + các phụ lục có hiệu lực đến ngày đó (phụ lục sau ghi đè)."""
    t = dict(job_title=contract.job_title, base_salary=contract.base_salary, insurance_salary=contract.insurance_salary,
             allowance_amount=contract.allowance_amount, subsidy_amount=contract.subsidy_amount,
             probation_rate=contract.probation_rate, appendix=None)
    for a in contract.appendices.filter(is_deleted=False, effective_date__lte=on_date).order_by('effective_date', 'created_at'):
        for new, old in (('new_job_title', 'job_title'), ('new_base_salary', 'base_salary'),
                         ('new_insurance_salary', 'insurance_salary'), ('new_allowance_amount', 'allowance_amount'),
                         ('new_subsidy_amount', 'subsidy_amount'), ('new_probation_rate', 'probation_rate')):
            v = getattr(a, new)
            if v not in (None, ''):
                t[old] = v
        t['appendix'] = a
    t.update(is_social_insurance=contract.is_social_insurance, is_taxable=contract.is_taxable,
             is_union_member=contract.is_union_member, tax_resident_type=contract.tax_resident_type, contract=contract)
    return t


def terms_for_period(employee, from_date, to_date):
    """Điều khoản dùng tính lương kỳ [from_date, to_date]: hợp đồng hiệu lực chồng lên kỳ (ưu tiên hợp đồng bắt đầu muộn nhất)."""
    cands = [c for c in LaborContract.objects.filter(employee=employee, status__in=[ContractStatus.ACTIVE, ContractStatus.TERMINATED])
             if _overlaps(c, from_date, to_date)]
    if not cands:
        return None
    c = max(cands, key=lambda x: (x.start_date, x.created_at))
    end = range_end(c)
    return terms_at(c, min(to_date, end) if end else to_date)


def expiring(days=30, today=None):
    """Hợp đồng đang hiệu lực sắp hết hạn trong `days` ngày (và đã quá hạn nhưng chưa được xử lý)."""
    today = today or timezone.localdate()
    limit = today + datetime.timedelta(days=days)
    out = []
    for c in LaborContract.objects.filter(status=ContractStatus.ACTIVE).select_related('employee'):
        end = range_end(c)
        if end and end <= limit:
            out.append((c, end, (end - today).days))
    return sorted(out, key=lambda x: x[1])
