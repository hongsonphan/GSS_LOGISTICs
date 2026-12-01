from decimal import Decimal
from django.db import models
from django.conf import settings
from django.utils import timezone
from core.models import CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel

class Department(models.TextChoices):
    ADMIN_ACC = 'ADMIN_ACC', 'Phòng Hành Chính & Kế Toán'
    DISPATCH = 'DISPATCH', 'Phòng Điều Vận'
    SALES = 'SALES', 'Phòng Kinh Doanh'
    MAINTENANCE = 'MAINTENANCE', 'Phòng Bảo Trì Vận Hành'
    CUSTOMS = 'CUSTOMS', 'Phòng Dịch Vụ Hải Quan'
    MANAGEMENT = 'MANAGEMENT', 'Ban Giám Đốc'

    # Tương thích ngược dữ liệu cũ
    FLEET = 'FLEET', 'Đội Xe & Bãi (Bảo Trì Vận Hành)'
    ACCOUNTING = 'ACCOUNTING', 'Kế Toán Tài Chính'
    HR = 'HR', 'Hành Chính Nhân Sự'

class EmployeeRole(models.TextChoices):
    # Cấp Quản Trị
    DIRECTOR = 'DIRECTOR', 'Giám Đốc'

    # 1. Phòng Hành Chính & Kế Toán (2 vị trí)
    LEAD_ADMIN_ACC = 'LEAD_ADMIN_ACC', 'Chuyên viên Phụ trách (HC & Kế toán)'
    STAFF_ADMIN_ACC = 'STAFF_ADMIN_ACC', 'Nhân viên (HC & Kế toán)'

    # 2. Phòng Điều Vận (4 vị trí)
    LEAD_DISPATCH = 'LEAD_DISPATCH', 'Chuyên viên Phụ trách (Điều vận)'
    DISPATCHER = 'DISPATCHER', 'Nhân viên Điều vận'
    DISPATCH_ASST = 'DISPATCH_ASST', 'Nhân viên Hỗ trợ (Điều vận)'
    DRIVER = 'DRIVER', 'Tài xế & Giao nhận'

    # 3. Phòng Kinh Doanh (3 vị trí)
    LEAD_SALES = 'LEAD_SALES', 'Chuyên viên Phụ trách (Kinh doanh)'
    SALESMAN = 'SALESMAN', 'Nhân viên Kinh doanh'
    CSKH = 'CSKH', 'Admin / CSKH'

    # 4. Phòng Bảo Trì Vận Hành (2 vị trí)
    LEAD_MAINT = 'LEAD_MAINT', 'Chuyên viên Phụ trách (Bảo trì vận hành)'
    MECHANIC = 'MECHANIC', 'Nhân viên Bảo trì'

    # 5. Phòng Dịch Vụ Hải Quan (2 vị trí)
    LEAD_CUSTOMS = 'LEAD_CUSTOMS', 'Chuyên viên Phụ trách (Dịch vụ hải quan)'
    CUSTOMS_STAFF = 'CUSTOMS_STAFF', 'Nhân viên xử lý (Hải quan)'

    # 6. Bãi depot (GSS)
    YARD_KEEPER = 'YARD_KEEPER', 'Thủ bãi'

    # Tương thích ngược
    ACCOUNTANT = 'ACCOUNTANT', 'Kế toán viên'

class EmployeeGender(models.TextChoices):
    MALE = 'MALE', 'Nam'
    FEMALE = 'FEMALE', 'Nữ'
    OTHER = 'OTHER', 'Khác'

class Employee(CompanyOwnedModel, TimeStampedModel, SoftDeleteModel):
    """
    Hồ sơ nhân sự toàn diện 360° Green Solutions Supply.
    Định danh, liên hệ, giấy phép lái xe và tài khoản đăng nhập của nhân viên nội bộ.
    """
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='employee')
    code = models.CharField(max_length=20, unique=True, db_index=True) # TX001, DD001, BGD01...
    full_name = models.CharField(max_length=100)
    nickname = models.CharField(max_length=50, blank=True, help_text="Biệt danh hiện trường: BỤI 94, LIBRA, 61S...")
    phone_number = models.CharField(max_length=15, db_index=True)
    zalo_id = models.CharField(max_length=50, blank=True)
    email = models.EmailField(blank=True)
    department = models.CharField(max_length=20, choices=Department.choices, default=Department.FLEET)
    role = models.CharField(max_length=20, choices=EmployeeRole.choices, default=EmployeeRole.DRIVER)

    # Thông tin nhân thân & pháp lý
    gender = models.CharField(max_length=10, choices=EmployeeGender.choices, default=EmployeeGender.MALE)
    date_of_birth = models.DateField(null=True, blank=True)
    national_id = models.CharField(max_length=20, blank=True, db_index=True, help_text="Số CCCD / CMND")
    national_id_date = models.DateField(null=True, blank=True, help_text="Ngày cấp CCCD")
    national_id_place = models.CharField(max_length=150, blank=True, help_text="Nơi cấp CCCD")
    tax_id = models.CharField(max_length=20, blank=True, db_index=True, help_text="Mã số thuế cá nhân")
    insurance_number = models.CharField(max_length=20, blank=True, help_text="Mã số BHXH")
    permanent_address = models.CharField(max_length=255, blank=True, help_text="Địa chỉ thường trú")
    current_address = models.CharField(max_length=255, blank=True, help_text="Chỗ ở hiện nay")

    # Thông tin tài khoản ngân hàng
    bank_account = models.CharField(max_length=50, blank=True, help_text="Số tài khoản nhận lương")
    bank_name = models.CharField(max_length=100, blank=True, help_text="Tên ngân hàng (Vietcombank, MBBank...)")
    bank_branch = models.CharField(max_length=100, blank=True, help_text="Chi nhánh ngân hàng")
    bank_beneficiary = models.CharField(max_length=100, blank=True, help_text="Tên chủ tài khoản")

    # Thông tin việc làm
    join_date = models.DateField(null=True, blank=True, help_text="Ngày bắt đầu làm việc")
    resign_date = models.DateField(null=True, blank=True, help_text="Ngày thôi việc (nếu có)")
    annual_leave_days = models.DecimalField(max_digits=4, decimal_places=1, null=True, blank=True, help_text="Số ngày phép năm riêng của nhân viên; trống = theo cài đặt công ty")

    # Thông tin chuyên môn cho tài xế
    license_number = models.CharField(max_length=50, blank=True, help_text="Số giấy phép lái xe (hạng C, FC)")
    license_expiry = models.DateField(null=True, blank=True, help_text="Hạn giấy phép lái xe")

    # Hồ sơ đính kèm
    avatar = models.FileField(upload_to='personnel/avatars/', blank=True, null=True, help_text="Ảnh chân dung nhân sự")
    signature_image = models.FileField(upload_to='personnel/signatures/', blank=True, null=True, help_text="Chữ ký điện tử / mẫu")

    is_active = models.BooleanField(default=True)
    is_department_head = models.BooleanField(default=False, verbose_name="Trưởng bộ phận / Quản lý", help_text="Đánh dấu là Trưởng phòng / Cấp quản lý bộ phận")
    excluded_permissions = models.ManyToManyField(
        'auth.Permission',
        blank=True,
        related_name='excluded_employees',
        verbose_name="Quyền bị loại trừ khỏi nhóm"
    )

    @classmethod
    def generate_next_code(cls, role=None, department=None):
        """
        Quy tắc sinh mã nhân viên tự động chuẩn hóa BIM LOGISTICS:
        - Toàn bộ CBNV (kể cả BGĐ, VP, TX) đều dùng chung dải mã EMP001, EMP002...
        - Định dạng [EMP][STT_3_CHỮ_SỐ] (tăng dần liên tục n+1, không có dấu gạch).
        - Phân định chức danh Tài xế qua trường thuộc tính role = EmployeeRole.DRIVER.
        """
        import re
        prefix = 'EMP'
        codes = cls.all_objects.filter(code__startswith=prefix).values_list('code', flat=True)
        max_num = 0
        pattern = re.compile(rf"^{re.escape(prefix)}(\d+)$", re.IGNORECASE)
        for c in codes:
            match = pattern.match(c or '')
            if match:
                try:
                    num = int(match.group(1))
                    if num > max_num:
                        max_num = num
                except ValueError:
                    pass
        next_num = max_num + 1
        return f"{prefix}{next_num:03d}"

    def save(self, *args, **kwargs):
        if self.full_name:
            self.full_name = self.full_name.strip().upper()
        if self.nickname:
            self.nickname = self.nickname.strip().upper()
        if not self.code or not str(self.code).strip():
            self.code = self.generate_next_code(self.role, self.department)
        else:
            self.code = str(self.code).strip().upper()
        super().save(*args, **kwargs)

    def delete(self, using=None, keep_parents=False):
        """Giải phóng tài khoản đăng nhập khi xóa mềm nhân sự."""
        if self.user_id:
            self.user = None
            self.save(update_fields=['user'])
        super().delete(using=using, keep_parents=keep_parents)

    class Meta:
        ordering = ['code']

    def __str__(self):
        display_name = f"{self.full_name} ({self.nickname})" if self.nickname else self.full_name
        return f"[{self.code}] {display_name}"

    @property
    def hierarchy_level(self):
        """
        Cấp bậc quản trị nội bộ:
        100: Ban Giám Đốc (DIRECTOR / MANAGEMENT / Superuser)
        50: Trưởng phòng / Quản lý bộ phận (is_department_head hoặc HR)
        20: Chuyên viên / Nhân viên văn phòng
        10: Tài xế hiện trường
        """
        if self.role == EmployeeRole.DIRECTOR or self.department == Department.MANAGEMENT:
            return 100
        if self.is_department_head or self.role in [
            EmployeeRole.LEAD_ADMIN_ACC, EmployeeRole.LEAD_DISPATCH,
            EmployeeRole.LEAD_SALES, EmployeeRole.LEAD_MAINT, EmployeeRole.LEAD_CUSTOMS
        ] or self.department in [Department.ADMIN_ACC, Department.HR]:
            return 50
        if self.role == EmployeeRole.DRIVER:
            return 10
        return 20

    def can_post_news(self):
        """
        Kiểm tra quyền đăng bản tin công ty:
        Chỉ Ban Giám Đốc (100), Hành chính Nhân sự (50) hoặc Trưởng các phòng ban (50) mới được đăng thông báo.
        """
        return self.hierarchy_level >= 50

    def can_assign_task_to(self, target_employee):
        """
        Kiểm tra quyền giao việc theo nguyên tắc cấp trên giao cấp dưới:
        1. Ban Giám Đốc (100): Toàn quyền giao việc cho bất kỳ ai.
        2. Tự giao việc cho chính mình (Self-assignment): Luôn được phép để quản lý to-do cá nhân.
        3. Tuyệt đối không ai được giao việc cho Ban Giám Đốc (trừ chính Giám Đốc).
        4. Trưởng phòng (50):
           - Được giao việc cho nhân viên cấp dưới trong cùng phòng ban (hierarchy_level < 50).
           - Riêng HR (50): Được giao việc tuân thủ hồ sơ cho nhân sự các phòng ban khác.
           - Được gửi đề nghị phối hợp công việc ngang hàng cho Trưởng phòng khác (hierarchy_level == 50).
        5. Nhân viên chuyên viên thường (20): Chỉ được tự tạo việc cho chính bản thân mình, không được giao việc cho cấp trên hay đồng nghiệp.
        """
        if not target_employee:
            return True
        if self.id == target_employee.id:
            return True
        if self.hierarchy_level >= 100:
            return True
        if target_employee.hierarchy_level >= 100:
            return False
        if self.hierarchy_level >= 50:
            if self.department == Department.HR:
                return True
            if target_employee.department == self.department and target_employee.hierarchy_level < self.hierarchy_level:
                return True
            if target_employee.hierarchy_level == 50:
                return True
            return False
        return False

    @property
    def active_department(self):
        return self.department

    @property
    def active_role(self):
        return self.role

    @property
    def active_job_title(self):
        return self.get_role_display()


class DependentRelationship(models.TextChoices):
    CHILD = 'CHILD', 'Con'
    SPOUSE = 'SPOUSE', 'Vợ / Chồng'
    FATHER = 'FATHER', 'Cha'
    MOTHER = 'MOTHER', 'Mẹ'
    OTHER = 'OTHER', 'Khác'


class EmployeeDependent(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Người phụ thuộc đăng ký giảm trừ gia cảnh thuế TNCN. Chỉ xoá mềm; `end_date` để trống = chưa kết thúc."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name='dependents')
    full_name = models.CharField(max_length=100)
    relationship = models.CharField(max_length=10, choices=DependentRelationship.choices, default=DependentRelationship.CHILD)
    national_id = models.CharField(max_length=20, blank=True, help_text="CCCD hoặc số giấy khai sinh")
    date_of_birth = models.DateField(null=True, blank=True)
    tax_id = models.CharField(max_length=20, blank=True, help_text="Mã số thuế người phụ thuộc")
    start_date = models.DateField(help_text="Tháng bắt đầu tính giảm trừ")
    end_date = models.DateField(null=True, blank=True, help_text="Tháng kết thúc giảm trừ; trống = chưa kết thúc")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-start_date', 'full_name']

    def __str__(self):
        return f"{self.full_name} ({self.get_relationship_display()}) - {self.employee.code}"

    def save(self, *args, **kwargs):
        if self.full_name:
            self.full_name = self.full_name.strip().upper()
        super().save(*args, **kwargs)


# ==============================================================================
# H5 – NGHỈ PHÉP, TUYỂN DỤNG, TÀI SẢN CẤP PHÁT
# ==============================================================================

class LeaveType(models.TextChoices):
    ANNUAL = 'ANNUAL', 'Phép năm'
    SICK = 'SICK', 'Nghỉ ốm'
    UNPAID = 'UNPAID', 'Nghỉ không lương'
    MATERNITY = 'MATERNITY', 'Thai sản'
    PERSONAL = 'PERSONAL', 'Việc riêng có lương (cưới, hiếu, hỉ)'
    OTHER = 'OTHER', 'Khác'


class LeaveStatus(models.TextChoices):
    PENDING = 'PENDING', 'Chờ duyệt'
    APPROVED = 'APPROVED', 'Đã duyệt'
    REJECTED = 'REJECTED', 'Từ chối'
    CANCELLED = 'CANCELLED', 'Đã huỷ'


class LeaveRequest(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Đơn xin nghỉ. Trạng thái chỉ đổi qua `apps.personnel.hr_service` (duyệt / từ chối / huỷ)."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='leave_requests')
    leave_type = models.CharField(max_length=12, choices=LeaveType.choices, default=LeaveType.ANNUAL)
    start_date = models.DateField()
    end_date = models.DateField()
    half_day = models.BooleanField(default=False, help_text="Nghỉ nửa ngày (chỉ khi start = end)")
    days = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal('1.0'), help_text="Số ngày nghỉ, do hệ thống tính")
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=LeaveStatus.choices, default=LeaveStatus.PENDING, db_index=True)
    reviewed_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-start_date', '-created_at']

    def __str__(self):
        return f"{self.employee.code} {self.start_date}→{self.end_date} ({self.get_status_display()})"


class JobOpeningStatus(models.TextChoices):
    OPEN = 'OPEN', 'Đang tuyển'
    ON_HOLD = 'ON_HOLD', 'Tạm dừng'
    CLOSED = 'CLOSED', 'Đã đóng'


class JobOpening(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Vị trí tuyển dụng."""
    title = models.CharField(max_length=150)
    department = models.CharField(max_length=20, choices=Department.choices, default=Department.DISPATCH)
    headcount = models.PositiveSmallIntegerField(default=1, help_text="Số lượng cần tuyển")
    status = models.CharField(max_length=10, choices=JobOpeningStatus.choices, default=JobOpeningStatus.OPEN, db_index=True)
    description = models.TextField(blank=True)
    opened_date = models.DateField(default=timezone.localdate)
    closed_date = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ['-opened_date', 'title']

    def __str__(self):
        return self.title


class CandidateStage(models.TextChoices):
    NEW = 'NEW', 'Mới nhận'
    SCREENING = 'SCREENING', 'Sơ loại'
    INTERVIEW = 'INTERVIEW', 'Phỏng vấn'
    OFFER = 'OFFER', 'Đề nghị nhận việc'
    HIRED = 'HIRED', 'Đã nhận việc'
    REJECTED = 'REJECTED', 'Loại'


class Candidate(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Ứng viên của một vị trí. Dữ liệu cá nhân: chỉ người có quyền Tuyển dụng được xem."""
    opening = models.ForeignKey(JobOpening, on_delete=models.PROTECT, related_name='candidates')
    full_name = models.CharField(max_length=100)
    phone_number = models.CharField(max_length=15, blank=True)
    email = models.EmailField(blank=True)
    source = models.CharField(max_length=60, blank=True, help_text="Nguồn: Zalo, giới thiệu, website...")
    stage = models.CharField(max_length=10, choices=CandidateStage.choices, default=CandidateStage.NEW, db_index=True)
    interview_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    hired_employee = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                       help_text="Hồ sơ nhân sự đã tạo khi nhận việc (liên kết tay)")

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.full_name} – {self.opening.title}"


class AssetCategory(models.TextChoices):
    LAPTOP = 'LAPTOP', 'Máy tính'
    PHONE = 'PHONE', 'Điện thoại / SIM'
    UNIFORM = 'UNIFORM', 'Đồng phục / BHLĐ'
    KEY = 'KEY', 'Chìa khoá / thẻ'
    OTHER = 'OTHER', 'Khác'


class AssetStatus(models.TextChoices):
    IN_STOCK = 'IN_STOCK', 'Trong kho'
    ASSIGNED = 'ASSIGNED', 'Đang cấp phát'
    LOST = 'LOST', 'Mất / hỏng'
    RETIRED = 'RETIRED', 'Thanh lý'


class CompanyAsset(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Tài sản cấp phát cho nhân viên. Trạng thái đổi qua `hr_service.assign_asset / return_asset`."""
    code = models.CharField(max_length=20, db_index=True)
    name = models.CharField(max_length=150)
    category = models.CharField(max_length=10, choices=AssetCategory.choices, default=AssetCategory.OTHER)
    serial = models.CharField(max_length=80, blank=True)
    value = models.DecimalField(max_digits=12, decimal_places=0, default=0, help_text="Giá trị ghi sổ (đ), để tham khảo")
    status = models.CharField(max_length=10, choices=AssetStatus.choices, default=AssetStatus.IN_STOCK, db_index=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['code']
        constraints = [models.UniqueConstraint(fields=['company', 'code'], name='uniq_asset_company_code')]

    def __str__(self):
        return f"[{self.code}] {self.name}"

    @classmethod
    def next_code(cls):
        import re
        mx = 0
        for c in cls.all_objects.filter(code__startswith='TS').values_list('code', flat=True):
            m = re.match(r'^TS(\d+)$', c or '')
            if m:
                mx = max(mx, int(m.group(1)))
        return f"TS{mx + 1:04d}"

    def save(self, *args, **kwargs):
        if not self.code or not str(self.code).strip():
            self.code = self.next_code()
        else:
            self.code = str(self.code).strip().upper()
        super().save(*args, **kwargs)


class AssetAssignment(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Lịch sử cấp phát / thu hồi. `returned_date` trống = đang giữ."""
    asset = models.ForeignKey(CompanyAsset, on_delete=models.PROTECT, related_name='assignments')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='asset_assignments')
    assigned_date = models.DateField(default=timezone.localdate)
    returned_date = models.DateField(null=True, blank=True)
    condition_out = models.CharField(max_length=255, blank=True)
    condition_in = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-assigned_date', '-created_at']


# ==============================================================================
# H2–H4 – HỢP ĐỒNG LAO ĐỘNG, CHẤM CÔNG, CHÍNH SÁCH & BẢNG LƯƠNG
# ==============================================================================

class HRSettings(CompanyOwnedModel, TimeStampedModel):
    """Cài đặt nhân sự theo công ty (mỗi công ty một dòng)."""
    annual_leave_days = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal('12.0'),
                                            help_text="Số ngày phép năm mặc định mỗi nhân viên (cài đặt chủ động)")

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company'], name='uniq_hr_settings_company')]


class ContractType(models.TextChoices):
    PROBATION = 'PROBATION', 'Thử việc'
    DEFINITE_TERM = 'DEFINITE_TERM', 'Xác định thời hạn'
    INDEFINITE_TERM = 'INDEFINITE_TERM', 'Không xác định thời hạn'
    SEASONAL = 'SEASONAL', 'Thời vụ / Khoán việc'


class ContractStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Dự thảo'
    ACTIVE = 'ACTIVE', 'Đang hiệu lực'
    TERMINATED = 'TERMINATED', 'Đã chấm dứt'


class TaxResidentType(models.TextChoices):
    RESIDENT = 'RESIDENT', 'Cư trú (biểu lũy tiến)'
    CASUAL_10 = 'CASUAL_10', 'Vãng lai / thời vụ (khấu trừ 10%)'
    NON_RESIDENT = 'NON_RESIDENT', 'Không cư trú (khấu trừ 20%)'


class LaborContract(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Hợp đồng lao động. Hợp đồng đang hiệu lực KHÔNG sửa điều khoản kinh tế: dùng phụ lục (xem contracts.py)."""
    contract_number = models.CharField(max_length=40, db_index=True)
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='contracts')
    contract_type = models.CharField(max_length=20, choices=ContractType.choices, default=ContractType.DEFINITE_TERM)
    status = models.CharField(max_length=12, choices=ContractStatus.choices, default=ContractStatus.DRAFT, db_index=True)
    job_title = models.CharField(max_length=100, blank=True)
    working_address = models.CharField(max_length=255, blank=True)
    sign_date = models.DateField(default=timezone.localdate)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True, help_text="Trống nếu không xác định thời hạn")
    base_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0, help_text="Lương chính theo hợp đồng")
    insurance_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0, help_text="Lương đóng BHXH (0 = lấy lương chính)")
    allowance_amount = models.DecimalField(max_digits=12, decimal_places=0, default=0, help_text="Phụ cấp cố định, chịu thuế")
    subsidy_amount = models.DecimalField(max_digits=12, decimal_places=0, default=0, help_text="Trợ cấp / hỗ trợ KHÔNG chịu thuế TNCN")
    probation_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('100.00'), help_text="% lương được hưởng (thử việc: thường 85)")
    is_social_insurance = models.BooleanField(default=True)
    is_taxable = models.BooleanField(default=True)
    is_union_member = models.BooleanField(default=False)
    tax_resident_type = models.CharField(max_length=14, choices=TaxResidentType.choices, default=TaxResidentType.RESIDENT)
    terminated_date = models.DateField(null=True, blank=True)
    termination_reason = models.CharField(max_length=255, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-start_date', '-created_at']
        constraints = [models.UniqueConstraint(fields=['company', 'contract_number'], name='uniq_contract_company_number')]

    def __str__(self):
        return f"{self.contract_number} – {self.employee.code}"


class ContractAppendix(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Phụ lục điều chỉnh điều khoản của hợp đồng từ `effective_date`. Trường để trống = giữ nguyên."""
    contract = models.ForeignKey(LaborContract, on_delete=models.PROTECT, related_name='appendices')
    appendix_number = models.CharField(max_length=60, db_index=True)
    effective_date = models.DateField()
    new_end_date = models.DateField(null=True, blank=True, help_text="Gia hạn / đổi ngày hết hạn")
    new_job_title = models.CharField(max_length=100, blank=True)
    new_base_salary = models.DecimalField(max_digits=12, decimal_places=0, null=True, blank=True)
    new_insurance_salary = models.DecimalField(max_digits=12, decimal_places=0, null=True, blank=True)
    new_allowance_amount = models.DecimalField(max_digits=12, decimal_places=0, null=True, blank=True)
    new_subsidy_amount = models.DecimalField(max_digits=12, decimal_places=0, null=True, blank=True)
    new_probation_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    change_summary = models.TextField()

    class Meta:
        ordering = ['effective_date', 'created_at']
        constraints = [models.UniqueConstraint(fields=['company', 'appendix_number'], name='uniq_appendix_company_number')]

    def __str__(self):
        return self.appendix_number


class DailyAttendance(CompanyOwnedModel, TimeStampedModel):
    """Chấm công theo ngày (ký hiệu X, X/2, CT, P, L, Ro, Om – xem attendance.py). Mỗi người một dòng mỗi ngày."""
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='daily_attendances')
    work_date = models.DateField(db_index=True)
    code = models.CharField(max_length=6)
    overtime_hours = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal('0.0'))
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['work_date', 'employee__code']
        constraints = [models.UniqueConstraint(fields=['employee', 'work_date'], name='uniq_attendance_employee_day')]


class PayrollPolicy(CompanyOwnedModel, PublicIdModel, TimeStampedModel):
    """Chính sách lương có hiệu lực từ `effective_date` (giảm trừ gia cảnh, tỷ lệ bảo hiểm, ngày công chuẩn...).
    Chính sách mặc định tạo sẵn ở trạng thái CHƯA XÁC NHẬN: kế toán phải đối chiếu quy định hiện hành rồi xác nhận
    trước khi chốt sổ bảng lương."""
    name = models.CharField(max_length=120)
    effective_date = models.DateField()
    standard_days = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal('26.0'))
    personal_relief = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    dependent_relief = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    max_insurance_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0, help_text="Trần lương đóng BHXH")
    bhxh_employee = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('0.0800'))
    bhyt_employee = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('0.0150'))
    bhtn_employee = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('0.0100'))
    union_employee = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('0.0100'))
    bhxh_employer = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('0.1750'))
    bhyt_employer = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('0.0300'))
    bhtn_employer = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('0.0100'))
    union_employer = models.DecimalField(max_digits=6, decimal_places=4, default=Decimal('0.0200'))
    overtime_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=Decimal('1.50'))
    casual_rate = models.DecimalField(max_digits=5, decimal_places=4, default=Decimal('0.1000'))
    casual_threshold = models.DecimalField(max_digits=12, decimal_places=0, default=2000000)
    non_resident_rate = models.DecimalField(max_digits=5, decimal_places=4, default=Decimal('0.2000'))
    legal_basis = models.TextField(blank=True)
    is_confirmed = models.BooleanField(default=False)
    confirmed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-effective_date']
        constraints = [models.UniqueConstraint(fields=['company', 'effective_date'], name='uniq_payroll_policy_company_date')]

    def __str__(self):
        return f"{self.name} (từ {self.effective_date})"


class TaxBracket(CompanyOwnedModel, TimeStampedModel):
    """Bậc thuế TNCN lũy tiến từng phần của một chính sách. `upper_bound` trống = bậc cuối (không giới hạn)."""
    policy = models.ForeignKey(PayrollPolicy, on_delete=models.CASCADE, related_name='brackets')
    level = models.PositiveSmallIntegerField()
    upper_bound = models.DecimalField(max_digits=14, decimal_places=0, null=True, blank=True)
    rate = models.DecimalField(max_digits=5, decimal_places=4)

    class Meta:
        ordering = ['policy_id', 'level']
        constraints = [models.UniqueConstraint(fields=['policy', 'level'], name='uniq_bracket_policy_level')]


class PayrollStatus(models.TextChoices):
    DRAFT = 'DRAFT', 'Dự thảo'
    REVIEWED = 'REVIEWED', 'Đã kiểm tra'
    LOCKED = 'LOCKED', 'Đã chốt sổ'
    PAID = 'PAID', 'Đã chi trả'


class PayrollPeriod(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Kỳ lương theo tháng. Trạng thái chỉ đổi qua `payroll.py`; tổng kỳ = tổng các phiếu lương (không nhập tay)."""
    period_code = models.CharField(max_length=7, help_text="YYYY-MM")
    name = models.CharField(max_length=100)
    from_date = models.DateField()
    to_date = models.DateField()
    status = models.CharField(max_length=10, choices=PayrollStatus.choices, default=PayrollStatus.DRAFT, db_index=True)
    policy = models.ForeignKey(PayrollPolicy, on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    total_employees = models.PositiveIntegerField(default=0)
    total_gross = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total_insurance_employee = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total_union_employee = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total_insurance_employer = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total_union_employer = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total_pit = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total_deductions = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    total_net = models.DecimalField(max_digits=15, decimal_places=0, default=0)
    locked_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateField(null=True, blank=True)
    payment_method = models.CharField(max_length=14, blank=True, help_text="BANK_TRANSFER hoặc CASH")
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ['-from_date']
        constraints = [models.UniqueConstraint(fields=['company', 'period_code'], name='uniq_payroll_period_company_code')]

    def __str__(self):
        return f"{self.period_code} ({self.get_status_display()})"


class PayrollSlip(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Phiếu lương một người trong một kỳ. Mọi số do `payroll.compute_slip` tính; không sửa tay."""
    period = models.ForeignKey(PayrollPeriod, on_delete=models.PROTECT, related_name='slips')
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name='payroll_slips')
    contract = models.ForeignKey(LaborContract, on_delete=models.PROTECT, null=True, blank=True, related_name='payroll_slips')
    # ảnh chụp tại thời điểm tính
    employee_code = models.CharField(max_length=20)
    employee_name = models.CharField(max_length=100)
    department = models.CharField(max_length=20, blank=True)
    role = models.CharField(max_length=20, blank=True)
    bank_account = models.CharField(max_length=50, blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_beneficiary = models.CharField(max_length=100, blank=True)
    # điều khoản áp dụng
    base_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    insurance_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    allowance_amount = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    subsidy_amount = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    probation_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('100.00'))
    is_social_insurance = models.BooleanField(default=True)
    is_taxable = models.BooleanField(default=True)
    is_union_member = models.BooleanField(default=False)
    tax_resident_type = models.CharField(max_length=14, default='RESIDENT')
    # công
    standard_days = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal('26.0'))
    paid_days = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal('0.0'))
    overtime_hours = models.DecimalField(max_digits=5, decimal_places=1, default=Decimal('0.0'))
    # thu nhập
    time_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    overtime_pay = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    extra_earnings = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    gross_income = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    # bảo hiểm, công đoàn
    insurance_base = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    bhxh_employee = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    bhyt_employee = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    bhtn_employee = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    union_employee = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    bhxh_employer = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    bhyt_employer = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    bhtn_employer = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    union_employer = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    # thuế TNCN
    dependents_count = models.PositiveSmallIntegerField(default=0)
    personal_relief_amount = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    dependent_relief_amount = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    exempt_income = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    taxable_income = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    pit_amount = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    # khấu trừ và thực lĩnh
    advance_deductions = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    other_deductions = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    net_salary = models.DecimalField(max_digits=12, decimal_places=0, default=0)
    warnings = models.JSONField(default=list, blank=True)
    # chi trả
    is_paid = models.BooleanField(default=False)
    payment_date = models.DateField(null=True, blank=True)
    payment_method = models.CharField(max_length=14, blank=True)

    class Meta:
        ordering = ['employee_code']
        constraints = [models.UniqueConstraint(fields=['period', 'employee'], name='uniq_slip_period_employee')]

    def __str__(self):
        return f"{self.period.period_code} {self.employee_code}"


class SlipLineKind(models.TextChoices):
    EARNING = 'EARNING', 'Khoản cộng'
    ADVANCE = 'ADVANCE', 'Hoàn tạm ứng'
    DEDUCTION = 'DEDUCTION', 'Khoản trừ khác'


class PayrollSlipLine(CompanyOwnedModel, PublicIdModel, TimeStampedModel, SoftDeleteModel):
    """Khoản điều chỉnh thủ công trên phiếu lương (thưởng, phụ cấp tháng, hoàn tạm ứng, phạt...). Chỉ sửa khi kỳ còn DỰ THẢO."""
    slip = models.ForeignKey(PayrollSlip, on_delete=models.PROTECT, related_name='lines')
    kind = models.CharField(max_length=10, choices=SlipLineKind.choices)
    name = models.CharField(max_length=120)
    amount = models.DecimalField(max_digits=12, decimal_places=0)
    non_taxable_amount = models.DecimalField(max_digits=12, decimal_places=0, default=0, help_text="Phần không chịu thuế (chỉ khoản cộng)")

    class Meta:
        ordering = ['created_at']
