"""Đổi tên + chuyển thư mục các file chứng từ CŨ về đúng quy tắc chuẩn (docs/17, mục 2b).

  python manage.py rename_stored_files            # chạy thử: chỉ in kế hoạch, KHÔNG đổi gì
  python manage.py rename_stored_files --apply    # đổi thật

Quy tắc: [MA_CONG_TY]_Storage/[Nam_Thang]/[So_BL]/[So_Cont]/[Thu_Muc]/[BL]_[CONT]_[VENDOR]_[LOAI]_[YYYYMMDD]_[STT].ext
An toàn: không bao giờ xóa hay ghi đè file; file không thấy trên đĩa thì bỏ qua và báo; lỗi khi ghi CSDL thì trả file về chỗ cũ;
đường dẫn cũ lưu ở capture_meta['renamed_from'] (hoặc StoredFile.original_name) để truy vết; chạy lại nhiều lần vẫn an toàn.
Phạm vi: file chứng từ chuyến (TripDocument), ảnh biên lai của khoản khai (CostClaim.photo_path), ảnh/XML hoá đơn (EInvoice).
Không đụng file bản gốc gss_docs/.../orig/ (bằng chứng có EXIF).
"""
import csv
import os
import time

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.documents.models import StoredFile, TripDocument, media_rel, register_stored_file
from apps.gss import docs as dc


def _abs(rel):
    root = os.path.realpath(str(settings.MEDIA_ROOT))
    full = os.path.realpath(os.path.join(root, rel))
    return full if full.startswith(root + os.sep) else None


class Command(BaseCommand):
    help = 'Đổi tên và chuyển file chứng từ cũ về đúng quy tắc chuẩn (mặc định chạy thử, --apply để đổi thật).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true', help='Đổi thật (không có thì chỉ in kế hoạch).')
        parser.add_argument('--limit', type=int, default=0, help='Chỉ xử lý N file đầu (kiểm thử).')

    # ------------------------------------------------------------------ lập kế hoạch
    def target(self, trip, code, kind, old_path, when):
        """Đường dẫn đích chuẩn; STT tính cả các file đã lên kế hoạch trước đó trong cùng thư mục (để chạy thử khớp chạy thật)."""
        sub = dc.INVOICE_DIR if kind == 'INVOICE' else dc.JOURNEY_DIR
        folder = f'{dc.storage_root(trip)}/{dc.folder_of(trip, trip.created_at)}/{sub}'
        key = (folder, dc.bl_of(trip), dc._safe(trip.container_number, 15), dc.vendor_code(trip), code)
        seq = max(dc._next_stt(trip, code, folder), self.planned.get(key, 0) + 1)
        self.planned[key] = seq
        return folder, f'{folder}/{dc.standard_name(trip, code, when, seq, old_path)}'

    def already_standard(self, trip, old_path, kind):
        sub = dc.INVOICE_DIR if kind == 'INVOICE' else dc.JOURNEY_DIR
        folder = f'/media/{dc.storage_root(trip)}/{dc.folder_of(trip, trip.created_at)}/{sub}'
        return os.path.dirname(old_path) == folder and bool(dc._STD_TAIL.search(os.path.basename(old_path)))

    def items(self):
        """(nhãn, trip, mã loại, loại thư mục, đường dẫn cũ, thời điểm, hàm ghi lại đường dẫn mới)"""
        from apps.gss.models import CostClaim, EInvoice
        docs = (TripDocument.all_objects.exclude(file_path='').select_related('trip', 'trip__booking_order', 'trip__subcontractor', 'trip__company')
                .order_by('trip_id', 'created_at', 'id'))
        for d in docs.iterator(chunk_size=500):
            code = dc.TYPE_CODE.get(d.workflow_stage) or dc.DOC_TYPE_CODE.get(d.document_type, 'OTHER')

            def save_doc(new, d=d):
                meta = dict(d.capture_meta or {})
                meta.setdefault('renamed_from', d.file_path)
                d.file_path, d.capture_meta = new, meta
                d.save(update_fields=['file_path', 'capture_meta', 'updated_at'])
            yield f'chứng từ #{d.pk}', d.trip, code, 'JOURNEY', d.file_path, d.created_at, save_doc
        for c in CostClaim.all_objects.exclude(photo_path='').select_related('trip', 'trip__booking_order', 'trip__subcontractor', 'trip__company').order_by('trip_id', 'created_at', 'id'):
            def save_claim(new, c=c):
                c.photo_path = new
                c.save(update_fields=['photo_path', 'updated_at'])
            yield f'biên lai khoản khai #{c.pk}', c.trip, 'INV', 'INVOICE', c.photo_path, c.created_at, save_claim
        for inv in EInvoice.all_objects.exclude(trip=None).select_related('trip', 'trip__booking_order', 'trip__subcontractor', 'trip__company').order_by('trip_id', 'created_at', 'id'):
            for field in ('image_path', 'xml_path'):
                old = getattr(inv, field)
                if old:
                    def save_inv(new, inv=inv, field=field):
                        setattr(inv, field, new)
                        inv.save(update_fields=[field, 'updated_at'])
                    yield f'hoá đơn #{inv.pk} ({field})', inv.trip, 'INV', 'INVOICE', old, inv.created_at, save_inv

    # ------------------------------------------------------------------ chạy
    def handle(self, *args, **opts):
        apply = opts['apply']
        self.planned = {}
        rows, stats = [], {'ok': 0, 'skip': 0, 'missing': 0, 'error': 0}
        for label, trip, code, kind, old, when, save in self.items():
            if opts['limit'] and stats['ok'] + stats['error'] >= opts['limit']:
                break
            if not old.startswith('/media/') or trip is None:
                stats['skip'] += 1
                continue
            if self.already_standard(trip, old, kind):
                stats['skip'] += 1
                continue
            src = _abs(media_rel(old))
            if not src or not os.path.isfile(src):
                stats['missing'] += 1
                rows.append((label, old, '', 'THIEU_FILE'))
                continue
            folder, new_rel = self.target(trip, code, kind, old, when)
            new = f'/media/{new_rel}'
            if not apply:
                stats['ok'] += 1
                rows.append((label, old, new, 'DU_KIEN'))
                continue
            dst = _abs(new_rel)
            if not dst or os.path.exists(dst):  # không bao giờ ghi đè
                stats['error'] += 1
                rows.append((label, old, new, 'DICH_DA_TON_TAI'))
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            os.replace(src, dst)
            try:
                with transaction.atomic():
                    old_sf = StoredFile.all_objects.filter(company=trip.company, rel_path=media_rel(old)).first()
                    save(new)
                    if old_sf is not None:  # giữ nguyên bản ghi kho (mã công khai, sha256...), chỉ đổi đường dẫn
                        old_sf.rel_path, old_sf.original_name = new_rel, os.path.basename(old)[:255]
                        old_sf.save(update_fields=['rel_path', 'original_name', 'updated_at'])
                    else:
                        register_stored_file(trip.company, new)
                stats['ok'] += 1
                rows.append((label, old, new, 'DA_DOI'))
                self.cleanup(os.path.dirname(src))
            except Exception as exc:  # ghi CSDL lỗi: trả file về chỗ cũ
                os.replace(dst, src)
                stats['error'] += 1
                rows.append((label, old, new, f'LOI: {exc}'))
        self.report(rows, stats, apply)

    def cleanup(self, folder):
        """Dọn thư mục RỖNG của cây cũ (không đụng thư mục còn file)."""
        root = os.path.realpath(str(settings.MEDIA_ROOT))
        folder = os.path.realpath(folder)
        while folder.startswith(root + os.sep) and folder != root:
            try:
                os.rmdir(folder)
            except OSError:
                break
            folder = os.path.dirname(folder)

    def report(self, rows, stats, apply):
        mode = 'ĐÃ ĐỔI' if apply else 'CHẠY THỬ (chưa đổi gì)'
        for label, old, new, state in rows[:40]:
            self.stdout.write(f'  [{state}] {label}: {old}' + (f'  ->  {new}' if new else ''))
        if len(rows) > 40:
            self.stdout.write(f'  ... và {len(rows) - 40} dòng nữa (xem file nhật ký)')
        log = ''
        try:
            d = os.path.join(str(settings.BASE_DIR), 'scratch')
            os.makedirs(d, exist_ok=True)
            log = os.path.join(d, f'rename_stored_files_{time.strftime("%Y%m%d_%H%M%S")}_{"apply" if apply else "dry"}.csv')
            with open(log, 'w', newline='', encoding='utf-8-sig') as fh:
                w = csv.writer(fh)
                w.writerow(['doi_tuong', 'duong_dan_cu', 'duong_dan_moi', 'ket_qua'])
                w.writerows(rows)
        except OSError:
            log = '(không ghi được file nhật ký)'
        self.stdout.write(f'{mode}: {stats["ok"]} file, bỏ qua {stats["skip"]} (đã chuẩn), thiếu file {stats["missing"]}, lỗi {stats["error"]}. Nhật ký: {log}')
