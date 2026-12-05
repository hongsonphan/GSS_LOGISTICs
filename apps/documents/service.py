"""Kho chứng từ hiện trường (docs/17): truy vấn, lọc, cây Tháng > B/L > Cont, KPI, thiếu chứng từ, duyệt, gom zip.

Mọi truy vấn đi qua manager mặc định nên đã bị lọc theo công ty của người dùng (TENANT_ENFORCE + RLS).
Danh sách bắt buộc theo chặng đọc thẳng từ gss_workflow (một nguồn sự thật).
"""
import datetime

from django.core.exceptions import ValidationError
from django.db.models import Exists, OuterRef, Q, Sum
from django.utils import timezone

from apps.dispatch import gss_workflow as wf
from apps.dispatch.models import DispatchTrip
from apps.documents.models import DocumentSettings, DocumentType, StoredFile, TripDocument
from apps.gss import docs as dc

PAGE_SIZE = 60
MAX_TREE_ROWS = 20000
STAGE_LABELS = wf.STAGE_LABELS
NONE_KEY = '__none__'  # nút cây: chuyến chưa có B/L hoặc chưa có số cont


def base_qs():
    return (TripDocument.objects.filter(is_deleted=False).exclude(file_path='')
            .select_related('trip', 'trip__booking_order', 'trip__customer', 'trip__subcontractor', 'stored_file'))


def _bl_q(prefix, bl):
    return (Q(**{prefix + 'hbl_number': bl}) | Q(**{prefix + 'mbl_number': bl})
            | Q(**{prefix + 'booking_number': bl}) | Q(**{prefix + 'booking_code': bl}))


def apply_filters(qs, p):
    """p: dict tham số lọc (q, customer, vendor, type, stage, month, date_from, date_to, verify, bl, cont)."""
    q = (p.get('q') or '').strip()
    if q:
        qs = qs.filter(Q(trip__trip_code__icontains=q) | Q(trip__container_number__icontains=q) | Q(title__icontains=q)
                       | Q(trip__booking_order__hbl_number__icontains=q) | Q(trip__booking_order__mbl_number__icontains=q)
                       | Q(trip__booking_order__booking_number__icontains=q))
    if str(p.get('customer') or '').isdigit():
        qs = qs.filter(trip__customer_id=int(p['customer']))
    if str(p.get('vendor') or '').isdigit():
        qs = qs.filter(trip__subcontractor_id=int(p['vendor']))
    if p.get('type') in DocumentType.values:
        qs = qs.filter(document_type=p['type'])
    if p.get('stage') in STAGE_LABELS:
        qs = qs.filter(workflow_stage=p['stage'])
    month = str(p.get('month') or '')
    if len(month) == 7 and month[4] == '_' and month[:4].isdigit() and month[5:].isdigit():
        qs = qs.filter(trip__created_at__year=int(month[:4]), trip__created_at__month=int(month[5:]))
    for key, op in (('date_from', 'gte'), ('date_to', 'lte')):
        try:
            d = datetime.date.fromisoformat(str(p.get(key) or ''))
        except ValueError:
            continue
        qs = qs.filter(**{f'created_at__date__{op}': d})
    verify = p.get('verify')
    if verify == 'pending':
        qs = qs.filter(is_verified=False, reject_reason='')
    elif verify == 'verified':
        qs = qs.filter(is_verified=True)
    elif verify == 'rejected':   # cần bổ sung: bị trả lại, chưa có file thay thế
        qs = qs.filter(is_verified=False, is_superseded=False).exclude(reject_reason='')
    elif verify == 'replaced':
        qs = qs.filter(is_verified=False, is_superseded=True).exclude(reject_reason='')
    bl = (p.get('bl') or '').strip()
    if bl == NONE_KEY:
        qs = qs.filter(trip__booking_order__isnull=True)
    elif bl:
        qs = qs.filter(_bl_q('trip__booking_order__', bl))
    cont = (p.get('cont') or '').strip()
    if cont == NONE_KEY:
        qs = qs.filter(trip__container_number='')
    elif cont:
        qs = qs.filter(trip__container_number__iexact=cont)
    return qs


def options():
    """Danh sách cho ô lọc: chỉ khách/nhà xe đang có chứng từ trong kho của công ty."""
    qs = base_qs().order_by()
    customers = qs.exclude(trip__customer=None).values_list('trip__customer_id', 'trip__customer__name').distinct()
    vendors = qs.exclude(trip__subcontractor=None).values_list('trip__subcontractor_id', 'trip__subcontractor__name').distinct()
    return {
        'customers': [{'key': str(k), 'label': n} for k, n in sorted(customers, key=lambda x: x[1] or '')],
        'vendors': [{'key': str(k), 'label': n} for k, n in sorted(vendors, key=lambda x: x[1] or '')],
        'types': [{'key': k, 'label': v} for k, v in DocumentType.choices],
        'stages': [{'key': k, 'label': v} for k, v in STAGE_LABELS.items()],
    }


def row(d):
    sf = d.stored_file
    trip = d.trip
    meta = d.capture_meta or {}
    archived = bool(sf and sf.storage_state == StoredFile.State.ARCHIVED)
    return {
        'id': str(sf.public_id) if sf else None, 'trip_code': trip.trip_code, 'bl': dc.bl_of(trip), 'cont': trip.container_number or '',
        'customer': trip.customer.name if trip.customer_id else '', 'vendor': trip.subcontractor.name if trip.subcontractor_id else '',
        'type': d.document_type, 'type_label': d.get_document_type_display(), 'stage': d.workflow_stage,
        'stage_label': STAGE_LABELS.get(d.workflow_stage, ''), 'title': d.title,
        'url': sf.url if sf else d.file_path, 'archived': archived, 'archive_bl': (sf.archive.bl_key if archived and sf.archive_id else ''),
        'size': sf.size_bytes if sf else 0, 'at': d.created_at.isoformat(), 'by': d.uploaded_by_label,
        'gps': meta.get('gps'), 'taken_at': (meta.get('exif') or {}).get('taken_at') or meta.get('device_time') or '',
        'verified': d.is_verified, 'reject_reason': d.reject_reason,
        'review': 'verified' if d.is_verified else (('replaced' if d.is_superseded else 'rejected') if d.reject_reason else 'pending'),
        'doc_id': d.id,
    }


def listing(p, page=1):
    qs = apply_filters(base_qs(), p).order_by('-created_at', '-id')
    total = qs.count()
    try:
        page = max(int(page or 1), 1)
    except (TypeError, ValueError):
        page = 1
    items = [row(d) for d in qs[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]]
    return {'items': items, 'total': total, 'page': page, 'page_size': PAGE_SIZE}


def tree(p):
    """Cây Tháng > B/L > Cont (tháng theo ngày tạo chuyến, khớp cây zip). Đếm theo file; khóa B/L, cont là giá trị gốc để lọc đúng."""
    qs = apply_filters(base_qs(), p)
    rows = qs.values_list('trip__created_at', 'trip__booking_order__hbl_number', 'trip__booking_order__mbl_number',
                          'trip__booking_order__booking_number', 'trip__booking_order__booking_code', 'trip__container_number')[:MAX_TREE_ROWS]
    months = {}
    for created, hbl, mbl, bkn, bkc, cont in rows:
        month = timezone.localtime(created).strftime('%Y_%m')
        bl = (hbl or mbl or bkn or bkc or '').strip() or NONE_KEY
        cont = (cont or '').strip() or NONE_KEY
        m = months.setdefault(month, {'count': 0, 'bls': {}})
        b = m['bls'].setdefault(bl, {'count': 0, 'conts': {}})
        m['count'] += 1
        b['count'] += 1
        b['conts'][cont] = b['conts'].get(cont, 0) + 1
    label = lambda k, none: none if k == NONE_KEY else k  # noqa: E731
    out = []
    for key in sorted(months, reverse=True):
        m = months[key]
        out.append({'month': key, 'count': m['count'], 'bls': [
            {'bl': bl, 'label': label(bl, 'Chưa có B/L'), 'count': b['count'],
             'conts': [{'cont': c, 'label': label(c, 'Chưa có số cont'), 'count': n} for c, n in sorted(b['conts'].items())]}
            for bl, b in sorted(m['bls'].items())]})
    return out


def _valid_docs(stage):
    """File đạt yêu cầu của chặng: đúng loại bắt buộc, có file, chưa bị trả lại."""
    return TripDocument.all_objects.filter(workflow_stage=stage, is_deleted=False, reject_reason='',
                                           document_type=wf.REQUIRED_DOC_TYPE[stage]).exclude(file_path='')


def missing(limit=500):
    """Chuyến đã qua bước cần chứng từ mà chặng đó chưa có file đạt yêu cầu (chưa có, hoặc bị trả lại chưa bổ sung)."""
    out = []
    for step, stage in wf.EVIDENCE_STAGE.items():
        reached = wf.STEPS[wf.STEPS.index(step):]
        has_doc = _valid_docs(stage).filter(trip=OuterRef('pk'))
        any_doc = TripDocument.all_objects.filter(trip=OuterRef('pk'), workflow_stage=stage, is_deleted=False).exclude(file_path='')
        qs = (DispatchTrip.objects.filter(is_deleted=False, step_status__in=reached).annotate(_has=Exists(has_doc), _any=Exists(any_doc))
              .filter(_has=False).select_related('booking_order', 'customer').order_by('-created_at')[:limit])
        for t in qs:
            out.append({'trip_code': t.trip_code, 'bl': dc.bl_of(t), 'cont': t.container_number or '', 'customer': t.customer.name if t.customer_id else '',
                        'stage': stage, 'stage_label': STAGE_LABELS[stage], 'step': t.step_status, 'step_label': wf.STEP_LABELS.get(t.step_status, ''),
                        'reason': 'Bị trả lại, chờ bổ sung' if t._any else 'Chưa có chứng từ'})
    return out[:limit]


def summary(p):
    qs = apply_filters(base_qs(), p)
    size = StoredFile.objects.filter(pk__in=qs.exclude(stored_file=None).values('stored_file_id')).aggregate(s=Sum('size_bytes'))['s'] or 0
    return {'files': qs.count(), 'size_bytes': size, 'pending': qs.filter(is_verified=False, reject_reason='').count(),
            'rejected': qs.filter(is_verified=False, is_superseded=False).exclude(reject_reason='').count(), 'missing': len(missing())}


def review(user, public_id, action, reason=''):
    """Điều phối duyệt hoặc trả lại một file (mọi bản ghi gắn file đó). Trả lại bắt buộc có lý do."""
    if action not in ('approve', 'reject'):
        raise ValidationError('Thao tác không hợp lệ.')
    reason = (reason or '').strip()
    if action == 'reject' and len(reason) < 5:
        raise ValidationError('Cần nhập lý do trả lại (ít nhất 5 ký tự).')
    sf = StoredFile.objects.filter(public_id=public_id, is_deleted=False).first()
    docs = list(TripDocument.objects.filter(stored_file=sf, is_deleted=False).select_related('trip')) if sf else []
    if not docs:
        raise ValidationError('Không tìm thấy chứng từ.')
    from core.models import TrackingEventLog
    employee = getattr(user, 'employee', None)
    now = timezone.now()
    for d in docs:
        d.is_verified = action == 'approve'
        d.reject_reason = '' if action == 'approve' else reason[:255]
        d.is_superseded = False
        d.verified_by, d.verified_at = employee, now
        d.save(update_fields=['is_verified', 'reject_reason', 'is_superseded', 'verified_by', 'verified_at', 'updated_at'])
        TrackingEventLog.objects.create(
            trip=d.trip, event_type='DOC_VERIFIED' if action == 'approve' else 'DOC_REJECTED',
            title=f'{"Duyệt" if action == "approve" else "Trả lại"} chứng từ {d.title}', description=reason,
            metadata={'by': user.get_username(), 'stage': d.workflow_stage, 'file': str(public_id)})
    return docs


def complete_review(user, trip):
    """Hoàn tất đối chiếu một chuyến: duyệt hết file đang chờ. Chặn khi còn yêu cầu bổ sung mở hoặc chặng đã qua mà thiếu chứng từ bắt buộc."""
    from apps.dispatch import gss_attachments as att
    if trip.step_status == 'CANCELLED':
        raise ValidationError('Chuyến đã hủy.')
    open_requests = att.requests(trip)
    if open_requests:
        raise ValidationError('Còn %d chứng từ bị trả lại chưa được bổ sung (%s).' % (len(open_requests), ', '.join(r['type_label'] for r in open_requests)))
    reached = wf.STEPS[:wf.STEPS.index(trip.step_status) + 1] if trip.step_status in wf.STEPS else []
    lacking = [STAGE_LABELS[stage] for step, stage in wf.EVIDENCE_STAGE.items() if step in reached and wf.stage_file_count(trip, stage) < 1]
    if lacking:
        raise ValidationError('Thiếu chứng từ bắt buộc chặng: ' + ', '.join(lacking) + '.')
    pending = TripDocument.objects.filter(trip=trip, is_deleted=False, is_verified=False, reject_reason='').exclude(file_path='')
    docs = list(pending)
    if not docs:
        raise ValidationError('Không có chứng từ nào đang chờ đối chiếu.')
    employee = getattr(user, 'employee', None)
    now = timezone.now()
    for d in docs:
        d.is_verified, d.verified_by, d.verified_at = True, employee, now
        d.save(update_fields=['is_verified', 'verified_by', 'verified_at', 'updated_at'])
    from core.models import TrackingEventLog
    TrackingEventLog.objects.create(trip=trip, event_type='DOCS_REVIEW_DONE', title='Hoàn tất đối chiếu chứng từ',
                                    description=f'Đã duyệt {len(docs)} chứng từ', metadata={'by': user.get_username(), 'count': len(docs)})
    return docs


def trips_for_zip(bl='', cont=''):
    bl, cont = (bl or '').strip(), (cont or '').strip()
    if not bl and not cont:
        raise ValidationError('Cần số B/L hoặc số cont để gom zip.')
    qs = DispatchTrip.objects.filter(is_deleted=False).select_related('booking_order', 'subcontractor')
    if bl:
        qs = qs.filter(_bl_q('booking_order__', bl))
    if cont:
        qs = qs.filter(container_number__iexact=cont)
    return list(qs.order_by('id')[:500])


def get_settings():
    from core.tenant import current_company
    return DocumentSettings.for_company(current_company())


def save_settings(data):
    s = get_settings()
    if 'archive_after_months' in data:
        try:
            n = int(data['archive_after_months'])
        except (TypeError, ValueError):
            raise ValidationError('Số tháng phải là số nguyên.')
        if not 1 <= n <= 120:
            raise ValidationError('Số tháng nén lưu trữ từ 1 đến 120.')
        s.archive_after_months = n
    if 'archive_enabled' in data:
        s.archive_enabled = bool(data['archive_enabled'])
    s.save()
    return s
