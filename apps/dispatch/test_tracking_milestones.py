"""Trang tra cứu của khách: giờ mốc lấy từ dấu thời gian thật của bước, không lấy chuỗi mô tả của timeline cũ."""
import re

from django.test import override_settings

from apps.dispatch import gss_workflow as wf
from apps.dispatch import gss_attachments as att
from apps.dispatch.test_gss import MEDIA, GssBase, png
from apps.dispatch.timeline_service import build_customer_milestones

TIME_RE = re.compile(r'^\d{2}:\d{2} \d{2}/\d{2}$')


@override_settings(MEDIA_ROOT=MEDIA)
class TrackingMilestoneTimes(GssBase):
    def test_done_milestones_use_real_step_timestamps(self):
        t = self.run_to(self.trip(), 'EMPTY_RETURNED')
        t.refresh_from_db()
        for m in build_customer_milestones(t):
            if m['step'] > 2 and m['is_done']:
                self.assertRegex(m['time'], TIME_RE, m)

    def test_pending_milestones_have_no_time(self):
        t = self.run_to(self.trip(), 'ARRIVED_AT_PICKUP')
        t.refresh_from_db()
        for m in build_customer_milestones(t):
            if not m['is_done']:
                self.assertEqual(m['time'], '', m)

    def test_public_page_hides_signature_label_without_pod(self):
        t = self.trip()
        r = self.client.get(f'/tracking/{t.tracking_token}/')
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'Có chữ ký xác nhận')

    def test_milestones_follow_seven_steps_for_every_shipment_type(self):
        """Mốc done tăng dần theo bước, đúng một mốc đang diễn ra, mốc 6 chỉ xong khi đã giao; hủy thì dừng."""
        for stype in ('IMPORT', 'EXPORT', 'DOMESTIC'):
            t = self.trip(n={'IMPORT': 1, 'EXPORT': 2, 'DOMESTIC': 3}[stype], cont={'IMPORT': 'CSQU3054383', 'EXPORT': 'MSKU9070809', 'DOMESTIC': 'TEMU6000003'}[stype])
            t.shipment_type = stype
            t.save(update_fields=['shipment_type'])
            prev_done = 0
            for step in wf.STEPS:
                if step != 'READY':
                    stage = wf.EVIDENCE_STAGE.get(step)
                    if stage and not wf.stage_file_count(t, stage):
                        att.add_attachments(t, stage, [png()])
                    t = wf.advance(t, step)
                t.refresh_from_db()
                ms = build_customer_milestones(t)
                done = sum(1 for m in ms if m['is_done'])
                self.assertGreaterEqual(done, prev_done, (stype, step))
                prev_done = done
                self.assertLessEqual(sum(1 for m in ms if m['is_active']), 1, (stype, step))
                if step != 'EMPTY_RETURNED':
                    self.assertFalse(ms[-1]['is_done'] and step in ('READY', 'ARRIVED_AT_PICKUP', 'LOADED_ON_VEHICLE'), (stype, step))
            self.assertTrue(all(m['is_done'] for m in ms), stype)
            self.assertFalse(any(m['is_active'] for m in ms), stype)

    def test_cancelled_trip_stops_after_first_milestone(self):
        t = self.trip()
        wf.cancel(t, user=self.staff, reason='Khách hủy lệnh')
        t.refresh_from_db()
        ms = build_customer_milestones(t)
        self.assertTrue(ms[0]['is_done'])
        self.assertFalse(any(m['is_done'] or m['is_active'] for m in ms[1:]))


@override_settings(MEDIA_ROOT=MEDIA)
class TrackingStatusBadge(GssBase):
    def test_badge_follows_step_status_not_legacy_status(self):
        t = self.trip()  # READY, trạng thái cũ vẫn DRAFT
        r = self.client.get(f'/tracking/{t.tracking_token}/')
        self.assertContains(r, wf.STEP_LABELS['READY'])
        self.assertNotContains(r, 'Chờ duyệt / Nháp')

    def test_badge_shows_cancelled(self):
        t = self.trip()
        wf.cancel(t, user=self.staff, reason='Khách hủy')
        r = self.client.get(f'/tracking/{t.tracking_token}/')
        self.assertContains(r, 'Đã hủy')
