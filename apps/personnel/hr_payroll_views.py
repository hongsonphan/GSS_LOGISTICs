"""API H2–H4: hợp đồng lao động, chấm công, chính sách & bảng lương, cài đặt phép.
Khoá trong URL là public_id. Lương / hợp đồng / chấm công là dữ liệu nhạy cảm: mỗi nhóm có dòng quyền riêng."""
import datetime
from decimal import Decimal

from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core import access
from apps.personnel import attendance as att
from apps.personnel import contracts as ct
from apps.personnel import payroll as pr
from apps.personnel.hr_service import HRError
from apps.personnel.hr_views import _fail, _ok, _own_employee, module_permission
from apps.personnel.models import (
    ContractAppendix, Employee, HRSettings, LaborContract, LeaveRequest, LeaveStatus, PayrollPeriod, PayrollPolicy,
    PayrollSlip, PayrollSlipLine, PayrollStatus, TaxBracket,
)


def _date(value, field='ngày'):
    if value in (None, ''):
        return None
    try:
        return serializers.DateField().to_internal_value(value)
    except serializers.ValidationError:
        raise HRError(f'Giá trị {field} không hợp lệ.')


def _guard(fn):
    """Chuyển lỗi nghiệp vụ HRError thành phản hồi 400."""
    def wrapper(self, request, *a, **kw):
        try:
            return fn(self, request, *a, **kw)
        except HRError as e:
            return _fail(str(e))
    wrapper.__name__ = fn.__name__
    return wrapper


def _month(value):
    try:
        y, m = str(value).split('-')
        return int(y), int(m)
    except (ValueError, AttributeError):
        raise HRError('Tháng phải có dạng YYYY-MM.')


# ----------------------------------------------------------------------------- cài đặt & số dư phép
def leave_entitlement(emp, settings_row=None):
    if emp.annual_leave_days is not None:
        return emp.annual_leave_days
    row = settings_row or HRSettings.objects.first()
    return row.annual_leave_days if row else Decimal('12.0')


class HRSettingsAPIView(APIView):
    permission_classes = [module_permission('hr_policy')]

    def get(self, request):
        row = HRSettings.objects.first()
        return Response({'annual_leave_days': str(row.annual_leave_days if row else Decimal('12.0'))})

    @_guard
    def put(self, request):
        try:
            v = Decimal(str(request.data.get('annual_leave_days')))
        except Exception:
            raise HRError('Số ngày phép không hợp lệ.')
        if v < 0 or v > 60:
            raise HRError('Số ngày phép năm phải trong khoảng 0–60.')
        row = HRSettings.objects.first() or HRSettings()
        row.annual_leave_days = v
        row.save()
        return _ok('Đã lưu cài đặt ngày phép.', {'annual_leave_days': str(v)})


class LeaveBalanceAPIView(APIView):
    """Số dư phép năm: của chính mình; người có quyền Nghỉ phép (Xem) xem được của người khác (?employee_code=)."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        year = int(request.GET['year']) if request.GET.get('year', '').isdigit() else timezone.localdate().year
        emp = _own_employee(request.user)
        code = request.GET.get('employee_code')
        if code and (not emp or code.upper() != emp.code):
            if not access.can(request.user, 'hr_leave', 'view'):
                return _fail('Bạn chỉ xem được số dư phép của chính mình.', code=status.HTTP_403_FORBIDDEN)
            emp = Employee.objects.filter(code=code.upper()).first()
        if emp is None:
            return _fail('Không xác định được nhân sự.')
        qs = LeaveRequest.objects.filter(employee=emp, leave_type='ANNUAL', start_date__year=year)
        used = sum((x.days for x in qs.filter(status=LeaveStatus.APPROVED)), Decimal('0'))
        pending = sum((x.days for x in qs.filter(status=LeaveStatus.PENDING)), Decimal('0'))
        ent = leave_entitlement(emp)
        return Response({'year': year, 'employee_code': emp.code, 'entitlement': str(ent), 'used': str(used),
                         'pending': str(pending), 'remaining': str(ent - used)})


# ----------------------------------------------------------------------------- hợp đồng
class AppendixSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContractAppendix
        fields = ['public_id', 'appendix_number', 'effective_date', 'new_end_date', 'new_job_title', 'new_base_salary',
                  'new_insurance_salary', 'new_allowance_amount', 'new_subsidy_amount', 'new_probation_rate', 'change_summary']


class ContractSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.code', read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    type_label = serializers.CharField(source='get_contract_type_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    effective_end_date = serializers.SerializerMethodField()
    total_salary = serializers.SerializerMethodField()

    class Meta:
        model = LaborContract
        fields = ['public_id', 'contract_number', 'employee_code', 'employee_name', 'contract_type', 'type_label', 'status',
                  'status_label', 'job_title', 'working_address', 'sign_date', 'start_date', 'end_date', 'effective_end_date',
                  'base_salary', 'insurance_salary', 'allowance_amount', 'subsidy_amount', 'total_salary', 'probation_rate',
                  'is_social_insurance', 'is_taxable', 'is_union_member', 'tax_resident_type', 'terminated_date',
                  'termination_reason', 'notes']

    def get_effective_end_date(self, c):
        return ct.range_end(c)

    def get_total_salary(self, c):
        return c.base_salary + c.allowance_amount + c.subsidy_amount


def _contract_data(request):
    d = dict(request.data)
    for f in ('sign_date', 'start_date', 'end_date'):
        if f in d:
            d[f] = _date(d[f], f)
    return d


class ContractListCreateAPIView(APIView):
    permission_classes = [module_permission('hr_contract')]

    def get(self, request):
        qs = LaborContract.objects.select_related('employee')
        if request.GET.get('employee_code'):
            qs = qs.filter(employee__code=request.GET['employee_code'].upper())
        if request.GET.get('status'):
            qs = qs.filter(status=request.GET['status'])
        return Response({'results': ContractSerializer(qs, many=True).data, 'total': qs.count()})

    @_guard
    def post(self, request):
        emp = Employee.objects.filter(code=str(request.data.get('employee_code', '')).upper()).first()
        if not emp:
            raise HRError('Không tìm thấy nhân sự.')
        c = ct.create_contract(emp, _contract_data(request))
        return _ok('Đã tạo hợp đồng dự thảo.', ContractSerializer(c).data, status.HTTP_201_CREATED)


class ContractExpiringAPIView(APIView):
    permission_classes = [module_permission('hr_contract')]

    def get(self, request):
        days = int(request.GET['days']) if request.GET.get('days', '').isdigit() else 30
        rows = [{'public_id': str(c.public_id), 'contract_number': c.contract_number, 'employee_code': c.employee.code,
                 'employee_name': c.employee.full_name, 'end_date': end, 'days_left': left}
                for c, end, left in ct.expiring(days)]
        return Response({'results': rows, 'total': len(rows)})


class ContractDetailAPIView(APIView):
    permission_classes = [module_permission('hr_contract')]

    def _get(self, public_id):
        return get_object_or_404(LaborContract.objects.select_related('employee'), public_id=public_id)

    def get(self, request, public_id):
        c = self._get(public_id)
        return Response({'contract': ContractSerializer(c).data,
                         'appendices': AppendixSerializer(c.appendices.filter(is_deleted=False), many=True).data})

    @_guard
    def put(self, request, public_id):
        c = ct.update_contract(self._get(public_id), _contract_data(request))
        return _ok('Đã cập nhật hợp đồng.', ContractSerializer(c).data)

    @_guard
    def delete(self, request, public_id):
        c = self._get(public_id)
        if c.status != 'DRAFT':
            raise HRError('Chỉ xoá hợp đồng dự thảo; hợp đồng đã hiệu lực chỉ được chấm dứt.')
        c.delete()
        return _ok('Đã xoá hợp đồng dự thảo.')


class ContractActivateAPIView(APIView):
    permission_classes = [module_permission('hr_contract')]
    access_actions = {'POST': 'approve'}

    @_guard
    def post(self, request, public_id):
        c = ct.activate(get_object_or_404(LaborContract, public_id=public_id))
        return _ok('Hợp đồng đã có hiệu lực.', ContractSerializer(c).data)


class ContractTerminateAPIView(APIView):
    permission_classes = [module_permission('hr_contract')]
    access_actions = {'POST': 'approve'}

    @_guard
    def post(self, request, public_id):
        c = ct.terminate(get_object_or_404(LaborContract, public_id=public_id), _date(request.data.get('date')),
                         request.data.get('reason', ''))
        return _ok('Đã chấm dứt hợp đồng.', ContractSerializer(c).data)


class AppendixCreateAPIView(APIView):
    permission_classes = [module_permission('hr_contract')]
    access_actions = {'POST': 'create'}

    @_guard
    def post(self, request, public_id):
        d = dict(request.data)
        d['effective_date'] = _date(d.get('effective_date'), 'ngày hiệu lực')
        d['new_end_date'] = _date(d.get('new_end_date'), 'ngày hết hạn mới')
        a = ct.add_appendix(get_object_or_404(LaborContract, public_id=public_id), d)
        return _ok('Đã lập phụ lục.', AppendixSerializer(a).data, status.HTTP_201_CREATED)


class AppendixDetailAPIView(APIView):
    permission_classes = [module_permission('hr_contract')]

    @_guard
    def delete(self, request, public_id, appendix_id):
        a = get_object_or_404(ContractAppendix, public_id=appendix_id, contract__public_id=public_id)
        ct.remove_appendix(a)
        return _ok('Đã xoá phụ lục.')


# ----------------------------------------------------------------------------- chấm công
class AttendanceMonthAPIView(APIView):
    permission_classes = [module_permission('hr_attendance')]

    @_guard
    def get(self, request):
        y, m = _month(request.GET.get('month') or timezone.localdate().strftime('%Y-%m'))
        start, end = att.month_range(y, m)
        emps = Employee.objects.filter(is_active=True).order_by('code')
        if request.GET.get('department'):
            emps = emps.filter(department=request.GET['department'])
        emps = [e for e in emps if not (e.resign_date and e.resign_date < start) and not (e.join_date and e.join_date > end)]
        return Response(att.month_matrix(y, m, emps))


class AttendanceDayAPIView(APIView):
    permission_classes = [module_permission('hr_attendance')]
    access_actions = {'PUT': 'edit'}

    @_guard
    def put(self, request):
        emp = Employee.objects.filter(code=str(request.data.get('employee_code', '')).upper()).first()
        day = _date(request.data.get('date'))
        if not emp or day is None:
            raise HRError('Cần nhân sự và ngày chấm công hợp lệ.')
        code = (request.data.get('code') or '').strip()
        if code == '':
            att.clear_day(emp, day)
            return _ok('Đã xoá ô chấm công.')
        row = att.set_day(emp, day, code, request.data.get('overtime_hours') or 0, request.data.get('notes', ''))
        return _ok('Đã lưu chấm công.', {'code': row.code, 'overtime_hours': str(row.overtime_hours)})


class AttendanceAutofillAPIView(APIView):
    permission_classes = [module_permission('hr_attendance')]
    access_actions = {'POST': 'create'}

    @_guard
    def post(self, request):
        y, m = _month(request.data.get('month'))
        holidays = [_date(h) for h in (request.data.get('holidays') or [])]
        n = att.autofill(y, m, holidays)
        return _ok(f'Đã điền {n} ô chấm công còn trống (Chủ nhật bỏ trống; không ghi đè ô đã có).', {'created': n})


# ----------------------------------------------------------------------------- chính sách
class BracketSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxBracket
        fields = ['level', 'upper_bound', 'rate']


class PolicySerializer(serializers.ModelSerializer):
    brackets = BracketSerializer(many=True, read_only=True)
    confirmed_by_name = serializers.CharField(source='confirmed_by.username', read_only=True, default='')

    class Meta:
        model = PayrollPolicy
        fields = ['public_id', 'name', 'effective_date', 'standard_days', 'personal_relief', 'dependent_relief',
                  'max_insurance_salary', 'bhxh_employee', 'bhyt_employee', 'bhtn_employee', 'union_employee',
                  'bhxh_employer', 'bhyt_employer', 'bhtn_employer', 'union_employer', 'overtime_multiplier',
                  'casual_rate', 'casual_threshold', 'non_resident_rate', 'legal_basis', 'is_confirmed',
                  'confirmed_by_name', 'confirmed_at', 'brackets']
        read_only_fields = ['public_id', 'is_confirmed', 'confirmed_at']


def _parse_brackets(raw):
    out = []
    for b in raw or []:
        upper = b.get('upper_bound')
        out.append((None if upper in (None, '') else Decimal(str(upper)), Decimal(str(b.get('rate')))))
    pr.validate_brackets(out)
    return out


def _policy_in_use(policy):
    return PayrollPeriod.objects.filter(policy=policy, status__in=[PayrollStatus.LOCKED, PayrollStatus.PAID]).exists()


class PolicyListCreateAPIView(APIView):
    permission_classes = [module_permission('hr_policy')]

    def get(self, request):
        pr.ensure_default_policies()
        qs = PayrollPolicy.objects.prefetch_related('brackets')
        return Response({'results': PolicySerializer(qs, many=True).data})

    @_guard
    @transaction.atomic
    def post(self, request):
        s = PolicySerializer(data=request.data)
        if not s.is_valid():
            return _fail('Dữ liệu chính sách không hợp lệ.', s.errors)
        brackets = _parse_brackets(request.data.get('brackets'))
        if PayrollPolicy.objects.filter(effective_date=s.validated_data['effective_date']).exists():
            raise HRError('Đã có chính sách hiệu lực từ ngày này.')
        p = s.save()
        for i, (upper, rate) in enumerate(brackets, 1):
            TaxBracket.objects.create(policy=p, level=i, upper_bound=upper, rate=rate)
        return _ok('Đã thêm chính sách (chưa xác nhận).', PolicySerializer(p).data, status.HTTP_201_CREATED)


class PolicyDetailAPIView(APIView):
    permission_classes = [module_permission('hr_policy')]

    @_guard
    @transaction.atomic
    def put(self, request, public_id):
        p = get_object_or_404(PayrollPolicy, public_id=public_id)
        if _policy_in_use(p):
            raise HRError('Chính sách đã được dùng trong bảng lương đã chốt: không sửa, hãy thêm chính sách mới.')
        s = PolicySerializer(p, data=request.data, partial=True)
        if not s.is_valid():
            return _fail('Dữ liệu chính sách không hợp lệ.', s.errors)
        if 'brackets' in request.data:
            brackets = _parse_brackets(request.data['brackets'])
            p.brackets.all().delete()
            for i, (upper, rate) in enumerate(brackets, 1):
                TaxBracket.objects.create(policy=p, level=i, upper_bound=upper, rate=rate)
        p = s.save()
        p.is_confirmed, p.confirmed_by, p.confirmed_at = False, None, None  # sửa xong phải xác nhận lại
        p.save(update_fields=['is_confirmed', 'confirmed_by', 'confirmed_at', 'updated_at'])
        return _ok('Đã cập nhật chính sách; cần xác nhận lại.', PolicySerializer(p).data)


class PolicyConfirmAPIView(APIView):
    permission_classes = [module_permission('hr_policy')]
    access_actions = {'POST': 'approve'}

    def post(self, request, public_id):
        p = get_object_or_404(PayrollPolicy, public_id=public_id)
        p.is_confirmed, p.confirmed_by, p.confirmed_at = True, request.user, timezone.now()
        p.save(update_fields=['is_confirmed', 'confirmed_by', 'confirmed_at', 'updated_at'])
        return _ok('Đã xác nhận chính sách lương.', PolicySerializer(p).data)


# ----------------------------------------------------------------------------- bảng lương
class LineSerializer(serializers.ModelSerializer):
    class Meta:
        model = PayrollSlipLine
        fields = ['public_id', 'kind', 'name', 'amount', 'non_taxable_amount']


class SlipSerializer(serializers.ModelSerializer):
    lines = serializers.SerializerMethodField()

    class Meta:
        model = PayrollSlip
        exclude = ['id', 'company', 'period', 'employee', 'contract', 'is_deleted', 'deleted_at']

    def get_lines(self, s):
        return LineSerializer(s.lines.filter(is_deleted=False), many=True).data


class PeriodSerializer(serializers.ModelSerializer):
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    policy_name = serializers.CharField(source='policy.name', read_only=True, default='')
    policy_confirmed = serializers.BooleanField(source='policy.is_confirmed', read_only=True, default=False)

    class Meta:
        model = PayrollPeriod
        exclude = ['id', 'company', 'policy', 'is_deleted', 'deleted_at']


class PeriodListCreateAPIView(APIView):
    permission_classes = [module_permission('payroll')]

    def get(self, request):
        return Response({'results': PeriodSerializer(PayrollPeriod.objects.select_related('policy'), many=True).data})

    @_guard
    def post(self, request):
        y, m = _month(request.data.get('month'))
        p = pr.create_period(y, m)
        return _ok('Đã tạo kỳ lương.', PeriodSerializer(p).data, status.HTTP_201_CREATED)


class PeriodDetailAPIView(APIView):
    permission_classes = [module_permission('payroll')]

    def get(self, request, public_id):
        p = get_object_or_404(PayrollPeriod.objects.select_related('policy'), public_id=public_id)
        slips = PayrollSlip.objects.filter(period=p)
        return Response({'period': PeriodSerializer(p).data, 'slips': SlipSerializer(slips, many=True).data})

    @_guard
    def delete(self, request, public_id):
        p = get_object_or_404(PayrollPeriod, public_id=public_id)
        if p.status != PayrollStatus.DRAFT:
            raise HRError('Chỉ xoá kỳ lương còn Dự thảo.')
        for s in PayrollSlip.objects.filter(period=p):
            s.delete()
        p.delete()
        return _ok('Đã xoá kỳ lương dự thảo.')


class PeriodCalculateAPIView(APIView):
    permission_classes = [module_permission('payroll')]
    access_actions = {'POST': 'edit'}

    @_guard
    def post(self, request, public_id):
        p = get_object_or_404(PayrollPeriod, public_id=public_id)
        res = pr.calculate(p, bool(request.data.get('assume_full_attendance')))
        msg = f"Đã tính lương cho {res['period'].total_employees} nhân sự."
        if res['skipped_no_contract']:
            msg += ' Bỏ qua (chưa có hợp đồng hiệu lực): ' + ', '.join(res['skipped_no_contract'][:15]) + '.'
        return _ok(msg, PeriodSerializer(res['period']).data)


class PeriodStatusAPIView(APIView):
    permission_classes = [module_permission('payroll')]
    access_actions = {'POST': 'approve'}

    @_guard
    def post(self, request, public_id):
        p = get_object_or_404(PayrollPeriod, public_id=public_id)
        p = pr.change_status(p, request.data.get('status'), request.data.get('payment_method', ''), _date(request.data.get('paid_date')))
        return _ok(f'Kỳ lương chuyển sang "{p.get_status_display()}".', PeriodSerializer(p).data)


class PeriodBankExportAPIView(APIView):
    permission_classes = [module_permission('payroll')]

    @_guard
    def get(self, request, public_id):
        p = get_object_or_404(PayrollPeriod, public_id=public_id)
        resp = HttpResponse(pr.bank_export_csv(p), content_type='text/csv; charset=utf-8')
        resp['Content-Disposition'] = f'attachment; filename="chuyen-khoan-luong-{p.period_code}.csv"'
        return resp


class SlipDetailAPIView(APIView):
    permission_classes = [module_permission('payroll')]

    def get(self, request, public_id):
        s = get_object_or_404(PayrollSlip.objects.select_related('period'), public_id=public_id)
        return Response({'slip': SlipSerializer(s).data, 'period_code': s.period.period_code, 'period_status': s.period.status})


class SlipLineCreateAPIView(APIView):
    permission_classes = [module_permission('payroll')]
    access_actions = {'POST': 'edit'}

    @_guard
    def post(self, request, public_id):
        s = get_object_or_404(PayrollSlip, public_id=public_id)
        line = pr.add_line(s, request.data.get('kind'), request.data.get('name'), request.data.get('amount'),
                           request.data.get('non_taxable_amount') or 0)
        s.refresh_from_db()
        return _ok('Đã thêm khoản điều chỉnh.', {'line': LineSerializer(line).data, 'slip': SlipSerializer(s).data}, status.HTTP_201_CREATED)


class SlipLineDetailAPIView(APIView):
    permission_classes = [module_permission('payroll')]
    access_actions = {'DELETE': 'edit'}

    @_guard
    def delete(self, request, public_id, line_id):
        line = get_object_or_404(PayrollSlipLine, public_id=line_id, slip__public_id=public_id)
        pr.remove_line(line)
        return _ok('Đã xoá khoản điều chỉnh.')
