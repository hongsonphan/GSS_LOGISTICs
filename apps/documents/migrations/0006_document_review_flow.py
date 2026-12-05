from django.db import migrations, models


STAGE_OF_TYPE = {'EIR_PICKUP': 'PICKUP', 'POD': 'DELIVERY', 'EIR_DROPOFF': 'EMPTY_RETURN'}


def assign_stage_and_reset(apps, schema_editor):
    """Chứng từ tải qua đường cũ (tự "Đã duyệt", không có chặng): gán chặng theo loại, đưa về "Chờ đối chiếu".

    Chỉ đụng bản ghi chưa có chặng, chưa ai duyệt tay (verified_by rỗng) và chưa bị trả lại. Loại khác (file booking, hóa đơn...) giữ nguyên.
    """
    TripDocument = apps.get_model('documents', 'TripDocument')
    for doc_type, stage in STAGE_OF_TYPE.items():
        TripDocument.objects.filter(document_type=doc_type, workflow_stage='', is_deleted=False).exclude(file_path='').update(workflow_stage=stage)
        TripDocument.objects.filter(document_type=doc_type, workflow_stage=stage, is_verified=True, verified_by__isnull=True, reject_reason='').update(is_verified=False)


class Migration(migrations.Migration):

    dependencies = [
        ('documents', '0005_document_registry'),
    ]

    operations = [
        migrations.AddField(model_name='tripdocument', name='is_superseded', field=models.BooleanField(default=False)),
        migrations.RunPython(assign_stage_and_reset, migrations.RunPython.noop),
    ]
