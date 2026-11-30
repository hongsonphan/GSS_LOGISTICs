"""Kinh doanh: báo giá, tra giá booking, danh sách booking đang chạy."""
from ._common import *  # noqa: F401,F403

from apps.dispatch.models import AllocationStatus
from core.permissions import any_module_view  # noqa: E402


# Thông số điều chỉnh cước theo giá dầu (kiểu %/số tiền) và phụ phí hạ xa của báo giá
_SURCHARGE_INT_FIELDS = ('far_drop_free_km', 'far_drop_step_km')
_SURCHARGE_NUM_FIELDS = ('fuel_amount_per_step', 'far_drop_ratio_percent', 'far_drop_amount_per_step')
_SURCHARGE_TYPE_FIELDS = ('fuel_adjust_type', 'far_drop_adjust_type')


def _surcharge_dict(q):
    return {
        'fuel_adjust_type': q.fuel_adjust_type,
        'fuel_amount_per_step': float(q.fuel_amount_per_step or 0),
        'far_drop_enabled': bool(q.far_drop_enabled),
        'far_drop_free_km': q.far_drop_free_km or 0,
        'far_drop_step_km': q.far_drop_step_km or 10,
        'far_drop_adjust_type': q.far_drop_adjust_type,
        'far_drop_ratio_percent': float(q.far_drop_ratio_percent or 0),
        'far_drop_amount_per_step': float(q.far_drop_amount_per_step or 0),
    }


def _surcharge_kwargs(data, only_present=False):
    """Đọc các trường mới từ request; only_present=True: chỉ lấy trường có gửi lên (để không ghi đè khi cập nhật)."""
    out = {}
    for key in _SURCHARGE_TYPE_FIELDS:
        if key in data or not only_present:
            out[key] = data.get(key) if data.get(key) in ('PERCENT', 'AMOUNT') else 'PERCENT'
    for key in _SURCHARGE_NUM_FIELDS + _SURCHARGE_INT_FIELDS:
        if key in data or not only_present:
            try:
                value = float(data.get(key) or 0)
            except (TypeError, ValueError):
                value = 0
            value = max(value, 0)
            out[key] = int(value) if key in _SURCHARGE_INT_FIELDS else value
    if 'far_drop_step_km' in out and out['far_drop_step_km'] <= 0:
        out['far_drop_step_km'] = 10
    if 'far_drop_enabled' in data or not only_present:
        out['far_drop_enabled'] = bool(data.get('far_drop_enabled'))
    return out


def _opt_date(value):
    """'' / None / sai định dạng -> None; 'YYYY-MM-DD' -> date."""
    import datetime as _dt
    try:
        return _dt.date.fromisoformat(str(value).strip()) if value else None
    except ValueError:
        return None


def _booking_extra_fields(b):
    """Các trường thông tin bổ sung của Booking dùng chung cho danh sách Sales và Điều vận."""
    return {
        'hs_code': b.hs_code,
        'etd': b.etd.isoformat() if b.etd else '',
        'eta': b.eta.isoformat() if b.eta else '',
        'discharge_date': b.discharge_date.isoformat() if b.discharge_date else '',
        'do_expiry': b.do_expiry.isoformat() if b.do_expiry else '',
        'cargo_value': '' if b.cargo_value is None else f'{b.cargo_value:.2f}',
        'cargo_currency': b.cargo_currency,
        'priority': b.priority,
        'invoice_no': b.invoice_no or '',
        'customs_declaration_number': ', '.join(
            b.customs_refs.filter(is_deleted=False).order_by('id').values_list('number', flat=True)
        ),
        'mbl_number': b.mbl_number or '',
        'hbl_number': b.hbl_number or '',
        'supplier_name': b.supplier_name or '',
        'port_of_loading': b.port_of_loading or '',
        'port_of_discharge': b.port_of_discharge or '',
    }


class BookingActiveAPIView(APIView):
    """API lấy danh sách các Booking đang hoạt động để Điều độ viên chọn kế thừa khi tạo lệnh và quản lý trên tab Lệnh điều độ."""
    permission_classes = [any_module_view('sales', 'dispatch', 'finance')]
    def get(self, request):
        include_completed = request.GET.get('include_completed', '').lower() in ('1', 'true', 'yes')
        status_param = (request.GET.get('status') or '').strip().upper()

        qs = BookingOrder.objects.select_related('customer').filter(is_deleted=False)
        if status_param == 'ALL' or include_completed:
            qs = qs.exclude(status=BookingStatus.CANCELLED)
        elif status_param == 'COMPLETED':
            qs = qs.filter(status=BookingStatus.COMPLETED)
        elif status_param:
            qs = qs.filter(status=status_param)
        else:
            qs = qs.filter(
                status__in=[BookingStatus.PENDING_DISPATCH, BookingStatus.PARTIALLY_DISPATCHED]
            )

        bookings = qs.order_by('-created_at', '-id')
        results = []
        for b in bookings:
            alloc_cnt = b.containers.filter(
                allocation__isnull=False,
                allocation__is_deleted=False,
                is_deleted=False
            ).exclude(allocation__status=AllocationStatus.REVOKED).count()
            if alloc_cnt == 0:
                alloc_cnt = b.vendor_allocations.filter(is_deleted=False).exclude(status=AllocationStatus.REVOKED).aggregate(t=Sum('allocated_containers'))['t'] or 0
            is_dispatched = (b.total_containers or 0) > 0 and (alloc_cnt >= (b.total_containers or 0))

            # Danh sách nhà xe đã phân bổ
            allocations = b.vendor_allocations.filter(is_deleted=False).exclude(status=AllocationStatus.REVOKED).select_related('subcontractor')
            vendor_items = []
            for a in allocations:
                if a.subcontractor and a.allocated_containers > 0:
                    v_name = a.subcontractor.short_name or a.subcontractor.company_name
                    vendor_items.append(f"{v_name} ({a.allocated_containers})")
            vendor_summary = ", ".join(vendor_items) if vendor_items else ""

            # Đếm số chuyến thực tế đã hoàn thành
            # Hoàn thành = chuyến đã "Hạ rỗng" (EMPTY_RETURNED) theo máy 7 bước. Trạng thái booking COMPLETED chỉ nghĩa là
            # "đã điều đủ xe" nên KHÔNG được dùng để coi là hoàn thành vận chuyển.
            live_trips = b.trips.filter(is_deleted=False).exclude(step_status='CANCELLED')
            trips_total = live_trips.count()
            trips_completed = live_trips.filter(step_status='EMPTY_RETURNED').count()
            trips_running = live_trips.filter(step_status__in=['ARRIVED_AT_PICKUP', 'LOADED_ON_VEHICLE', 'ARRIVED_AT_DELIVERY', 'UNLOADED', 'RETURNING_EMPTY']).count()
            is_completed = (b.total_containers or 0) > 0 and trips_completed >= (b.total_containers or 0)

            # Danh sách số cont
            cont_list = list(b.containers.filter(is_deleted=False).values_list('container_number', flat=True))
            cont_str = ", ".join([c for c in cont_list if c])

            results.append({
                'allocated_containers': alloc_cnt,
                'is_fully_dispatched': is_dispatched,
                'is_completed': is_completed,
                'trips_total': trips_total,
                'trips_completed': trips_completed,
                'trips_running': trips_running,
                'vendor_summary': vendor_summary,
                'container_list': cont_str,
                'id': b.id,
                'booking_code': b.booking_code,
                'customer_id': b.customer.id if b.customer else None,
                'customer_name': b.customer.name if b.customer else 'Khách hàng',
                'customer_short_name': (b.customer.short_name or b.customer.code or b.customer.name) if b.customer else 'Khách hàng',
                'booking_number': b.booking_number,
                'shipping_line': b.shipping_line,
                'vessel_voyage': b.vessel_voyage,
                'container_size': b.container_size,
                'total_containers': b.total_containers,
                'dispatched_containers': b.dispatched_containers,
                'remaining_containers': max(0, (b.total_containers or 0) - alloc_cnt),
                'commodity': b.commodity,
                **_booking_extra_fields(b),
                'created_at': timezone.localtime(b.created_at).strftime('%d/%m/%Y %H:%M') if b.created_at else '',
                'pickup_location': b.pickup_location,
                'delivery_location': b.delivery_location,
                'dropoff_location': b.dropoff_location,
                'si_cutoff': b.si_cutoff,
                'vgm_cutoff': b.vgm_cutoff,
                'closing_time': b.closing_time,
                'loading_date': b.loading_date.strftime('%Y-%m-%d') if b.loading_date else '',
                'loading_date_display': b.loading_date.strftime('%d/%m/%Y') if b.loading_date else '',
                'loading_time': b.loading_time,
                'free_time_demurrage': getattr(b, 'free_time_demurrage', 7) or 7,
                'free_time_detention': b.free_time_detention or 7,
                'selling_freight_price': float(b.selling_freight_price or 0),
                'price_lines': __import__('apps.dispatch.gss_bookings', fromlist=['x']).price_lines_of(b),
                'container_deposit': float(b.container_deposit or 0),
                'notes': b.notes,
                'status': b.status,
                'status_label': b.get_status_display(),
                'booking_file_url': b.booking_file.url if b.booking_file else '',
                'booking_file_name': os.path.basename(b.booking_file.name) if b.booking_file else '',
            })
        return Response(results)

class BookingPriceLookupAPIView(APIView):
    """
    API tự động tra cứu giá cước khi lập Booking dựa trên Khách hàng và Tuyến đường/Khu vực.
    Nguồn tra cứu ưu tiên:
    1. Báo giá ký kết (Quotation / QuotationItem) của khách hàng
    2. Biểu cước khách hàng (RouteTariff)
    3. Chuyến xe gần nhất của khách hàng trên cùng tuyến
    """
    permission_classes = [any_module_view('sales', 'dispatch', 'finance')]

    def get(self, request):
        customer_param = request.GET.get('customer') or request.GET.get('customer_id') or ''
        pickup = (request.GET.get('pickup') or request.GET.get('pickup_location') or '').strip()
        delivery = (request.GET.get('delivery') or request.GET.get('delivery_location') or '').strip()
        raw_size = (request.GET.get('container_size') or '40HC').strip()
        container_size = (raw_size.split(',')[0].strip() if raw_size else '40HC').upper()

        customer = resolve_customer(customer_param)
        if not customer:
            return Response({
                'found': False,
                'price': None,
                'message': 'Vui lòng chọn khách hàng trước khi tra cứu giá cước.'
            })

        # 1. Tra cứu trong Báo Giá (Quotation) của khách hàng
        quotes = Quotation.objects.filter(customer=customer, is_deleted=False).order_by(
            models.Case(
                models.When(status='APPROVED', then=models.Value(1)),
                models.When(status='PENDING_APPROVAL', then=models.Value(2)),
                default=models.Value(3),
                output_field=models.IntegerField()
            ),
            '-created_at'
        )

        for q in quotes:
            items = q.items.filter(is_deleted=False)
            if items.exists():
                for it in items:
                    r_desc = (it.route_description or '').upper()
                    dest_z = (it.destination_zone or '').upper()
                    orig_z = (it.origin_zone or '').upper()
                    deliv_upper = delivery.upper()

                    match_dest = deliv_upper and (deliv_upper in r_desc or deliv_upper in dest_z or dest_z in deliv_upper)
                    if match_dest:
                        price = int(it.unit_price)
                        if price > 0:
                            return Response({
                                'found': True,
                                'price': price,
                                'source': f"Báo giá #{q.quotation_code} ({q.get_status_display()})",
                                'quotation_code': q.quotation_code,
                                'route': it.route_description,
                                'message': f"Đã tự động áp dụng giá theo Báo giá #{q.quotation_code}"
                            })

            r_desc = (q.route_description or '').upper()
            dest_z = (q.destination_zone or '').upper()
            deliv_upper = delivery.upper()
            if deliv_upper and (deliv_upper in r_desc or deliv_upper in dest_z or dest_z in deliv_upper):
                price = int(q.unit_price)
                if price > 0:
                    return Response({
                        'found': True,
                        'price': price,
                        'source': f"Báo giá #{q.quotation_code} ({q.get_status_display()})",
                        'quotation_code': q.quotation_code,
                        'route': q.route_description,
                        'message': f"Đã tự động áp dụng giá theo Báo giá #{q.quotation_code}"
                    })

        # 2. Tra cứu trong Biểu Cước Khách Hàng (RouteTariff)
        tariffs = customer.tariffs.filter(is_deleted=False)
        if delivery:
            matched_tar = tariffs.filter(
                Q(delivery_location__icontains=delivery) | Q(destination_zone__icontains=delivery)
            )
            if container_size:
                size_tar = matched_tar.filter(container_size__iexact=container_size).first()
                if size_tar and size_tar.freight_price > 0:
                    return Response({
                        'found': True,
                        'price': int(size_tar.freight_price),
                        'source': f"Biểu cước khách hàng [{size_tar.pickup_location} ➔ {size_tar.delivery_location}]",
                        'route': f"{size_tar.pickup_location} ➔ {size_tar.delivery_location}",
                        'message': "Đã tự động áp dụng giá theo Biểu cước hợp đồng"
                    })
            first_tar = matched_tar.first()
            if first_tar and first_tar.freight_price > 0:
                return Response({
                    'found': True,
                    'price': int(first_tar.freight_price),
                    'source': f"Biểu cước khách hàng [{first_tar.pickup_location} ➔ {first_tar.delivery_location}]",
                    'route': f"{first_tar.pickup_location} ➔ {first_tar.delivery_location}",
                    'message': "Đã tự động áp dụng giá theo Biểu cước hợp đồng"
                })

        # 3. Tra cứu lịch sử chuyến xe gần nhất của khách
        if delivery:
            recent_trip = DispatchTrip.objects.filter(
                customer=customer,
                is_deleted=False,
                warehouse_location__icontains=delivery
            ).exclude(cached_revenue=0).order_by('-created_at').first()
            if recent_trip and recent_trip.cached_revenue > 0:
                return Response({
                    'found': True,
                    'price': int(recent_trip.cached_revenue),
                    'source': f"Lịch sử chuyến #{recent_trip.trip_code}",
                    'route': f"{recent_trip.pickup_location} ➔ {recent_trip.warehouse_location}",
                    'message': f"Áp dụng theo chuyến gần nhất #{recent_trip.trip_code}"
                })

        return Response({
            'found': False,
            'price': None,
            'message': 'Chưa có báo giá ký kết cho tuyến này. Vui lòng kiểm tra kỹ và nhập đơn giá cước bán (Bắt buộc)!'
        })


class SalesAPIView(APIView):
    """API Báo giá & Quản lý Đơn hàng Booking Sale CRM."""
    parser_classes = (MultiPartParser, FormParser, JSONParser)
    permission_classes = [IsSalesOrDirector]
    def get(self, request):
        # Tham số riêng biệt cho Báo giá (quote) và Đơn hàng (booking)
        quote_from = request.GET.get('quote_from_date') or request.GET.get('from_date') or request.GET.get('start_date')
        quote_to = request.GET.get('quote_to_date') or request.GET.get('to_date') or request.GET.get('end_date')
        quote_period = request.GET.get('quote_period')

        booking_from = request.GET.get('booking_from_date') or request.GET.get('from_date') or request.GET.get('start_date')
        booking_to = request.GET.get('booking_to_date') or request.GET.get('to_date') or request.GET.get('end_date')
        booking_period = request.GET.get('booking_period')

        quotations = Quotation.objects.filter(is_deleted=False).select_related('customer').prefetch_related('items').all()
        # Nếu chọn kỳ Tất Cả (all), không giới hạn ngày tạo để hiển thị trọn vẹn mọi hợp đồng tuyến
        if quote_period != 'all':
            if quote_from:
                try:
                    fd = datetime.datetime.strptime(quote_from.strip(), '%Y-%m-%d').date()
                    quotations = quotations.filter(created_at__date__gte=fd)
                except Exception:
                    pass
            if quote_to:
                try:
                    td = datetime.datetime.strptime(quote_to.strip(), '%Y-%m-%d').date()
                    quotations = quotations.filter(created_at__date__lte=td)
                except Exception:
                    pass

        q_results = []
        total_monthly_expected_revenue = 0
        sent_count = 0
        negotiating_count = 0
        pending_approval_count = 0
        approved_count = 0
        rejected_count = 0

        for q in quotations:
            rev = float(q.expected_revenue)
            total_monthly_expected_revenue += rev
            if q.status == 'SENT':
                sent_count += 1
            elif q.status == 'NEGOTIATING':
                negotiating_count += 1
            elif q.status == 'PENDING_APPROVAL':
                pending_approval_count += 1
            elif q.status == 'APPROVED':
                approved_count += 1
            elif q.status in ['REJECTED', 'EXPIRED']:
                rejected_count += 1

            q_items = []
            for it in q.items.filter(is_deleted=False):
                q_items.append({
                    'id': it.id,
                    'route_description': it.route_description,
                    'origin_zone': it.origin_zone,
                    'destination_zone': it.destination_zone,
                    'cargo_type': it.cargo_type,
                    'estimated_km': it.estimated_km,
                    'unit_price': float(it.unit_price),
                    'expected_trips_monthly': it.expected_trips_monthly,
                    'surcharges': float(it.surcharges),
                    'line_revenue': float(it.line_revenue),
                    'notes': it.notes
                })

            q_results.append({
                'id': q.id,
                'hashid': q.hashid,
                'code': q.quotation_code,
                'customer': q.customer.name,
                'customer_id': q.customer.id,
                'customer_tax_code': q.customer.tax_code or '',
                'customer_address': q.customer.address or '',
                'customer_phone': q.customer.phone or '',
                'customer_contact': q.customer.contact_person or '',
                'pricing_method': q.pricing_method or 'MULTI_ROUTE',
                'pricing_method_display': q.get_pricing_method_display(),
                'base_fuel_price': float(q.base_fuel_price or 21000),
                'fuel_step_vnd': float(q.fuel_step_vnd or 1000),
                'fuel_ratio_percent': float(q.fuel_ratio_percent or 3.5),
                'fuel_surcharge_formula': q.fuel_surcharge_formula or '',
                **_surcharge_dict(q),
                'origin_zone': q.origin_zone or '',
                'destination_zone': q.destination_zone or '',
                'estimated_km': q.estimated_km or 0,
                'route': q.route_description,
                'unit_price': float(q.unit_price),
                'monthly_trips': q.total_expected_trips,
                'total_trips': q.total_expected_trips,
                'expected_revenue': float(q.expected_revenue),
                'items': q_items,
                'items_count': len(q_items),
                'status': q.get_status_display(),
                'status_raw': q.status,
                'notes': q.notes or '',
                'template_type': q.template_type or 'STANDARD',
                'contact_person': q.contact_person or '',
                'contact_phone': q.contact_phone or '',
                'contact_email': q.contact_email or '',
                'cargo_type': q.cargo_type or 'Hàng tổng hợp / Container',
                'valid_until': q.valid_until.strftime('%Y-%m-%d') if q.valid_until else '',
                'created_at': q.created_at.strftime('%d/%m/%Y') if q.created_at else ''
            })

        # Sắp xếp chuẩn nghiệp vụ: Booking nào gấp gần nhất hiển thị lên trên đầu
        # 1. Trạng thái PENDING_DISPATCH (chờ điều) và PARTIALLY_DISPATCHED (đang điều) lên trước COMPLETED
        # 2. Ngày đóng hàng (loading_date) gần nhất lên trước
        bookings = BookingOrder.objects.filter(is_deleted=False).select_related('customer').prefetch_related('trips', 'trips__driver', 'trips__vehicle', 'trips__dropoff_driver', 'trips__dropoff_vehicle')
        if booking_period != 'all':
            fd = None
            td = None
            if booking_from:
                try:
                    fd = datetime.datetime.strptime(booking_from.strip(), '%Y-%m-%d').date()
                except Exception:
                    pass
            if booking_to:
                try:
                    td = datetime.datetime.strptime(booking_to.strip(), '%Y-%m-%d').date()
                except Exception:
                    pass

            if fd and td:
                bookings = bookings.filter(
                    Q(loading_date__gte=fd, loading_date__lte=td) |
                    Q(created_at__date__gte=fd, created_at__date__lte=td) |
                    Q(status__in=[BookingStatus.PENDING_DISPATCH, BookingStatus.PARTIALLY_DISPATCHED])
                )
            elif fd:
                bookings = bookings.filter(
                    Q(loading_date__gte=fd) |
                    Q(created_at__date__gte=fd) |
                    Q(status__in=[BookingStatus.PENDING_DISPATCH, BookingStatus.PARTIALLY_DISPATCHED])
                )
            elif td:
                bookings = bookings.filter(
                    Q(loading_date__lte=td) |
                    Q(created_at__date__lte=td) |
                    Q(status__in=[BookingStatus.PENDING_DISPATCH, BookingStatus.PARTIALLY_DISPATCHED])
                )

        bookings = bookings.order_by(
            models.Case(
                models.When(status=BookingStatus.PENDING_DISPATCH, then=models.Value(1)),
                models.When(status=BookingStatus.PARTIALLY_DISPATCHED, then=models.Value(2)),
                models.When(status=BookingStatus.COMPLETED, then=models.Value(3)),
                default=models.Value(4),
                output_field=models.IntegerField()
            ),
            models.F('loading_date').asc(nulls_last=True),
            '-created_at'
        )

        today = timezone.now().date()
        b_results = []
        for b in bookings:
            # Xác định mức độ khẩn cấp theo ngày đóng hàng
            is_urgent = False
            urgent_reason = ''
            if b.status != BookingStatus.COMPLETED:
                if b.priority == 'URGENT':
                    is_urgent = True
                    urgent_reason = 'Khách báo gấp'
                elif b.loading_date and b.loading_date <= today + datetime.timedelta(days=2):
                    is_urgent = True
                    urgent_reason = 'Đóng hàng gấp trong 48h'
                elif b.status == BookingStatus.PENDING_DISPATCH:
                    is_urgent = True
                    urgent_reason = 'Chờ điều xe'

            trips_list = [t for t in b.trips.select_related('vehicle', 'driver', 'subcontractor').all() if not t.is_deleted]
            has_drop_hook = any(t.is_split_trip for t in trips_list)
            drop_hook_count = sum(1 for t in trips_list if t.is_split_trip)
            vehicles_list = []
            for t in trips_list:
                if t.vehicle:
                    v_plate = getattr(t.vehicle, 'license_plate', None) or getattr(t.vehicle, 'plate_number', None)
                    if v_plate:
                        vehicles_list.append(str(v_plate))
            vehicles_str = ' '.join(set(vehicles_list))

            trip_codes_list = []
            for t in trips_list:
                t_code = getattr(t, 'trip_id', None) or f"GSS-{t.id}"
                if t_code:
                    trip_codes_list.append(str(t_code))
            trip_codes_str = ' '.join(set(trip_codes_list))

            vendors_list = []
            for t in trips_list:
                if getattr(t, 'subcontractor', None) and getattr(t.subcontractor, 'name', None):
                    vendors_list.append(str(t.subcontractor.name))
                if getattr(t, 'carrier_name', None):
                    vendors_list.append(str(t.carrier_name))
            vendors_str = ' '.join(set(vendors_list))

            drivers_list = []
            for t in trips_list:
                if getattr(t, 'driver', None) and getattr(t.driver, 'full_name', None):
                    drivers_list.append(str(t.driver.full_name))
                if getattr(t, 'subcontractor_driver_name', None):
                    drivers_list.append(str(t.subcontractor_driver_name))
            drivers_str = ' '.join(set(drivers_list))

            b_results.append({
                'id': b.id,
                'booking_code': b.booking_code,
                'customer': b.customer.name,
                'customer_short': (b.customer.short_name or b.customer.name) if b.customer else '',
                'customer_code': b.customer.code if b.customer else '',
                'created_at': timezone.localtime(b.created_at).strftime('%d/%m/%Y %H:%M') if hasattr(b, 'created_at') and b.created_at else '',
                'customer_id': b.customer.id,
                'vehicles': vehicles_str,
                'trip_codes': trip_codes_str,
                'vendors': vendors_str,
                'drivers': drivers_str,
                'booking_type': b.booking_type,
                'booking_type_display': b.get_booking_type_display(),
                'booking_number': b.booking_number,
                'shipping_line': b.shipping_line or 'Vận tải nội địa',
                'vessel_voyage': b.vessel_voyage,
                'container_size': b.container_size,
                'commodity': b.commodity,
                **_booking_extra_fields(b),
                'progress':f"{b.dispatched_containers}/{b.total_containers}",
                'progress_percent': int((b.dispatched_containers / b.total_containers) * 100) if b.total_containers else 0,
                'has_drop_hook': has_drop_hook,
                'drop_hook_count': drop_hook_count,
                'trips_count': len(trips_list),
                'route': f"{b.pickup_location} -> {b.delivery_location} -> {b.dropoff_location}",
                'pickup': b.pickup_location,
                'delivery': b.delivery_location,
                'dropoff': b.dropoff_location,
                'si_cutoff': b.si_cutoff,
                'vgm_cutoff': b.vgm_cutoff,
                'closing_time': b.closing_time,
                'loading_date': b.loading_date.strftime('%d/%m/%Y') if b.loading_date else '-',
                'loading_date_iso': b.loading_date.strftime('%Y-%m-%d') if b.loading_date else '',
                'loading_time': b.loading_time,
                'free_time': f"{b.free_time_demurrage}DEM / {b.free_time_detention}DET",
                'price': float(b.selling_freight_price),
                'price_lines': __import__('apps.dispatch.gss_bookings', fromlist=['x']).price_lines_of(b),
                'status': b.status,
                'status_label': b.get_status_display(),
                'is_urgent': is_urgent,
                'urgent_reason': urgent_reason,
                'notes': b.notes
            })

        total_containers_sum = bookings.aggregate(Sum('total_containers'))['total_containers__sum'] or 0
        dispatched_containers_sum = bookings.aggregate(Sum('dispatched_containers'))['dispatched_containers__sum'] or 0
        remaining_containers_sum = max(0, total_containers_sum - dispatched_containers_sum)
        total_quotes = len(q_results)
        win_rate = round((approved_count / total_quotes * 100), 1) if total_quotes > 0 else 0

        # 1. Thống kê 5 nhóm BÁO GIÁ & HỢP ĐỒNG KHÁCH HÀNG:
        # [ĐÃ KÝ HỢP ĐỒNG | CHỜ KÝ HỢP ĐỒNG | ĐANG ĐÀM PHÁN | ĐÃ GỬI BÁO GIÁ | TỪ CHỐI]
        def calc_quote_group(qs_group):
            rev = sum(float(q.expected_revenue or 0) for q in qs_group)
            routes = sum(q.items.filter(is_deleted=False).count() or 1 for q in qs_group)
            trips = sum(int(q.total_expected_trips or 0) for q in qs_group)
            return {'count': qs_group.count(), 'revenue': rev, 'routes': routes, 'trips': trips}

        q_signed = calc_quote_group(quotations.filter(status='APPROVED'))
        q_pending = calc_quote_group(quotations.filter(status='PENDING_APPROVAL'))
        q_negotiating = calc_quote_group(quotations.filter(status='NEGOTIATING'))
        q_sent = calc_quote_group(quotations.filter(status='SENT'))
        q_rejected = calc_quote_group(quotations.filter(status__in=['REJECTED', 'EXPIRED']))

        # Tính toán Doanh thu thực hiện từ các chuyến vận tải đã hoàn thành (DELIVERED / COMPLETED)
        from apps.dispatch.models import DispatchTrip, TripStatus
        completed_trips_qs = DispatchTrip.objects.filter(is_deleted=False, status__in=[TripStatus.DELIVERED, TripStatus.COMPLETED])
        if (booking_from or booking_to) and booking_period != 'all':
            # Nếu người dùng chọn lọc khoảng ngày cụ thể, lọc chuyến theo ngày hoàn thành/đóng hàng
            b_ids = bookings.values_list('id', flat=True)
            matched_trips = completed_trips_qs.filter(booking_order_id__in=b_ids)
            if matched_trips.exists():
                completed_trips_qs = matched_trips

        def _calc_t_rev(t):
            r = int(t.cached_revenue or 0)
            if r <= 0 and t.booking_order and t.booking_order.price_for(t.container_type) > 0:
                r = int(t.booking_order.price_for(t.container_type))
            if r <= 0 and t.customer:
                tar = t.customer.tariffs.first()
                if tar:
                    r = int(tar.freight_price)
            return r

        earned_revenue_total = sum(_calc_t_rev(t) for t in completed_trips_qs)
        settled_trips_count = completed_trips_qs.filter(is_customer_settled=True).count()
        total_completed_trips = completed_trips_qs.count()

        # Số đơn hàng gấp (cần xử lý trong 48h hoặc đang chờ điều xe)
        urgent_bookings_qs = bookings.exclude(status=BookingStatus.COMPLETED).filter(
            Q(loading_date__lte=today + datetime.timedelta(days=2)) | Q(status=BookingStatus.PENDING_DISPATCH) | Q(priority='URGENT')
        ).distinct()
        urgent_bookings_count = urgent_bookings_qs.count()
        urgent_in_48h_count = bookings.exclude(status=BookingStatus.COMPLETED).filter(
            loading_date__lte=today + datetime.timedelta(days=2)
        ).distinct().count()

        # Cụm 5 chỉ số tổng hợp kinh doanh tái cấu trúc theo chuẩn ERP:
        # 1. DOANH THU THỰC HIỆN | 2. DOANH THU DỰ KIẾN | 3. TỔNG ĐƠN HÀNG | 4. SỐ ĐƠN GẤP | 5. TỶ LỆ CHỐT BÁO GIÁ
        overview_metrics = {
            # Thẻ 1: DOANH THU THỰC HIỆN
            'earned_revenue': earned_revenue_total,
            'earned_revenue_trend': f"{total_completed_trips} Chuyến Hoàn Tất",
            'earned_revenue_note': f"{total_completed_trips} chuyến xe hoàn tất" + (f" · {settled_trips_count} đã đối soát" if settled_trips_count > 0 else ""),

            # Thẻ 2: DOANH THU DỰ KIẾN (Kế hoạch từ HĐ đã ký & phễu)
            'expected_revenue': q_signed['revenue'], # Doanh thu kế hoạch thực tế từ các HĐ đã ký
            'revenue_monthly': q_signed['revenue'], # Tương thích ngược
            'revenue_total_pipeline': total_monthly_expected_revenue, # Tổng toàn phễu
            'expected_revenue_trend': f"{approved_count} HĐ Đã Ký",
            'expected_revenue_note': f"{approved_count} HĐ ({q_signed['routes']} tuyến đã ký)" + (f" · {q_negotiating['count']} đang đàm phán" if q_negotiating['count'] > 0 else ""),
            'revenue_trend': f"{approved_count} HĐ Đã Ký",
            'revenue_note': f"{approved_count} HĐ ({q_signed['routes']} tuyến đã ký)",

            # Thẻ 3: TỔNG ĐƠN HÀNG
            'total_bookings': bookings.count(),
            'booking_trend': f"{bookings.count()} Đơn Tiếp Nhận",
            'booking_trend_direction': 'neutral',
            'booking_note': f"{bookings.filter(status=BookingStatus.PENDING_DISPATCH).count()} Chờ điều · {bookings.filter(status=BookingStatus.PARTIALLY_DISPATCHED).count()} Đang chạy",

            # Thẻ 4: SỐ ĐƠN GẤP
            'urgent_bookings': urgent_bookings_count,
            'urgent_trend': f"{urgent_bookings_count} Đơn Cần Xử Lý",
            'urgent_note': f"{urgent_in_48h_count} đơn đóng hàng trong 48h",

            # Thẻ 5: TỶ LỆ CHỐT BÁO GIÁ (WIN RATE %)
            'win_rate': win_rate,
            'win_rate_trend': f"{approved_count}/{total_quotes} Báo Giá Đã Chốt",
            'win_rate_trend_direction': 'neutral',
            'win_rate_note': f"{negotiating_count} đang đàm phán" + (f" · {pending_approval_count} chờ duyệt" if pending_approval_count > 0 else ""),

            # Tương thích ngược các trường cũ
            'total_containers': total_containers_sum,
            'dispatched_containers': dispatched_containers_sum,
            'remaining_containers': remaining_containers_sum,
            'container_trend': f"{total_containers_sum} Cont Kế Hoạch",
            'container_trend_direction': 'neutral',
            'container_note': f"Đã kéo: {dispatched_containers_sum} · Còn lại: {remaining_containers_sum} cont"
        }

        # 2. Thống kê 5 nhóm BOOKING / ĐƠN ĐẶT HÀNG:
        # [CHỜ ĐIỀU XE | ĐANG ĐIỀU XE | ĐƠN GẤP | CHẠY CẮT KÉO | ĐÃ HOÀN TẤT]
        def calc_booking_group(b_group, is_completed_group=False):
            cnt = b_group.count()
            conts = sum(b.total_containers or 1 for b in b_group)
            trips_qs = DispatchTrip.objects.filter(is_deleted=False, booking_order__in=b_group)
            trips_cnt = trips_qs.count()
            if is_completed_group:
                completed_conts = conts
                uncompleted_conts = 0
            else:
                completed_conts = sum(b.dispatched_containers or 0 for b in b_group)
                uncompleted_conts = max(0, conts - completed_conts)
            return {
                'count': cnt,
                'total_trips': trips_cnt,
                'total_containers': conts,
                'completed_containers': completed_conts,
                'uncompleted_containers': uncompleted_conts
            }

        bk_pending = calc_booking_group(bookings.filter(status=BookingStatus.PENDING_DISPATCH))
        bk_dispatching = calc_booking_group(bookings.filter(status=BookingStatus.PARTIALLY_DISPATCHED))
        bk_urgent = calc_booking_group(bookings.exclude(status=BookingStatus.COMPLETED).filter(
            Q(loading_date__lte=today + datetime.timedelta(days=2)) | Q(status=BookingStatus.PENDING_DISPATCH) | Q(priority='URGENT')
        ).distinct())
        bk_drop_hook = calc_booking_group(bookings.filter(trips__is_split_trip=True).distinct())
        bk_completed = calc_booking_group(bookings.filter(status=BookingStatus.COMPLETED), is_completed_group=True)

        return Response({
            'quotations': q_results,
            'bookings': b_results,
            'overview_metrics': overview_metrics,
            'stats': {
                'overview': overview_metrics,
                'quotation_stats': {
                    'signed': q_signed,
                    'pending': q_pending,
                    'negotiating': q_negotiating,
                    'sent': q_sent,
                    'rejected': q_rejected,
                    # Tương thích ngược
                    'total_quotes': total_quotes,
                    'negotiating_count': q_negotiating['count'],
                    'pending_approval': q_pending['count'],
                    'approved': q_signed['count'],
                    'rejected_count': q_rejected['count'],
                    'expected_revenue': total_monthly_expected_revenue
                },
                'booking_stats': {
                    'pending_dispatch_group': bk_pending,
                    'partially_dispatched_group': bk_dispatching,
                    'urgent_group': bk_urgent,
                    'drop_hook_group': bk_drop_hook,
                    'completed_group': bk_completed,
                    # Tương thích ngược
                    'total_bookings': bookings.count(),
                    'pending_dispatch': bk_pending['count'],
                    'partially_dispatched': bk_dispatching['count'],
                    'completed': bk_completed['count'],
                    'cancelled': bookings.filter(status=BookingStatus.CANCELLED).count(),
                    'total_containers': total_containers_sum,
                    'dispatched_containers': dispatched_containers_sum,
                    'remaining_containers': remaining_containers_sum
                }
            }
        })

    def post(self, request):
        """Tạo Đơn Đặt Hàng / Booking Hoặc Báo Giá Mới."""
        data = request.data
        action = data.get('action', 'create_booking')

        if action == 'create_booking':
            customer_name = data.get('customer', '').strip()
            customer = resolve_customer(customer_name)  # không tự gán khách đầu tiên khi không nhận ra tên: sai khách là sai tiền
            if not customer:
                return Response({'error': 'Vui lòng chọn khách hàng hợp lệ đã khai báo trong Danh Mục!'}, status=status.HTTP_400_BAD_REQUEST)

            from apps.master_data.models import Location
            pickup_str = data.get('pickup_location', '').strip()
            delivery_str = data.get('delivery_location', '').strip()
            dropoff_str = data.get('dropoff_location', '').strip()

            pickup_loc = Location.objects.filter(name__iexact=pickup_str).first() or Location.objects.filter(name__icontains=pickup_str).first()
            delivery_loc = Location.objects.filter(name__iexact=delivery_str).first() or Location.objects.filter(name__icontains=delivery_str).first()
            dropoff_loc = Location.objects.filter(name__iexact=dropoff_str).first() or Location.objects.filter(name__icontains=dropoff_str).first()

            now = timezone.now()
            yymm = now.strftime('%y%m')
            bk_prefix = f"BK.{yymm}."
            booking_code = next_code(BookingOrder, 'booking_code', bk_prefix, 3)  # mã tuần tự an toàn, không trùng
            
            loading_date = data.get('loading_date')
            if not loading_date:
                loading_date = timezone.now().date()

            # Hỗ trợ đa tệp đính kèm (Multi-files: booking_files[])
            uploaded_bk_files = request.FILES.getlist('booking_files') or request.FILES.getlist('files')
            if not uploaded_bk_files:
                single_f = request.FILES.get('booking_file') or request.FILES.get('file')
                if single_f:
                    uploaded_bk_files = [single_f]

            total_upload_bytes = sum(getattr(bf, 'size', 0) or 0 for bf in uploaded_bk_files)
            if total_upload_bytes > 10 * 1024 * 1024:
                return Response({'error': 'Tổng dung lượng tài liệu đính kèm không được vượt quá 10MB.'}, status=status.HTTP_400_BAD_REQUEST)

            for bf in uploaded_bk_files:
                try:
                    validate_uploaded_document(bf)
                except DjangoValidationError as ve:
                    return Response({'error': str(ve)}, status=status.HTTP_400_BAD_REQUEST)
                format_booking_attachment_filename(bf, booking_code)

            uploaded_bk_file = uploaded_bk_files[0] if uploaded_bk_files else None

            # Chuẩn hóa giờ hẹn (mặc định 08:00)
            loading_time_str = str(data.get('loading_time') or '08:00').strip()
            if loading_time_str.upper() in ['8H', '8']:
                loading_time_str = '08:00'

            # Đơn giá cước bán: chỉ lấy đúng giá người dùng nhập/áp dụng. Báo giá chỉ GỢI Ý trên màn hình, backend không tự điền.
            selling_freight_price = 0  # đặt theo dòng giá bên dưới

            from apps.dispatch import gss_bookings
            try:
                etd_d = gss_bookings._date(data.get('etd'), 'ETD')
                eta_d = gss_bookings._date(data.get('eta'), 'ETA')
                discharge_d = gss_bookings._date(data.get('discharge_date'), 'Ngày dỡ hàng')
                do_expiry_d = gss_bookings._date(data.get('do_expiry'), 'Hạn D/O')
                gss_bookings.check_etd_eta(etd_d, eta_d)
                cargo_value_d = gss_bookings.parse_cargo_value(data.get('cargo_value'))
                invoice_no_s = str(data.get('invoice_no') or '').strip()
                if len(invoice_no_s) > 100:
                    raise DjangoValidationError('Số Invoice quá dài (tối đa 100 ký tự).')
                cargo_currency_s = gss_bookings.parse_cargo_currency(data.get('cargo_currency'))
                priority_s = gss_bookings.parse_priority(data.get('priority'))
                gss_bookings.split_customs_numbers(data.get('customs_declaration_number'))
                gss_bookings.check_duplicate_bl(BookingOrder(
                    booking_type=data.get('booking_type', 'EXPORT_FCL'), booking_number=data.get('booking_number', '').strip().upper(),
                    mbl_number=data.get('mbl_number', '').strip().upper(), hbl_number=data.get('hbl_number', '').strip().upper()))
                _tmp =BookingOrder(container_size=str(data.get('container_size') or '').strip().upper())
                price_lines = gss_bookings.parse_price_lines(data, _tmp) or []
                selling_freight_price = price_lines[0]['unit_price'] if price_lines else 0
            except DjangoValidationError as ve:
                return Response({'error': ' '.join(ve.messages)}, status=status.HTTP_400_BAD_REQUEST)

            curr_emp = getattr(request.user, 'employee', None)
            booking = BookingOrder.objects.create(
                etd=etd_d, eta=eta_d, discharge_date=discharge_d, do_expiry=do_expiry_d, cargo_value=cargo_value_d, invoice_no=invoice_no_s,
                cargo_currency=cargo_currency_s, priority=priority_s,
                booking_code=booking_code,
                customer=customer,
                created_by=curr_emp,
                booking_type=data.get('booking_type', 'EXPORT_FCL'),
                booking_number=data.get('booking_number', '').strip().upper(),
                shipping_line=data.get('shipping_line', '').strip().upper(),
                vessel_voyage=data.get('vessel_voyage', '').strip(),
                container_size=data.get('container_size', '40HC'),
                total_containers=int(data.get('total_containers') or 1),
                commodity=data.get('commodity', '').strip(),
                mbl_number=data.get('mbl_number', '').strip().upper(),
                hbl_number=data.get('hbl_number', '').strip().upper(),
                supplier_name=data.get('supplier_name', '').strip(),
                port_of_loading=data.get('port_of_loading', '').strip().upper(),
                port_of_discharge=data.get('port_of_discharge', '').strip().upper(),
                hs_code=data.get('hs_code', '').strip(),
                pickup_location=pickup_str.upper(),
                delivery_location=delivery_str.upper(),
                dropoff_location=dropoff_str.upper(),
                pickup_loc=pickup_loc,
                delivery_loc=delivery_loc,
                dropoff_loc=dropoff_loc,
                si_cutoff=data.get('si_cutoff', ''),
                vgm_cutoff=data.get('vgm_cutoff', ''),
                closing_time=data.get('closing_time', ''),
                loading_date=loading_date,
                loading_time=loading_time_str,
                free_time_detention=int(data.get('free_time_detention') or 7),
                free_time_demurrage=int(data.get('free_time_demurrage') or 7),
                dem_start_date=_opt_date(data.get('dem_start_date')),
                det_start_date=_opt_date(data.get('det_start_date')),
                dem_expiry_override=_opt_date(data.get('dem_expiry_override')),
                det_expiry_override=_opt_date(data.get('det_expiry_override')),
                destination_notes=str(data.get('destination_notes') or '').strip(),
                road_restrictions=str(data.get('road_restrictions') or '').strip(),
                selling_freight_price=selling_freight_price,
                container_deposit=max(0, float(data.get('container_deposit') or 0)),
                booking_file=uploaded_bk_file,
                status=data.get('status', BookingStatus.PENDING_DISPATCH),
                notes=data.get('notes', '')
            )

            gss_bookings.write_price_lines(booking, price_lines)
            if data.get('customs_declaration_number'):
                gss_bookings.sync_customs_numbers(booking, data.get('customs_declaration_number'))

            _tid = str(data.get('pod_template_id') or '').strip()
            if _tid.isdigit():
                from apps.customers.models import PodTemplate
                _tpl = PodTemplate.objects.filter(pk=_tid, is_deleted=False, is_active=True).first()
                if _tpl:
                    booking.pod_template = _tpl
                    booking.save(update_fields=['pod_template'])

            # Lưu tất cả các file đính kèm vào BookingDocument với tên đã gán mã Booking
            for bf in uploaded_bk_files:
                doc_file_name = getattr(bf, 'name', '') or f"{booking.booking_code}_booking_document"
                BookingDocument.objects.create(
                    booking=booking,
                    file=bf,
                    file_name=doc_file_name,
                    file_size=getattr(bf, 'size', 0)
                )

            return Response({
                'success': True, 
                'message': f'Tiếp nhận đơn hàng / booking {booking.booking_code} thành công!', 
                'booking_id': booking.id,
                'documents_count': len(uploaded_bk_files)
            })

        elif action == 'create_quotation':
            customer_name = data.get('customer', '').strip()
            customer = resolve_customer(customer_name)  # không tự gán khách đầu tiên khi không nhận ra tên
            if not customer:
                return Response({'error': 'Vui lòng chọn khách hàng hợp lệ đã khai báo trong Danh Mục!'}, status=status.HTTP_400_BAD_REQUEST)

            now = timezone.now()
            yymm = now.strftime('%y%m')
            q_prefix = f"BG.{yymm}."
            q_code = next_code(Quotation, 'quotation_code', q_prefix, 3)  # mã tuần tự an toàn, không trùng

            valid_until_d = None
            if data.get('valid_until'):
                try:
                    valid_until_d = datetime.datetime.strptime(data.get('valid_until').strip(), '%Y-%m-%d').date()
                except Exception:
                    pass

            # Xử lý danh sách tuyến đường (items list)
            items_raw = data.get('items') or data.get('items_json')
            items_list = []
            if items_raw:
                if isinstance(items_raw, str):
                    import json
                    try:
                        items_list = json.loads(items_raw)
                    except Exception:
                        items_list = []
                elif isinstance(items_raw, list):
                    items_list = items_raw

            first_route = data.get('route_description', '').strip()
            first_unit_price = float(data.get('unit_price') or 0)
            first_trips = int(data.get('monthly_trips') or data.get('expected_trips_monthly') or 1)
            first_orig_zone = data.get('origin_zone', '').strip()
            first_dest_zone = data.get('destination_zone', '').strip()
            first_est_km = int(data.get('estimated_km') or 0)
            first_cargo = data.get('cargo_type', 'Container 40HC / Hàng tổng hợp').strip()

            if items_list and len(items_list) > 0:
                it0 = items_list[0]
                first_route = it0.get('route_description', first_route) or first_route
                first_unit_price = float(it0.get('unit_price', first_unit_price) or first_unit_price)
                first_trips = sum(int(it.get('expected_trips_monthly') or 0) for it in items_list) or int(it0.get('expected_trips_monthly', first_trips) or first_trips)
                first_orig_zone = it0.get('origin_zone', first_orig_zone) or first_orig_zone
                first_dest_zone = it0.get('destination_zone', first_dest_zone) or first_dest_zone
                first_est_km = int(it0.get('estimated_km', first_est_km) or first_est_km)
                first_cargo = it0.get('cargo_type', first_cargo) or first_cargo

            pricing_method = data.get('pricing_method', 'MULTI_ROUTE').strip() or 'MULTI_ROUTE'
            base_fuel_price = float(data.get('base_fuel_price') or 21000)
            fuel_step_vnd = float(data.get('fuel_step_vnd') or 1000)
            fuel_ratio_percent = float(data.get('fuel_ratio_percent') or 3.5)
            fuel_surcharge_formula = data.get('fuel_surcharge_formula', '').strip() or f"Mỗi khi giá dầu DO 0.05S Petrolimex thay đổi {int(fuel_step_vnd):,} đ/lít so với giá cơ sở ({int(base_fuel_price):,} đ), đơn giá cước vận chuyển sẽ điều chỉnh tăng/giảm tương ứng {fuel_ratio_percent}%."

            with transaction.atomic():
                curr_emp = getattr(request.user, 'employee', None)
                quotation = Quotation.objects.create(
                    quotation_code=q_code,
                    customer=customer,
                    created_by=curr_emp,
                    pricing_method=pricing_method,
                    base_fuel_price=base_fuel_price,
                    fuel_step_vnd=fuel_step_vnd,
                    fuel_ratio_percent=fuel_ratio_percent,
                    fuel_surcharge_formula=fuel_surcharge_formula,
                    **_surcharge_kwargs(data),
                    origin_zone=first_orig_zone,
                    destination_zone=first_dest_zone,
                    estimated_km=first_est_km,
                    route_description=first_route,
                    unit_price=first_unit_price,
                    expected_trips_monthly=first_trips,
                    status=data.get('status', 'NEGOTIATING'),
                    notes=data.get('notes', '').strip(),
                    template_type=data.get('template_type', 'STANDARD').strip(),
                    contact_person=data.get('contact_person', '').strip(),
                    contact_phone=data.get('contact_phone', '').strip(),
                    contact_email=data.get('contact_email', '').strip(),
                    cargo_type=first_cargo,
                    valid_until=valid_until_d
                )

                if items_list and len(items_list) > 0:
                    for it in items_list:
                        r_desc = it.get('route_description', '').strip()
                        if not r_desc:
                            continue
                        QuotationItem.objects.create(
                            quotation=quotation,
                            route_description=r_desc,
                            origin_zone=it.get('origin_zone', '').strip(),
                            destination_zone=it.get('destination_zone', '').strip(),
                            cargo_type=it.get('cargo_type', first_cargo).strip(),
                            estimated_km=int(it.get('estimated_km') or 0),
                            unit_price=float(it.get('unit_price') or 0),
                            expected_trips_monthly=int(it.get('expected_trips_monthly') or 1),
                            surcharges=float(it.get('surcharges') or 0),
                            notes=it.get('notes', '').strip()
                        )
                else:
                    # Tạo 1 item mặc định từ thông tin tuyến đơn
                    QuotationItem.objects.create(
                        quotation=quotation,
                        route_description=first_route,
                        origin_zone=first_orig_zone,
                        destination_zone=first_dest_zone,
                        cargo_type=first_cargo,
                        estimated_km=first_est_km,
                        unit_price=first_unit_price,
                        expected_trips_monthly=first_trips,
                        notes=''
                    )

            return Response({
                'success': True, 
                'message': f'Tạo Báo Giá {quotation.quotation_code} thành công!', 
                'quotation_id': quotation.id,
                'items_count': quotation.items.count()
            })

        return Response({'error': 'Hành động không hợp lệ'}, status=status.HTTP_400_BAD_REQUEST)


class QuotationDetailAPIView(APIView):
    """API Xem chi tiết, Cập nhật và Xóa mềm Báo Giá."""
    permission_classes = [IsSalesOrDirector]
    def get(self, request, pk):
        from core.security import parse_public_id
        q = None
        if isinstance(pk, int) or (isinstance(pk, str) and pk.isdigit()):
            q = Quotation.objects.filter(pk=int(pk), is_deleted=False).select_related('customer').prefetch_related('items').first()
        elif isinstance(pk, str):
            pid = parse_public_id(pk)
            if pid:
                q = Quotation.objects.filter(public_id=pid, is_deleted=False).select_related('customer').prefetch_related('items').first()
            if not q:
                q = Quotation.objects.filter(quotation_code=pk, is_deleted=False).select_related('customer').prefetch_related('items').first()
        if not q:
            return Response({'error': 'Không tìm thấy báo giá'}, status=status.HTTP_404_NOT_FOUND)

        q_items = []
        for it in q.items.filter(is_deleted=False):
            q_items.append({
                'id': it.id,
                'route_description': it.route_description,
                'origin_zone': it.origin_zone,
                'destination_zone': it.destination_zone,
                'cargo_type': it.cargo_type,
                'estimated_km': it.estimated_km,
                'unit_price': float(it.unit_price),
                'expected_trips_monthly': it.expected_trips_monthly,
                'surcharges': float(it.surcharges),
                'line_revenue': float(it.line_revenue),
                'notes': it.notes
            })

        return Response({
            'id': q.id,
            'hashid': q.hashid,
            'quotation_code': q.quotation_code,
            'customer_id': q.customer.id,
            'customer_name': q.customer.name,
            'customer_tax_code': q.customer.tax_code or '',
            'customer_address': q.customer.address or '',
            'customer_phone': q.customer.phone or '',
            'customer_contact': q.customer.contact_person or '',
            'pricing_method': q.pricing_method or 'MULTI_ROUTE',
            'pricing_method_display': q.get_pricing_method_display(),
            'base_fuel_price': float(q.base_fuel_price or 21000),
            'fuel_step_vnd': float(q.fuel_step_vnd or 1000),
            'fuel_ratio_percent': float(q.fuel_ratio_percent or 3.5),
            'fuel_surcharge_formula': q.fuel_surcharge_formula or '',
            **_surcharge_dict(q),
            'origin_zone': q.origin_zone or '',
            'destination_zone': q.destination_zone or '',
            'estimated_km': q.estimated_km or 0,
            'route_description': q.route_description,
            'unit_price': float(q.unit_price),
            'expected_trips_monthly': q.expected_trips_monthly,
            'expected_revenue': float(q.expected_revenue),
            'items': q_items,
            'status': q.status,
            'status_display': q.get_status_display(),
            'notes': q.notes or '',
            'template_type': q.template_type or 'STANDARD',
            'contact_person': q.contact_person or q.customer.contact_person or '',
            'contact_phone': q.contact_phone or q.customer.phone or '',
            'contact_email': q.contact_email or '',
            'cargo_type': q.cargo_type or 'Hàng tổng hợp / Container',
            'valid_until': q.valid_until.strftime('%Y-%m-%d') if q.valid_until else '',
            'created_at': q.created_at.strftime('%d/%m/%Y') if q.created_at else '',
            'created_at_iso': q.created_at.strftime('%Y-%m-%d') if q.created_at else '',
            'can_edit': check_can_edit_or_delete(request.user, q, owner_field='created_by', action='edit')[0],
            'can_delete': (
                check_can_edit_or_delete(request.user, q, owner_field='created_by', action='edit')[0]
                and q.status != 'APPROVED'
            ),
            'creator_name': (q.created_by.nickname or q.created_by.full_name) if q.created_by else ''
        })

    def put(self, request, pk):
        q = Quotation.objects.filter(pk=pk, is_deleted=False).first()
        if not q:
            return Response({'error': 'Không tìm thấy báo giá'}, status=status.HTTP_404_NOT_FOUND)
        can_edit, edit_msg = check_can_edit_or_delete(request.user, q, owner_field='created_by', action='edit')
        if not can_edit:
            return Response({'error': edit_msg}, status=status.HTTP_403_FORBIDDEN)
        data = request.data
        customer_name = data.get('customer', '').strip()
        if customer_name:
            customer = resolve_customer(customer_name)
            if customer:
                q.customer = customer

        if 'pricing_method' in data and data['pricing_method']:
            q.pricing_method = data['pricing_method'].strip()
        if 'base_fuel_price' in data and data['base_fuel_price'] is not None:
            q.base_fuel_price = float(data['base_fuel_price'])
        if 'fuel_step_vnd' in data and data['fuel_step_vnd'] is not None:
            q.fuel_step_vnd = float(data['fuel_step_vnd'])
        if 'fuel_ratio_percent' in data and data['fuel_ratio_percent'] is not None:
            q.fuel_ratio_percent = float(data['fuel_ratio_percent'])
        if 'fuel_surcharge_formula' in data:
            q.fuel_surcharge_formula = data['fuel_surcharge_formula'].strip()
        for key, value in _surcharge_kwargs(data, only_present=True).items():
            setattr(q, key, value)

        if 'origin_zone' in data:
            q.origin_zone = data['origin_zone'].strip()
        if 'destination_zone' in data:
            q.destination_zone = data['destination_zone'].strip()
        if 'estimated_km' in data and data['estimated_km'] is not None:
            q.estimated_km = int(data['estimated_km'] or 0)
        if 'route_description' in data:
            q.route_description = data['route_description'].strip()
        if 'unit_price' in data and data['unit_price']:
            q.unit_price = float(data['unit_price'])
        if 'monthly_trips' in data and data['monthly_trips']:
            q.expected_trips_monthly = int(data['monthly_trips'])
        elif 'expected_trips_monthly' in data and data['expected_trips_monthly']:
            q.expected_trips_monthly = int(data['expected_trips_monthly'])
        if 'status' in data and data['status']:
            q.status = data['status']
        if 'notes' in data:
            q.notes = data['notes']
        if 'template_type' in data and data['template_type']:
            q.template_type = data['template_type'].strip()
        if 'contact_person' in data:
            q.contact_person = data['contact_person'].strip()
        if 'contact_phone' in data:
            q.contact_phone = data['contact_phone'].strip()
        if 'contact_email' in data:
            q.contact_email = data['contact_email'].strip()
        if 'cargo_type' in data:
            q.cargo_type = data['cargo_type'].strip()
        if 'valid_until' in data:
            if data['valid_until']:
                try:
                    q.valid_until = datetime.datetime.strptime(data['valid_until'].strip(), '%Y-%m-%d').date()
                except Exception:
                    pass
            else:
                q.valid_until = None

        # Xử lý cập nhật danh sách nhiều tuyến đường (items list)
        items_raw = data.get('items') or data.get('items_json')
        items_list = None
        if items_raw is not None:
            if isinstance(items_raw, str):
                import json
                try:
                    items_list = json.loads(items_raw)
                except Exception:
                    items_list = None
            elif isinstance(items_raw, list):
                items_list = items_raw

        with transaction.atomic():
            if items_list and len(items_list) > 0:
                # Xóa các dòng cũ và tạo mới lại
                q.items.all().delete()
                for it in items_list:
                    r_desc = it.get('route_description', '').strip()
                    if not r_desc:
                        continue
                    QuotationItem.objects.create(
                        quotation=q,
                        route_description=r_desc,
                        origin_zone=it.get('origin_zone', '').strip(),
                        destination_zone=it.get('destination_zone', '').strip(),
                        cargo_type=it.get('cargo_type', q.cargo_type).strip(),
                        estimated_km=int(it.get('estimated_km') or 0),
                        unit_price=float(it.get('unit_price') or 0),
                        expected_trips_monthly=int(it.get('expected_trips_monthly') or 1),
                        surcharges=float(it.get('surcharges') or 0),
                        notes=it.get('notes', '').strip()
                    )
                # Đồng bộ dòng đầu tiên vào fields cha của Quotation
                it0 = items_list[0]
                q.route_description = it0.get('route_description', q.route_description)
                q.unit_price = float(it0.get('unit_price', q.unit_price) or q.unit_price)
                q.expected_trips_monthly = sum(int(it.get('expected_trips_monthly') or 0) for it in items_list) or int(it0.get('expected_trips_monthly', q.expected_trips_monthly) or q.expected_trips_monthly)
                if it0.get('origin_zone'): q.origin_zone = it0.get('origin_zone')
                if it0.get('destination_zone'): q.destination_zone = it0.get('destination_zone')
                if it0.get('estimated_km'): q.estimated_km = int(it0.get('estimated_km'))

            q.save()

        q_items = []
        for it in q.items.filter(is_deleted=False):
            q_items.append({
                'id': it.id,
                'route_description': it.route_description,
                'origin_zone': it.origin_zone,
                'destination_zone': it.destination_zone,
                'cargo_type': it.cargo_type,
                'estimated_km': it.estimated_km,
                'unit_price': float(it.unit_price),
                'expected_trips_monthly': it.expected_trips_monthly,
                'surcharges': float(it.surcharges),
                'line_revenue': float(it.line_revenue),
                'notes': it.notes
            })

        return Response({
            'success': True,
            'message': f'Cập nhật báo giá {q.quotation_code} thành công!',
            'quotation': {
                'id': q.id,
                'quotation_code': q.quotation_code,
                'customer_name': q.customer.name,
                'pricing_method': q.pricing_method,
                'base_fuel_price': float(q.base_fuel_price),
                'fuel_step_vnd': float(q.fuel_step_vnd),
                'fuel_ratio_percent': float(q.fuel_ratio_percent),
                'fuel_surcharge_formula': q.fuel_surcharge_formula,
                **_surcharge_dict(q),
                'origin_zone': q.origin_zone,
                'destination_zone': q.destination_zone,
                'estimated_km': q.estimated_km,
                'unit_price': float(q.unit_price),
                'expected_trips_monthly': q.expected_trips_monthly,
                'expected_revenue': float(q.expected_revenue),
                'items': q_items,
                'status': q.status,
                'notes': q.notes,
                'template_type': q.template_type
            }
        })

    def patch(self, request, pk):
        return self.put(request, pk)

    def delete(self, request, pk):
        q = Quotation.objects.filter(pk=pk, is_deleted=False).first()
        if not q:
            return Response({'error': 'Không tìm thấy báo giá'}, status=status.HTTP_404_NOT_FOUND)
        can_del, del_msg = check_can_edit_or_delete(request.user, q, owner_field='created_by', action='delete')
        if not can_del:
            return Response({'error': del_msg}, status=status.HTTP_403_FORBIDDEN)
        if q.status == 'APPROVED':
            return Response({
                'error': f"Báo giá [{q.quotation_code}] đã được phê duyệt chính thức (APPROVED). Vui lòng chuyển trạng thái sang TỪ CHỐI hoặc HẾT HẠN trước khi xóa."
            }, status=status.HTTP_400_BAD_REQUEST)
        q.is_deleted = True
        q.save(update_fields=['is_deleted'])
        return Response({'success': True, 'message': f'Đã xóa báo giá {q.quotation_code}'})


class QuotationStatusAPIView(APIView):
    """API Cập nhật nhanh trạng thái chu trình Báo Giá (Sales Funnel)."""
    permission_classes = [IsSalesOrDirector]
    def patch(self, request, pk):
        q = Quotation.objects.filter(pk=pk, is_deleted=False).first()
        if not q:
            return Response({'error': 'Không tìm thấy báo giá'}, status=status.HTTP_404_NOT_FOUND)
        new_status = request.data.get('status')
        valid_statuses = ['SENT', 'NEGOTIATING', 'PENDING_APPROVAL', 'APPROVED', 'REJECTED', 'EXPIRED']
        if new_status not in valid_statuses:
            return Response({'error': f'Trạng thái không hợp lệ. Cho phép: {valid_statuses}'}, status=status.HTTP_400_BAD_REQUEST)
        q.status = new_status
        q.save(update_fields=['status', 'updated_at'])
        return Response({
            'success': True,
            'message': f'Đã chuyển trạng thái báo giá {q.quotation_code} sang [{q.get_status_display()}]!',
            'status': q.status,
            'status_display': q.get_status_display()
        })

    def post(self, request, pk):
        return self.patch(request, pk)
