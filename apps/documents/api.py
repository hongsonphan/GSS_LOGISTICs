"""API kho chứng từ (docs/17). Quyền: phân hệ `documents` (Xem / Duyệt / Xuất / Sửa cài đặt)."""
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.documents import service as svc
from apps.gss import docs as dc
from core.permissions import module_permission

DocPerm = module_permission('documents', 'DocumentsPermission')
FILTER_KEYS = ('q', 'customer', 'vendor', 'type', 'stage', 'month', 'date_from', 'date_to', 'verify', 'bl', 'cont')


def _ok(data=None, message='', code=status.HTTP_200_OK):
    body = {'success': True}
    if message:
        body['message'] = message
    if data is not None:
        body['data'] = data
    return Response(body, status=code)


def _err(message, code=status.HTTP_400_BAD_REQUEST):
    return Response({'success': False, 'message': message}, status=code)


def _params(request):
    return {k: request.query_params.get(k, '') for k in FILTER_KEYS}


class FilesAPI(APIView):
    permission_classes = [DocPerm]

    def get(self, request):
        return _ok(svc.listing(_params(request), request.query_params.get('page', 1)))


class OptionsAPI(APIView):
    permission_classes = [DocPerm]

    def get(self, request):
        return _ok(svc.options())


class TreeAPI(APIView):
    permission_classes = [DocPerm]

    def get(self, request):
        return _ok(svc.tree(_params(request)))


class SummaryAPI(APIView):
    permission_classes = [DocPerm]

    def get(self, request):
        return _ok(svc.summary(_params(request)))


class MissingAPI(APIView):
    permission_classes = [DocPerm]

    def get(self, request):
        return _ok(svc.missing())


class ReviewAPI(APIView):
    """POST {action: approve|reject, reason}: quyền Duyệt."""
    permission_classes = [DocPerm]
    access_actions = {'POST': 'approve'}

    def post(self, request, public_id):
        action = str(request.data.get('action') or '')
        try:
            svc.review(request.user, public_id, action, str(request.data.get('reason') or ''))
        except ValidationError as exc:
            return _err(' '.join(exc.messages))
        return _ok(message='Đã duyệt chứng từ.' if action == 'approve' else 'Đã trả lại chứng từ.')


class TripCompleteReviewAPI(APIView):
    """POST: hoàn tất đối chiếu chứng từ của một chuyến (duyệt hết file đang chờ). Quyền Duyệt."""
    permission_classes = [DocPerm]
    access_actions = {'POST': 'approve'}

    def post(self, request, trip_code):
        from apps.dispatch.api_views._common import get_trip_by_code_or_hash
        trip = get_trip_by_code_or_hash(trip_code)
        if not trip:
            return _err('Không tìm thấy chuyến xe.', status.HTTP_404_NOT_FOUND)
        try:
            docs = svc.complete_review(request.user, trip)
        except ValidationError as exc:
            return _err(' '.join(exc.messages))
        return _ok(message=f'Đã hoàn tất đối chiếu: duyệt {len(docs)} chứng từ.')


class ZipAPI(APIView):
    """GET ?bl= hoặc ?cont=: tải zip chứng từ (cây Tháng/B/L/Cont, tên chuẩn). Quyền Xuất."""
    permission_classes = [DocPerm]
    access_actions = {'GET': 'export'}

    def get(self, request):
        bl, cont = request.query_params.get('bl', ''), request.query_params.get('cont', '')
        try:
            trips = svc.trips_for_zip(bl, cont)
        except ValidationError as exc:
            return _err(' '.join(exc.messages))
        content, n, _missing = dc.zip_bytes(trips)
        if not n:
            return _err('Không có chứng từ nào để tải.', status.HTTP_404_NOT_FOUND)
        resp = HttpResponse(content, content_type='application/zip')
        resp['Content-Disposition'] = f'attachment; filename="chung-tu-{dc._safe(bl or cont)}.zip"'
        resp['Cache-Control'] = 'no-store'
        return resp


class SettingsAPI(APIView):
    """GET: cài đặt nén lưu trữ. PUT: đổi (quyền Sửa)."""
    permission_classes = [DocPerm]

    @staticmethod
    def _json(s):
        return {'archive_enabled': s.archive_enabled, 'archive_after_months': s.archive_after_months}

    def get(self, request):
        return _ok(self._json(svc.get_settings()))

    def put(self, request):
        try:
            s = svc.save_settings(request.data)
        except ValidationError as exc:
            return _err(' '.join(exc.messages))
        return _ok(self._json(s), 'Đã lưu cài đặt.')
