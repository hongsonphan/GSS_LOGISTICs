"""H5 – Nghỉ phép, tuyển dụng, tài sản cấp phát: happy path, quyền, biên, khác công ty."""
import datetime

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.personnel.models import (
    Department, Employee, EmployeeRole, LeaveRequest,
)
from core.models import AuditLog, Company, UserAccessOverride

User = get_user_model()
PW = 'pw-Test-12345'
BASE = '/api/personnel'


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


def day(offset):
    return (datetime.date.today() + datetime.timedelta(days=offset)).isoformat()


class LeaveTests(TestCase):
    def setUp(self):
        self.boss, self.boss_emp = staff('gd_l', EmployeeRole.DIRECTOR, '0980000001', department=Department.MANAGEMENT)
        self.hr, self.hr_emp = staff('hr_l', EmployeeRole.LEAD_ADMIN_ACC, '0980000002', department=Department.HR)
        UserAccessOverride.objects.create(user=self.hr, groups=['hr'])  # nhóm Nhân sự gán riêng cho người
        self.u1, self.e1 = staff('dv_l1', EmployeeRole.DISPATCHER, '0980000003')
        self.u2, self.e2 = staff('dv_l2', EmployeeRole.DISPATCHER, '0980000004')

    def _create(self, user, **kw):
        body = {'leave_type': 'ANNUAL', 'start_date': day(5), 'end_date': day(7), 'reason': 'viec rieng'}
        body.update(kw)
        return api(user).post(f'{BASE}/leave-requests/', body, format='json')

    def test_employee_creates_own_leave_days_computed_server_side(self):
        r = self._create(self.u1, days=99)
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['data']['days'], '3.0')  # 3 ngày, bỏ qua `days` do client gửi
        self.assertEqual(r.json()['data']['status'], 'PENDING')

    def test_half_day_rules(self):
        ok = self._create(self.u1, start_date=day(10), end_date=day(10), half_day=True)
        self.assertEqual(ok.status_code, 201)
        self.assertEqual(ok.json()['data']['days'], '0.5')
        bad = self._create(self.u1, start_date=day(20), end_date=day(21), half_day=True)
        self.assertEqual(bad.status_code, 400)

    def test_invalid_ranges_rejected(self):
        self.assertEqual(self._create(self.u1, start_date=day(9), end_date=day(5)).status_code, 400)
        self.assertEqual(self._create(self.u1, start_date=day(1), end_date=day(100)).status_code, 400)  # > 60 ngày
        self.assertEqual(self._create(self.u1, leave_type='XXX').status_code, 400)
        self.assertEqual(self._create(self.u1, start_date='không-phải-ngày').status_code, 400)

    def test_overlap_blocked_but_cancelled_does_not_block(self):
        first = self._create(self.u1).json()['data']['public_id']
        self.assertEqual(self._create(self.u1, start_date=day(6), end_date=day(8)).status_code, 400)
        self.assertEqual(api(self.u1).post(f'{BASE}/leave-requests/{first}/cancel/', {}, format='json').status_code, 200)
        self.assertEqual(self._create(self.u1, start_date=day(6), end_date=day(8)).status_code, 201)

    def test_visibility_own_vs_all(self):
        self._create(self.u1)
        self._create(self.u2, start_date=day(30), end_date=day(30))
        own = api(self.u1).get(f'{BASE}/leave-requests/').json()
        self.assertEqual((own['scope'], own['total']), ('own', 1))
        self.assertEqual(own['results'][0]['employee_code'], self.e1.code)
        allv = api(self.hr).get(f'{BASE}/leave-requests/').json()
        self.assertEqual((allv['scope'], allv['total']), ('all', 2))

    def test_cannot_create_for_someone_else_without_right(self):
        r = self._create(self.u1, employee_code=self.e2.code)
        self.assertEqual(r.status_code, 403)
        r = self._create(self.hr, employee_code=self.e2.code)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()['data']['employee_code'], self.e2.code)

    def test_review_needs_permission_not_self_and_reject_needs_reason(self):
        pid = self._create(self.u1).json()['data']['public_id']
        url = f'{BASE}/leave-requests/{pid}/review/'
        self.assertEqual(api(self.u2).post(url, {'action': 'approve'}, format='json').status_code, 403)
        self.assertEqual(api(self.u1).post(url, {'action': 'approve'}, format='json').status_code, 403)
        self.assertEqual(api(self.hr).post(url, {'action': 'reject'}, format='json').status_code, 400)  # thiếu lý do
        r = api(self.hr).post(url, {'action': 'approve', 'note': 'ok'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['data']['status'], 'APPROVED')
        # đã duyệt thì không duyệt / từ chối lại
        self.assertEqual(api(self.hr).post(url, {'action': 'reject', 'note': 'x'}, format='json').status_code, 400)

    def test_manager_cannot_approve_own_leave(self):
        pid = self._create(self.hr).json()['data']['public_id']
        r = api(self.hr).post(f'{BASE}/leave-requests/{pid}/review/', {'action': 'approve'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertEqual(LeaveRequest.objects.get(public_id=pid).status, 'PENDING')

    def test_cancel_rules(self):
        pid = self._create(self.u1).json()['data']['public_id']
        api(self.hr).post(f'{BASE}/leave-requests/{pid}/review/', {'action': 'approve'}, format='json')
        # người tạo không tự huỷ đơn đã duyệt; nhân sự thì được (đơn chưa bắt đầu)
        self.assertEqual(api(self.u1).post(f'{BASE}/leave-requests/{pid}/cancel/', {}, format='json').status_code, 400)
        self.assertEqual(api(self.hr).post(f'{BASE}/leave-requests/{pid}/cancel/', {}, format='json').status_code, 200)
        # người khác không thấy đơn của người ta
        pid2 = self._create(self.u1, start_date=day(40), end_date=day(40)).json()['data']['public_id']
        self.assertEqual(api(self.u2).post(f'{BASE}/leave-requests/{pid2}/cancel/', {}, format='json').status_code, 404)

    def test_started_approved_leave_cannot_be_cancelled(self):
        r = self._create(self.u1, start_date=day(-2), end_date=day(1))
        pid = r.json()['data']['public_id']
        api(self.hr).post(f'{BASE}/leave-requests/{pid}/review/', {'action': 'approve'}, format='json')
        self.assertEqual(api(self.hr).post(f'{BASE}/leave-requests/{pid}/cancel/', {}, format='json').status_code, 400)

    def test_summary_counts_only_approved(self):
        a = self._create(self.u1).json()['data']['public_id']          # 3 ngày
        b = self._create(self.u1, start_date=day(20), end_date=day(20), half_day=True).json()['data']['public_id']
        api(self.hr).post(f'{BASE}/leave-requests/{a}/review/', {'action': 'approve'}, format='json')
        year = (datetime.date.today() + datetime.timedelta(days=5)).year
        s = api(self.hr).get(f'{BASE}/leave-requests/summary/?year={year}').json()
        row = next((x for x in s['results'] if x['code'] == self.e1.code), None)
        self.assertIsNotNone(row)
        self.assertEqual(row['total'], '3.0')  # đơn nửa ngày chưa duyệt không tính
        self.assertIn(b, [r['public_id'] for r in api(self.u1).get(f'{BASE}/leave-requests/').json()['results']])

    def test_other_company_isolated(self):
        pid = self._create(self.u1).json()['data']['public_id']
        other = Company.objects.create(code='B_LV', name='Công ty B')
        boss_b, _ = staff('gd_b_l', EmployeeRole.DIRECTOR, '0980000009', company=other, department=Department.MANAGEMENT)
        c = api(boss_b)
        self.assertEqual(c.get(f'{BASE}/leave-requests/').json()['total'], 0)
        self.assertEqual(c.post(f'{BASE}/leave-requests/{pid}/review/', {'action': 'approve'}, format='json').status_code, 404)
        self.assertEqual(LeaveRequest.objects.get(public_id=pid).status, 'PENDING')

    def test_audit_trail_on_review(self):
        pid = self._create(self.u1).json()['data']['public_id']
        api(self.hr).post(f'{BASE}/leave-requests/{pid}/review/', {'action': 'approve'}, format='json')
        self.assertTrue(AuditLog.objects.filter(model_label='personnel.LeaveRequest', action='update').exists())


class RecruitmentTests(TestCase):
    def setUp(self):
        self.boss, _ = staff('gd_r', EmployeeRole.DIRECTOR, '0981000001', department=Department.MANAGEMENT)
        self.disp, _ = staff('dv_r', EmployeeRole.DISPATCHER, '0981000002')
        self.c = api(self.boss)
        r = self.c.post(f'{BASE}/job-openings/', {'title': 'Nhan vien dieu van', 'department': 'DISPATCH', 'headcount': 2}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.opening = r.json()['data']['public_id']

    def _cand(self, name='Ung Vien A'):
        return self.c.post(f'{BASE}/candidates/', {'opening': self.opening, 'full_name': name, 'phone_number': '0912345678'}, format='json')

    def test_permission_required(self):
        d = api(self.disp)
        self.assertEqual(d.get(f'{BASE}/job-openings/').status_code, 403)
        self.assertEqual(d.get(f'{BASE}/candidates/').status_code, 403)

    def test_headcount_validation(self):
        r = self.c.post(f'{BASE}/job-openings/', {'title': 'X', 'headcount': 0}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_pipeline_happy_path_and_rules(self):
        pid = self._cand().json()['data']['public_id']
        put = lambda stage: self.c.put(f'{BASE}/candidates/{pid}/', {'stage': stage}, format='json')
        self.assertEqual(put('HIRED').status_code, 400)       # chưa qua đề nghị nhận việc
        self.assertEqual(put('SCREENING').status_code, 200)
        self.assertEqual(put('NEW').status_code, 400)          # không lùi giai đoạn
        self.assertEqual(put('INTERVIEW').status_code, 200)
        self.assertEqual(put('OFFER').status_code, 200)
        self.assertEqual(put('HIRED').status_code, 200)
        self.assertEqual(put('REJECTED').status_code, 400)     # đã nhận việc thì khoá
        o = self.c.get(f'{BASE}/job-openings/').json()['results'][0]
        self.assertEqual((o['candidate_count'], o['hired_count']), (1, 1))

    def test_stage_cannot_be_set_through_create_or_plain_update(self):
        r = self.c.post(f'{BASE}/candidates/', {'opening': self.opening, 'full_name': 'B', 'stage': 'HIRED'}, format='json')
        self.assertEqual(r.json()['data']['stage'], 'NEW')

    def test_closed_opening_rejects_candidates_and_cannot_delete_with_candidates(self):
        self._cand()
        self.assertEqual(self.c.delete(f'{BASE}/job-openings/{self.opening}/').status_code, 400)
        r = self.c.put(f'{BASE}/job-openings/{self.opening}/', {'status': 'CLOSED'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertIsNotNone(r.json()['data']['closed_date'])
        self.assertEqual(self._cand('C').status_code, 400)

    def test_blank_candidate_name_rejected(self):
        self.assertEqual(self._cand('   ').status_code, 400)

    def test_other_company_cannot_see_candidates(self):
        pid = self._cand().json()['data']['public_id']
        other = Company.objects.create(code='B_RC', name='Công ty B')
        boss_b, _ = staff('gd_b_r', EmployeeRole.DIRECTOR, '0981000009', company=other, department=Department.MANAGEMENT)
        cb = api(boss_b)
        self.assertEqual(cb.get(f'{BASE}/candidates/').json()['total'], 0)
        self.assertEqual(cb.put(f'{BASE}/candidates/{pid}/', {'stage': 'REJECTED'}, format='json').status_code, 404)


class AssetTests(TestCase):
    def setUp(self):
        self.boss, _ = staff('gd_a', EmployeeRole.DIRECTOR, '0982000001', department=Department.MANAGEMENT)
        self.disp, self.disp_emp = staff('dv_a', EmployeeRole.DISPATCHER, '0982000002')
        self.c = api(self.boss)
        r = self.c.post(f'{BASE}/assets/', {'name': 'Laptop Dell', 'category': 'LAPTOP', 'serial': 'SN1', 'value': 15000000}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.asset = r.json()['data']

    def test_code_auto_unique_and_negative_value_rejected(self):
        self.assertEqual(self.asset['code'], 'TS0001')
        r2 = self.c.post(f'{BASE}/assets/', {'name': 'Dien thoai'}, format='json')
        self.assertEqual(r2.json()['data']['code'], 'TS0002')
        self.assertEqual(self.c.post(f'{BASE}/assets/', {'name': 'X', 'code': 'ts0001'}, format='json').status_code, 400)
        self.assertEqual(self.c.post(f'{BASE}/assets/', {'name': 'X', 'value': -1}, format='json').status_code, 400)

    def test_permission_required(self):
        self.assertEqual(api(self.disp).get(f'{BASE}/assets/').status_code, 403)
        self.assertEqual(api(self.disp).post(f'{BASE}/assets/{self.asset["public_id"]}/assign/',
                                             {'employee_code': self.disp_emp.code}, format='json').status_code, 403)

    def test_assign_return_cycle_and_history(self):
        pid = self.asset['public_id']
        r = self.c.post(f'{BASE}/assets/{pid}/assign/', {'employee_code': self.disp_emp.code, 'condition': 'moi'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['data']['status'], 'ASSIGNED')
        self.assertEqual(r.json()['data']['holder_code'], self.disp_emp.code)
        # không cấp phát chồng
        self.assertEqual(self.c.post(f'{BASE}/assets/{pid}/assign/', {'employee_code': self.disp_emp.code}, format='json').status_code, 400)
        # không xoá / thanh lý khi đang cấp phát
        self.assertEqual(self.c.delete(f'{BASE}/assets/{pid}/').status_code, 400)
        self.assertEqual(self.c.put(f'{BASE}/assets/{pid}/', {'status': 'RETIRED'}, format='json').json()['success'], False)
        r = self.c.post(f'{BASE}/assets/{pid}/return/', {'condition': 'tot'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['data']['status'], 'IN_STOCK')
        hist = self.c.get(f'{BASE}/assets/{pid}/').json()['history']
        self.assertEqual(len(hist), 1)
        self.assertIsNotNone(hist[0]['returned_date'])
        # trả lần hai: lỗi
        self.assertEqual(self.c.post(f'{BASE}/assets/{pid}/return/', {}, format='json').status_code, 400)
        # có lịch sử thì không xoá được
        self.assertEqual(self.c.delete(f'{BASE}/assets/{pid}/').status_code, 400)

    def test_return_as_lost_and_cannot_reassign(self):
        pid = self.asset['public_id']
        self.c.post(f'{BASE}/assets/{pid}/assign/', {'employee_code': self.disp_emp.code}, format='json')
        r = self.c.post(f'{BASE}/assets/{pid}/return/', {'lost': True}, format='json')
        self.assertEqual(r.json()['data']['status'], 'LOST')
        self.assertEqual(self.c.post(f'{BASE}/assets/{pid}/assign/', {'employee_code': self.disp_emp.code}, format='json').status_code, 400)

    def test_return_date_before_assign_date_rejected(self):
        pid = self.asset['public_id']
        self.c.post(f'{BASE}/assets/{pid}/assign/', {'employee_code': self.disp_emp.code,
                                                    'assigned_date': day(0)}, format='json')
        r = self.c.post(f'{BASE}/assets/{pid}/return/', {'returned_date': day(-5)}, format='json')
        self.assertEqual(r.status_code, 400)

    def test_cannot_assign_to_inactive_or_unknown_employee(self):
        pid = self.asset['public_id']
        self.assertEqual(self.c.post(f'{BASE}/assets/{pid}/assign/', {'employee_code': 'NOPE'}, format='json').status_code, 400)
        self.disp_emp.is_active = False
        self.disp_emp.save()
        self.assertEqual(self.c.post(f'{BASE}/assets/{pid}/assign/', {'employee_code': self.disp_emp.code}, format='json').status_code, 400)

    def test_employee_holding_asset_cannot_be_deleted(self):
        pid = self.asset['public_id']
        self.c.post(f'{BASE}/assets/{pid}/assign/', {'employee_code': self.disp_emp.code}, format='json')
        r = self.c.delete(f'{BASE}/employees/{self.disp_emp.pk}/')
        self.assertEqual(r.status_code, 400)
        self.assertIn('tài sản', r.json()['error'])

    def test_other_company_isolated_and_same_code_allowed_per_company(self):
        other = Company.objects.create(code='B_AS', name='Công ty B')
        boss_b, _ = staff('gd_b_a', EmployeeRole.DIRECTOR, '0982000009', company=other, department=Department.MANAGEMENT)
        cb = api(boss_b)
        self.assertEqual(cb.get(f'{BASE}/assets/').json()['total'], 0)
        self.assertEqual(cb.get(f'{BASE}/assets/{self.asset["public_id"]}/').status_code, 404)
        r = cb.post(f'{BASE}/assets/', {'name': 'Laptop B', 'code': 'TS0001'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)  # cùng mã ở công ty khác: được
