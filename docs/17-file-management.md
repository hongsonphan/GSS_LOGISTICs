# 17. Phân hệ Quản lý Chứng từ (kho file hiện trường)

> Trạng thái: **ĐẶC TẢ NHÁP** (chốt cùng người dùng 30/11/2026). Chưa có mã. Sửa đặc tả này trước khi viết mã.

## 1. Mục tiêu
Kho lưu và quản lý file tài xế chụp gửi về (EIR, POD, seal, sự cố, hóa đơn...). Lưu có cấu trúc, tìm nhanh, điều phối duyệt, cảnh báo thiếu, nén lưu trữ sau n tháng mà vẫn giữ đủ chứng từ.

## 2. Đã chốt
| Mục | Quyết định |
|---|---|
| Trục thư mục vật lý | `<MÃ>_Storage/[Năm_Tháng]/[Số_BL]/[Số_Cont]/[Chung_Tu_Hanh_Trinh \| Hoa_Don_Nang_Ha_OCR]/` (giữ nguyên `apps/gss/docs.py`) |
| Quản lý theo Khách hàng | Bộ lọc và chế độ xem nhóm Khách > Tháng > B/L > Cont (không đổi thư mục vật lý) |
| Chức năng bản đầu | Tìm và lọc; xem ảnh và duyệt; tải zip theo B/L hoặc cont; cảnh báo thiếu chứng từ |
| Số file | Tối đa **10 file mỗi chặng mỗi chuyến** (chốt 30/11; `MAX_FILES_PER_STAGE` trong `gss_workflow.py`, không đếm file đã gỡ mềm); 3 chặng nên tối đa 30 file mỗi chuyến, không giới hạn theo B/L |
| Xóa | Chỉ xóa mềm, giữ vĩnh viễn (bất biến số 1) |
| Nén lưu trữ | Sau n tháng (mặc định **6**, khai báo trong cài đặt phân hệ) gom theo B/L thành zip; kiểm zip đủ và đúng checksum thì xóa ảnh lẻ trên đĩa; bản ghi và nội dung chứng từ vẫn còn |
| Quyền | Điều phối + kế toán xem; điều phối duyệt; nhà xe chỉ thấy file chuyến của mình qua Vendor Link |
| Tách bảng | Làm ngay: `StoredFile` + `DocumentLink` |

## 2b. Quy tắc tự đổi tên file (chốt 30/11/2026, đã vào mã)
Mọi file chứng từ (ảnh chụp, PDF, XML/ảnh hóa đơn, biên lai) được **đổi tên chuẩn ngay khi lưu**, bất kể tên gốc trên máy (`IMG_001.jpg`, `image.png`...):

`[Số_BL]_[Số_Cont]_[Mã_Vendor]_[Loại]_[YYYYMMDD]_[STT].[đuôi]` — ví dụ `HBL987654_MSCU1234567_VND01_INV_20261130_01.jpg`

- **Số B/L:** HBL, không có thì MBL, rồi số booking. **Loại:** `EIR` (phiếu EIR: chặng Nhận và Hạ rỗng), `POD` (biên bản giao), `INV` (hóa đơn nâng hạ, biên lai chi hộ).
- **STT** (≥ 2 chữ số) = số lớn nhất đang có của (B/L, cont, nhà xe, loại) trong thư mục + 1. File gỡ mềm vẫn nằm trên đĩa nên số không bị dùng lại; không bao giờ trùng tên. `EIR` của chặng Nhận và Hạ rỗng đếm chung.
- **Thư mục:** `<MÃ>_Storage/[Năm_Tháng]/[Số_BL]/[Số_Cont]/Chung_Tu_Hanh_Trinh/` (EIR, POD) và `.../Hoa_Don_Nang_Ha_OCR/` (INV); `<MÃ>` = `GPX` cho công ty mặc định, `C<mã số>` cho công ty khác. Tháng tính theo ngày tạo chuyến, khớp cây trên màn hình và trong zip.
- **Tên trên đĩa = tên trong zip.** Bản gốc chưa xử lý (có EXIF) giữ ở `gss_docs/.../orig/` làm bằng chứng, không dùng làm tên chuẩn.
- File lưu trước quy tắc này được đưa về chuẩn bằng lệnh `rename_stored_files` (mục 6c-C).
- Mã: `apps/gss/docs.py` (`new_storage_path`, `save_standard`), `apps/dispatch/gss_attachments.py`, `apps/gss/claims.py`. Chưa chốt: số cont dùng cho ảnh chặng Hạ rỗng khi đổi vỏ (hiện theo số cont của chuyến).

## 3. Mô hình dữ liệu (đề xuất)

**`documents.StoredFile`** – một file vật lý (PublicIdModel, CompanyOwnedModel, TimeStamped, SoftDelete)
- `rel_path` (đường dẫn dưới MEDIA_ROOT), `original_name`, `mime`, `size_bytes`, `sha256`
- `source` (DRIVER_APP / OFFICE_UPLOAD / VENDOR_LINK), `uploaded_by_label`
- `capture_meta` (JSON: EXIF/GPS, giờ thiết bị, giờ máy chủ, camera/thư viện)
- `storage_state`: `LIVE` | `ARCHIVED`; khi ARCHIVED: `archive` (FK `ArchiveBundle`), `archive_member` (tên file trong zip)

**`documents.DocumentLink`** – gắn file vào nghiệp vụ (một file có thể gắn nhiều nơi)
- `file` (FK StoredFile), `company`
- Đích gắn (một trong): `trip` (DispatchTrip), `leg`/B-L/booking (gss), `cost_claim`
- `document_type`, `workflow_stage`, `sequence_no`, `title`
- Duyệt: `is_verified`, `verified_by`, `verified_at`, `reject_reason`
- OCR: `ocr_raw_text`, `ocr_confidence`, `extracted_container_no`, `extracted_seal_no`

**`documents.ArchiveBundle`** – một gói zip lưu trữ
- `bl` (hoặc khóa gom), `rel_path`, `size_bytes`, `sha256`, `file_count`, `created_at`, `verified_at`

**`documents.DocumentSettings`** (mỗi công ty một dòng)
- `archive_after_months` (mặc định 6), `archive_enabled`, `max_files_per_stage` (10)

**Điều chỉnh khi làm GĐ1 (30/11):** `TripDocument` giữ vai `DocumentLink` cho chuyến/chặng (đã có loại, chặng, duyệt, OCR; đổi tên bảng sẽ vỡ ~20 file) và thêm `stored_file` (FK) + `reject_reason`. `TripDocument.save()` tự tạo/gắn `StoredFile` theo `file_path`, nên 5 điểm ghi cũ giữ nguyên hợp đồng. Liên kết với B/L/đề nghị thanh toán suy ra qua chuyến; bảng liên kết riêng chỉ thêm khi có file gắn trực tiếp vào B/L.

Cũ: `TripDocument` hiện có được chuyển dần sang `StoredFile` + `DocumentLink` bằng migration dữ liệu có kiểm đếm; giai đoạn chuyển tiếp giữ `TripDocument` đọc được, API cũ trả đúng khóa JSON cũ (`file_path`...).

## 4. Điểm phải giữ hợp đồng khi chuyển
Các chỗ đang ghi/đọc: `apps/dispatch/api_views/driver.py`, `trip_documents.py`, `trips.py`, `gss_attachments.py`, `gss_workflow.py`, `timeline_service.py`, `gss/claims.py`, `gss/docs.py`, `qr_tracking/api.py`, `depot_yard`, `exceptions`. Quy tắc 10 file/chặng và trạng thái chỉ đổi qua `gss_workflow.py` không đổi.

**Lỗ hổng sẵn có cần vá ở GĐ2:** `core/media_views.py` chỉ kiểm quyền theo công ty với đường dẫn bắt đầu bằng `documents/` hoặc `receipts/`; ảnh mới nằm ở `Storage/...` nên người dùng đăng nhập ở công ty khác mở được nếu biết URL. Phải đưa `Storage/` và `Archive/` vào kiểm quyền qua `StoredFile` (và cho phép tài xế/khách như cũ qua cookie phạm vi).

## 5. Nén lưu trữ (lệnh quản trị, chạy định kỳ)
1. Chọn B/L đã đóng hồ sơ và file cuối cùng cũ hơn n tháng.
2. Tạo `Archive/[Năm]/[Số_BL].zip`, ghi `sha256`, mở lại zip đối chiếu từng file (tên, kích thước, sha256).
3. Chỉ khi 100% khớp: đặt `storage_state=ARCHIVED`, rồi xóa ảnh lẻ trên đĩa. Lỗi bất kỳ: giữ nguyên ảnh lẻ, ghi nhật ký.
4. Xem một file đã nén: giải nén riêng file đó (không giải cả gói). Có chế độ `--dry-run`.
5. Zip nằm trong phạm vi sao lưu (`docs/16-data-security-dr.md`).

## 6. Màn hình
Cây thư mục trái, lưới ảnh phải; thanh lọc (khách, nhà xe, tài xế, loại, chặng, ngày, trạng thái duyệt); KPI (số file, dung lượng, chặng thiếu chứng từ); modal xem ảnh (GPS, giờ chụp, Duyệt/Trả lại kèm lý do); nút tải zip theo B/L hoặc cont. Theo `docs/10-ui-ux-guidelines.md`.

## 6a. Luồng chứng từ: đính kèm → đối chiếu → bổ sung → lưu trữ (05/12/2026)
**Trạng thái một chứng từ:** *Chờ đối chiếu* (mới tải) → *Đã duyệt* | *Cần bổ sung* (điều vận trả lại kèm lý do) → khi tài xế/nhà xe chụp lại đúng chặng + loại thì bản bị trả thành *Đã thay thế* (`TripDocument.is_superseded`).

1. **Đính kèm (một đường tải duy nhất: `gss_attachments.add_attachments`).** Tài xế (QR), nhà xe và điều vận cùng đi qua hàm này; đường cũ `POST /api/trips/<mã>/documents/` chỉ còn là lớp bọc, bắt buộc có hình. Loại chứng từ do người tải chọn theo chặng (`gss_workflow.STAGE_DOC_TYPES`): Nhận = EIR lấy cont (bắt buộc), Seal, Ảnh vỏ cont, Phiếu cân; Giao = POD (bắt buộc), Seal, Phiếu cân, Sự cố; Hạ rỗng = EIR hạ cont (bắt buộc), Ảnh vỏ cont, Sự cố. Hóa đơn và file booking chỉ do văn phòng tải. Mỗi chặng tối đa 10 file.
2. **Kiểm tra thiếu.** Chuyển bước Lên xe / Giao xong / Hạ rỗng chỉ qua được khi có ít nhất 1 file đúng loại bắt buộc của chặng và chưa bị trả lại (`gss_workflow.stage_file_count`). Nút "Thiếu chứng từ" và chốt đối soát cước dùng cùng quy tắc; chứng từ bị trả lại hiện là "Bị trả lại, chờ bổ sung".
3. **Đối chiếu và duyệt.** Điều vận bấm vào hình ngay ở trang chi tiết chuyến (hoặc ở tab Chứng từ) để **Duyệt** / **Trả lại** (lý do ≥ 5 ký tự). Khi đã đối chiếu xong bấm **Hoàn tất đối chiếu** (`POST /api/documents/trips/<mã>/complete-review/`, quyền Duyệt): duyệt hết file đang chờ; chặn khi còn yêu cầu bổ sung chưa được đáp ứng hoặc chặng đã qua mà thiếu chứng từ bắt buộc; ghi nhật ký `DOCS_REVIEW_DONE`.
4. **Phản hồi.** Chứng từ bị trả lại là *yêu cầu bổ sung đang mở*: hiện trên trang QR của tài xế (kèm nút chụp lại đúng loại, kể cả khi chuyến đã Hạ rỗng) và ở cổng nhà xe (khung đỏ "Điều vận yêu cầu bổ sung chứng từ"). Dữ liệu: `doc_requests` trong `/api/qr/t/<token>/` và `/api/vendor/portal/tracking/`.
5. **Lưu trữ.** Như mục 5 (nén theo B/L sau n tháng); việc duyệt không chặn nén.

Migration `documents.0006`: thêm `is_superseded`; chứng từ cũ (loại EIR lấy / POD / EIR hạ, chưa có chặng, tự "Đã duyệt") được gán chặng theo loại và đưa về *Chờ đối chiếu*.

## 6b. API (GĐ2, đã có)
Quyền phân hệ `documents` (Xem / Duyệt / Xuất / Sửa), mặc định: Admin, Giám đốc đủ quyền; Điều vận Xem + Duyệt + Xuất; Kế toán Xem + Xuất; Phụ tá điều vận không Duyệt; tài xế không có quyền.

| URL | Phương thức | Quyền | Việc |
|---|---|---|---|
| `/api/documents/files/` | GET | Xem | Danh sách, lọc `q, customer, vendor, type, stage, month, date_from, date_to, verify, bl, cont`, `page` (60/trang). `id` = `public_id` của StoredFile |
| `/api/documents/tree/` | GET | Xem | Cây Tháng > B/L > Cont (đếm file), cùng bộ lọc |
| `/api/documents/summary/` | GET | Xem | KPI: số file, dung lượng, chờ duyệt, bị trả lại, chặng thiếu chứng từ |
| `/api/documents/missing/` | GET | Xem | Chuyến đã qua bước cần chứng từ nhưng chặng chưa có file (theo `gss_workflow`) |
| `/api/documents/files/<public_id>/review/` | POST | Duyệt | `{action: approve\|reject, reason}`; trả lại bắt buộc lý do ≥ 5 ký tự |
| `/api/documents/trips/<mã chuyến>/complete-review/` | POST | Duyệt | Hoàn tất đối chiếu: duyệt hết file đang chờ của chuyến (xem 6a) |
| `/api/documents/zip/?bl=&cont=` | GET | Xuất | Zip theo B/L hoặc cont (cây Tháng/B/L/Cont, tên chuẩn) |
| `/api/documents/settings/` | GET, PUT | Xem / Sửa | `archive_enabled`, `archive_after_months` (1–120, mặc định 6) |

Đã vá `core/media_views.py`: `Storage/`, `gss_docs/` (bản gốc) chỉ mở được khi file gắn với chuyến thuộc công ty người xem; `Archive/` mở được khi người xem có quyền riêng **"Kho lưu trữ nén (mở zip Archive)"** (`documents_archive`, mặc định Admin và Giám đốc, cấp thêm được trong trang Phân quyền) và gói thuộc công ty của họ (có bản ghi `ArchiveBundle`).

Trang 404: mọi lỗi 404 dạng HTML dùng `templates/404.html` của GSS, kể cả khi `DEBUG=True` (`Custom404PageMiddleware`); link `/media/...` hiện lời nhắn riêng "Không mở được tệp này"; `/api/...` vẫn trả JSON `ERR_404`.

## 6c. Tổ chức lưu trữ chuẩn ERP và bảo mật (phân tích 30/11/2026)

### A. Nguyên tắc tổ chức
1. **CSDL là nguồn tra cứu, thư mục là bản đọc được bằng mắt.** Tìm kiếm luôn đi qua `StoredFile` + `TripDocument` (B/L, cont, chuyến, khách, nhà xe, loại, chặng, ngày, trạng thái duyệt, sha256, người gửi, giờ chụp, GPS) chứ không quét thư mục. Cây Tháng > B/L > Cont dùng để người khác mở ổ đĩa vẫn hiểu ngay, và để đóng gói theo B/L.
2. **Gốc theo công ty (đã làm):** `<MÃ>_Storage/` cho kho đang dùng, `<MÃ>_Archive/` cho gói zip lưu trữ. Công ty mặc định là `GPX` (`GSS_STORAGE_PREFIX`), công ty khác tự có `C<mã số>`. Trước đây đường dẫn không có tên công ty nên hai công ty trùng số B/L sẽ dồn file và STT vào cùng một thư mục trên đĩa; nay tách hẳn, nên cũng dễ sao lưu, xuất trả hoặc xóa theo công ty.
3. **Ba tầng vòng đời:** (1) `<MÃ>_Storage/` đang dùng, (2) `<MÃ>_Archive/<Năm>/<Số_BL>.zip` sau n tháng (GĐ4), (3) hết thời hạn lưu theo luật: không xóa cứng, chỉ chuyển kho lạnh/offsite. Thời hạn lưu chứng từ kế toán theo Luật Kế toán (thường 10 năm với chứng từ dùng ghi sổ): **cần kế toán/pháp chế xác nhận** trước khi ghi vào hệ thống.
4. **Bản gốc có EXIF** (`gss_docs/<chuyến>/orig/`) là bằng chứng. Đề xuất chuyển vào `<MÃ>_Storage/_Originals/` để cùng chính sách quyền, sao lưu và lưu trữ (chưa làm).
5. **Chỉ mục tìm kiếm khi dữ liệu lớn:** thêm cột chụp lại số B/L, số cont tại thời điểm tải lên trong `StoredFile` (cont có thể đổi vỏ, chuyến có thể đổi B/L), chỉ mục theo (công ty, B/L), (công ty, cont), (công ty, ngày); tìm gần đúng bằng PostgreSQL trigram khi cần (chưa làm).

### B. Bảo mật: hiện trạng và việc còn lại
| # | Hạng mục | Trạng thái | Ghi chú / việc cần làm |
|---|---|---|---|
| 1 | Cách ly công ty trên đĩa | ✔ | Gốc riêng mỗi công ty (mới làm) |
| 2 | Kiểm quyền mỗi lần mở file | ✔ | `media_views.py`: nhân viên theo công ty; tài xế chỉ chuyến của mình; khách chỉ POD qua cookie phạm vi; chưa đăng nhập = 404. Đã thêm `gss_claims/`, `gss_invoices/` (trước đây mở được nếu biết URL). Production: Nginx `/protected-media/` internal, không phục vụ `/media/` trực tiếp |
| 3 | Chống duyệt đường dẫn (path traversal) | ✔ | Tên và thư mục do máy chủ dựng từ dữ liệu đã làm sạch, `realpath` giới hạn trong thư mục media |
| 4 | Kiểm file tải lên | ✔ | Chỉ `.jpg .jpeg .png .pdf`, kiểm magic bytes, Pillow xác thực ảnh, ≤ 15 MB, ≤ 10 file/chặng. HTML/SVG buộc tải xuống |
| 5 | PDF chứa mã chủ động (JavaScript) | ◐ | Hiện cho xem trực tiếp trong trình duyệt. Nên quét ClamAV khi tải lên hoặc buộc tải xuống với PDF từ nguồn ngoài; chưa làm |
| 6 | Toàn vẹn (sha256) | ◐ | Hiện chỉ điền bằng lệnh `fill_stored_files`. Cần tính ngay khi lưu (làm ở GĐ4 cùng nén) và kiểm định kỳ để phát hiện file bị sửa/mất (docs/16 mục D5) |
| 7 | Nhật ký truy cập | ◐ | Có nhật ký duyệt, trả lại, gỡ chứng từ. **Chưa có** nhật ký ai mở/tải file, tải zip. Đề xuất bảng `DocumentAccessLog` (ai, lúc nào, file/B/L nào, IP) |
| 8 | Dữ liệu cá nhân (GPS, EXIF) | ◐ | Bản phái sinh được mã hóa lại bằng Pillow nên mất EXIF; bản gốc còn EXIF. Đề xuất chỉ quyền Sửa/Admin mới mở bản gốc |
| 9 | Chia sẻ ra ngoài | ✘ | Chưa có. Khi cần gửi khách: link ký số có hạn ngắn, thu hồi được, tối thiểu dữ liệu, giới hạn tần suất |
| 10 | Mã hóa lưu trữ | ✘ | Đĩa thường (docs/16 mục S6). Nên mã hóa ổ đĩa VPS và bản sao lưu |
| 11 | Sao lưu và khôi phục | ◐ | Có `backup_vps.sh`; sao lưu cùng máy, chưa offsite (docs/16 mục B1, mức Nặng). Zip lưu trữ phải nằm trong phạm vi sao lưu |
| 12 | Xóa | ✔ | Chỉ xóa mềm. File chỉ rời đĩa khi đã nén vào zip và kiểm đủ (GĐ4) |
| 13 | Ghi bất biến (WORM) | ✘ | Nên đặt file chỉ-đọc sau khi lưu; nén lưu trữ không ghi đè |
| 14 | Giới hạn tần suất tải lên (link công khai) | ◐ | Có throttle mặc định toàn API; chưa rà riêng cho `/api/qr/t/<token>/attachments/` |

### C. Lệnh đổi tên file cũ
`python manage.py rename_stored_files` (chạy thử, không đổi gì) rồi `--apply`. Đưa file về `<MÃ>_Storage/.../<tên chuẩn>`, kể cả ảnh biên lai/hóa đơn cũ; không xóa, không ghi đè; lỗi ghi CSDL thì trả file về chỗ cũ; đường dẫn cũ lưu ở `capture_meta['renamed_from']`; ghi nhật ký CSV vào `scratch/`; chạy lại an toàn. Đã chạy trên stack 8086 ngày 30/11: 37 file đã đổi, 0 lỗi, 1 bản ghi mẫu cũ không có file (bỏ qua).

## 6d. Nén lưu trữ (GĐ4, đã có mã)
- **Điều kiện B/L:** mọi chuyến chưa xóa đều đã Hạ rỗng hoặc Hủy, số chuyến Hạ rỗng ≥ số cont của booking, và chuyến Hạ rỗng muộn nhất cũ hơn n tháng (Cài đặt lưu trữ, mặc định 6; công ty phải bật "nén lưu trữ").
- **Quy trình một B/L** (`apps/documents/archive.py`): gom file LIVE (chứng từ chuyến, biên lai, hóa đơn) → băm sha256, nếu khác sha256 đã ghi lúc lưu thì **dừng, không xóa gì** (file bị sửa/hỏng) → ghi `<MÃ>_Archive/<Năm>/<Số_BL>.zip` qua file tạm → **mở lại zip, kiểm testzip + từng file đủ, đúng kích thước, đúng sha256** → chỉ khi 100% khớp mới ghi `ArchiveBundle`, đánh dấu `StoredFile` ARCHIVED, rồi xóa ảnh lẻ. Lỗi bất kỳ ở các bước trước: ảnh lẻ giữ nguyên, zip dở bị bỏ.
- **Bản ghi chứng từ luôn được giữ.** File đã nén vẫn xem được: khi mở `/media/...` máy chủ kiểm quyền như cũ rồi giải nén riêng đúng file đó; zip theo B/L/cont và màn hình Chứng từ cũng đọc được file đã nén. Gói zip chỉ mở trực tiếp được với quyền "Kho lưu trữ nén".
- **Lệnh:** `python manage.py archive_stored_files` (chạy thử) / `--apply` (nén thật, chỉ công ty đã bật) / `--force --months N` (kiểm thử thủ công) / `--restore <id gói>` (khôi phục về đúng vị trí cũ, kiểm sha256). Nên đặt cron mỗi đêm sau khi sao lưu (`scripts/backup_vps.sh`); gói `<MÃ>_Archive/` nằm trong thư mục media nên được sao lưu cùng.
- **sha256 ghi ngay khi lưu file** (`register_stored_file`).

## 6e. Kho tài liệu thống nhất (thiết kế chốt 04/12/2026, đợt 1 đã có mã)

**Mục tiêu:** một nơi lưu duy nhất cho mọi tài liệu (chứng từ chuyến, công việc, chat, hồ sơ nhân sự, giấy tờ xe, thông báo/quyết định...), có phân vùng, nhãn bảo mật, hạn lưu, nhật ký truy cập, nén và sao lưu theo cùng một logic. Tham chiếu: ISO 15489 (hồ sơ), ISO 27001 A.5.12-13 (phân loại), ISO 14721 OAIS (tầng lưu trữ), Nghị định 13/2023/NĐ-CP (dữ liệu cá nhân), sao lưu 3-2-1.

**Nguyên tắc:** (1) CSDL là nguồn sự thật, thư mục là bản đọc được bằng mắt; mọi file phải có `StoredFile` + `Document`. (2) Trục thư mục theo vòng đời: giao dịch theo tháng, hồ sơ chủ thể (nhân viên, xe) theo chủ thể, văn bản công ty theo năm. (3) Nhãn bảo mật quyết định quyền xem, nhật ký, mã hóa, nén, chia sẻ. (4) Không xóa cứng; hết hạn lưu chuyển kho lạnh; `legal_hold` chặn dọn dẹp. (5) Một gốc mỗi công ty để sao lưu một lần.

**Nhãn bảo mật:** C0 Nội bộ chung (thông báo, quyết định, avatar; không ghi nhật ký), C1 Vận hành (chứng từ chuyến, công việc, chat, giấy tờ xe; ghi khi tải), C2 Hạn chế (hóa đơn, đề nghị thanh toán, hợp đồng khách; luôn ghi), C3 Mật (CCCD, GPLX, hợp đồng lao động, lương, ảnh gốc có GPS; luôn ghi, mã hóa ứng dụng ở đợt sau).

**Cây thư mục (một gốc mỗi công ty; `<MÃ>` = GPX hoặc C<mã số>):**
```
media/<MÃ>/
  OPS/<YYYY_MM>/<Số_BL>/<Số_Cont>/{Chung_Tu_Hanh_Trinh, Hoa_Don_Nang_Ha_OCR, Cong_Viec/<MÃ_TASK>, ...}   nén theo B/L
  FIN/<YYYY_MM>/...   HR/<Mã_NV>/...   FLEET/<Biển_số>/...   CORP/<YYYY>/...
  COLLAB/<YYYY_MM>/{Cong_Viec/<MÃ_TASK>, Chat/<id phòng>}
  PUBLIC/...   ARCHIVE/<ZONE>/<Năm>/<gói>.zip
```
Gói nén nằm trong cùng gốc nên một lần sao lưu gốc là đủ (zip bất biến, sao lưu tăng dần chỉ chép một lần).

**Mô hình (đợt 1):** `DocumentCategory` (mỗi công ty; tạo lười từ `registry.DEFAULT_CATEGORIES`), `Document`, `DocumentLink` (tham chiếu mềm `entity_type/entity_id`, unique theo tài liệu và thực thể), `DocumentAccessLog` (chỉ thêm). Quyền mở `/media/<MÃ>/<VÙNG>/...`: file phải có `StoredFile`, có `Document` chưa gỡ và người xem thỏa một liên kết (công việc tồn tại cùng công ty; phòng chat người xem được vào; loại thực thể khác cần khóa quyền module của loại tài liệu), ngược lại 404.

**Hạn lưu mặc định (đề xuất theo luật VN, chờ kế toán/pháp chế xác nhận):** chứng từ kế toán, hóa đơn, vận đơn 10 năm; hợp đồng lao động và hồ sơ nhân viên 10 năm sau nghỉ việc; chat và file tạm 2 năm; giấy tờ xe suốt thời gian sở hữu cộng 5 năm; thông báo, quyết định nội bộ vĩnh viễn.

**Lộ trình:** đợt 1 (xong): bảng, đường dẫn, đăng ký, ACL, nhật ký, đính kèm công việc/chat. Đợt 2: nén tổng quát theo `archive_unit` và di chuyển file cũ (`booking_files`, `customs_docs`, `receipts`, `gss_delivery_notes`, `depot`, `gss_docs/orig`), vá ACL các thư mục còn `return True`. Đợt 3: hồ sơ nhân sự và xe (CCCD, GPLX, hợp đồng lao động, đăng ký/đăng kiểm/bảo hiểm có cảnh báo hết hạn). Đợt 4: thông báo, quyết định, chính sách và phiên bản. Đợt 5: mã hóa C3, giao diện nhật ký truy cập, WORM, kiểm toàn vẹn định kỳ, offsite đã thử khôi phục.

## 7. Giai đoạn
Trạng thái: GĐ1–GĐ5 xong và đã thử trên stack 8086 (kể cả nén thật và khôi phục B/L demo). Chưa đặt cron nén trên VPS và các hạng mục an ninh nâng cao (xem mục 8 và backlog mục 35).

1. Mô hình + migration dữ liệu + chuyển điểm ghi (backend, tenant-check, test khác công ty).
2. API danh sách/lọc/duyệt/zip + quyền (REPORTS/access).
3. Màn hình kho + cảnh báo thiếu.
4. Lệnh nén lưu trữ + cài đặt n tháng + test toàn vẹn.
5. Tài liệu, CHANGELOG, runbook.

## 8. Câu hỏi còn mở
- [ĐÃ CHỐT 30/11] Khóa gom zip = theo B/L (một zip `Archive/[Năm]/[Số_BL].zip` gồm mọi cont của B/L; B/L chỉ nén khi mọi cont đã đóng hồ sơ).
- [ĐÃ CHỐT 30/11] "Thiếu chứng từ" đọc danh sách bắt buộc theo chặng trực tiếp từ `apps/dispatch/gss_workflow.py` (một nguồn sự thật, không cấu hình riêng).
