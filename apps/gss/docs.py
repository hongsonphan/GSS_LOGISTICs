"""Đặt tên chuẩn và cây thư mục ảo cho chứng từ (đặc tả §5.7).

Tên: {BL}_{CONT}_{VENDOR}_{TYPE}_{YYYYMMDD}_{SEQ}.ext – B/L lấy HBL nếu có, không thì MBL (rồi số booking).
Cây: /[Nam_Thang]/[So_BL]/[So_Cont]/Chung_Tu_Hanh_Trinh/  và  /Hoa_Don_Nang_Ha_OCR/
Quy tắc (chốt 30/11/2026): MỌI file chứng từ được đổi tên chuẩn NGAY KHI LƯU (không giữ tên gốc IMG_001.jpg), ví dụ
HBL987654_MSCU1234567_VND01_INV_20261130_01.jpg. Loại: EIR (phiếu EIR), POD (biên bản giao), INV (hoá đơn nâng hạ).
STT (≥ 2 chữ số) tăng dần theo [B/L, cont, nhà xe, loại] trong thư mục; không bao giờ trùng tên. Tên trên đĩa = tên trong zip.
Chỉ file cũ (lưu trước quy tắc này) mới còn tên có hậu tố ngẫu nhiên: khi xem/tải zip sẽ sinh tên chuẩn thay thế.
"""
import io
import os
import re
import zipfile

from django.conf import settings
from django.utils import timezone

TYPE_CODE = {'PICKUP': 'EIR', 'DELIVERY': 'POD', 'EMPTY_RETURN': 'EIR'}
DOC_TYPE_CODE = {'SEAL_PHOTO': 'SEAL', 'POD': 'POD', 'EIR_PICKUP': 'EIR', 'EIR_DROPOFF': 'EIR', 'INVOICE': 'INV'}
STORAGE_SUFFIX = '_Storage'
ROOT_RE = re.compile(r'^(?:[A-Za-z0-9]+_)?(?:Storage|Archive)(?:/|$)')  # GPX_Storage/, C002_Archive/ và gốc cũ Storage/, Archive/
JOURNEY_DIR = 'Chung_Tu_Hanh_Trinh'
INVOICE_DIR = 'Hoa_Don_Nang_Ha_OCR'
MAX_ZIP_FILES = 3000


def storage_prefix(company):
    """Tiền tố thư mục gốc của công ty: công ty mặc định = settings.GSS_STORAGE_PREFIX (GPX), công ty khác = C<mã số>.
    Mỗi công ty một gốc riêng nên hai công ty trùng số B/L cũng không bao giờ lẫn file trên đĩa (docs/17)."""
    from core.models import get_default_company
    default = get_default_company()
    if company is None or (default is not None and company.pk == default.pk):
        return re.sub(r'[^A-Za-z0-9]', '', str(getattr(settings, 'GSS_STORAGE_PREFIX', 'GPX'))).upper() or 'GPX'
    return f'C{company.pk:03d}'


def storage_root(trip):
    return f'{storage_prefix(trip.company)}{STORAGE_SUFFIX}'


def is_storage_path(path):
    """Đường dẫn /media/... nằm trong kho chứng từ (gốc mới <MÃ>_Storage/ hoặc gốc cũ Storage/)."""
    p = str(path or '')
    return p.startswith('/media/') and bool(ROOT_RE.match(p[len('/media/'):]))


def _safe(s, n=30):
    s = re.sub(r'[^A-Za-z0-9]+', '', str(s or '').upper())
    return s[:n] or 'NA'


def bl_of(trip):
    b = trip.booking_order
    if b is None:
        return 'NOBL'
    return _safe(b.hbl_number or b.mbl_number or b.booking_number or b.booking_code)


def vendor_code(trip):
    s = trip.subcontractor
    return _safe(s.code if s else 'GSS', 12)


def _ext(path):
    e = os.path.splitext(str(path or ''))[1].lower()
    return e if re.match(r'^\.[a-z0-9]{2,5}$', e) else '.jpg'


def standard_name(trip, type_code, when, seq, path):
    day = timezone.localtime(when).strftime('%Y%m%d') if hasattr(when, 'hour') else when.strftime('%Y%m%d')
    return f'{bl_of(trip)}_{_safe(trip.container_number, 15)}_{vendor_code(trip)}_{type_code}_{day}_{seq:02d}{_ext(path)}'


def folder_of(trip, when):
    month = timezone.localtime(when).strftime('%Y_%m') if hasattr(when, 'hour') else when.strftime('%Y_%m')
    return f'{month}/{bl_of(trip)}/{_safe(trip.container_number, 15)}'


def _next_stt(trip, code, folder):
    """STT kế tiếp của (B/L, cont, nhà xe, loại) trong thư mục: lớn nhất đang có + 1 (file đã gỡ mềm vẫn nằm trên đĩa nên không bị dùng lại)."""
    from django.core.files.storage import default_storage
    prefix = f'{bl_of(trip)}_{_safe(trip.container_number, 15)}_{vendor_code(trip)}_{code}_'
    try:
        _dirs, files = default_storage.listdir(folder)
    except (FileNotFoundError, NotADirectoryError, OSError):
        files = []
    used = [int(m.group(1)) for f in files if f.startswith(prefix) for m in [re.search(r'_(\d{2,})\.[A-Za-z0-9]{2,5}$', f)] if m]
    return max(used or [0]) + 1


def new_storage_path(trip, code, when, orig_name, doc_kind='JOURNEY'):
    """Đường dẫn lưu chuẩn: [MA_CONG_TY]_Storage/[Nam_Thang]/[So_BL]/[So_Cont]/[Thu_Muc]/[Ten_File_Chuan]; trả (đường dẫn, STT).
    Tháng theo ngày tạo chuyến (khớp cây trên màn hình và trong zip)."""
    sub = INVOICE_DIR if doc_kind == 'INVOICE' else JOURNEY_DIR
    folder = f'{storage_root(trip)}/{folder_of(trip, trip.created_at)}/{sub}'
    seq = _next_stt(trip, code, folder)
    return f'{folder}/{standard_name(trip, code, when, seq, orig_name)}', seq


def storage_rel_path(trip, stage, seq, when, orig_name, key='', doc_kind='JOURNEY'):
    """Tương thích cũ: đường dẫn chuẩn cho chặng `stage` (tham số seq/key không còn dùng, STT tự tính)."""
    tcode = TYPE_CODE.get(stage) or DOC_TYPE_CODE.get(stage, 'DOC')
    return new_storage_path(trip, tcode, when, orig_name, doc_kind)[0]


def save_standard(trip, fileobj, code, orig_name, doc_kind='JOURNEY'):
    """Lưu một file với tên chuẩn ngay khi nhận; trả đường dẫn /media/... và đăng ký StoredFile của kho chứng từ."""
    from django.core.files.storage import default_storage
    rel, _seq = new_storage_path(trip, code, timezone.now(), orig_name, doc_kind)
    name = default_storage.save(rel, fileobj)
    path = f'/media/{name}'
    try:
        from apps.documents.models import register_stored_file
        register_stored_file(trip.company, path)
    except Exception:
        pass  # kho chứng từ chưa sẵn sàng không được làm hỏng việc nhận file
    return path


_STD_TAIL = re.compile(r'_\d{8}_\d{2,}\.[A-Za-z0-9]{2,5}$')  # ..._YYYYMMDD_STT.ext (file cũ còn thêm hậu tố ngẫu nhiên nên không khớp)


def _arc_name(trip, code, created_at, seq, path):
    """Tên trong cây/zip: file đã đặt tên chuẩn khi lưu thì dùng đúng tên trên đĩa; file cũ thì sinh tên chuẩn."""
    base = os.path.basename(str(path or ''))
    if is_storage_path(path) and base.startswith(f'{bl_of(trip)}_') and _STD_TAIL.search(base):
        return base
    return standard_name(trip, code, created_at, seq, path)


def entries_for_trip(trip):
    """[(đường dẫn trong cây, đường dẫn file /media/..., nhãn)] của một chuyến: chứng từ hành trình + ảnh/XML hoá đơn."""
    from apps.documents.models import TripDocument
    out = []
    base = folder_of(trip, trip.created_at)
    counters = {}
    for d in TripDocument.objects.filter(trip=trip, is_deleted=False).exclude(file_path='').order_by('created_at', 'id'):
        code = TYPE_CODE.get(d.workflow_stage) or DOC_TYPE_CODE.get(d.document_type, 'OTHER')
        counters[code] = counters.get(code, 0) + 1
        out.append((f'{base}/{JOURNEY_DIR}/{_arc_name(trip, code, d.created_at, counters[code], d.file_path)}', d.file_path, d.title))
    n = 0
    for c in trip.cost_claims.filter(is_deleted=False).select_related('einvoice'):
        for path in (c.photo_path, c.einvoice.image_path if c.einvoice_id else '', c.einvoice.xml_path if c.einvoice_id else ''):
            if path:
                n += 1
                out.append((f'{base}/{INVOICE_DIR}/{_arc_name(trip, "INV", c.created_at, n, path)}', path, c.charge_code.name))
    return out


def _local(path):
    """/media/x → đường dẫn trên đĩa, chặn thoát khỏi MEDIA_ROOT."""
    if not str(path).startswith('/media/'):
        return None
    root = os.path.realpath(settings.MEDIA_ROOT)
    full = os.path.realpath(os.path.join(root, str(path)[len('/media/'):]))
    return full if full.startswith(root + os.sep) and os.path.isfile(full) else None


def zip_bytes(trips):
    buf = io.BytesIO()
    count, missing = 0, []
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for t in trips:
            for arc, path, _label in entries_for_trip(t):
                full = _local(path)
                if not full:
                    from apps.documents.archive import read_member  # file đã nén lưu trữ: lấy từ gói zip lưu trữ
                    data = read_member(str(path)[len('/media/'):]) if str(path).startswith('/media/') else None
                    if data is None:
                        missing.append(arc)
                        continue
                    zf.writestr(arc, data)
                    count += 1
                    continue
                zf.write(full, arc)
                count += 1
                if count >= MAX_ZIP_FILES:
                    break
        if missing:
            zf.writestr('THIEU_FILE.txt', '\n'.join(missing))
    return buf.getvalue(), count, missing


def tree(trips):
    """Cây thư mục ảo dạng danh sách cho giao diện: [{path, url, label}]."""
    rows = []
    for t in trips:
        for arc, path, label in entries_for_trip(t):
            rows.append({'path': arc, 'url': path, 'label': label, 'trip_code': t.trip_code})
    return rows
