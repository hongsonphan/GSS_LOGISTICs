"""Nén lưu trữ chứng từ của các B/L đã đóng hồ sơ quá n tháng (docs/17, GĐ4).

  python manage.py archive_stored_files                    # chạy thử: liệt kê B/L sẽ nén, KHÔNG đổi gì
  python manage.py archive_stored_files --apply            # nén thật (chỉ công ty đã bật nén trong Cài đặt lưu trữ)
  python manage.py archive_stored_files --apply --force --months 0   # bỏ qua cờ bật và số tháng (kiểm thử thủ công)
  python manage.py archive_stored_files --restore <id gói>   # khôi phục một gói về đúng vị trí cũ

Chạy định kỳ (cron mỗi đêm). Chỉ xóa ảnh lẻ sau khi zip đã mở lại và kiểm đủ file, đúng sha256 (xem apps/documents/archive.py).
"""
from django.core.management.base import BaseCommand, CommandError

from apps.documents import archive as ar
from apps.documents.models import ArchiveBundle, DocumentSettings
from core.models import Company


def _mb(n):
    return f'{n / 1048576:.2f} MB'


class Command(BaseCommand):
    help = 'Nén lưu trữ chứng từ theo B/L đã đóng hồ sơ (mặc định chạy thử, --apply để nén thật).'

    def add_arguments(self, parser):
        parser.add_argument('--apply', action='store_true')
        parser.add_argument('--force', action='store_true', help='Bỏ qua cờ "bật nén" của công ty.')
        parser.add_argument('--months', type=int, default=None, help='Ghi đè số tháng trong Cài đặt lưu trữ.')
        parser.add_argument('--company', default='', help='Chỉ công ty có mã này.')
        parser.add_argument('--restore', type=int, default=0, help='Khôi phục gói lưu trữ theo id.')

    def handle(self, *args, **opts):
        if opts['restore']:
            bundle = ArchiveBundle.objects.filter(pk=opts['restore']).first()
            if not bundle:
                raise CommandError('Không có gói lưu trữ này.')
            try:
                n = ar.restore_bundle(bundle)
            except ar.ArchiveError as exc:
                raise CommandError(str(exc))
            self.stdout.write(self.style.SUCCESS(f'Đã khôi phục {n} file của gói {bundle.rel_path}.'))
            return
        apply = opts['apply']
        companies = Company.objects.all()
        if opts['company']:
            companies = companies.filter(code=opts['company'])
        total_files = total_bytes = errors = 0
        for company in companies:
            cfg = DocumentSettings.objects.filter(company=company).first() or DocumentSettings(company=company)
            if not (cfg.archive_enabled or opts['force']):
                self.stdout.write(f'[{company.code}] bỏ qua: chưa bật nén lưu trữ (Cài đặt lưu trữ).')
                continue
            months = cfg.archive_after_months if opts['months'] is None else opts['months']
            self.stdout.write(f'[{company.code}] B/L đã đóng hồ sơ quá {months} tháng:')
            results = ar.run(company, months, apply=apply)
            if not results:
                self.stdout.write('  (không có B/L nào đủ điều kiện)')
            for r in results:
                if 'error' in r:
                    errors += 1
                    self.stdout.write(self.style.ERROR(f'  LỖI {r["bl"]}: {r["error"]}'))
                    continue
                total_files += r['files']
                total_bytes += r['bytes']
                tail = f' -> {r["bundle"]} (đã xóa {r["deleted"]} ảnh lẻ)' if apply else ''
                self.stdout.write(f'  {r["bl"]}: {r["files"]} file, {_mb(r["bytes"])}{tail}')
        head = 'ĐÃ NÉN' if apply else 'CHẠY THỬ (chưa đổi gì)'
        self.stdout.write(f'{head}: {total_files} file, {_mb(total_bytes)}, lỗi {errors}.')
