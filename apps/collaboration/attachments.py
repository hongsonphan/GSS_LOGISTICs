"""Đặt tên chuẩn, lưu và phân quyền xóa cho tệp đính kèm của công việc và chat.

Tên tệp công việc: {MÃ_TASK}.{BƯỚC}{NN}[{MÃ_CHUYẾN}].ext, ví dụ TK.2611.007.101[VC.001.BK.2611.001].png
  - MÃ_TASK: mã công việc (TK.2611.007).
  - BƯỚC + NN: viết liền, NN luôn 2 chữ số cuối. BƯỚC = số thứ tự mục checklist (1, 2, ... 10, ...); 0 = tệp chung của công việc.
    "101" = bước 1, ảnh 01; "1002" = bước 10, ảnh 02; "001" = tệp chung, ảnh 01. Tối đa 10 tệp đang có mỗi bước (tệp đã gỡ không tính).
  - [MÃ_CHUYẾN]: mã chuyến (trip_code, "mã DV": GSS dạng VC.001.BK.2611.001) trong ngoặc vuông, chỉ có khi công việc gắn chuyến xe.
  - NN không bao giờ dùng lại: tệp đã gỡ mềm vẫn nằm trên đĩa nên số của nó vẫn bị chiếm.
Tên tệp chat: gắn thẻ công việc thì theo quy tắc trên (bước 0); không thì CHAT{id phòng}_{YYYYMMDD}_{NN}.ext.
Thư mục (apps/documents/paths.py): công việc gắn chuyến -> <MÃ>/OPS/<YYYY_MM>/<B/L>/<Cont>/Cong_Viec/<MÃ_TASK>/ (vào gói nén B/L);
công việc không gắn chuyến -> <MÃ>/COLLAB/<YYYY_MM>/Cong_Viec/<MÃ_TASK>/; chat -> <MÃ>/COLLAB/<YYYY_MM>/Chat/<id phòng>/.
Mỗi file được đăng ký kho (StoredFile + Document + DocumentLink, nhãn C1) qua apps/documents/registry.py.
Tên gốc người dùng chọn giữ ở `original_name` để hiển thị.

Xóa tệp luôn là xóa mềm (bất biến 1, docs/13 L17): đặt is_deleted, giữ file trên đĩa, ghi nhật ký.
"""
import os
import re
from datetime import timedelta

from django.core.files.storage import default_storage
from django.utils import timezone

OWN_DELETE_WINDOW = timedelta(hours=24)

def _code(value, keep_dot=False):
    pattern = r'[^A-Za-z0-9.]+' if keep_dot else r'[^A-Za-z0-9]+'
    return re.sub(pattern, '', str(value or '').upper()).strip('.')


def _ext(orig_name):
    ext = os.path.splitext(str(orig_name or ''))[1].lower()
    return ext if re.match(r'^\.[a-z0-9]{1,5}$', ext) else ''


def checklist_stt(checklist):
    """Thứ tự (từ 1) của mục kiểm tra còn hiệu lực trong công việc, khớp số thứ tự người dùng thấy trên màn hình."""
    from apps.collaboration.models import TaskChecklist
    ids = list(TaskChecklist.objects.filter(task_id=checklist.task_id).order_by('order', 'created_at', 'id').values_list('id', flat=True))
    return ids.index(checklist.id) + 1 if checklist.id in ids else 0


class AttachmentNameError(ValueError):
    """Không đặt được tên chuẩn (vd hết số NN hoặc quá 10 tệp cho một bước)."""


MAX_FILES_PER_STEP = 10   # số tệp đang hiện của một bước (tệp đã gỡ không tính)
MAX_SEQ_PER_STEP = 99     # giới hạn kỹ thuật của NN (2 chữ số); số đã gỡ không dùng lại
_TASK_NAME_RE = re.compile(r'^(?P<code>.+?)\.(?P<digits>\d{3,})(?:\[[^\]]*\])?(?:\.[A-Za-z0-9]{1,5})?$')


def _existing_names(folder):
    try:
        return default_storage.listdir(folder)[1]
    except (FileNotFoundError, NotADirectoryError, OSError):
        return []


def _next_task_seq(folder, code, step):
    """NN kế tiếp của (mã việc, bước) trong thư mục: lớn nhất đang có + 1."""
    used = []
    for f in _existing_names(folder):
        m = _TASK_NAME_RE.match(f)
        if m and m.group('code') == code and int(m.group('digits')[:-2]) == step:
            used.append(int(m.group('digits')[-2:]))
    seq = max(used or [0]) + 1
    if seq > MAX_SEQ_PER_STEP:
        raise AttachmentNameError(f'Mỗi bước tối đa {MAX_SEQ_PER_STEP} tệp đính kèm; hãy gắn sang bước khác hoặc gỡ bớt.')
    return seq


def task_trip_code(task):
    trip = getattr(task, 'related_trip', None) if task.related_trip_id else None
    return _code(trip.trip_code, keep_dot=True) if trip and trip.trip_code else ''


def task_code_of(task):
    return _code(task.code, keep_dot=True) or f'TASK{task.pk}'


def task_file_name(task, step, seq, orig_name):
    trip = task_trip_code(task)
    return f'{task_code_of(task)}.{step}{seq:02d}' + (f'[{trip}]' if trip else '') + _ext(orig_name)


def _task_name_in(folder, task, step, orig_name):
    return f'{folder}/{task_file_name(task, step, _next_task_seq(folder, task_code_of(task), step), orig_name)}'


def task_attachment_path(task, checklist, orig_name):
    from apps.documents.paths import task_folder
    folder = task_folder(task)
    step = (checklist_stt(checklist) if checklist is not None else 0) or 0
    return _task_name_in(folder, task, step, orig_name)


def chat_attachment_path(room, task, orig_name, when=None):
    from apps.documents.paths import chat_folder
    when = when or timezone.now()
    folder = chat_folder(room, when)
    if task is not None:
        return _task_name_in(folder, task, 0, orig_name)
    base = f'CHAT{room.id}_{timezone.localtime(when).strftime("%Y%m%d")}'
    used = [int(m.group(1)) for f in _existing_names(folder) if f.startswith(f'{base}_')
            for m in [re.search(r'_(\d{2,})(?:\.[A-Za-z0-9]{1,5})?$', f)] if m]
    seq = max(used or [0]) + 1
    if seq > MAX_SEQ_PER_STEP:
        raise AttachmentNameError(f'Mỗi phòng tối đa {MAX_SEQ_PER_STEP} tệp mỗi ngày.')
    return f'{folder}/{base}_{seq:02d}{_ext(orig_name)}'


def task_links(task):
    """Liên kết kho của tệp công việc: công việc (cấp quyền xem) và chuyến nếu có (để vào gói nén B/L)."""
    links = [('TASK', task.id)]
    if task.related_trip_id:
        links.append(('TRIP', task.related_trip_id, 'REFERENCE'))
    return links


def store_task_file(task, checklist, fileobj, user):
    from apps.documents.registry import save_document
    name, _doc = save_document(task.company, 'TASK_ATTACH', task_attachment_path(task, checklist, fileobj.name), fileobj, user,
                               title=fileobj.name, links=task_links(task))
    return name


def store_chat_file(room, task, fileobj, user, when):
    """Tệp chat chỉ gắn phòng chat (quyền xem theo thành viên phòng), kể cả khi tin nhắn thẻ công việc."""
    from apps.documents.registry import save_document
    name, _doc = save_document(room.company, 'CHAT_ATTACH', chat_attachment_path(room, task, fileobj.name, when), fileobj, user,
                               title=fileobj.name, links=[('CHAT_ROOM', room.id)])
    return name


# ---------------------------------------------------------------- Quyền xóa
def _is_admin(user):
    from apps.collaboration.task_chat import is_system_admin
    return is_system_admin(user)


def _level(user):
    employee = getattr(user, 'employee', None)
    return employee.hierarchy_level if employee else 0


def _within_window(att):
    return bool(att.created_at and timezone.now() - att.created_at <= OWN_DELETE_WINDOW)


def can_delete_task_attachment(user, att):
    """Người tải lên xóa trong 24 giờ; người giao việc, cấp ≥ 80, quản trị xóa lúc nào cũng được.
    Công việc đã hoàn thành: chỉ quản trị."""
    from apps.collaboration.models import TaskStatus
    if att.is_deleted or not user.is_authenticated:
        return False
    if _is_admin(user):
        return True
    task = att.task
    if task.status == TaskStatus.DONE:
        return False
    if task.reporter_id == user.id or _level(user) >= 80:
        return True
    return att.uploaded_by_id == user.id and _within_window(att)


def can_delete_chat_attachment(user, att):
    """Người gửi xóa trong 24 giờ; chủ nhóm hoặc quản trị xóa lúc nào cũng được."""
    from apps.collaboration.task_chat import can_manage_room
    if att.is_deleted or not user.is_authenticated:
        return False
    msg = att.message
    if msg.sender_id == user.id and _within_window(att):
        return True
    return can_manage_room(user, msg.room)


def soft_delete(att, user):
    att.deleted_by = user
    att.is_deleted = True
    att.deleted_at = timezone.now()
    att.save(update_fields=['deleted_by', 'is_deleted', 'deleted_at'])
    from apps.documents.registry import soft_delete_for_file
    soft_delete_for_file(att.file.name, user)
