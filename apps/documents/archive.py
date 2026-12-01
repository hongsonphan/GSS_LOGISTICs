"""Nén lưu trữ chứng từ theo B/L (docs/17, GĐ4).

Quy trình cho MỘT B/L đã đóng hồ sơ quá n tháng:
  1. Gom mọi file đang LIVE của các chuyến thuộc B/L (chứng từ chuyến, ảnh biên lai, ảnh/XML hoá đơn).
  2. Băm sha256 từng file trên đĩa; nếu đã có sha256 ghi nhận mà KHÔNG khớp => file bị sửa/hỏng: dừng, không xóa gì.
  3. Ghi gói zip `<MÃ>_Archive/<Năm>/<Số_BL>.zip` (qua file tạm, đổi tên nguyên tử).
  4. MỞ LẠI zip: testzip + từng file phải đủ, đúng kích thước, đúng sha256.
  5. Chỉ khi 100% khớp mới: ghi ArchiveBundle + đánh dấu StoredFile ARCHIVED (một giao dịch), rồi xóa ảnh lẻ trên đĩa.
     Lỗi bất kỳ trước bước này: ảnh lẻ giữ nguyên, gói zip dở bị bỏ.
Bản ghi chứng từ (TripDocument...) luôn được giữ; file đã nén vẫn xem được: máy chủ giải nén riêng file đó khi mở.
"""
import datetime
import hashlib
import os
import tempfile
import zipfile

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.documents.models import ArchiveBundle, StoredFile, TripDocument, media_rel, register_stored_file
from apps.gss import docs as dc

TERMINAL = ('EMPTY_RETURNED', 'CANCELLED')


class ArchiveError(Exception):
    pass


def _root():
    return os.path.realpath(str(settings.MEDIA_ROOT))


def _abs(rel):
    full = os.path.realpath(os.path.join(_root(), rel))
    return full if full.startswith(_root() + os.sep) else None


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------- chọn B/L đủ điều kiện
def closed_at(trips):
    """Thời điểm đóng hồ sơ của B/L = chuyến hạ rỗng muộn nhất; None nếu chưa đóng (còn chuyến đang chạy, hoặc chưa đủ số cont)."""
    live = [t for t in trips if not t.is_deleted]
    if not live or any(t.step_status not in TERMINAL for t in live):
        return None
    done = [t for t in live if t.step_status == 'EMPTY_RETURNED']
    if not done:
        return None
    booking = done[0].booking_order
    if booking is not None and len(done) < max(booking.total_containers or 1, 1):
        return None   # booking còn cont chưa điều / chưa chạy xong
    return max((t.empty_returned_at or t.updated_at) for t in done)


def eligible(company, months, now=None):
    """[(booking, trips, closed_at)] của công ty: B/L đã đóng hồ sơ quá `months` tháng và còn file LIVE chưa nén."""
    from apps.customers.models import BookingOrder
    from apps.dispatch.models import DispatchTrip
    now = now or timezone.now()
    limit = now - datetime.timedelta(days=30 * int(months))
    out = []
    qs = BookingOrder.all_objects.filter(company=company, is_deleted=False)
    for b in qs.iterator(chunk_size=200):
        trips = list(DispatchTrip.all_objects.filter(booking_order=b).select_related('booking_order', 'subcontractor', 'company'))
        c = closed_at(trips)
        if c is None or c > limit:
            continue
        if collect_files(trips):
            out.append((b, trips, c))
    return out


# ---------------------------------------------------------------------- gom file
def collect_files(trips):
    """{StoredFile.pk: (StoredFile, đường dẫn tuyệt đối)} của các file LIVE còn trên đĩa."""
    from apps.gss.models import CostClaim, EInvoice
    paths = []
    for t in trips:
        paths += [(t, d.file_path) for d in TripDocument.all_objects.filter(trip=t).exclude(file_path='')]
        paths += [(t, c.photo_path) for c in CostClaim.all_objects.filter(trip=t).exclude(photo_path='')]
        for inv in EInvoice.all_objects.filter(trip=t):
            paths += [(t, p) for p in (inv.image_path, inv.xml_path) if p]
    found = {}
    for t, path in paths:
        rel = media_rel(path)
        if not rel or not dc.is_storage_path(path):   # chỉ nén file trong kho chuẩn (<MÃ>_Storage/); file ngoài kho giữ nguyên
            continue
        sf = register_stored_file(t.company, path)
        full = _abs(rel)
        if sf is None or sf.storage_state != StoredFile.State.LIVE or not full or not os.path.isfile(full):
            continue
        found[sf.pk] = (sf, full)
    return found


def _arc(sf):
    """Tên trong zip: đường dẫn tương đối dưới gốc kho (giữ nguyên Tháng/B/L/Cont/Thư mục/tên chuẩn) để khôi phục đúng chỗ."""
    return sf.rel_path.split('/', 1)[1] if dc.ROOT_RE.match(sf.rel_path) else sf.rel_path


def _bundle_rel(company, bl_key, year):
    prefix = dc.storage_prefix(company)
    base = f'{prefix}_Archive/{year}/{dc._safe(bl_key)}'
    n = 1
    while True:
        rel = f'{base}.zip' if n == 1 else f'{base}_{n:02d}.zip'
        if not ArchiveBundle.objects.filter(company=company, rel_path=rel).exists() and not os.path.exists(_abs(rel) or rel):
            return rel
        n += 1


# ---------------------------------------------------------------------- nén một B/L
def archive_bl(booking, trips, closed, *, apply=True):
    """Trả dict kết quả {bl, files, bytes, bundle, deleted}. Lỗi toàn vẹn => ArchiveError (không xóa gì)."""
    company = booking.company
    files = collect_files(trips)
    bl_key = (booking.hbl_number or booking.mbl_number or booking.booking_number or booking.booking_code or f'BK{booking.pk}').strip()
    info = {'bl': bl_key, 'files': len(files), 'bytes': sum(os.path.getsize(p) for _sf, p in files.values()), 'bundle': '', 'deleted': 0}
    if not files or not apply:
        return info
    # (2) băm và đối chiếu với sha256 đã ghi nhận
    hashes = {}
    for pk, (sf, full) in files.items():
        h = _sha256_file(full)
        if sf.sha256 and sf.sha256 != h:
            raise ArchiveError(f'File {sf.rel_path} có sha256 khác lúc lưu (bị sửa hoặc hỏng): dừng nén B/L {bl_key}.')
        hashes[pk] = h
    rel_zip = _bundle_rel(company, bl_key, closed.year)
    dst = _abs(rel_zip)
    if not dst:
        raise ArchiveError('Đường dẫn gói lưu trữ không hợp lệ.')
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.archiving_', suffix='.zip', dir=os.path.dirname(dst))
    os.close(fd)
    try:
        # (3) ghi zip
        with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED) as z:
            for pk, (sf, full) in files.items():
                z.write(full, _arc(sf))
        # (4) mở lại và đối chiếu từng file
        with zipfile.ZipFile(tmp) as z:
            if z.testzip() is not None:
                raise ArchiveError('Gói zip vừa ghi bị lỗi (testzip).')
            members = {i.filename: i for i in z.infolist()}
            for pk, (sf, full) in files.items():
                arc = _arc(sf)
                m = members.get(arc)
                if m is None or m.file_size != os.path.getsize(full):
                    raise ArchiveError(f'Gói zip thiếu hoặc sai kích thước file {arc}.')
                h = hashlib.sha256()
                with z.open(arc) as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b''):
                        h.update(chunk)
                if h.hexdigest() != hashes[pk]:
                    raise ArchiveError(f'Nội dung file {arc} trong zip không khớp bản gốc.')
        os.replace(tmp, dst)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)   # chỉ bỏ file zip tạm vừa tạo; ảnh lẻ giữ nguyên
        raise
    # (5) ghi CSDL rồi mới xóa ảnh lẻ
    with transaction.atomic():
        bundle = ArchiveBundle.objects.create(company=company, bl_key=bl_key, rel_path=rel_zip, size_bytes=os.path.getsize(dst),
                                              sha256=_sha256_file(dst), file_count=len(files), verified_at=timezone.now())
        for pk, (sf, full) in files.items():
            sf.storage_state, sf.archive, sf.archive_member = StoredFile.State.ARCHIVED, bundle, _arc(sf)
            sf.sha256, sf.size_bytes = hashes[pk], os.path.getsize(full)
            sf.save(update_fields=['storage_state', 'archive', 'archive_member', 'sha256', 'size_bytes', 'updated_at'])
    deleted = 0
    for pk, (sf, full) in files.items():
        try:
            os.remove(full)
            deleted += 1
            _rmdir_empty(os.path.dirname(full))
        except OSError:
            pass   # ảnh lẻ còn sót không gây hại: bản ghi đã ARCHIVED và zip đã kiểm
    info.update(bundle=rel_zip, deleted=deleted)
    return info


def _rmdir_empty(folder):
    root = _root()
    folder = os.path.realpath(folder)
    while folder.startswith(root + os.sep) and folder != root:
        try:
            os.rmdir(folder)
        except OSError:
            break
        folder = os.path.dirname(folder)


# ---------------------------------------------------------------------- đọc / khôi phục
def read_member(rel_path):
    """Nội dung file đã nén (bytes) theo đường dẫn gốc của nó, hoặc None. Chỉ giải nén đúng file đó."""
    sf = StoredFile.objects.filter(rel_path=rel_path, storage_state=StoredFile.State.ARCHIVED).select_related('archive').first()
    return read_stored(sf)


def read_stored(sf):
    if sf is None or sf.archive_id is None:
        return None
    zpath = _abs(sf.archive.rel_path)
    if not zpath or not os.path.isfile(zpath):
        return None
    try:
        with zipfile.ZipFile(zpath) as z:
            return z.read(sf.archive_member)
    except (KeyError, zipfile.BadZipFile, OSError):
        return None


def restore_bundle(bundle):
    """Khôi phục toàn bộ file của gói về đúng vị trí cũ (không ghi đè file đang có); đánh dấu LIVE. Trả số file."""
    zpath = _abs(bundle.rel_path)
    if not zpath or not os.path.isfile(zpath):
        raise ArchiveError('Không thấy file gói lưu trữ trên đĩa.')
    n = 0
    with zipfile.ZipFile(zpath) as z:
        for sf in StoredFile.all_objects.filter(archive=bundle, storage_state=StoredFile.State.ARCHIVED):
            full = _abs(sf.rel_path)
            if not full:
                continue
            if not os.path.exists(full):
                os.makedirs(os.path.dirname(full), exist_ok=True)
                data = z.read(sf.archive_member)
                if sf.sha256 and hashlib.sha256(data).hexdigest() != sf.sha256:
                    raise ArchiveError(f'File {sf.archive_member} trong gói không khớp sha256, dừng khôi phục.')
                with open(full, 'wb') as fh:
                    fh.write(data)
            sf.storage_state = StoredFile.State.LIVE
            sf.archive, sf.archive_member = None, ''
            sf.save(update_fields=['storage_state', 'archive', 'archive_member', 'updated_at'])
            n += 1
    return n


def run(company, months, *, apply=False, now=None):
    """Nén mọi B/L đủ điều kiện của công ty. Trả [(info | lỗi)]; lỗi một B/L không dừng các B/L khác."""
    results = []
    for booking, trips, closed in eligible(company, months, now):
        try:
            results.append(archive_bl(booking, trips, closed, apply=apply))
        except ArchiveError as exc:
            results.append({'bl': booking.booking_code, 'error': str(exc)})
    return results
