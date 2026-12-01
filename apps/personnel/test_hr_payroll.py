"""H2–H4 – Hợp đồng, chấm công, chính sách & bảng lương. Số tiền kiểm bằng số tính tay."""
import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from rest_framework.test import APIClient

from apps.ledger.models import JournalEntry
from apps.personnel import payroll as pr
from apps.personnel.models import (
    Department, Employee, EmployeeDependent, EmployeeRole, LaborContract, PayrollPeriod, PayrollPolicy, PayrollSlip,
    TaxBracket,
)
from core.models import Company, UserAccessOverride

User = get_user_model()
PW = 'pw-Test-12345'
BASE = '/api/personnel'
D = Decimal


def staff(name, role, phone, company=None, department=Department.DISPATCH, **extra):
    u = User.objects.create_user(name, password=PW, email=f'{name}@example.test')
    kw = {'company': company} if company is not None else {}
    emp = Employee.objects.create(user=u, code=name.upper()[:12], full_name=name, phone_number=phone,
                                  role=role, department=department, **kw, **extra)
    return u, emp


def api(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


# ----------------------------------------------------------------------------- công thức thuần (không DB)
class FakeBracket:
    def __init__(self, upper, rate):
        self.upper_bound, self.rate = (None if upper is None else D(upper)), D(rate)


def policy5():
    p = PayrollPolicy(standard_days=D('26'), personal_relief=D(15_500_000), dependent_relief=D(6_200_000),
                      max_insurance_salary=D(46_800_000), overtime_multiplier=D('1.5'), casual_rate=D('0.10'),
                      casual_threshold=D(2_000_000), non_resident_rate=D('0.20'),
                      bhxh_employee=D('0.08'), bhyt_employee=D('0.015'), bhtn_employee=D('0.01'), union_employee=D('0.01'),
                      bhxh_employer=D('0.175'), bhyt_employer=D('0.03'), bhtn_employer=D('0.01'), union_employer=D('0.02'))
    brackets = [FakeBracket(10_000_000, '0.05'), FakeBracket(30_000_000, '0.15'), FakeBracket(60_000_000, '0.25'),
                FakeBracket(100_000_000, '0.30'), FakeBracket(None, '0.35')]
    return p, brackets


def base_input(**kw):
    inp = dict(base_salary=20_000_000, insurance_salary=0, allowance=0, subsidy=0, probation_rate=100, is_si=True,
               is_taxable=True, is_union=False, resident='RESIDENT', std_days=26, paid_days=26, ot_hours=0,
               dependents=0, earning_lines=[], advance=0, other_deduction=0)
    inp.update(kw)
    return inp


class ComputeSlipTests(SimpleTestCase):
    def setUp(self):
        self.p, self.b = policy5()

    def calc(self, **kw):
        return pr.compute_slip(base_input(**kw), self.p, self.b)

    def test_below_threshold_no_tax(self):
        r = self.calc(allowance=1_000_000, subsidy=500_000, dependents=1)
        self.assertEqual(r['gross_income'], 21_500_000)
        self.assertEqual(r['exempt_income'], 500_000)
        self.assertEqual(r['bhxh_employee'] + r['bhyt_employee'] + r['bhtn_employee'], 2_100_000)
        self.assertEqual(r['taxable_income'], 0)
        self.assertEqual(r['pit_amount'], 0)
        self.assertEqual(r['net_salary'], 19_400_000)

    def test_progressive_tax_and_insurance_cap(self):
        r = self.calc(base_salary=60_000_000)
        self.assertEqual(r['insurance_base'], 46_800_000)  # trần
        self.assertEqual((r['bhxh_employee'], r['bhyt_employee'], r['bhtn_employee']), (3_744_000, 702_000, 468_000))
        self.assertEqual(r['taxable_income'], 39_586_000)
        self.assertEqual(r['pit_amount'], 5_896_500)  # 500.000 + 3.000.000 + 2.396.500
        self.assertEqual(r['net_salary'], 49_189_500)
        self.assertEqual((r['bhxh_employer'], r['bhyt_employer'], r['bhtn_employer'], r['union_employer']),
                         (8_190_000, 1_404_000, 468_000, 936_000))

    def test_net_identity_always_holds(self):
        for kw in (dict(base_salary=35_000_000, dependents=2, is_union=True),
                   dict(base_salary=9_999_999, paid_days=D('17.5'), ot_hours=D('7.5'), advance=300_000, other_deduction=12_345),
                   dict(base_salary=120_000_000, allowance=5_000_000, earning_lines=[(3_000_000, 1_000_000)])):
            r = self.calc(**kw)
            self.assertEqual(r['net_salary'], r['gross_income'] - r['bhxh_employee'] - r['bhyt_employee'] - r['bhtn_employee']
                             - r['union_employee'] - r['pit_amount'] - r['advance_deductions'] - r['other_deductions'])
            self.assertTrue(all(v == v.to_integral_value() for k, v in r.items() if isinstance(v, D)))  # toàn số nguyên đồng

    def test_probation_and_partial_month(self):
        r = self.calc(base_salary=10_000_000, probation_rate=85, paid_days=13)
        self.assertEqual(r['time_salary'], 4_250_000)

    def test_overtime_and_exempt_premium(self):
        r = self.calc(base_salary=26_000_000, ot_hours=10)
        self.assertEqual(r['overtime_pay'], 1_875_000)  # 125.000 đ/giờ × 10 × 1,5
        self.assertEqual(r['exempt_income'], 625_000)    # phần chênh so với giờ thường

    def test_casual_and_non_resident_flat_rates(self):
        r = self.calc(base_salary=5_000_000, is_si=False, resident='CASUAL_10')
        self.assertEqual((r['pit_amount'], r['net_salary']), (500_000, 4_500_000))
        r = self.calc(base_salary=1_900_000, is_si=False, resident='CASUAL_10')
        self.assertEqual(r['pit_amount'], 0)  # dưới ngưỡng
        r = self.calc(base_salary=10_000_000, is_si=False, resident='NON_RESIDENT')
        self.assertEqual(r['pit_amount'], 2_000_000)

    def test_not_taxable_and_no_insurance(self):
        r = self.calc(base_salary=80_000_000, is_taxable=False, is_si=False)
        self.assertEqual((r['pit_amount'], r['insurance_base'], r['net_salary']), (0, 0, 80_000_000))

    def test_negative_net_is_flagged_not_hidden(self):
        r = self.calc(base_salary=5_000_000, advance=9_000_000)
        self.assertLess(r['net_salary'], 0)
        self.assertTrue(r['_warnings'])

    def test_manual_lines_taxability(self):
        a = self.calc(base_salary=60_000_000)
        b = self.calc(base_salary=60_000_000, earning_lines=[(2_000_000, 0)])
        c = self.calc(base_salary=60_000_000, earning_lines=[(2_000_000, 2_000_000)])
        self.assertEqual(b['pit_amount'] - a['pit_amount'], 500_000)   # 2.000.000 × 25%
        self.assertEqual(c['pit_amount'], a['pit_amount'])             # phần không chịu thuế
        self.assertEqual(c['net_salary'] - a['net_salary'], 2_000_000)

    def test_bracket_validation(self):
        pr.validate_brackets([(10, '0.05'), (None, '0.1')])
        for bad in ([], [(10, '0.05')], [(10, '0.05'), (5, '0.1'), (None, '0.2')], [(None, '1.5')]):
            with self.assertRaises(Exception):
                pr.validate_brackets(bad)


# ----------------------------------------------------------------------------- tích hợp
class HRBase(TestCase):
    def setUp(self):
        self.boss, self.boss_emp = staff('gd_p', EmployeeRole.DIRECTOR, '0990000001', department=Department.MANAGEMENT)
        self.hr, self.hr_emp = staff('hr_p', EmployeeRole.LEAD_ADMIN_ACC, '0990000002', department=Department.HR)
        UserAccessOverride.objects.create(user=self.hr, groups=['hr'])
        self.plain, self.plain_emp = staff('dv_p', EmployeeRole.DISPATCHER, '0990000003')
        self.emp = Employee.objects.create(code='NV-P1', full_name='nhan vien p1', phone_number='0990000010',
                                           department=Department.SALES, role=EmployeeRole.SALESMAN,
                                           bank_account='111', bank_name='VCB', join_date=datetime.date(2026, 1, 1))
        self.c = api(self.hr)

    def contract(self, emp=None, **kw):
        body = {'employee_code': (emp or self.emp).code, 'contract_type': 'DEFINITE_TERM', 'start_date': '2026-01-01',
                'end_date': '2027-12-31', 'base_salary': 20_000_000, 'allowance_amount': 1_000_000, 'subsidy_amount': 500_000}
        body.update(kw)
        r = self.c.post(f'{BASE}/contracts/', body, format='json')
        return r

    def active_contract(self, emp=None, **kw):
        r = self.contract(emp, **kw)
        assert r.status_code == 201, r.content
        pid = r.json()['data']['public_id']
        a = self.c.post(f'{BASE}/contracts/{pid}/activate/', {}, format='json')
        assert a.status_code == 200, a.content
        return pid


class ContractTests(HRBase):
    def test_permission_gate(self):
        self.assertEqual(api(self.plain).get(f'{BASE}/contracts/').status_code, 403)
        self.assertEqual(api(self.plain).get(f'{BASE}/payroll-periods/').status_code, 403)
        self.assertEqual(api(self.plain).get(f'{BASE}/attendance/').status_code, 403)
        self.assertEqual(api(self.plain).get(f'{BASE}/payroll-policies/').status_code, 403)

    def test_create_numbering_and_validation(self):
        r = self.contract()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()['data']['contract_number'].startswith('HDLD.'))
        self.assertTrue(r.json()['data']['contract_number'].endswith('.0001'))
        self.assertEqual(r.json()['data']['status'], 'DRAFT')
        probation = self.contract(contract_type='PROBATION', end_date='2026-03-01')
        self.assertTrue(probation.json()['data']['contract_number'].startswith('HDTV.'))
        self.assertEqual(self.contract(end_date=None).status_code, 400)                       # có thời hạn phải có ngày hết hạn
        self.assertEqual(self.contract(contract_type='INDEFINITE_TERM').status_code, 400)       # vô thời hạn không có ngày hết hạn
        self.assertEqual(self.contract(end_date='2025-01-01').status_code, 400)
        self.assertEqual(self.contract(base_salary=0).status_code, 400)
        self.assertEqual(self.contract(base_salary=-5).status_code, 400)
        self.assertEqual(self.contract(probation_rate=150).status_code, 400)
        self.assertEqual(self.contract(employee_code='KHONG-CO').status_code, 400)

    def test_active_contract_economic_terms_locked_use_appendix(self):
        pid = self.active_contract()
        self.assertEqual(self.c.put(f'{BASE}/contracts/{pid}/', {'base_salary': 30_000_000}, format='json').status_code, 400)
        self.assertEqual(self.c.put(f'{BASE}/contracts/{pid}/', {'notes': 'ghi chú'}, format='json').status_code, 200)
        self.assertEqual(self.c.delete(f'{BASE}/contracts/{pid}/').status_code, 400)  # chỉ xoá bản dự thảo

    def test_overlapping_active_contract_rejected(self):
        self.active_contract()
        pid2 = self.contract(start_date='2026-06-01', end_date='2026-12-31').json()['data']['public_id']
        self.assertEqual(self.c.post(f'{BASE}/contracts/{pid2}/activate/', {}, format='json').status_code, 400)

    def test_appendix_changes_terms_from_effective_date(self):
        from apps.personnel import contracts as ct
        pid = self.active_contract()
        r = self.c.post(f'{BASE}/contracts/{pid}/appendices/', {'effective_date': '2026-07-01', 'new_base_salary': 25_000_000,
                                                                 'change_summary': 'Tăng lương'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()['data']['appendix_number'].endswith('.PL1'))
        self.assertEqual(self.c.post(f'{BASE}/contracts/{pid}/appendices/', {'effective_date': '2026-08-01', 'change_summary': 'x'},
                                     format='json').status_code, 400)  # phải đổi ít nhất một điều khoản
        t_jun = ct.terms_for_period(self.emp, datetime.date(2026, 6, 1), datetime.date(2026, 6, 30))
        t_aug = ct.terms_for_period(self.emp, datetime.date(2026, 8, 1), datetime.date(2026, 8, 31))
        self.assertEqual((t_jun['base_salary'], t_aug['base_salary']), (20_000_000, 25_000_000))

    def test_terminate_needs_reason_and_ends_range(self):
        pid = self.active_contract()
        self.assertEqual(self.c.post(f'{BASE}/contracts/{pid}/terminate/', {'date': '2026-09-30'}, format='json').status_code, 400)
        r = self.c.post(f'{BASE}/contracts/{pid}/terminate/', {'date': '2026-09-30', 'reason': 'Nghỉ việc'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['data']['effective_end_date'], '2026-09-30')
        # sau khi chấm dứt có thể ký hợp đồng mới nối tiếp
        self.assertEqual(self.contract(start_date='2026-10-01', end_date='2027-09-30').status_code, 201)

    def test_expiring_list(self):
        today = datetime.date.today()
        self.active_contract(start_date=(today - datetime.timedelta(days=300)).isoformat(),
                             end_date=(today + datetime.timedelta(days=10)).isoformat())
        rows = self.c.get(f'{BASE}/contracts/expiring/').json()['results']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['days_left'], 10)

    def test_other_company_isolated(self):
        pid = self.active_contract()
        other = Company.objects.create(code='B_CT', name='Công ty B')
        boss_b, _ = staff('gd_b_p', EmployeeRole.DIRECTOR, '0990000099', company=other, department=Department.MANAGEMENT)
        cb = api(boss_b)
        self.assertEqual(cb.get(f'{BASE}/contracts/').json()['total'], 0)
        self.assertEqual(cb.get(f'{BASE}/contracts/{pid}/').status_code, 404)
        self.assertEqual(cb.post(f'{BASE}/contracts/{pid}/terminate/', {'date': '2026-09-30', 'reason': 'x'}, format='json').status_code, 404)


class AttendanceTests(HRBase):
    def put(self, day, code, **kw):
        return self.c.put(f'{BASE}/attendance/day/', {'employee_code': self.emp.code, 'date': day, 'code': code, **kw}, format='json')

    def test_set_clear_and_summary(self):
        self.assertEqual(self.put('2026-10-05', 'X').status_code, 200)
        self.assertEqual(self.put('2026-10-06', 'X/2').status_code, 200)
        self.assertEqual(self.put('2026-10-07', 'P').status_code, 200)
        self.assertEqual(self.put('2026-10-08', 'Ro').status_code, 200)
        self.assertEqual(self.put('2026-10-09', 'X', overtime_hours=3).status_code, 200)
        m = self.c.get(f'{BASE}/attendance/?month=2026-10').json()
        row = next(r for r in m['rows'] if r['employee_code'] == self.emp.code)
        self.assertEqual(row['paid_days'], '3.5')  # 1 + 0.5 + 1 + 0 + 1
        self.assertEqual(row['overtime_hours'], '3.0')
        self.assertEqual(self.put('2026-10-08', '').status_code, 200)  # xoá ô
        row = next(r for r in self.c.get(f'{BASE}/attendance/?month=2026-10').json()['rows'] if r['employee_code'] == self.emp.code)
        self.assertNotIn('8', row['days'])

    def test_validation(self):
        self.assertEqual(self.put('2026-10-05', 'ZZ').status_code, 400)
        self.assertEqual(self.put('2026-10-05', 'X', overtime_hours=13).status_code, 400)
        self.assertEqual(self.put('2026-10-05', 'P', overtime_hours=2).status_code, 400)  # tăng ca phải là ngày đi làm
        self.assertEqual(self.put('2025-12-31', 'X').status_code, 400)                   # trước ngày vào làm
        self.assertEqual(self.put('không-phải-ngày', 'X').status_code, 400)

    def test_autofill_skips_sundays_uses_holidays_and_approved_leave_and_no_overwrite(self):
        from apps.personnel.hr_service import create_leave, review_leave
        self.put('2026-10-01', 'CT')
        lv = create_leave(self.emp, 'ANNUAL', datetime.date(2026, 10, 5), datetime.date(2026, 10, 6))
        review_leave(lv, self.hr_emp, 'approve')
        r = self.c.post(f'{BASE}/attendance/autofill/', {'month': '2026-10', 'holidays': ['2026-10-02']}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        days = next(x for x in self.c.get(f'{BASE}/attendance/?month=2026-10').json()['rows'] if x['employee_code'] == self.emp.code)['days']
        self.assertEqual(days['1']['code'], 'CT')       # không ghi đè
        self.assertEqual(days['2']['code'], 'L')        # ngày lễ
        self.assertEqual(days['5']['code'], 'P')        # đơn nghỉ phép đã duyệt
        self.assertNotIn('4', days)                     # 04/10/2026 là Chủ nhật
        self.assertEqual(days['3']['code'], 'X')

    def test_other_company_cannot_edit(self):
        other = Company.objects.create(code='B_AT', name='Công ty B')
        boss_b, _ = staff('gd_b_a2', EmployeeRole.DIRECTOR, '0990000098', company=other, department=Department.MANAGEMENT)
        r = api(boss_b).put(f'{BASE}/attendance/day/', {'employee_code': self.emp.code, 'date': '2026-10-05', 'code': 'X'}, format='json')
        self.assertEqual(r.status_code, 400)  # không thấy nhân sự công ty khác


class PayrollFlowTests(HRBase):
    def setUp(self):
        super().setUp()
        self.active_contract()  # lương 20tr, phụ cấp 1tr, trợ cấp 500k
        EmployeeDependent.objects.create(employee=self.emp, full_name='con', relationship='CHILD', start_date=datetime.date(2026, 1, 1))
        for d in range(1, 32):
            day = datetime.date(2026, 10, d)
            if day.weekday() != 6:
                self.c.put(f'{BASE}/attendance/day/', {'employee_code': self.emp.code, 'date': day.isoformat(), 'code': 'X'}, format='json')
        r = self.c.post(f'{BASE}/payroll-periods/', {'month': '2026-10'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.period = r.json()['data']['period_code'], r.json()['data']['public_id']

    @property
    def pid(self):
        return self.period[1]

    def calculate(self, **kw):
        return self.c.post(f'{BASE}/payroll-periods/{self.pid}/calculate/', kw, format='json')

    def status(self, new, **kw):
        return self.c.post(f'{BASE}/payroll-periods/{self.pid}/status/', {'status': new, **kw}, format='json')

    def slip(self):
        return self.c.get(f'{BASE}/payroll-periods/{self.pid}/').json()['slips']

    def confirm_policy(self):
        for p in self.c.get(f'{BASE}/payroll-policies/').json()['results']:
            self.assertEqual(self.c.post(f'{BASE}/payroll-policies/{p["public_id"]}/confirm/', {}, format='json').status_code, 200)

    def test_default_policies_seeded_unconfirmed_with_valid_brackets(self):
        pols = self.c.get(f'{BASE}/payroll-policies/').json()['results']
        self.assertEqual(len(pols), 2)
        self.assertTrue(all(not p['is_confirmed'] for p in pols))
        self.assertEqual(sorted(len(p['brackets']) for p in pols), [5, 7])

    def test_calculate_matches_hand_numbers_and_period_totals(self):
        r = self.calculate()
        self.assertEqual(r.status_code, 200, r.content)
        s = self.slip()
        self.assertEqual(len(s), 1)
        s = s[0]
        # 27 ngày làm (Thứ Hai–Thứ Bảy) / chuẩn 26: lương theo công thực tế = 20.000.000 × 27 / 26
        self.assertEqual(Decimal(s['paid_days']), 27)
        self.assertEqual(Decimal(s['time_salary']), Decimal('20769231'))
        self.assertEqual(Decimal(s['gross_income']), Decimal('20769231') + 1_000_000 + 500_000)
        self.assertEqual(s['dependents_count'], 1)
        net = (Decimal(s['gross_income']) - Decimal(s['bhxh_employee']) - Decimal(s['bhyt_employee']) - Decimal(s['bhtn_employee'])
               - Decimal(s['pit_amount']) - Decimal(s['advance_deductions']) - Decimal(s['other_deductions']))
        self.assertEqual(Decimal(s['net_salary']), net)
        per = self.c.get(f'{BASE}/payroll-periods/{self.pid}/').json()['period']
        self.assertEqual(Decimal(per['total_net']), Decimal(s['net_salary']))
        self.assertEqual(Decimal(per['total_gross']), Decimal(s['gross_income']))

    def test_missing_attendance_blocks_unless_explicit(self):
        e2 = Employee.objects.create(code='NV-P2', full_name='nv p2', phone_number='0990000011', department=Department.SALES,
                                     role=EmployeeRole.SALESMAN, join_date=datetime.date(2026, 1, 1))
        self.active_contract(e2)
        r = self.calculate()
        self.assertEqual(r.status_code, 400)
        self.assertIn('NV-P2', r.json()['message'])
        self.assertEqual(self.c.get(f'{BASE}/payroll-periods/{self.pid}/').json()['slips'], [])  # không tính nửa chừng
        self.assertEqual(self.calculate(assume_full_attendance=True).status_code, 200)
        self.assertEqual(len(self.slip()), 2)

    def test_employee_without_contract_is_skipped_with_notice(self):
        Employee.objects.create(code='NV-P3', full_name='nv p3', phone_number='0990000012', department=Department.SALES,
                                role=EmployeeRole.SALESMAN, join_date=datetime.date(2026, 1, 1))
        r = self.calculate()
        self.assertEqual(r.status_code, 200)
        self.assertIn('NV-P3', r.json()['message'])
        self.assertEqual(len(self.slip()), 1)

    def test_adjustment_lines_recompute_and_only_in_draft(self):
        self.calculate()
        slip = self.slip()[0]
        sid = PayrollSlip.objects.get().public_id
        r = self.c.post(f'{BASE}/payroll-slips/{sid}/lines/', {'kind': 'EARNING', 'name': 'Thưởng', 'amount': 1_000_000}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        after = r.json()['data']['slip']
        self.assertEqual(Decimal(after['gross_income']) - Decimal(slip['gross_income']), 1_000_000)
        for bad in ({'kind': 'EARNING', 'name': 'x', 'amount': 0}, {'kind': 'EARNING', 'name': 'x', 'amount': -5},
                    {'kind': 'EARNING', 'name': 'x', 'amount': 100, 'non_taxable_amount': 200}, {'kind': 'XX', 'name': 'x', 'amount': 5},
                    {'kind': 'EARNING', 'name': ' ', 'amount': 5}, {'kind': 'ADVANCE', 'name': 'x', 'amount': 1.5}):
            self.assertEqual(self.c.post(f'{BASE}/payroll-slips/{sid}/lines/', bad, format='json').status_code, 400, bad)
        # xoá khoản -> về số cũ
        line_id = after['lines'][0]['public_id']
        self.assertEqual(self.c.delete(f'{BASE}/payroll-slips/{sid}/lines/{line_id}/').status_code, 200)
        self.assertEqual(self.slip()[0]['gross_income'], slip['gross_income'])
        # sau khi chuyển sang Đã kiểm tra thì khoá
        self.assertEqual(self.status('REVIEWED').status_code, 200)
        self.assertEqual(self.c.post(f'{BASE}/payroll-slips/{sid}/lines/', {'kind': 'EARNING', 'name': 'x', 'amount': 5}, format='json').status_code, 400)
        self.assertEqual(self.calculate().status_code, 400)

    def test_negative_net_blocks_review(self):
        self.calculate()
        sid = PayrollSlip.objects.get().public_id
        self.c.post(f'{BASE}/payroll-slips/{sid}/lines/', {'kind': 'ADVANCE', 'name': 'Tạm ứng lớn', 'amount': 90_000_000}, format='json')
        r = self.status('REVIEWED')
        self.assertEqual(r.status_code, 400)
        self.assertIn('NV-P1', r.json()['message'])

    def test_lock_requires_confirmed_policy_then_full_lifecycle_and_ledger(self):
        self.calculate()
        self.assertEqual(self.status('LOCKED').status_code, 400)           # phải qua Đã kiểm tra
        self.assertEqual(self.status('REVIEWED').status_code, 200)
        r = self.status('LOCKED')
        self.assertEqual(r.status_code, 400)                               # chính sách chưa xác nhận
        self.assertIn('xác nhận', r.json()['message'])
        self.confirm_policy()
        self.assertEqual(self.status('LOCKED').status_code, 200)
        self.assertEqual(JournalEntry.objects.filter(source_type='payroll_accrual').count(), 1)
        entry = JournalEntry.objects.get(source_type='payroll_accrual')
        debit, credit = entry.totals()
        self.assertEqual(debit, credit)
        s = PayrollSlip.objects.get()
        self.assertEqual(debit, s.gross_income + s.bhxh_employer + s.bhyt_employer + s.bhtn_employer + s.union_employer)
        # chốt sổ rồi: không tính lại, không sửa chấm công, không sửa chính sách
        self.assertEqual(self.calculate().status_code, 400)
        r = self.c.put(f'{BASE}/attendance/day/', {'employee_code': self.emp.code, 'date': '2026-10-05', 'code': 'Ro'}, format='json')
        self.assertEqual(r.status_code, 400)
        pol = self.c.get(f'{BASE}/payroll-policies/').json()['results']
        used = next(p for p in pol if p['effective_date'] == '01/07/2026')
        self.assertEqual(self.c.put(f'{BASE}/payroll-policies/{used["public_id"]}/', {'personal_relief': 1}, format='json').status_code, 400)
        # xuất file chuyển khoản
        csv_resp = self.c.get(f'{BASE}/payroll-periods/{self.pid}/bank-export/')
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn('NV-P1', csv_resp.content.decode('utf-8-sig'))
        # chi trả
        self.assertEqual(self.status('PAID').status_code, 400)             # thiếu hình thức
        self.assertEqual(self.status('PAID', payment_method='BANK_TRANSFER', paid_date='2026-10-01').status_code, 400)  # trước cuối kỳ
        self.assertEqual(self.status('PAID', payment_method='BANK_TRANSFER', paid_date='2026-11-05').status_code, 200)
        pay = JournalEntry.objects.get(source_type='payroll_payment')
        self.assertEqual(pay.totals()[0], s.net_salary)
        self.assertEqual(pay.totals()[0], pay.totals()[1])
        self.assertEqual(self.status('REVIEWED').status_code, 400)         # PAID là cuối
        self.assertEqual(self.c.delete(f'{BASE}/payroll-periods/{self.pid}/').status_code, 400)

    def test_unlock_removes_accrual(self):
        self.calculate()
        self.status('REVIEWED')
        self.confirm_policy()
        self.status('LOCKED')
        self.assertEqual(self.status('REVIEWED').status_code, 200)
        self.assertEqual(JournalEntry.objects.filter(source_type='payroll_accrual').count(), 0)

    def test_status_needs_approve_permission(self):
        # người chỉ có quyền Xem + Xuất bảng lương (kế toán) không đổi được trạng thái
        acc, _ = staff('kt_p', EmployeeRole.ACCOUNTANT, '0990000050', department=Department.ACCOUNTING)
        ca = api(acc)
        self.assertEqual(ca.get(f'{BASE}/payroll-periods/').status_code, 200)
        self.assertEqual(ca.post(f'{BASE}/payroll-periods/{self.pid}/status/', {'status': 'REVIEWED'}, format='json').status_code, 403)
        self.assertEqual(ca.post(f'{BASE}/payroll-periods/{self.pid}/calculate/', {}, format='json').status_code, 403)

    def test_duplicate_period_and_delete_draft(self):
        self.assertEqual(self.c.post(f'{BASE}/payroll-periods/', {'month': '2026-10'}, format='json').status_code, 400)
        self.assertEqual(self.c.post(f'{BASE}/payroll-periods/', {'month': '2026-13'}, format='json').status_code, 400)
        self.assertEqual(self.c.delete(f'{BASE}/payroll-periods/{self.pid}/').status_code, 200)
        self.assertEqual(self.c.post(f'{BASE}/payroll-periods/', {'month': '2026-10'}, format='json').status_code, 400)  # mã kỳ đã dùng, không tái sử dụng

    def test_policy_edit_resets_confirmation_and_brackets_validated(self):
        self.confirm_policy()
        p = self.c.get(f'{BASE}/payroll-policies/').json()['results'][0]
        r = self.c.put(f'{BASE}/payroll-policies/{p["public_id"]}/', {'personal_relief': 16_000_000}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['data']['is_confirmed'])
        bad = self.c.put(f'{BASE}/payroll-policies/{p["public_id"]}/', {'brackets': [{'upper_bound': 10, 'rate': '0.1'}]}, format='json')
        self.assertEqual(bad.status_code, 400)

    def test_other_company_cannot_touch_period(self):
        other = Company.objects.create(code='B_PR', name='Công ty B')
        boss_b, _ = staff('gd_b_pr', EmployeeRole.DIRECTOR, '0990000097', company=other, department=Department.MANAGEMENT)
        cb = api(boss_b)
        self.assertEqual(cb.get(f'{BASE}/payroll-periods/').json()['results'], [])
        self.assertEqual(cb.post(f'{BASE}/payroll-periods/{self.pid}/calculate/', {}, format='json').status_code, 404)
        self.assertEqual(cb.post(f'{BASE}/payroll-periods/{self.pid}/status/', {'status': 'REVIEWED'}, format='json').status_code, 404)
        # công ty B tạo được kỳ cùng mã (duy nhất theo công ty)
        self.assertEqual(cb.post(f'{BASE}/payroll-periods/', {'month': '2026-10'}, format='json').status_code, 201)


class LeaveSettingsTests(HRBase):
    def test_entitlement_configurable_and_balance(self):
        from apps.personnel.hr_service import create_leave, review_leave
        r = self.c.get(f'{BASE}/hr-settings/')
        self.assertEqual(r.json()['annual_leave_days'], '12.0')
        self.assertEqual(self.c.put(f'{BASE}/hr-settings/', {'annual_leave_days': 14}, format='json').status_code, 200)
        self.assertEqual(self.c.put(f'{BASE}/hr-settings/', {'annual_leave_days': -1}, format='json').status_code, 400)
        self.assertEqual(self.c.put(f'{BASE}/hr-settings/', {'annual_leave_days': 99}, format='json').status_code, 400)
        year = datetime.date.today().year
        lv = create_leave(self.plain_emp, 'ANNUAL', datetime.date(year, 3, 2), datetime.date(year, 3, 4))
        review_leave(lv, self.hr_emp, 'approve')
        create_leave(self.plain_emp, 'ANNUAL', datetime.date(year, 5, 4), datetime.date(year, 5, 4))  # chờ duyệt
        create_leave(self.plain_emp, 'SICK', datetime.date(year, 6, 1), datetime.date(year, 6, 2))     # không tính vào phép năm
        b = api(self.plain).get(f'{BASE}/leave-requests/balance/?year={year}').json()
        self.assertEqual((b['entitlement'], b['used'], b['pending'], b['remaining']), ('14.0', '3.0', '1.0', '11.0'))
        # đặt riêng cho một nhân viên
        self.plain_emp.annual_leave_days = D('20')
        self.plain_emp.save()
        self.assertEqual(D(api(self.plain).get(f'{BASE}/leave-requests/balance/?year={year}').json()['entitlement']), D('20'))

    def test_balance_privacy(self):
        r = api(self.plain).get(f'{BASE}/leave-requests/balance/?employee_code={self.emp.code}')
        self.assertEqual(r.status_code, 403)
        self.assertEqual(self.c.get(f'{BASE}/leave-requests/balance/?employee_code={self.emp.code}').status_code, 200)
        self.assertEqual(api(self.plain).get(f'{BASE}/hr-settings/').status_code, 403)


class PageRenderTests(HRBase):
    def test_spa_renders_new_hr_panels_and_profile_entry(self):
        from django.test import Client
        c = Client()
        c.force_login(self.hr)
        html = c.get('/hr').content.decode()
        for marker in ('hr-panel-contracts', 'hr-panel-attendance', 'hr-panel-payroll', 'hr-panel-policy', 'hr-panel-leave',
                       'hr-panel-recruit', 'hr-panel-assets', 'modal-my-leave', 'openMyLeaveModal()', 'emp-dependents-card'):
            self.assertIn(marker, html, marker)

    def test_plain_employee_also_gets_profile_leave_entry(self):
        from django.test import Client
        c = Client()
        c.force_login(self.plain)
        self.assertIn('openMyLeaveModal()', c.get('/').content.decode())
