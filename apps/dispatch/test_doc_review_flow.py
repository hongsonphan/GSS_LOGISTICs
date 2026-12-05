"""Luồng chứng từ: loại theo chặng, bắt buộc đúng loại mới qua bước, yêu cầu bổ sung, hoàn tất đối chiếu, một đường tải duy nhất."""
from django.core.exceptions import ValidationError
from django.test import override_settings
from rest_framework.test import APIClient

from apps.dispatch import gss_attachments as att
from apps.dispatch import gss_workflow as wf
from apps.dispatch.test_gss import MEDIA, GssBase, png
from apps.documents import service as svc
from apps.documents.models import TripDocument


@override_settings(MEDIA_ROOT=MEDIA)
class StageDocTypes(GssBase):
    def test_default_type_is_required_type_of_stage(self):
        t = wf.advance(self.trip(), 'ARRIVED_AT_PICKUP')
        d = att.add_attachments(t, 'PICKUP', [png()])[0]
        self.assertEqual(d.document_type, 'EIR_PICKUP')

    def test_driver_picks_type_and_it_is_saved_in_right_stage(self):
        t = wf.advance(self.trip(), 'ARRIVED_AT_PICKUP')
        d = att.add_attachments(t, 'PICKUP', [png()], doc_type='SEAL')[0]
        self.assertEqual((d.document_type, d.workflow_stage), ('SEAL_IMAGE', 'PICKUP'))

    def test_type_not_allowed_in_stage_is_rejected(self):
        t = wf.advance(self.trip(), 'ARRIVED_AT_PICKUP')
        with self.assertRaisesMessage(ValidationError, 'chỉ nhận các loại'):
            att.add_attachments(t, 'PICKUP', [png()], doc_type='POD')
        with self.assertRaises(ValidationError):
            att.add_attachments(t, 'PICKUP', [png()], doc_type='INVOICE')

    def test_only_required_type_unlocks_next_step(self):
        t = wf.advance(self.trip(), 'ARRIVED_AT_PICKUP')
        att.add_attachments(t, 'PICKUP', [png()], doc_type='SEAL_IMAGE')
        with self.assertRaisesMessage(ValidationError, 'chứng từ'):
            wf.advance(t, 'LOADED_ON_VEHICLE')
        att.add_attachments(t, 'PICKUP', [png()])
        self.assertEqual(wf.advance(t, 'LOADED_ON_VEHICLE').step_status, 'LOADED_ON_VEHICLE')

    def test_qr_info_lists_types_per_stage(self):
        t = self.trip()
        from apps.dispatch.gss_messages import trip_token
        r = self.client.get(f'/api/qr/t/{trip_token(t)}/')
        self.assertEqual(r.status_code, 200)
        types = r.json()['data']['stage_doc_types']
        self.assertTrue(types['PICKUP'][0]['required'])
        self.assertEqual(types['DELIVERY'][0]['key'], 'POD')


@override_settings(MEDIA_ROOT=MEDIA)
class ReworkRequests(GssBase):
    def setUp(self):
        super().setUp()
        self.t = wf.advance(self.trip(), 'ARRIVED_AT_PICKUP')
        self.doc = att.add_attachments(self.t, 'PICKUP', [png()])[0]
        self.pid = self.doc.stored_file.public_id

    def reject(self, reason='Ảnh mờ, chụp lại'):
        svc.review(self.staff, self.pid, 'reject', reason)

    def test_rejected_doc_becomes_open_request_and_no_longer_counts(self):
        self.reject()
        reqs = att.requests(self.t)
        self.assertEqual([(r['stage'], r['type'], r['reason']) for r in reqs], [('PICKUP', 'EIR_PICKUP', 'Ảnh mờ, chụp lại')])
        self.assertEqual(wf.stage_file_count(self.t, 'PICKUP'), 0)
        with self.assertRaisesMessage(ValidationError, 'chứng từ'):
            wf.advance(self.t, 'LOADED_ON_VEHICLE')
        self.assertEqual(att.review_summary(self.t)['rejected'], 1)

    def test_new_file_of_same_type_closes_the_request(self):
        self.reject()
        att.add_attachments(self.t, 'PICKUP', [png()])
        self.assertEqual(att.requests(self.t), [])
        self.doc.refresh_from_db()
        self.assertTrue(self.doc.is_superseded)
        self.assertEqual(svc.row(self.doc)['review'], 'replaced')
        self.assertEqual(wf.stage_file_count(self.t, 'PICKUP'), 1)

    def test_request_visible_to_vendor_rows(self):
        from apps.dispatch import vendor_service as vsvc
        self.reject()
        rows = vsvc.vendor_tracking_rows(self.sub)
        self.assertEqual(rows[0]['doc_requests'][0]['type'], 'EIR_PICKUP')

    def test_missing_list_flags_rejected_as_waiting_supplement(self):
        t = self.run_to(self.trip(n=2, cont='MSKU9070809'), 'LOADED_ON_VEHICLE')
        d = TripDocument.objects.get(trip=t, workflow_stage='PICKUP')
        svc.review(self.staff, d.stored_file.public_id, 'reject', 'Thiếu mặt seal')
        row = [m for m in svc.missing() if m['trip_code'] == t.trip_code][0]
        self.assertEqual(row['reason'], 'Bị trả lại, chờ bổ sung')


@override_settings(MEDIA_ROOT=MEDIA)
class CompleteReview(GssBase):
    def setUp(self):
        super().setUp()
        self.t = self.run_to(self.trip(), 'LOADED_ON_VEHICLE')
        self.api = APIClient()
        self.api.force_authenticate(self.staff)

    def test_complete_review_approves_all_pending_and_logs(self):
        r = self.api.post(f'/api/documents/trips/{self.t.trip_code}/complete-review/', {}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        docs = TripDocument.objects.filter(trip=self.t, is_deleted=False)
        self.assertTrue(docs.exists() and all(d.is_verified for d in docs))
        from core.models import TrackingEventLog
        self.assertTrue(TrackingEventLog.objects.filter(trip=self.t, event_type='DOCS_REVIEW_DONE').exists())

    def test_blocked_while_rejected_request_is_open(self):
        d = TripDocument.objects.get(trip=self.t, workflow_stage='PICKUP')
        svc.review(self.staff, d.stored_file.public_id, 'reject', 'Chụp lại cho rõ')
        r = self.api.post(f'/api/documents/trips/{self.t.trip_code}/complete-review/', {}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('bị trả lại', r.json()['message'])
        self.assertFalse(TripDocument.objects.get(pk=d.pk).is_verified)

    def test_nothing_pending_is_an_error(self):
        svc.complete_review(self.staff, self.t)
        with self.assertRaisesMessage(ValidationError, 'đang chờ đối chiếu'):
            svc.complete_review(self.staff, self.t)

    def test_other_company_user_cannot_complete(self):
        r = APIClient().post(f'/api/documents/trips/{self.t.trip_code}/complete-review/', {}, format='json')
        self.assertIn(r.status_code, (401, 403))

    def test_trip_detail_api_exposes_review_rows(self):
        r = self.api.get(f'/api/trips/{self.t.trip_code}/')
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data['doc_review']['pending'], 1)
        self.assertEqual(data['doc_rows'][0]['review'], 'pending')
        step_docs = [d for s in data['timeline'] for d in s['docs']]
        self.assertTrue(step_docs and step_docs[0]['doc_id'])


@override_settings(MEDIA_ROOT=MEDIA)
class SingleUploadPath(GssBase):
    def setUp(self):
        super().setUp()
        self.t = wf.advance(self.trip(), 'ARRIVED_AT_PICKUP')
        self.api = APIClient()
        self.api.force_authenticate(self.staff)

    def test_legacy_endpoint_requires_a_photo(self):
        r = self.api.post(f'/api/trips/{self.t.trip_code}/documents/', {'doc_type': 'Phiếu EIR Lấy Cont'}, format='multipart')
        self.assertEqual(r.status_code, 400)
        self.assertFalse(TripDocument.objects.filter(trip=self.t).exists())

    def test_legacy_endpoint_goes_through_stage_flow_and_waits_for_review(self):
        r = self.api.post(f'/api/trips/{self.t.trip_code}/documents/', {'doc_type': 'Phiếu EIR Lấy Cont', 'file': png()}, format='multipart')
        self.assertEqual(r.status_code, 200, r.content)
        d = TripDocument.objects.get(trip=self.t)
        self.assertEqual((d.workflow_stage, d.document_type, d.is_verified), ('PICKUP', 'EIR_PICKUP', False))
        self.assertEqual(wf.advance(self.t, 'LOADED_ON_VEHICLE').step_status, 'LOADED_ON_VEHICLE')

    def test_legacy_endpoint_refuses_office_only_types(self):
        r = self.api.post(f'/api/trips/{self.t.trip_code}/documents/', {'doc_type': 'Hóa đơn GTGT', 'file': png()}, format='multipart')
        self.assertEqual(r.status_code, 400)


@override_settings(MEDIA_ROOT=MEDIA)
class SupplementAfterFinish(GssBase):
    def test_driver_can_resend_only_the_returned_doc_after_trip_finished(self):
        from apps.dispatch.gss_messages import trip_token
        t = self.run_to(self.trip(), 'EMPTY_RETURNED')
        d = TripDocument.objects.get(trip=t, workflow_stage='DELIVERY')
        svc.review(self.staff, d.stored_file.public_id, 'reject', 'POD thiếu chữ ký')
        url = f'/api/qr/t/{trip_token(t)}/attachments/'
        other = self.client.post(url, {'stage': 'PICKUP', 'document_type': 'EIR_PICKUP', 'files': png()})
        self.assertEqual(other.status_code, 409)
        ok = self.client.post(url, {'stage': 'DELIVERY', 'document_type': 'POD', 'files': png()})
        self.assertEqual(ok.status_code, 201, ok.content)
        self.assertEqual(ok.json()['doc_requests'], [])
