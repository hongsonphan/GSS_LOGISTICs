"""Điền dung lượng và sha256 cho StoredFile còn thiếu (chỉ đọc file, không sửa/xóa file nào)."""
import hashlib
import os

from django.conf import settings
from django.core.management.base import BaseCommand

from apps.documents.models import StoredFile


class Command(BaseCommand):
    help = 'Điền size_bytes và sha256 cho StoredFile còn thiếu (file có trên đĩa).'

    def handle(self, *args, **opts):
        root = os.path.realpath(str(settings.MEDIA_ROOT))
        done = missing = 0
        for sf in StoredFile.all_objects.filter(sha256='', storage_state=StoredFile.State.LIVE).iterator(chunk_size=200):
            full = os.path.realpath(os.path.join(root, sf.rel_path))
            if not full.startswith(root + os.sep) or not os.path.isfile(full):
                missing += 1
                continue
            h = hashlib.sha256()
            with open(full, 'rb') as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b''):
                    h.update(chunk)
            StoredFile.all_objects.filter(pk=sf.pk).update(size_bytes=os.path.getsize(full), sha256=h.hexdigest())
            done += 1
        self.stdout.write(f'Đã điền {done} file; không thấy trên đĩa: {missing}.')
