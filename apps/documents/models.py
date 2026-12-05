import mimetypes
import os

from django.db import models
from core.models import CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel

class DocumentType(models.TextChoices):
    EIR_PICKUP = 'EIR_PICKUP', 'Phiếu EIR Lấy Cont'
    EIR_DROPOFF = 'EIR_DROPOFF', 'Phiếu EIR Hạ Cont'
    POD = 'POD', 'Biên bản giao nhận có chữ ký (POD)'
    WEIGHT_TICKET = 'WEIGHT_TICKET', 'Phiếu Cân Hàng/Xe'
    CONTAINER_CHECK = 'CONTAINER_CHECK', 'Ảnh giám định vỏ Cont'
    SEAL_IMAGE = 'SEAL_IMAGE', 'Ảnh Niêm Phong Chì (Seal)'
    INCIDENT_PHOTO = 'INCIDENT_PHOTO', 'Ảnh Hiện Trường Sự Cố'
    INVOICE = 'INVOICE', 'Hóa đơn GTGT nâng hạ / cước'
    BOOKING_NOTE = 'BOOKING_NOTE', 'File Booking / Lệnh cấp rỗng'


class Classification(models.TextChoices):
    """Nhãn phân loại bảo mật (ISO 27001 A.5.12-13): quyết định quyền xem, nhật ký, mã hóa, nén, chia sẻ (docs/17 §6e)."""
    C0 = 'C0', 'Nội bộ chung'
    C1 = 'C1', 'Vận hành'
    C2 = 'C2', 'Hạn chế'
    C3 = 'C3', 'Mật'


class Zone(models.TextChoices):
    """Phân vùng thư mục dưới gốc <MÃ>/ của công ty."""
    OPS = 'OPS', 'Vận hành (theo tháng/B/L/cont)'
    FIN = 'FIN', 'Tài chính (theo tháng)'
    HR = 'HR', 'Nhân sự (theo nhân viên)'
    FLEET = 'FLEET', 'Phương tiện (theo xe)'
    CORP = 'CORP', 'Văn bản công ty (theo năm)'
    COLLAB = 'COLLAB', 'Công việc và chat (theo tháng)'
    PUBLIC = 'PUBLIC', 'Tài nguyên dùng chung'


class ArchiveUnit(models.TextChoices):
    BL = 'BL', 'Theo B/L'
    MONTH = 'MONTH', 'Theo tháng'
    OWNER = 'OWNER', 'Theo chủ thể (nhân viên, xe)'
    YEAR = 'YEAR', 'Theo năm'
    NONE = 'NONE', 'Không nén'


class ArchiveBundle(CompanyOwnedModel, TimeStampedModel):
    """Gói zip lưu trữ của MỘT B/L (docs/17): chỉ xóa ảnh lẻ khi gói đã kiểm đủ file và đúng sha256."""
    bl_key = models.CharField(max_length=60, db_index=True, help_text='Số B/L (HBL, không có thì MBL, rồi booking)')
    rel_path = models.CharField(max_length=500, help_text='Đường dẫn zip dưới thư mục media, vd Archive/2026/ABC123.zip')
    size_bytes = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default='')
    file_count = models.PositiveIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)
    kind = models.CharField(max_length=8, choices=ArchiveUnit.choices, default=ArchiveUnit.BL)
    zone = models.CharField(max_length=8, blank=True, default='')
    period = models.CharField(max_length=20, blank=True, default='', help_text='Kỳ của gói (2026_12, 2026, mã nhân viên...)')
    encrypted = models.BooleanField(default=False)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['company', 'rel_path'], name='uniq_archive_company_path')]

    def __str__(self):
        return f'{self.bl_key} ({self.file_count} file)'


class StoredFile(PublicIdModel, CompanyOwnedModel, TimeStampedModel, SoftDeleteModel):
    """Một file vật lý trong kho (docs/17). Việc file thuộc chuyến/chặng nào do bản ghi gắn (TripDocument) giữ."""
    class State(models.TextChoices):
        LIVE = 'LIVE', 'Đang lưu trên đĩa'
        ARCHIVED = 'ARCHIVED', 'Đã nén lưu trữ'

    rel_path = models.CharField(max_length=500, db_index=True, help_text='Tính từ thư mục media, không có tiền tố /media/')
    original_name = models.CharField(max_length=255, blank=True, default='')
    mime = models.CharField(max_length=100, blank=True, default='')
    size_bytes = models.BigIntegerField(default=0)
    sha256 = models.CharField(max_length=64, blank=True, default='')
    uploaded_by_label = models.CharField(max_length=150, blank=True, default='')
    storage_state = models.CharField(max_length=10, choices=State.choices, default=State.LIVE, db_index=True)
    archive = models.ForeignKey(ArchiveBundle, null=True, blank=True, on_delete=models.PROTECT, related_name='files')
    archive_member = models.CharField(max_length=500, blank=True, default='', help_text='Tên file bên trong zip')
    classification = models.CharField(max_length=2, choices=Classification.choices, default=Classification.C1, db_index=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [models.UniqueConstraint(fields=['company', 'rel_path'], name='uniq_storedfile_company_path')]

    def __str__(self):
        return self.rel_path

    @property
    def url(self):
        return f'/media/{self.rel_path}'


class DocumentSettings(CompanyOwnedModel, TimeStampedModel):
    """Cài đặt phân hệ Quản lý Chứng từ, mỗi công ty một dòng."""
    archive_enabled = models.BooleanField(default=False, help_text='Bật nén lưu trữ định kỳ')
    archive_after_months = models.PositiveSmallIntegerField(default=6, help_text='Nén B/L đã đóng hồ sơ quá n tháng')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company'], name='uniq_docsettings_company')]

    @classmethod
    def for_company(cls, company):
        # Đọc không ghi CSDL: chưa có dòng thì trả bản mặc định chưa lưu (lưu khi người dùng bấm Lưu cài đặt)
        return cls.objects.filter(company=company).first() or cls(company=company)


def media_rel(path):
    """'/media/a/b.jpg' -> 'a/b.jpg' (rỗng nếu không phải đường dẫn media)."""
    p = str(path or '')
    return p[len('/media/'):] if p.startswith('/media/') else ''


def register_stored_file(company, file_path, *, label=''):
    """Lấy hoặc tạo StoredFile cho một đường dẫn /media/...; điền dung lượng/mime nếu file có trên đĩa."""
    rel = media_rel(file_path)
    if not rel:
        return None
    obj = StoredFile.all_objects.filter(company=company, rel_path=rel).first()
    if obj:
        return obj
    from django.conf import settings
    size, digest = 0, ''
    try:
        full = os.path.join(str(settings.MEDIA_ROOT), rel)
        if os.path.isfile(full):
            size = os.path.getsize(full)
            if size <= 32 * 1024 * 1024:   # băm ngay khi nhận file để sau này phát hiện file bị sửa/hỏng
                import hashlib
                h = hashlib.sha256()
                with open(full, 'rb') as fh:
                    for chunk in iter(lambda: fh.read(1 << 20), b''):
                        h.update(chunk)
                digest = h.hexdigest()
    except OSError:
        pass
    return StoredFile.objects.create(
        company=company, rel_path=rel, original_name=os.path.basename(rel)[:255],
        mime=(mimetypes.guess_type(rel)[0] or '')[:100], size_bytes=size, sha256=digest, uploaded_by_label=(label or '')[:150])


class DocumentCategory(CompanyOwnedModel, TimeStampedModel):
    """Loại tài liệu: quyết định vùng thư mục, nhãn bảo mật mặc định, quyền xem, thời hạn lưu và đơn vị nén (docs/17 §6e)."""
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=120)
    zone = models.CharField(max_length=8, choices=Zone.choices)
    default_classification = models.CharField(max_length=2, choices=Classification.choices, default=Classification.C1)
    permission_module = models.CharField(max_length=40, blank=True, default='', help_text='Khóa quyền module phải có (xem) để mở file; rỗng = theo thực thể gắn')
    retention_years = models.PositiveSmallIntegerField(null=True, blank=True, help_text='Số năm lưu; rỗng = vĩnh viễn. Hết hạn chỉ chuyển kho lạnh, không xóa cứng')
    archive_unit = models.CharField(max_length=8, choices=ArchiveUnit.choices, default=ArchiveUnit.NONE)
    max_files = models.PositiveSmallIntegerField(default=10)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['zone', 'code']
        constraints = [models.UniqueConstraint(fields=['company', 'code'], name='uniq_doccategory_company_code')]

    def __str__(self):
        return f'{self.code} - {self.name}'


class Document(PublicIdModel, CompanyOwnedModel, TimeStampedModel, SoftDeleteModel):
    """Một hồ sơ logic: nhãn bảo mật, thời hạn lưu, hiệu lực, phiên bản. File vật lý ở StoredFile; gắn nghiệp vụ ở DocumentLink."""
    class Status(models.TextChoices):
        DRAFT = 'DRAFT', 'Nháp'
        ACTIVE = 'ACTIVE', 'Hiệu lực'
        SUPERSEDED = 'SUPERSEDED', 'Đã thay thế'
        ARCHIVED = 'ARCHIVED', 'Đã lưu trữ'

    category = models.ForeignKey(DocumentCategory, on_delete=models.PROTECT, related_name='documents')
    classification = models.CharField(max_length=2, choices=Classification.choices, default=Classification.C1, db_index=True)
    title = models.CharField(max_length=255, blank=True, default='')
    doc_no = models.CharField(max_length=60, blank=True, default='', help_text='Số văn bản/quyết định/hợp đồng')
    doc_date = models.DateField(null=True, blank=True)
    effective_from = models.DateField(null=True, blank=True)
    effective_to = models.DateField(null=True, blank=True)
    expires_on = models.DateField(null=True, blank=True, db_index=True, help_text='Ngày hết hạn (đăng kiểm, bảo hiểm...) để cảnh báo')
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    supersedes = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='superseded_by')
    stored_file = models.ForeignKey(StoredFile, on_delete=models.PROTECT, related_name='documents')
    retention_until = models.DateField(null=True, blank=True, help_text='Hết hạn lưu: chỉ chuyển kho lạnh, không xóa cứng')
    legal_hold = models.BooleanField(default=False, help_text='Giữ pháp lý: chặn mọi dọn dẹp/nén xóa')
    uploaded_by = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    deleted_by = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.title or self.stored_file.rel_path


class DocumentLink(CompanyOwnedModel, TimeStampedModel):
    """Gắn tài liệu vào thực thể nghiệp vụ (tham chiếu mềm như Notification.target_type/target_id); một tài liệu gắn được nhiều nơi."""
    class Entity(models.TextChoices):
        TRIP = 'TRIP', 'Chuyến xe'
        BOOKING = 'BOOKING', 'Booking / B/L'
        TASK = 'TASK', 'Công việc'
        CHAT_ROOM = 'CHAT_ROOM', 'Phòng chat'
        EMPLOYEE = 'EMPLOYEE', 'Nhân viên'
        VEHICLE = 'VEHICLE', 'Xe'
        TRAILER = 'TRAILER', 'Rơ-moóc'
        SUBCONTRACTOR = 'SUBCONTRACTOR', 'Nhà xe'
        CUSTOMER = 'CUSTOMER', 'Khách hàng'
        LABOR_CONTRACT = 'LABOR_CONTRACT', 'Hợp đồng lao động'
        POST = 'POST', 'Tin / thông báo'

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='links')
    entity_type = models.CharField(max_length=20, choices=Entity.choices)
    entity_id = models.BigIntegerField()
    role = models.CharField(max_length=10, default='PRIMARY', help_text='PRIMARY hoặc REFERENCE')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['document', 'entity_type', 'entity_id'], name='uniq_doclink_doc_entity')]
        indexes = [models.Index(fields=['company', 'entity_type', 'entity_id'], name='doclink_entity_idx')]


class DocumentAccessLog(CompanyOwnedModel):
    """Nhật ký ai mở/tải tài liệu: chỉ thêm, không sửa (C2, C3 luôn ghi; C1 khi tải)."""
    stored_file = models.ForeignKey(StoredFile, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    document = models.ForeignKey(Document, null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    user = models.ForeignKey('auth.User', null=True, blank=True, on_delete=models.SET_NULL, related_name='+')
    user_label = models.CharField(max_length=150, blank=True, default='')
    action = models.CharField(max_length=10, default='VIEW', help_text='VIEW, DOWNLOAD, ZIP, SHARE')
    classification = models.CharField(max_length=2, choices=Classification.choices, default=Classification.C1)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']


class TripDocument(TimeStampedModel, SoftDeleteModel):
    """
    Quản lý chứng từ pháp lý số chụp từ hiện trường.
    Hỗ trợ OCR AI trích xuất tự động thông tin đối chiếu số Cont, số Seal.
    """
    trip = models.ForeignKey('dispatch.DispatchTrip', on_delete=models.PROTECT, related_name='documents')
    document_type = models.CharField(max_length=30, choices=DocumentType.choices, default=DocumentType.EIR_DROPOFF)
    title = models.CharField(max_length=255)
    file_path = models.CharField(max_length=500, blank=True)
    # Kho file (docs/17): file vật lý; TripDocument giữ vai bản ghi gắn file vào chuyến/chặng + duyệt + OCR
    stored_file = models.ForeignKey('documents.StoredFile', null=True, blank=True, on_delete=models.PROTECT, related_name='links')
    reject_reason = models.CharField(max_length=255, blank=True, default='')
    # Bị trả lại rồi đã có file bổ sung thay thế (cùng chuyến, chặng, loại): không còn là "yêu cầu bổ sung" đang mở
    is_superseded = models.BooleanField(default=False)
    # GSS: chứng từ theo chặng (tối đa 10 file / chặng / chuyến)
    workflow_stage = models.CharField(max_length=14, blank=True, default='', db_index=True,
                                      choices=[('PICKUP', 'Nhận cont/hàng'), ('DELIVERY', 'Giao hàng'), ('EMPTY_RETURN', 'Hạ rỗng')])
    sequence_no = models.PositiveSmallIntegerField(default=0)
    # Bằng chứng gốc: EXIF/GPS, giờ thiết bị, giờ máy chủ, nguồn camera/thư viện, đường dẫn bản gốc (file_path là bản phái sinh có dấu thời gian)
    capture_meta = models.JSONField(default=dict, blank=True)
    uploaded_by_label = models.CharField(max_length=150, blank=True, default='')
    
    # Kết quả OCR AI phân tích
    ocr_raw_text = models.TextField(blank=True, help_text="Dữ liệu OCR thô trích xuất từ tài liệu")
    ocr_confidence = models.IntegerField(default=95, help_text="Độ tin cậy nhận diện (%)")
    extracted_container_no = models.CharField(max_length=30, blank=True)
    extracted_seal_no = models.CharField(max_length=50, blank=True)
    
    # Nghiệm thu từ điều phối viên
    is_verified = models.BooleanField(default=False)
    verified_by = models.ForeignKey('personnel.Employee', on_delete=models.SET_NULL, null=True, blank=True)
    verified_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def save(self, *args, **kwargs):
        # Mọi nơi ghi file_path đều tự có StoredFile tương ứng (giữ nguyên hợp đồng cũ của các điểm ghi)
        if self.file_path and self.stored_file_id is None:
            trip = self.trip
            self.stored_file = register_stored_file(getattr(trip, 'company', None), self.file_path, label=self.uploaded_by_label)
            if kwargs.get('update_fields') is not None:
                kwargs['update_fields'] = list(set(kwargs['update_fields']) | {'stored_file'})
        super().save(*args, **kwargs)

    def __str__(self):
        return f"[{self.get_document_type_display()}] {self.trip.trip_code} - {self.title}"


# Cách ly đa doanh nghiệp cho model con không có cột company (xem core.models.tenant_scope)
TripDocument.tenant_path = 'trip__company'
