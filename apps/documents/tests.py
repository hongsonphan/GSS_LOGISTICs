import os

from django.conf import settings
from django.contrib.auth.models import User
from django.test import Client
from rest_framework.test import APIClient

from apps.dispatch import gss_attachments as att
from apps.dispatch.test_gss import GssBase, png
from apps.documents.models import ArchiveBundle, StoredFile, TripDocument, register_stored_file
from apps.personnel.models import Employee, EmployeeRole
from core.models import Company

PW = 'pw-Test-12345'


def staff(name, role, phone, company=None):
    u = User.objects.create_user(name, password=PW, email=f'{name}@example.test')
    kw = {'company': company} if company is not None else {}
    Employee.objects.create(user=u, code=name.upper()[:12], full_name=name, phone_number=phone, role=role, **kw)
    return u


class StoredFileTests(GssBase):
    def test_upload_creates_stored_file_with_company_and_size(self):
        t = self.trip()
        doc = att.add_attachments(t, 'PICKUP', [png()])[0]
        doc.refresh_from_db()
        sf = doc.stored_file
        self.assertIsNotNone(sf)
        self.assertEqual(sf.company_id, t.company_id)
        self.assertEqual(doc.file_path, f'/media/{sf.rel_path}')
        self.assertGreater(sf.size_bytes, 0)
        self.assertEqual(sf.storage_state, StoredFile.State.LIVE)
        self.assertIsNotNone(sf.public_id)

    def test_same_path_reuses_one_stored_file(self):
        t = self.trip()
        doc = att.add_attachments(t, 'PICKUP', [png()])[0]
        again = register_stored_file(t.company, doc.file_path)
        self.assertEqual(again.pk, doc.stored_file_id)
        self.assertEqual(StoredFile.all_objects.filter(rel_path=again.rel_path).count(), 1)

    def test_soft_delete_keeps_stored_file(self):
        t = self.trip()
        doc = att.add_attachments(t, 'PICKUP', [png()])[0]
        doc.delete()
        self.assertTrue(TripDocument.all_objects.get(pk=doc.pk).is_deleted)
        self.assertTrue(StoredFile.all_objects.filter(pk=doc.stored_file_id, is_deleted=False).exists())

    def test_non_media_path_gets_no_stored_file(self):
        self.assertIsNone(register_stored_file(None, 'https://x/y.jpg'))


class DocumentsApiTests(GssBase):
    def setUp(self):
        super().setUp()
        self.t = self.trip()
        self.doc = att.add_attachments(self.t, 'PICKUP', [png()])[0]
        self.pid = str(self.doc.stored_file.public_id)
        self.dispatcher = staff('dv_doc', EmployeeRole.DISPATCHER, '0955000001')
        self.accountant = staff('kt_doc', EmployeeRole.ACCOUNTANT, '0955000002')
        self.driver = staff('tx_doc', EmployeeRole.DRIVER, '0955000003')

    def api(self, user):
        c = APIClient()
        c.force_authenticate(user)
        return c

    def test_dispatcher_lists_filters_and_sees_tree_and_summary(self):
        c = self.api(self.dispatcher)
        data = c.get('/api/documents/files/').json()['data']
        self.assertEqual(data['total'], 1)
        item = data['items'][0]
        self.assertEqual((item['id'], item['stage'], item['review']), (self.pid, 'PICKUP', 'pending'))
        self.assertTrue(item['url'].startswith('/media/GPX_Storage/'))
        self.assertEqual(c.get('/api/documents/files/', {'stage': 'DELIVERY'}).json()['data']['total'], 0)
        self.assertEqual(c.get('/api/documents/files/', {'q': self.t.container_number}).json()['data']['total'], 1)
        tree = c.get('/api/documents/tree/').json()['data']
        self.assertEqual(tree[0]['bls'][0]['conts'][0]['count'], 1)
        s = c.get('/api/documents/summary/').json()['data']
        self.assertEqual((s['files'], s['pending']), (1, 1))

    def test_options_lists_only_customers_with_documents(self):
        o = self.api(self.dispatcher).get('/api/documents/options/').json()['data']
        self.assertEqual([c['label'] for c in o['customers']], [self.customer.name])
        self.assertEqual(len(o['vendors']), 1)
        self.assertIn('PICKUP', [s['key'] for s in o['stages']])

    def test_accountant_can_view_but_not_approve(self):
        c = self.api(self.accountant)
        self.assertEqual(c.get('/api/documents/files/').status_code, 200)
        r = c.post(f'/api/documents/files/{self.pid}/review/', {'action': 'approve'}, format='json')
        self.assertEqual(r.status_code, 403)

    def test_driver_has_no_access(self):
        c = self.api(self.driver)
        self.assertEqual(c.get('/api/documents/files/').status_code, 403)
        self.assertEqual(c.get('/api/documents/zip/', {'cont': self.t.container_number}).status_code, 403)

    def test_dispatcher_approves_and_rejects_with_reason(self):
        c = self.api(self.dispatcher)
        bad = c.post(f'/api/documents/files/{self.pid}/review/', {'action': 'reject', 'reason': 'x'}, format='json')
        self.assertEqual(bad.status_code, 400)
        r = c.post(f'/api/documents/files/{self.pid}/review/', {'action': 'reject', 'reason': 'Ảnh mờ, chụp lại'}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.doc.refresh_from_db()
        self.assertEqual((self.doc.is_verified, self.doc.reject_reason), (False, 'Ảnh mờ, chụp lại'))
        self.assertEqual(c.get('/api/documents/files/', {'verify': 'rejected'}).json()['data']['total'], 1)
        c.post(f'/api/documents/files/{self.pid}/review/', {'action': 'approve'}, format='json')
        self.doc.refresh_from_db()
        self.assertEqual((self.doc.is_verified, self.doc.reject_reason), (True, ''))
        self.assertEqual(c.get('/api/documents/files/', {'verify': 'verified'}).json()['data']['total'], 1)

    def test_missing_evidence_follows_workflow(self):
        c = self.api(self.dispatcher)
        self.assertEqual(c.get('/api/documents/missing/').json()['data'], [])
        t2 = self.trip(2, cont='MSKU1234565')
        self.run_to(t2, 'LOADED_ON_VEHICLE')
        TripDocument.objects.filter(trip=t2, workflow_stage='PICKUP').update(is_deleted=True)  # ảnh bị gỡ sau khi đã qua bước
        miss = c.get('/api/documents/missing/').json()['data']
        self.assertEqual([(m['cont'], m['stage']) for m in miss], [('MSKU1234565', 'PICKUP')])

    def test_zip_by_cont(self):
        c = self.api(self.dispatcher)
        r = c.get('/api/documents/zip/', {'cont': self.t.container_number})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r['Content-Type'], 'application/zip')
        self.assertEqual(c.get('/api/documents/zip/').status_code, 400)

    def test_settings_default_and_validation(self):
        admin = self.api(self.staff)
        d = admin.get('/api/documents/settings/').json()['data']
        self.assertEqual((d['archive_after_months'], d['archive_enabled']), (6, False))
        self.assertEqual(admin.put('/api/documents/settings/', {'archive_after_months': 0}, format='json').status_code, 400)
        r = admin.put('/api/documents/settings/', {'archive_after_months': 9, 'archive_enabled': True}, format='json')
        self.assertEqual(r.json()['data'], {'archive_enabled': True, 'archive_after_months': 9})
        self.assertEqual(self.api(self.dispatcher).put('/api/documents/settings/', {'archive_after_months': 3}, format='json').status_code, 403)


class DocumentsTenantTests(GssBase):
    def setUp(self):
        super().setUp()
        self.t = self.trip()
        self.doc = att.add_attachments(self.t, 'PICKUP', [png()])[0]
        self.other = Company.objects.create(code='B_DOCS', name='Công ty B')
        self.boss_b = staff('gd_b_doc', EmployeeRole.DIRECTOR, '0966000001', self.other)

    def test_other_company_sees_nothing_and_cannot_review(self):
        c = APIClient()
        c.force_authenticate(self.boss_b)
        self.assertEqual(c.get('/api/documents/files/').json()['data']['total'], 0)
        self.assertEqual(c.get('/api/documents/tree/').json()['data'], [])
        r = c.post(f'/api/documents/files/{self.doc.stored_file.public_id}/review/', {'action': 'approve'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.doc.refresh_from_db()
        self.assertFalse(self.doc.is_verified)

    def test_storage_file_openable_by_own_company_only(self):
        own = staff('dv_own_doc', EmployeeRole.DISPATCHER, '0966000002')
        self.assertTrue(os.path.isfile(os.path.join(str(settings.MEDIA_ROOT), self.doc.stored_file.rel_path)))
        for user, code in ((own, 200), (self.boss_b, 404)):
            c = Client()
            c.force_login(user)
            self.assertEqual(c.get(self.doc.file_path).status_code, code, user.username)

    def test_archive_zip_needs_permission_and_own_company(self):
        from apps.documents.models import ArchiveBundle
        os.makedirs(os.path.join(str(settings.MEDIA_ROOT), 'Archive/2026'), exist_ok=True)
        with open(os.path.join(str(settings.MEDIA_ROOT), 'Archive/2026/X.zip'), 'wb') as fh:
            fh.write(b'PK')
        ArchiveBundle.objects.create(company=self.t.company, bl_key='X', rel_path='Archive/2026/X.zip', file_count=1)
        director = staff('gd_a_doc', EmployeeRole.DIRECTOR, '0966000004')
        dispatcher = staff('dv_arch_doc', EmployeeRole.DISPATCHER, '0966000003')
        for user, code in ((director, 200), (dispatcher, 404), (self.boss_b, 404)):
            c = Client()
            c.force_login(user)
            self.assertEqual(c.get('/media/Archive/2026/X.zip').status_code, code, user.username)

    def test_archive_without_bundle_record_is_hidden(self):
        os.makedirs(os.path.join(str(settings.MEDIA_ROOT), 'Archive/2026'), exist_ok=True)
        with open(os.path.join(str(settings.MEDIA_ROOT), 'Archive/2026/Y.zip'), 'wb') as fh:
            fh.write(b'PK')
        c = Client()
        c.force_login(staff('gd_a2_doc', EmployeeRole.DIRECTOR, '0966000005'))
        self.assertEqual(c.get('/media/Archive/2026/Y.zip').status_code, 404)


class Custom404Tests(GssBase):
    def test_html_404_uses_own_page_even_in_debug(self):
        c = Client()
        c.force_login(self.staff)
        for debug in (True, False):
            with self.settings(DEBUG=debug):
                page = c.get('/khong-co-trang-nay/')
                self.assertEqual(page.status_code, 404)
                self.assertIn('Giải Pháp Xanh', page.content.decode())
                self.assertNotIn('URLconf', page.content.decode())
                media = c.get('/media/Storage/khong-co.jpg')
                self.assertEqual(media.status_code, 404)
                self.assertIn('Không mở được tệp', media.content.decode())

    def test_api_404_stays_json(self):
        c = Client()
        c.force_login(self.staff)
        with self.settings(DEBUG=True):
            r = c.get('/api/khong-co/')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()['error_code'], 'ERR_404')


class NamingRuleTests(GssBase):
    """Quy tắc đặt tên chuẩn ngay khi lưu: [Số_BL]_[Số_Cont]_[Mã_Vendor]_[Loại]_[YYYYMMDD]_[STT].ext (docs/17, apps/gss/docs.py)."""

    def setUp(self):
        import shutil
        import tempfile
        from django.test import override_settings
        super().setUp()
        tmp = tempfile.mkdtemp(prefix='gss_naming_')
        ov = override_settings(MEDIA_ROOT=tmp)  # mỗi test một thư mục media riêng: STT không bị file của test khác làm lệch
        ov.enable()
        self.addCleanup(ov.disable)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

    def name_of(self, doc):
        return os.path.basename(doc.file_path)

    def test_original_name_is_replaced_at_save_time(self):
        import re
        t = self.trip()
        d = att.add_attachments(t, 'PICKUP', [png('IMG_001.png')])[0]
        n = self.name_of(d)
        self.assertNotIn('IMG_001', n)
        self.assertRegex(n, r'^[A-Z0-9]+_CSQU3054383_[A-Z0-9]+_EIR_\d{8}_01\.jpg$')  # không hậu tố ngẫu nhiên
        month = t.created_at.astimezone().strftime('%Y_%m')
        self.assertTrue(d.file_path.startswith(f'/media/GPX_Storage/{month}/'))
        self.assertIn('/CSQU3054383/Chung_Tu_Hanh_Trinh/', d.file_path)
        self.assertTrue(re.search(r'/GPX_Storage/\d{4}_\d{2}/[A-Z0-9]+/', d.file_path))

    def test_stt_increases_and_names_never_collide_across_stages(self):
        t = self.trip()
        a = att.add_attachments(t, 'PICKUP', [png('a.png'), png('b.png')])
        t = self.run_to(t, 'RETURNING_EMPTY')
        c = att.add_attachments(t, 'EMPTY_RETURN', [png('c.png')])
        names = [self.name_of(d) for d in a + c]
        self.assertEqual(len(set(names)), len(names))
        self.assertEqual([n.rsplit('_', 1)[1].split('.')[0] for n in names], ['01', '02', '03'])  # PICKUP và EMPTY_RETURN cùng loại EIR, STT chung
        self.assertTrue(all('_EIR_' in n for n in names))

    def test_deleted_file_keeps_its_stt(self):
        t = self.trip()
        a = att.add_attachments(t, 'PICKUP', [png()])[0]
        a.delete()
        b = att.add_attachments(t, 'PICKUP', [png()])[0]
        self.assertTrue(self.name_of(a).endswith('_01.jpg'))
        self.assertTrue(self.name_of(b).endswith('_02.jpg'))

    def test_zip_uses_same_name_as_disk(self):
        import io
        import zipfile
        t = self.trip()
        d = att.add_attachments(t, 'PICKUP', [png('IMG_9.png')])[0]
        r = self.client_for_staff().get('/api/documents/zip/', {'cont': t.container_number})
        self.assertEqual(r.status_code, 200)
        names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
        self.assertEqual([os.path.basename(n) for n in names if not n.endswith('.txt')], [self.name_of(d)])

    def client_for_staff(self):
        c = APIClient()
        c.force_authenticate(self.staff)
        return c

    def test_invoice_photo_follows_rule_with_inv_code(self):
        from apps.gss import claims as cl
        from apps.gss import pricing as pr
        from apps.gss.models import ChargeCode
        pr.ensure_default_charge_codes()
        t = self.trip()
        claim = cl.submit_claim(t, charge_code=ChargeCode.objects.get(code='NANG'), amount=550000, photo=png('hoadon.png'), label='tài xế')
        n = os.path.basename(claim.photo_path)
        self.assertRegex(n, r'^[A-Z0-9]+_CSQU3054383_[A-Z0-9]+_INV_\d{8}_01\.(jpg|png)$')
        self.assertIn('/Hoa_Don_Nang_Ha_OCR/', claim.photo_path)
        sf = StoredFile.objects.get(rel_path=claim.photo_path[len('/media/'):])
        self.assertEqual(sf.company_id, t.company_id)
        # nhân viên cùng công ty mở được, công ty khác thì 404
        other = Company.objects.create(code='B_NAME', name='Công ty B')
        boss_b = staff('gd_b_name', EmployeeRole.DIRECTOR, '0977000001', other)
        own = staff('dv_name', EmployeeRole.DISPATCHER, '0977000002')
        for user, code in ((own, 200), (boss_b, 404)):
            c = Client()
            c.force_login(user)
            self.assertEqual(c.get(claim.photo_path).status_code, code, user.username)


    def test_legacy_name_with_random_suffix_gets_standard_name_in_zip(self):
        from apps.gss import docs as dc
        t = self.trip()
        legacy = f'/media/Storage/2026_11/X/Y/Chung_Tu_Hanh_Trinh/{dc.bl_of(t)}_CSQU3054383_3PL001_EIR_20261130_01_6a4e.jpg'
        self.assertEqual(dc._arc_name(t, 'EIR', t.created_at, 4, legacy), dc.standard_name(t, 'EIR', t.created_at, 4, legacy))
        fresh = f'/media/Storage/2026_11/X/Y/Chung_Tu_Hanh_Trinh/{dc.bl_of(t)}_CSQU3054383_3PL001_EIR_20261130_07.jpg'
        self.assertEqual(dc._arc_name(t, 'EIR', t.created_at, 4, fresh), os.path.basename(fresh))


class StorageRootAndRenameTests(GssBase):
    """Gốc <MÃ>_Storage theo công ty và lệnh rename_stored_files (docs/17)."""

    def setUp(self):
        import shutil
        import tempfile
        from django.test import override_settings
        super().setUp()
        tmp = tempfile.mkdtemp(prefix='gss_rename_')
        ov = override_settings(MEDIA_ROOT=tmp)
        ov.enable()
        self.addCleanup(ov.disable)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)

    def run_cmd(self, *args):
        import io
        from django.core.management import call_command
        out = io.StringIO()
        call_command('rename_stored_files', *args, stdout=out)
        return out.getvalue()

    def make_legacy(self, doc):
        """Đưa file về dạng cũ: gốc Storage/, tên có hậu tố ngẫu nhiên; DB trỏ vào đó."""
        old_rel = f'Storage/2026_01/OLD/OLD/Chung_Tu_Hanh_Trinh/legacy_IMG_0001_6a4e.jpg'
        src = os.path.join(str(settings.MEDIA_ROOT), doc.stored_file.rel_path)
        dst = os.path.join(str(settings.MEDIA_ROOT), old_rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        os.replace(src, dst)
        sf = doc.stored_file
        sf.rel_path = old_rel
        sf.save(update_fields=['rel_path'])
        TripDocument.all_objects.filter(pk=doc.pk).update(file_path=f'/media/{old_rel}')
        return old_rel

    def test_company_gets_its_own_storage_root(self):
        from apps.gss import docs as dc
        t = self.trip()
        other = Company.objects.create(code='B_ROOT', name='Công ty B')
        self.assertEqual(dc.storage_root(t), 'GPX_Storage')
        t.company = other
        self.assertEqual(dc.storage_root(t), f'C{other.pk:03d}_Storage')

    def test_dry_run_changes_nothing_then_apply_renames_and_keeps_record(self):
        t = self.trip()
        doc = att.add_attachments(t, 'PICKUP', [png()])[0]
        public_id = doc.stored_file.public_id
        old_rel = self.make_legacy(doc)
        out = self.run_cmd()
        self.assertIn('CHẠY THỬ', out)
        self.assertTrue(os.path.isfile(os.path.join(str(settings.MEDIA_ROOT), old_rel)))
        doc.refresh_from_db()
        self.assertEqual(doc.file_path, f'/media/{old_rel}')
        out = self.run_cmd('--apply')
        self.assertIn('ĐÃ ĐỔI: 1 file', out)
        doc.refresh_from_db()
        n = os.path.basename(doc.file_path)
        self.assertRegex(n, r'^[A-Z0-9]+_CSQU3054383_[A-Z0-9]+_EIR_\d{8}_01\.jpg$')
        self.assertTrue(doc.file_path.startswith('/media/GPX_Storage/'))
        self.assertTrue(os.path.isfile(os.path.join(str(settings.MEDIA_ROOT), doc.file_path[len('/media/'):])))
        self.assertFalse(os.path.exists(os.path.join(str(settings.MEDIA_ROOT), old_rel)))   # file cũ đã chuyển đi, không nhân đôi
        self.assertEqual(doc.capture_meta['renamed_from'], f'/media/{old_rel}')
        doc.stored_file.refresh_from_db()
        self.assertEqual((doc.stored_file.public_id, doc.stored_file.rel_path), (public_id, doc.file_path[len('/media/'):]))
        self.assertEqual(StoredFile.all_objects.filter(rel_path=old_rel).count(), 0)
        again = self.run_cmd('--apply')   # chạy lại không làm gì
        self.assertIn('ĐÃ ĐỔI: 0 file', again)

    def test_missing_file_is_reported_and_record_untouched(self):
        t = self.trip()
        doc = att.add_attachments(t, 'PICKUP', [png()])[0]
        old_rel = self.make_legacy(doc)
        os.remove(os.path.join(str(settings.MEDIA_ROOT), old_rel))
        out = self.run_cmd('--apply')
        self.assertIn('thiếu file 1', out)
        doc.refresh_from_db()
        self.assertEqual(doc.file_path, f'/media/{old_rel}')

    def test_legacy_claim_photo_moves_to_inv_folder(self):
        from django.core.files.storage import default_storage
        from apps.gss import claims as cl
        from apps.gss import pricing as pr
        from apps.gss.models import ChargeCode
        pr.ensure_default_charge_codes()
        t = self.trip()
        claim = cl.submit_claim(t, charge_code=ChargeCode.objects.get(code='NANG'), amount=550000, photo=png('hd.png'), label='tài xế')
        old = default_storage.save('gss_claims/legacy/abcd_hoadon.png', open(os.path.join(str(settings.MEDIA_ROOT), claim.photo_path[len('/media/'):]), 'rb'))
        claim.photo_path = f'/media/{old}'
        claim.save(update_fields=['photo_path'])
        self.run_cmd('--apply')
        claim.refresh_from_db()
        self.assertIn('/GPX_Storage/', claim.photo_path)
        self.assertIn('/Hoa_Don_Nang_Ha_OCR/', claim.photo_path)
        self.assertRegex(os.path.basename(claim.photo_path), r'_INV_\d{8}_\d{2}\.(jpg|png)$')
        self.assertFalse(os.path.exists(os.path.join(str(settings.MEDIA_ROOT), old)))


class ArchiveTests(GssBase):
    """Nén lưu trữ theo B/L (docs/17, GĐ4)."""

    def setUp(self):
        import shutil
        import tempfile
        from django.test import override_settings
        super().setUp()
        tmp = tempfile.mkdtemp(prefix='gss_archive_')
        ov = override_settings(MEDIA_ROOT=tmp)
        ov.enable()
        self.addCleanup(ov.disable)
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.booking.total_containers = 1   # B/L chỉ có 1 cont để một chuyến hạ rỗng là đóng hồ sơ
        self.booking.save()
        self.t = self.run_to(self.trip(), 'EMPTY_RETURNED')
        self.docs = list(TripDocument.objects.filter(trip=self.t).order_by('id'))
        self.company = self.booking.company
        self.original = {d.pk: open(os.path.join(str(settings.MEDIA_ROOT), d.stored_file.rel_path), 'rb').read() for d in self.docs}

    def disk(self, doc):
        return os.path.join(str(settings.MEDIA_ROOT), doc.stored_file.rel_path)

    def archive(self, months=0, apply=True):
        from apps.documents import archive as ar
        return ar.run(self.company, months, apply=apply)

    def test_dry_run_and_months_threshold_change_nothing(self):
        r = self.archive(apply=False)
        self.assertEqual((len(r), r[0]['files']), (1, len(self.docs)))
        self.assertTrue(all(os.path.isfile(self.disk(d)) for d in self.docs))
        self.assertEqual(self.archive(months=6), [])   # mới đóng hồ sơ: chưa đủ 6 tháng
        self.assertFalse(ArchiveBundle.objects.exists())

    def test_open_booking_is_not_archived(self):
        self.booking.total_containers = 2   # còn một cont chưa điều: chưa đóng hồ sơ
        self.booking.save()
        self.assertEqual(self.archive(), [])

    def test_archive_keeps_records_removes_loose_files_and_still_serves(self):
        r = self.archive()
        self.assertEqual((r[0]['files'], r[0]['deleted']), (len(self.docs), len(self.docs)))
        bundle = ArchiveBundle.objects.get()
        self.assertRegex(bundle.rel_path, r'^GPX_Archive/\d{4}/[A-Z0-9]+\.zip$')
        self.assertEqual((bundle.file_count, bool(bundle.sha256)), (len(self.docs), True))
        for d in self.docs:
            d.refresh_from_db()
            sf = d.stored_file
            sf.refresh_from_db()
            self.assertEqual((sf.storage_state, sf.archive_id), (StoredFile.State.ARCHIVED, bundle.id))
            self.assertFalse(os.path.exists(self.disk(d)))   # ảnh lẻ đã xóa
            self.assertFalse(d.is_deleted)                    # bản ghi chứng từ còn nguyên
        # mở lại file đã nén: nội dung giống hệt bản gốc
        c = Client()
        c.force_login(self.staff)
        for d in self.docs:
            res = c.get(d.file_path)
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.content, self.original[d.pk])
        # danh sách cho biết file đã nén; zip theo B/L vẫn gom đủ
        api = APIClient()
        api.force_authenticate(self.staff)
        items = api.get('/api/documents/files/').json()['data']['items']
        self.assertTrue(all(i['archived'] for i in items))
        import io
        import zipfile
        z = api.get('/api/documents/zip/', {'cont': self.t.container_number})
        names = [n for n in zipfile.ZipFile(io.BytesIO(z.content)).namelist() if not n.endswith('.txt')]
        self.assertEqual(len(names), len(self.docs))
        self.assertEqual(self.archive(), [])   # chạy lại: không còn file nào để nén

    def test_other_company_cannot_open_archived_file(self):
        self.archive()
        other = Company.objects.create(code='B_ARCH', name='Công ty B')
        c = Client()
        c.force_login(staff('gd_b_arch', EmployeeRole.DIRECTOR, '0988000001', other))
        self.assertEqual(c.get(self.docs[0].file_path).status_code, 404)

    def test_tampered_file_stops_archiving_and_keeps_everything(self):
        from apps.documents import archive as ar
        victim = self.docs[0]
        sf = victim.stored_file
        sf.sha256 = 'a' * 64   # sha256 ghi lúc lưu khác nội dung hiện tại = file bị sửa
        sf.save(update_fields=['sha256'])
        r = ar.run(self.company, 0, apply=True)
        self.assertIn('error', r[0])
        self.assertFalse(ArchiveBundle.objects.exists())
        self.assertTrue(all(os.path.isfile(self.disk(d)) for d in self.docs))
        zips = [f for _r, _d, fs in os.walk(os.path.join(str(settings.MEDIA_ROOT), 'GPX_Archive')) for f in fs] if os.path.isdir(os.path.join(str(settings.MEDIA_ROOT), 'GPX_Archive')) else []
        self.assertEqual(zips, [])   # không để lại zip dở

    def test_failed_verification_never_deletes_loose_files(self):
        from unittest import mock
        from apps.documents import archive as ar
        with mock.patch.object(ar.zipfile.ZipFile, 'testzip', return_value='x.jpg'):
            r = self.archive()
        self.assertIn('error', r[0])
        self.assertFalse(ArchiveBundle.objects.exists())
        self.assertTrue(all(os.path.isfile(self.disk(d)) for d in self.docs))

    def test_restore_puts_files_back(self):
        from django.core.management import call_command
        self.archive()
        bundle = ArchiveBundle.objects.get()
        import io
        out = io.StringIO()
        call_command('archive_stored_files', '--restore', str(bundle.pk), stdout=out)
        self.assertIn(f'Đã khôi phục {len(self.docs)} file', out.getvalue())
        for d in self.docs:
            self.assertEqual(open(self.disk(d), 'rb').read(), self.original[d.pk])
            d.stored_file.refresh_from_db()
            self.assertEqual(d.stored_file.storage_state, StoredFile.State.LIVE)

    def test_command_respects_company_switch(self):
        import io
        from django.core.management import call_command
        out = io.StringIO()
        call_command('archive_stored_files', '--apply', stdout=out)   # công ty chưa bật nén
        self.assertIn('chưa bật nén', out.getvalue())
        self.assertFalse(ArchiveBundle.objects.exists())
        out = io.StringIO()
        call_command('archive_stored_files', '--apply', '--force', '--months', '0', stdout=out)
        self.assertIn('ĐÃ NÉN', out.getvalue())
        self.assertTrue(ArchiveBundle.objects.exists())


class Sha256OnUploadTests(GssBase):
    def test_sha256_is_recorded_when_file_is_saved(self):
        import hashlib
        t = self.trip()
        d = att.add_attachments(t, 'PICKUP', [png()])[0]
        sf = d.stored_file
        full = os.path.join(str(settings.MEDIA_ROOT), sf.rel_path)
        self.assertEqual(sf.sha256, hashlib.sha256(open(full, 'rb').read()).hexdigest())
