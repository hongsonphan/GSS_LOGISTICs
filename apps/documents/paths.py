"""Cây thư mục chuẩn của kho tài liệu (docs/17 §6e): MỘT gốc cho mỗi công ty, chia vùng theo vòng đời.

    media/<MÃ>/
      OPS/<YYYY_MM>/<Số_BL>/<Số_Cont>/{Chung_Tu_Hanh_Trinh, Hoa_Don_Nang_Ha_OCR, Cong_Viec/<MÃ_TASK>, ...}
      FIN/<YYYY_MM>/...        HR/<Mã_NV>/...        FLEET/<Biển_số>/...      CORP/<YYYY>/...
      COLLAB/<YYYY_MM>/{Cong_Viec/<MÃ_TASK>, Chat/<id phòng>}
      PUBLIC/...               ARCHIVE/<ZONE>/<Năm>/<gói>.zip
<MÃ> = GPX cho công ty mặc định, C<mã số> cho công ty khác (cùng quy tắc `apps.gss.docs.storage_prefix`).
Trục thư mục theo đơn vị nén/hết hạn: giao dịch theo tháng, hồ sơ chủ thể theo chủ thể, văn bản công ty theo năm.
"""
import re

from django.utils import timezone

ZONES = ('OPS', 'FIN', 'HR', 'FLEET', 'CORP', 'COLLAB', 'PUBLIC', 'ARCHIVE')
# Đường dẫn thuộc gốc mới: <MÃ>/<VÙNG>/...  (GPX/COLLAB/..., C002/OPS/...)
ROOT_RE = re.compile(r'^[A-Za-z0-9]+/(?:' + '|'.join(ZONES) + r')/')


def is_registry_path(rel_path):
    return bool(ROOT_RE.match(str(rel_path or '').lstrip('/')))


def company_root(company):
    from apps.gss.docs import storage_prefix
    return storage_prefix(company)


def month_of(when):
    return timezone.localtime(when).strftime('%Y_%m')


def task_folder(task):
    """Công việc gắn chuyến: nằm trong B/L/cont của chuyến để vào gói nén B/L; không gắn chuyến: vùng COLLAB theo tháng tạo việc."""
    from apps.gss import docs as dc
    code = _task_code(task)
    trip = task.related_trip if task.related_trip_id else None
    if trip is not None:
        return f'{company_root(task.company)}/OPS/{dc.folder_of(trip, trip.created_at)}/Cong_Viec/{code}'
    return f'{company_root(task.company)}/COLLAB/{month_of(task.created_at)}/Cong_Viec/{code}'


def chat_folder(room, when):
    return f'{company_root(room.company)}/COLLAB/{month_of(when)}/Chat/{room.id}'


def _task_code(task):
    from apps.collaboration.attachments import task_code_of
    return task_code_of(task)
