"""Phòng chat gắn với công việc và nhắc tên (@) trong tin nhắn.

- Nhóm chat KHÔNG tự tạo: người dùng chủ động tạo nhóm thủ công hoặc "Tạo nhóm chat cho công việc này".
- Nhóm của công việc mặc định có người giao, người nhận, người theo dõi; đổi người nhận thì đồng bộ thành viên.
- Chủ nhóm (người tạo) hoặc quản trị giải tán nhóm (xóa mềm, gỡ liên kết công việc).
- Tin nhắn có @Tên (họ tên nhân sự hoặc username) tạo Notification CHAT_MENTION cho người được nhắc.
"""
import logging
import re

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from apps.collaboration.models import (
    ChatParticipant, ChatRoom, Notification, NotificationType, RoomType,
)

logger = logging.getLogger(__name__)
User = get_user_model()


def task_member_ids(task):
    """Tập id người dùng thuộc công việc: người giao, người nhận, người theo dõi."""
    ids = set(task.followers.values_list('id', flat=True))
    if task.reporter_id:
        ids.add(task.reporter_id)
    if task.assignee_id:
        ids.add(task.assignee_id)
    return ids


def sync_task_room_participants(task, remove_user_ids=()):
    """Thêm thành viên công việc còn thiếu vào nhóm đã có; chỉ gỡ người nêu trong remove_user_ids
    (vd người nhận cũ) nếu họ không còn thuộc công việc và không phải chủ nhóm. Thành viên chủ nhóm tự thêm được giữ nguyên."""
    if not task.chat_room_id:
        return
    room = task.chat_room
    if room.is_deleted:
        return
    wanted = task_member_ids(task)
    existing = {p.user_id: p for p in ChatParticipant.objects.filter(room=room)}
    for uid in wanted - existing.keys():
        ChatParticipant.objects.create(room=room, user_id=uid, is_admin=(uid == task.reporter_id))
    for uid in set(remove_user_ids or ()):
        part = existing.get(uid)
        if part and uid not in wanted and uid != room.created_by_id:
            part.delete()


def is_system_admin(user):
    """Superuser hoặc cấp quản trị (hierarchy_level >= 100) theo cùng quy tắc danh bạ giao việc."""
    if user.is_superuser:
        return True
    employee = getattr(user, 'employee', None)
    return bool(employee and employee.hierarchy_level >= 100)


def can_manage_room(user, room):
    """Chủ nhóm (người tạo) hoặc quản trị: thêm/bớt thành viên, giải tán."""
    return bool(room.created_by_id == user.id or is_system_admin(user))


def can_manage_task_room(user, task):
    """Người giao/nhận/theo dõi công việc hoặc người có quyền sửa công việc (cùng quy tắc PUT task)."""
    if user.is_superuser or user.id in task_member_ids(task):
        return True
    employee = getattr(user, 'employee', None)
    if not employee:
        return False
    if employee.is_department_head and employee.department == task.department:
        return True
    return employee.hierarchy_level >= 80


def create_group_room(owner, name, member_ids, description='', task=None):
    """Tạo nhóm GROUP: người tạo là chủ nhóm (is_admin), thêm các thành viên (không trùng). Trả về ChatRoom."""
    room = ChatRoom.objects.create(
        name=(name or '').strip()[:255],
        room_type=RoomType.GROUP,
        description=description,
        created_by=owner,
        last_message_at=timezone.now(),
    )
    ChatParticipant.objects.create(room=room, user=owner, is_admin=True)
    for uid in {int(i) for i in member_ids} - {owner.id}:
        ChatParticipant.objects.create(room=room, user_id=uid)
    if task is not None:
        task.chat_room = room
        task.save(update_fields=['chat_room'])
    return room


def dissolve_room(room, actor):
    """Giải tán nhóm: xóa mềm phòng (giữ nguyên tin nhắn), gỡ liên kết công việc, báo cho thành viên khác."""
    from apps.collaboration.models import OfficeTask
    member_ids = list(ChatParticipant.objects.filter(room=room).exclude(user=actor).values_list('user_id', flat=True))
    room_name = room.name
    room_id = room.id
    OfficeTask.all_objects.filter(chat_room=room).update(chat_room=None)
    room.delete()
    try:
        actor_name = _display_name(actor)
        for uid in member_ids:
            Notification.objects.create(
                recipient_id=uid,
                sender=actor,
                notification_type=NotificationType.SYSTEM,
                title=f"Nhóm chat '{room_name}' đã giải tán",
                message=f"{actor_name} đã giải tán nhóm '{room_name}'.",
                target_type='CHAT',
                target_id=room_id,
                link_url='#chat',
            )
    except Exception:
        logger.exception("Không gửi được thông báo giải tán nhóm %s", room_id)


def user_can_access_room(user, room):
    """Cùng quy tắc với danh sách phòng: toàn công ty, kênh phòng ban của mình, phòng mình tham gia/tạo."""
    if room.is_deleted:
        return False
    if user.is_superuser or room.room_type == RoomType.COMPANY:
        return True
    if room.created_by_id == user.id:
        return True
    if ChatParticipant.objects.filter(room=room, user=user).exists():
        return True
    employee = getattr(user, 'employee', None)
    return bool(room.room_type == RoomType.DEPARTMENT and employee and employee.department == room.department)


def _room_candidates(room):
    """Người có thể được @ trong phòng."""
    qs = User.objects.filter(is_active=True)
    if room.room_type != RoomType.COMPANY:
        q = Q(chat_participations__room=room)
        if room.created_by_id:
            q |= Q(id=room.created_by_id)
        if room.room_type == RoomType.DEPARTMENT and room.department:
            q |= Q(employee__department=room.department)
        qs = qs.filter(q)
    return qs.select_related('employee').distinct()


def _display_name(user):
    employee = getattr(user, 'employee', None)
    return employee.full_name if employee and employee.full_name else (user.get_full_name() or user.username)


def find_mentioned_users(content, room, exclude_user=None):
    """Trả danh sách user được @ trong nội dung (khớp họ tên hoặc username, không phân biệt hoa thường)."""
    if not content or '@' not in content:
        return []
    found = {}
    for user in _room_candidates(room):
        if exclude_user and user.id == exclude_user.id:
            continue
        for name in {_display_name(user), user.username}:
            if name and re.search(r'(?<!\w)@' + re.escape(name) + r'(?!\w)', content, flags=re.IGNORECASE):
                found[user.id] = user
                break
    return list(found.values())


def notify_mentions(message, room, sender):
    """Tạo thông báo CHAT_MENTION cho người được nhắc. Lỗi chỉ ghi log."""
    try:
        users = find_mentioned_users(message.content, room, exclude_user=sender)
        sender_name = _display_name(sender)
        preview = message.content if len(message.content) <= 140 else message.content[:137] + '...'
        for user in users:
            Notification.objects.create(
                recipient=user,
                sender=sender,
                notification_type=NotificationType.CHAT_MENTION,
                title=f"{sender_name} nhắc đến bạn trong '{room.name}'",
                message=preview,
                target_type='CHAT',
                target_id=room.id,
                link_url='#chat',
            )
        return users
    except Exception:
        logger.exception("Không tạo được thông báo nhắc tên cho tin nhắn %s", getattr(message, 'id', '?'))
        return []
