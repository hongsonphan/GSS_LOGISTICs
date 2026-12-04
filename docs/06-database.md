# CƠ SỞ DỮ LIỆU GSS TMS

> Gộp từ sơ đồ hiện hành sau GĐ0 (Phần A) và danh mục bảng chuẩn hóa của GSS TMS (Phần B) trên nền tảng PostgreSQL 16 (Port 5436 Local / Port 5438 QA Test). Tuyệt đối cấm SQLite.
> Phần A là nguồn đúng; phần B mô tả chi tiết danh mục bảng đã rà soát đồng bộ cho GSS.

## A. Sơ đồ dữ liệu hiện hành

Sơ đồ dưới bám theo §4 của đặc tả, ghi tên model thật trong mã. Các cột chung không vẽ lại:
`company` (đa doanh nghiệp + RLS), `created_at` / `updated_at`, `is_deleted` (xoá mềm), `public_id` (UUIDv7, ở các bảng lộ ra ngoài).

```mermaid
erDiagram
    Company ||--o{ Party : "sở hữu"
    Party ||--o{ RateCard : "bảng giá bán (khách) / mua (nhà xe)"
    RateCard ||--o{ RateLine : ""
    ChargeCode ||--o{ RateLine : ""
    Party ||--o{ SubcontractorDriver : "tài xế của nhà xe"
    Party ||--o{ Vehicle : "xe của nhà xe"
    Party ||--o{ BookingOrder : "khách hàng"
    BillOfLading ||--o{ BillOfLading : "MBL có nhiều HBL"
    Party ||--o{ BillOfLading : "hãng phát hành"
    BillOfLading ||--o{ BookingOrder : "vận đơn của đơn"
    BookingOrder ||--o{ CustomsDeclarationRef : "tờ khai"
    BookingOrder ||--o{ BookingContainer : "danh sách cont (Equipment)"
    BookingOrder ||--o{ BookingVendorAllocation : "phân bổ nhà xe"
    Party ||--o{ BookingVendorAllocation : "nhà xe"
    BookingVendorAllocation ||--o{ DispatchTrip : "dòng nhà xe khai"
    BookingContainer |o--o| DispatchTrip : "1 cont = 1 chuyến"
    BookingOrder ||--o{ DispatchTrip : "TransportJob"
    DispatchTrip ||--o{ Leg : "chặng"
    TruckRun ||--o{ Leg : "lượt xe (<= 2 TEU)"
    RouteTemplate ||..o{ Leg : "sinh chặng"
    DispatchTrip ||--o{ TrackingEventLog : "mốc (chỉ ghi thêm)"
    DispatchTrip ||--o{ TripDocument : "chứng từ (EXIF, GPS, bản gốc)"
    DispatchTrip ||--o{ JobCharge : "dòng bán / mua (JobCost)"
    DispatchTrip ||--o{ CostClaim : "chi hộ tài xế khai"
    CostClaim ||--o| EInvoice : "hoá đơn"
    JobCharge }o--o{ StatementLine : ""
    Statement ||--o{ StatementLine : "bảng kê khách / nhà xe"
    Statement ||--o| JournalEntry : "bút toán khi chốt"
    BookingOrder ||--o{ DeliveryNote : "phiếu giao hàng theo điểm giao"
    Yard ||--o{ DepotContainerMovement : "gate-in / gate-out bãi"
```

### Ánh xạ khái niệm đặc tả → model

| Đặc tả §4 | Model | Ghi chú |
| :-- | :-- | :-- |
| Party | `master_data.Party` | một bảng, cờ vai trò; proxy `Customer`, `Subcontractor`, `ShippingLine` |
| Location, ContainerType, FreeTimeRule, DeliveryNoteTemplate | `master_data.Location`, `master_data.ContainerType`, `gss.FreeTimeRule`, `customers.PodTemplate` | |
| Vehicle / Chassis / Driver | `fleet.Vehicle`, `fleet.Trailer`, `master_data.SubcontractorDriver` | |
| ChargeCode, RateCard, RateLine | `gss.ChargeCode`, `gss.RateCard`, `gss.RateLine` | |
| BillOfLading (MBL ◄ HBL) | `gss.BillOfLading` | đồng bộ từ số MBL/HBL của đơn |
| Shipment | `customers.BookingOrder` | |
| CustomsDeclaration | `gss.CustomsDeclarationRef` | |
| Equipment | `gss.BookingContainer` | |
| TransportJob | `dispatch.DispatchTrip` | máy 7 bước GSS ở `step_status` |
| Leg, TruckRun, RouteTemplate | `gss.Leg`, `gss.TruckRun`, `gss.RouteTemplate` | |
| VendorAllocation, AccessGrant | `dispatch.BookingVendorAllocation` | token băm, hạn, thu hồi, khoá |
| TrackingEvent | `core.TrackingEventLog` | |
| StoredFile / DocumentLink | `documents.StoredFile` + `documents.TripDocument` (liên kết chuyến, + `capture_meta`) | đã tách bảng (GĐ1); tên chuẩn đặt khi lưu (`apps/gss/docs.py`) |
| GateTransaction | `depot_yard.DepotContainerMovement` | mỗi cont một lượt vào bãi chưa đóng |
| CostItem, EInvoice, JobCharge / JobCost, Statement, DeliveryNote | `gss.CostClaim`, `gss.EInvoice`, `gss.JobCharge` / proxy `gss.JobCost`, `gss.Statement`, `gss.DeliveryNote` | |
| Ledger | `ledger.*` | nguồn bút toán: chuyến, chi phí, hoá đơn, bảng kê |

### Chưa tách theo đặc tả (ghi nhận)

- `DispatchTrip` vẫn là tên model của TransportJob và còn các cột của mô hình chuyến cũ (máy trạng thái `status` 11 bước
  được giữ đồng bộ từ `step_status` cho báo cáo/sổ cái cũ).
- `JobCost` là proxy (cùng bảng với JobCharge, `side='BUY'`), chưa phải bảng riêng.
- Chưa có `StoredFile` / `FileDerivative` / `DocumentLink` tách bảng; `CargoItem` / `Stop` / `DeliveryDrop` (GĐ4, hàng lẻ).

---

## B. Phụ lục – danh mục bảng chuẩn hóa GSS TMS

### Data Layer Architecture & Relational Entity-Relationship Specification

> **Phiên bản:** v4.8.0 | **Cập nhật lần cuối:** 26/11/2026  
> **Hệ quản trị CSDL:** PostgreSQL 16 (Port 5436 Local / Port 5438 QA Test)  
> **Mô hình ORM:** Django 5.2 ORM • Modular Monolith Architecture • RLS Multi-Tenant  
> **Tiêu chuẩn:** ISO/IEC/IEEE 42010 & Arc42 Section 8 (Data & Persistence Concept)

---

### 1. SƠ ĐỒ THỰC THỂ QUAN HỆ CỐT LÕI (CORE DOMAIN ERD)

```mermaid
erDiagram
    Customer ||--o{ BookingOrder : places
    Customer ||--o{ DispatchTrip : bills
    BookingOrder ||--o{ DispatchTrip : generates
    DispatchTrip ||--o{ TripExpense : incurs
    DispatchTrip ||--o{ TripTimelineItem : tracks
    DispatchTrip ||--o{ TripDocument : stores
    DispatchTrip ||--o{ TripException : reports
    
    Vehicle ||--o{ DispatchTrip : assigns
    Trailer ||--o{ DispatchTrip : attaches
    Employee ||--o{ DispatchTrip : drives
    Employee ||--o{ DriverTripAdvance : receives
    
    DispatcherAdvanceFund ||--o{ DriverTripAdvance : allocates
    ExpenseItem ||--o{ TripExpense : categorizes
    Location ||--o{ DispatchTrip : routes
    Subcontractor ||--o{ DispatchTrip : subcontracts
    Subcontractor ||--o{ Vehicle : supplies
```

---

### 2. NGUYÊN TẮC THIẾT KẾ CỐT LÕI

1. **Kế thừa Chuẩn mực:**
   - Mọi model kế thừa `TimeStampedModel` (`created_at`, `updated_at`).
   - Mọi model giao dịch, chứng từ kế thừa `SoftDeleteModel` (`is_deleted=True`, `deleted_at`).
2. **Nguyên tắc No Hard-Delete (Bảo vệ tính toàn vẹn pháp lý):**
   - Không cho phép gọi `.delete()` cứng trên dữ liệu vận đơn, chuyến xe và chi phí.
   - Khi xóa, hệ thống chuyển `is_deleted = True` và lưu vết thời gian.
3. **Bảo vệ Khóa ngoại an toàn (`on_delete=models.PROTECT`):**
   - Các bảng Khách hàng (`Customer`), Tài xế (`Employee`), Xe (`Vehicle`), Chuyến xe (`DispatchTrip`) liên kết với nhau bằng `PROTECT` để chống xóa dây chuyền gây mất dấu vết chứng từ.
4. **Denormalization via Signals (Tối ưu hiệu năng & Chống N+1):**
   - Các trường P&L chuyến (`cached_revenue`, `cached_expense`, `cached_profit`, `cached_margin_percent`) được tính toán và lưu trực tiếp trên bảng `DispatchTrip` mỗi khi chi phí phát sinh được duyệt.
5. **Đánh Index chính xác:**
   - Đánh chỉ mục kép và đơn trên các trường: `trip_code`, `container_number`, `booking_or_bill`, `license_plate`, `status`, `created_at`.

---

### 3. DANH MỤC CÁC PHÂN HỆ & BẢNG DỮ LIỆU (25 MODELS TRÊN 9 PHÂN HỆ)

#### A. Phân hệ Nền tảng (`core`)
- `core.TrackingEventLog`: Lưu chuỗi sự kiện bất biến (Event Sourcing) cho mọi thay đổi trạng thái, tọa độ GPS và thao tác của điều độ/tài xế.

#### B. Phân hệ Nhân sự & Tiền lương (`apps/personnel`)
- `personnel.Employee`: Quản lý hồ sơ nhân thân cá nhân 360° (độc lập với công ty), CCCD, MST cá nhân, số sổ BHXH, tài khoản ngân hàng chi lương, thông tin GPLX hạng C/FC/FE, người phụ thuộc giảm trừ gia cảnh. Tích hợp các Helper Properties tự động kế thừa chế độ kinh tế từ HĐLĐ hiện hành (`active_contract`).
- `personnel.EmployeeDependent`: Người phụ thuộc đăng ký giảm trừ gia cảnh thuế TNCN theo quy định (Nghị quyết 110/2025/UBTVQH15: 6.2tr/người/tháng).
- `personnel.LeaveRequest` / `JobOpening` / `Candidate` / `CompanyAsset` / `AssetAssignment` (H5, 01/12/2026): đều có `company` + `public_id` + xoá mềm; `CompanyAsset.code` duy nhất theo `(company, code)`; đơn nghỉ, ứng viên, tài sản đổi trạng thái chỉ qua `apps/personnel/hr_service.py`. `EmployeeDependent` nay có `company`, `public_id`, quan hệ dạng lựa chọn (Con, Vợ/Chồng, Cha, Mẹ, Khác).
- `personnel.LaborContract` / `ContractAppendix` / `DailyAttendance` / `HRSettings` / `PayrollPolicy` / `TaxBracket` / `PayrollPeriod` / `PayrollSlip` / `PayrollSlipLine` (H2–H4, 01/12/2026): đều có `company` (RLS), mã duy nhất theo công ty (`contract_number`, `appendix_number`, `period_code`, `(policy, level)`, `effective_date`); `PayrollSlip` lưu ảnh chụp điều khoản, công và mọi số tiền tại lúc tính; tổng của `PayrollPeriod` luôn bằng tổng các phiếu (`payroll.refresh_totals`). Hợp đồng, phụ lục, kỳ lương, phiếu, khoản điều chỉnh: xoá mềm; `DailyAttendance` có nhật ký kiểm toán và bị khoá khi tháng đã chốt lương. Hạch toán: nguồn sổ cái `payroll_accrual` và `payroll_payment` (một bút toán mỗi kỳ, ghi lại được an toàn).
- `personnel.LaborContract`: Hợp đồng lao động chuẩn GSS (Thử việc, Xác định thời hạn, Không xác định thời hạn, Thời vụ), lưu trữ các cam kết kinh tế: Lương CB, Lương BHXH, Phụ cấp cố định, Trợ cấp phúc lợi, Tổng thu nhập HĐ, Tỷ lệ hưởng lương %, Cờ tham gia BHXH (`is_social_insurance_participant`), Tính thuế TNCN (`is_taxable`), Đoàn viên Công đoàn (`is_union_member`), Phân loại cư trú thuế TNCN (`tax_resident_type`).
- `personnel.ContractAppendix`: Phụ lục hợp đồng lao động điều chỉnh mức lương chính, lương BHXH, phụ cấp, trợ cấp, phòng ban và chức vụ mới.
- `personnel.TaxBracket`: Biểu thuế TNCN lũy tiến từng phần (hỗ trợ Luật 109/2025/QH15 Biểu thuế 5 bậc từ 2026 và 7 bậc truyền thống) kèm số trừ nhanh chuẩn pháp luật Việt Nam.
- `personnel.SalaryDeductionRate`: Tỷ lệ trích nộp bảo hiểm bắt buộc và công đoàn (NLĐ: BHXH 8%, BHYT 1.5%, BHTN 1%, Đoàn phí 1%; Doanh nghiệp: BHXH 17.5%, BHYT 3%, BHTN 1%, KPCĐ 2%).
- `personnel.PayrollPolicyConfig`: Tham số giảm trừ gia cảnh (bản thân 15.5tr theo NQ 110/2025, NPT 6.2tr), ngày công chuẩn (26 ngày), trần đóng BHXH (50.8tr).
- `personnel.PayrollPeriod`: Kỳ tính lương hàng tháng (`YYYY-MM`), vòng đời 4 bước (`DRAFT ➔ REVIEWED ➔ LOCKED ➔ PAID`), liên thông Sổ Quỹ `CashTransaction`.
- `personnel.PayrollSlip`: Phiếu lương cá nhân chi tiết theo động cơ Hybrid Payroll kết nối HĐLĐ hiện hành (Lương thời gian theo tỷ lệ HĐ, Lương sản lượng chuyến `DispatchTrip`, Lương cắt kéo, Neo xe, Thưởng dầu, Phụ cấp HĐ, Trợ cấp HĐ, BHXH 10.5%, Đoàn phí CĐ 1%, Thuế TNCN đa chế độ, Khấu trừ tạm ứng `DriverTripAdvance`, Thực lĩnh Net).

#### C. Phân hệ Quản lý Đội xe (`apps/fleet`)
- `fleet.Vehicle`: Quản lý đầu kéo, xe tải 10T, xe tải 2T. Hỗ trợ phân định xe nội bộ công ty GSS và xe đối tác 3PL/thầu phụ qua trường `subcontractor` (ForeignKey tới `master_data.Subcontractor`, `null=True, blank=True`). Lưu trữ thông tin đăng kiểm (`registration_expiry`, hỗ trợ nullable đối với xe ngoài), định kỳ bảo trì (`next_maintenance_date`), tài xế chỉ định, trạng thái hoạt động (`ACTIVE`, `IDLE`, `MAINTENANCE`).
- `fleet.Trailer`: Quản lý sơ-mi rơ-moóc 40ft, moóc cổ cò, moóc xương.

#### D. Phân hệ Danh mục Dùng chung (`apps/master_data`)
- `master_data.Subcontractor`: Danh mục đối tác vận tải 3PL / thầu phụ / nhà xe ngoài, gara sửa chữa và nhà cung cấp vật tư (`partner_type`: CARRIER, GARAGE, SUPPLIER; mã số, tên viết tắt `short_name`, tên pháp nhân, MST, số điện thoại, địa chỉ công ty `address`, người liên hệ, tài khoản ngân hàng, cờ kích hoạt).
- `master_data.SubcontractorDriver`: Danh bạ tài xế thuộc đối tác 3PL (`subcontractor`, `full_name`, `phone`, `license_number`, `is_active`, `notes`). Quản lý tập trung theo pháp nhân đối tác vận tải, cách ly tuyệt đối khỏi nhân sự nội bộ `personnel.Employee`.
- `master_data.Location`: Danh mục cảng biển, ICD, Depot bãi rỗng và Kho nhà máy khách hàng chuẩn hóa (`LocationType`: PORT, ICD, DEPOT, WAREHOUSE, YARD).
- `master_data.ContainerType`: Quy cách container và thùng xe tải (20DC, 40HC, 45G1...), chuẩn hóa hệ số TEU, CBM và tải trọng payload kg.
- `master_data.ExpenseItem`: Danh mục động các khoản mục chi phí phát sinh hiện trường (`ExpenseCategoryGroup`: LIFT_ON, LIFT_OFF, TOLL, DEPOSIT, WEIGHING, LABOR, EINVOICE, OTHER).
- `master_data.DriverSalaryTariff`: Biểu phí lương chuyến tài xế phân nhóm theo khu vực kho và tuyến vận chuyển.
- `master_data.DriverAllowanceCatalog`: Danh mục phụ cấp cảng xa, kiểm hóa và tác nghiệp đặc thù.

#### E. Phân hệ Khách hàng & Báo giá (`apps/customers`)
- `customers.Customer`: Danh bạ khách hàng doanh nghiệp, tên viết tắt / tên giao dịch (`short_name`), mã số thuế, địa chỉ, người liên hệ, số điện thoại, ghi chú.
- `customers.RouteTariff`: Biểu cước theo từng tuyến đường, chuẩn hóa liên kết ForeignKey tới `master_data.Location` (`pickup_loc`, `delivery_loc`, `dropoff_loc`), đơn giá cước xuất hóa đơn và định mức lương chuyến tài xế.
- `customers.Quotation`: Quản lý báo giá và phễu khách hàng (CRM).
- `customers.BookingOrder`: Đơn hàng đặt xe / Booking tiếp nhận từ Sales/CS; chuẩn hóa lộ trình 3 điểm với ForeignKey `master_data.Location`. Đính kèm tệp tin gốc `booking_file` (`FileField` hỗ trợ PDF/Ảnh $\le 5\text{MB}$ có kiểm tra Magic Bytes và Pillow).
  - **Trường bổ sung (migration `customers/0007`):** `etd` (DateField), `eta` (đã có), `cargo_value` (Decimal 18,2, Giá trị lô hàng), `invoice_no` (CharField 100). **Migration `customers/0010`:** `cargo_currency` (USD/VND, mặc định USD; booking cũ giữ VND), `priority` (NORMAL/URGENT, mặc định NORMAL, có index). Số tờ khai lưu ở `gss.CustomsDeclarationRef` (`related_name='customs_refs'`, `number` tối đa 30 ký tự, số bỏ đi xóa mềm).
  - `vendor_service.sync_booking_progress` tính lại trạng thái booking theo số xe/chuyến còn hiệu lực: 0 xe thì `PENDING_DISPATCH`, một phần thì `IN_PROGRESS` (Đang điều xe); gọi từ hủy gán, xóa mềm chuyến, `gss_workflow.cancel`, `reindex_allocation_lines`.

#### F. Phân hệ Điều độ Vận tải (`apps/dispatch`)
- `dispatch.DispatchTrip`: Bảng hạt nhân điều hành chuyến xe. Hỗ trợ điều phối linh hoạt cả Xe Nhà (GSS) và Xe Ngoài / Đối tác 3PL (`subcontractor`, `subcontractor_driver`, `subcontractor_driver_name`, `subcontractor_driver_phone`, `subcontractor_cost`, `subcontractor_advance`). Thuộc tính dynamic `assigned_driver_name`, `assigned_driver_phone`, `carrier_name`. Khi điều xe 3PL, `driver` (nội bộ) là `None` giúp cách ly hoàn toàn khỏi bảng tính lương nhân sự nội bộ. Chứa toàn bộ thông tin về loại hình (Nhập/Xuất/Nội địa), số Cont, loại Cont/Xe (`45G1`, `40HC`, `40GP`, `22GP`, `2x20DC`, xe tải `1T` - `15T`), số Seal, Booking/Bill, hạn Cắt Máng CY / Giờ SI, thông tin phiếu EIR (`eir_number`), hãng tàu (`shipping_line`), tên tàu/số chuyến (`vessel_voyage`), cảng đích (`destination_port`), trọng lượng VGM (`vgm_weight`), vị trí bãi cont (`bay_location`), 3 điểm lộ trình chuẩn hóa liên kết ForeignKey tới `master_data.Location` (`pickup_loc`, `warehouse_loc`, `dropoff_loc`), các mốc thời gian chuẩn hóa `DateTimeField` (`actual_gate_in_at`, `actual_gate_out_at`), và máy trạng thái 10 bước.
  - **Tệp tin đính kèm Booking (`booking_file`):** Lưu trữ file booking / lệnh cấp rỗng từ khách hàng hoặc kế thừa từ `BookingOrder`.
  - **Nghiệp vụ Cắt Kéo (Drop & Hook):** `is_split_trip`, `dropoff_driver`, `dropoff_vehicle`, `dropoff_trailer`, `driver_split_ratio`, `driver_allowance`, `dropoff_driver_allowance`.
  - **Nghiệp vụ Chở Ghép 2 Cont 20ft (Twin 20ft Drayage):** `is_twin_container`, `container_number_2`, `seal_number_2`, `booking_or_bill_2`, `vgm_weight_2`, `cargo_notes_2`.
  - **Quản lý Hạn Free DEM/DET & Giám định EIR:** `det_free_days`, `dem_free_days`, `det_expiry_date`, `dem_expiry_date`, `container_condition` (`GOOD`, `DAMAGED`, `CLEANING_REQUIRED`), `damage_description`.
- `dispatch.TripTimelineItem`: Chi tiết các mốc tiến độ thực tế theo thời gian.

#### G. Phân hệ Chứng từ Số & OCR (`apps/documents`)
- `documents.TripDocument`: Lưu trữ ảnh chụp phiếu EIR lấy cont, EIR hạ cont, biên bản giao nhận hàng (POD), phiếu cân xe, hóa đơn nâng hạ, và file Booking / Lệnh cấp rỗng (`BOOKING_NOTE`) kèm kết quả nhận diện OCR AI. Tự động sinh bản ghi chứng từ khi chuyến xe có file booking đính kèm.

#### H. Kho file Chứng từ (`apps/documents`, GĐ1–GĐ4)
- Kho tài liệu thống nhất (migration `documents/0005`): `documents.DocumentCategory` (loại tài liệu, duy nhất theo `company, code`), `documents.Document` (hồ sơ logic, nhãn `classification` C0–C3, `retention_until`, `legal_hold`, `expires_on`, `supersedes`, FK `stored_file`), `documents.DocumentLink` (`entity_type`/`entity_id`, duy nhất theo tài liệu và thực thể), `documents.DocumentAccessLog` (chỉ thêm). Tất cả có cột `company` nên tự có RLS.
- `documents.StoredFile` (`PublicIdModel` + `CompanyOwnedModel`, RLS theo `company`; thêm `classification`): `rel_path` (đường dẫn dưới `MEDIA_ROOT`, duy nhất theo công ty), `original_name`, `mime`, `size_bytes`, `sha256`, `uploaded_by_label`, `storage_state` (`LIVE`/`ARCHIVED`), `archive` (FK `ArchiveBundle`), `archive_member` (tên file trong zip). Có xóa mềm.
- `documents.TripDocument`: thêm `stored_file` (FK, tự đăng ký khi lưu) và `reject_reason`; vẫn là bản ghi liên kết chuyến - loại - chặng.
- `documents.ArchiveBundle` (theo `company`): `bl_key`, `rel_path` (`<MÃ>_Archive/<Năm>/<Số_BL>.zip`), `size_bytes`, `sha256`, `file_count`, `verified_at`.
- `documents.DocumentSettings` (theo `company`): `archive_enabled` (mặc định tắt), `archive_after_months` (mặc định 6, 1–120).
- Migration: `0003_file_store` (bảng mới), `0004_backfill_stored_file` (đăng ký file cũ vào kho, không đọc đĩa; sha256/kích thước điền bằng lệnh `fill_stored_files`).

#### H. Phân hệ Chi phí & Đối chiếu (`apps/billing`)
- `billing.TripExpense`: Chi phí phát sinh hiện trường liên kết trực tiếp tới `master_data.ExpenseItem` (`expense_item`) và tương thích ngược với 8 danh mục Bảng Kê Chi Phí GSS (`category`). Hỗ trợ phân loại 3 dòng chi phí chuẩn tài xế (`expense_payer_type`: COMPANY_COST, COMPANY_OBH, SUB_OBH), cờ hoàn chi hộ cho nhà xe thầu phụ `reimburse_to_subcontractor`, cờ thu hộ/chi hộ khách hàng `is_on_behalf_of_customer`, lưu trữ đầy đủ metadata hóa đơn điện tử: đơn vị phát hành (`invoice_issuer`), số hóa đơn (`invoice_number`), mã tra cứu (`invoice_lookup_code`), link tra cứu online (`invoice_lookup_url`), tiền trước thuế, thuế suất và tiền thuế GTGT. Tự động tính tổng chi phí và cập nhật P&L chuyến xe.
- `billing.DispatcherAdvanceFund`: Quỹ tạm ứng Cấp 1 cấp cho Điều phối viên để điều hành đội xe.
- `billing.DriverTripAdvance`: Quỹ tạm ứng Cấp 2 cấp cho Tài xế theo từng chuyến xe.
- `billing.CashTransaction`: Sổ quỹ dòng tiền Thu - Chi tổng hợp (Mẫu S03a-DN), hỗ trợ thu cước, chi thầu phụ, nạp ETC, tiền mặt và ngân hàng.
- `billing.CustomerInvoice`: Bảng Kê Vận Chuyển & Hóa Đơn Khách Hàng (Accounts Receivable - AR). Gom nhiều chuyến xe (`DispatchTrip`) và các khoản chi hộ trong kỳ đối soát của 1 Khách hàng; quản lý hạn nợ, thuế VAT, tiền đã trả và khóa sổ kế toán.
- `billing.SubcontractorSettlement`: Bảng Kê Đối Soát Nhà Xe Thầu Phụ / Xe Bạn (Accounts Payable - AP). Gom các chuyến xe chạy thuê ngoài để chốt công nợ phải trả cho Đối tác 3PL (TK 331), tự động trừ tạm ứng đã cấp.
- `billing.DriverPayrollSettlement`: Bảng Chốt Lương Chuyến & Quyết Toán Thu Nhập Tài Xế (Payroll Settlement). Cố định thu nhập theo kỳ, lương khoán chuyến, phụ cấp qua đêm, thưởng phạt và trừ tạm ứng tồn.
- `billing.DebitNote`: Bảng Kê Chi Hộ Riêng Biệt (Debit Note). Tập hợp các khoản `TripExpense` có cờ `is_on_behalf_of_customer` để gửi chủ hàng thu tiền hoàn ứng.

#### I. Phân hệ Xử lý Sự cố (`apps/exceptions`)
- `exceptions.TripException`: Ghi nhận sự cố kẹt cảng, kẹt kho, vỏ cont hư hỏng, va chạm tai nạn kèm mức độ nghiêm trọng và phương án xử lý.
