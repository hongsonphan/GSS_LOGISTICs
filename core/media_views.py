"""Phục vụ file media (/media/...) có kiểm soát truy cập.

Quy tắc:
- Đường dẫn được chuẩn hoá bằng safe_join: không thể đọc file ngoài MEDIA_ROOT (chống path traversal).
- Người dùng nội bộ đã đăng nhập: được xem, trừ chữ ký mẫu nhân viên (personnel/signatures/) chỉ dành cho
  Ban Giám đốc, Hành chính - Kế toán, nhóm Quản lý nhân sự và chính nhân viên sở hữu.
- Tài xế / khách hàng không đăng nhập: chỉ được xem file thuộc đúng chuyến mà họ vừa mở bằng link
  capability (trang QR lệnh của tài xế hoặc /tracking/<token>/). Quyền này được ghi trong cookie ký số
  `bim_media_scope` do trang đó cấp, hết hạn sau 7 ngày.
- File không tồn tại: trả 404. Không còn tự sinh file PDF/ảnh giả.
- Production sau Nginx: đặt MEDIA_USE_X_ACCEL=True để Nginx gửi file qua location /protected-media/ (internal).
"""
import mimetypes
import os
import re

from django.conf import settings
from django.core import signing
from django.http import FileResponse, Http404, HttpResponse
from django.utils._os import safe_join
from django.views.decorators.clickjacking import xframe_options_sameorigin

MEDIA_SCOPE_COOKIE = "bim_media_scope"
MEDIA_SCOPE_SALT = "bim.media.scope"
MEDIA_SCOPE_MAX_AGE = 7 * 24 * 3600
MEDIA_SCOPE_MAX_ITEMS = 20


def _read_scope(request):
    try:
        raw = request.get_signed_cookie(MEDIA_SCOPE_COOKIE, salt=MEDIA_SCOPE_SALT, max_age=MEDIA_SCOPE_MAX_AGE)
    except (KeyError, signing.BadSignature):
        return []
    return [item for item in raw.split(",") if item]


def grant_media_scope(request, response, kind, trip_id):
    """Cấp quyền xem media của 1 chuyến cho trình duyệt hiện tại. kind: 'd' (tài xế) hoặc 't' (khách tra cứu)."""
    item = f"{kind}:{int(trip_id)}"
    items = [i for i in _read_scope(request) if i != item]
    items = (items + [item])[-MEDIA_SCOPE_MAX_ITEMS:]
    response.set_signed_cookie(
        MEDIA_SCOPE_COOKIE, ",".join(items), salt=MEDIA_SCOPE_SALT, max_age=MEDIA_SCOPE_MAX_AGE,
        httponly=True, samesite="Lax", secure=getattr(settings, "SESSION_COOKIE_SECURE", False), path="/media/",
    )
    return response


def _path_variants(rel_path):
    rel = rel_path.lstrip("/")
    return {rel, "/" + rel, settings.MEDIA_URL.rstrip("/") + "/" + rel}


RESTRICTED_PREFIXES = ("personnel/signatures/",)
HR_ROLES = {"DIRECTOR", "LEAD_ADMIN_ACC", "STAFF_ADMIN_ACC", "ACCOUNTANT"}
HR_GROUPS = ("Quản Lý Nhân Sự", "Ban Giám Đốc")


def _staff_can_view(user, rel_path):
    rel = rel_path.lstrip("/")
    if not rel.startswith(RESTRICTED_PREFIXES) or user.is_superuser:
        return True
    employee = getattr(user, "employee", None)
    if employee is not None and employee.role in HR_ROLES:
        return True
    if user.groups.filter(name__in=HR_GROUPS).exists():
        return True
    if employee is None:
        return False
    return bool(employee.signature_image and employee.signature_image.name == rel)


def _anonymous_can_view(request, rel_path):
    scope = _read_scope(request)
    if not scope:
        return False
    driver_ids = [int(i[2:]) for i in scope if i.startswith("d:")]
    tracking_ids = [int(i[2:]) for i in scope if i.startswith("t:")]
    variants = _path_variants(rel_path)
    rel = rel_path.lstrip("/")

    from apps.billing.models import TripExpense
    from apps.dispatch.models import DispatchTrip
    from apps.documents.models import DocumentType, TripDocument

    if driver_ids:
        if TripDocument.objects.filter(trip_id__in=driver_ids, file_path__in=variants).exists():
            return True
        if TripExpense.objects.filter(trip_id__in=driver_ids, receipt_image_path__in=variants).exists():
            return True
        if TripExpense.objects.filter(trip_id__in=driver_ids, receipt_image=rel).exists():
            return True
        if DispatchTrip.objects.filter(id__in=driver_ids, booking_file=rel).exists():
            return True
    if tracking_ids:
        if TripDocument.objects.filter(trip_id__in=tracking_ids, document_type=DocumentType.POD, file_path__in=variants).exists():
            return True
    return False


TRIP_FILE_PREFIXES = ("documents/", "receipts/", "gss_docs/", "gss_claims/", "gss_invoices/")
STORE_ROOT_RE = re.compile(r"^(?:[A-Za-z0-9]+_)?(Storage|Archive)/")  # GPX_Storage/, C002_Archive/ và gốc cũ Storage/, Archive/
INLINE_SAFE_TYPES = {"image/jpeg", "image/png", "image/gif", "image/webp", "application/pdf"}


def _trip_file_allowed(user, rel_path):
    """Chứng từ chuyến (POD/EIR/hoá đơn): chỉ mở khi gắn với chuyến thuộc công ty của người xem (manager mặc định đã lọc
    theo công ty) và, với tài xế, chỉ chuyến do chính họ chạy. File mồ côi (không gắn bản ghi nào) bị ẩn."""
    rel = rel_path.lstrip("/")
    root = STORE_ROOT_RE.match(rel)
    if not (root or rel.startswith(TRIP_FILE_PREFIXES)):
        return True
    if user.is_superuser:
        return True
    if root and root.group(1) == "Archive":
        # Gói zip lưu trữ: cần quyền "Kho lưu trữ nén" (mặc định Admin, Giám đốc) và gói thuộc công ty của người xem
        from apps.documents.models import ArchiveBundle
        from core import access
        return access.allowed(user, "documents_archive", "view") and ArchiveBundle.objects.filter(rel_path__in=_path_variants(rel_path) | {rel}).exists()
    from apps.billing.models import TripExpense
    from apps.dispatch.models import DispatchTrip
    from apps.documents.models import TripDocument

    variants = _path_variants(rel_path)
    trip_ids = set(TripDocument.objects.filter(file_path__in=variants).values_list("trip_id", flat=True))
    # Kho file (docs/17): file gắn qua StoredFile, và bản gốc lưu trong capture_meta (gss_docs/.../orig/)
    trip_ids |= set(TripDocument.objects.filter(stored_file__rel_path=rel).values_list("trip_id", flat=True))
    trip_ids |= set(TripDocument.objects.filter(capture_meta__original__in=variants).values_list("trip_id", flat=True))
    from apps.gss.models import CostClaim, EInvoice  # ảnh/XML hoá đơn, biên lai (loại INV) cũng nằm trong Storage/
    trip_ids |= set(CostClaim.objects.filter(photo_path__in=variants).values_list("trip_id", flat=True))
    trip_ids |= set(EInvoice.objects.filter(image_path__in=variants).values_list("trip_id", flat=True))
    trip_ids |= set(EInvoice.objects.filter(xml_path__in=variants).values_list("trip_id", flat=True))
    trip_ids.discard(None)
    trip_ids |= set(TripExpense.objects.filter(receipt_image_path__in=variants).values_list("trip_id", flat=True))
    trip_ids |= set(TripExpense.objects.filter(receipt_image=rel).values_list("trip_id", flat=True))
    trips = DispatchTrip.objects.filter(id__in=trip_ids)
    employee = getattr(user, "employee", None)
    if employee is not None and employee.role == "DRIVER":
        from django.db.models import Q
        trips = trips.filter(Q(driver=employee) | Q(dropoff_driver=employee))
    return trips.exists()


COLLAB_PREFIXES = ("chat_attachments/", "office_tasks/")   # file đính kèm cũ (trước kho chuẩn); file mới nằm trong <MÃ>/COLLAB|OPS/... và đi qua registry


def _collab_file_allowed(user, rel_path):
    """Tệp đính kèm công việc/chat: chỉ mở khi gắn với bản ghi còn hiệu lực thuộc công ty của người xem (manager mặc định
    đã lọc công ty và ẩn bản ghi đã gỡ); tệp chat còn phải thuộc phòng mà người xem được vào. File mồ côi hoặc đã gỡ bị ẩn."""
    rel = rel_path.lstrip("/")
    if not rel.startswith(COLLAB_PREFIXES):
        return True
    from apps.collaboration.models import ChatAttachment, TaskAttachment
    if TaskAttachment.objects.filter(file=rel).exists():
        return True
    att = ChatAttachment.objects.select_related("message__room").filter(file=rel).first()
    if att is None:
        return False
    from apps.collaboration.task_chat import user_can_access_room
    return user_can_access_room(user, att.message.room)


@xframe_options_sameorigin
def safe_media_serve(request, path, document_root=None, show_indexes=False):
    doc_root = str(settings.MEDIA_ROOT)  # luôn lấy theo settings (document_root trong urls chỉ để tương thích)
    try:
        full_path = safe_join(doc_root, path)
    except Exception:
        raise Http404("Không tìm thấy tệp")
    on_disk = os.path.isfile(full_path)
    if not on_disk and not STORE_ROOT_RE.match(path.lstrip("/")):
        raise Http404("Không tìm thấy tệp")

    from apps.documents.paths import is_registry_path
    user = getattr(request, "user", None)
    if user and user.is_authenticated:
        if is_registry_path(path):
            # Kho chuẩn (docs/17 §6e): chỉ mở file đã đăng ký, còn hiệu lực và người xem có quyền theo thực thể/loại tài liệu
            from apps.documents.registry import file_access, log_access
            sf, doc, ok = file_access(user, path)
            if not ok:
                raise Http404("Không tìm thấy tệp")
            log_access(user, sf, doc, request, 'DOWNLOAD' if request.GET.get("dl") else 'VIEW')
        elif not _staff_can_view(user, path) or not _trip_file_allowed(user, path) or not _collab_file_allowed(user, path):
            raise Http404("Không tìm thấy tệp")
    elif not _anonymous_can_view(request, path):
        # Trả 404 thay vì 403 để không lộ việc file có tồn tại hay không
        raise Http404("Không tìm thấy tệp")

    content_type, _ = mimetypes.guess_type(full_path)
    content_type = content_type or "application/octet-stream"
    filename = os.path.basename(full_path)

    archived = None
    if not on_disk:
        # File đã nén lưu trữ (docs/17): quyền đã kiểm ở trên; chỉ giải nén đúng file này từ gói zip
        from apps.documents.archive import read_member
        archived = read_member(path.lstrip("/"))
        if archived is None:
            raise Http404("Không tìm thấy tệp")

    if archived is not None:
        response = HttpResponse(archived, content_type=content_type)
    elif getattr(settings, "MEDIA_USE_X_ACCEL", False):
        response = HttpResponse(content_type=content_type)
        rel = os.path.relpath(full_path, doc_root).replace(os.sep, "/")
        response["X-Accel-Redirect"] = "/protected-media/" + rel
    else:
        response = FileResponse(open(full_path, "rb"), content_type=content_type)
    if content_type in INLINE_SAFE_TYPES:
        response["Content-Disposition"] = f'inline; filename="{filename}"'
    else:
        # HTML/SVG/... không được hiển thị trực tiếp trên cùng origin (chống XSS lưu trữ): buộc tải xuống
        response["Content-Type"] = "application/octet-stream"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["Cache-Control"] = "private, max-age=3600"
    response["X-Content-Type-Options"] = "nosniff"
    return response
