# PLAN — Việc tồn đọng cho phiên sau

> Đầu mỗi phiên: Team Leader đọc file này trước khi nhận lệnh. Cuối mỗi phiên: `docs` ghi thêm việc chưa xong, xóa việc đã xong (quy trình ở [`14-ai-team.md`](14-ai-team.md)).
> Mức: **Nặng** (chặn phát hành / sai dữ liệu) · **Vừa** · **Nhẹ**. Cập nhật: 09/11/2026.

## 1. Câu hỏi chờ anh quyết

| # | Câu hỏi | Ảnh hưởng | Nguồn |
|---|---|---|---|
| Q1 | Danh sách 7 vai trò (§3) để viết lại ma trận phân quyền | `backend` – quyền mặc định trong `core/access.py` | Báo cáo GĐ0 mục 3.3 |

## 2. Việc chưa xong

| # | Việc | Vị trí | Người nhận | Mức |
|---|---|---|---|---|
| 2 | Dọn phần kế toán kế thừa BIM (tạm ứng tài xế, quỹ điều vận, quyết toán tài xế, sổ quỹ, phiếu quyết toán, `apps/billing`). **Quyết định 27/11: GIỮ NGUYÊN phân hệ Tài chính & Kế toán, triển khai sau.** Khi làm: đo cho thấy `apps/billing` không phải lớp tách rời; dispatch, ledger, hải quan, danh mục, nhân sự và media đều import `TripExpense`/`CashTransaction`/`CustomerInvoice`/`SettlementVoucher`/`DriverTripAdvance`; các màn GSS (`static/js/gss/finance.js`: bảng giá, chi hộ, hóa đơn, bảng kê, sổ cái) đã chạy nhưng chưa gắn menu (`GROUPS = {}` ở `console.js`) và còn dựa kế toán cũ để ghi tiền thu/chi. Cần chốt trước nơi ghi thanh toán (bảng kê GSS hay phần mềm ngoài); CSDL 8086 các bảng billing 0 dòng, chưa kiểm VPS | `apps/billing/**`, `apps/ledger/posting.py`, `static/js/src/app/accounting/**`, `static/js/gss/finance.js` | người dùng chốt, rồi billing + backend + ui-ux | Vừa |
| 3 | Bỏ máy 11 bước cũ: `TripStatus` còn ở 17 file (bảng kê khách hàng, dashboard, báo cáo tài chính, quyết toán, `gss_workflow.LEGACY_STATUS`), `core.workflows`, `timeline_service.py` (789 dòng, đồng bộ timeline 10 bước từ `gss_workflow`), `TripTimelineItem`, `api_views/driver.py` (API mốc tài xế cũ). Kế toán được GIỮ (quyết định 27/11) nên phải thay điều kiện `TripStatus` bằng `step_status` trong kế toán, không xóa kế toán. Đợt A (mốc quyết toán theo `step_status`, bỏ ép COMPLETED) ĐÃ XONG 27/11; `build_customer_milestones` (trang tra cứu khách) đã chuyển sang `step_status` 05/12; còn đợt B (bỏ `TripDriverMilestoneAPIView` + test của nó, `sync_trip_10_step_timeline`/`build_10_step_timeline_spec`/`get_derived_7_milestones`, ghi `TripTimelineItem` ở `driver.py`/`trip_documents.py`/`core/workflows.py`; bỏ phần timeline cũ trong `timeline_service.py`, `driver-simulator.js`, API mốc tài xế cũ) và đợt C (bỏ cột `status` + `TripStatus` bằng migration) | `apps/dispatch/models.py`, `gss_workflow.py`, `timeline_service.py`, `api_views/{driver,trips,_common}.py`, `reports_api.py`, `apps/ledger/posting.py` (`build_trip` dùng `status == 'COMPLETED'`) | dispatch-ops → billing → report-designer | Vừa |
| 4 | `CargoItem`/`Stop`/`DeliveryDrop` (GĐ4 của kế hoạch GĐ0). `StoredFile` đã tách bảng 01/12 | `apps/gss` | backend, dispatch-ops | Nhẹ |
| 6 | Phân loại 51 chỗ `.delete()` ngoài test: bảng phụ thì ghi chú, bảng pháp lý thì chuyển sang xóa mềm | `qa.py audit` mục bảo mật (vd. `apps/billing/settlement_voucher_views.py:509`) | security (rà) → backend/billing (sửa) | Vừa |
| 7 | [ĐÃ XONG 26/11] Template lệch thẻ `<div>` (mở 363/đóng 362) – đã sửa thiếu ký tự đóng `>` ở thẻ `</div>` dòng 1477 modal reassign driver | `templates/views/view_trip_detail.html` | ui-ux | Đã xong |
| 8 | [ĐÃ XONG 26/11] Badge/pill trong bảng – đã đổi sang chữ màu + icon phẳng theo chuẩn ERP | `reports-center.js:603`, `settlement-voucher.js:665`, `tasks-board.js:261`, `opening-balance.js:323`, `reports/finance/report-18.js:47` | ui-ux | Đã xong |
| 9 | [ĐÃ XONG 27/11] Chuẩn hóa toàn diện 16 tệp tài liệu kế thừa (docs/01 đến docs/16) sang chuẩn máy 7 bước GSS, PostgreSQL 16 (loại bỏ hoàn toàn SQLite3, cổng 8000/8085 cũ và lệnh test --keepdb), cập nhật Single Source of Truth | `docs/` | docs | Đã xong |
| 10 | Chạy `bandit`, `pip-audit` cục bộ (máy hiện chưa cài → `qa.py` báo SKIP; CI có chạy) | `pip install bandit pip-audit` | qa-tester | Nhẹ |
| 11 | Chạy thử đội AI với 2–3 lệnh thật, chỉnh prompt agent theo kết quả | `.claude/agents/*.md` | Team Leader | Nhẹ |
| 12 | Xem trình duyệt bằng tài khoản HẠN CHẾ (chỉ Sổ quỹ, chỉ một tab Cài đặt) ở 375px / 768px / desktop: mới kiểm bằng tài khoản quản trị (cây ma trận, tab Nhật ký) và test API | `templates/views/view_accounting.html`, `static/js/src/app/core/access.js` | qa-tester + ui-ux | Vừa |
| 14 | Chưa tách thêm dòng quyền như BIM (`sales_booking`, `dispatch_expense`, `dispatch_docs`, `hr_contract`…) vì GSS chưa có tab tương ứng; làm khi GSS có màn riêng | `core/access.py` `_ROWS` | backend | Nhẹ |
| 15 | Nhật ký hoạt động: Xem = toàn bộ nhật ký công ty (chưa lọc theo bộ phận); không ghi thay đổi qua `QuerySet.update()` / `bulk_create`; FK hiện ID chưa hiện tên; chưa có chính sách lưu / dọn `AuditLog`, `LoginEvent` (bảng bất biến, dọn cần `gss.allow_log_purge`) | `core/audit_views.py`, `core/audit.py` | backend + người dùng | Vừa |
| 16 | VPS CHƯA nhận hai thay đổi 20/11 (Nhật ký hoạt động, Phân quyền theo tab): chạy workflow `Deploy VPS` tay sau khi CI xanh; migration `core/0004` tự chạy; sau deploy mở trang Phân quyền đối chiếu quyền từng người (quyền cũ tự mở rộng, không đổi quyền hiệu lực) | GitHub Actions | người dùng | Nặng |
| 19 | Chạy sửa dữ liệu cũ: booking đang kẹt `Đang điều xe` với 0 chuyến cần gọi lại `sync_booking_progress`. Cần người dùng cho phép vì ghi CSDL 8086 | `apps/dispatch/vendor_service.py` (`sync_booking_progress`), CSDL stack 8086 | backend + người dùng | Vừa |
| 21 | Chưa kiểm định dạng số tờ khai (12 chữ số?) vì thiếu dữ kiện nghiệp vụ; hiện chỉ giới hạn 30 ký tự | `apps/dispatch/gss_bookings.py`, `gss.CustomsDeclarationRef` | người dùng chốt, rồi backend | Nhẹ |
| 22 | Câu hỏi nghiệp vụ: có khóa booking `COMPLETED` khỏi bị hạ trạng thái không? Hiện `sync_booking_progress` hạ `COMPLETED` nếu số chuyến tụt dưới tổng cont | `apps/dispatch/vendor_service.py` `sync_booking_progress` | người dùng chốt, rồi backend/dispatch-ops | Vừa |
| 24 | **Tin tài xế, phần còn mở:** (a) dòng `Điều phối` lấy `DispatchTrip.dispatcher`; chuyến do nhà xe tự khai chưa có điều phối viên nên đang dùng hotline công ty (`CompanyProfile.phone`). Cần chốt có ghi người giao cont cho nhà xe vào phiếu (thêm cột, migration) để hiện đúng tên điều phối viên không. (b) Logo không gắn được vào tin văn bản Zalo/SMS; muốn có logo phải gửi ảnh kèm hoặc dùng mẫu Zalo OA (đã có logo ở màn tài xế `/q/<token>/`). (c) `SDT kho` chỉ hiện khi kho có số điện thoại trong danh mục | `apps/dispatch/gss_messages.py`, `apps/dispatch/models.py` `BookingVendorAllocation` | người dùng chốt, rồi backend/dispatch-ops | Nhẹ |
| 28 | Màn tài xế `/q/<token>/`: đã thêm nút gọi điều phối và kho giao (hiện khi có số). Còn: kiểm bằng trình duyệt luồng chụp chứng từ và 6 bước sau "Đến cảng nhận" | `static/js/gss/qr_trip.js`, `apps/qr_tracking/api.py` | ui-ux | Nhẹ |
| 32 | **Câu hỏi nghiệp vụ (người dùng chọn để backlog 27/11):** (a) hai cont cùng một xe 50H-777.01 có được coi là một lượt xe ≤ 2 TEU hay hai chuyến riêng (hiện tạo VC.001 và VC.002)? (b) trạng thái booking `COMPLETED` với nhãn "Đã điều đủ xe" khi mới điều xe, dễ nhầm với hoàn tất chuyến (liên quan mục 22). Phần mặc định loại cont theo booking đã sửa; mục 17 (TEU theo lưới) vẫn mở | `apps/dispatch/vendor_service.py` `build_trip`, `sync_booking_progress` | người dùng chốt, rồi dispatch-ops | Vừa |
| 33 | ~~**Trang chi tiết chuyến vẫn dùng quy trình 10/11 bước cũ**~~ ĐÃ XONG 05/12 (7 bước từ `step_status`, `gss_timeline.py`, `trip-workflow.js`; bỏ giả lập tài xế). Còn lại thuộc mục 3: **Trang chi tiết chuyến vẫn dùng quy trình 10/11 bước cũ** ("Bước 3/10", "Quy trình điều vận 11 bước", nút "Xuất Phát Đi"/"Chụp Vỏ Cont", bảng tiến độ `detail-timeline`) trong khi chuyến chạy máy 7 bước. Nguồn: `driver-simulator.js` (806 dòng, mô phỏng app tài xế cũ), `trip-detail.js` (render `trip.timeline`), `api_views/trips.py` (`build_10_step_timeline_spec`), `timeline_service.py`. Làm cùng mục 3: dựng stepper 7 bước từ `step_status` và nút thao tác qua `POST /api/gss/trips/<mã>/step/` (có chặn chứng từ), bỏ mô phỏng cũ | `static/js/src/app/dispatch/{trip-detail,driver-simulator}.js`, `templates/views/view_trip_detail.html`, `apps/dispatch/api_views/trips.py` | dispatch-ops + ui-ux | Vừa |
| 34 | **Dữ liệu danh mục:** hai nhà xe cùng tên ngắn "THÀNH ĐẠT" (3PL005 NHÀ XE THÀNH ĐẠT, 3PL003 VẬN TẢI THÀNH ĐẠT). UI đã kèm mã ở các ô chọn nhưng nên đổi tên ngắn cho khác nhau và chặn trùng tên ngắn trong cùng loại đối tác (cần người dùng chốt) | `apps/master_data` (Party), màn Danh mục nhà xe | người dùng chốt, rồi backend | Nhẹ |
| 35 | **Chứng từ, còn mở:** (a) đặt cron `archive_stored_files --apply` hằng tuần trên VPS (runbook mục 9) sau khi người dùng chốt; (b) cont đổi vỏ ở bước Hạ rỗng: ảnh EIR dùng số cont nào để đặt tên? (c) báo tài xế khi chứng từ bị từ chối (Zalo/QR); (d) chốt thời hạn lưu theo quy định kế toán/pháp lý; (e) an ninh: nhật ký truy cập file, quét mã độc (ClamAV), link chia sẻ có chữ ký, mã hóa lúc nghỉ, sao lưu ngoài máy chủ, WORM (docs/17 mục 6c); (f) kiểm B/L nhiều cont nặng khi nén (thời gian, RAM); (g) chạy `qa.py audit` mục giao diện cho tab Chứng từ và Visual Gate 1920px; (h) VPS chưa nhận phân hệ này: sau khi commit/push và CI xanh, `Deploy VPS` sẽ tự chạy migration 0003/0004, rồi chạy `fill_stored_files` và `rename_stored_files` (chạy thử trước) | `apps/documents`, `docs/17-file-management.md` | người dùng chốt, rồi backend/ui-ux | Vừa |

### Còn lại từ tệp đính kèm chat/công việc (04/12/2026)
- Tên tệp bước ≥ 10 dài thêm một chữ số (`.1001`); nếu cần cố định độ rộng thì đổi sang dấu phân cách bước.
- Xem trước Word/Excel cần chuyển đổi phía máy chủ (chưa làm; hiện chỉ ảnh, PDF, txt/csv).
- `expires_at` 30 ngày của tệp chat chưa có lệnh dọn (không xóa cứng; nếu làm thì chuyển kho lạnh theo `docs/17`).
- Tệp cũ lưu trước 04/12 vẫn tên gốc ở `chat_attachments/`, `office_tasks/` (chưa có lệnh đổi tên hàng loạt).
- Tin nhắn đang mở ở máy người khác chưa tự cập nhật "Tệp đã bị gỡ" khi đang polling (hiện sau khi mở lại phòng).

## 3. Nhật ký phiên

- **01/12/2026 (Quản lý Chứng từ)** – Xong GĐ1–GĐ5 của `docs/17-file-management.md` (kho file, tab Chứng từ, tên chuẩn, đổi tên file cũ, nén theo B/L, tài liệu). Chưa commit/push/deploy; việc còn mở ở mục 35.
- **27/11/2026 (Phiên 6, dọn dẹp)** – Quyết định người dùng: GIỮ phân hệ Tài chính & Kế toán (không xóa `apps/billing`), triển khai sau. Đã làm: mục 23 (`discharge_date`, `do_expiry` ở form cũ), mục 20 (modal tạo nhanh Booking là mã chết nên xóa cả `modal_booking.html` và `booking-modal.js`, cùng hàm tra giá chỉ phục vụ modal), mục 13 (`access.js` siết: thiếu `BIM_ACCESS` là không có quyền, nút Xóa/Xuất trong modal ẩn theo quyền; bỏ `if True` thừa ở `core/access.py`), mục 17 (loại cont của chuyến lấy từ dòng cont ở lưới; dòng cont bắt buộc có loại khi booking ghi nhiều loại; giới hạn 4 loại ở form và máy chủ), mục 28 (nút gọi điều phối/kho). Mục 1 hóa ra đã xong (hàm in có sẵn). Chưa làm và lý do: mục 2, 3, 33 (xem các mục), 18 (chờ có bảng giá nhiều loại cont thật), 29.
- **27/11/2026 (Phiên 5, chạy giả lập)** – Đã làm: chạy tay luồng Báo giá → Booking → Lệnh điều độ → giao nhà xe → nhà xe khai xe/tài xế → hệ thống tạo chuyến → tài xế mở `/q/<token>/` và bấm "Đến cảng nhận" trên stack 8086; kiểm dữ liệu xuyên suốt và đồng bộ trạng thái (CSDL và màn tài xế đổi ngay). Phát hiện 9 mục; ngay trong phiên đã sửa và chạy thử lại: giá booking chỉ gợi ý (không tự điền, backend không tự áp giá, không tự gán khách đầu tiên), cổng nhà xe hiện Số B/L và ghi chú booking, trang điều độ/booking tự cập nhật khi tài xế đổi bước (live-sync, chủ đề `dispatch`), tiêu đề màn tài xế 375px, ô số "0" gõ lệch, mặc định loại cont theo booking, cổng nhà xe mobile gọn hơn. Không tái hiện (đã đính chính): ô nhà xe trống ở trang điều độ, seal trống ở cổng nhà xe, form báo giá không chuyển trang, mã booking nhảy số do lần lưu lỗi (001, 002 chỉ là đã xóa mềm). Cấu trúc tin tài xế đã làm theo bản người dùng duyệt (xong). Còn mở: mục 24 (phần Điều phối, logo), 28, 29, 32. Lưu ý vận hành: web 8086 chạy mã cũ 47 giờ (mã chỉ mount, không tự nạp) nên lưu Booking lỗi 500 `invoice_no NOT NULL`; đã khởi động lại riêng container web, sau đó hết lỗi. Mỗi lần có commit mới cần restart web trước khi thử tay. Đã đặt lại mật khẩu `gss_admin` trên stack local theo yêu cầu người dùng. Dữ liệu thử còn trong CSDL 8086, chưa xóa: báo giá BG.2611.001, booking BK.2611.004 (id 16, B/L `SIMBL2611001`) kèm cont TEMU1234565/TEMU1234570, nhà xe HOÀNG LONG có đầu kéo 50H-777.01, rơ-moóc 50R-777.01, tài xế "Tai xe Test Mo Phong", chuyến VC.001 (đã đến nơi nhận) và VC.002 (đã phát lệnh). Chưa làm: 6 bước cuối của chuyến (cần chụp chứng từ), gửi Zalo thật, trang tra cứu của khách, đổi số cont khi hạ rỗng, khác công ty.
- **27/11/2026 (Phiên 4)** – Đã làm: sửa trạng thái booking tự về đúng khi hủy gán/xóa mềm/hủy chuyến; thêm `etd`, `cargo_value`, `invoice_no` (migration `customers/0007`); lưu thật số tờ khai; 4 ô mới trên form trang đầy đủ; tài liệu CHANGELOG, features, database, API, sổ tay. Chưa làm: mục 19 đến 23.
- **26/11/2026** – Rà soát toàn diện codebase, cấu trúc dữ liệu, tài liệu docs và thiết lập kiến trúc Sub-Agent tuần tự qua 5 Quality Gates chuẩn quốc tế (`.agents/rules/agentic-pipeline-rules.md`, `docs/14-ai-team.md`). Khởi chạy và hoàn tất kiểm thử thực chiến 5 Sub-Agents chuyên trách:
  1. Cổng 1 (DB): Chuyển unique toàn bảng sang scoped tenant `UniqueConstraint`, thêm `PublicIdModel` (UUIDv7) cho `Statement`, `DeliveryNote`, `CostClaim`, composite index `JobCharge` (migration `0004`).
  2. Cổng 2 (Feature): Chặn bypass trạng thái tại `TripDetailAPIView.patch()`, ép 100% qua `gss_workflow.advance()`, đồng bộ `step_status` tại `TripDriverMilestoneAPIView`.
  3. Cổng 3 (UI/UX): Cắt bỏ 537 dòng code trùng lặp cụm Modal và sửa lỗi thẻ `<div>>` trong `view_trip_detail.html` (285 mở = 285 đóng), phẳng hóa ô bảng ERP trong `trip-cost-sheet.js`, `tasks-board.js`, `settlement-voucher.js`.
  4. Cổng 4 (Security): Vá 2 lỗ hổng IDOR trên API kiện hàng, lọc tenant mẫu in POD, gắn tenant scope vào `get_trip(code, request)`.
  5. Cổng 5 (Docs): Cập nhật `02-operational-workflow.md`, `05-architecture.md`, `06-database.md` sang chuẩn máy 7 bước GSS, PostgreSQL 16 (cấm SQLite), chuẩn hóa `CHANGELOG.md` theo Keep a Changelog.
  6. Verify toàn diện: `scripts/qa.py verify` đạt PASS 7/7 bước XANH TUYỆT ĐỐI trên PostgreSQL QA 5438.
- **09/11/2026** – Đã làm: dựng đội AI GSS (9 agent, 10 skill) theo mẫu BIM Logistics; thêm `scripts/qa.py` (Postgres tạm 5438); `qa.py audit` trên bản sao mã: test toàn bộ đạt, FAIL còn 1 (mục 2.1), WARN ghi ở mục 2. Đang làm: —. Chưa làm: các mục trên.

## 4. Rà soát tính năng 09/11/2026 (đối chiếu `01-spec-brd.md`, `13-architecture-decisions.md` §0.0 với mã và bản chạy 8086)

**Cách kiểm:** đăng nhập `gss_admin`, mở đủ 8 mục sidebar và 16 màn GSS trong khung BIM: 0 lỗi JS, 1 lỗi API (4.3). Trang tài xế `/q/<token>/` trả 200, dữ liệu không lộ tên khách. Test 458 đạt (báo cáo GĐ0). **Chưa kiểm trực tiếp:** cổng nhà xe `/vendor/<token>/`, thao tác ghi (tạo B/L, phân bổ, chốt bảng kê), camera QR trên điện thoại thật.

> **Lưu ý nguồn yêu cầu:** bản đặc tả 08/11 ("GSS — Đặc tả tính năng & kế hoạch chuyển đổi từ BIM Logistics") **không nằm trong repo**; rà soát này chỉ dựa vào BRD 04/11 và bảng ánh xạ đã ghi. Cần có file đặc tả để đối chiếu đủ.

### 4.1 Đã có và chạy (khớp BRD)
| BRD | Tính năng | Ghi chú |
|---|---|---|
| 2.1 | Cấu hình loại hình doanh nghiệp, ẩn/hiện menu và chặn ở API | `core/features.py`, Cài đặt |
| 2.2 | Booking/B/L, hạn DEM/DET tự tính, ghi chú điểm đến, cấm đường | Sale & Booking: Đơn hàng B/L, Địa điểm, Quy tắc DEM/DET |
| 2.3 | Chia cont cho nhà xe, Vendor Link, Excel phân bổ hai pha | màn Booking; cổng `/vendor/` chưa kiểm tay |
| 2.4 | Máy 7 bước nhận–giao–hạ, chứng từ 1–10 ảnh/chặng, đổi vỏ hạ rỗng | Điều phối chuyến, Trip Card |
| 2.5 | Tin nhắn tài xế, mẫu biên bản giao hàng theo khách | Mẫu phiếu giao hàng |
| 2.6 | Bãi Đắk Nông: gate-in/out, tồn bãi | Bãi & Phương Tiện |
| 2.7 | QR lệnh tài xế, tem hàng lẻ có seal, trang `/q/` | Quét QR + trang tài xế |
| 2.8 | Dashboard theo nhà xe + hành trình xe container | Dashboard (đã làm đợt trước) |
| Đặc tả | Biểu giá, chi hộ + hoá đơn, bảng kê, đối soát cước nhà xe, tra cứu B/L/cont | Tài chính & Kế toán |

### 4.2 Thiếu so với yêu cầu (chưa làm)
| # | Việc | Lý do/ghi chú | Mức |
|---|---|---|---|
| F1 | **Màn hình Chặng / Lượt xe (RouteTemplate, Leg, TruckRun):** API `/api/gss/trips/<mã>/legs/` và model đã có, giao diện thì chưa | không thấy trong `static/js/gss/` | Vừa |
| F2 | Hàng LCL theo kiện, `CargoItem`/`Stop`/`DeliveryDrop` (giao nhiều điểm đủ bộ) | GĐ4, trùng backlog #4 | Nhẹ |
| F3 | OTP cho thao tác ghi của nhà xe | cần kênh SMS/email | Vừa |
| F4 | OCR ảnh hoá đơn, tự tải XML từ cổng tra cứu | cần dịch vụ ngoài | Nhẹ |
| F5 | Object storage S3/MinIO + hàng đợi Celery | cần hạ tầng; hiện file local | Nhẹ |
| F6 | PWA offline bền qua tắt máy (hiện chỉ giữ ảnh trong phiên) | tài xế mất sóng | Vừa |
| F7 | 7 điểm chờ xác nhận cuối đặc tả (mặc định đang dùng, xem `archive/2026-11-09-report-phase1-3.md` mục 3.6) | cần quyết | Vừa |

### 4.3 Cần sửa / lệch với GSS
| # | Việc | Bằng chứng | Mức |
|---|---|---|---|
| X1 | Vào Tài chính & Kế toán, trình duyệt gọi `/api/accounting/advances/` bị **403** (tạm ứng kiểu BIM đã khóa bằng cờ) | bắt được khi mở màn Đối soát cước, Biểu giá | Vừa |
| X2 | **Báo cáo** vẫn là báo cáo BIM: doanh thu theo *đầu xe*, "Quyết toán chuyến", "Chi phí hiện trường"; thiếu báo cáo GSS: cont theo B/L/khách, DEM/DET sắp hạn, đối soát nhà xe, lãi/lỗ theo B/L | thấy ở mục Báo cáo | Vừa |
| X3 | **Hai đường đối soát nhà xe song song:** "Đối soát cước nhà xe" (màn cũ) và "Bảng kê" (`gss.Statement`); màn cũ còn ghi "phân hệ Kế toán (hệ thống cũ)". Cần chốt dùng một đường | `Tài chính & Kế toán` | Vừa |
| X4 | "Sổ sách kế toán" còn là phân hệ BIM cũ (tạm ứng, quỹ điều vận, quyết toán tài xế) | trùng backlog #2 | Vừa |
| X5 | **Hành chính & Nhân sự:** KPI "Đội ngũ tài xế", "Hồ sơ nhân sự" kiểu BIM (tài xế thuộc công ty). GSS thuê nhà xe nên tài xế thuộc nhà xe; cần chốt nhân sự GSS gồm gì (đang 0 bản ghi) | `view-nhan-su` | Nhẹ |
| X6 | Cổng nhà xe, hai tab "Phương tiện & tài xế theo nhà xe" và "Điều phối chuyến" chưa kiểm thao tác ghi bằng tay | chưa chạy thử | Vừa |

## 5. Cập nhật 14/11/2026 – tính năng mới từ 11–13/11 (theo `CHANGELOG.md`) và tình trạng các mục F/X

**Đã có thêm (chưa ghi vào `03-features.md`):** quy trình 3 bước Booking (gán tạm `BK.yyMM.xxx`) → Lệnh điều động (`LĐĐ.BK.yyMM.xxx`, phát lệnh) → Cổng nhà xe; phiếu vận chuyển `VC.yyMM.xxx`; 3 tab Điều vận (kế hoạch theo B/L · Vendor phân bổ & gán xe từng cont · theo dõi xe đang chạy) + nút Nhắc Zalo; cổng nhà xe desktop `/vendor/` (tài khoản riêng nhà xe, đăng nhập 3 yếu tố, tự đăng xuất khi nhàn rỗi, quản lý đội xe/tài xế, Excel mẫu/import, ghép cont 2×20', điều độ mở chuyến thay nhà xe); QR lệnh tài xế dạng SVG + tin Zalo; khoá bất biến hành trình (cấm sửa/xóa/lùi bước khi xe đã chạy); tự sinh phiếu giao hàng; OCR hoá đơn dạng cắm-rút có nhập tay dự phòng (`apps/gss/ocr.py`); hàng đợi ngoại tuyến IndexedDB cho trang tài xế; tìm theo MBL/HBL/cont thứ 2; sửa VGM; tài liệu triển khai `15-deployment-guide.md`.

**Tình trạng mục cũ:** X1 xong (ẩn tab tạm ứng BIM + bỏ gọi API 403, chưa kiểm lại bằng trình duyệt) · F3 một phần (nhà xe đã có tài khoản + token, chưa OTP) · F4 một phần (khung OCR có, chưa nối nhà cung cấp) · F6 một phần (hàng đợi IndexedDB có, chưa kiểm trên máy thật) · còn nguyên: F1, F2, F5, F7, X2, X3, X4, X5, X6 (X6 nay có thể kiểm, vì cổng nhà xe đã làm lại).

**Lệch quy ước cần dọn:** `CHANGELOG.md` viết theo kiểu "Cập nhật N" quá dài, thiếu số `03-features.md`/`04-user-guide.md`/`README.md` chưa phản ánh phần mới; mục 4 file này là bản 09/11, đọc kèm mục 5.

## 6. Kiểm thử trình duyệt 15/11/2026 (stack 8086, `gss_admin`, cổng nhà xe, trang tài xế)

| # | Phát hiện | Mức |
|---|---|---|
| B1 | **[Quyết định 15/11: giữ nguyên giao diện BIM mới, không gắn lại tab cũ; chức năng cần thiết phải đưa vào màn BIM hiện có — xem mục 7]** **Mất lối vào các màn GSS:** commit `740ad10` rút `GROUPS` trong `static/js/gss/console.js` còn mỗi `dashboard`, nên Bảng kê đối soát, Chi hộ & hoá đơn, Biểu giá, Quy tắc DEM/DET, Đối soát cước nhà xe, Mẫu phiếu giao hàng, Khách hàng, Địa điểm, Phương tiện theo nhà xe, Quét QR không còn nút mở trên menu (màn vẫn đăng ký trong `GSSApp.screens` và vẫn dựng được bằng `GSSApp.show('<tên>')`, nhưng `GSSApp.go()` chỉ còn mở Dashboard). Cần quyết: gắn lại vào tab, hay thay bằng màn BIM mới | Nặng |
| B2 | `seed_gss_demo --create-admin` chạy lại bị `IntegrityError` (trùng `DEMO-KHO`), không idempotent; mật khẩu trong `gss_local_credentials.txt` cũ (không khớp tài khoản) | Vừa |
| B3 | Trang tài xế `/q/`: nút "Ghi nhận đã qua" và "Chụp ảnh hoá đơn" cao 42px (< 44px chuẩn hiện trường) | Nhẹ |
| B4 | Dữ liệu thử để lại trên DB local: tài khoản cổng `qa_hoangnam` (nhà xe Hoàng Nam), đầu kéo `99Z-999.99` | Nhẹ |

Đã đạt: 8 mục sidebar 0 lỗi JS/API (hết 403 `/api/accounting/advances/`, X1 xong); tab kế toán chỉ còn Sổ quỹ + Khoản chi hộ; cổng nhà xe đăng nhập 3 yếu tố, 3 tab tải được, không lộ giá/khách, thêm nhanh đầu kéo ghi thành công; trang tài xế mobile không cuộn ngang, không lộ khách/giá.


## 7. Đánh giá mở rộng tính năng (15/11/2026) – giữ giao diện BIM hiện tại

Nền kiểm tra: `qa.py verify` đạt (build khớp, migration, check, test `apps.gss apps.dispatch apps.billing`). Nguyên tắc: không dựng lại tab GSS cũ; đưa chức năng cần thiết vào màn BIM đang có.

| Ưu tiên | Hạng mục | Đặt ở đâu | Công | Phụ thuộc |
|---|---|---|---|---|
| P0 | Đưa **Biểu giá, Bảng kê đối soát, Chi hộ & hoá đơn** vào Tài chính & Kế toán (nhóm "Quyết toán & Đối soát"); chốt X3 (một đường đối soát) | tab mới thay "Khách Hàng"/"Đối Tác 3PL" cũ | Vừa | quyết X3 |
| P0 | Đưa **Quy tắc DEM/DET** và **Mẫu phiếu giao hàng** vào Cài đặt (Tài Chính & Quản Trị / Khách Hàng & Đối Tác) | Cài đặt | Nhỏ | — |
| P1 | **Báo cáo GSS** thay báo cáo BIM (lãi/lỗ theo B/L, theo nhà xe, cont theo trạng thái, DEM/DET sắp hạn, công nợ nhà xe/khách) – X2 | Báo cáo | Vừa | P0 (cần Biểu giá để có số) |
| P1 | Dọn phần BIM cũ (tạm ứng, quỹ điều vận, quyết toán tài xế), SQLite fallback, `.delete()` pháp lý, pill trong bảng (backlog #2, #5, #6, #8) | billing + ui-ux | Vừa | sau P0 |
| P1 | Sửa nhỏ: seed idempotent (B2), nút tài xế ≥44px (B3), chốt Nhân sự GSS (X5) | — | Nhỏ | quyết X5 |
| P2 | **Chặng/Lượt xe** (F1): giao diện gán chặng, tối đa 2 TEU/lượt, mẫu tuyến | Điều vận | Vừa | cần nhu cầu thật (hiện ghép 2×20' đã có ở cổng nhà xe) |
| P2 | OTP/Zalo ZNS/SMS (F3), OCR hoá đơn nối nhà cung cấp (F4) | cổng nhà xe, chi hộ | Vừa | chọn nhà cung cấp, chi phí |
| P2 | Kiểm thử thiết bị thật: camera QR, offline tài xế (F6) | trang `/q/` | Nhỏ | điện thoại thật |
| P3 | LCL theo kiện, giao nhiều điểm đủ bộ (F2) | Booking/Điều vận | Lớn | có khách LCL |
| P3 | S3/MinIO + Celery (F5); VPS + domain + push GitHub | hạ tầng | Vừa | quyết hạ tầng |
| Tài liệu | Cập nhật `03-features.md`, `04-user-guide.md`, rút gọn `CHANGELOG.md` theo phần mới 11–13/11 | docs | Nhỏ | — |

Cần chốt: X3 (một đường đối soát), X5 (nhân sự GSS gồm gì), F7 (7 điểm đặc tả), Q1 (7 vai trò), nhà cung cấp OTP/OCR.

## 8. Đối chiếu kế hoạch GSS (PDF "GPX_ Build Application Plan", gồm bổ sung 09/11/2026) với hiện trạng 15/11/2026

Ký hiệu: ✔ đã có · ◐ một phần · ✘ chưa có. "UI mất" = máy chủ còn, giao diện không còn lối vào (mục 6, B1).

| Mục kế hoạch | Tình trạng | Ghi chú |
|---|---|---|
| B1 Tờ khai, B/L, danh sách cont (dán/import), seal, NCC, cảng xuất/nhận, nhiều nơi giao, depot, hạn lệnh | ✔ | `BookingOrder`, `BookingContainer`, `CustomsDeclarationRef` |
| B1 Đính kèm bộ chứng từ nhập khẩu vào đơn | ✔ | giao diện đính kèm + xoá mềm trên Booking mới |
| B1 Chọn mẫu phiếu giao hàng theo khách | ◐ | chọn mẫu trên form Booking ✔ (15/11); màn tạo/sửa mẫu và gán cho khách vẫn **UI mất** |
| B2 Danh sách cont theo B/L, gán Vendor trực tiếp/hàng loạt | ✔ | Booking + tab Phân bổ |
| B2 Excel mẫu phân bổ + import có kiểm lỗi | ✔ | đã nối trên Booking mới (`containers.js`), có test hai pha |
| B2 In lệnh tổng/chi tiết | ✔ | |
| B2 "Gửi lệnh" → email từng Vendor kèm link token | ◐ | nút gửi hàng loạt + test ✔ (15/11); chưa gửi SMTP thật |
| B3 Cổng nhà xe: droplist, thêm nhanh, Excel, sửa cont/xe/tài, ghép 2×20' | ✔ | đã thử đăng nhập + thêm nhanh |
| B4 Chia tuyến đa chặng (Cát Lái → Sóng Thần → Đắk Nông → Nhà máy → Depot) | ◐ | model `Leg/TruckRun/RouteTemplate` + API; **chưa có giao diện** (F1) |
| B4 Tài xế QR, ghi chú điểm đến/cấm đường, mốc trạng thái, qua trạm/bãi, ≤10 ảnh/bước | ✔ | trang `/q/` |
| B4 Đổi cont rỗng khi hạ; street-turn | ✔ | |
| B5 Tự sinh phiếu giao hàng theo mẫu khách | ✔ | `auto_delivery_note_for_trip` |
| B5 Chuyến xong tự sang đối soát | ◐ | JobCharge tự áp ✔; **Biểu giá/Bảng kê UI mất** |
| 4.1 Nút chụp theo nghiệp vụ, đổi tên file tự động, timemark, cây `/Storage/...` | ✔ | `apps/gss/docs.py`, `gss_attachments.py` |
| 4.2 OCR hoá đơn nâng/hạ (MST, ký hiệu, số, mã tra cứu, tiền) | ◐ | đọc QR + nhập tay + khung `ocr.py`; chưa có engine OCR |
| 4.2 Tự tải PDF/XML hoá đơn gốc | ✘ | cần API nhà cung cấp |
| 4.3 QR container/chuyến; QR seal kiện LCL | ✔ / ◐ | container ✔; kiện LCL có nền, chưa kiểm sâu |
| 4.4 Quản lý bãi nhập-xuất-tồn | ✔ | tab Bãi Container & Quét QR |
| 4.5 Dashboard theo cont + vendor, ghép cont tự co chữ, Trip Card drill-down | ✔ | |
| 4.6 Tra cứu theo B/L/cont | ✔ | Dashboard → Tra cứu |
| 4.6 Bảng kê đối soát khách/vendor | ◐ | máy chủ ✔, **UI mất** |
| 5 Web responsive + mobile web cho tài xế/bãi | ✔ | |
| 5 Zalo Mini App / app di động | ✘ | hiện là mobile web |
| 5 Nén ảnh trên thiết bị; storage middleware | ◐ | nén ✔; lưu local, chưa S3 |
| 5 RBAC + token riêng mỗi link Vendor | ✔ | |
| **09/11 Kết nối Zalo: khách nhắn nhóm Zalo, kéo dữ liệu về chung với team** | ✘ | yêu cầu mới, chưa có trong BRD repo; cần làm rõ (xem dưới) |

### Kế hoạch triển khai (đã xếp lại theo đúng thứ tự của PDF, 15/11/2026)
1. **Đợt 1 – Bước 1–3 (đang làm, đã xong phần dưới, CHƯA commit):**
   - ✔ Excel phân bổ xuất/nhập có kiểm lỗi, gán trực tiếp/hàng loạt, in lệnh tổng/chi tiết, Excel và ghép 2×20' của nhà xe: đã có sẵn trên màn Booking mới và có test.
   - ✔ «Lưu & Phát Lệnh» nay gửi email lệnh thật (trước đó không gửi khi nhà xe đã giao theo cont) + email liệt kê số cont; đã chạy trên stack local (backend console), **chưa gửi SMTP thật**.
   - ✔ Chọn mẫu phiếu giao hàng trên form Booking + màn «Quản lý mẫu» (tạo/sửa/xóa/xem trước/gán cho khách); đã thử trên trình duyệt với 2 mẫu cho 2 khách (Minh Phúc, Đắk Nông XNK).
   - ✔ Đính kèm bộ chứng từ nhập khẩu: giao diện và xoá mềm đã có.
   - ◐ **Còn lại:** thử SMTP thật; khối «Chia cont cho nhà xe» (`vendor-allocations.js`) đang nằm trong vùng ẩn của trang Booking (luồng thật ở màn Lệnh điều vận) — cần quyết định bỏ hay giữ; biển số đầu kéo được chuẩn hoá bỏ dấu chấm (51C-12345) nhưng rơ-moóc giữ nguyên (51R-456.78); truy cập thẳng `/sales` trả 404 (đi qua menu thì vào được).
1b. **Dashboard Tổng quan (15/11/2026, chưa commit):** đã xong bố cục 4 vùng, cài đặt hiển thị, 6 thẻ GSS cho Giám đốc và tab Ma trận nhà xe. Còn lại: thẻ «Tài chính & Quỹ» vẫn tính từ dữ liệu BIM (chưa nối sổ cái GSS); các góc nhìn khác (Kế toán, Điều vận, Kinh doanh, Đội xe, Nhân sự) vẫn dùng thẻ BIM cũ.
2. **Đợt 2 – Đa chặng (Bước 4):** giao diện chuỗi chặng Cát Lái → Sóng Thần → Đắk Nông → Nhà máy → Depot, mốc qua trạm và timeline trên Trip Card.
3. **Đợt 3 – Đối soát (mục 4.6), tối giản:** lọc B/L ↔ số cont ↔ khách ↔ nhà xe trên chuyến hoàn tất, xuất bảng kê khách và nhà xe; Biểu giá/Chi hộ chỉ làm đến mức bảng kê cần; chốt X3.
4. **Đợt 4 – Hoá đơn:** chọn engine OCR hoặc nhà cung cấp, nối tự tải XML/PDF.
5. **Đợt 5 – Zalo:** làm rõ phạm vi (xem câu hỏi), rồi làm kênh nhận tin.
6. **Đợt 6 – Mở rộng:** kiện LCL đầy đủ, báo cáo GSS (X2), dọn BIM cũ, Zalo Mini App, S3.

### Câu hỏi cần chốt cho yêu cầu Zalo 09/11
Zalo không cho đọc tự do nhóm chat cá nhân; hướng khả thi phải qua Zalo OA/nhóm của OA do Zalo duyệt (cần xác minh điều kiện hiện hành với Zalo trước khi cam kết). Cần anh cho biết: (a) khách nhắn vào nhóm Zalo nào (nhóm thường hay OA), (b) muốn "kéo về" tin nhắn, ảnh hay chỉ trạng thái, (c) dữ liệu kéo về gắn vào B/L/chuyến tự động hay người xử lý gắn tay.

## 9. Tab Điều vận và Quản lý Vendor (15/11/2026)

Đã làm (xem CHANGELOG): 4 tab chữ thường, tab Quản lý Vendor, hạn dùng/thu hồi link tài xế (`qr_expires_at`, migration `dispatch.0003`). Test backend đạt.
**Chưa kiểm:** chưa xem bằng trình duyệt trên stack 8086 (cần khởi động lại stack để áp migration, chờ anh đồng ý); chưa đo Visual Gate 1920/1440/1366.
| # | Việc còn lại | Mức |
|---|---|---|
| V1 | Trang tài xế `/q/` hiện báo gì khi link hết hạn/thu hồi (hiện trả 404): cần thông báo rõ "link hết hạn, liên hệ điều vận" | Vừa |
| V2 | Link nhà xe chưa có nút gửi email/Zalo trực tiếp từ tab Quản lý Vendor (đang sao chép tay) | Nhẹ |
| V3 | Tab Phân bổ & gán xe lấy từ phiếu chia (`BookingVendorAllocation`); booking chưa phân bổ cho nhà xe nào vẫn ở tab Lệnh điều độ | Ghi nhận |
| V4 | Chế độ "Theo bước hành trình" là bản gọn (6 cột); chưa có hình xe `GSSTruck` như Dashboard | Nhẹ |


## 10. Phát hiện khi rà soát 20/11/2026

| # | Việc | Vị trí | Mức |
|---|---|---|---|
| R1 | Nút «In» (phiếu vận chuyển) gọi hàm `printTripSheet` chưa từng được định nghĩa (thêm từ `a697d7d`); bấm không có phản hồi. Cần chốt mẫu phiếu rồi viết hàm, hoặc ẩn nút. `qa.py audit` báo FAIL mục handler | `static/js/src/app/dispatch/transport-order.js:216` | Vừa |
| R2 | Deploy VPS thất bại 4 lần (15/11): secret `VPS_SSH_KEY` lỗi định dạng (`error in libcrypto`); chưa có `VPS_HOST_KEY`. Nạp lại secret rồi chạy lại workflow | GitHub Settings → Secrets | Nặng |
| R3 | Bật bảo vệ nhánh `master` (cấm force-push, bắt CI xanh) và Dependabot alerts; xử lý 9 PR Dependabot (Django 6, Python 3.15 phải qua `verify --full`); cân nhắc chuyển repo sang Private; gắn tag phiên bản và thêm mã commit vào `/healthz/` | GitHub, `core/health.py` | Vừa |
| R4 | Rà lại tài liệu kế thừa BIM (02, 03, 04, 05, 07, 08, 09) và bổ sung tài liệu phần mới 17–20/11: phân quyền theo tab, Nhật ký hoạt động, bộ mã chứng từ 5 tầng, cổng nhà xe toàn màn hình | `docs/` | Nhẹ |
| R5 | `SITE_URL` (biến GitHub) đã đặt sang domain có chứng chỉ hợp lệ và bỏ `curl -k` (21/11). Còn lại: cấu hình bản sao lưu ngoài máy chủ (`OFFSITE_REMOTE`/`BACKUP_AGE_RECIPIENT`) và nạp secret `VPS_HOST_KEY` | GitHub Secrets, `.env` VPS | Vừa |
| R6 | Bản sao về máy local: tạo khoá SSH riêng + user chỉ đọc trên VPS, điền `config.json`, chạy `register_backup_task.ps1`, thử một lần kéo thật và một lần khôi phục từ bản local (`scripts/pull_backup_local.ps1`, runbook mục 7) | máy local + VPS | người dùng | Nặng |
| R7 | Đóng RLS fail-open + `company` NOT NULL, 2FA/đổi đường `/admin/`, WAL/PITR, `pip-audit` (xem `docs/16` mục 5b, 5c) | `core/rls.py`, `config/urls.py` | backend + security | Nặng |

## 11. Hành chính & Nhân sự – H1 đến H5 (01/12/2026)

Xong: H1 (KPI hồ sơ, người phụ thuộc), H2 (hợp đồng + phụ lục), H3 (chấm công), H4 (chính sách + bảng lương + hạch toán sổ cái), H5 (nghỉ phép, tuyển dụng, tài sản), ngày phép cài đặt được, «Đơn nghỉ của tôi» ở menu Profile. Nghiên cứu: [`18-hr-admin-research.md`](18-hr-admin-research.md).

| # | Việc còn lại | Ghi chú | Mức |
|---|---|---|---|
| W1 | **Phân hệ workflow duyệt riêng** (người duyệt nghỉ phép theo cấp, duyệt bảng lương nhiều bước, thông báo) | Anh quyết làm sau; hiện quyền duyệt dựa vào dòng quyền `Duyệt` của từng tab | Cao |
| T1 | **Kế toán xác nhận chính sách lương mặc định** (giảm trừ 15,5tr / 6,2tr; trần BHXH 46,8tr = 20 × lương cơ sở 2,34tr; biểu thuế 7 bậc và 5 bậc từ 01/07/2026; tỷ lệ BH). Số do tôi nhập từ tài liệu BIM + hiểu biết chung, **chưa đối chiếu văn bản gốc**. Không xác nhận thì không chốt sổ được | Bắt buộc trước khi dùng thật | Cao |
| T2 | Chưa xử lý: trần đóng BHTN theo lương tối thiểu vùng (20 lần), trần đoàn phí công đoàn, thôi việc giữa tháng chia theo ngày dương lịch, hai hợp đồng chồng nhau trong một tháng (hiện lấy hợp đồng bắt đầu muộn nhất), giảm trừ người phụ thuộc theo từng tháng đủ điều kiện, quyết toán thuế TNCN cuối năm, thai sản/ốm (BHXH chi trả) | Cần kế toán chốt quy tắc | Vừa |
| T3 | Phiếu lương cho từng nhân viên tự xem (hiện chỉ người có quyền `payroll`); in phiếu mới ở dạng cửa sổ in đơn giản, chưa theo mẫu công ty | | Nhẹ |
| T4 | Hợp đồng chưa đính kèm file scan (nên đưa vào kho chứng từ `apps/documents`, cần thiết kế quyền xem) | | Vừa |
| T5 | Nhóm «Hành chính & Kế toán» (`LEAD_ADMIN_ACC`) chưa tự có quyền duyệt nghỉ / tuyển dụng / tài sản / hợp đồng; phải gán nhóm Nhân sự cho từng người | Chờ phần người duyệt | Nhẹ |
| N4 | `Employee` vẫn dùng khoá số trong URL (`employees/<id>/`, `contracts?employee_code`) và chưa có `public_id` (bất biến 4); các bảng mới đã dùng `public_id` | Đổi `Employee` ảnh hưởng nhiều nơi: làm riêng, kèm migration dữ liệu | Vừa |
| N5 | Lỗi có sẵn: `printTripSheet` được gọi trong `dispatch/transport-order.js:220` nhưng không có định nghĩa → `qa.py audit` FAIL «Handler không có định nghĩa» | Không thuộc HC-NS | Nhẹ |
| N6 | **Chưa kiểm thủ công trên trình duyệt** (stack 8086 chưa build lại / chưa migrate vì cần anh cho phép); mới có test tự động + test render trang | Cần cho phép dựng lại stack 8086 | Vừa |
| N7 | Ứng viên chưa có file CV; số ngày phép chưa tự cộng dồn sang năm sau | | Nhẹ |
| N8 | Chấm công xoá ô là xoá cứng dòng `DailyAttendance` (có nhật ký kiểm toán, khoá khi đã chốt lương) | Nếu cần giữ vết tuyệt đối thì đổi sang xoá mềm | Nhẹ |

## 12. Kho tài liệu thống nhất – các đợt sau (04/12/2026, thiết kế ở `docs/17` mục 6e)

Đợt 1 xong (bảng `Document*`, đường dẫn chuẩn, ACL theo kho, nhật ký truy cập, đính kèm công việc/chat).

| # | Việc còn lại | Đợt | Mức |
|---|---|---|---|
| K1 | Nén tổng quát theo `archive_unit` (B/L, tháng, chủ thể, năm); công việc gắn chuyến vào gói B/L; chat nén theo tháng; bỏ hạn chat 30 ngày | 2 | Nặng |
| K2 | Di chuyển file cũ về kho chuẩn (mở rộng `rename_stored_files`): `booking_files`, `customs_docs`, `receipts`, `gss_delivery_notes`, `depot`, `gss_docs/orig`, `office_tasks`, `chat_attachments`, `company_news`, `personnel`; đăng ký `Document` cho `TripDocument` cũ | 2 | Nặng |
| K3 | Vá ACL các thư mục còn `return True` trong `core/media_views.py` (đợt 2 khi đã di chuyển) | 2 | Nặng |
| K4 | Hồ sơ nhân sự (CCCD, GPLX, HĐLĐ) nhãn C3 và giấy tờ xe có cảnh báo hết hạn; khóa quyền module mới trong `core/access.py` | 3 | Vừa |
| K5 | Thông báo, quyết định, chính sách nội bộ (CORP), phiên bản `supersedes` | 4 | Vừa |
| K6 | Mã hóa tệp C3 (khóa ngoài kho), giao diện xem `DocumentAccessLog`, WORM, `verify_stored_files` định kỳ, offsite đã thử khôi phục | 5 | Nặng |
| K7 | Kế toán/pháp chế xác nhận thời hạn lưu mặc định; chốt ai xem C3 ngoài HR và Giám đốc | – | Nhẹ |
