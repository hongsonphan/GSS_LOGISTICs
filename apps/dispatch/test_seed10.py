"""Lệnh seed_gss_10days: chạy trọn bộ trên CSDL test, kiểm số lượng, tính nhất quán và chạy lại không nhân đôi."""
import io
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings


class Seed10DaysTests(TestCase):
    def run_seed(self, cred, *extra):
        with override_settings(DEBUG=True):
            call_command('seed_gss_10days', '--credentials', str(cred), *extra, verbosity=0, stdout=io.StringIO())

    def test_full_seed_is_consistent_and_idempotent(self):
        from apps.collaboration.models import ChatMessage, CompanyPost, OfficeTask, TaskAttachment
        from apps.customers.models import BookingOrder
        from apps.depot_yard.models import DepotContainerMovement
        from apps.dispatch.models import DispatchTrip
        from apps.documents.models import Document, StoredFile
        from apps.gss.models import CostClaim, EInvoice, Statement
        from apps.ledger.models import JournalEntry
        from apps.personnel.models import DailyAttendance, Employee, LaborContract, LeaveRequest

        cred = Path(tempfile.mkdtemp()) / 'cred.txt'
        self.run_seed(cred)
        counts = lambda: (BookingOrder.objects.filter(booking_code__startswith='S10.').count(), DispatchTrip.objects.count(), OfficeTask.objects.count(),  # noqa: E731
                          Employee.objects.count(), CostClaim.objects.count(), Statement.objects.count(), DailyAttendance.objects.count(), LeaveRequest.objects.count(),
                          CompanyPost.objects.count(), ChatMessage.objects.count(), DepotContainerMovement.objects.count(), LaborContract.objects.count())
        first = counts()
        self.assertEqual(first[0], 6)
        self.assertGreaterEqual(first[1], 20)
        self.assertEqual(first[2], 6)
        self.assertGreaterEqual(first[5], 4)
        self.assertGreater(first[6], 100)
        self.assertEqual(len(get_user_model().objects.filter(username__startswith='demo_')), 12)
        self.assertTrue(EInvoice.objects.exists() and JournalEntry.objects.exists())
        self.assertEqual(sorted(set(DispatchTrip.objects.values_list('step_status', flat=True)))[0], 'ARRIVED_AT_DELIVERY')
        # tệp đính kèm công việc đã vào kho chuẩn, gắn chuyến thì nằm dưới OPS/<tháng>/<B/L>/<cont>/Cong_Viec
        att = TaskAttachment.objects.filter(task__related_trip__isnull=False).first()
        self.assertIn('/OPS/', att.file.name)
        self.assertIn('/Cong_Viec/', att.file.name)
        self.assertTrue(Document.objects.filter(stored_file__rel_path=att.file.name).exists())
        self.assertTrue(StoredFile.objects.filter(rel_path=att.file.name).exists())
        pw_lines = cred.read_text(encoding='utf-8').count('demo_')
        self.assertEqual(pw_lines, 12)
        # chạy lại: không nhân đôi
        self.run_seed(cred)
        self.assertEqual(counts(), first)
        self.assertEqual(cred.read_text(encoding='utf-8').count('demo_'), 12)

    def test_refuses_when_not_debug(self):
        with override_settings(DEBUG=False):
            with self.assertRaises(CommandError):
                call_command('seed_gss_10days', verbosity=0)
