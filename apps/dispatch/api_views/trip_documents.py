"""Chứng từ chuyến xe (EIR, POD, ảnh hiện trường)."""
from ._common import *  # noqa: F401,F403

class TripAddDocumentAPIView(APIView):
    """API mô phỏng tài xế chụp ảnh trả chứng từ hoàn thành (EIR, POD)."""
    permission_classes = [IsTripDriverOrDispatcher]

    def post(self, request, trip_code):
        trip = get_trip_by_code_or_hash(trip_code)
        if not trip:
            return Response({'error': 'Không tìm thấy chuyến xe'}, status=status.HTTP_404_NOT_FOUND)

        self.check_object_permissions(request, trip)

        # Tiêu chuẩn 7 & 8: Kiểm định file upload an toàn (Magic Bytes, Size <= 5MB)
        uploaded_files = request.FILES.getlist('documents') or request.FILES.getlist('files') or request.FILES.getlist('document') or request.FILES.getlist('file')
        if not uploaded_files:
            single = request.FILES.get('file') or request.FILES.get('document') or request.FILES.get('photo')
            if single:
                uploaded_files = [single]

        doc_name = request.data.get('doc_type', '')
        cont_no = request.data.get('container_no', trip.container_number)
        seal_no = request.data.get('seal_no', trip.seal_number)

        doc_map = {
            'Phiếu EIR Hạ Cont': DocumentType.EIR_DROPOFF, 'EIR_DROPOFF': DocumentType.EIR_DROPOFF,
            'Biên bản giao nhận hàng': DocumentType.POD, 'Biên bản giao nhận hàng (POD)': DocumentType.POD,
            'Biên bản giao nhận có chữ ký (POD)': DocumentType.POD, 'POD': DocumentType.POD,
            'Ảnh giám định vỏ Cont': DocumentType.CONTAINER_CHECK, 'CONTAINER_CHECK': DocumentType.CONTAINER_CHECK,
            'Ảnh Niêm Phong Chì (Seal)': DocumentType.SEAL_IMAGE, 'SEAL_IMAGE': DocumentType.SEAL_IMAGE,
            'Ảnh Hiện Trường Sự Cố': DocumentType.INCIDENT_PHOTO, 'INCIDENT_PHOTO': DocumentType.INCIDENT_PHOTO,
            'Phiếu EIR Lấy Cont': DocumentType.EIR_PICKUP, 'EIR_PICKUP': DocumentType.EIR_PICKUP,
            'Phiếu cân xe': DocumentType.WEIGHT_TICKET, 'Phiếu Cân Hàng/Xe': DocumentType.WEIGHT_TICKET, 'WEIGHT_TICKET': DocumentType.WEIGHT_TICKET,
        }
        doc_type = doc_map.get(doc_name)
        if not doc_type:
            return Response({'error': 'Loại chứng từ không hợp lệ. Hóa đơn và file booking do văn phòng tải ở mục khác.'}, status=status.HTTP_400_BAD_REQUEST)
        if not uploaded_files:
            return Response({'error': 'Phải đính kèm hình chứng từ mới lưu được.'}, status=status.HTTP_400_BAD_REQUEST)

        # Một đường tải duy nhất: cùng bộ kiểm tra, chặng, loại và hàng đợi đối chiếu như màn hình tài xế
        from apps.dispatch import gss_attachments as att
        stage = str(request.data.get('stage') or '') or att.default_stage(trip, doc_type)
        if not stage:
            return Response({'error': 'Không xác định được chặng cho loại chứng từ này.'}, status=status.HTTP_400_BAD_REQUEST)
        authed = bool(request.user and request.user.is_authenticated)
        label = request.user.get_username() if authed else 'tài xế'
        try:
            created_docs = att.add_attachments(trip, stage, uploaded_files, label=label, staff=authed, doc_type=doc_type,
                                               extracted={'container_no': cont_no, 'seal_no': seal_no})
        except DjangoValidationError as ve:
            return Response({'error': ' '.join(ve.messages)}, status=status.HTTP_400_BAD_REQUEST)

        # Cập nhật thông tin chuyến theo loại chứng từ (không còn ghi mốc 11 bước cũ)
        if doc_type == DocumentType.CONTAINER_CHECK:
            cond = str(request.data.get('container_condition', '')).strip()
            notes = str(request.data.get('notes', '')).strip()
            if cond == 'DAMAGED':
                trip.container_condition = 'DAMAGED'
                trip.damage_description = notes or 'Có hư hỏng ghi nhận lúc nhận vỏ tại cảng/bãi'
            elif cond == 'GOOD':
                trip.container_condition = 'GOOD'
                trip.damage_description = notes or ''
            elif any(k in notes.lower() for k in ['bị rách', 'bị thủng', 'bị móp', 'hư hỏng', 'mục sàn']):
                trip.container_condition = 'DAMAGED'
                trip.damage_description = notes
            else:
                trip.container_condition = 'GOOD'
            trip.save(update_fields=['container_condition', 'damage_description'])
        elif doc_type == DocumentType.SEAL_IMAGE and seal_no:
            trip.seal_number = seal_no
            trip.save(update_fields=['seal_number'])

        return Response({
            'success': True,
            'message': 'Đã gửi chứng từ, đang chờ điều vận đối chiếu.',
            'doc_id': created_docs[0].id,
        })

class TripDocumentDetailAPIView(APIView):
    """API Cho phép Tài xế và Điều độ Hiệu chỉnh hoặc Xóa (Soft-delete) chứng từ đã nộp nhầm."""
    permission_classes = [IsTripDriverOrDispatcher]

    def put(self, request, trip_code, doc_id):
        trip = get_trip_by_code_or_hash(trip_code)
        if not trip:
            return Response({'error': 'Không tìm thấy chuyến xe'}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, trip)

        doc = trip.documents.filter(id=doc_id, is_deleted=False).first()
        if not doc:
            return Response({'error': 'Không tìm thấy chứng từ'}, status=status.HTTP_404_NOT_FOUND)

        data = request.data
        if 'title' in data and data['title']:
            doc.title = str(data['title']).strip()
        if 'container_no' in data or 'extracted_container_no' in data:
            val = str(data.get('container_no') if 'container_no' in data else data.get('extracted_container_no', '')).strip().upper()
            doc.extracted_container_no = val
            if val and not trip.container_number:
                trip.container_number = val
                trip.save(update_fields=['container_number'])
        if 'seal_no' in data or 'extracted_seal_no' in data:
            val = str(data.get('seal_no') if 'seal_no' in data else data.get('extracted_seal_no', '')).strip().upper()
            doc.extracted_seal_no = val
            if val and not trip.seal_number:
                trip.seal_number = val
                trip.save(update_fields=['seal_number'])
        if 'notes' in data or 'ocr_raw_text' in data:
            doc.ocr_raw_text = str(data.get('notes') if 'notes' in data else data.get('ocr_raw_text', '')).strip()

        doc.save()
        return Response({
            'success': True,
            'message': f'Đã cập nhật chứng từ "{doc.title}" thành công!',
            'doc_id': doc.id,
            'title': doc.title,
            'container_no': doc.extracted_container_no,
            'seal_no': doc.extracted_seal_no
        })

    def delete(self, request, trip_code, doc_id):
        trip = get_trip_by_code_or_hash(trip_code)
        if not trip:
            return Response({'error': 'Không tìm thấy chuyến xe'}, status=status.HTTP_404_NOT_FOUND)
        self.check_object_permissions(request, trip)

        doc = trip.documents.filter(id=doc_id, is_deleted=False).first()
        if not doc:
            return Response({'error': 'Không tìm thấy chứng từ'}, status=status.HTTP_404_NOT_FOUND)

        doc_title = doc.title
        doc.delete()  # Soft delete
        return Response({
            'success': True,
            'message': f'Đã xóa chứng từ "{doc_title}" thành công!'
        })
