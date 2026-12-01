"""H1 – Hồ sơ nhân sự: người phụ thuộc, KPI hồ sơ, phân quyền dữ liệu nhạy cảm, cách ly công ty."""
import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.personnel.models import Department, Employee, EmployeeDependent, EmployeeRole
from core.models import AuditLog, Company

User = get_user_model()
PW = 'pw-Test-12345'


def staff(name, role, phone, company=None, department=Department.DISPATCH):
    u = User.objects.create_user(name, password=PW, email=f'{name}@example.test')
    kw = {'company': company} if company is not None else {}
    emp = Employee.objects.create(user=u, code=name.upper()[:12], full_name=name, phone_number=phone,
                                  role=role, department=department, **kw)
    return u, emp


def api(user):
    c = APIClient()
    c.force_authenticate(user)
    return c


class DependentApiTests(TestCase):
    def setUp(self):
        self.boss, self.boss_emp = staff('gd_h1', EmployeeRole.DIRECTOR, '0977000001', department=Department.MANAGEMENT)
        self.dispatcher, _ = staff('dv_h1', EmployeeRole.DISPATCHER, '0977000002')
        self.target = Employee.objects.create(code='NV-H1', full_name='nhan vien h1', phone_number='0977000003',
                                              department=Department.SALES, role=EmployeeRole.SALESMAN)
        self.url = f'/api/personnel/employees/{self.target.pk}/dependents/'
        self.payload = {'full_name': ' nguyen van con ', 'relationship': 'CHILD', 'start_date': '2026-01-01'}

    def test_create_list_update_soft_delete(self):
        c = api(self.boss)
        r = c.post(self.url, self.payload, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        data = r.json()['data']
        self.assertEqual(data['full_name'], 'NGUYEN VAN CON')
        self.assertTrue(data['is_current'])
        pid = data['public_id']

        self.assertEqual(c.get(self.url).json()['total'], 1)

        r = c.put(f'{self.url}{pid}/', {'end_date': '2026-06-30'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.json()['data']['is_current'])

        self.assertEqual(c.delete(f'{self.url}{pid}/').status_code, 200)
        self.assertEqual(c.get(self.url).json()['total'], 0)
        # Xoá mềm: bản ghi vẫn còn trong DB
        self.assertTrue(EmployeeDependent.all_objects.filter(public_id=pid, is_deleted=True).exists())

    def test_end_before_start_rejected(self):
        r = api(self.boss).post(self.url, {**self.payload, 'end_date': '2025-12-31'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('end_date', r.json()['errors'])

    def test_missing_name_rejected(self):
        r = api(self.boss).post(self.url, {**self.payload, 'full_name': '   '}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_user_without_hr_permission_is_forbidden(self):
        c = api(self.dispatcher)
        self.assertEqual(c.get(self.url).status_code, 403)
        self.assertEqual(c.post(self.url, self.payload, format='json').status_code, 403)

    def test_audit_log_written_and_uses_public_id_only(self):
        r = api(self.boss).post(self.url, self.payload, format='json')
        self.assertEqual(r.status_code, 201)
        self.assertTrue(AuditLog.objects.filter(model_label='personnel.EmployeeDependent', action='create').exists())
        self.assertNotIn('"id"', str(r.json()['data']))

    def test_other_company_cannot_see_or_change(self):
        pid = api(self.boss).post(self.url, self.payload, format='json').json()['data']['public_id']
        other = Company.objects.create(code='B_H1', name='Công ty B')
        boss_b, _ = staff('gd_b_h1', EmployeeRole.DIRECTOR, '0977000009', company=other, department=Department.MANAGEMENT)
        c = api(boss_b)
        self.assertEqual(c.get(self.url).status_code, 404)  # nhân sự của công ty A không tồn tại với công ty B
        self.assertEqual(c.delete(f'{self.url}{pid}/').status_code, 404)
        self.assertTrue(EmployeeDependent.objects.filter(public_id=pid).exists())


class EmployeeStatsKpiTests(TestCase):
    def setUp(self):
        self.boss, _ = staff('gd_h1k', EmployeeRole.DIRECTOR, '0977100001', department=Department.MANAGEMENT)
        self.dispatcher, _ = staff('dv_h1k', EmployeeRole.DISPATCHER, '0977100002')
        today = datetime.date.today()
        self.complete = Employee.objects.create(
            code='NV-OK', full_name='day du', phone_number='0977100003', department=Department.SALES,
            role=EmployeeRole.SALESMAN, national_id='079000000001', bank_account='123', date_of_birth=datetime.date(1990, 1, 1))
        self.driver_expired = Employee.objects.create(
            code='TX-EXP', full_name='tai xe qua han', phone_number='0977100004', department=Department.DISPATCH,
            role=EmployeeRole.DRIVER, license_number='B1', license_expiry=today - datetime.timedelta(days=3))
        self.driver_soon = Employee.objects.create(
            code='TX-SOON', full_name='tai xe sap han', phone_number='0977100005', department=Department.DISPATCH,
            role=EmployeeRole.DRIVER, license_number='B2', license_expiry=today + datetime.timedelta(days=10))

    def test_stats_counts_incomplete_and_license_warnings(self):
        s = api(self.boss).get('/api/personnel/stats/').json()
        st = s['stats']
        self.assertEqual(st['expiring_licenses_count'], 1)
        self.assertEqual(st['expired_licenses_count'], 1)
        # Mọi người trừ 'day du' đều thiếu CCCD/ngân hàng/ngày sinh
        self.assertEqual(st['incomplete_count'], st['active'] - 1)
        self.assertEqual(st['card_compliance']['total'], 2)
        self.assertNotIn('card_drivers', st)
        self.assertTrue(any(e['code'] == 'TX-SOON' for e in s['expiring_licenses']))

    def test_user_without_hr_view_gets_counts_but_no_names(self):
        s = api(self.dispatcher).get('/api/personnel/stats/').json()
        self.assertEqual(s['expiring_licenses'], [])
        self.assertEqual(s['incomplete_employees'], [])
        self.assertGreaterEqual(s['stats']['incomplete_count'], 1)

    def test_directory_view_hides_sensitive_fields_without_hr_view(self):
        r = api(self.dispatcher).get('/api/personnel/employees/').json()['results']
        row = next(x for x in r if x['code'] == 'NV-OK')
        for field in ('national_id', 'bank_account', 'tax_id', 'date_of_birth'):
            self.assertNotIn(field, row)
