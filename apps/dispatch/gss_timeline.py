"""Tiến độ chuyến theo đúng 7 bước điều vận GSS (nguồn duy nhất: `DispatchTrip.step_status` + dấu thời gian từng bước).

Dùng cho trang chi tiết chuyến. Không đọc/ghi `TripTimelineItem` hay `TripStatus` (máy 11 bước cũ).
"""
from django.utils import timezone

from apps.dispatch import gss_workflow as wf


def _fmt(dt):
    return timezone.localtime(dt).strftime('%H:%M %d/%m') if dt else ''


def _step_logs(trip):
    """{bước: (người thực hiện, danh sách ghi chú bỏ qua kiểm tra)} từ nhật ký hành trình (bản ghi mới nhất của mỗi bước)."""
    from core.models import TrackingEventLog
    out = {}
    for log in TrackingEventLog.objects.filter(trip=trip, event_type__startswith='STEP_').order_by('event_time', 'id'):
        meta = log.metadata or {}
        if meta.get('backward'):
            continue
        out[log.event_type[len('STEP_'):]] = (meta.get('by') or '', list(meta.get('overridden') or []))
    return out


def build_steps(trip):
    """7 mục: {step, code, title, time, done, active, docs, actor, overridden, stage}."""
    from apps.dispatch.gss_attachments import list_attachments

    labels = wf.step_labels_for(getattr(trip, 'shipment_type', 'IMPORT'))
    cancelled = trip.step_status == 'CANCELLED'
    cur = wf.STEPS.index(trip.step_status) if trip.step_status in wf.STEPS else 0
    logs = _step_logs(trip)
    docs_by_stage = {}
    for d in list_attachments(trip):
        if d['url']:
            docs_by_stage.setdefault(d['stage'], []).append({'name': d['title'] or 'Chứng từ', 'url': d['url']})

    items = []
    for i, code in enumerate(wf.STEPS):
        done = i <= cur if not cancelled else i == 0
        active = (not cancelled) and i == cur + 1 and i < len(wf.STEPS)
        if code == 'READY':
            ts = trip.dispatched_at or trip.created_at
        else:
            ts = getattr(trip, wf.TIMESTAMP_FIELD[code], None)
        stage = wf.EVIDENCE_STAGE.get(code, '')
        actor, overridden = logs.get(code, ('', []))
        items.append({
            'step': i + 1, 'code': code, 'title': labels.get(code, wf.STEP_LABELS[code]),
            'time': _fmt(ts) if done else '', 'done': done, 'active': active,
            'stage': stage, 'stage_label': wf.STAGE_LABELS.get(stage, ''),
            'docs': docs_by_stage.get(stage, []) if done else [],
            'actor': actor, 'overridden': overridden,
        })
    return items


def workflow_state(trip):
    """Khối `workflow` cho API chi tiết: bước hiện tại, bước kế (kèm điều kiện chứng từ), cờ hủy."""
    return {
        'step': trip.step_status, 'step_label': wf.STEP_LABELS.get(trip.step_status, trip.step_status),
        'cancelled': trip.step_status == 'CANCELLED', 'finished': trip.step_status == 'EMPTY_RETURNED',
        'action': None if trip.step_status == 'CANCELLED' else wf.available_action(trip),
        'max_files': wf.MAX_FILES_PER_STAGE,
    }
