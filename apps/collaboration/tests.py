from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from django.utils import timezone
from apps.personnel.models import Employee, Department, EmployeeRole
from apps.collaboration.models import (
    PostCategory, CompanyPost, PostComment, PostReadStatus,
    OfficeTask, TaskPriority, TaskStatus, TaskChecklist, TaskComment, TaskActivityLog,
    RoomType, ChatRoom, ChatParticipant, ChatMessage, Notification, NotificationType
)

User = get_user_model()


class CollaborationTestSuite(TestCase):
    """Bộ kiểm thử tích hợp toàn diện cho phân hệ Bản tin, Giao việc và Chat nội bộ."""

    def setUp(self):
        self.client = Client()

        # Tạo tài khoản Ban Giám Đốc
        self.director_user = User.objects.create_user(
            username='director_test',
            password='Password123!',
            first_name='Võ',
            last_name='Triền'
        )
        self.director_emp = Employee.objects.create(
            user=self.director_user,
            code='BGD01',
            full_name='Nguyễn Giám Đốc',
            department=Department.MANAGEMENT,
            role=EmployeeRole.DIRECTOR,
            is_department_head=True,
            phone_number='0901111111'
        )

        # Tạo tài khoản Trưởng phòng Điều Vận
        self.dispatcher_user = User.objects.create_user(
            username='dispatcher_test',
            password='Password123!',
            first_name='Nguyễn',
            last_name='Điều Độ'
        )
        self.dispatcher_emp = Employee.objects.create(
            user=self.dispatcher_user,
            code='DD01',
            full_name='Nguyễn Điều Độ',
            department=Department.DISPATCH,
            role=EmployeeRole.DISPATCHER,
            is_department_head=True,
            phone_number='0902222222'
        )

        # Tạo tài khoản Chuyên viên Điều độ (Cấp dưới)
        self.staff_dispatcher_user = User.objects.create_user(
            username='staff_dispatcher_test',
            password='Password123!',
            first_name='Phạm',
            last_name='Điều Độ Viên'
        )
        self.staff_dispatcher_emp = Employee.objects.create(
            user=self.staff_dispatcher_user,
            code='DD02',
            full_name='Phạm Điều Độ Viên',
            department=Department.DISPATCH,
            role=EmployeeRole.DISPATCHER,
            is_department_head=False,
            phone_number='0902222223'
        )

        # Tạo tài khoản Kế toán trưởng
        self.accountant_user = User.objects.create_user(
            username='accountant_test',
            password='Password123!',
            first_name='Trần',
            last_name='Kế Toán'
        )
        self.accountant_emp = Employee.objects.create(
            user=self.accountant_user,
            code='KT01',
            full_name='Trần Kế Toán',
            department=Department.ACCOUNTING,
            role=EmployeeRole.ACCOUNTANT,
            is_department_head=True,
            phone_number='0903333333'
        )

        # Tạo tài khoản Hành chính Nhân sự
        self.hr_user = User.objects.create_user(
            username='hr_test',
            password='Password123!',
            first_name='Lê',
            last_name='Nhân Sự'
        )
        self.hr_emp = Employee.objects.create(
            user=self.hr_user,
            code='NS01',
            full_name='Lê Nhân Sự',
            department=Department.HR,
            role=EmployeeRole.ACCOUNTANT,
            is_department_head=True,
            phone_number='0904444444'
        )

    # ----------------------------------------------------
    # 1. KIỂM THỬ BẢN TIN CÔNG TY
    # ----------------------------------------------------
    def test_company_news_lifecycle(self):
        """Kiểm thử chu trình đăng, ghim, xem chi tiết và bình luận bản tin công ty."""
        self.client.force_login(self.director_user)

        # 1. Lấy danh mục
        res_cat = self.client.get('/api/collaboration/news/categories/')
        self.assertEqual(res_cat.status_code, 200)
        self.assertTrue(len(res_cat.json()['data']) >= 4)
        cat_id = res_cat.json()['data'][0]['id']

        # 2. Đăng bản tin
        post_data = {
            'title': 'Thông báo triển khai kế hoạch vận tải Quý 4/2026',
            'category_id': cat_id,
            'summary': 'Tập trung cao độ cho mùa cao điểm xuất nhập khẩu container.',
            'content': 'Toàn thể cán bộ nhân viên văn phòng tuân thủ nghiêm ngặt quy trình SOP.',
            'is_pinned': True,
            'is_urgent': True,
            'target_department': 'ALL'
        }
        res_create = self.client.post('/api/collaboration/news/posts/', post_data)
        self.assertEqual(res_create.status_code, 201)
        post_id = res_create.json()['data']['id']

        # 3. Kế toán xem chi tiết bản tin
        self.client.force_login(self.accountant_user)
        res_detail = self.client.get(f'/api/collaboration/news/posts/{post_id}/')
        self.assertEqual(res_detail.status_code, 200)
        self.assertEqual(res_detail.json()['data']['view_count'], 1)
        self.assertTrue(res_detail.json()['data']['is_read'])

        # 4. Kế toán bình luận
        res_comment = self.client.post(f'/api/collaboration/news/posts/{post_id}/comments/', {
            'content': 'Phòng Kế toán đã nắm thông tin và sẵn sàng đối soát cước nhanh.'
        })
        self.assertEqual(res_comment.status_code, 201)

        # 5. Kiểm tra danh sách hiển thị
        res_list = self.client.get('/api/collaboration/news/posts/')
        self.assertEqual(res_list.status_code, 200)
        self.assertEqual(len(res_list.json()['data']), 1)
        self.assertEqual(res_list.json()['data'][0]['comments_count'], 1)

    def test_company_post_pinning_and_ordering(self):
        """Kiểm thử tính năng ghim bài viết, phân quyền ghim và đảm bảo bài ghim luôn đứng đầu danh sách."""
        # 1. Ban Giám Đốc tạo bài 1 (không ghim)
        self.client.force_login(self.director_user)
        res1 = self.client.post('/api/collaboration/news/posts/', {
            'title': 'Bản tin số 1 (cũ)',
            'content': 'Nội dung bài viết số 1',
            'is_pinned': False,
            'is_urgent': False
        })
        self.assertEqual(res1.status_code, 201)
        post1_id = res1.json()['data']['id']

        # 2. Ban Giám Đốc tạo bài 2 (tạo sau bài 1, không ghim)
        res2 = self.client.post('/api/collaboration/news/posts/', {
            'title': 'Bản tin số 2 (mới hơn)',
            'content': 'Nội dung bài viết số 2',
            'is_pinned': False,
            'is_urgent': False
        })
        self.assertEqual(res2.status_code, 201)
        post2_id = res2.json()['data']['id']

        # Danh sách ban đầu: bài 2 (mới hơn) đứng trước bài 1
        res_list1 = self.client.get('/api/collaboration/news/posts/')
        self.assertEqual(res_list1.json()['data'][0]['id'], post2_id)
        self.assertEqual(res_list1.json()['data'][1]['id'], post1_id)

        # 3. Thử nhân viên cấp dưới (không phải trưởng phòng/BGD, không phải tác giả) ghim bài 1 -> Bị từ chối HTTP 403
        self.client.force_login(self.staff_dispatcher_user)
        res_staff_pin = self.client.post(f'/api/collaboration/news/posts/{post1_id}/pin/')
        self.assertEqual(res_staff_pin.status_code, 403)

        # 4. Ban Giám Đốc ghim bài 1 lên đầu trang
        self.client.force_login(self.director_user)
        res_pin = self.client.post(f'/api/collaboration/news/posts/{post1_id}/pin/')
        self.assertEqual(res_pin.status_code, 200)
        self.assertTrue(res_pin.json()['is_pinned'])
        self.assertIn('Đã ghim', res_pin.json()['message'])

        # 5. Kiểm tra danh sách: Bài 1 (được ghim) PHẢI LẬP TỨC NHẢY LÊN ĐẦU TIÊN (vị trí index 0)
        res_list2 = self.client.get('/api/collaboration/news/posts/')
        self.assertEqual(res_list2.json()['data'][0]['id'], post1_id)
        self.assertTrue(res_list2.json()['data'][0]['is_pinned'])
        self.assertEqual(res_list2.json()['data'][1]['id'], post2_id)
        self.assertFalse(res_list2.json()['data'][1]['is_pinned'])

        # 6. Bỏ ghim bài 1
        res_unpin = self.client.post(f'/api/collaboration/news/posts/{post1_id}/pin/')
        self.assertEqual(res_unpin.status_code, 200)
        self.assertFalse(res_unpin.json()['is_pinned'])

        # Sau khi bỏ ghim, bài 2 (mới hơn) lại đứng trước bài 1
        res_list3 = self.client.get('/api/collaboration/news/posts/')
        self.assertEqual(res_list3.json()['data'][0]['id'], post2_id)
        self.assertEqual(res_list3.json()['data'][1]['id'], post1_id)

    # ----------------------------------------------------
    # 2. KIỂM THỬ GIAO VIỆC VĂN PHÒNG (JIRA/ASANA)
    # ----------------------------------------------------
    def test_office_tasks_jira_lifecycle(self):
        """Kiểm thử giao việc, cập nhật checklist, tính % tiến độ và kéo thả trạng thái Kanban."""
        self.client.force_login(self.director_user)

        # 1. Ban Giám Đốc giao việc cho Điều độ viên
        task_data = {
            'title': 'Hoàn tất đối soát biểu cước Cát Lái - VSIP',
            'department': Department.DISPATCH,
            'priority': TaskPriority.HIGH,
            'assignee_id': self.dispatcher_user.id,
            'due_date': '2026-10-30',
            'description': 'Rà soát toàn bộ chi phí nâng hạ và vé BOT tuyến VSIP.',
            'checklists': [
                'Tổng hợp danh sách chuyến GSS',
                'Kiểm tra hóa đơn nâng hạ cont',
                'Ký duyệt biên bản đối soát'
            ]
        }
        res_create = self.client.post('/api/collaboration/tasks/', task_data, content_type='application/json')
        self.assertEqual(res_create.status_code, 201)
        task_info = res_create.json()['data']
        task_id = task_info['id']
        self.assertTrue(task_info['code'].startswith('TK.'))
        self.assertEqual(len(task_info['checklists']), 3)

        # 2. Lấy danh sách Kanban
        res_kanban = self.client.get('/api/collaboration/tasks/?view=kanban')
        self.assertEqual(res_kanban.status_code, 200)
        self.assertEqual(res_kanban.json()['counts']['todo'], 1)

        # 3. Điều độ viên nhận việc: Chuyển sang IN_PROGRESS
        self.client.force_login(self.dispatcher_user)
        res_status = self.client.post(f'/api/collaboration/tasks/{task_id}/status/', {
            'status': TaskStatus.IN_PROGRESS
        })
        self.assertEqual(res_status.status_code, 200)

        # 4. Tích hoàn thành 2 mục checklist -> tự động tính lại % tiến độ
        task_obj = OfficeTask.objects.get(id=task_id)
        c1, c2, c3 = task_obj.checklists.all()[:3]

        res_check1 = self.client.patch(
            f'/api/collaboration/tasks/{task_id}/checklists/',
            {'item_id': c1.id},
            content_type='application/json'
        )
        self.assertEqual(res_check1.status_code, 200)
        self.assertEqual(res_check1.json()['progress_percent'], 33)

        res_check2 = self.client.patch(
            f'/api/collaboration/tasks/{task_id}/checklists/',
            {'item_id': c2.id},
            content_type='application/json'
        )
        self.assertEqual(res_check2.status_code, 200)
        self.assertEqual(res_check2.json()['progress_percent'], 66)

        # 5. Bình luận trao đổi
        res_task_comment = self.client.post(f'/api/collaboration/tasks/{task_id}/comments/', {
            'content': 'Đã hoàn thành 2/3 bước kiểm tra, đang chờ bản gốc phiếu EIR.'
        })
        self.assertEqual(res_task_comment.status_code, 201)

        # 6. Hoàn tất toàn bộ -> chuyển sang DONE
        res_done = self.client.post(f'/api/collaboration/tasks/{task_id}/status/', {
            'status': TaskStatus.DONE
        })
        self.assertEqual(res_done.status_code, 200)
        self.assertEqual(res_done.json()['progress_percent'], 100)

    # ----------------------------------------------------
    # 3. KIỂM THỬ CHAT NỘI BỘ VĂN PHÒNG (TEAM CHAT)
    # ----------------------------------------------------
    def test_in_app_chat_lifecycle(self):
        """Kiểm thử phòng chat, gửi tin nhắn, polling cache và chat 1-1."""
        self.client.force_login(self.dispatcher_user)

        # 1. Lấy danh sách phòng chat (hệ thống tự tạo các kênh mặc định)
        res_rooms = self.client.get('/api/collaboration/chat/rooms/')
        self.assertEqual(res_rooms.status_code, 200)
        rooms = res_rooms.json()['data']
        self.assertTrue(len(rooms) > 0)
        all_hands_room = next(r for r in rooms if r['room_type'] == RoomType.COMPANY)  # kênh toàn công ty: ai cũng đọc được

        # 2. Gửi tin nhắn vào kênh chung
        res_send = self.client.post(f'/api/collaboration/chat/rooms/{all_hands_room["id"]}/messages/', {
            'content': 'Chào cả nhà, sáng nay cảng Cát Lái kẹt cầu B, các chuyến dời giờ qua 10h nhé!'
        })
        self.assertEqual(res_send.status_code, 201)
        msg_id = res_send.json()['data']['id']

        # 3. Kế toán viên polling tin nhắn mới qua after_id
        self.client.force_login(self.accountant_user)
        res_poll = self.client.get(f'/api/collaboration/chat/rooms/{all_hands_room["id"]}/messages/?after_id=0')
        self.assertEqual(res_poll.status_code, 200)
        self.assertEqual(len(res_poll.json()['messages']), 1)
        self.assertEqual(res_poll.json()['latest_id'], msg_id)

        # 4. Kế toán khởi tạo chat 1-1 với Điều độ viên
        res_direct = self.client.post('/api/collaboration/chat/rooms/', {
            'target_user_id': self.dispatcher_user.id
        })
        self.assertEqual(res_direct.status_code, 201)
        direct_room_id = res_direct.json()['data']['id']

        # 5. Gửi tin nhắn riêng
        res_direct_msg = self.client.post(f'/api/collaboration/chat/rooms/{direct_room_id}/messages/', {
            'content': 'Anh chuyển em mã số phiếu chi tạm ứng chuyến Cát Lái nhé.'
        })
        self.assertEqual(res_direct_msg.status_code, 201)

    # ----------------------------------------------------
    # 4. KIỂM THỬ BẢO MẬT & CÁCH LY TÀI XẾ
    # ----------------------------------------------------
    def test_driver_isolation_and_unauthenticated(self):
        """Đảm bảo tài xế và khách vãng lai không thể thâm nhập dữ liệu văn phòng nội bộ."""
        # Khách vãng lai chưa đăng nhập
        self.client.logout()
        res_unauth_news = self.client.get('/api/collaboration/news/posts/')
        self.assertEqual(res_unauth_news.status_code, 401)

        res_unauth_tasks = self.client.get('/api/collaboration/tasks/')
        self.assertEqual(res_unauth_tasks.status_code, 401)

        res_unauth_chat = self.client.get('/api/collaboration/chat/rooms/')
        self.assertEqual(res_unauth_chat.status_code, 401)

        # Danh bạ giao việc chỉ hiển thị nhân viên có tài khoản văn phòng (user__isnull=False)
        self.client.force_login(self.dispatcher_user)
        res_dir = self.client.get('/api/collaboration/tasks/directory/')
        self.assertEqual(res_dir.status_code, 200)
        office_user_ids = [u['user_id'] for u in res_dir.json()['office_users']]
        self.assertIn(self.dispatcher_user.id, office_user_ids)
        self.assertIn(self.accountant_user.id, office_user_ids)

    # ----------------------------------------------------
    # 5. KIỂM THỬ PHÂN QUYỀN ĐĂNG BẢN TIN & GIAO VIỆC CẤP TRÊN - CẤP DƯỚI
    # ----------------------------------------------------
    def test_create_news_and_task_delegation_permissions(self):
        """Kiểm tra chi tiết tính năng phân quyền: chỉ HR / Trưởng phòng / BGD được đăng tin; cấp trên mới được giao việc cấp dưới."""
        # 1. Chuyên viên thường đăng bản tin -> Bị từ chối 403 Forbidden
        self.client.force_login(self.staff_dispatcher_user)
        res_staff_news = self.client.post('/api/collaboration/news/posts/', {
            'title': 'Đề xuất đổi lịch trực bãi xe',
            'summary': 'Đề xuất đổi ca',
            'content': 'Tôi muốn xin đổi ca làm việc',
            'target_department': 'DISPATCH'
        })
        self.assertEqual(res_staff_news.status_code, 403)
        self.assertIn('Chỉ Ban Giám Đốc, Hành chính Nhân sự hoặc Trưởng các phòng ban', res_staff_news.json()['message'])

        # 2. Trưởng phòng Điều Vận đăng bản tin -> Thành công 201 Created
        self.client.force_login(self.dispatcher_user)
        res_leader_news = self.client.post('/api/collaboration/news/posts/', {
            'title': 'Cảnh báo triều cường ngập đường Huỳnh Tấn Phát',
            'summary': 'Xe ra vào Cảng Tân Thuận cần chú ý khung giờ ngập lúc 17h00.',
            'content': 'Đề nghị các bác tài chủ động đổi lộ trình sang cầu Phú Mỹ.',
            'target_department': 'DISPATCH',
            'is_urgent': True
        })
        self.assertEqual(res_leader_news.status_code, 201)
        created_post_id = res_leader_news.json()['data']['id']
        self.assertTrue(res_leader_news.json()['data']['is_urgent'])

        # 3. Hành chính Nhân sự đăng bản tin chính sách -> Thành công 201 Created
        self.client.force_login(self.hr_user)
        res_hr_news = self.client.post('/api/collaboration/news/posts/', {
            'title': 'Thông báo khám sức khỏe định kỳ cho toàn thể CBNV',
            'summary': 'Lịch khám sức khỏe tại Bệnh viện Quận 7',
            'content': 'Toàn thể nhân sự văn phòng và tài xế tham gia đúng lịch.',
            'target_department': 'ALL'
        })
        self.assertEqual(res_hr_news.status_code, 201)

        # 4. Kiểm tra phân quyền giao việc: Cấp dưới cố giao việc cho cấp trên -> Bị từ chối 403 Forbidden
        self.client.force_login(self.staff_dispatcher_user)
        # 4a. Chuyên viên cố giao việc cho Trưởng phòng của mình
        res_sub_to_sup = self.client.post('/api/collaboration/tasks/', {
            'title': 'Yêu cầu ký duyệt tờ khai',
            'department': Department.DISPATCH,
            'assignee_id': self.dispatcher_user.id
        }, content_type='application/json')
        self.assertEqual(res_sub_to_sup.status_code, 403)
        self.assertIn('không được giao việc cho cấp trên', res_sub_to_sup.json()['message'])

        # 4b. Chuyên viên thường tự tạo việc cho chính mình (Self-task) -> Thành công 201
        res_self_task = self.client.post('/api/collaboration/tasks/', {
            'title': 'Ghi chép sổ theo dõi cont lạnh tồn bãi',
            'department': Department.DISPATCH,
            'priority': TaskPriority.LOW,
            'assignee_id': self.staff_dispatcher_user.id
        }, content_type='application/json')
        self.assertEqual(res_self_task.status_code, 201)

        # 5. Trưởng phòng cố giao việc ngược lên Ban Giám Đốc -> Bị từ chối 403 Forbidden
        self.client.force_login(self.dispatcher_user)
        res_sup_to_bgd = self.client.post('/api/collaboration/tasks/', {
            'title': 'Phê duyệt hạn mức dầu Quý 4',
            'department': Department.MANAGEMENT,
            'assignee_id': self.director_user.id
        }, content_type='application/json')
        self.assertEqual(res_sup_to_bgd.status_code, 403)
        self.assertIn('Bạn không thể giao việc cho Ban Giám Đốc', res_sup_to_bgd.json()['message'])

        # 6. Trưởng phòng giao việc cho Chuyên viên cấp dưới trong phòng -> Thành công 201
        res_assign_sub = self.client.post('/api/collaboration/tasks/', {
            'title': 'Kiểm tra lệnh giao hàng điện tử eDO hãng tàu Maersk',
            'department': Department.DISPATCH,
            'priority': TaskPriority.HIGH,
            'assignee_id': self.staff_dispatcher_user.id,
            'due_date': '2026-10-31',
            'description': 'Lấy mã eDO và gửi lệnh cho tài xế Bụi 94.',
            'checklists': ['Tải file eDO PDF', 'Đối chiếu số container', 'Gửi Zalo cho tài xế']
        }, content_type='application/json')
        self.assertEqual(res_assign_sub.status_code, 201)
        task_data = res_assign_sub.json()['data']
        self.assertEqual(task_data['reporter_info']['id'], self.dispatcher_user.id)
        self.assertEqual(task_data['assignee_info']['id'], self.staff_dispatcher_user.id)

        # 7. Trưởng phòng Điều Vận gửi yêu cầu phối hợp ngang hàng cho Kế toán trưởng -> Thành công 201
        res_cross_dept = self.client.post('/api/collaboration/tasks/', {
            'title': 'Chi hộ phí nâng hạ cont bãi rỗng Phú Hữu',
            'department': Department.ACCOUNTING,
            'priority': TaskPriority.HIGH,
            'assignee_id': self.accountant_user.id,
            'due_date': '2026-10-28',
            'description': 'Lái xe Bụi 94 cần chi hộ 650.000đ tiền nâng cont rỗng.'
        }, content_type='application/json')
        self.assertEqual(res_cross_dept.status_code, 201)

        # 8. Ban Giám Đốc giao việc toàn quyền cho bất kỳ ai -> Thành công 201
        self.client.force_login(self.director_user)
        res_bgd_assign = self.client.post('/api/collaboration/tasks/', {
            'title': 'Chỉ thị chuẩn bị hồ sơ thầu logistics Vinamilk',
            'department': Department.DISPATCH,
            'priority': TaskPriority.URGENT,
            'assignee_id': self.dispatcher_user.id
        }, content_type='application/json')
        self.assertEqual(res_bgd_assign.status_code, 201)

    # ----------------------------------------------------
    # 6. KIỂM THỬ CHUÔNG THÔNG BÁO TỰ ĐỘNG (BELL NOTIFICATIONS)
    # ----------------------------------------------------
    def test_bell_notifications_lifecycle(self):
        """Kiểm thử tính năng chuông thông báo cá nhân: tự động phát sinh khi được giao việc, đổi tiến độ, và đăng bản tin mới."""
        # 1. Ban Giám Đốc giao việc cho Chuyên viên điều độ
        self.client.force_login(self.director_user)
        res_task = self.client.post('/api/collaboration/tasks/', {
            'title': 'Kiểm tra container lạnh quá hạn bãi Cát Lái',
            'department': Department.DISPATCH,
            'priority': TaskPriority.HIGH,
            'assignee_id': self.staff_dispatcher_user.id,
            'due_date': '2026-11-05'
        }, content_type='application/json')
        self.assertEqual(res_task.status_code, 201)
        task_id = res_task.json()['data']['id']

        # 2. Kiểm tra chuông của Chuyên viên điều độ nhận được thông báo TASK_ASSIGNED
        self.client.force_login(self.staff_dispatcher_user)
        res_notif = self.client.get('/api/collaboration/notifications/')
        self.assertEqual(res_notif.status_code, 200)
        self.assertEqual(res_notif.json()['total_unread'], 1)
        notif_item = res_notif.json()['data'][0]
        self.assertEqual(notif_item['notification_type'], NotificationType.TASK_ASSIGNED)
        self.assertIn('Bạn được giao công việc mới', notif_item['title'])
        notif_id = notif_item['id']

        # 3. Đánh dấu đã đọc 1 thông báo
        res_mark = self.client.post(f'/api/collaboration/notifications/{notif_id}/mark-read/')
        self.assertEqual(res_mark.status_code, 200)
        self.assertEqual(res_mark.json()['total_unread'], 0)

        # 4. Chuyên viên điều độ đổi trạng thái sang DONE -> Chuông của Ban Giám Đốc nhận được TASK_STATUS_CHANGED
        res_status = self.client.post(f'/api/collaboration/tasks/{task_id}/status/', {
            'status': TaskStatus.DONE
        })
        self.assertEqual(res_status.status_code, 200)

        self.client.force_login(self.director_user)
        res_bgd_notif = self.client.get('/api/collaboration/notifications/')
        self.assertEqual(res_bgd_notif.status_code, 200)
        self.assertTrue(res_bgd_notif.json()['total_unread'] >= 1)
        bgd_item = res_bgd_notif.json()['data'][0]
        self.assertEqual(bgd_item['notification_type'], NotificationType.TASK_STATUS_CHANGED)
        self.assertIn('Cập nhật tiến độ', bgd_item['title'])

        # 5. Ban Giám Đốc đăng Bản tin khẩn cấp -> Chuông của các nhân sự nhận thông báo NEWS_URGENT
        res_post = self.client.post('/api/collaboration/news/posts/', {
            'title': 'Cảnh báo bão đổ bộ khu vực Cái Mép - Thị Vải',
            'summary': 'Tạm dừng hạ bãi cont rỗng từ 18h00',
            'content': 'Toàn thể đội xe và bãi chủ động phương án chằng buộc container.',
            'target_department': 'ALL',
            'is_urgent': True
        })
        self.assertEqual(res_post.status_code, 201)

        # Kiểm tra chuông của Kế toán viên có thông báo Bản tin mới
        self.client.force_login(self.accountant_user)
        res_kt_notif = self.client.get('/api/collaboration/notifications/')
        self.assertEqual(res_kt_notif.status_code, 200)
        news_notif = [n for n in res_kt_notif.json()['data'] if n['notification_type'] == NotificationType.NEWS_URGENT]
        self.assertTrue(len(news_notif) >= 1)

        # 6. Kiểm tra tính năng Đánh dấu đã đọc tất cả
        res_mark_all = self.client.post('/api/collaboration/notifications/mark-all-read/')
        self.assertEqual(res_mark_all.status_code, 200)
        self.assertEqual(res_mark_all.json()['total_unread'], 0)

    def test_task_extension_request_and_approval_flow(self):
        """Kiểm thử luồng Đề xuất gia hạn & Phê duyệt gia hạn hạn chót công việc (Chuẩn ERP)."""
        from datetime import date, timedelta
        from apps.collaboration.models import TaskExtensionStatus

        # 1. Ban Giám Đốc giao việc cho Chuyên viên Điều Độ (hạn ngày mai)
        self.client.force_login(self.director_user)
        initial_due = date.today() + timedelta(days=1)
        res_create = self.client.post('/api/collaboration/tasks/', {
            'title': 'Kiểm tra hạ bãi cont rỗng ICD Sóng Thần',
            'department': Department.DISPATCH,
            'assignee_id': self.staff_dispatcher_user.id,
            'priority': TaskPriority.HIGH,
            'due_date': initial_due.strftime('%Y-%m-%d'),
            'description': 'Hoàn thành bàn giao trước 17h00'
        })
        self.assertEqual(res_create.status_code, 201)
        task_id = res_create.json()['data']['id']

        # 2. Chuyên viên Điều Độ đăng nhập và gửi đề xuất gia hạn thêm 4 ngày
        self.client.force_login(self.staff_dispatcher_user)
        requested_due = date.today() + timedelta(days=5)
        res_req = self.client.post(f'/api/collaboration/tasks/{task_id}/extension/', {
            'action': 'request',
            'requested_deadline': requested_due.strftime('%Y-%m-%d'),
            'reason': 'Chờ hãng tàu cấp seal và cập nhật booking note mới.'
        })
        self.assertEqual(res_req.status_code, 200)
        data_req = res_req.json()['data']
        self.assertEqual(data_req['extension_status'], TaskExtensionStatus.PENDING)
        self.assertIn(data_req['requested_deadline'], [requested_due.strftime('%d/%m/%Y'), requested_due.strftime('%Y-%m-%d')])
        self.assertEqual(data_req['extension_reason'], 'Chờ hãng tàu cấp seal và cập nhật booking note mới.')

        # Kiểm tra chuông người giao việc (Giám đốc) nhận thông báo
        self.client.force_login(self.director_user)
        res_dir_notif = self.client.get('/api/collaboration/notifications/')
        self.assertEqual(res_dir_notif.status_code, 200)
        self.assertTrue(any('Đề xuất gia hạn' in n['title'] for n in res_dir_notif.json()['data']))

        # 3. Người giao việc (Giám đốc) duyệt gia hạn
        res_approve = self.client.post(f'/api/collaboration/tasks/{task_id}/extension/', {
            'action': 'approve',
            'note': 'Đồng ý dời hạn theo đề xuất của điều độ.'
        })
        self.assertEqual(res_approve.status_code, 200)
        data_approved = res_approve.json()['data']
        self.assertEqual(data_approved['extension_status'], TaskExtensionStatus.APPROVED)
        self.assertIn(data_approved['due_date'], [requested_due.strftime('%d/%m/%Y'), requested_due.strftime('%Y-%m-%d')])

        # Kiểm tra chuông người phụ trách nhận thông báo duyệt gia hạn
        self.client.force_login(self.staff_dispatcher_user)
        res_staff_notif = self.client.get('/api/collaboration/notifications/')
        self.assertEqual(res_staff_notif.status_code, 200)
        self.assertTrue(any('Gia hạn đã được duyệt' in n['title'] for n in res_staff_notif.json()['data']))

        # 4. Kiểm tra luồng từ chối gia hạn trên một task mới
        self.client.force_login(self.director_user)
        res_create_2 = self.client.post('/api/collaboration/tasks/', {
            'title': 'Quyết toán tạm ứng đội xe Vũng Tàu',
            'department': Department.DISPATCH,
            'assignee_id': self.staff_dispatcher_user.id,
            'priority': TaskPriority.MEDIUM,
            'due_date': initial_due.strftime('%Y-%m-%d')
        })
        task2_id = res_create_2.json()['data']['id']

        # Chuyên viên gửi đề xuất gia hạn
        self.client.force_login(self.staff_dispatcher_user)
        self.client.post(f'/api/collaboration/tasks/{task2_id}/extension/', {
            'action': 'request',
            'requested_deadline': requested_due.strftime('%Y-%m-%d'),
            'reason': 'Chưa thu đủ hóa đơn xăng dầu.'
        })

        # Giám đốc từ chối gia hạn
        self.client.force_login(self.director_user)
        res_reject = self.client.post(f'/api/collaboration/tasks/{task2_id}/extension/', {
            'action': 'reject',
            'note': 'Cần chốt số liệu đúng hạn để kịp báo cáo thuế.'
        })
        self.assertEqual(res_reject.status_code, 200)
        data_rejected = res_reject.json()['data']
        self.assertEqual(data_rejected['extension_status'], TaskExtensionStatus.REJECTED)
        self.assertIn(data_rejected['due_date'], [initial_due.strftime('%d/%m/%Y'), initial_due.strftime('%Y-%m-%d')]) # Hạn cũ được bảo toàn!

        # 5. Kiểm tra bảo mật: Người khác (không phải người phụ trách) cố tình yêu cầu gia hạn -> 403 Forbidden
        self.client.force_login(self.accountant_user)
        res_unauth = self.client.post(f'/api/collaboration/tasks/{task2_id}/extension/', {
            'action': 'request',
            'requested_deadline': requested_due.strftime('%Y-%m-%d'),
            'reason': 'Cố tình yêu cầu gia hạn không đúng quyền.'
        })
        self.assertEqual(res_unauth.status_code, 403)

        # 6. Kiểm tra quy tắc: Không đồng ý gia hạn bắt buộc phải ghi lý do -> nếu để trống thì trả về 400 Bad Request
        self.client.force_login(self.staff_dispatcher_user)
        self.client.post(f'/api/collaboration/tasks/{task2_id}/extension/', {
            'action': 'request',
            'requested_deadline': requested_due.strftime('%Y-%m-%d'),
            'reason': 'Xin gia hạn lần 2 do đối tác bổ sung hồ sơ.'
        })
        self.client.force_login(self.director_user)
        res_no_reason = self.client.post(f'/api/collaboration/tasks/{task2_id}/extension/', {
            'action': 'reject',
            'note': '   '
        })
        self.assertEqual(res_no_reason.status_code, 400)
        self.assertIn('Vui lòng nhập lý do không đồng ý gia hạn', res_no_reason.json()['message'])
    def test_news_detail_page_security_and_rendering(self):
        """Kiểm thử bảo mật URL và hiển thị trang chi tiết bản tin (/news/<id>/) không lỗi CompanyProfile."""
        from apps.collaboration.models import CompanyPost

        # 1. Tạo bài viết công khai toàn công ty
        post_public = CompanyPost.objects.create(
            title="Quy chế thưởng quý IV",
            content="Nội dung thưởng cho toàn bộ cán bộ công nhân viên.",
            author=self.director_user,
            target_department='ALL',
            is_published=True
        )

        # 2. Truy cập URL ID số nguyên cũ (/news/<id>/) khi chưa đăng nhập -> Vẫn Redirect 301 sang HashID chuẩn bảo mật (/news/<hashid>/)
        self.client.logout()
        res_anon_old = self.client.get(f'/news/{post_public.id}/')
        self.assertEqual(res_anon_old.status_code, 301)
        self.assertEqual(res_anon_old.url, f'/news/{post_public.hashid}/')

        # 2b. Truy cập HashID khi chưa đăng nhập -> Chuyển hướng 302 về trang đăng nhập kèm next mang HashID
        res_anon_hash = self.client.get(f'/news/{post_public.hashid}/')
        self.assertEqual(res_anon_hash.status_code, 302)
        self.assertIn(f'/login/?next=/news/{post_public.hashid}/', res_anon_hash.url)

        # 3. Truy cập URL ID số nguyên cũ khi đã đăng nhập -> Redirect 301 sang HashID chuẩn bảo mật
        self.client.force_login(self.accountant_user)
        res_old_url = self.client.get(f'/news/{post_public.id}/')
        self.assertEqual(res_old_url.status_code, 301)
        self.assertEqual(res_old_url.url, f'/news/{post_public.hashid}/')

        # 3b. Truy cập trực tiếp qua HashID (/news/<hashid>/) -> HTTP 200 OK không lỗi NameError
        res_hashid = self.client.get(f'/news/{post_public.hashid}/')
        self.assertEqual(res_hashid.status_code, 200)
        self.assertContains(res_hashid, "Quy chế thưởng quý IV")

        # 3c. Truy cập HashID không tồn tại hoặc sai lệch -> HTTP 404 Not Found
        res_invalid_hash = self.client.get('/news/invalidhash999/')
        self.assertEqual(res_invalid_hash.status_code, 404)

        # 4. Kiểm tra bảo mật Trung tâm trợ giúp (/helps) -> Yêu cầu đăng nhập
        self.client.logout()
        res_help_anon = self.client.get('/helps/')
        self.assertEqual(res_help_anon.status_code, 302)
        self.assertIn('/login/', res_help_anon.url)

        # 5. Tạo bài viết giới hạn riêng cho phòng Điều Độ
        post_dispatch = CompanyPost.objects.create(
            title="Kế hoạch tăng ca phòng Điều Độ",
            content="Chi tiết phân công ca trực ban đêm.",
            author=self.dispatcher_user,
            target_department=Department.DISPATCH,
            is_published=True
        )

        # Kế toán viên truy cập bài viết của Điều độ -> 403 Forbidden
        self.client.force_login(self.accountant_user)
        res_forbidden = self.client.get(f'/news/{post_dispatch.hashid}/')
        self.assertEqual(res_forbidden.status_code, 403)
        self.assertContains(res_forbidden, "chỉ dành riêng cho phòng ban", status_code=403)

        # Nhân viên Điều độ truy cập -> 200 OK
        self.client.force_login(self.staff_dispatcher_user)
        res_allowed = self.client.get(f'/news/{post_dispatch.hashid}/')
        self.assertEqual(res_allowed.status_code, 200)

        # Ban Giám Đốc truy cập -> 200 OK (Quản lý cấp cao xem được mọi phòng ban)
        self.client.force_login(self.director_user)
        res_dir_allowed = self.client.get(f'/news/{post_dispatch.hashid}/')
        self.assertEqual(res_dir_allowed.status_code, 200)

        # 6. Bản tin chưa xuất bản -> Nhân viên thường nhận 404, tác giả nhận 200
        post_draft = CompanyPost.objects.create(
            title="Dự thảo chính sách mới",
            content="Chưa hoàn thiện nội dung.",
            author=self.director_user,
            target_department='ALL',
            is_published=False
        )
        self.client.force_login(self.accountant_user)
        res_draft_user = self.client.get(f'/news/{post_draft.hashid}/')
        self.assertEqual(res_draft_user.status_code, 404)

        self.client.force_login(self.director_user)
        res_draft_author = self.client.get(f'/news/{post_draft.hashid}/')
        self.assertEqual(res_draft_author.status_code, 200)

    def test_api_permissions_security(self):
        """Kiểm thử bảo mật phân quyền API: Xóa bài viết, Sửa/Xóa công việc trái thẩm quyền."""
        from apps.collaboration.models import CompanyPost, OfficeTask

        post = CompanyPost.objects.create(
            title="Thông báo quan trọng BGD",
            content="Nội dung BGD đăng.",
            author=self.director_user,
            target_department='ALL',
            is_published=True
        )

        # Kế toán viên không thể xóa bài của Giám đốc qua API -> 403 Forbidden
        self.client.force_login(self.accountant_user)
        res_del_post = self.client.delete(f'/api/collaboration/news/posts/{post.id}/')
        self.assertEqual(res_del_post.status_code, 403)
        self.assertFalse(CompanyPost.objects.get(id=post.id).is_deleted)

        # Giám đốc giao việc cho Điều độ
        task = OfficeTask.objects.create(
            code="TSK-202610-099",
            title="Nhiệm vụ tuyệt mật",
            reporter=self.director_user,
            assignee=self.staff_dispatcher_user,
            department=Department.DISPATCH
        )

        # Kế toán viên (không liên quan) không thể sửa công việc -> 403
        import json
        res_edit_task = self.client.put(
            f'/api/collaboration/tasks/{task.id}/',
            data=json.dumps({'title': 'Đã bị kẻ xấu sửa đổi'}),
            content_type='application/json'
        )
        self.assertEqual(res_edit_task.status_code, 403)

        # Kế toán viên không thể xóa công việc -> 403
        res_del_task = self.client.delete(f'/api/collaboration/tasks/{task.id}/')
        self.assertEqual(res_del_task.status_code, 403)
        self.assertFalse(OfficeTask.objects.get(id=task.id).is_deleted)

        # Người giao việc (Giám đốc) có thể xóa công việc -> 200 OK
        self.client.force_login(self.director_user)
        res_del_by_reporter = self.client.delete(f'/api/collaboration/tasks/{task.id}/')
        self.assertEqual(res_del_by_reporter.status_code, 200)
        self.assertTrue(OfficeTask.all_objects.get(id=task.id).is_deleted)


    def test_news_list_executive_department_visibility_and_filter(self):
        """Kiểm thử Ban Giám Đốc xem được toàn bộ 4 bản tin của các phòng ban khác nhau, và nhân viên thường lọc theo đúng phòng ban."""
        from apps.collaboration.models import CompanyPost

        CompanyPost.objects.all().delete()

        # Tạo 4 bản tin cho 4 phòng ban khác nhau:
        p_all = CompanyPost.objects.create(
            title="Quyết định toàn công ty",
            content="Nội dung toàn cty",
            author=self.director_user,
            target_department='ALL',
            is_published=True
        )
        p_acc = CompanyPost.objects.create(
            title="Quy định tạm ứng kế toán",
            content="Nội dung kế toán",
            author=self.director_user,
            target_department=Department.ACCOUNTING,
            is_published=True
        )
        p_fleet = CompanyPost.objects.create(
            title="Kiểm tra kỹ thuật đầu kéo",
            content="Nội dung đội xe",
            author=self.director_user,
            target_department=Department.FLEET,
            is_published=True
        )
        p_disp = CompanyPost.objects.create(
            title="Lịch trực điều vận",
            content="Nội dung điều vận",
            author=self.director_user,
            target_department=Department.DISPATCH,
            is_published=True
        )

        # 1. Ban Giám Đốc truy cập -> PHẢI THẤY ĐỦ CẢ 4 BẢN TIN
        self.client.force_login(self.director_user)
        res_dir = self.client.get('/api/collaboration/news/posts/')
        self.assertEqual(res_dir.status_code, 200)
        dir_data = res_dir.json()['data']
        self.assertEqual(len(dir_data), 4)
        dir_titles = [x['title'] for x in dir_data]
        self.assertIn("Quyết định toàn công ty", dir_titles)
        self.assertIn("Quy định tạm ứng kế toán", dir_titles)
        self.assertIn("Kiểm tra kỹ thuật đầu kéo", dir_titles)
        self.assertIn("Lịch trực điều vận", dir_titles)

        # 2. Ban Giám Đốc lọc theo phòng ban Kế toán
        res_filter_acc = self.client.get(f'/api/collaboration/news/posts/?department={Department.ACCOUNTING}')
        self.assertEqual(res_filter_acc.status_code, 200)
        acc_data = res_filter_acc.json()['data']
        self.assertEqual(len(acc_data), 1)
        self.assertEqual(acc_data[0]['title'], "Quy định tạm ứng kế toán")

        # 3. Nhân viên Điều vận (không phải quản lý cấp cao) truy cập
        self.client.force_login(self.staff_dispatcher_user)
        res_disp = self.client.get('/api/collaboration/news/posts/')
        self.assertEqual(res_disp.status_code, 200)
        disp_data = res_disp.json()['data']
        disp_titles = [x['title'] for x in disp_data]
        self.assertIn("Quyết định toàn công ty", disp_titles)
        self.assertIn("Lịch trực điều vận", disp_titles)
        self.assertNotIn("Quy định tạm ứng kế toán", disp_titles)
        self.assertNotIn("Kiểm tra kỹ thuật đầu kéo", disp_titles)

    def test_news_update_permissions_and_media_pdf_headers(self):
        """Kiểm thử phân quyền chỉnh sửa bản tin cho người ban hành và cấu hình SAMEORIGIN cho PDF."""
        from apps.collaboration.models import CompanyPost, PostAttachment

        # 1. Dispatcher tạo bài viết
        post = CompanyPost.objects.create(
            title="Thông báo lịch điều xe đêm",
            content="Nội dung lịch trực đêm cần phối hợp.",
            author=self.dispatcher_user,
            target_department=Department.DISPATCH,
            is_published=True
        )

        # 2. Người khác (Kế toán viên) cố tình sửa bài viết -> 403 Forbidden
        self.client.force_login(self.accountant_user)
        res_fail = self.client.patch(f'/api/collaboration/news/posts/{post.id}/', {
            'title': 'Tiêu đề bị sửa trái phép'
        }, content_type='application/json')
        self.assertEqual(res_fail.status_code, 403)
        self.assertIn("Bạn không có quyền chỉnh sửa", res_fail.json()['message'])

        # 3. Chính tác giả (Dispatcher) sửa bài viết của mình -> 200 OK
        self.client.force_login(self.dispatcher_user)
        res_ok = self.client.patch(f'/api/collaboration/news/posts/{post.id}/', {
            'title': 'Thông báo lịch điều xe đêm [ĐÃ HIỆU CHỈNH]',
            'summary': 'Tóm tắt điều chỉnh mới',
            'is_pinned': 'true'
        }, content_type='application/json')
        self.assertEqual(res_ok.status_code, 200)
        self.assertTrue(res_ok.json()['success'])
        
        post.refresh_from_db()
        self.assertEqual(post.title, 'Thông báo lịch điều xe đêm [ĐÃ HIỆU CHỈNH]')
        self.assertEqual(post.summary, 'Tóm tắt điều chỉnh mới')
        self.assertTrue(post.is_pinned)

        # 4. Ban Giám Đốc có quyền sửa bài viết của nhân viên -> 200 OK
        self.client.force_login(self.director_user)
        res_bgd = self.client.patch(f'/api/collaboration/news/posts/{post.hashid}/', {
            'title': 'Thông báo lịch điều xe đêm [BGD PHÊ DUYỆT]'
        }, content_type='application/json')
        self.assertEqual(res_bgd.status_code, 200)
        post.refresh_from_db()
        self.assertEqual(post.title, 'Thông báo lịch điều xe đêm [BGD PHÊ DUYỆT]')

        # 5. Kiểm tra safe_media_serve trả về header X-Frame-Options: SAMEORIGIN
        import os, tempfile
        from django.test import override_settings
        with tempfile.TemporaryDirectory() as media_dir:
            os.makedirs(os.path.join(media_dir, 'company_news/attachments/2026/10'))
            with open(os.path.join(media_dir, 'company_news/attachments/2026/10/sample_doc_1.pdf'), 'wb') as fh:
                fh.write(b'%PDF-1.4 test')
            with override_settings(MEDIA_ROOT=media_dir):
                res_media = self.client.get('/media/company_news/attachments/2026/10/sample_doc_1.pdf')
                self.assertEqual(res_media.status_code, 200)
                self.assertEqual(res_media.headers.get('X-Frame-Options'), 'SAMEORIGIN')
                self.assertIn('inline', res_media.headers.get('Content-Disposition', ''))
                for closer in getattr(res_media, '_resource_closers', []):
                    closer()


class TaskChatRoomAndMentionTests(CollaborationTestSuite):
    """Nhóm chat của công việc tạo chủ động (không tự sinh), kiểm quyền gửi tin và thông báo nhắc tên (@)."""

    def _create_task(self, **extra):
        payload = {
            'title': 'Đối chiếu cược container', 'department': Department.DISPATCH,
            'assignee_id': self.staff_dispatcher_user.id,
            'followers_ids': [self.accountant_user.id],
        }
        payload.update(extra)
        res = self.client.post('/api/collaboration/tasks/', payload, content_type='application/json')
        self.assertEqual(res.status_code, 201, res.content)
        return OfficeTask.objects.get(id=res.json()['data']['id'])

    def _task_with_room(self, **extra):
        """Tạo công việc rồi chủ động tạo nhóm chat (người đang đăng nhập là chủ nhóm)."""
        task = self._create_task(**extra)
        res = self.client.post(f'/api/collaboration/tasks/{task.id}/chat-room/', {}, content_type='application/json')
        self.assertEqual(res.status_code, 201, res.content)
        task.refresh_from_db()
        return task

    def test_create_task_does_not_auto_create_room(self):
        self.client.force_login(self.dispatcher_user)
        task = self._create_task()
        self.assertIsNone(task.chat_room_id)
        self.assertFalse(ChatRoom.objects.filter(room_type=RoomType.GROUP).exists())

    def test_create_room_from_task_defaults_members_and_name(self):
        self.client.force_login(self.dispatcher_user)
        task = self._task_with_room()
        self.assertEqual(task.chat_room.room_type, RoomType.GROUP)
        self.assertEqual(task.chat_room.created_by_id, self.dispatcher_user.id)
        self.assertTrue(task.chat_room.name.startswith(task.code))
        member_ids = set(ChatParticipant.objects.filter(room=task.chat_room).values_list('user_id', flat=True))
        self.assertEqual(member_ids, {self.dispatcher_user.id, self.staff_dispatcher_user.id, self.accountant_user.id})
        # Chi tiết công việc báo có nhóm để UI hiện "Mở nhóm"
        detail = self.client.get(f'/api/collaboration/tasks/{task.id}/').json()['data']
        self.assertEqual(detail['chat_room_info']['id'], task.chat_room_id)

    def test_create_room_from_task_with_extra_members_and_custom_name(self):
        self.client.force_login(self.dispatcher_user)
        task = self._create_task()
        res = self.client.post(
            f'/api/collaboration/tasks/{task.id}/chat-room/',
            {'name': 'Nhóm đối chiếu', 'member_ids': [self.hr_user.id]}, content_type='application/json')
        self.assertEqual(res.status_code, 201, res.content)
        task.refresh_from_db()
        self.assertEqual(task.chat_room.name, 'Nhóm đối chiếu')
        member_ids = set(ChatParticipant.objects.filter(room=task.chat_room).values_list('user_id', flat=True))
        self.assertIn(self.hr_user.id, member_ids)

    def test_create_room_from_task_twice_returns_existing(self):
        self.client.force_login(self.dispatcher_user)
        task = self._task_with_room()
        room_id = task.chat_room_id
        res = self.client.post(f'/api/collaboration/tasks/{task.id}/chat-room/', {}, content_type='application/json')
        self.assertEqual(res.status_code, 200)
        self.assertFalse(res.json()['created'])
        self.assertEqual(res.json()['data']['id'], room_id)
        self.assertEqual(ChatRoom.objects.filter(room_type=RoomType.GROUP).count(), 1)

    def test_assignee_can_create_room_but_outsider_gets_403(self):
        self.client.force_login(self.dispatcher_user)
        task = self._create_task()
        self.client.force_login(self.hr_user)
        res = self.client.post(f'/api/collaboration/tasks/{task.id}/chat-room/', {}, content_type='application/json')
        self.assertEqual(res.status_code, 403)
        task.refresh_from_db()
        self.assertIsNone(task.chat_room_id)
        self.client.force_login(self.staff_dispatcher_user)
        res = self.client.post(f'/api/collaboration/tasks/{task.id}/chat-room/', {}, content_type='application/json')
        self.assertEqual(res.status_code, 201, res.content)

    def test_reassign_syncs_participants(self):
        self.client.force_login(self.dispatcher_user)
        task = self._task_with_room()
        res = self.client.put(
            f'/api/collaboration/tasks/{task.id}/', {'assignee_id': self.hr_user.id}, content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content)
        member_ids = set(ChatParticipant.objects.filter(room=task.chat_room).values_list('user_id', flat=True))
        self.assertIn(self.hr_user.id, member_ids)
        self.assertNotIn(self.staff_dispatcher_user.id, member_ids)

    def test_reassign_without_room_does_not_create_one(self):
        self.client.force_login(self.dispatcher_user)
        task = self._create_task()
        res = self.client.put(
            f'/api/collaboration/tasks/{task.id}/', {'assignee_id': self.hr_user.id}, content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content)
        task.refresh_from_db()
        self.assertIsNone(task.chat_room_id)
        self.assertFalse(ChatRoom.objects.filter(room_type=RoomType.GROUP).exists())

    def test_reassign_keeps_manually_added_members(self):
        self.client.force_login(self.dispatcher_user)
        task = self._create_task()
        self.client.post(
            f'/api/collaboration/tasks/{task.id}/chat-room/', {'member_ids': [self.director_user.id]},
            content_type='application/json')
        task.refresh_from_db()
        self.client.put(
            f'/api/collaboration/tasks/{task.id}/', {'assignee_id': self.hr_user.id}, content_type='application/json')
        member_ids = set(ChatParticipant.objects.filter(room=task.chat_room).values_list('user_id', flat=True))
        self.assertIn(self.director_user.id, member_ids)

    def test_non_member_cannot_post_to_group_room(self):
        self.client.force_login(self.dispatcher_user)
        task = self._task_with_room()
        self.client.force_login(self.hr_user)
        res = self.client.post(f'/api/collaboration/chat/rooms/{task.chat_room_id}/messages/', {'content': 'xin chào'})
        self.assertEqual(res.status_code, 403)
        self.assertFalse(ChatMessage.objects.filter(room=task.chat_room).exists())

    def test_non_member_cannot_read_group_messages(self):
        self.client.force_login(self.dispatcher_user)
        task = self._task_with_room()
        url = f'/api/collaboration/chat/rooms/{task.chat_room_id}/messages/'
        self.client.post(url, {'content': 'nội bộ'})
        self.client.force_login(self.hr_user)
        self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.post(f'/api/collaboration/chat/rooms/{task.chat_room_id}/mark-read/').status_code, 403)
        # Người ngoài không được tự thành thành viên qua GET/mark-read
        self.assertFalse(ChatParticipant.objects.filter(room=task.chat_room, user=self.hr_user).exists())
        self.client.force_login(self.staff_dispatcher_user)
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(res.json()['messages']), 1)

    def test_member_posts_and_mention_notifies_tagged_user_only(self):
        self.client.force_login(self.dispatcher_user)
        task = self._task_with_room()
        res = self.client.post(
            f'/api/collaboration/chat/rooms/{task.chat_room_id}/messages/',
            {'content': 'Nhờ @Phạm Điều Độ Viên kiểm tra giúp, @hr_test không thuộc nhóm', 'related_task_id': task.id})
        self.assertEqual(res.status_code, 201, res.content)
        notes = Notification.objects.filter(notification_type=NotificationType.CHAT_MENTION)
        self.assertEqual([n.recipient_id for n in notes], [self.staff_dispatcher_user.id])
        self.assertEqual(notes[0].target_id, task.chat_room_id)

    def test_mention_self_and_unknown_name_do_not_notify(self):
        self.client.force_login(self.dispatcher_user)
        task = self._task_with_room()
        res = self.client.post(
            f'/api/collaboration/chat/rooms/{task.chat_room_id}/messages/',
            {'content': '@Nguyễn Điều Độ nhắc mình, @Không Ai Cả'})
        self.assertEqual(res.status_code, 201)
        self.assertFalse(Notification.objects.filter(notification_type=NotificationType.CHAT_MENTION).exists())

    def test_related_task_must_exist(self):
        self.client.force_login(self.dispatcher_user)
        task = self._task_with_room()
        url = f'/api/collaboration/chat/rooms/{task.chat_room_id}/messages/'
        self.assertEqual(self.client.post(url, {'content': 'x', 'related_task_id': 999999}).status_code, 400)
        self.assertEqual(self.client.post(url, {'content': 'x', 'related_task_id': 'abc'}).status_code, 400)
        task.delete()
        self.assertEqual(self.client.post(url, {'content': 'x', 'related_task_id': task.id}).status_code, 400)

    def test_company_room_open_to_everyone(self):
        room = ChatRoom.objects.create(name='Chung', room_type=RoomType.COMPANY)
        self.client.force_login(self.hr_user)
        res = self.client.post(f'/api/collaboration/chat/rooms/{room.id}/messages/', {'content': 'chào cả nhà'})
        self.assertEqual(res.status_code, 201)
        self.assertEqual(self.client.get(f'/api/collaboration/chat/rooms/{room.id}/messages/').status_code, 200)


class ChatGroupLifecycleTests(CollaborationTestSuite):
    """Nhóm chat chủ động: tạo, thành viên, rời, giải tán (xóa mềm, gỡ liên kết công việc)."""

    ROOMS = '/api/collaboration/chat/rooms/'

    def _create_group(self, name='Nhóm kiểm hàng', members=None):
        members = [self.staff_dispatcher_user.id, self.accountant_user.id] if members is None else members
        res = self.client.post(self.ROOMS, {'name': name, 'member_ids': members}, content_type='application/json')
        self.assertEqual(res.status_code, 201, res.content)
        return ChatRoom.all_objects.get(id=res.json()['data']['id'])

    def test_create_group_owner_and_members(self):
        self.client.force_login(self.dispatcher_user)
        room = self._create_group()
        self.assertEqual(room.room_type, RoomType.GROUP)
        self.assertEqual(room.created_by_id, self.dispatcher_user.id)
        owner_part = ChatParticipant.objects.get(room=room, user=self.dispatcher_user)
        self.assertTrue(owner_part.is_admin)
        self.assertEqual(
            set(ChatParticipant.objects.filter(room=room).values_list('user_id', flat=True)),
            {self.dispatcher_user.id, self.staff_dispatcher_user.id, self.accountant_user.id})
        listed = self.client.get(self.ROOMS).json()['data']
        mine = [r for r in listed if r['id'] == room.id][0]
        self.assertTrue(mine['can_manage'])
        self.client.force_login(self.staff_dispatcher_user)
        theirs = [r for r in self.client.get(self.ROOMS).json()['data'] if r['id'] == room.id][0]
        self.assertFalse(theirs['can_manage'])

    def test_create_group_validation(self):
        self.client.force_login(self.dispatcher_user)
        def post(payload):
            return self.client.post(self.ROOMS, payload, content_type='application/json')

        self.assertEqual(post({'name': '', 'member_ids': [self.hr_user.id]}).status_code, 400)
        self.assertEqual(post({'name': 'X', 'member_ids': []}).status_code, 400)
        self.assertEqual(post({'name': 'X', 'member_ids': [self.dispatcher_user.id]}).status_code, 400)
        self.assertEqual(post({'name': 'X', 'member_ids': ['abc']}).status_code, 400)
        self.assertEqual(post({'name': 'X', 'member_ids': [999999]}).status_code, 400)
        self.assertFalse(ChatRoom.objects.filter(room_type=RoomType.GROUP).exists())

    def test_owner_adds_and_removes_members(self):
        self.client.force_login(self.dispatcher_user)
        room = self._create_group(members=[self.staff_dispatcher_user.id])
        url = f'{self.ROOMS}{room.id}/members/'
        res = self.client.post(url, {'user_ids': [self.hr_user.id]}, content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertTrue(ChatParticipant.objects.filter(room=room, user=self.hr_user).exists())
        res = self.client.delete(f'{url}?user_id={self.hr_user.id}')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertFalse(ChatParticipant.objects.filter(room=room, user=self.hr_user).exists())
        # Không bớt được chủ nhóm
        self.assertEqual(self.client.delete(f'{url}?user_id={self.dispatcher_user.id}').status_code, 400)

    def test_regular_member_cannot_manage_members(self):
        self.client.force_login(self.dispatcher_user)
        room = self._create_group()
        url = f'{self.ROOMS}{room.id}/members/'
        self.client.force_login(self.staff_dispatcher_user)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(self.client.post(url, {'user_ids': [self.hr_user.id]}, content_type='application/json').status_code, 403)
        self.assertEqual(self.client.delete(f'{url}?user_id={self.accountant_user.id}').status_code, 403)
        self.assertEqual(self.client.delete(f'{self.ROOMS}{room.id}/').status_code, 403)
        # Người ngoài nhóm không xem được danh sách thành viên
        self.client.force_login(self.hr_user)
        self.assertEqual(self.client.get(url).status_code, 403)

    def test_member_leaves_group_and_owner_cannot_leave(self):
        self.client.force_login(self.dispatcher_user)
        room = self._create_group()
        self.assertEqual(self.client.post(f'{self.ROOMS}{room.id}/leave/').status_code, 400)
        self.client.force_login(self.staff_dispatcher_user)
        self.assertEqual(self.client.post(f'{self.ROOMS}{room.id}/leave/').status_code, 200)
        self.assertFalse(ChatParticipant.objects.filter(room=room, user=self.staff_dispatcher_user).exists())
        self.assertEqual(self.client.get(f'{self.ROOMS}{room.id}/messages/').status_code, 403)
        listed_ids = [r['id'] for r in self.client.get(self.ROOMS).json()['data']]
        self.assertNotIn(room.id, listed_ids)
        # Người đã rời không rời lần hai
        self.assertEqual(self.client.post(f'{self.ROOMS}{room.id}/leave/').status_code, 403)

    def test_owner_dissolves_group_soft_delete_and_unlinks_task(self):
        self.client.force_login(self.dispatcher_user)
        res = self.client.post('/api/collaboration/tasks/', {
            'title': 'Việc có nhóm', 'department': Department.DISPATCH,
            'assignee_id': self.staff_dispatcher_user.id}, content_type='application/json')
        task = OfficeTask.objects.get(id=res.json()['data']['id'])
        self.client.post(f'/api/collaboration/tasks/{task.id}/chat-room/', {}, content_type='application/json')
        task.refresh_from_db()
        room = task.chat_room
        self.client.post(f'{self.ROOMS}{room.id}/messages/', {'content': 'còn lưu'})

        res = self.client.delete(f'{self.ROOMS}{room.id}/')
        self.assertEqual(res.status_code, 200, res.content)
        room = ChatRoom.all_objects.get(id=room.id)
        self.assertTrue(room.is_deleted)
        self.assertIsNotNone(room.deleted_at)
        # Không xóa cứng tin nhắn
        self.assertTrue(ChatMessage.objects.filter(room=room, content='còn lưu').exists())
        task.refresh_from_db()
        self.assertIsNone(task.chat_room_id)
        # Công việc lại cho phép tạo nhóm mới và chi tiết không còn nhóm cũ
        detail = self.client.get(f'/api/collaboration/tasks/{task.id}/').json()['data']
        self.assertIsNone(detail['chat_room_info'])
        # Thành viên nhận thông báo, phòng biến mất khỏi danh sách và không đọc/gửi được nữa
        self.assertTrue(Notification.objects.filter(
            recipient=self.staff_dispatcher_user, notification_type=NotificationType.SYSTEM, target_id=room.id).exists())
        self.client.force_login(self.staff_dispatcher_user)
        self.assertNotIn(room.id, [r['id'] for r in self.client.get(self.ROOMS).json()['data']])
        self.assertEqual(self.client.get(f'{self.ROOMS}{room.id}/messages/').status_code, 404)
        self.assertEqual(self.client.post(f'{self.ROOMS}{room.id}/messages/', {'content': 'x'}).status_code, 404)

    def test_superuser_can_dissolve_but_other_member_cannot(self):
        self.client.force_login(self.dispatcher_user)
        room = self._create_group()
        self.client.force_login(self.accountant_user)
        self.assertEqual(self.client.delete(f'{self.ROOMS}{room.id}/').status_code, 403)
        admin = User.objects.create_superuser(username='root_test', password='Password123!')
        self.client.force_login(admin)
        self.assertEqual(self.client.delete(f'{self.ROOMS}{room.id}/').status_code, 200)
        self.assertTrue(ChatRoom.all_objects.get(id=room.id).is_deleted)

    def test_cannot_dissolve_system_rooms(self):
        company_room = ChatRoom.objects.create(name='Chung', room_type=RoomType.COMPANY, created_by=self.dispatcher_user)
        self.client.force_login(self.dispatcher_user)
        self.assertEqual(self.client.delete(f'{self.ROOMS}{company_room.id}/').status_code, 404)
        self.assertFalse(ChatRoom.all_objects.get(id=company_room.id).is_deleted)

    def test_rename_group_owner_only(self):
        self.client.force_login(self.dispatcher_user)
        room = self._create_group()
        res = self.client.patch(f'{self.ROOMS}{room.id}/', {'name': 'Tên mới'}, content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(ChatRoom.objects.get(id=room.id).name, 'Tên mới')
        self.client.force_login(self.staff_dispatcher_user)
        res = self.client.patch(f'{self.ROOMS}{room.id}/', {'name': 'Hack'}, content_type='application/json')
        self.assertEqual(res.status_code, 403)


class CompanyRoomNameTests(CollaborationTestSuite):
    def test_company_room_generic_name_and_legacy_renamed(self):
        self.client.force_login(self.dispatcher_user)
        ChatRoom.objects.create(name='Toàn thể Văn phòng Green Solutions Supply', room_type=RoomType.COMPANY)
        rooms = self.client.get('/api/collaboration/chat/rooms/').json()['data']
        names = [r['name'] for r in rooms if r['room_type'] == RoomType.COMPANY]
        self.assertEqual(names, ['Toàn Công ty'])


import os
import shutil
import tempfile
from datetime import timedelta
from types import SimpleNamespace

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings

from django.conf import settings
from apps.collaboration.models import ChatAttachment, TaskAttachment

class AttachmentNamingAndDeleteTests(CollaborationTestSuite):
    """Tên chuẩn, xóa mềm theo quyền và kiểm quyền đọc file cho tệp đính kèm của công việc và chat."""

    ROOMS = '/api/collaboration/chat/rooms/'

    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp(prefix='gss_collab_media_')  # mỗi test một thư mục media để số thứ tự tên file độc lập
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)

    def _png(self, name='anh.png'):
        return SimpleUploadedFile(name, b'\x89PNG\r\n\x1a\n' + b'0' * 20, content_type='image/png')

    def _task(self):
        self.client.force_login(self.dispatcher_user)
        res = self.client.post('/api/collaboration/tasks/', {
            'title': 'Việc có tệp', 'department': Department.DISPATCH,
            'assignee_id': self.staff_dispatcher_user.id, 'followers_ids': [self.accountant_user.id],
        }, content_type='application/json')
        self.assertEqual(res.status_code, 201, res.content)
        return OfficeTask.objects.get(id=res.json()['data']['id'])

    def _upload(self, task, **extra):
        return self.client.post(f'/api/collaboration/tasks/{task.id}/attachments/', {'files': self._png(), **extra})

    # ---- Tên chuẩn: {MÃ_TASK}.{BƯỚC}{NN}[{MÃ_CHUYẾN}].ext
    def test_task_attachment_without_step_uses_step_zero(self):
        task = self._task()
        res = self._upload(task)
        self.assertEqual(res.status_code, 201, res.content)
        code = task.code.upper()
        self.assertEqual(res.json()['data'][0]['file_name'], f'{code}.001.png')
        self.assertEqual(self._upload(task).json()['data'][0]['file_name'], f'{code}.002.png')
        self.assertEqual(res.json()['data'][0]['original_name'], 'anh.png')
        self.assertIn('/COLLAB/', TaskAttachment.objects.first().file.name)
        from apps.documents.models import StoredFile
        sf = StoredFile.objects.get(rel_path=TaskAttachment.objects.first().file.name)
        self.assertEqual(sf.company_id, task.company_id)
        self.assertGreater(sf.size_bytes, 0)
        self.assertTrue(sf.sha256)
        from apps.documents.models import Document, DocumentLink
        doc = Document.objects.get(stored_file=sf)
        self.assertEqual((doc.category.code, doc.classification, sf.classification), ('TASK_ATTACH', 'C1', 'C1'))
        self.assertEqual(doc.retention_until.year, timezone.localdate().year + doc.category.retention_years)
        self.assertTrue(DocumentLink.objects.filter(document=doc, entity_type='TASK', entity_id=task.id, company=task.company).exists())

    def test_task_attachment_with_step_and_image_number(self):
        task = self._task()
        step1 = TaskChecklist.objects.create(task=task, title='Bước 1', order=0)
        second = TaskChecklist.objects.create(task=task, title='Bước 2', order=1)
        code = task.code.upper()
        first = self._upload(task, checklist_id=second.id)
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(first.json()['data'][0]['file_name'], f'{code}.201.png')  # bước 2, ảnh 01
        self.assertEqual(self._upload(task, checklist_id=second.id).json()['data'][0]['file_name'], f'{code}.202.png')
        self.assertEqual(first.json()['data'][0]['checklist'], second.id)
        self.assertEqual(first.json()['data'][0]['checklist_stt'], 2)
        # Bước khác đếm lại từ ảnh 01; tệp chung vẫn ở bước 0
        self.assertEqual(self._upload(task, checklist_id=step1.id).json()['data'][0]['file_name'], f'{code}.101.png')
        self.assertEqual(self._upload(task).json()['data'][0]['file_name'], f'{code}.001.png')

    def test_step_ten_does_not_clash_with_step_one(self):
        task = self._task()
        items = [TaskChecklist.objects.create(task=task, title=f'B{i}', order=i) for i in range(10)]
        code = task.code.upper()
        self.assertEqual(self._upload(task, checklist_id=items[0].id).json()['data'][0]['file_name'], f'{code}.101.png')
        self.assertEqual(self._upload(task, checklist_id=items[9].id).json()['data'][0]['file_name'], f'{code}.1001.png')
        self.assertEqual(self._upload(task, checklist_id=items[0].id).json()['data'][0]['file_name'], f'{code}.102.png')

    def test_removed_file_number_not_reused(self):
        task = self._task()
        att_id = self._upload(task).json()['data'][0]['id']
        self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/')
        self.assertEqual(self._upload(task).json()['data'][0]['file_name'], f'{task.code.upper()}.002.png')

    def test_limit_ten_files_per_step_removed_not_counted(self):
        task = self._task()
        step = TaskChecklist.objects.create(task=task, title='B1', order=0)
        ids = [self._upload(task, checklist_id=step.id).json()['data'][0]['id'] for _ in range(10)]
        res = self._upload(task, checklist_id=step.id)
        self.assertEqual(res.status_code, 400)
        self.assertIn('tối đa 10', res.json()['message'])
        self.assertEqual(self._upload(task).status_code, 201)  # bước khác (tệp chung) vẫn tải được
        self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{ids[0]}/')
        again = self._upload(task, checklist_id=step.id)
        self.assertEqual(again.status_code, 201)  # gỡ 1 thì tải thêm được 1
        self.assertEqual(again.json()['data'][0]['file_name'], f'{task.code.upper()}.111.png')  # số 01 đã dùng không tái sử dụng

    def test_checklist_of_other_task_rejected(self):
        task = self._task()
        other = self._task()
        foreign = TaskChecklist.objects.create(task=other, title='Khác', order=0)
        self.assertEqual(self._upload(task, checklist_id=foreign.id).status_code, 400)
        self.assertEqual(self._upload(task, checklist_id='abc').status_code, 400)
        self.assertFalse(TaskAttachment.objects.filter(task=task).exists())

    def test_file_name_appends_trip_code_in_brackets(self):
        from apps.collaboration.attachments import task_file_name
        trip = SimpleNamespace(trip_code='vc.001.bk.2611.001')
        task = SimpleNamespace(code='TK.2611.007', pk=1, related_trip_id=5, related_trip=trip)
        self.assertEqual(task_file_name(task, 1, 1, 'a.PNG'), 'TK.2611.007.101[VC.001.BK.2611.001].png')
        self.assertEqual(task_file_name(task, 0, 12, 'b.pdf'), 'TK.2611.007.012[VC.001.BK.2611.001].pdf')
        no_trip = SimpleNamespace(code='TK.2611.007', pk=1, related_trip_id=None, related_trip=None)
        self.assertEqual(task_file_name(no_trip, 2, 3, 'c.jpg'), 'TK.2611.007.203.jpg')

    def test_media_serves_bracket_file_name(self):
        from django.core.files.base import ContentFile
        from apps.documents.registry import save_document
        task = self._task()
        rel = 'GPX/COLLAB/2026_12/Cong_Viec/TK/TK.2611.007.101[VC.001.BK.2611.001].png'
        name, _doc = save_document(task.company, 'TASK_ATTACH', rel, ContentFile(b'\x89PNG\r\n\x1a\n', name='a.png'), self.dispatcher_user,
                                   links=[('TASK', task.id)])
        att = TaskAttachment(task=task, original_name='a.png', file_size=8)
        att.file.name = name
        att.save()
        self.assertEqual(self.client.get(att.file.url).status_code, 200)

    def test_chat_attachment_named(self):
        self.client.force_login(self.dispatcher_user)
        room = self._group()
        res = self.client.post(f'{self.ROOMS}{room.id}/messages/', {'content': 'ảnh', 'files': self._png('IMG_001.png')})
        self.assertEqual(res.status_code, 201, res.content)
        name = res.json()['data']['attachments'][0]['file_name']
        self.assertTrue(name.startswith(f'CHAT{room.id}_') and name.endswith('_01.png'), name)
        self.assertEqual(res.json()['data']['attachments'][0]['original_name'], 'IMG_001.png')

    # ---- Xóa tệp công việc
    def test_task_attachment_delete_rules(self):
        task = self._task()
        self.client.force_login(self.staff_dispatcher_user)
        att_id = self._upload(task).json()['data'][0]['id']
        att = TaskAttachment.objects.get(id=att_id)
        path = att.file.path
        self.assertTrue(self.client.get(f'/api/collaboration/tasks/{task.id}/').json()['data']['attachments'][0]['can_delete'])
        # Người cùng công việc nhưng không phải người tải lên/người giao: không xóa được
        self.client.force_login(self.accountant_user)
        self.assertEqual(self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/').status_code, 403)
        # Người tải lên xóa được trong 24 giờ
        self.client.force_login(self.staff_dispatcher_user)
        res = self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/')
        self.assertEqual(res.status_code, 200, res.content)
        att = TaskAttachment.all_objects.get(id=att_id)
        self.assertTrue(att.is_deleted and att.deleted_by_id == self.staff_dispatcher_user.id)
        self.assertTrue(os.path.exists(path))  # xóa mềm: file vẫn nằm trên đĩa
        self.assertEqual(self.client.get(f'/api/collaboration/tasks/{task.id}/').json()['data']['attachments'], [])
        log = TaskActivityLog.objects.filter(task=task, action='Gỡ tệp').first()
        self.assertIsNotNone(log)
        self.assertIn(os.path.basename(att.file.name), log.description)
        self.assertEqual(self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/').status_code, 404)

    def test_task_attachment_uploader_blocked_after_24h_but_reporter_can(self):
        task = self._task()
        self.client.force_login(self.staff_dispatcher_user)
        att_id = self._upload(task).json()['data'][0]['id']
        TaskAttachment.all_objects.filter(id=att_id).update(created_at=timezone.now() - timedelta(hours=25))
        self.assertEqual(self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/').status_code, 403)
        self.client.force_login(self.dispatcher_user)  # người giao việc
        self.assertEqual(self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/').status_code, 200)

    def test_done_task_attachment_locked_for_uploader(self):
        task = self._task()
        self.client.force_login(self.staff_dispatcher_user)
        att_id = self._upload(task).json()['data'][0]['id']
        OfficeTask.objects.filter(id=task.id).update(status=TaskStatus.DONE)
        self.assertEqual(self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/').status_code, 403)

    # ---- Chat
    def _group(self):
        res = self.client.post(self.ROOMS, {'name': 'Nhóm ảnh', 'member_ids': [self.staff_dispatcher_user.id, self.accountant_user.id]},
                               content_type='application/json')
        self.assertEqual(res.status_code, 201, res.content)
        return ChatRoom.objects.get(id=res.json()['data']['id'])

    def _chat_with_file(self):
        self.client.force_login(self.dispatcher_user)
        room = self._group()
        self.client.force_login(self.staff_dispatcher_user)
        res = self.client.post(f'{self.ROOMS}{room.id}/messages/', {'content': '', 'files': self._png()})
        self.assertEqual(res.status_code, 201, res.content)
        return room, res.json()['data']['attachments'][0]

    def test_chat_attachment_delete_rules(self):
        room, att = self._chat_with_file()
        url = f'{self.ROOMS}{room.id}/attachments/{att["id"]}/'
        path = ChatAttachment.objects.get(id=att['id']).file.path
        self.client.force_login(self.accountant_user)  # thành viên khác: không xóa được
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.client.force_login(self.hr_user)  # người ngoài nhóm
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.client.force_login(self.staff_dispatcher_user)  # người gửi
        self.assertEqual(self.client.delete(url).status_code, 200)
        self.assertTrue(ChatAttachment.all_objects.get(id=att['id']).is_deleted)
        self.assertTrue(os.path.exists(path))
        # Bong bóng còn lại với dấu "đã gỡ", không lộ đường dẫn
        msgs = self.client.get(f'{self.ROOMS}{room.id}/messages/').json()['messages']
        gone = msgs[0]['attachments'][0]
        self.assertTrue(gone['is_deleted'])
        self.assertIsNone(gone['file'])

    def test_chat_attachment_sender_blocked_after_24h_owner_can(self):
        room, att = self._chat_with_file()
        ChatAttachment.all_objects.filter(id=att['id']).update(created_at=timezone.now() - timedelta(hours=30))
        url = f'{self.ROOMS}{room.id}/attachments/{att["id"]}/'
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.client.force_login(self.dispatcher_user)  # chủ nhóm
        self.assertEqual(self.client.delete(url).status_code, 200)

    # ---- Quyền đọc file qua /media/
    def test_media_access_follows_room_and_company(self):
        room, att = self._chat_with_file()
        rel = ChatAttachment.objects.get(id=att['id']).file.name
        self.client.force_login(self.accountant_user)
        self.assertEqual(self.client.get(f'/media/{rel}').status_code, 200)
        self.client.force_login(self.hr_user)  # không thuộc nhóm
        self.assertEqual(self.client.get(f'/media/{rel}').status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(f'/media/{rel}').status_code, 404)

    def test_media_deleted_task_file_hidden(self):
        task = self._task()
        att_id = self._upload(task).json()['data'][0]['id']
        rel = TaskAttachment.objects.get(id=att_id).file.name
        self.assertEqual(self.client.get(f'/media/{rel}').status_code, 200)
        self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/')
        self.assertEqual(self.client.get(f'/media/{rel}').status_code, 404)

    # ---- Kho chuẩn: từ chối mặc định, nhật ký truy cập, gỡ mềm hồ sơ
    def test_registry_path_unregistered_file_is_hidden(self):
        self.client.force_login(self.dispatcher_user)
        rel = 'GPX/HR/NV001/CCCD/NV001_CCCD_20261204_01.png'
        full = os.path.join(settings.MEDIA_ROOT, *rel.split('/'))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as fh:
            fh.write(b'\x89PNG\r\n\x1a\n')
        self.assertEqual(self.client.get(f'/media/{rel}').status_code, 404)  # có trên đĩa nhưng chưa đăng ký kho => từ chối

    def test_access_log_for_restricted_and_download_only(self):
        from apps.documents.models import DocumentAccessLog, StoredFile
        task = self._task()
        att_id = self._upload(task).json()['data'][0]['id']
        rel = TaskAttachment.objects.get(id=att_id).file.name
        self.assertEqual(self.client.get(f'/media/{rel}').status_code, 200)
        self.assertEqual(DocumentAccessLog.objects.count(), 0)   # C1 xem không ghi
        self.assertEqual(self.client.get(f'/media/{rel}?dl=1').status_code, 200)
        log = DocumentAccessLog.objects.get()
        self.assertEqual((log.action, log.classification, log.user_id), ('DOWNLOAD', 'C1', self.dispatcher_user.id))
        StoredFile.objects.filter(rel_path=rel).update(classification='C2')
        from apps.documents.models import Document
        Document.objects.filter(stored_file__rel_path=rel).update(classification='C2')
        self.assertEqual(self.client.get(f'/media/{rel}').status_code, 200)
        self.assertEqual(DocumentAccessLog.objects.count(), 2)   # C2 xem cũng ghi

    def test_delete_attachment_soft_deletes_document_keeps_file(self):
        from apps.documents.models import Document, StoredFile
        task = self._task()
        att_id = self._upload(task).json()['data'][0]['id']
        rel = TaskAttachment.objects.get(id=att_id).file.name
        self.client.delete(f'/api/collaboration/tasks/{task.id}/attachments/{att_id}/')
        doc = Document.all_objects.get(stored_file__rel_path=rel)
        self.assertTrue(doc.is_deleted)
        self.assertEqual(doc.deleted_by_id, self.dispatcher_user.id)
        self.assertTrue(os.path.isfile(os.path.join(settings.MEDIA_ROOT, *rel.split('/'))))
        self.assertTrue(StoredFile.objects.filter(rel_path=rel).exists())

    def test_task_with_trip_stores_under_ops_bl_cont(self):
        from apps.documents.paths import task_folder
        from types import SimpleNamespace
        from django.utils import timezone as tz
        trip = SimpleNamespace(created_at=tz.now(), container_number='MSKU1234567', booking_order=SimpleNamespace(hbl_number='HBL1', mbl_number='', booking_number='', booking_code=''), trip_code='VC.1')
        task = SimpleNamespace(company=self._task().company, code='TK.2611.007', pk=1, related_trip_id=5, related_trip=trip, created_at=tz.now())
        folder = task_folder(task)
        self.assertRegex(folder, r'^GPX/OPS/\d{4}_\d{2}/HBL1/MSKU1234567/Cong_Viec/TK\.2611\.007$')
