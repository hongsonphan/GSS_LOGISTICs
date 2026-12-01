"""Chuyển dữ liệu: mỗi TripDocument có file_path được gắn một StoredFile (docs/17). Không xóa, không đổi file_path, không đọc đĩa (dung lượng/sha256 điền sau bằng lệnh fill_stored_files)."""
import mimetypes
import os

from django.db import migrations


def forwards(apps, schema_editor):
    TripDocument = apps.get_model('documents', 'TripDocument')
    StoredFile = apps.get_model('documents', 'StoredFile')
    cache = {}
    qs = TripDocument.objects.filter(stored_file__isnull=True).exclude(file_path='').select_related('trip')
    for d in qs.iterator(chunk_size=500):
        if not d.file_path.startswith('/media/'):
            continue
        rel = d.file_path[len('/media/'):]
        company_id = d.trip.company_id
        key = (company_id, rel)
        sf_id = cache.get(key)
        if sf_id is None:
            sf = StoredFile.objects.filter(company_id=company_id, rel_path=rel).first()
            if sf is None:
                from core.security import uuid7
                sf = StoredFile.objects.create(
                    company_id=company_id, rel_path=rel[:500], original_name=os.path.basename(rel)[:255],
                    mime=(mimetypes.guess_type(rel)[0] or '')[:100], size_bytes=0,
                    uploaded_by_label=d.uploaded_by_label, public_id=uuid7())
            sf_id = cache[key] = sf.pk
        TripDocument.objects.filter(pk=d.pk).update(stored_file_id=sf_id)


class Migration(migrations.Migration):

    dependencies = [
        ('documents', '0003_file_store'),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
