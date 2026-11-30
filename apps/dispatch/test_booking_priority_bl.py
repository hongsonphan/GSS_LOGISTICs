"""Booking: tiền tệ giá trị lô hàng (VND/USD), chống trùng Số B/L, tình trạng Gấp (đường GSS và form cũ)."""
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.customers.models import BookingOrder, BookingStatus, Customer
from apps.personnel.models import Employee, EmployeeRole
from core.models import Company, get_default_company

User = get_user_model()


class BookingPriorityBlTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('sale_pbl', password='password123')
        Employee.objects.create(user=self.user, code='SALEPBL', full_name='Sale PBL', phone_number='0933000011', role=EmployeeRole.DIRECTOR)
        self.api = APIClient()
        self.api.force_authenticate(self.user)
        self.customer = Customer.objects.create(code='KHP', name='Khách P')

    def gss(self, **kw):
        return {'customer_id': self.customer.pk, 'total_containers': 1, 'pickup': 'Cat Lai', 'delivery': 'Kho B', **kw}

    def legacy(self, **kw):
        return {'action': 'create_booking', 'customer': self.customer.name, 'total_containers': '1', 'pickup_location': 'CAT LAI',
                'delivery_location': 'KHO 1', **kw}

    # --- tiền tệ ---
    def test_currency_default_usd_and_invalid(self):
        d = self.api.post('/api/gss/bookings/', self.gss(), format='json').json()['data']
        self.assertEqual((d['cargo_currency'], d['priority']), ('USD', 'NORMAL'))
        r = self.api.post('/api/gss/bookings/', self.gss(cargo_value='1500', cargo_currency='vnd'), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['data']['cargo_currency'], 'VND')
        self.assertEqual(self.api.post('/api/gss/bookings/', self.gss(cargo_currency='EUR'), format='json').status_code, 400)
        pk = r.json()['data']['id']
        self.assertEqual(self.api.put(f'/api/gss/bookings/{pk}/', {'cargo_currency': 'USD'}, format='json').json()['data']['cargo_currency'], 'USD')

    def test_legacy_form_currency_and_priority_roundtrip(self):
        r = self.api.post('/api/sales/', data=self.legacy(cargo_value='2500', cargo_currency='VND', priority='URGENT'))
        self.assertEqual(r.status_code, 200, r.content)
        bid = r.json()['booking_id']
        det = self.api.get(f'/api/bookings/{bid}/').json()
        self.assertEqual((det['cargo_currency'], det['priority']), ('VND', 'URGENT'))
        r = self.api.put(f'/api/bookings/{bid}/', data={'cargo_currency': 'USD', 'priority': 'NORMAL'})
        self.assertEqual(r.status_code, 200, r.content)
        det = self.api.get(f'/api/bookings/{bid}/').json()
        self.assertEqual((det['cargo_currency'], det['priority']), ('USD', 'NORMAL'))
        self.assertEqual(self.api.put(f'/api/bookings/{bid}/', data={'priority': 'KHAN'}).status_code, 400)
        self.assertEqual(self.api.post('/api/sales/', data=self.legacy(cargo_currency='JPY')).status_code, 400)

    # --- tình trạng Gấp ---
    def test_priority_urgent_flows_to_list(self):
        self.api.post('/api/sales/', data=self.legacy(priority='URGENT', booking_number='URG1'))
        self.api.post('/api/sales/', data=self.legacy(booking_number='NOR1'))
        rows = self.api.get('/api/sales/').json()['bookings']
        by = {r['booking_number']: r for r in rows}
        self.assertEqual(by['URG1']['priority'], 'URGENT')
        self.assertTrue(by['URG1']['is_urgent'])
        self.assertEqual(by['URG1']['urgent_reason'], 'Khách báo gấp')
        self.assertEqual(by['NOR1']['priority'], 'NORMAL')
        # không còn cờ gấp tự động: booking thường, chờ điều xe, đóng hàng hôm nay vẫn không Gấp
        self.assertFalse(by['NOR1']['is_urgent'])
        self.assertEqual(rows[0]['booking_number'], 'URG1')  # Gấp lên đầu
        # thẻ Số đơn gấp đếm theo Tình trạng
        self.assertEqual(self.api.get('/api/sales/').json()['overview_metrics']['urgent_bookings'], 1)
        # booking Gấp đã hủy không tính
        BookingOrder.objects.filter(booking_number='URG1').update(status=BookingStatus.CANCELLED)
        self.assertEqual(self.api.get('/api/sales/').json()['overview_metrics']['urgent_bookings'], 0)

    def test_priority_bad_value_gss(self):
        self.assertEqual(self.api.post('/api/gss/bookings/', self.gss(priority='X'), format='json').status_code, 400)
        r = self.api.post('/api/gss/bookings/', self.gss(priority='urgent'), format='json')
        self.assertEqual(r.json()['data']['priority'], 'URGENT')

    # --- chống trùng B/L ---
    def test_duplicate_bl_blocked_all_paths(self):
        first = self.api.post('/api/gss/bookings/', self.gss(booking_number='oney123'), format='json')
        self.assertEqual(first.status_code, 201, first.content)
        code = first.json()['data']['code']
        # đường GSS: không phân biệt hoa thường
        r = self.api.post('/api/gss/bookings/', self.gss(booking_number='ONEY123'), format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn(code, r.json()['message'])
        # MBL/HBL trùng với ô Số B/L của phiếu cũ cũng bị chặn
        self.assertEqual(self.api.post('/api/gss/bookings/', self.gss(booking_number='NEW1', mbl_number='ONEY123'), format='json').status_code, 400)
        # form cũ
        r = self.api.post('/api/sales/', data=self.legacy(booking_number='ONEY123'))
        self.assertEqual(r.status_code, 400)
        self.assertIn(code, r.json()['error'])
        self.assertEqual(BookingOrder.objects.count(), 1)
        # sửa phiếu khác thành số trùng bị chặn; sửa chính phiếu mình giữ số cũ thì được
        other = self.api.post('/api/sales/', data=self.legacy(booking_number='ONEY999')).json()['booking_id']
        self.assertEqual(self.api.put(f'/api/bookings/{other}/', data={'booking_number': 'ONEY123'}).status_code, 400)
        mine = BookingOrder.objects.get(booking_number='ONEY123').pk
        self.assertEqual(self.api.put(f'/api/bookings/{mine}/', data={'booking_number': 'ONEY123', 'notes': 'ok'}).status_code, 200)
        self.assertEqual(self.api.put(f'/api/gss/bookings/{mine}/', {'booking_number': 'ONEY123', 'notes': 'ok2'}, format='json').status_code, 200)

    def test_duplicate_ignores_cancelled_deleted_and_other_company(self):
        base = dict(customer=self.customer, pickup_location='A', delivery_location='B', company=get_default_company())
        BookingOrder.objects.create(booking_code='BK.X1', booking_number='CANC1', status=BookingStatus.CANCELLED, **base)
        gone = BookingOrder.objects.create(booking_code='BK.X2', booking_number='GONE1', **base)
        gone.delete()  # xóa mềm
        for number in ('CANC1', 'GONE1'):
            self.assertEqual(self.api.post('/api/gss/bookings/', self.gss(booking_number=number), format='json').status_code, 201, number)
        other = Company.objects.create(code='B_PBL', name='Công ty B')
        cust_b = Customer.objects.create(code='KHB', name='Khách B', company=other)
        BookingOrder.objects.create(booking_code='BK.X3', booking_number='CROSS1', customer=cust_b, pickup_location='A', delivery_location='B', company=other)
        self.assertEqual(self.api.post('/api/gss/bookings/', self.gss(booking_number='CROSS1'), format='json').status_code, 201)

    def test_domestic_po_not_checked_but_mbl_is(self):
        a = self.api.post('/api/gss/bookings/', self.gss(booking_type='DOMESTIC', booking_number='PO-1'), format='json')
        b = self.api.post('/api/gss/bookings/', self.gss(booking_type='DOMESTIC', booking_number='PO-1'), format='json')
        self.assertEqual((a.status_code, b.status_code), (201, 201))

    def test_check_endpoint(self):
        self.api.post('/api/gss/bookings/', self.gss(booking_number='CHK1'), format='json')
        bid = BookingOrder.objects.get(booking_number='CHK1').pk
        r = self.api.get('/api/bookings/check-bl/', {'number': 'chk1'}).json()
        self.assertTrue(r['duplicate'])
        self.assertEqual(r['booking_id'], bid)
        self.assertFalse(self.api.get('/api/bookings/check-bl/', {'number': 'chk1', 'exclude': bid}).json()['duplicate'])
        self.assertFalse(self.api.get('/api/bookings/check-bl/', {'number': 'zzz'}).json()['duplicate'])
        self.assertFalse(self.api.get('/api/bookings/check-bl/').json()['duplicate'])
        other = Company.objects.create(code='B_CHK', name='Công ty B')
        boss_b = User.objects.create_user('boss_b_chk', password='password123')
        Employee.objects.create(user=boss_b, code='GDBC', full_name='GĐ B', phone_number='0933000012', role=EmployeeRole.DIRECTOR, company=other)
        api_b = APIClient()
        api_b.force_authenticate(boss_b)
        self.assertFalse(api_b.get('/api/bookings/check-bl/', {'number': 'chk1'}).json()['duplicate'])  # không lộ số của công ty khác
