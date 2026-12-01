"""API H5: nghỉ phép, tuyển dụng, tài sản cấp phát. Khoá trong URL là public_id (UUID), không lộ khoá số."""
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import permissions, serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core import access
from apps.personnel import hr_service as svc
from apps.personnel.models import (
    AssetAssignment, Candidate, CompanyAsset, Employee, JobOpening, LeaveRequest, LeaveStatus,
)


def module_permission(module):
    class _Perm(permissions.BasePermission):
        def has_permission(self, request, view):
            user = request.user
            if not user or not user.is_authenticated:
                return False
            if user.is_superuser or access.request_allowed(request, module, view):
                return True
            self.message = access.denied_message(module, access.action_for(request, view))
            return False
    return _Perm


def _fail(message, errors=None, code=status.HTTP_400_BAD_REQUEST):
    body = {'success': False, 'message': message}
    if errors:
        body['errors'] = errors
    return Response(body, status=code)


def _ok(message, data=None, code=status.HTTP_200_OK):
    return Response({'success': True, 'message': message, 'data': data}, status=code)


def _own_employee(user):
    return getattr(user, 'employee', None)


# ----------------------------------------------------------------------------- Serializers
class LeaveSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.code', read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)
    leave_type_label = serializers.CharField(source='get_leave_type_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    reviewed_by_name = serializers.CharField(source='reviewed_by.full_name', read_only=True, default='')

    class Meta:
        model = LeaveRequest
        fields = ['public_id', 'employee_code', 'employee_name', 'leave_type', 'leave_type_label', 'start_date',
                  'end_date', 'half_day', 'days', 'reason', 'status', 'status_label', 'reviewed_by_name',
                  'reviewed_at', 'review_note', 'created_at']


class OpeningSerializer(serializers.ModelSerializer):
    department_label = serializers.CharField(source='get_department_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    candidate_count = serializers.SerializerMethodField()
    hired_count = serializers.SerializerMethodField()

    class Meta:
        model = JobOpening
        fields = ['public_id', 'title', 'department', 'department_label', 'headcount', 'status', 'status_label',
                  'description', 'opened_date', 'closed_date', 'candidate_count', 'hired_count']
        read_only_fields = ['public_id', 'status', 'closed_date']

    def get_candidate_count(self, o):
        return o.candidates.filter(is_deleted=False).count()

    def get_hired_count(self, o):
        return o.candidates.filter(is_deleted=False, stage='HIRED').count()

    def validate_headcount(self, v):
        if v < 1:
            raise serializers.ValidationError('Số lượng cần tuyển phải từ 1.')
        return v


class CandidateSerializer(serializers.ModelSerializer):
    stage_label = serializers.CharField(source='get_stage_display', read_only=True)
    opening_public_id = serializers.UUIDField(source='opening.public_id', read_only=True)
    opening_title = serializers.CharField(source='opening.title', read_only=True)

    class Meta:
        model = Candidate
        fields = ['public_id', 'opening_public_id', 'opening_title', 'full_name', 'phone_number', 'email', 'source',
                  'stage', 'stage_label', 'interview_at', 'notes', 'created_at']
        read_only_fields = ['public_id', 'stage']

    def validate_full_name(self, v):
        if not v or not v.strip():
            raise serializers.ValidationError('Họ tên ứng viên không được để trống.')
        return v.strip()


class AssetSerializer(serializers.ModelSerializer):
    category_label = serializers.CharField(source='get_category_display', read_only=True)
    status_label = serializers.CharField(source='get_status_display', read_only=True)
    holder_code = serializers.SerializerMethodField()
    holder_name = serializers.SerializerMethodField()

    class Meta:
        model = CompanyAsset
        fields = ['public_id', 'code', 'name', 'category', 'category_label', 'serial', 'value', 'status',
                  'status_label', 'notes', 'holder_code', 'holder_name']
        read_only_fields = ['public_id', 'status']
        extra_kwargs = {'code': {'required': False, 'allow_blank': True}}

    def _holder(self, a):
        return AssetAssignment.objects.filter(asset=a, returned_date__isnull=True).select_related('employee').first()

    def get_holder_code(self, a):
        h = self._holder(a) if a.status == 'ASSIGNED' else None
        return h.employee.code if h else ''

    def get_holder_name(self, a):
        h = self._holder(a) if a.status == 'ASSIGNED' else None
        return h.employee.full_name if h else ''

    def validate_value(self, v):
        if v < 0:
            raise serializers.ValidationError('Giá trị không được âm.')
        return v

    def validate_code(self, value):
        value = (value or '').strip().upper()
        if value:
            qs = CompanyAsset.all_objects.filter(code=value)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError(f"Mã tài sản '{value}' đã tồn tại.")
        return value


class AssignmentSerializer(serializers.ModelSerializer):
    employee_code = serializers.CharField(source='employee.code', read_only=True)
    employee_name = serializers.CharField(source='employee.full_name', read_only=True)

    class Meta:
        model = AssetAssignment
        fields = ['public_id', 'employee_code', 'employee_name', 'assigned_date', 'returned_date', 'condition_out', 'condition_in']


# ----------------------------------------------------------------------------- Nghỉ phép
class LeaveListCreateAPIView(APIView):
    """Mọi nhân viên: tạo và xem đơn của chính mình. Người có quyền Nghỉ phép (Xem): xem toàn công ty."""
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        sees_all = access.can(request.user, 'hr_leave', 'view')
        qs = LeaveRequest.objects.select_related('employee', 'reviewed_by')
        if not sees_all:
            own = _own_employee(request.user)
            qs = qs.filter(employee=own) if own else qs.none()
        if request.GET.get('status'):
            qs = qs.filter(status=request.GET['status'])
        if request.GET.get('year', '').isdigit():
            qs = qs.filter(start_date__year=int(request.GET['year']))
        return Response({'results': LeaveSerializer(qs, many=True).data, 'total': qs.count(), 'scope': 'all' if sees_all else 'own'})

    def post(self, request):
        own = _own_employee(request.user)
        employee = own
        target = request.data.get('employee_code')
        if target and (not own or target != own.code):
            if not access.can(request.user, 'hr_leave', 'create'):
                return _fail('Bạn chỉ được tạo đơn nghỉ cho chính mình.', code=status.HTTP_403_FORBIDDEN)
            employee = Employee.objects.filter(code=str(target).upper(), is_active=True).first()
            if not employee:
                return _fail('Không tìm thấy nhân sự.')
        if employee is None:
            return _fail('Tài khoản chưa gắn hồ sơ nhân sự nên không tạo được đơn nghỉ.')
        try:
            start = serializers.DateField().to_internal_value(request.data.get('start_date'))
            end = serializers.DateField().to_internal_value(request.data.get('end_date') or request.data.get('start_date'))
            req = svc.create_leave(employee, request.data.get('leave_type') or 'ANNUAL', start, end,
                                   bool(request.data.get('half_day')), request.data.get('reason', ''))
        except serializers.ValidationError:
            return _fail('Ngày nghỉ không hợp lệ.')
        except svc.HRError as e:
            return _fail(str(e))
        return _ok('Đã gửi đơn xin nghỉ, chờ duyệt.', LeaveSerializer(req).data, status.HTTP_201_CREATED)


class LeaveReviewAPIView(APIView):
    permission_classes = [module_permission('hr_leave')]
    access_actions = {'POST': 'approve'}

    def post(self, request, public_id):
        req = get_object_or_404(LeaveRequest, public_id=public_id)
        try:
            req = svc.review_leave(req, _own_employee(request.user), request.data.get('action'), request.data.get('note', ''))
        except svc.HRError as e:
            return _fail(str(e))
        return _ok('Đã duyệt đơn nghỉ.' if req.status == LeaveStatus.APPROVED else 'Đã từ chối đơn nghỉ.', LeaveSerializer(req).data)


class LeaveCancelAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, public_id):
        own = _own_employee(request.user)
        qs = LeaveRequest.objects.all()
        req = get_object_or_404(qs, public_id=public_id)
        is_hr = access.can(request.user, 'hr_leave', 'edit')
        if not is_hr and (own is None or own.pk != req.employee_id):
            return _fail('Không tìm thấy đơn nghỉ.', code=status.HTTP_404_NOT_FOUND)
        try:
            req = svc.cancel_leave(req, own, is_hr)
        except svc.HRError as e:
            return _fail(str(e))
        return _ok('Đã huỷ đơn nghỉ.', LeaveSerializer(req).data)


class LeaveSummaryAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        year = int(request.GET['year']) if request.GET.get('year', '').isdigit() else timezone.localdate().year
        if access.can(request.user, 'hr_leave', 'view'):
            rows = svc.leave_summary(year)
        else:
            own = _own_employee(request.user)
            rows = svc.leave_summary(year, own) if own else []
        for r in rows:
            r['total'] = str(r['total'])
            r['by_type'] = {k: str(v) for k, v in r['by_type'].items()}
        return Response({'year': year, 'results': rows})


# ----------------------------------------------------------------------------- Tuyển dụng
class OpeningListCreateAPIView(APIView):
    permission_classes = [module_permission('hr_recruit')]

    def get(self, request):
        qs = JobOpening.objects.all()
        if request.GET.get('status'):
            qs = qs.filter(status=request.GET['status'])
        return Response({'results': OpeningSerializer(qs, many=True).data, 'total': qs.count()})

    def post(self, request):
        s = OpeningSerializer(data=request.data)
        if not s.is_valid():
            return _fail('Dữ liệu vị trí tuyển dụng không hợp lệ.', s.errors)
        return _ok('Đã tạo vị trí tuyển dụng.', OpeningSerializer(s.save()).data, status.HTTP_201_CREATED)


class OpeningDetailAPIView(APIView):
    permission_classes = [module_permission('hr_recruit')]

    def put(self, request, public_id):
        o = get_object_or_404(JobOpening, public_id=public_id)
        s = OpeningSerializer(o, data=request.data, partial=True)
        if not s.is_valid():
            return _fail('Dữ liệu vị trí tuyển dụng không hợp lệ.', s.errors)
        o = s.save()
        try:
            if request.data.get('status') and request.data['status'] != o.status:
                o = svc.set_opening_status(o, request.data['status'])
        except svc.HRError as e:
            return _fail(str(e))
        return _ok('Đã cập nhật vị trí tuyển dụng.', OpeningSerializer(o).data)

    def delete(self, request, public_id):
        o = get_object_or_404(JobOpening, public_id=public_id)
        if o.candidates.filter(is_deleted=False).exists():
            return _fail('Vị trí đã có ứng viên: hãy chuyển sang "Đã đóng" thay vì xoá.')
        o.delete()
        return _ok('Đã xoá vị trí tuyển dụng.')


class CandidateListCreateAPIView(APIView):
    permission_classes = [module_permission('hr_recruit')]

    def get(self, request):
        qs = Candidate.objects.select_related('opening')
        if request.GET.get('opening'):
            qs = qs.filter(opening__public_id=request.GET['opening'])
        if request.GET.get('stage'):
            qs = qs.filter(stage=request.GET['stage'])
        return Response({'results': CandidateSerializer(qs, many=True).data, 'total': qs.count()})

    def post(self, request):
        opening = JobOpening.objects.filter(public_id=request.data.get('opening')).first()
        if not opening:
            return _fail('Không tìm thấy vị trí tuyển dụng.')
        if opening.status == 'CLOSED':
            return _fail('Vị trí đã đóng, không nhận thêm ứng viên.')
        s = CandidateSerializer(data=request.data)
        if not s.is_valid():
            return _fail('Dữ liệu ứng viên không hợp lệ.', s.errors)
        return _ok('Đã thêm ứng viên.', CandidateSerializer(s.save(opening=opening)).data, status.HTTP_201_CREATED)


class CandidateDetailAPIView(APIView):
    permission_classes = [module_permission('hr_recruit')]

    def put(self, request, public_id):
        c = get_object_or_404(Candidate, public_id=public_id)
        s = CandidateSerializer(c, data=request.data, partial=True)
        if not s.is_valid():
            return _fail('Dữ liệu ứng viên không hợp lệ.', s.errors)
        c = s.save()
        try:
            if request.data.get('stage') and request.data['stage'] != c.stage:
                c = svc.move_candidate(c, request.data['stage'])
        except svc.HRError as e:
            return _fail(str(e))
        return _ok('Đã cập nhật ứng viên.', CandidateSerializer(c).data)

    def delete(self, request, public_id):
        c = get_object_or_404(Candidate, public_id=public_id)
        c.delete()
        return _ok('Đã xoá ứng viên.')


# ----------------------------------------------------------------------------- Tài sản
class AssetListCreateAPIView(APIView):
    permission_classes = [module_permission('hr_assets')]

    def get(self, request):
        qs = CompanyAsset.objects.all()
        for key in ('status', 'category'):
            if request.GET.get(key):
                qs = qs.filter(**{key: request.GET[key]})
        q = request.GET.get('q', '').strip()
        if q:
            from django.db.models import Q
            qs = qs.filter(Q(code__icontains=q) | Q(name__icontains=q) | Q(serial__icontains=q))
        return Response({'results': AssetSerializer(qs, many=True).data, 'total': qs.count()})

    def post(self, request):
        s = AssetSerializer(data=request.data)
        if not s.is_valid():
            return _fail('Dữ liệu tài sản không hợp lệ.', s.errors)
        return _ok('Đã thêm tài sản.', AssetSerializer(s.save()).data, status.HTTP_201_CREATED)


class AssetDetailAPIView(APIView):
    permission_classes = [module_permission('hr_assets')]

    def get(self, request, public_id):
        a = get_object_or_404(CompanyAsset, public_id=public_id)
        hist = a.assignments.select_related('employee')
        return Response({'asset': AssetSerializer(a).data, 'history': AssignmentSerializer(hist, many=True).data})

    def put(self, request, public_id):
        a = get_object_or_404(CompanyAsset, public_id=public_id)
        s = AssetSerializer(a, data=request.data, partial=True)
        if not s.is_valid():
            return _fail('Dữ liệu tài sản không hợp lệ.', s.errors)
        a = s.save()
        new_status = request.data.get('status')
        if new_status in ('RETIRED', 'IN_STOCK') and new_status != a.status:
            if a.status == 'ASSIGNED':
                return _fail('Tài sản đang cấp phát: hãy thu hồi trước.')
            a.status = new_status
            a.save(update_fields=['status', 'updated_at'])
        return _ok('Đã cập nhật tài sản.', AssetSerializer(a).data)

    def delete(self, request, public_id):
        a = get_object_or_404(CompanyAsset, public_id=public_id)
        if a.status == 'ASSIGNED':
            return _fail('Tài sản đang cấp phát: hãy thu hồi trước.')
        if a.assignments.exists():
            return _fail('Tài sản đã có lịch sử cấp phát: chuyển sang "Thanh lý" thay vì xoá.')
        a.delete()
        return _ok('Đã xoá tài sản.')


class AssetAssignAPIView(APIView):
    permission_classes = [module_permission('hr_assets')]
    access_actions = {'POST': 'edit'}

    def post(self, request, public_id):
        a = get_object_or_404(CompanyAsset, public_id=public_id)
        emp = Employee.objects.filter(code=str(request.data.get('employee_code', '')).upper()).first()
        if not emp:
            return _fail('Không tìm thấy nhân sự nhận tài sản.')
        try:
            day = serializers.DateField(required=False, allow_null=True).to_internal_value(request.data.get('assigned_date')) \
                if request.data.get('assigned_date') else None
            svc.assign_asset(a, emp, day, request.data.get('condition', ''))
        except serializers.ValidationError:
            return _fail('Ngày cấp phát không hợp lệ.')
        except svc.HRError as e:
            return _fail(str(e))
        a.refresh_from_db()
        return _ok(f"Đã cấp '{a.code}' cho {emp.full_name}.", AssetSerializer(a).data)


class AssetReturnAPIView(APIView):
    permission_classes = [module_permission('hr_assets')]
    access_actions = {'POST': 'edit'}

    def post(self, request, public_id):
        a = get_object_or_404(CompanyAsset, public_id=public_id)
        try:
            day = serializers.DateField().to_internal_value(request.data.get('returned_date')) if request.data.get('returned_date') else None
            svc.return_asset(a, day, request.data.get('condition', ''), bool(request.data.get('lost')))
        except serializers.ValidationError:
            return _fail('Ngày thu hồi không hợp lệ.')
        except svc.HRError as e:
            return _fail(str(e))
        a.refresh_from_db()
        return _ok(f"Đã thu hồi '{a.code}'.", AssetSerializer(a).data)
