"""Dữ liệu thử đầy đủ nghiệp vụ cho ~10 ngày gần nhất (chỉ máy local/dev, DEBUG=True).

    python manage.py seed_gss_10days [--only users,master,pricing,logistics,finance,depot,hr,collab,alerts] [--days 10]

Mọi bản ghi đi qua service của hệ thống (workflow, vendor_service, claims, statements, hr_service, registry...) nên dữ liệu hợp lệ như người dùng nhập.
Thời gian được lùi về 10 ngày trước bằng cách vá `timezone.now` quanh từng bước nghiệp vụ.
Chạy lại không nhân đôi: mỗi phần có khoá nhận biết riêng (tiền tố S10 / DEMO-). Tài khoản demo_* có mật khẩu ngẫu nhiên, GHI THÊM vào gss_local_credentials.txt.
"""
import datetime
import io
import secrets
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from PIL import Image

from core.console import safe_text

SECTIONS = ['users', 'master', 'pricing', 'logistics', 'finance', 'depot', 'hr', 'collab', 'alerts']
PW_FILE = 'gss_local_credentials.txt'


def png(name='anh.png', color=(15, 118, 110)):
    buf = io.BytesIO()
    Image.new('RGB', (320, 220), color).save(buf, 'PNG')
    return SimpleUploadedFile(name, buf.getvalue(), content_type='image/png')


class Command(BaseCommand):
    help = 'Nạp dữ liệu thử đầy đủ nghiệp vụ cho khoảng 10 ngày (chỉ khi DEBUG).'

    def add_arguments(self, parser):
        parser.add_argument('--only', default='', help='Danh sách phần cần chạy, cách nhau dấu phẩy: ' + ','.join(SECTIONS))
        parser.add_argument('--days', type=int, default=10)
        parser.add_argument('--credentials', default='', help='File ghi thêm mật khẩu tài khoản demo (mặc định gss_local_credentials.txt ở thư mục dự án)')

    # ------------------------------------------------------------------ tiện ích thời gian
    def at(self, back, hour=8, minute=0):
        """Thời điểm `back` ngày trước (0 = hôm nay) lúc hour:minute, theo múi giờ cấu hình; không vượt quá hiện tại."""
        d = timezone.localdate() - datetime.timedelta(days=back)
        dt = timezone.make_aware(datetime.datetime.combine(d, datetime.time(hour, minute)))
        return min(dt, timezone.now() - datetime.timedelta(minutes=1))

    @contextmanager
    def clock(self, dt):
        with mock.patch('django.utils.timezone.now', return_value=dt):
            yield

    def say(self, msg):
        self.stdout.write(safe_text(msg))

    # ------------------------------------------------------------------ vào
    def handle(self, *args, **opts):
        if not settings.DEBUG:
            raise CommandError('Lệnh này chỉ chạy khi DEBUG=True (không dùng trên production).')
        only = [s.strip() for s in opts['only'].split(',') if s.strip()] or SECTIONS
        bad = [s for s in only if s not in SECTIONS]
        if bad:
            raise CommandError(f'Phần không hợp lệ: {bad}. Hợp lệ: {SECTIONS}')
        self.days = opts['days']
        self.cred_path = Path(opts['credentials']) if opts['credentials'] else Path(settings.BASE_DIR) / PW_FILE
        self.ctx = {}
        call_command('init_gss', verbosity=0)
        for name in SECTIONS:
            if name in only:
                with transaction.atomic():
                    getattr(self, f'sec_{name}')()
        if 'finance' in only or 'logistics' in only or 'hr' in only:
            from apps.ledger.posting import rebuild
            rebuild()
            self.say('Đã dựng lại sổ cái.')
        self.stdout.write(self.style.SUCCESS(safe_text('Hoàn tất nạp dữ liệu 10 ngày.')))

    # ------------------------------------------------------------------ 1. người dùng và nhân sự
    ROSTER = [  # (username, họ, tên, mã NV, bộ phận, vai trò, trưởng bộ phận, nhóm quyền thêm)
        ('demo_giamdoc', 'Nguyễn Văn', 'Hùng', 'S10-NV01', 'MANAGEMENT', 'DIRECTOR', True, None),
        ('demo_truongdv', 'Trần Quốc', 'Bảo', 'S10-NV02', 'DISPATCH', 'LEAD_DISPATCH', True, None),
        ('demo_dieuvan1', 'Lê Thị', 'Mai', 'S10-NV03', 'DISPATCH', 'DISPATCHER', False, None),
        ('demo_dieuvan2', 'Phạm Minh', 'Tuấn', 'S10-NV04', 'DISPATCH', 'DISPATCHER', False, None),
        ('demo_phutadv', 'Võ Thị', 'Lan', 'S10-NV05', 'DISPATCH', 'DISPATCH_ASST', False, None),
        ('demo_ketoantruong', 'Đặng Thu', 'Hà', 'S10-NV06', 'ADMIN_ACC', 'LEAD_ADMIN_ACC', True, None),
        ('demo_ketoan', 'Hoàng Văn', 'Nam', 'S10-NV07', 'ACCOUNTING', 'ACCOUNTANT', False, None),
        ('demo_nhansu', 'Bùi Ngọc', 'Anh', 'S10-NV08', 'HR', 'STAFF_ADMIN_ACC', True, ['hr']),
        ('demo_kinhdoanh', 'Ngô Thanh', 'Sơn', 'S10-NV09', 'SALES', 'LEAD_SALES', True, None),
        ('demo_sales', 'Đỗ Hải', 'Yến', 'S10-NV10', 'SALES', 'SALESMAN', False, None),
        ('demo_haiquan', 'Lý Gia', 'Khánh', 'S10-NV11', 'CUSTOMS', 'LEAD_CUSTOMS', True, None),
        ('demo_baivien', 'Trịnh Văn', 'Đức', 'S10-NV12', 'DISPATCH', 'YARD_KEEPER', False, None),
    ]

    def sec_users(self):
        from apps.personnel.models import Employee
        from core.models import UserAccessOverride
        User = get_user_model()
        made = []
        for uname, ho, ten, code, dept, role, head, groups in self.ROSTER:
            u = User.objects.filter(username=uname).first()
            if u is None:
                pwd = secrets.token_urlsafe(12)
                u = User.objects.create_user(uname, f'{uname}@local.test', pwd, first_name=ten, last_name=ho)
                made.append((uname, pwd))
            if not Employee.all_objects.filter(code=code).exists():
                Employee.objects.create(
                    code=code, user=u, full_name=f'{ho} {ten}', phone_number=f'09010000{code[-2:]}', department=dept, role=role,
                    is_department_head=head, email=u.email, join_date=timezone.localdate() - datetime.timedelta(days=400),
                    bank_account=f'0071000{code[-2:]}999', bank_name='Vietcombank', bank_beneficiary=f'{ho} {ten}'.upper(),
                    national_id=f'0790{code[-2:]}0012345', gender='M')
            if groups:
                ov, _ = UserAccessOverride.objects.get_or_create(user=u)
                if list(getattr(ov, 'groups', []) or []) != groups:
                    ov.groups = groups
                    ov.save()
        # tài xế nội bộ (không tài khoản)
        for i, (nm, ph) in enumerate((('Nguyễn Văn Tài', '0912000001'), ('Lê Văn Phúc', '0912000002'), ('Trần Văn Khoa', '0912000003')), 1):
            code = f'S10-TX0{i}'
            if not Employee.all_objects.filter(code=code).exists():
                Employee.objects.create(code=code, full_name=nm, phone_number=ph, department='DISPATCH', role='DRIVER',
                                        join_date=timezone.localdate() - datetime.timedelta(days=700), license_number=f'7900{i}123456',
                                        license_expiry=timezone.localdate() + datetime.timedelta(days=200 + i * 30))
        if made:
            path = self.cred_path
            with open(path, 'a', encoding='utf-8') as fh:
                fh.write('\n# Tài khoản demo 10 ngày (lệnh seed_gss_10days)\n')
                for uname, pwd in made:
                    fh.write(f'{uname}: {pwd}\n')
            self.say(f'Đã tạo {len(made)} tài khoản demo_*, mật khẩu ghi thêm vào {self.cred_path.name}.')
        else:
            self.say('Tài khoản demo_* đã có, bỏ qua.')

    def user(self, uname):
        return get_user_model().objects.get(username=uname)

    # ------------------------------------------------------------------ 2. danh mục
    CUSTOMERS = [('S10-KH1', 'CÔNG TY CÀ PHÊ XUẤT KHẨU MINH PHÚC', '0312345001', 'Đắk Nông'), ('S10-KH2', 'CÔNG TY TNHH NÔNG SẢN TÂY NGUYÊN', '0312345002', 'Gia Lai'),
                 ('S10-KH3', 'CÔNG TY CP HẠT ĐIỀU BÌNH PHƯỚC', '0312345003', 'Bình Phước'), ('S10-KH4', 'CÔNG TY PHÂN BÓN MIỀN NAM', '0312345004', 'TP.HCM')]
    SUBS = [('S10VT1', 'Vận tải Hoàng Nam', 'S10 Hoàng Nam', '0412345001'), ('S10VT2', 'Nhà xe Tây Nguyên Express', 'S10 TN Express', '0412345002'),
            ('S10VT3', 'Vận tải Thành Đạt', 'S10 Thành Đạt', '0412345003'), ('S10VT4', 'Công ty vận tải Phú Quý', 'S10 Phú Quý', '0412345004')]
    LOCATIONS = [('S10-KHO1', 'KHO NHÀ MÁY ĐẮK MIL', 'WAREHOUSE', 'Đắk Nông'), ('S10-KHO2', 'KHO SÓNG THẦN', 'WAREHOUSE', 'Bình Dương'),
                 ('S10-KHO3', 'KHO LOGISTICS GIA LAI', 'WAREHOUSE', 'Gia Lai'), ('S10-CANG', 'CẢNG CÁT LÁI', 'PORT', 'TP.HCM'),
                 ('S10-DEPOT', 'DEPOT TÂN CẢNG LONG BÌNH', 'DEPOT', 'Đồng Nai')]

    def sec_master(self):
        from apps.customers.models import Customer
        from apps.master_data.models import Location, Subcontractor, SubcontractorDriver
        for code, name, tax, addr in self.CUSTOMERS:
            if not Customer.all_objects.filter(code=code).exists():
                Customer.objects.create(code=code, name=name, short_name=name.split(' ', 3)[-1][:30], tax_code=tax, address=addr, phone='02838000000', payment_term_days=30)
        for code, name, short, tax in self.SUBS:
            if not Subcontractor.all_objects.filter(code=code).exists():
                s = Subcontractor.objects.create(code=code, name=name, short_name=short, tax_code=tax, partner_type='CARRIER')
                for i in (1, 2):
                    SubcontractorDriver.objects.get_or_create(subcontractor=s, phone=f'09880{code[-1]}00{i}', defaults=dict(
                        full_name=f'Tài xế {short} {i}', citizen_id=f'0790{code[-1]}{i}0012345', license_number=f'79{code[-1]}{i}123456', license_class='FC'))
        for code, name, typ, prov in self.LOCATIONS:
            Location.objects.get_or_create(code=code, defaults=dict(name=name, location_type=typ, province=prov, address=f'{name}, {prov}',
                                                                  opening_hours='07:30-11:30, 13:30-17:00', destination_notes='Đăng ký trước 30 phút khi vào cổng.'))
        self.say('Danh mục: 4 khách hàng, 4 nhà xe, 5 địa điểm.')

    # ------------------------------------------------------------------ 3. biểu giá
    def sec_pricing(self):
        from apps.customers.models import Customer
        from apps.gss import pricing as pr
        from apps.gss.models import ChargeCode, FreeTimeRule, RateCard, RateLine
        from apps.master_data.models import Subcontractor
        pr.ensure_default_charge_codes()
        cuoc = ChargeCode.objects.get(code='CUOC')
        valid_from = timezone.localdate() - datetime.timedelta(days=90)
        for rule in (('S10 MSC – DEM 7 ngày', 'MSC', 'DEM', 7), ('S10 MSC – DET 10 ngày', 'MSC', 'DET', 10), ('S10 ONE – DEM 5 ngày', 'ONE', 'DEM', 5), ('S10 ONE – DET 7 ngày', 'ONE', 'DET', 7)):
            FreeTimeRule.objects.get_or_create(name=rule[0], defaults=dict(shipping_line=rule[1], kind=rule[2], free_days=rule[3], start_event='DISCHARGE'))
        for (code, *_), price in zip(self.CUSTOMERS, ('6500000', '6200000', '5800000', '7000000')):
            if RateCard.objects.filter(code=f'S10-BAN-{code[-3:]}').exists():
                continue
            card = RateCard.objects.create(code=f'S10-BAN-{code[-3:]}', name=f'Giá bán {code}', side='SELL', customer=Customer.objects.get(code=code), valid_from=valid_from)
            RateLine.objects.create(card=card, charge_code=cuoc, container_type='40HC', unit='CONT', unit_price=Decimal(price))
            RateLine.objects.create(card=card, charge_code=cuoc, container_type='20DC', unit='CONT', unit_price=Decimal(price) - Decimal('1500000'))
            pr.approve(card, None)
        for (code, *_), price in zip(self.SUBS, ('5200000', '5000000', '4800000', '5100000')):
            if RateCard.objects.filter(code=f'S10-MUA-{code}').exists():
                continue
            card = RateCard.objects.create(code=f'S10-MUA-{code}', name=f'Giá mua {code}', side='BUY', subcontractor=Subcontractor.objects.get(code=code), valid_from=valid_from)
            RateLine.objects.create(card=card, charge_code=cuoc, unit='CONT', unit_price=Decimal(price))
            pr.approve(card, None)
        self.say('Biểu giá bán cho 4 khách, biểu giá mua cho 4 nhà xe, quy tắc DEM/DET.')

    # ------------------------------------------------------------------ 4. vận hành: booking, B/L, chuyến
    def iso(self, owner, serial):
        from apps.dispatch import vendor_service as vs
        base = f'{owner}{serial:06d}'
        return next(base + str(d) for d in range(10) if vs.iso6346_valid(base + str(d)))

    def plates(self):
        from apps.fleet.models import Trailer, Vehicle
        used_v = set(Vehicle.all_objects.values_list('license_plate', flat=True))
        used_t = set(Trailer.all_objects.values_list('license_plate', flat=True))
        self._pv = iter(p for p in (f'61C-{i:03d}.{i % 90 + 10:02d}' for i in range(100, 900)) if p not in used_v)
        self._pt = iter(p for p in (f'61R-{i:03d}.{i % 90 + 10:02d}' for i in range(100, 900)) if p not in used_t)

    def run_trip(self, trip, upto, back, hour=7, step_hours=4):
        """Đẩy chuyến tới bước `upto` qua workflow thật; mỗi bước cách nhau step_hours giờ, bắt đầu `back` ngày trước."""
        from apps.dispatch import gss_attachments as att
        from apps.dispatch import gss_workflow as wf
        base = self.at(back, hour)
        for i, nxt in enumerate(wf.STEPS[1:wf.STEPS.index(upto) + 1]):
            dt = min(base + datetime.timedelta(hours=step_hours * i), timezone.now() - datetime.timedelta(minutes=1))
            with self.clock(dt):
                stage = wf.EVIDENCE_STAGE.get(nxt)
                if stage and not wf.stage_file_count(trip, stage):
                    att.add_attachments(trip, stage, [png(f'{nxt.lower()}_1.png'), png(f'{nxt.lower()}_2.png', (30, 64, 175))], label='seed10', staff=True)
                trip = wf.advance(trip, nxt, actor_label='seed10')
        from apps.dispatch.models import DispatchTrip
        DispatchTrip.objects.filter(pk=trip.pk).update(loading_date=(base + datetime.timedelta(hours=4)).date())
        return DispatchTrip.objects.get(pk=trip.pk)

    def make_row(self, alloc, line, driver, with_container=False):
        from apps.dispatch import vendor_service as vs
        from apps.dispatch.models import DispatchTrip
        row = {'line_no': line, 'tractor_plate': next(self._pv), 'trailer_plate': next(self._pt),
               'driver_name': driver, 'driver_phone': f'0901{alloc.id % 100:02d}{line:04d}'}
        if with_container:  # booking theo số lượng: nhà xe nhập số cont và seal ở từng dòng
            self._cn = getattr(self, '_cn', 500000) + 1
            row.update(container_number=self.iso('OOLU', self._cn), seal_number=f'S10SL{self._cn}')
        out = vs.submit_rows(alloc, [row], source='dispatcher')
        bad = [r for r in out.get('results', []) if not r.get('ok')]
        if bad:
            raise CommandError(f'Seed: dòng {line} bị từ chối: {bad[0]["errors"]}')
        return DispatchTrip.objects.get(vendor_allocation=alloc, vendor_line_no=line)

    def sec_logistics(self):
        from apps.customers.models import BookingOrder, Customer
        from apps.dispatch import vendor_service as vs
        from apps.gss import containers as cs
        from apps.gss.models import CustomsDeclarationRef
        from apps.master_data.models import Location, Subcontractor
        if BookingOrder.all_objects.filter(booking_code__startswith='S10.').exists():
            self.say('Vận hành: dữ liệu S10 đã có, bỏ qua.')
            return
        self.plates()
        cust = {c.code: c for c in Customer.objects.filter(code__startswith='S10-')}
        subs = {s.code: s for s in Subcontractor.objects.filter(code__startswith='S10VT')}
        loc = {l.code: l for l in Location.objects.filter(code__startswith='S10-')}
        today = timezone.localdate()
        self.ctx['trips'] = []

        def booking(code, kh, back, **kw):
            with self.clock(self.at(back, 8)):
                b = BookingOrder.objects.create(
                    booking_code=code, customer=cust[kh], pickup_location='CẢNG CÁT LÁI', pickup_loc=loc['S10-CANG'], dropoff_location='DEPOT TÂN CẢNG LONG BÌNH',
                    dropoff_loc=loc['S10-DEPOT'], loading_date=today - datetime.timedelta(days=back), **kw)
            return b

        # ---- 3 booking xuất khẩu theo số lượng cont (nhà xe tự nhập xe, tài)
        exports = [
            ('S10.BK.001', 'S10-KH1', 9, dict(booking_number='ONEYS10001', shipping_line='ONE', container_size='40HC', total_containers=6, commodity='Cà phê nhân', delivery_location='KHO NHÀ MÁY ĐẮK MIL', delivery_loc=loc['S10-KHO1'], booking_type='EXPORT_FCL'),
             [('S10VT1', 3, ['EMPTY_RETURNED', 'EMPTY_RETURNED', 'RETURNING_EMPTY']), ('S10VT2', 3, ['UNLOADED', 'ARRIVED_AT_DELIVERY', 'LOADED_ON_VEHICLE'])]),
            ('S10.BK.002', 'S10-KH2', 6, dict(booking_number='MSCS10002', shipping_line='MSC', container_size='40HC', total_containers=4, commodity='Hồ tiêu', delivery_location='KHO LOGISTICS GIA LAI', delivery_loc=loc['S10-KHO3'], booking_type='EXPORT_FCL'),
             [('S10VT2', 2, ['EMPTY_RETURNED', 'ARRIVED_AT_PICKUP']), ('S10VT3', 2, ['EMPTY_RETURNED', 'READY'])]),
            ('S10.BK.003', 'S10-KH3', 3, dict(booking_number='COSS10003', shipping_line='COSCO', container_size='20DC', total_containers=5, commodity='Hạt điều', delivery_location='KHO SÓNG THẦN', delivery_loc=loc['S10-KHO2'], booking_type='EXPORT_FCL'),
             [('S10VT3', 3, ['UNLOADED', 'ARRIVED_AT_PICKUP', 'READY']), ('S10VT4', 2, ['LOADED_ON_VEHICLE', 'READY'])]),
        ]
        for code, kh, back, fields, plan in exports:
            bk = booking(code, kh, back, dem_start_date=today - datetime.timedelta(days=back - 1), free_time_demurrage=7,
                         det_start_date=today - datetime.timedelta(days=back - 1), free_time_detention=7, **fields)
            for sub_code, n, uptos in plan:
                with self.clock(self.at(back, 8, 30)):
                    alloc, _tok = vs.create_allocation(bk, subs[sub_code], n)
                for line, upto in enumerate(uptos, 1):
                    with self.clock(self.at(back, 9)):
                        trip = self.make_row(alloc, line, f'Tài xế {subs[sub_code].short_name} {line}', with_container=True)
                    if upto != 'READY':
                        trip = self.run_trip(trip, upto, back, hour=9)
                    else:
                        from apps.dispatch.models import DispatchTrip
                        DispatchTrip.objects.filter(pk=trip.pk).update(loading_date=today - datetime.timedelta(days=back))
                        trip = DispatchTrip.objects.get(pk=trip.pk)
                    self.ctx['trips'].append(trip)

        # ---- 3 đơn nhập theo B/L có danh sách cont
        imports = [
            ('S10.BL.001', 'S10-KH1', 8, 'MSC', 'MEDUS10001', 'HBLS10001', 'MSC ANNA 611N', 'Phân bón', 6, 100000, [('S10VT1', ['EMPTY_RETURNED', 'EMPTY_RETURNED', 'RETURNING_EMPTY']), ('S10VT4', ['UNLOADED', 'READY', 'READY'])]),
            ('S10.BL.002', 'S10-KH4', 4, 'ONE', 'ONES10002', 'HBLS10002', 'ONE HARMONY 042S', 'Máy móc', 4, 200000, [('S10VT2', ['EMPTY_RETURNED', 'ARRIVED_AT_DELIVERY']), ('S10VT3', ['LOADED_ON_VEHICLE', 'READY'])]),
            ('S10.BL.003', 'S10-KH2', 1, 'MSC', 'MEDUS10003', 'HBLS10003', 'MSC LUCIA 205W', 'Phân NPK', 3, 300000, [('S10VT1', ['READY', 'READY']), ('S10VT3', ['READY'])]),
        ]
        for code, kh, back, line_, mbl, hbl, vessel, cargo, n, serial0, plan in imports:
            with self.clock(self.at(back, 8)):
                bk = BookingOrder.objects.create(
                    booking_code=code, customer=cust[kh], booking_type='IMPORT_FCL', mbl_number=mbl, hbl_number=hbl, booking_number=mbl, shipping_line=line_,
                    vessel_voyage=vessel, container_size='40HC', total_containers=0, commodity=cargo, pickup_location='CẢNG CÁT LÁI', pickup_loc=loc['S10-CANG'],
                    delivery_location='KHO SÓNG THẦN', delivery_loc=loc['S10-KHO2'], dropoff_location='DEPOT TÂN CẢNG LONG BÌNH', dropoff_loc=loc['S10-DEPOT'],
                    eta=today - datetime.timedelta(days=back + 1), discharge_date=today - datetime.timedelta(days=back),
                    do_expiry=today + datetime.timedelta(days=5), port_of_loading='SHANGHAI', port_of_discharge='CÁT LÁI', loading_date=today - datetime.timedelta(days=back))
                CustomsDeclarationRef.objects.create(booking=bk, number=f'1061{serial0}', declared_on=today - datetime.timedelta(days=back), channel='GREEN')
                owner = ('MSCU', 'TGHU', 'CAIU')[serial0 // 100000 - 1]
                rows = [{'source_line': i, 'raw': self.iso(owner, serial0 + i), 'container_type': '40HC', 'seal_number': f'S10{serial0 + i}',
                         'gross_weight_kg': str(24000 + i * 120)} for i in range(1, n + 1)]
                cs.import_containers(bk, [r for r in rows if cs.validate_rows(bk, [r])[0]['ok']])
                cs.apply_free_time(bk)
            bcs = list(bk.containers.filter(is_deleted=False).order_by('line_no'))
            half = (len(bcs) + 1) // 2
            for (sub_code, uptos), group in zip(plan, (bcs[:half], bcs[half:])):
                if not group:
                    continue
                with self.clock(self.at(back, 8, 30)):
                    alloc = cs.assign(bk, [c.id for c in group], subs[sub_code])['allocation']
                rows_ = vs.rows_for(alloc, for_vendor=False)
                for r, upto in zip(rows_, uptos):
                    with self.clock(self.at(back, 9)):
                        trip = self.make_row(alloc, r['line_no'], f'Tài xế {subs[sub_code].short_name} {r["line_no"]}')
                    if upto != 'READY':
                        trip = self.run_trip(trip, upto, back, hour=9)
                    self.ctx['trips'].append(trip)
        from apps.dispatch.models import DispatchTrip
        # DET quá hạn một chuyến để minh họa cảnh báo
        t = next((t for t in self.ctx['trips'] if t.step_status not in ('EMPTY_RETURNED',)), None)
        if t:
            DispatchTrip.objects.filter(pk=t.pk).update(det_expiry_date=today - datetime.timedelta(days=1))
        # kiện hàng lẻ có seal trên một chuyến còn ở bước Sẵn sàng
        ready = next((t for t in self.ctx['trips'] if t.step_status == 'READY'), None)
        if ready:
            from apps.qr_tracking import service as qr
            qr.add_packages(ready, [{'seal_number': f'S10-LCL-{i:03d}', 'recipient_name': 'Đại lý Gia Nghĩa', 'weight_kg': 100 + i * 5, 'cbm': 1.1} for i in range(1, 5)])
        self.say(f'Vận hành: 3 booking xuất, 3 đơn B/L nhập, {DispatchTrip.objects.filter(booking_order__booking_code__startswith="S10.").count()} chuyến.')

    # ------------------------------------------------------------------ 5. tài chính: chi hộ, hóa đơn, bảng kê, thu chi
    def sec_finance(self):
        from django.core.exceptions import ValidationError
        from apps.billing.models import CashFlowCategory, CashTransaction
        from apps.customers.models import Customer
        from apps.dispatch.models import DispatchTrip
        from apps.gss import claims as cl
        from apps.gss import statements as stm
        from apps.gss.models import ChargeCode, CostClaim, Statement
        from apps.master_data.models import Subcontractor
        from core.sequences import next_code
        acc = self.user('demo_ketoan')
        boss = self.user('demo_ketoantruong')
        today = timezone.localdate()
        done = list(DispatchTrip.objects.filter(booking_order__booking_code__startswith='S10.', step_status='EMPTY_RETURNED').order_by('id'))
        if not done:
            self.say('Tài chính: chưa có chuyến hoàn tất (chạy phần logistics trước).')
            return
        # chi hộ + hóa đơn
        nang = ChargeCode.objects.get(code='NANG')
        if not CostClaim.objects.filter(description__startswith='[S10]').exists():
            for i, trip in enumerate(done[:8]):
                with self.clock(self.at(max(0, 8 - i), 14)):
                    claim = cl.submit_claim(trip, charge_code=nang, amount=Decimal('550000') + 50000 * (i % 3), description='[S10] Nâng cont tại Cát Lái',
                                            photo=png('hoadon.png', (180, 83, 9)), label='tài xế seed10')
                    if i == 5:
                        cl.review_claim(claim, approve=False, user=acc, note='Ảnh hóa đơn mờ, đề nghị chụp lại')
                    elif i < 6:
                        cl.review_claim(claim, approve=True, user=acc, note='')
                        try:
                            inv = cl.register_invoice({'seller_tax_code': '0300000001', 'series': '1C26TAA', 'number': str(2000 + i), 'buyer_name': trip.booking_order.customer.name,
                                                       'buyer_tax_code': trip.booking_order.customer.tax_code or '', 'total_amount': str(claim.amount)},
                                                      claim=claim, source='MANUAL', user=acc)
                            if i % 2 == 0:
                                cl.confirm_invoice(inv, user=boss, accept=True, note='')
                        except ValidationError as exc:
                            self.say(f'Hóa đơn chuyến {trip.trip_code}: {exc}')
        # bảng kê khách hàng và nhà xe cho 10 ngày
        d1, d2 = today - datetime.timedelta(days=self.days), today
        made = 0
        for c in Customer.objects.filter(code__startswith='S10-'):
            if Statement.objects.filter(customer=c).exists():
                continue
            try:
                st = stm.create('CUSTOMER', c, d1, d2, user=boss)
                if c.code != 'S10-KH4':        # KH4 để bảng kê ở trạng thái nháp
                    with self.clock(self.at(1, 16)):
                        stm.lock(st, boss)
                made += 1
            except ValidationError as exc:
                self.say(f'Bảng kê khách {c.code}: bỏ qua ({exc.messages[0] if hasattr(exc, "messages") else exc})')
        for s in Subcontractor.objects.filter(code__startswith='S10VT'):
            if Statement.objects.filter(subcontractor=s).exists():
                continue
            try:
                st = stm.create('VENDOR', s, d1, d2, user=boss)
                with self.clock(self.at(1, 16)):
                    stm.lock(st, boss)
                made += 1
            except ValidationError as exc:
                self.say(f'Bảng kê nhà xe {s.code}: bỏ qua ({exc.messages[0] if hasattr(exc, "messages") else exc})')
        # thu chi tiền mặt/ngân hàng
        if not CashTransaction.objects.filter(notes__startswith='[S10]').exists():
            kh1 = Customer.objects.get(code='S10-KH1')
            vt1 = Subcontractor.objects.get(code='S10VT1')
            rows = [('INFLOW', 'BANK', CashFlowCategory.FREIGHT_REVENUE, 19500000, 'CUSTOMER', kh1.name, 5),
                    ('INFLOW', 'BANK', CashFlowCategory.FREIGHT_REVENUE, 13000000, 'CUSTOMER', Customer.objects.get(code='S10-KH2').name, 3),
                    ('OUTFLOW', 'BANK', CashFlowCategory.SUBCONTRACTOR_PAYMENT, 15600000, 'SUBCONTRACTOR', vt1.name, 3),
                    ('OUTFLOW', 'CASH', CashFlowCategory.FUEL_PAYMENT, 4200000, '', 'Trạm xăng Petrolimex', 6),
                    ('OUTFLOW', 'CASH', CashFlowCategory.VEHICLE_MAINTENANCE, 2800000, '', 'Gara Hòa Bình', 2),
                    ('INFLOW', 'CASH', CashFlowCategory.REIMBURSABLE_COLLECTION, 1100000, 'CUSTOMER', kh1.name, 1)]
            for typ, method, cat, amount, ptype, pname, back in rows:
                CashTransaction.objects.create(code=next_code(CashTransaction, 'code', 'PT.S10.' if typ == 'INFLOW' else 'PC.S10.', 3), transaction_type=typ,
                                               payment_method=method, category=cat, amount=amount, transaction_date=today - datetime.timedelta(days=back),
                                               partner_type=ptype, partner_name=pname, notes='[S10] Giao dịch demo')
        self.say(f'Tài chính: chi hộ + hóa đơn cho {min(8, len(done))} chuyến, {made} bảng kê, 6 phiếu thu chi.')

    # ------------------------------------------------------------------ 6. bãi, sự cố
    def sec_depot(self):
        from apps.depot_yard import service as depot
        from apps.depot_yard.models import DepotContainerMovement
        from apps.dispatch.models import DispatchTrip
        from apps.exceptions.models import TripException
        from apps.personnel.models import Employee
        now = timezone.now()
        if not DepotContainerMovement.objects.filter(notes__startswith='[S10]').exists():
            yard = depot.default_yard()
            plan = [  # (số cont, trạng thái hàng, ngày vào, giờ lưu, ra không?)
                (self.iso('YARD', 100001), 'EMPTY', 9, False), (self.iso('YARD', 100002), 'FULL', 7, False), (self.iso('YARD', 100003), 'EMPTY', 6, True),
                (self.iso('YARD', 100004), 'FULL', 3, True), (self.iso('YARD', 100005), 'EMPTY', 2, False), (self.iso('YARD', 100006), 'FULL', 0, False)]
            for i, (cn, status, back, out) in enumerate(plan, 1):
                gate_in = (now - datetime.timedelta(days=back, hours=2)).isoformat()
                m, _w = depot.gate_in(yard, {'container_number': cn, 'in_vehicle_plate': f'48C-{i:03d}.{i + 10:02d}', 'cargo_status': status, 'container_type': '40HC',
                                              'in_driver_name': f'Tài xế bãi {i}', 'gate_in_at': gate_in, 'notes': '[S10] Xe vào bãi demo'}, label='seed10')
                depot.add_photos(m, 'IN', [png(f'cong_{i}.png')], label='seed10')
                if out:
                    depot.gate_out(m, {'out_vehicle_plate': f'48C-9{i:02d}.99', 'out_purpose': 'RETURN_EMPTY',
                                       'gate_out_at': (now - datetime.timedelta(days=max(back - 1, 0), hours=-0)).isoformat() if back else gate_in}, label='seed10')
        if not TripException.objects.filter(description__startswith='[S10]').exists():
            reporter = Employee.objects.get(code='S10-NV03')
            trips = list(DispatchTrip.objects.filter(booking_order__booking_code__startswith='S10.').order_by('id')[:12])
            kinds = [('PORT_CONGESTION', 'MEDIUM', True), ('DAMAGED_CONTAINER', 'HIGH', False), ('VEHICLE_BREAKDOWN', 'MEDIUM', True), ('WAREHOUSE_DELAY', 'LOW', True), ('TRAFFIC_ACCIDENT', 'CRITICAL', False)]
            for i, (kind, sev, resolved) in enumerate(kinds):
                if i * 2 >= len(trips):
                    break
                ex = TripException.objects.create(trip=trips[i * 2], exception_type=kind, severity=sev, description=f'[S10] Sự cố {kind.lower()} cần xử lý', reported_by=reporter,
                                                  is_resolved=resolved, resolution_note='Đã xử lý xong' if resolved else '')
                TripException.all_objects.filter(pk=ex.pk).update(created_at=self.at(max(8 - i * 2, 0), 11))
        self.say('Bãi: 6 lượt xe vào/ra, sự cố chuyến: 5 bản ghi.')

    # ------------------------------------------------------------------ 7. hành chính nhân sự
    def sec_hr(self):
        from apps.personnel import attendance as att
        from apps.personnel import contracts as ct
        from apps.personnel import hr_service as hs
        from apps.personnel import payroll as pay
        from apps.personnel.models import (CompanyAsset, Employee, EmployeeDependent, HRSettings, JobOpening, Candidate, LaborContract, LeaveRequest)
        today = timezone.localdate()
        HRSettings.objects.get_or_create(defaults={})
        staff = list(Employee.objects.filter(code__startswith='S10-', is_active=True).order_by('code'))
        # hợp đồng
        for i, e in enumerate(staff):
            number = f'HDLD.S10.{i + 1:03d}'
            if LaborContract.all_objects.filter(contract_number=number).exists():
                continue
            driver = e.role == 'DRIVER'
            c = ct.create_contract(e, {'contract_number': number, 'contract_type': 'INDEFINITE_TERM' if i % 2 == 0 else 'DEFINITE_TERM',
                                       'start_date': today - datetime.timedelta(days=365), 'end_date': None if i % 2 == 0 else today + datetime.timedelta(days=365),
                                       'base_salary': 9000000 if driver else 12000000 + i * 800000, 'insurance_salary': 8000000 if driver else 11000000,
                                       'allowance_amount': 1000000, 'subsidy_amount': 500000, 'is_social_insurance': True, 'is_taxable': True})
            ct.activate(c)
        for e, nm in ((staff[2], 'Nguyễn Gia Bảo'), (staff[5], 'Đặng Minh Khôi')):
            if not EmployeeDependent.objects.filter(employee=e, full_name=nm).exists():
                EmployeeDependent.objects.create(employee=e, full_name=nm, relationship='CHILD', start_date=today - datetime.timedelta(days=300))
        # nghỉ phép: một đơn đã duyệt (quá khứ), một chờ duyệt, một từ chối
        byu = {e.user.username: e for e in staff if e.user_id}
        if not LeaveRequest.objects.filter(reason__startswith='[S10]').exists():
            lead = byu['demo_truongdv']
            r1 = hs.create_leave(byu['demo_dieuvan1'], 'ANNUAL', today - datetime.timedelta(days=6), today - datetime.timedelta(days=5), False, '[S10] Việc gia đình')
            hs.review_leave(r1, lead, 'approve', 'Đồng ý')
            hs.create_leave(byu['demo_dieuvan2'], 'SICK', today - datetime.timedelta(days=1), today, False, '[S10] Nghỉ ốm có giấy bác sĩ')
            r3 = hs.create_leave(byu['demo_phutadv'], 'UNPAID', today + datetime.timedelta(days=3), today + datetime.timedelta(days=4), False, '[S10] Về quê')
            hs.review_leave(r3, lead, 'reject', 'Trùng đợt cao điểm xuất hàng')
        # chấm công các ngày làm việc trong 10 ngày (T2-T7), ghi đè bằng mã nghỉ cho đơn đã duyệt
        for back in range(self.days - 1, -1, -1):
            day = today - datetime.timedelta(days=back)
            if day.weekday() == 6:
                continue
            for e in staff:
                if e.join_date and e.join_date > day:
                    continue
                code, ot = 'X', 0
                if e.code == 'S10-NV03' and (today - datetime.timedelta(days=6) <= day <= today - datetime.timedelta(days=5)):
                    code = 'P'
                elif e.role == 'DRIVER' and back % 3 == 0:
                    ot = 2
                try:
                    att.set_day(e, day, code, ot, '')
                except Exception as exc:  # noqa: BLE001 - ngày bị khoá/ngoài hợp đồng
                    self.say(f'Chấm công {e.code} {day}: {exc}')
                    break
        # tuyển dụng
        op, _ = JobOpening.objects.get_or_create(title='[S10] Nhân viên điều vận', defaults=dict(department='DISPATCH', headcount=2, description='Điều hành container, làm việc ca xoay'))
        op2, _ = JobOpening.objects.get_or_create(title='[S10] Tài xế đầu kéo', defaults=dict(department='DISPATCH', headcount=3, description='Bằng FC, có kinh nghiệm cont 40 feet'))
        for opn, name, stage in ((op, 'Nguyễn Hoàng Phúc', 'INTERVIEW'), (op, 'Lê Thanh Tùng', 'SCREENING'), (op, 'Trần Mỹ Linh', 'OFFER'), (op2, 'Phạm Văn Thắng', 'NEW'), (op2, 'Huỳnh Quốc Việt', 'INTERVIEW')):
            c, created = Candidate.objects.get_or_create(opening=opn, full_name=name, defaults=dict(phone_number='0909000111', source='Zalo'))
            if created and stage != 'NEW':
                for st in ('SCREENING', 'INTERVIEW', 'OFFER'):
                    hs.move_candidate(c, st)
                    if st == stage:
                        break
        # tài sản
        for i, (nm, cat) in enumerate((('Laptop Dell Latitude', 'OTHER'), ('Điện thoại Samsung A55', 'OTHER'), ('Máy in Canon LBP', 'OTHER')), 1):
            a, created = CompanyAsset.objects.get_or_create(code=f'TS-S10-{i:02d}', defaults=dict(name=nm, category=cat, serial=f'SN-S10-{i:04d}', value=15000000 // i))
            if created and i < 3:
                hs.assign_asset(a, staff[i + 1], today - datetime.timedelta(days=7), 'Mới 100%')
        # bảng lương tháng hiện tại (nháp) và tháng trước nếu đủ chấm công
        pay.ensure_default_policies()
        from apps.personnel.models import PayrollPeriod
        if not PayrollPeriod.all_objects.filter(period_code=f'{today.year}-{today.month:02d}').exists():
            period = pay.create_period(today.year, today.month)
            try:
                pay.calculate(period, assume_full_attendance=True)
            except Exception as exc:  # noqa: BLE001
                self.say(f'Bảng lương {period.period_code}: không tính được ({exc})')
        self.say(f'Nhân sự: {len(staff)} hồ sơ có hợp đồng, chấm công {self.days} ngày, nghỉ phép, tuyển dụng, tài sản, bảng lương tháng này.')

    # ------------------------------------------------------------------ 8. công việc, chat, bản tin
    def sec_collab(self):
        from apps.collaboration import attachments as ca
        from apps.collaboration.api_views.chat_api import ensure_default_system_rooms
        from apps.collaboration.models import (
            ChatAttachment, ChatMessage, ChatParticipant, ChatRoom, CompanyPost, Notification, NotificationType, OfficeTask, PostCategory, PostComment,
            PostReadStatus, TaskActivityLog, TaskAttachment, TaskChecklist, TaskComment)
        from apps.collaboration.task_chat import create_group_room, notify_mentions, sync_task_room_participants
        from apps.dispatch.models import DispatchTrip
        from core.sequences import next_code
        U = self.user
        today = timezone.localdate()
        ensure_default_system_rooms()
        if OfficeTask.all_objects.filter(title__startswith='[S10]').exists():
            self.say('Cộng tác: dữ liệu S10 đã có, bỏ qua.')
            return
        trips = list(DispatchTrip.objects.filter(booking_order__booking_code__startswith='S10.').order_by('id'))
        trip = next((t for t in trips if t.step_status == 'EMPTY_RETURNED'), trips[0] if trips else None)

        def mk_task(title, back, reporter, assignee, dept='DISPATCH', priority='MEDIUM', status='TODO', followers=(), checklist=(), due=3, trip_obj=None, done_items=0):
            ts = self.at(back, 9)
            with self.clock(ts):
                code = next_code(OfficeTask, 'code', f'TK.{ts:%y%m}.', 3)
                t = OfficeTask.objects.create(code=code, title=f'[S10] {title}', description='Công việc demo 10 ngày: cần cập nhật tiến độ và đính kèm chứng cứ.',
                                              department=dept, priority=priority, status='TODO', reporter=U(reporter), assignee=U(assignee),
                                              start_date=ts.date(), due_date=ts.date() + datetime.timedelta(days=due), related_trip=trip_obj)
            OfficeTask.all_objects.filter(pk=t.pk).update(created_at=ts, updated_at=ts)
            t.refresh_from_db()
            t.followers.set([U(f) for f in followers])
            items = [TaskChecklist.objects.create(task=t, title=x, order=i) for i, x in enumerate(checklist)]
            for it in items:
                TaskChecklist.all_objects.filter(pk=it.pk).update(created_at=ts)
            TaskActivityLog.objects.create(task=t, user=U(reporter), action='Tạo công việc', description=f'Đã giao cho {assignee}')
            TaskActivityLog.objects.filter(task=t).update(created_at=ts)
            for u in [assignee, *followers]:
                n = Notification.objects.create(recipient=U(u), sender=U(reporter), notification_type=NotificationType.TASK_ASSIGNED, title=f'Bạn được giao: {t.title}',
                                                message=t.description[:80], target_type='TASK', target_id=t.id, link_url=f'/tasks/{t.hashid}/', is_read=back > 3)
                Notification.all_objects.filter(pk=n.pk).update(created_at=ts)
            for it in items[:done_items]:
                TaskChecklist.all_objects.filter(pk=it.pk).update(is_completed=True, completed_at=ts + datetime.timedelta(hours=5), completed_by=U(assignee))
            if status != 'TODO':
                upd = {'status': status}
                if status == 'DONE':
                    upd.update(completed_at=ts + datetime.timedelta(days=1), progress_percent=100)
                elif status == 'IN_PROGRESS':
                    upd.update(progress_percent=25 if not items else int(100 * done_items / max(len(items), 1)))
                OfficeTask.all_objects.filter(pk=t.pk).update(**upd)
                TaskActivityLog.objects.create(task=t, user=U(assignee), action='Đổi trạng thái', description=f'Chuyển sang {status}')
            t.refresh_from_db()
            return t

        t1 = mk_task('Đối chiếu bảng kê tháng với khách Minh Phúc', 9, 'demo_ketoantruong', 'demo_ketoan', 'ADMIN_ACC', 'HIGH', 'DONE', ['demo_giamdoc'], ['Lấy số liệu chuyến', 'Đối chiếu chi hộ', 'Gửi bảng kê'], 4, None, 3)
        t2 = mk_task('Xin lại hóa đơn nâng hạ chuyến lỗi ảnh', 7, 'demo_ketoantruong', 'demo_dieuvan1', 'DISPATCH', 'URGENT', 'IN_PROGRESS', ['demo_truongdv'], ['Gọi tài xế chụp lại', 'Nộp hóa đơn bản gốc'], 2, trip, 1)
        t3 = mk_task('Chuẩn bị xe cho booking Hạt điều Bình Phước', 3, 'demo_truongdv', 'demo_dieuvan2', 'DISPATCH', 'HIGH', 'IN_PROGRESS', ['demo_phutadv'], ['Chốt nhà xe', 'Báo biển số xe', 'Xác nhận lịch cắt cont'], 3, None, 1)
        t4 = mk_task('Làm tờ khai hải quan lô phân bón MSC', 4, 'demo_giamdoc', 'demo_haiquan', 'CUSTOMS', 'MEDIUM', 'REVIEW', [], ['Nhập tờ khai', 'Nộp phí'], 2, None, 2)
        t5 = mk_task('Bảo dưỡng định kỳ 3 đầu kéo', 2, 'demo_truongdv', 'demo_phutadv', 'DISPATCH', 'LOW', 'TODO', [], [], 7)
        t6 = mk_task('Rà soát danh mục khách hàng mới Q4', 1, 'demo_kinhdoanh', 'demo_sales', 'SALES', 'MEDIUM', 'TODO', ['demo_giamdoc'], ['Liệt kê khách mới', 'Gán nhân viên phụ trách'], 5)
        # đề xuất gia hạn đang chờ duyệt
        OfficeTask.all_objects.filter(pk=t3.pk).update(extension_status='PENDING', requested_deadline=t3.due_date + datetime.timedelta(days=2), extension_reason='Chờ nhà xe xác nhận biển số',
                                                       extension_requested_at=self.at(0, 8), extension_requested_by=U('demo_dieuvan2'))
        TaskActivityLog.objects.create(task=t3, user=U('demo_dieuvan2'), action='Đề xuất gia hạn', description='Đề xuất gia hạn thêm 2 ngày')
        n = Notification.objects.create(recipient=U('demo_truongdv'), sender=U('demo_dieuvan2'), notification_type=NotificationType.TASK_EXTENSION_REQUESTED,
                                        title=f'Đề xuất gia hạn: {t3.title}', message='Chờ nhà xe xác nhận biển số', target_type='TASK', target_id=t3.id, link_url=f'/tasks/{t3.hashid}/')
        # bình luận + đính kèm (task gắn chuyến lưu vào OPS/<tháng>/<B/L>/<cont>/Cong_Viec/)
        for task, who, text, back in ((t2, 'demo_dieuvan1', 'Đã gọi tài xế, sáng mai nộp lại ảnh.', 6), (t2, 'demo_ketoantruong', 'Nhớ chụp đủ 4 góc và dấu mộc.', 6), (t1, 'demo_ketoan', 'Đã gửi bảng kê, khách xác nhận.', 8)):
            c = TaskComment.objects.create(task=task, author=U(who), content=text)
            TaskComment.all_objects.filter(pk=c.pk).update(created_at=self.at(back, 15))
        cl = list(TaskChecklist.objects.filter(task=t2).order_by('order'))
        for fobj, chk in ((png('anh_hoadon_1.png', (180, 83, 9)), cl[0]), (png('anh_hoadon_2.png', (180, 83, 9)), cl[0]), (png('bien_ban.png'), None)):
            a = TaskAttachment(task=t2, original_name=fobj.name, file_size=fobj.size, uploaded_by=U('demo_dieuvan1'), checklist=chk)
            a.file.name = ca.store_task_file(t2, chk, fobj, U('demo_dieuvan1'))
            a.save()
            TaskAttachment.all_objects.filter(pk=a.pk).update(created_at=self.at(6, 16))
        # chat nhóm của công việc, nhắc tên, tệp đính kèm
        room = create_group_room(U('demo_ketoantruong'), f'Việc {t2.code} - hóa đơn nâng hạ', [U('demo_dieuvan1').id, U('demo_truongdv').id], 'Nhóm xử lý hóa đơn lỗi', task=t2)
        sync_task_room_participants(t2)
        talk = [('demo_ketoantruong', 'Chị Mai ơi, @demo_dieuvan1 xin lại ảnh hóa đơn giúp em nhé.', 6, False), ('demo_dieuvan1', 'Em nhận rồi, tài xế sẽ chụp lại trong ngày.', 6, False),
                ('demo_truongdv', '@demo_ketoantruong chị cần gấp trước thứ 6 đúng không?', 5, False), ('demo_dieuvan1', 'Đã có ảnh mới, gửi mọi người xem.', 4, True)]
        for who, text, back, with_file in talk:
            ts = self.at(back, 10)
            m = ChatMessage.objects.create(room=room, sender=U(who), content=text, related_task=t2 if with_file else None)
            ChatMessage.all_objects.filter(pk=m.pk).update(created_at=ts)
            notify_mentions(m, room, U(who))
            if with_file:
                f = png('hoadon_moi.png', (180, 83, 9))
                a = ChatAttachment(message=m, original_name=f.name, file_size=f.size, expires_at=timezone.now() + datetime.timedelta(days=30))
                a.file.name = ca.store_chat_file(room, t2, f, U(who), ts)
                a.save()
                ChatAttachment.all_objects.filter(pk=a.pk).update(created_at=ts)
            ChatRoom.all_objects.filter(pk=room.pk).update(last_message_at=ts)
        # tin trong kênh toàn công ty và kênh điều vận
        company_room = ChatRoom.objects.filter(room_type='COMPANY').first()
        dispatch_room = ChatRoom.objects.filter(room_type='DEPARTMENT', department='DISPATCH').first()
        for rm, who, text, back in ((company_room, 'demo_giamdoc', 'Chúc cả nhà tuần mới làm việc hiệu quả. Cuối tuần có họp tổng kết tháng.', 3), (dispatch_room, 'demo_truongdv', 'Nhắc cả nhóm: cập nhật trạng thái chuyến trước 17h mỗi ngày.', 2),
                                    (dispatch_room, 'demo_dieuvan2', 'Xe 61C-103 đã tới cổng cảng Cát Lái, đang chờ làm thủ tục.', 1)):
            if rm is None:
                continue
            ts = self.at(back, 8, 30)
            m = ChatMessage.objects.create(room=rm, sender=U(who), content=text)
            ChatMessage.all_objects.filter(pk=m.pk).update(created_at=ts)
            ChatRoom.all_objects.filter(pk=rm.pk).update(last_message_at=ts)
        # bản tin nội bộ
        cats = {}
        for code, name, color in (('MANAGEMENT', 'Thông báo từ Ban giám đốc', '#0d9488'), ('OPERATIONS', 'Vận hành', '#2563eb'), ('POLICIES', 'Chính sách và quy định', '#d97706'), ('EVENTS', 'Sự kiện nội bộ', '#7c3aed')):
            cats[code], _ = PostCategory.objects.get_or_create(code=code, defaults=dict(name=name, color=color))
        posts = [('Thông báo lịch nghỉ lễ Quốc khánh và trực cảng', 'MANAGEMENT', 'demo_giamdoc', True, True, 9, 'Công ty nghỉ lễ theo quy định, bộ phận điều vận trực luân phiên.'),
                 ('Quy định cập nhật chứng từ chuyến xe trước 17h hàng ngày', 'POLICIES', 'demo_truongdv', False, False, 7, 'Mọi chuyến phải có ảnh EIR/POD ở đúng bước trước giờ chốt.'),
                 ('Họp tổng kết tháng và vinh danh tài xế xuất sắc', 'EVENTS', 'demo_nhansu', False, False, 2, 'Thứ Sáu 16h tại phòng họp tầng 2, mời toàn thể nhân viên văn phòng.')]
        everyone = [e.user for e in __import__('apps.personnel.models', fromlist=['Employee']).Employee.objects.filter(user__isnull=False, code__startswith='S10-')]
        for title, cat, author, pinned, urgent, back, body in posts:
            ts = self.at(back, 9)
            p = CompanyPost.objects.create(title=f'[S10] {title}', category=cats[cat], author=U(author), summary=body[:100], content=body, is_pinned=pinned, is_urgent=urgent,
                                           target_department='ALL', is_published=True, published_at=ts, view_count=0)
            CompanyPost.all_objects.filter(pk=p.pk).update(created_at=ts)
            readers = everyone[: max(3, len(everyone) - back)]
            for u in readers:
                if u != U(author):
                    PostReadStatus.objects.get_or_create(post=p, user=u)
            CompanyPost.all_objects.filter(pk=p.pk).update(view_count=len(readers))
            for u in readers[:3]:
                if u != U(author):
                    Notification.objects.create(recipient=u, sender=U(author), notification_type=NotificationType.NEWS_URGENT if urgent else NotificationType.NEWS_NEW,
                                                title=title, message=body[:80], target_type='NEWS', target_id=p.id, link_url=f'/news/{p.hashid}/', is_read=back > 2)
        first = CompanyPost.objects.filter(title__startswith='[S10]').first()
        if first and not PostComment.objects.filter(post=first).exists():
            PostComment.objects.create(post=first, author=U('demo_dieuvan1'), content='Đã nhận thông tin, bộ phận điều vận sẽ sắp lịch trực.')
        self.say('Cộng tác: 6 công việc có checklist/bình luận/đính kèm, 1 nhóm chat theo việc, tin trong kênh chung, 3 bản tin, thông báo.')

    # ------------------------------------------------------------------ 9. cảnh báo DEM/DET
    def sec_alerts(self):
        try:
            call_command('notify_dem_det', verbosity=0)
            self.say('Đã chạy cảnh báo DEM/DET.')
        except Exception as exc:  # noqa: BLE001
            self.say(f'Cảnh báo DEM/DET: không chạy được ({exc}).')
