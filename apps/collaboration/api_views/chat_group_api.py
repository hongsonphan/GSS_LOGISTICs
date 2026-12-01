"""Nhóm chat chủ động: thành viên, rời nhóm, giải tán và nhóm chat của công việc."""
import logging

from django.contrib.auth import get_user_model
from rest_framework import permissions, status, views
from rest_framework.response import Response

from apps.collaboration.api_views.chat_api import parse_company_member_ids
from apps.collaboration.api_views.tasks_api import resolve_task_id
from apps.collaboration.models import ChatParticipant, ChatRoom, OfficeTask, RoomType
from apps.collaboration.serializers import ChatRoomListSerializer, UserSimpleSerializer
from apps.collaboration.task_chat import (
    can_manage_room, can_manage_task_room, create_group_room, dissolve_room,
    sync_task_room_participants, task_member_ids, user_can_access_room,
)

logger = logging.getLogger(__name__)
User = get_user_model()


def _fail(message, code):
    return Response({'success': False, 'message': message}, status=code)


def _get_group_room(room_id):
    return ChatRoom.objects.filter(id=room_id, is_deleted=False, room_type=RoomType.GROUP).first()


class ChatRoomDetailAPIView(views.APIView):
    """DELETE: giải tán nhóm (chủ nhóm hoặc quản trị). PATCH: đổi tên nhóm (chủ nhóm hoặc quản trị)."""
    permission_classes = [permissions.IsAuthenticated]

    def delete(self, request, room_id):
        room = _get_group_room(room_id)
        if room is None:
            return _fail('Nhóm chat không tồn tại hoặc không thể giải tán.', status.HTTP_404_NOT_FOUND)
        if not can_manage_room(request.user, room):
            return _fail('Chỉ chủ nhóm hoặc quản trị mới giải tán được nhóm.', status.HTTP_403_FORBIDDEN)
        dissolve_room(room, request.user)
        return Response({'success': True, 'message': 'Đã giải tán nhóm chat.'})

    def patch(self, request, room_id):
        room = _get_group_room(room_id)
        if room is None:
            return _fail('Nhóm chat không tồn tại.', status.HTTP_404_NOT_FOUND)
        if not can_manage_room(request.user, room):
            return _fail('Chỉ chủ nhóm hoặc quản trị mới đổi được tên nhóm.', status.HTTP_403_FORBIDDEN)
        name = str(request.data.get('name') or '').strip()
        if not name:
            return _fail('Vui lòng nhập tên nhóm.', status.HTTP_400_BAD_REQUEST)
        room.name = name[:255]
        room.save(update_fields=['name'])
        data = ChatRoomListSerializer(room, context={'request': request}).data
        return Response({'success': True, 'data': data, 'message': 'Đã đổi tên nhóm.'})


class ChatRoomMembersAPIView(views.APIView):
    """GET: danh sách thành viên (thành viên xem được). POST: thêm thành viên. DELETE ?user_id=: bớt thành viên."""
    permission_classes = [permissions.IsAuthenticated]

    def _members_payload(self, room, request):
        parts = ChatParticipant.objects.filter(room=room).select_related('user', 'user__employee').order_by('id')
        members = []
        for part in parts:
            info = UserSimpleSerializer(part.user).data
            info['is_owner'] = part.user_id == room.created_by_id
            members.append(info)
        return {'members': members, 'can_manage': can_manage_room(request.user, room), 'owner_id': room.created_by_id}

    def get(self, request, room_id):
        room = _get_group_room(room_id)
        if room is None:
            return _fail('Nhóm chat không tồn tại.', status.HTTP_404_NOT_FOUND)
        if not user_can_access_room(request.user, room):
            return _fail('Bạn không thuộc nhóm chat này.', status.HTTP_403_FORBIDDEN)
        return Response({'success': True, **self._members_payload(room, request)})

    def post(self, request, room_id):
        room = _get_group_room(room_id)
        if room is None:
            return _fail('Nhóm chat không tồn tại.', status.HTTP_404_NOT_FOUND)
        if not can_manage_room(request.user, room):
            return _fail('Chỉ chủ nhóm hoặc quản trị mới thêm được thành viên.', status.HTTP_403_FORBIDDEN)
        ids, err = parse_company_member_ids(request.user, request.data.get('user_ids'))
        if err:
            return _fail(err, status.HTTP_400_BAD_REQUEST)
        if not ids:
            return _fail('Hãy chọn thành viên cần thêm.', status.HTTP_400_BAD_REQUEST)
        existing = set(ChatParticipant.objects.filter(room=room).values_list('user_id', flat=True))
        for uid in ids - existing:
            ChatParticipant.objects.create(room=room, user_id=uid)
        return Response({'success': True, 'message': 'Đã thêm thành viên.', **self._members_payload(room, request)})

    def delete(self, request, room_id):
        room = _get_group_room(room_id)
        if room is None:
            return _fail('Nhóm chat không tồn tại.', status.HTTP_404_NOT_FOUND)
        if not can_manage_room(request.user, room):
            return _fail('Chỉ chủ nhóm hoặc quản trị mới bớt được thành viên.', status.HTTP_403_FORBIDDEN)
        user_id = request.query_params.get('user_id') or request.data.get('user_id')
        if not str(user_id or '').isdigit():
            return _fail('Thiếu thành viên cần bớt.', status.HTTP_400_BAD_REQUEST)
        if int(user_id) == room.created_by_id:
            return _fail('Không thể bớt chủ nhóm; hãy giải tán nhóm nếu không cần nữa.', status.HTTP_400_BAD_REQUEST)
        deleted, _ = ChatParticipant.objects.filter(room=room, user_id=int(user_id)).delete()
        if not deleted:
            return _fail('Người này không thuộc nhóm.', status.HTTP_404_NOT_FOUND)
        return Response({'success': True, 'message': 'Đã bớt thành viên.', **self._members_payload(room, request)})


class ChatRoomLeaveAPIView(views.APIView):
    """Thành viên thường rời nhóm. Chủ nhóm không rời được (phải giải tán)."""
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, room_id):
        room = _get_group_room(room_id)
        if room is None:
            return _fail('Nhóm chat không tồn tại.', status.HTTP_404_NOT_FOUND)
        if room.created_by_id == request.user.id:
            return _fail('Chủ nhóm không thể rời nhóm; hãy giải tán nhóm nếu không cần nữa.', status.HTTP_400_BAD_REQUEST)
        deleted, _ = ChatParticipant.objects.filter(room=room, user=request.user).delete()
        if not deleted:
            return _fail('Bạn không thuộc nhóm chat này.', status.HTTP_403_FORBIDDEN)
        return Response({'success': True, 'message': 'Đã rời nhóm chat.'})


class OfficeTaskChatRoomAPIView(views.APIView):
    """Nhóm chat của công việc, tạo chủ động.

    POST: nếu công việc đã có nhóm thì trả nhóm đó (người có quyền trên công việc được thêm vào nhóm nếu chưa là thành viên);
    nếu chưa có thì tạo nhóm mới, mặc định gồm người giao/nhận/theo dõi + thành viên chọn thêm (member_ids).
    """
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, pk):
        task = OfficeTask.objects.filter(pk=resolve_task_id(pk), is_deleted=False).first()
        if task is None:
            return _fail('Không tìm thấy công việc.', status.HTTP_404_NOT_FOUND)
        if not can_manage_task_room(request.user, task):
            return _fail('Bạn không có quyền tạo nhóm chat cho công việc này.', status.HTTP_403_FORBIDDEN)

        room = task.chat_room if task.chat_room_id and not task.chat_room.is_deleted else None
        if room is not None:
            ChatParticipant.objects.get_or_create(room=room, user=request.user)
            data = ChatRoomListSerializer(room, context={'request': request}).data
            return Response({'success': True, 'data': data, 'created': False, 'message': 'Đã mở nhóm chat của công việc.'})

        extra_ids, err = parse_company_member_ids(request.user, request.data.get('member_ids'))
        if err:
            return _fail(err, status.HTTP_400_BAD_REQUEST)
        name = str(request.data.get('name') or '').strip() or f"{task.code} - {task.title}"
        room = create_group_room(
            request.user, name, extra_ids | task_member_ids(task),
            description=f"Thảo luận công việc {task.code}", task=task)
        sync_task_room_participants(task)
        data = ChatRoomListSerializer(room, context={'request': request}).data
        return Response({'success': True, 'data': data, 'created': True, 'message': 'Đã tạo nhóm chat cho công việc.'},
                        status=status.HTTP_201_CREATED)
