# Nghiên cứu phân hệ Hành chính & Nhân sự (BIM → GSS)

> Trạng thái: **H1–H5 đã làm xong (01/12/2026, chưa commit); phần còn lại ở `12-backlog.md` mục 11.** Bản nghiên cứu gốc: Nguồn BIM: `E:\Bim_Logistics\apps\personnel` (1.009 dòng model, 1.764 dòng API), `templates/views/view_personnel.html` (1.468 dòng), `static/js/src/app/hr/*.js` (~4.800 dòng).
> Liên quan backlog: X5 (chốt nhân sự GSS gồm gì), #14 (tách dòng quyền `hr_contract`, `hr_attendance`, `hr_policy`, `payroll`).

## 1. BIM đang có gì (5 tab con)

| Tab | Khoá quyền BIM | Model | Chức năng chính |
|---|---|---|---|
| Hồ sơ nhân sự | `hr` | `Employee`, `EmployeeDependent` | Hồ sơ 360° (CCCD, MST, BHXH, ngân hàng, GPLX, ảnh, chữ ký), người phụ thuộc, nhập/xuất Excel, mã tự sinh, tài khoản đăng nhập, quyền loại trừ theo người |
| Hợp đồng lao động | `hr_contract` | `LaborContract`, `ContractAppendix` | Số HĐ tự sinh `HDLD.2026.0015`, phụ lục `…PL1`; lương HĐ / lương đóng BHXH / phụ cấp / trợ cấp; cờ BHXH, TNCN, công đoàn, loại cư trú thuế; file scan; cảnh báo sắp hết hạn |
| Chấm công | `hr_attendance` | `AttendanceCode`, `DailyAttendance`, `MonthlyAttendanceSummary` | Ký hiệu X, X/2, P, L, Ro, CT, Om; tổng hợp công tháng; tự sinh bảng công |
| Bảng lương | `payroll` | `PayrollPeriod`, `PayrollSlip` | Kỳ DRAFT→REVIEWED→LOCKED→PAID; phiếu lương; xuất CSV chuyển khoản; in phiếu; PAID tạo phiếu chi sổ quỹ |
| Chính sách lương | `hr_policy` | `PayrollPolicyConfig`, `PayrollParameter`, `SalaryDeductionRate`, `TaxBracket`, `AllowanceGroup/Type` | Giảm trừ gia cảnh, trần BHXH, tỷ lệ BH/công đoàn, biểu thuế TNCN, danh mục phụ cấp |

KPI đầu trang: tổng nhân sự, tài xế, văn phòng, cảnh báo (GPLX/HĐLĐ sắp hết), quỹ lương.

Công thức engine (`PayrollCalculateAPIView`): lương thời gian = `lương HĐ / 26 × ngày công × tỷ lệ thử việc`; cộng lương chuyến tài xế (chính, cắt kéo, neo xe), phụ cấp, KPI; trừ BH người lao động 10,5% (trần theo chính sách), đoàn phí 1% lương cơ bản, thuế TNCN lũy tiến (hoặc 10%/20% với thời vụ/không cư trú), trừ tạm ứng.

## 2. GSS đang có gì

- `apps/personnel` chỉ giữ **`Employee`** (226 dòng, đã cắt từ bản BIM) + import/export Excel + tạo nhanh tài xế. Không có hợp đồng, chấm công, lương, người phụ thuộc.
- Giao diện `view_personnel.html` (322 dòng) chỉ có tab **Hồ sơ nhân sự** (`hr-panel-directory`); 4 tab còn lại đã bị bỏ.
- Quyền: một dòng `hr` trong `core/access.py` (bản đầy đủ BIM có `hr_contract`, `hr_attendance`, `payroll`, `hr_policy`).
- KPI "Đội ngũ tài xế" vẫn theo mô hình BIM (tài xế là nhân viên công ty). Ở GSS tài xế thuộc **nhà xe** (Vendor Link) nên KPI này sai ngữ nghĩa (backlog X5).

## 3. Những chỗ KHÔNG chép nguyên từ BIM

1. **Lương chuyến tài xế** đọc `DispatchTrip` (`driver_allowance`, cắt kéo, neo xe) và `DriverTripAdvance`. GSS không có các model đó (dùng `Leg`/`TruckRun`, tài xế thuộc nhà xe, tiền nhà xe nằm ở `JobCost`/`CostClaim`). Bỏ khối này; nếu GSS có tài xế nhân viên thì cần thiết kế riêng, không ghép vào luồng tiền nhà xe.
2. **Cách ly công ty:** BIM để `TaxBracket`, `PayrollPolicyConfig`, `SalaryDeductionRate`, `AllowanceType`, `AttendanceCode`, `PayrollParameter` là bảng **toàn cục**, và `code`/`contract_number`/`period_code`/`slip_code` là `unique` toàn hệ thống. Bất biến 4 của GSS yêu cầu: chính sách theo công ty (hoặc bảng tra cứu dùng chung chỉ-đọc, ghi rõ), mã duy nhất theo `(company, code)`.
3. **Truy vấn không lọc công ty trong engine** (`Employee.objects.filter(is_active=True)`), phụ thuộc lớp RLS; GSS cần lọc qua service rõ ràng và test "khác công ty".
4. **Sai số tiền:** `net_salary = max(0, …)` che khoản âm; `personal_relief_amount` mặc định 11.000.000 trong phiếu nhưng chính sách 15.500.000; hằng số 730.000 (ăn trưa) cứng trong mã; `overrides` từ client không kiểm kiểu/âm; khấu trừ tạm ứng có nhánh đoán. Cần làm lại thành service có test với bộ số mẫu, không tính trong view (bất biến 3).
5. **Dữ liệu nhạy cảm:** CCCD, MST, STK ngân hàng, lương cần phân quyền xem/xuất riêng, ghi nhật ký xem/xuất, che bớt khi hiển thị danh sách. Xoá chỉ soft-delete (bất biến 1: hợp đồng, phiếu lương là chứng từ).
6. **Luật thuế/BHXH** trong seed BIM (giảm trừ 15,5tr/6,2tr, biểu thuế 5 bậc, trần BHXH 50,8tr) chưa được xác minh trong phiên này: **phải nhờ kế toán/nhân sự GSS xác nhận** trước khi nhập, không đoán.
7. **Sổ cái:** PAID ở BIM tạo `CashTransaction`. GSS dùng `apps/ledger`; chi lương phải ghi bút toán nợ = có qua service ledger, không gán trực tiếp.

## 4. Đề xuất phạm vi GSS (chia đợt, mỗi đợt một commit)

| Đợt | Nội dung | Rủi ro | Cần chốt trước |
|---|---|---|---|
| H1 | Hoàn thiện **Hồ sơ nhân sự** hiện có: bỏ KPI tài xế kiểu BIM, KPI mới (tổng, theo phòng, hồ sơ thiếu CCCD/ngân hàng), người phụ thuộc, tách quyền xem dữ liệu nhạy cảm, nhật ký xem/xuất | Nhẹ | X5: nhân sự GSS gồm ai |
| H2 | **Hợp đồng lao động + phụ lục** (số tự sinh theo công ty, file scan vào kho chứng từ `apps/documents`, cảnh báo hết hạn lên Dashboard Nhân sự) | Vừa | Mẫu HĐ, loại HĐ GSS dùng |
| H3 | **Chấm công** (ký hiệu, bảng công tháng; có thể nhập Excel trước, chưa cần máy chấm công) | Vừa | Cách chấm công thực tế |
| H4 | **Chính sách lương + bảng lương + phiếu lương + xuất chuyển khoản** (không có lương chuyến), PAID ghi sổ cái | **Cao (tiền)** | Kế toán xác nhận công thức/tỷ lệ; chạy `--full`, `/billing-check` |
| H5 | Nghỉ phép, tuyển dụng, tài sản cấp phát, nội quy/thông báo (BIM có mục Bảng tin; GSS đã có `collaboration`) | Nhẹ | Có cần không |

H1 làm được ngay không cần quyết định tiền. H4 nên đi sau cùng và chỉ khi có dữ liệu thật để đối chiếu.

## 5. Câu hỏi cần người dùng/khách chốt (không đoán)

1. **Nhân sự GSS gồm ai?** Chỉ văn phòng (điều vận, kinh doanh, kế toán, giám đốc) hay có cả tài xế/phụ xe là nhân viên GSS? (Quyết định có giữ `DRIVER` trong `Employee` hay không.)
2. Có **tính lương, BHXH, thuế TNCN trong phần mềm** hay chỉ quản lý hồ sơ + hợp đồng + chấm công và xuất cho kế toán/phần mềm khác?
3. Chấm công: tay (Excel/nhập bảng) hay có thiết bị/ứng dụng?
4. Người dùng nhóm nào được xem **lương, CCCD, STK**? (đề xuất: chỉ Giám đốc + HR.)
5. Có một công ty hay nhiều pháp nhân dùng chung hệ thống (ảnh hưởng thiết kế chính sách lương theo công ty)?

## 6. Việc kỹ thuật khi bắt đầu mỗi đợt

`/model-change` cho model mới (cột `company`, `public_id`, migration), `/tenant-check`, `/new-screen` cho tab, thêm dòng quyền vào `core/access.py` (`hr_contract`, `hr_attendance`, `hr_policy`, `payroll`) với test quyền, `/billing-check` cho H4, rồi `qa.py verify` (`--full` khi chạm `core`/`ledger`/RLS), cập nhật CHANGELOG, `docs/03-features.md`, `docs/04-user-guide.md`, `docs/06-database.md`.
