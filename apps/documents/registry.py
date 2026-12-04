"""Lưu tài liệu vào kho chuẩn: ghi file, đăng ký StoredFile, tạo Document + DocumentLink, kiểm quyền mở file, nhật ký truy cập.

Một cửa duy nhất cho mọi loại tài liệu mới (docs/17 §6e). Hàm lưu trả tên file (tương đối MEDIA_ROOT) cho FileField cũ
nên các bảng cũ (TaskAttachment, ChatAttachment...) giữ nguyên hợp đồng API.
"""
import datetime

from django.core.files.storage import default_storage

from apps.documents.models import (
    ArchiveUnit, Classification, Document, DocumentAccessLog, DocumentCategory, DocumentLink, StoredFile, Zone,
    register_stored_file,
)

C0, C1, C2, C3 = Classification.C0, Classification.C1, Classification.C2, Classification.C3

# Loại tài liệu mặc định (công ty chỉnh được trong DocumentCategory). Hạn lưu là đề xuất theo luật VN, chờ kế toán/pháp chế xác nhận.
DEFAULT_CATEGORIES = {
    'TASK_ATTACH': dict(name='Đính kèm công việc', zone=Zone.COLLAB, default_classification=C1, retention_years=10, archive_unit=ArchiveUnit.MONTH, max_files=10),
    'CHAT_ATTACH': dict(name='Đính kèm chat', zone=Zone.COLLAB, default_classification=C1, retention_years=2, archive_unit=ArchiveUnit.MONTH, max_files=99),
}


def get_category(company, code):
    """Loại tài liệu của công ty; chưa có thì tạo từ mặc định (không cần chạy seed trước)."""
    cat = DocumentCategory.objects.filter(company=company, code=code).first()
    if cat is None:
        spec = DEFAULT_CATEGORIES[code]
        cat, _ = DocumentCategory.objects.get_or_create(company=company, code=code, defaults=spec)
    return cat


def _retention_until(years, today=None):
    if not years:
        return None
    today = today or datetime.date.today()
    try:
        return today.replace(year=today.year + int(years))
    except ValueError:   # 29/02
        return today.replace(year=today.year + int(years), day=28)


def save_document(company, category_code, rel_path, fileobj, user=None, *, title='', links=(), classification=None, doc_date=None):
    """Ghi file tại rel_path, đăng ký kho và tạo hồ sơ. links = [(entity_type, entity_id[, role])]. Trả (tên file, Document)."""
    cat = get_category(company, category_code)
    label = user.get_username() if user is not None and getattr(user, 'is_authenticated', False) else ''
    name = default_storage.save(rel_path, fileobj)
    sf = register_stored_file(company, f'/media/{name}', label=label)
    cls = classification or cat.default_classification
    if sf.classification != cls:
        sf.classification = cls
        sf.save(update_fields=['classification', 'updated_at'])
    doc = Document.objects.create(
        company=company, category=cat, classification=cls, title=title[:255], doc_date=doc_date, stored_file=sf,
        retention_until=_retention_until(cat.retention_years), uploaded_by=user if label else None)
    for link in links:
        etype, eid = link[0], link[1]
        DocumentLink.objects.get_or_create(
            company=company, document=doc, entity_type=etype, entity_id=eid, defaults={'role': link[2] if len(link) > 2 else 'PRIMARY'})
    return name, doc


def soft_delete_for_file(rel_name, user=None):
    """Gỡ mềm hồ sơ của file (file vật lý và StoredFile giữ nguyên, bất biến 1)."""
    n = 0
    for doc in Document.objects.filter(stored_file__rel_path=rel_name.lstrip('/')):
        if doc.legal_hold:
            continue
        doc.deleted_by = user if user is not None and getattr(user, 'is_authenticated', False) else None
        doc.save(update_fields=['deleted_by'])
        doc.delete()
        n += 1
    return n


# ---------------------------------------------------------------- Quyền mở file
def _link_allowed(user, link, category):
    """Quyền theo thực thể gắn. Loại thực thể chưa biết: chỉ khi người xem có quyền module của loại tài liệu (mặc định từ chối)."""
    from core import access
    if category.permission_module and not access.can(user, category.permission_module, 'view'):
        return False
    t, eid = link.entity_type, link.entity_id
    if t == DocumentLink.Entity.TASK:
        from apps.collaboration.models import OfficeTask
        return OfficeTask.objects.filter(id=eid, is_deleted=False).exists()
    if t == DocumentLink.Entity.CHAT_ROOM:
        from apps.collaboration.models import ChatRoom
        from apps.collaboration.task_chat import user_can_access_room
        room = ChatRoom.objects.filter(id=eid, is_deleted=False).first()
        return bool(room and user_can_access_room(user, room))
    return bool(category.permission_module)


def file_access(user, rel_path):
    """(StoredFile, Document, được_phép) cho đường dẫn thuộc kho chuẩn; được_phép=False cho file mồ côi/đã gỡ.
    Không có StoredFile: (None, None, False) vì mọi đường dẫn dưới gốc mới đều phải đăng ký."""
    rel = rel_path.lstrip('/')
    sf = StoredFile.objects.filter(rel_path=rel).first()
    if sf is None:
        return None, None, False
    for doc in Document.objects.filter(stored_file=sf).select_related('category').prefetch_related('links'):
        if any(_link_allowed(user, link, doc.category) for link in doc.links.all()):
            return sf, doc, True
    return sf, None, False


def log_access(user, sf, doc, request, action='VIEW'):
    """C2 và C3 luôn ghi; C1 chỉ ghi khi tải; C0 không ghi."""
    cls = (doc.classification if doc else sf.classification)
    if cls == C0 or (cls == C1 and action == 'VIEW'):
        return
    ip = (request.META.get('REMOTE_ADDR') or None) if request is not None else None
    DocumentAccessLog.objects.create(
        company=sf.company, stored_file=sf, document=doc, user=user if getattr(user, 'is_authenticated', False) else None,
        user_label=getattr(user, 'username', '')[:150], action=action, classification=cls, ip_address=ip)
