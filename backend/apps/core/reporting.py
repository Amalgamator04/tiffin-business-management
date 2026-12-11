import calendar
import csv
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from django.db.models import Count, DecimalField, F, Max, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import (
    AccountAdjustment,
    Bill,
    Customer,
    DailyReconciliation,
    Order,
    Payment,
    PaymentAllocation,
)

ZERO = Value(Decimal('0.00'), output_field=DecimalField(max_digits=14, decimal_places=2))
DECIMAL_FIELD = DecimalField(max_digits=14, decimal_places=2)


def _amount(value):
    return value or Decimal('0.00')


def _date_param(params, name):
    value = params.get(name)
    if not value:
        return None
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        parsed = None
    if not parsed:
        raise ValidationError({name: 'Use a valid YYYY-MM-DD date.'})
    return parsed


def _filters(params):
    start = _date_param(params, 'from_date')
    end = _date_param(params, 'to_date')
    if start and end and start > end:
        raise ValidationError({'from_date': 'Start date must be on or before end date.'})
    customer_id = params.get('customer')
    if customer_id and not Customer.objects.filter(pk=customer_id).exists():
        raise ValidationError({'customer': 'Select a valid customer.'})
    return start, end, customer_id


def _order_queryset(start=None, end=None, customer_id=None):
    queryset = Order.objects.filter(status='ACTIVE')
    if start:
        queryset = queryset.filter(order_date__gte=start)
    if end:
        queryset = queryset.filter(order_date__lte=end)
    if customer_id:
        queryset = queryset.filter(customer_id=customer_id)
    return queryset


def _payment_queryset(start=None, end=None, customer_id=None):
    queryset = Payment.objects.filter(status='ACTIVE')
    if start:
        queryset = queryset.filter(payment_date__gte=start)
    if end:
        queryset = queryset.filter(payment_date__lte=end)
    if customer_id:
        queryset = queryset.filter(customer_id=customer_id)
    return queryset


def _bill_queryset(start=None, end=None, customer_id=None):
    queryset = Bill.objects.filter(status='FINALIZED')
    if start:
        queryset = queryset.filter(bill_date__gte=start)
    if end:
        queryset = queryset.filter(bill_date__lte=end)
    if customer_id:
        queryset = queryset.filter(customer_id=customer_id)
    return queryset


def _bill_balances(as_of, customer_id=None, before=None):
    allocation_filter = Q(
        allocations__allocation_type='BILL_PAYMENT',
        allocations__payment__status='ACTIVE',
    )
    if as_of:
        allocation_filter &= Q(allocations__created_at__date__lte=as_of)
    bills = Bill.objects.filter(status='FINALIZED')
    if as_of:
        bills = bills.filter(bill_date__lte=as_of)
    if before:
        bills = bills.filter(bill_date__lt=before)
    if customer_id:
        bills = bills.filter(customer_id=customer_id)
    bills = bills.select_related('customer').annotate(
        paid=Coalesce(
            Sum('allocations__amount', filter=allocation_filter),
            ZERO,
            output_field=DECIMAL_FIELD,
        )
    )
    result = []
    for bill in bills:
        due = max(Decimal('0.00'), bill.grand_total - bill.paid)
        result.append((bill, due))
    return result


def bill_financial_summary(bill, as_of=None):
    """Return bill-linked payment balances without counting customer credit."""
    payment_date = max(as_of or timezone.localdate(), bill.bill_date)
    balances = _bill_balances(payment_date, customer_id=bill.customer_id)
    current_due = bill.grand_total
    previous_outstanding = Decimal('0.00')
    for related_bill, due in balances:
        if related_bill.pk == bill.pk:
            current_due = due
        elif related_bill.bill_date < bill.bill_date:
            previous_outstanding += due
    current_due = max(Decimal('0.00'), current_due)
    paid_amount = min(bill.grand_total, max(Decimal('0.00'), bill.grand_total - current_due))
    payment_status = 'PAID' if current_due == 0 else 'PARTIAL' if paid_amount > 0 else 'UNPAID'
    return {
        'paid_amount': paid_amount,
        'balance_due': current_due,
        'previous_outstanding': previous_outstanding,
        'total_customer_dues': previous_outstanding + current_due,
        'payment_status': payment_status,
    }


def _bill_timeline(bills, as_of):
    bills = list(bills.select_related('customer'))
    if not bills:
        return []
    payment_rows = PaymentAllocation.objects.filter(
        bill_id__in=[bill.id for bill in bills],
        allocation_type='BILL_PAYMENT',
        payment__status='ACTIVE',
        created_at__date__lte=as_of,
    ).values('bill_id').annotate(
        paid=Sum('amount'),
        last_payment=Max('created_at'),
    )
    payment_map = {row['bill_id']: row for row in payment_rows}
    rows = []
    for bill in bills:
        payment = payment_map.get(bill.id, {})
        paid = _amount(payment.get('paid'))
        due = max(Decimal('0.00'), bill.grand_total - paid)
        if due == 0:
            status = 'PAID'
        elif paid:
            status = 'PARTIAL'
        else:
            status = 'UNPAID'
        last_payment = payment.get('last_payment')
        rows.append({
            'bill_id': str(bill.id),
            'customer_id': str(bill.customer_id),
            'record_type': 'Invoice',
            'bill': bill.bill_number,
            'order_reference': '',
            'bill_date': bill.bill_date,
            'customer': bill.customer.name,
            'customer_code': bill.customer.customer_code,
            'phone_number': bill.customer.phone_number,
            'area': bill.customer.area,
            'address': bill.customer.address,
            'bill_amount': bill.grand_total,
            'paid_amount': paid,
            'balance_due': due,
            'last_payment_date': last_payment.date() if last_payment else None,
            'days_outstanding': max(0, (as_of - bill.bill_date).days) if due else 0,
            'payment_status': status,
        })
    return rows


def _workbook_unpaid_orders(as_of, customer_id=None):
    orders = Order.objects.filter(
        status='ACTIVE',
        billing_status='BILLED',
        source_payment_status='UNPAID',
        order_date__lte=as_of,
    ).exclude(
        bill_items__bill__status='FINALIZED',
    )
    if customer_id:
        orders = orders.filter(customer_id=customer_id)
    return orders.select_related('customer').distinct().order_by('order_date','created_at')


def _advance_and_unallocated(as_of, customer_id=None):
    payments = Payment.objects.filter(status='ACTIVE')
    if as_of:
        payments = payments.filter(payment_date__lte=as_of)
    if customer_id:
        payments = payments.filter(customer_id=customer_id)
    payments = payments.prefetch_related('allocations')
    advance = Decimal('0.00')
    unallocated = Decimal('0.00')
    for payment in payments:
        allocations = [
            allocation for allocation in payment.allocations.all()
            if not as_of or allocation.created_at.date() <= as_of
        ]
        allocated_total = sum((item.amount for item in allocations), Decimal('0.00'))
        advance += sum(
            (item.amount for item in allocations if item.allocation_type == 'ADVANCE_CREDIT'),
            Decimal('0.00'),
        )
        unallocated += sum(
            (item.amount for item in allocations if item.allocation_type == 'UNALLOCATED'),
            Decimal('0.00'),
        )
        unallocated += max(Decimal('0.00'), payment.amount - allocated_total)
    return advance, unallocated


def _previous_month(value):
    return (value.replace(day=1) - timedelta(days=1)).replace(day=1)


def _monthly_charts(today):
    month_start = today.replace(day=1)
    first_month = month_start
    for _ in range(11):
        first_month = _previous_month(first_month)
    end = today

    orders = Order.objects.filter(
        status='ACTIVE',
        order_date__gte=first_month,
        order_date__lte=end,
    )
    monthly_orders = {
        date(row['order_date__year'], row['order_date__month'], 1): row
        for row in orders.values('order_date__year', 'order_date__month').annotate(
            count=Count('id'),
            breakfast=Sum('breakfast_amount'),
            lunch=Sum('lunch_amount'),
            extra=Sum('extra_amount'),
        ).order_by('order_date__year', 'order_date__month')
    }
    daily_orders = Order.objects.filter(
        status='ACTIVE',
        order_date__gte=today - timedelta(days=29),
        order_date__lte=today,
    )
    daily_rows = daily_orders.values('order_date').annotate(
        count=Count('id'),
        breakfast=Sum('breakfast_amount'),
        lunch=Sum('lunch_amount'),
        extra=Sum('extra_amount'),
    ).order_by('order_date')
    monthly_payments = {
        date(row['payment_date__year'], row['payment_date__month'], 1): _amount(row['amount'])
        for row in Payment.objects.filter(status='ACTIVE', payment_date__gte=first_month, payment_date__lte=end)
        .values('payment_date__year', 'payment_date__month').annotate(amount=Sum('amount'))
        .order_by('payment_date__year', 'payment_date__month')
    }
    monthly_bills = {
        date(row['bill_date__year'], row['bill_date__month'], 1): _amount(row['amount'])
        for row in Bill.objects.filter(status='FINALIZED', bill_date__gte=first_month, bill_date__lte=end)
        .values('bill_date__year', 'bill_date__month').annotate(amount=Sum('grand_total'))
        .order_by('bill_date__year', 'bill_date__month')
    }
    monthly_bill_allocations = {
        date(row['created_at__year'], row['created_at__month'], 1): _amount(row['amount'])
        for row in PaymentAllocation.objects.filter(
            allocation_type='BILL_PAYMENT',
            payment__status='ACTIVE',
            bill__status='FINALIZED',
            created_at__date__gte=first_month,
            created_at__date__lte=end,
        ).values('created_at__year', 'created_at__month').annotate(amount=Sum('amount'))
        .order_by('created_at__year', 'created_at__month')
    }

    prior_bills = _amount(Bill.objects.filter(
        status='FINALIZED',
        bill_date__lt=first_month,
    ).aggregate(value=Sum('grand_total'))['value'])
    prior_allocations = _amount(PaymentAllocation.objects.filter(
        allocation_type='BILL_PAYMENT',
        payment__status='ACTIVE',
        bill__status='FINALIZED',
        created_at__date__lt=first_month,
        bill__bill_date__lt=first_month,
    ).aggregate(value=Sum('amount'))['value'])
    outstanding = max(Decimal('0.00'), prior_bills - prior_allocations)

    daily = [{
        'date': row['order_date'].isoformat(),
        'orders': row['count'],
        'sales': str(_amount(row['breakfast']) + _amount(row['lunch']) + _amount(row['extra'])),
    } for row in daily_rows]
    monthly = []
    payments_vs_outstanding = []
    cursor = first_month
    while cursor <= month_start:
        order_row = monthly_orders.get(cursor, {})
        sales = _amount(order_row.get('breakfast')) + _amount(order_row.get('lunch')) + _amount(order_row.get('extra'))
        outstanding = max(
            Decimal('0.00'),
            outstanding + monthly_bills.get(cursor, Decimal('0.00')) - monthly_bill_allocations.get(cursor, Decimal('0.00')),
        )
        monthly.append({
            'month': cursor.strftime('%Y-%m'),
            'orders': order_row.get('count', 0),
            'sales': str(sales),
            'breakfast': str(_amount(order_row.get('breakfast'))),
            'lunch': str(_amount(order_row.get('lunch'))),
            'extra': str(_amount(order_row.get('extra'))),
        })
        payments_vs_outstanding.append({
            'month': cursor.strftime('%Y-%m'),
            'payments_received': str(monthly_payments.get(cursor, Decimal('0.00'))),
            'outstanding': str(outstanding),
        })
        cursor = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
    return daily, monthly, payments_vs_outstanding


def build_dashboard_data():
    today = timezone.localdate()
    active_orders = Order.objects.filter(status='ACTIVE')
    order_summary = active_orders.aggregate(
        count=Count('id'),
        breakfast=Sum('breakfast_amount'),
        lunch=Sum('lunch_amount'),
        extra=Sum('extra_amount'),
    )
    breakfast = _amount(order_summary['breakfast'])
    lunch = _amount(order_summary['lunch'])
    extra = _amount(order_summary['extra'])
    unbilled = active_orders.filter(billing_status='NOT_BILLED').aggregate(
        count=Count('id'),
        breakfast=Sum('breakfast_amount'),
        lunch=Sum('lunch_amount'),
        extra=Sum('extra_amount'),
    )
    unbilled_amount = _amount(unbilled['breakfast']) + _amount(unbilled['lunch']) + _amount(unbilled['extra'])

    bills = Bill.objects.filter(status='FINALIZED')
    unpaid_bill_rows = [
        row for row in _bill_timeline(bills.filter(bill_date__lte=today), today)
        if row['balance_due'] > 0
    ]
    for order in _workbook_unpaid_orders(today):
        unpaid_bill_rows.append({
            'bill_id': f'workbook-order-{order.id}',
            'customer_id': str(order.customer_id),
            'order_id': str(order.id),
            'record_type': 'Workbook billed order',
            'bill': '',
            'order_reference': order.order_number,
            'bill_date': order.order_date,
            'customer': order.customer.name,
            'customer_code': order.customer.customer_code,
            'phone_number': order.customer.phone_number,
            'area': order.customer.area,
            'address': order.customer.address,
            'bill_amount': order.total,
            'paid_amount': Decimal('0.00'),
            'balance_due': order.total,
            'last_payment_date': None,
            'days_outstanding': max(0,(today-order.order_date).days),
            'payment_status': 'UNPAID (EXCEL)',
        })
    unpaid_bill_rows.sort(key=lambda row: (row['days_outstanding'], row['balance_due']), reverse=True)
    outstanding = sum((row['balance_due'] for row in unpaid_bill_rows), Decimal('0.00'))
    payments_received = _amount(Payment.objects.filter(status='ACTIVE').aggregate(value=Sum('amount'))['value'])
    excel_paid = active_orders.filter(source_payment_status='PAID').aggregate(
        count=Count('id'),
        amount=Sum(F('breakfast_amount')+F('lunch_amount')+F('extra_amount')),
    )
    excel_paid_amount = _amount(excel_paid['amount'])
    advance, unallocated_amount = _advance_and_unallocated(today)
    daily, monthly, payments_vs_outstanding = _monthly_charts(today)

    category_totals = [
        {'category': 'Breakfast', 'value': str(breakfast)},
        {'category': 'Lunch', 'value': str(lunch)},
        {'category': 'Extra', 'value': str(extra)},
    ]
    top_customers = Order.objects.filter(status='ACTIVE').values(
        'customer_id', 'customer__name', 'customer__customer_code',
    ).annotate(
        order_count=Count('id'),
        breakfast=Sum('breakfast_amount'),
        lunch=Sum('lunch_amount'),
        extra=Sum('extra_amount'),
        order_value=Sum(F('breakfast_amount') + F('lunch_amount') + F('extra_amount')),
    ).order_by('-order_value')[:10]
    top_customers = [{
        'customer_id': str(row['customer_id']),
        'customer': row['customer__name'],
        'customer_code': row['customer__customer_code'],
        'order_value': str(_amount(row['order_value'])),
        'orders': row['order_count'],
    } for row in top_customers]
    billed_orders = active_orders.filter(billing_status='BILLED').aggregate(
        count=Count('id'), breakfast=Sum('breakfast_amount'), lunch=Sum('lunch_amount'), extra=Sum('extra_amount'),
    )
    billed_amount = _amount(billed_orders['breakfast']) + _amount(billed_orders['lunch']) + _amount(billed_orders['extra'])
    billed_unbilled = [
        {'status': 'Billed', 'orders': billed_orders['count'], 'amount': str(billed_amount)},
        {'status': 'Unbilled', 'orders': unbilled['count'], 'amount': str(unbilled_amount)},
    ]

    customer_dues = {}
    for bill, due in _bill_balances(today):
        if due:
            row = customer_dues.setdefault(bill.customer_id, {
                'customer_id': str(bill.customer_id),
                'customer': bill.customer.name,
                'customer_code': bill.customer.customer_code,
                'amount': Decimal('0.00'),
            })
            row['amount'] += due
    for order in _workbook_unpaid_orders(today):
        row = customer_dues.setdefault(order.customer_id, {
            'customer_id': str(order.customer_id),
            'customer': order.customer.name,
            'customer_code': order.customer.customer_code,
            'amount': Decimal('0.00'),
        })
        row['amount'] += order.total
    pending_customers = sorted(customer_dues.values(), key=lambda row: row['amount'], reverse=True)[:10]
    pending_amount = sum((row['amount'] for row in customer_dues.values()), Decimal('0.00'))

    mismatch_queryset = DailyReconciliation.objects.filter(status='PENDING').exclude(difference=0)
    mismatches = {
        'count': mismatch_queryset.count(),
        'items': list(mismatch_queryset.order_by('-reconciliation_date').values(
            'reconciliation_date', 'difference', 'physical_register_count', 'application_order_count',
        )[:10]),
    }
    unresolved_adjustments = AccountAdjustment.objects.exclude(
        status__in=('ACTIVE', 'CANCELLED', 'RESOLVED', 'POSTED'),
    ).count()
    unallocated_payments_count = sum(
        1 for payment in Payment.objects.filter(status='ACTIVE').prefetch_related('allocations')
        if any(allocation.allocation_type == 'UNALLOCATED' for allocation in payment.allocations.all())
        or payment.unallocated_amount > 0
    )

    activity = []
    for order in Order.objects.select_related('customer').order_by('-created_at')[:10]:
        activity.append({
            'timestamp': order.created_at,
            'type': 'Order added',
            'description': f'{order.customer.name} · {order.order_number}',
            'amount': str(order.total),
        })
    for bill in Bill.objects.filter(status='FINALIZED').select_related('customer').order_by('-created_at')[:10]:
        activity.append({
            'timestamp': bill.created_at,
            'type': 'Bill generated',
            'description': f'{bill.customer.name} · {bill.bill_number}',
            'amount': str(bill.grand_total),
        })
    for payment in Payment.objects.filter(status='ACTIVE').select_related('customer').order_by('-created_at')[:10]:
        activity.append({
            'timestamp': payment.created_at,
            'type': 'Payment received',
            'description': f'{payment.customer.name} · {payment.payment_number}',
            'amount': str(payment.amount),
        })
    for allocation in PaymentAllocation.objects.select_related(
        'payment', 'payment__customer',
    ).order_by('-created_at')[:10]:
        activity.append({
            'timestamp': allocation.created_at,
            'type': 'Payment allocated',
            'description': f'{allocation.payment.customer.name} · {allocation.allocation_type}',
            'amount': str(allocation.amount),
        })
    for customer in Customer.objects.order_by('-updated_at')[:10]:
        activity.append({
            'timestamp': customer.updated_at,
            'type': 'Customer updated' if customer.updated_at > customer.created_at else 'Customer added',
            'description': f'{customer.name} · {customer.customer_code}',
            'amount': None,
        })
    recent_activity = [{
        **row,
        'timestamp': row['timestamp'].isoformat(),
    } for row in sorted(activity, key=lambda row: row['timestamp'], reverse=True)[:20]]

    return {
        'total_orders': order_summary['count'],
        'total_customers': Customer.objects.filter(is_active=True).count(),
        'total_sales': str(breakfast + lunch + extra),
        'breakfast_revenue': str(breakfast),
        'lunch_revenue': str(lunch),
        'extra_revenue': str(extra),
        'total_bills_generated': billed_orders['count'],
        'total_billed_amount': str(billed_amount),
        'total_payments_received': str(payments_received),
        'total_excel_paid_amount': str(excel_paid_amount),
        'excel_paid_entries': excel_paid['count'],
        'total_outstanding_amount': str(outstanding),
        'unbilled_orders': unbilled['count'],
        'unbilled_amount': str(unbilled_amount),
        'advance_payments': str(advance),
        'unallocated_payments': str(unallocated_amount),
        'charts': {
            'daily_sales_trend': daily,
            'monthly_revenue_trend': monthly,
            'category_revenue': category_totals,
            'payments_vs_outstanding': payments_vs_outstanding,
            'top_customers': top_customers,
            'billed_vs_unbilled_orders': billed_unbilled,
        },
        'alerts': {
            'customers_with_dues': {
                'count': len(customer_dues),
                'amount': str(pending_amount),
                'items': [{**row, 'amount': str(row['amount'])} for row in pending_customers],
            },
            'unpaid_bills': {
                'count': len(unpaid_bill_rows),
                'amount': str(outstanding),
                'items': unpaid_bill_rows[:25],
            },
            'orders_not_billed': {'count': unbilled['count'], 'amount': str(unbilled_amount)},
            'daily_order_mismatches': mismatches,
            'unallocated_payments': {'count': unallocated_payments_count, 'amount': str(unallocated_amount)},
            'bills_pending_generation': {'count': unbilled['count'], 'amount': str(unbilled_amount)},
            'unresolved_adjustments': {'count': unresolved_adjustments},
        },
        'recent_activity': recent_activity,
    }


def _report_table(title, columns, rows):
    return {
        'title': title,
        'columns': [{'key': key, 'label': label} for key, label in columns],
        'rows': rows,
    }


def _order_total(row):
    return _amount(row.get('breakfast_amount')) + _amount(row.get('lunch_amount')) + _amount(row.get('extra_amount'))


def _outstanding_rows(as_of, customer_id=None):
    totals = {}
    for bill, due in _bill_balances(as_of, customer_id):
        if due <= 0:
            continue
        row = totals.setdefault(bill.customer_id, {
            'customer_id': str(bill.customer_id),
            'customer': bill.customer.name,
            'customer_code': bill.customer.customer_code,
            'phone_number': bill.customer.phone_number,
            'area': bill.customer.area,
            'address': bill.customer.address,
            'previous_outstanding': Decimal('0.00'),
            'current_bills': Decimal('0.00'),
            'outstanding': Decimal('0.00'),
            'age_0_30': Decimal('0.00'),
            'age_31_60': Decimal('0.00'),
            'age_61_89': Decimal('0.00'),
            'age_90_plus': Decimal('0.00'),
        })
        row['outstanding'] += due
        age = (as_of - bill.bill_date).days
        if age <= 30:
            row['age_0_30'] += due
        elif age <= 60:
            row['age_31_60'] += due
        elif age <= 89:
            row['age_61_89'] += due
        else:
            row['age_90_plus'] += due
    for order in _workbook_unpaid_orders(as_of,customer_id):
        row = totals.setdefault(order.customer_id, {
            'customer_id': str(order.customer_id),
            'customer': order.customer.name,
            'customer_code': order.customer.customer_code,
            'phone_number': order.customer.phone_number,
            'area': order.customer.area,
            'address': order.customer.address,
            'previous_outstanding': Decimal('0.00'),
            'current_bills': Decimal('0.00'),
            'outstanding': Decimal('0.00'),
            'age_0_30': Decimal('0.00'),
            'age_31_60': Decimal('0.00'),
            'age_61_89': Decimal('0.00'),
            'age_90_plus': Decimal('0.00'),
        })
        row['outstanding'] += order.total
        age = (as_of - order.order_date).days
        if age <= 30:
            row['age_0_30'] += order.total
        elif age <= 60:
            row['age_31_60'] += order.total
        elif age <= 89:
            row['age_61_89'] += order.total
        else:
            row['age_90_plus'] += order.total
    return totals


def build_report_data(report_type, params):
    start, end, customer_id = _filters(params)
    payment_status = params.get('payment_status', 'ALL').upper()
    if report_type in ('billing', 'bill_timeline') and payment_status not in (
        'ALL', 'PAID', 'PARTIAL', 'UNPAID', 'UNBILLED',
    ):
        raise ValidationError({'payment_status': 'Choose all, paid, partial, unpaid, or unbilled.'})
    orders = _order_queryset(start, end, customer_id)
    payments = _payment_queryset(start, end, customer_id)
    bills = _bill_queryset(start, end, customer_id)
    today = timezone.localdate()
    report_end = end or today
    title = ''
    summary = {}
    tables = []

    if report_type == 'daily':
        title = 'Daily Business Report'
        grouped = orders.values('order_date').annotate(
            orders=Count('id'),
            customers=Count('customer_id', distinct=True),
            breakfast=Sum('breakfast_amount'),
            lunch=Sum('lunch_amount'),
            extra=Sum('extra_amount'),
            billed_orders=Count('id', filter=Q(billing_status='BILLED')),
            unbilled_orders=Count('id', filter=Q(billing_status='NOT_BILLED')),
        ).order_by('order_date')
        rows = []
        for item in grouped:
            breakfast = _amount(item['breakfast'])
            lunch = _amount(item['lunch'])
            extra = _amount(item['extra'])
            rows.append({
                'date': item['order_date'],
                'orders': item['orders'],
                'customers': item['customers'],
                'breakfast': breakfast,
                'lunch': lunch,
                'extra': extra,
                'sales': breakfast + lunch + extra,
                'billed_orders': item['billed_orders'],
                'unbilled_orders': item['unbilled_orders'],
            })
        summary = orders.aggregate(
            orders=Count('id'),
            customers=Count('customer_id', distinct=True),
            breakfast=Sum('breakfast_amount'),
            lunch=Sum('lunch_amount'),
            extra=Sum('extra_amount'),
        )
        summary.update({'sales': _amount(summary['breakfast']) + _amount(summary['lunch']) + _amount(summary['extra'])})
        tables = [_report_table(title, [
            ('date', 'Date'), ('orders', 'Orders'), ('customers', 'Customers'),
            ('breakfast', 'Breakfast'), ('lunch', 'Lunch'), ('extra', 'Extra'),
            ('sales', 'Total sales'), ('billed_orders', 'Billed orders'), ('unbilled_orders', 'Unbilled orders'),
        ], rows)]

    elif report_type == 'monthly':
        title = 'Monthly Sales Report'
        grouped = orders.values('order_date__year', 'order_date__month').annotate(
            orders=Count('id'),
            breakfast=Sum('breakfast_amount'),
            lunch=Sum('lunch_amount'),
            extra=Sum('extra_amount'),
        ).order_by('order_date__year', 'order_date__month')
        rows = []
        for item in grouped:
            category_total = _amount(item['breakfast']) + _amount(item['lunch']) + _amount(item['extra'])
            rows.append({
                'month': date(item['order_date__year'], item['order_date__month'], 1),
                'orders': item['orders'],
                'breakfast': _amount(item['breakfast']),
                'lunch': _amount(item['lunch']),
                'extra': _amount(item['extra']),
                'sales': category_total,
                'average_order_value': category_total / item['orders'] if item['orders'] else Decimal('0.00'),
            })
        customer_groups = orders.values('customer__name', 'customer__customer_code').annotate(
            orders=Count('id'),
            breakfast=Sum('breakfast_amount'),
            lunch=Sum('lunch_amount'),
            extra=Sum('extra_amount'),
        ).order_by('customer__name')
        customer_rows = []
        for item in customer_groups:
            total = _amount(item['breakfast']) + _amount(item['lunch']) + _amount(item['extra'])
            customer_rows.append({
                'customer': item['customer__name'],
                'customer_code': item['customer__customer_code'],
                'orders': item['orders'],
                'sales': total,
            })
        comparison = {}
        if start:
            duration = (end - start).days + 1 if end else calendar.monthrange(start.year, start.month)[1]
            previous_end = start - timedelta(days=1)
            previous_start = previous_end - timedelta(days=duration - 1)
            previous = _order_queryset(previous_start, previous_end, customer_id).aggregate(
                breakfast=Sum('breakfast_amount'), lunch=Sum('lunch_amount'), extra=Sum('extra_amount'),
            )
            previous_total = _amount(previous['breakfast']) + _amount(previous['lunch']) + _amount(previous['extra'])
            selected = orders.aggregate(
                breakfast=Sum('breakfast_amount'), lunch=Sum('lunch_amount'), extra=Sum('extra_amount'),
            )
            selected_total = _amount(selected['breakfast']) + _amount(selected['lunch']) + _amount(selected['extra'])
            comparison = {'current_sales': selected_total, 'previous_period_sales': previous_total}
        summary = {
            'sales': sum((row['sales'] for row in rows), Decimal('0.00')),
            'orders': sum(row['orders'] for row in rows),
            **comparison,
        }
        tables = [
            _report_table('Monthly totals', [
                ('month', 'Month'), ('orders', 'Orders'), ('breakfast', 'Breakfast'),
                ('lunch', 'Lunch'), ('extra', 'Extra'), ('sales', 'Sales'), ('average_order_value', 'Average order'),
            ], rows),
            _report_table('Customer-wise sales', [
                ('customer', 'Customer'), ('customer_code', 'Customer ID'), ('orders', 'Orders'), ('sales', 'Sales'),
            ], customer_rows),
        ]

    elif report_type == 'customers':
        title = 'Customer-wise Report'
        customers = Customer.objects.filter(is_active=True)
        if customer_id:
            customers = customers.filter(pk=customer_id)
        rows = []
        for customer in customers.order_by('name'):
            customer_orders = _order_queryset(start, end, str(customer.id)).aggregate(
                count=Count('id'), breakfast=Sum('breakfast_amount'), lunch=Sum('lunch_amount'), extra=Sum('extra_amount'),
            )
            customer_bills = _bill_queryset(start, end, str(customer.id)).aggregate(
                count=Count('id'), total=Sum('grand_total'),
            )
            rows.append({
                'customer': customer.name,
                'customer_code': customer.customer_code,
                'orders': customer_orders['count'],
                'order_value': _amount(customer_orders['breakfast']) + _amount(customer_orders['lunch']) + _amount(customer_orders['extra']),
                'bills': customer_bills['count'],
                'billed_amount': _amount(customer_bills['total']),
            })
        summary = {'customers': len(rows), 'orders': sum(row['orders'] for row in rows)}
        tables = [_report_table(title, [
            ('customer', 'Customer'), ('customer_code', 'Customer ID'), ('orders', 'Orders'),
            ('order_value', 'Order value'), ('bills', 'Bills'), ('billed_amount', 'Billed amount'),
        ], rows)]

    elif report_type == 'customer_orders':
        title = 'Customer Order Report'
        if not customer_id:
            raise ValidationError({'customer': 'Select a customer.'})
        billing_status = params.get('billing_status', 'ALL').upper()
        source_payment_status = params.get('source_payment_status', 'ALL').upper()
        if billing_status not in ('ALL', 'BILLED', 'NOT_BILLED'):
            raise ValidationError({'billing_status': 'Choose all, billed, or unbilled.'})
        if source_payment_status not in ('ALL', 'PAID', 'UNPAID', 'UNKNOWN'):
            raise ValidationError({'source_payment_status': 'Choose all, paid, unpaid, or unknown.'})
        customer_orders = _order_queryset(start, end, customer_id)
        if billing_status != 'ALL':
            customer_orders = customer_orders.filter(billing_status=billing_status)
        if source_payment_status != 'ALL':
            customer_orders = customer_orders.filter(source_payment_status=source_payment_status)
        customer_orders = customer_orders.select_related('customer').order_by('order_date', 'created_at')
        rows = [{
            'order_number': order.order_number,
            'customer': order.customer.display_name or order.customer.name,
            'customer_code': order.customer.customer_code,
            'order_date': order.order_date,
            'breakfast_amount': order.breakfast_amount,
            'lunch_amount': order.lunch_amount,
            'extra_amount': order.extra_amount,
            'total_amount': order.total,
            'remarks': order.remarks,
            'billing_status': order.billing_status,
            'source_payment_status': order.source_payment_status,
            'entry_source': order.entry_source,
        } for order in customer_orders]
        summary = {
            'customer': rows[0]['customer'] if rows else Customer.objects.get(pk=customer_id).display_name,
            'orders': len(rows),
            'total_amount': sum((row['total_amount'] for row in rows), Decimal('0.00')),
            'billed_orders': sum(1 for row in rows if row['billing_status'] == 'BILLED'),
            'unbilled_orders': sum(1 for row in rows if row['billing_status'] == 'NOT_BILLED'),
            'paid_orders': sum(1 for row in rows if row['source_payment_status'] == 'PAID'),
            'unpaid_orders': sum(1 for row in rows if row['source_payment_status'] == 'UNPAID'),
        }
        tables = [_report_table(title, [
            ('order_number', 'Order number'), ('customer', 'Customer'), ('customer_code', 'Customer ID'),
            ('order_date', 'Date'), ('breakfast_amount', 'Breakfast'), ('lunch_amount', 'Lunch'),
            ('extra_amount', 'Extra'), ('total_amount', 'Total'), ('remarks', 'Remarks'),
            ('billing_status', 'Billing status'), ('source_payment_status', 'Payment status'),
            ('entry_source', 'Source'),
        ], rows)]

    elif report_type == 'customer_summary':
        title = 'Customer Summary Report'
        billing_status = params.get('billing_status', 'ALL').upper()
        source_payment_status = params.get('source_payment_status', 'ALL').upper()
        if billing_status not in ('ALL', 'BILLED', 'NOT_BILLED'):
            raise ValidationError({'billing_status': 'Choose all, billed, or unbilled.'})
        if source_payment_status not in ('ALL', 'PAID', 'UNPAID', 'UNKNOWN'):
            raise ValidationError({'source_payment_status': 'Choose all, paid, unpaid, or unknown.'})
        summary_orders = _order_queryset(start, end)
        if billing_status != 'ALL':
            summary_orders = summary_orders.filter(billing_status=billing_status)
        if source_payment_status != 'ALL':
            summary_orders = summary_orders.filter(source_payment_status=source_payment_status)
        amount = F('breakfast_amount') + F('lunch_amount') + F('extra_amount')
        grouped = summary_orders.values(
            'customer_id', 'customer__name', 'customer__display_name',
            'customer__customer_code', 'customer__phone_number',
            'customer__area', 'customer__address',
        ).annotate(
            orders=Count('id'),
            billed_orders=Count('id', filter=Q(billing_status='BILLED')),
            unbilled_orders=Count('id', filter=Q(billing_status='NOT_BILLED')),
            paid_orders=Count('id', filter=Q(source_payment_status='PAID')),
            unpaid_orders=Count('id', filter=Q(source_payment_status='UNPAID')),
            unknown_orders=Count('id', filter=Q(source_payment_status='UNKNOWN')),
            total_amount=Sum(amount),
            billed_amount=Sum(amount, filter=Q(billing_status='BILLED')),
            unbilled_amount=Sum(amount, filter=Q(billing_status='NOT_BILLED')),
            paid_amount=Sum(amount, filter=Q(source_payment_status='PAID')),
            unpaid_amount=Sum(amount, filter=Q(source_payment_status='UNPAID')),
            unknown_amount=Sum(amount, filter=Q(source_payment_status='UNKNOWN')),
        ).order_by('customer__name', 'customer__customer_code')
        rows = [{
            'customer_id': str(row['customer_id']),
            'customer': row['customer__display_name'] or row['customer__name'],
            'customer_name': row['customer__name'],
            'customer_code': row['customer__customer_code'],
            'phone_number': row['customer__phone_number'],
            'area': row['customer__area'],
            'address': row['customer__address'],
            'orders': row['orders'],
            'billed_orders': row['billed_orders'],
            'unbilled_orders': row['unbilled_orders'],
            'paid_orders': row['paid_orders'],
            'unpaid_orders': row['unpaid_orders'],
            'unknown_orders': row['unknown_orders'],
            'total_amount': _amount(row['total_amount']),
            'billed_amount': _amount(row['billed_amount']),
            'unbilled_amount': _amount(row['unbilled_amount']),
            'paid_amount': _amount(row['paid_amount']),
            'unpaid_amount': _amount(row['unpaid_amount']),
            'unknown_amount': _amount(row['unknown_amount']),
        } for row in grouped]
        summary = {
            'customers': len(rows),
            'orders': sum(row['orders'] for row in rows),
            'total_amount': sum((row['total_amount'] for row in rows), Decimal('0.00')),
            'paid_amount': sum((row['paid_amount'] for row in rows), Decimal('0.00')),
            'unpaid_amount': sum((row['unpaid_amount'] for row in rows), Decimal('0.00')),
        }
        tables = [_report_table(title, [
            ('customer', 'Customer'), ('customer_code', 'Customer ID'), ('phone_number', 'Phone'),
            ('area', 'Area'), ('address', 'Address'), ('orders', 'Orders'),
            ('billed_orders', 'Billed orders'), ('unbilled_orders', 'Unbilled orders'),
            ('paid_orders', 'Paid orders'), ('unpaid_orders', 'Unpaid orders'),
            ('unknown_orders', 'Unknown orders'), ('total_amount', 'Total amount'),
            ('billed_amount', 'Billed amount'), ('unbilled_amount', 'Unbilled amount'),
            ('paid_amount', 'Paid amount'), ('unpaid_amount', 'Unpaid amount'),
            ('unknown_amount', 'Unknown amount'),
        ], rows)]

    elif report_type in ('billing', 'bill_timeline'):
        title = 'Billing Report' if report_type == 'billing' else 'Bill Payment Timeline'
        timeline = _bill_timeline(
            bills.filter(bill_date__lte=report_end).order_by('bill_date', 'bill_number'),
            report_end,
        )
        bill_rows = [
            row for row in timeline
            if (not start or row['bill_date'] >= start)
            and (payment_status == 'ALL' or row['payment_status'] == payment_status)
        ]
        rows = [{
            **row,
            'record_type': 'Invoice',
            'order_reference': '',
        } for row in bill_rows]
        pending = _order_queryset(start, end, customer_id).filter(
            billing_status='NOT_BILLED',
        ).select_related('customer')
        if report_type == 'billing' and payment_status in ('ALL', 'UNBILLED'):
            rows.extend({
                'bill_date': order.order_date,
                'bill': '',
                'bill_id': '',
                'customer': order.customer.name,
                'customer_code': order.customer.customer_code,
                'bill_amount': order.total,
                'paid_amount': Decimal('0.00'),
                'balance_due': order.total,
                'last_payment_date': None,
                'days_outstanding': None,
                'payment_status': 'UNBILLED',
                'record_type': 'Unbilled order',
                'order_reference': order.order_number,
            } for order in pending)
        rows.sort(key=lambda row: (row['bill_date'], row['bill'] or row['order_reference']))
        summary = {
            'bills_generated': len(bill_rows),
            'billed_amount': sum((row['bill_amount'] for row in bill_rows), Decimal('0.00')),
            'payments_applied': sum((row['paid_amount'] for row in bill_rows), Decimal('0.00')),
            'outstanding': sum((row['balance_due'] for row in bill_rows), Decimal('0.00')),
            'unpaid_bills': sum(1 for row in bill_rows if row['payment_status'] in ('UNPAID', 'PARTIAL')),
            'pending_orders': pending.count() if report_type == 'billing' else 0,
            'unbilled_amount': sum((order.total for order in pending), Decimal('0.00')) if report_type == 'billing' else Decimal('0.00'),
        }
        tables = [_report_table(title, [
            ('bill_date', 'Bill / Order date'), ('record_type', 'Record'), ('bill', 'Bill number'),
            ('order_reference', 'Order number'), ('customer', 'Customer'),
            ('bill_amount', 'Billed amount'), ('paid_amount', 'Paid amount'),
            ('balance_due', 'Balance due'), ('last_payment_date', 'Last payment date'),
            ('days_outstanding', 'Days outstanding'), ('payment_status', 'Payment status'),
        ], rows)]

    elif report_type == 'payments':
        title = 'Payment Collection Report'
        rows = []
        for payment in payments.select_related('customer').prefetch_related('allocations').order_by('payment_date'):
            allocations = [
                item for item in payment.allocations.all()
                if not end or item.created_at.date() <= end
            ]
            allocated = sum((item.amount for item in allocations if item.allocation_type != 'UNALLOCATED'), Decimal('0.00'))
            explicit_unallocated = sum((item.amount for item in allocations if item.allocation_type == 'UNALLOCATED'), Decimal('0.00'))
            remaining = max(Decimal('0.00'), payment.amount - sum((item.amount for item in allocations), Decimal('0.00')))
            rows.append({
                'date': payment.payment_date,
                'payment': payment.payment_number,
                'customer': payment.customer.name,
                'mode': payment.payment_mode,
                'received': payment.amount,
                'allocated': allocated,
                'unallocated': explicit_unallocated + remaining,
            })
        summary = {
            'payments': payments.count(),
            'received': _amount(payments.aggregate(value=Sum('amount'))['value']),
            'allocated': sum((row['allocated'] for row in rows), Decimal('0.00')),
            'unallocated': sum((row['unallocated'] for row in rows), Decimal('0.00')),
        }
        tables = [_report_table(title, [
            ('date', 'Date'), ('payment', 'Payment'), ('customer', 'Customer'), ('mode', 'Mode'),
            ('received', 'Received'), ('allocated', 'Allocated'), ('unallocated', 'Unallocated'),
        ], rows)]

    elif report_type == 'outstanding':
        title = 'Outstanding Report'
        due_totals = _outstanding_rows(report_end, customer_id)
        previous = _outstanding_rows(start - timedelta(days=1), customer_id) if start else {}
        current_bills = _bill_queryset(start, end, customer_id).values('customer_id').annotate(total=Sum('grand_total'))
        bill_totals = {str(item['customer_id']): _amount(item['total']) for item in current_bills}
        workbook_billed = _order_queryset(start, end, customer_id).filter(
            billing_status='BILLED',
        ).exclude(
            bill_items__bill__status='FINALIZED',
        ).values('customer_id').annotate(
            total=Sum(F('breakfast_amount')+F('lunch_amount')+F('extra_amount')),
        )
        for item in workbook_billed:
            key = str(item['customer_id'])
            bill_totals[key] = bill_totals.get(key,Decimal('0.00')) + _amount(item['total'])
        excel_paid = _order_queryset(start, end, customer_id).filter(
            source_payment_status='PAID',
        ).values('customer_id').annotate(
            total=Sum(F('breakfast_amount')+F('lunch_amount')+F('extra_amount')),
        )
        excel_paid_totals = {str(item['customer_id']):_amount(item['total']) for item in excel_paid}
        rows = []
        for customer_key, due in due_totals.items():
            customer_advance, customer_unallocated = _advance_and_unallocated(
                report_end,
                str(customer_key),
            )
            rows.append({
                'customer_id': str(customer_key),
                'customer': due['customer'],
                'customer_code': due['customer_code'],
                'phone_number': due['phone_number'],
                'area': due['area'],
                'address': due['address'],
                'previous_outstanding': previous.get(customer_key, {}).get('outstanding', Decimal('0.00')),
                'current_bills': bill_totals.get(str(customer_key), Decimal('0.00')),
                'excel_paid_amount': excel_paid_totals.get(str(customer_key), Decimal('0.00')),
                'outstanding': due['outstanding'],
                'advance': customer_advance,
                'unallocated': customer_unallocated,
                'age_0_30': due['age_0_30'],
                'age_31_60': due['age_31_60'],
                'age_61_89': due['age_61_89'],
                'age_90_plus': due['age_90_plus'],
            })
        rows.sort(key=lambda row: row['outstanding'], reverse=True)
        summary = {
            'outstanding': sum((row['outstanding'] for row in rows), Decimal('0.00')),
            'advance': sum((row['advance'] for row in rows), Decimal('0.00')),
            'unallocated': sum((row['unallocated'] for row in rows), Decimal('0.00')),
        }
        unpaid_bills = [
            row for row in _bill_timeline(
                bills.filter(bill_date__lte=report_end),
                report_end,
            )
            if row['balance_due'] > 0
        ]
        unpaid_bills.extend({
            'bill_id': '',
            'order_id': str(order.id),
            'record_type': 'Workbook billed order',
            'bill': '',
            'order_reference': order.order_number,
            'bill_date': order.order_date,
            'customer': order.customer.name,
            'customer_code': order.customer.customer_code,
            'phone_number': order.customer.phone_number,
            'area': order.customer.area,
            'address': order.customer.address,
            'bill_amount': order.total,
            'paid_amount': Decimal('0.00'),
            'balance_due': order.total,
            'last_payment_date': None,
            'days_outstanding': max(0,(report_end-order.order_date).days),
            'payment_status': 'UNPAID (EXCEL)',
        } for order in _workbook_unpaid_orders(report_end,customer_id) if (
            (not start or order.order_date>=start)
            and (not end or order.order_date<=end)
        ))
        summary['unpaid_bills'] = len(unpaid_bills)
        summary['period_unpaid_amount'] = sum(
            (row['balance_due'] for row in unpaid_bills if not start or row['bill_date'] >= start),
            Decimal('0.00'),
        )
        tables = [
            _report_table(title, [
            ('customer', 'Customer'), ('customer_code', 'Customer ID'), ('previous_outstanding', 'Previous outstanding'),
            ('current_bills', 'Current bills'), ('excel_paid_amount', 'Paid (Excel)'),
            ('outstanding', 'Outstanding'), ('advance', 'Advance'), ('unallocated', 'Unallocated'),
            ('age_0_30', '0–30 days'), ('age_31_60', '31–60 days'),
            ('age_61_89', '61–89 days'), ('age_90_plus', '90+ days'),
            ], rows),
            _report_table('Unpaid bill details', [
                ('bill_date', 'Bill / order date'), ('record_type', 'Record'), ('bill', 'Bill number'),
                ('order_reference', 'Excel order'), ('customer', 'Customer'),
                ('customer_code', 'Customer ID'), ('bill_amount', 'Bill amount'),
                ('paid_amount', 'Paid amount'), ('balance_due', 'Unpaid amount'),
                ('last_payment_date', 'Last payment date'), ('days_outstanding', 'Days outstanding'),
                ('payment_status', 'Status'),
            ], [
                row for row in unpaid_bills
                if (not start or row['bill_date'] >= start)
                and (not end or row['bill_date'] <= end)
            ]),
        ]

    elif report_type == 'statement':
        title = 'Customer Account Statement'
        if not customer_id:
            raise ValidationError({'customer': 'Select a customer for the account statement.'})
        customer = Customer.objects.get(pk=customer_id)
        transactions = []
        for bill in _bill_queryset(customer_id=customer_id).filter(bill_date__lte=report_end):
            transactions.append({
                'date': bill.bill_date,
                'type': 'Bill generated',
                'reference': bill.bill_number,
                'description': 'Finalized bill',
                'order_value': Decimal('0.00'),
                'debit': bill.grand_total,
                'credit': Decimal('0.00'),
            })
        payment_allocations = PaymentAllocation.objects.filter(
            payment__customer=customer,
            payment__status='ACTIVE',
            created_at__date__lte=report_end,
        ).select_related('payment')
        for allocation in payment_allocations:
            if allocation.allocation_type == 'BILL_PAYMENT':
                kind = 'Bill payment'
                credit = allocation.amount
            elif allocation.allocation_type == 'ADVANCE_CREDIT':
                kind = 'Advance credit'
                credit = allocation.amount
            else:
                kind = 'Unallocated payment'
                credit = Decimal('0.00')
            transactions.append({
                'date': allocation.created_at.date(),
                'type': kind,
                'reference': allocation.payment.payment_number,
                'description': allocation.remarks,
                'order_value': Decimal('0.00'),
                'debit': Decimal('0.00'),
                'credit': credit,
            })
        from .models import AccountAdjustment
        for adjustment in AccountAdjustment.objects.filter(
            customer=customer, status='ACTIVE', created_at__date__lte=report_end,
        ):
            is_credit = adjustment.adjustment_type == 'CREDIT'
            transactions.append({
                'date': adjustment.created_at.date(),
                'type': 'Credit adjustment' if is_credit else 'Debit adjustment',
                'reference': adjustment.adjustment_number,
                'description': adjustment.reason,
                'order_value': Decimal('0.00'),
                'debit': Decimal('0.00') if is_credit else adjustment.amount,
                'credit': adjustment.amount if is_credit else Decimal('0.00'),
            })
        for order in _order_queryset(end=report_end, customer_id=customer_id):
            transactions.append({
                'date': order.order_date,
                'type': 'Order (memo)',
                'reference': order.order_number,
                'description': order.remarks,
                'order_value': order.total,
                'debit': Decimal('0.00'),
                'credit': Decimal('0.00'),
            })
        transactions.sort(key=lambda row: (row['date'], row['type'], row['reference']))
        opening = Decimal('0.00')
        visible = []
        balance = opening
        for row in transactions:
            if start and row['date'] < start:
                balance += row['debit'] - row['credit']
                opening = balance
                continue
            if end and row['date'] > end:
                continue
            balance += row['debit'] - row['credit']
            visible.append({**row, 'balance': balance})
        summary = {
            'customer': customer.name,
            'opening_balance': opening,
            'closing_balance': balance,
            'note': 'Orders are shown as memo entries; only finalized bills affect balance. Unallocated receipts are listed but not applied.',
        }
        tables = [_report_table(title, [
            ('date', 'Date'), ('type', 'Transaction'), ('reference', 'Reference'),
            ('description', 'Description'), ('order_value', 'Order value'),
            ('debit', 'Debit'), ('credit', 'Credit'), ('balance', 'Running balance'),
        ], visible)]

    elif report_type == 'closing':
        title = 'Month Closing Report'
        if not start:
            start = report_end.replace(day=1)
        period_orders = _order_queryset(start, report_end, customer_id)
        period_sales = period_orders.aggregate(
            count=Count('id'),
            breakfast=Sum('breakfast_amount'),
            lunch=Sum('lunch_amount'),
            extra=Sum('extra_amount'),
        )
        period_bills = _bill_queryset(start, report_end, customer_id).aggregate(count=Count('id'), total=Sum('grand_total'))
        unbilled = period_orders.filter(billing_status='NOT_BILLED').aggregate(
            breakfast=Sum('breakfast_amount'), lunch=Sum('lunch_amount'), extra=Sum('extra_amount'),
        )
        period_payments = _payment_queryset(start, report_end, customer_id).aggregate(total=Sum('amount'))
        outstanding = _outstanding_rows(report_end, customer_id)
        advance, unallocated = _advance_and_unallocated(report_end, customer_id)
        mismatches = DailyReconciliation.objects.filter(
            reconciliation_date__gte=start,
            reconciliation_date__lte=report_end,
        ).exclude(difference=0).count()
        sales_total = _amount(period_sales['breakfast']) + _amount(period_sales['lunch']) + _amount(period_sales['extra'])
        unbilled_total = _amount(unbilled['breakfast']) + _amount(unbilled['lunch']) + _amount(unbilled['extra'])
        summary = {
            'period': f'{start} to {report_end}',
            'orders': period_sales['count'],
            'sales': sales_total,
            'bills_generated': period_bills['count'],
            'billed_amount': _amount(period_bills['total']),
            'unbilled_amount': unbilled_total,
            'payments_received': _amount(period_payments['total']),
            'outstanding': sum((row['outstanding'] for row in outstanding.values()), Decimal('0.00')),
            'advance': advance,
            'unallocated': unallocated,
            'reconciliation_mismatches': mismatches,
        }
        rows = [{'metric': key.replace('_', ' ').title(), 'value': value} for key, value in summary.items()]
        tables = [_report_table(title, [('metric', 'Metric'), ('value', 'Value')], rows)]

    else:
        raise ValidationError({'report_type': 'Select a supported report.'})

    return {
        'report_type': report_type,
        'title': title,
        'filters': {'from_date': start, 'to_date': end, 'customer': customer_id},
        'summary': summary,
        'tables': tables,
    }


def _report_period_text(report):
    filters = report.get('filters', {})
    start = filters.get('from_date')
    end = filters.get('to_date') or timezone.localdate()

    def format_date(value):
        if isinstance(value, date):
            return value.strftime('%d %B %Y')
        try:
            return date.fromisoformat(str(value)[:10]).strftime('%d %B %Y')
        except (TypeError, ValueError):
            return str(value)

    if start and end:
        start_text = format_date(start)
        end_text = format_date(end)
        return start_text if start_text == end_text else f'{start_text} to {end_text}'
    return f'Through {format_date(end)}'


def _report_metric_cards(report):
    report_type = report.get('report_type')
    summary = report.get('summary', {})
    tables = report.get('tables', [])

    def table_total(key):
        return sum(
            (Decimal(str(row.get(key) or 0)) for table in tables for row in table['rows']),
            Decimal('0.00'),
        )

    if report_type == 'daily':
        orders = summary.get('orders', 0)
        sales = summary.get('sales', 0)
        billed = sum((row.get('billed_orders', 0) for table in tables for row in table['rows']), 0)
        unbilled = sum((row.get('unbilled_orders', 0) for table in tables for row in table['rows']), 0)
        return [
            ('Total Orders', orders, 'count'),
            ('Total Customers', summary.get('customers', 0), 'count'),
            ('Total Sales', sales, 'money'),
            ('Average Order Value', Decimal(str(sales or 0)) / orders if orders else Decimal('0.00'), 'money'),
            ('Billed Orders', billed, 'count'),
            ('Unbilled Orders', unbilled, 'count'),
        ]
    if report_type == 'monthly':
        orders = summary.get('orders', 0)
        cards = [
            ('Total Orders', orders, 'count'),
            ('Total Sales', summary.get('sales', 0), 'money'),
            ('Average Order Value', Decimal(str(summary.get('sales') or 0)) / orders if orders else Decimal('0.00'), 'money'),
        ]
        if 'current_sales' in summary:
            cards.extend([
                ('Current Period Sales', summary['current_sales'], 'money'),
                ('Previous Period Sales', summary['previous_period_sales'], 'money'),
            ])
        return cards
    if report_type == 'customers':
        return [
            ('Customers', summary.get('customers', 0), 'count'),
            ('Orders', summary.get('orders', 0), 'count'),
            ('Order Value', table_total('order_value'), 'money'),
            ('Billed Amount', table_total('billed_amount'), 'money'),
        ]
    if report_type == 'customer_orders':
        return [
            ('Customer', summary.get('customer', '—'), 'text'),
            ('Orders', summary.get('orders', 0), 'count'),
            ('Total Amount', summary.get('total_amount', 0), 'money'),
            ('Billed Orders', summary.get('billed_orders', 0), 'count'),
            ('Unbilled Orders', summary.get('unbilled_orders', 0), 'count'),
            ('Paid Orders', summary.get('paid_orders', 0), 'count'),
            ('Unpaid Orders', summary.get('unpaid_orders', 0), 'count'),
        ]
    if report_type == 'customer_summary':
        return [
            ('Customers', summary.get('customers', 0), 'count'),
            ('Orders', summary.get('orders', 0), 'count'),
            ('Total Amount', summary.get('total_amount', 0), 'money'),
            ('Paid Amount', summary.get('paid_amount', 0), 'money'),
            ('Unpaid Amount', summary.get('unpaid_amount', 0), 'money'),
        ]
    if report_type == 'billing':
        return [
            ('Bills Generated', summary.get('bills_generated', 0), 'count'),
            ('Billed Amount', summary.get('billed_amount', 0), 'money'),
            ('Payments Applied', summary.get('payments_applied', 0), 'money'),
            ('Outstanding', summary.get('outstanding', 0), 'money'),
            ('Unpaid Bills', summary.get('unpaid_bills', 0), 'count'),
            ('Unbilled Orders', summary.get('pending_orders', 0), 'count'),
            ('Unbilled Amount', summary.get('unbilled_amount', 0), 'money'),
        ]
    if report_type == 'bill_timeline':
        return [
            ('Bills Generated', summary.get('bills_generated', 0), 'count'),
            ('Billed Amount', summary.get('billed_amount', 0), 'money'),
            ('Payments Applied', summary.get('payments_applied', 0), 'money'),
            ('Outstanding', summary.get('outstanding', 0), 'money'),
            ('Unpaid Bills', summary.get('unpaid_bills', 0), 'count'),
        ]
    if report_type == 'payments':
        return [
            ('Payments Received', summary.get('payments', 0), 'count'),
            ('Total Received', summary.get('received', 0), 'money'),
            ('Allocated', summary.get('allocated', 0), 'money'),
            ('Unallocated', summary.get('unallocated', 0), 'money'),
        ]
    if report_type == 'outstanding':
        return [
            ('Unpaid Bills', summary.get('unpaid_bills', 0), 'count'),
            ('Outstanding', summary.get('outstanding', 0), 'money'),
            ('Advance', summary.get('advance', 0), 'money'),
            ('Unallocated', summary.get('unallocated', 0), 'money'),
        ]
    if report_type == 'statement':
        return [
            ('Customer', summary.get('customer', '—'), 'text'),
            ('Opening Balance', summary.get('opening_balance', 0), 'money'),
            ('Closing Balance', summary.get('closing_balance', 0), 'money'),
        ]
    if report_type == 'closing':
        return [
            ('Orders', summary.get('orders', 0), 'count'),
            ('Total Sales', summary.get('sales', 0), 'money'),
            ('Bills Generated', summary.get('bills_generated', 0), 'count'),
            ('Billed Amount', summary.get('billed_amount', 0), 'money'),
            ('Unbilled Amount', summary.get('unbilled_amount', 0), 'money'),
            ('Payments Received', summary.get('payments_received', 0), 'money'),
            ('Outstanding', summary.get('outstanding', 0), 'money'),
            ('Reconciliation Mismatches', summary.get('reconciliation_mismatches', 0), 'count'),
        ]
    return []


def _report_category_totals(report):
    if not report.get('tables'):
        return None
    first_table = report['tables'][0]
    keys = {column['key'] for column in first_table['columns']}
    if not {'breakfast', 'lunch', 'extra'}.issubset(keys):
        return None
    totals = {}
    for key in ('breakfast', 'lunch', 'extra'):
        totals[key] = sum(
            (Decimal(str(row.get(key) or 0)) for row in first_table['rows']),
            Decimal('0.00'),
        )
    return totals


def export_report(report, file_format):
    safe_title = report['title'].lower().replace(' ', '-')
    if file_format == 'csv':
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow([report['title']])
        writer.writerow(['Report period', _report_period_text(report)])
        writer.writerow([])
        writer.writerow(['Summary'])
        writer.writerow(['Metric', 'Value'])
        for key, value in report.get('summary', {}).items():
            writer.writerow([key.replace('_', ' ').title(), value])
        writer.writerow([])
        for table in report['tables']:
            writer.writerow([table['title']])
            writer.writerow([column['label'] for column in table['columns']])
            for row in table['rows']:
                writer.writerow([row.get(column['key'], '') for column in table['columns']])
            writer.writerow([])
        response = HttpResponse(output.getvalue(), content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="{safe_title}.csv"'
        return response

    if file_format == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        navy_fill = PatternFill('solid', fgColor='B85C38')
        teal_fill = PatternFill('solid', fgColor='D98250')
        header_font = Font(color='FFFFFF', bold=True)
        title_font = Font(color='FFFFFF', bold=True, size=16)
        workbook = Workbook()
        summary_sheet = workbook.active
        summary_sheet.title = 'Summary'
        summary_sheet.append([report['title']])
        summary_sheet.merge_cells('A1:B1')
        summary_sheet['A1'].fill = navy_fill
        summary_sheet['A1'].font = title_font
        summary_sheet['A1'].alignment = Alignment(vertical='center')
        summary_sheet.row_dimensions[1].height = 28
        summary_sheet.append(['Report period', _report_period_text(report)])
        summary_sheet.append(['Metric', 'Value'])
        for cell in summary_sheet[3]:
            cell.fill = teal_fill
            cell.font = header_font
        for key, value in report.get('summary', {}).items():
            if isinstance(value, Decimal):
                cell_value = float(value)
            elif isinstance(value, date):
                cell_value = value.isoformat()
            else:
                cell_value = value
            summary_sheet.append([key.replace('_', ' ').title(), cell_value])
            if isinstance(value, Decimal):
                summary_sheet.cell(summary_sheet.max_row, 2).number_format = '"INR " #,##0.00'
            elif key == 'note':
                summary_sheet.cell(summary_sheet.max_row, 2).alignment = Alignment(wrap_text=True, vertical='top')
        summary_sheet.column_dimensions['A'].width = 32
        summary_sheet.column_dimensions['B'].width = 64

        for index, table in enumerate(report['tables'], start=1):
            sheet = workbook.create_sheet((table['title'][:28] or f'Report {index}'))
            sheet.append([column['label'] for column in table['columns']])
            for row in table['rows']:
                values = []
                decimal_columns = []
                for column in table['columns']:
                    value = row.get(column['key'], '')
                    decimal_columns.append(isinstance(value, Decimal))
                    values.append(float(value) if isinstance(value, Decimal) else value)
                sheet.append(values)
                for column_index, is_decimal in enumerate(decimal_columns, start=1):
                    if is_decimal:
                        sheet.cell(sheet.max_row, column_index).number_format = '"INR " #,##0.00'
            for cell in sheet[1]:
                cell.fill = teal_fill
                cell.font = header_font
                cell.alignment = Alignment(wrap_text=True, vertical='center')
            sheet.freeze_panes = 'A2'
            sheet.auto_filter.ref = sheet.dimensions
            for column_cells in sheet.columns:
                width = min(40, max(12, max(len(str(cell.value or '')) for cell in column_cells) + 2))
                sheet.column_dimensions[column_cells[0].column_letter].width = width
        buffer = BytesIO()
        workbook.save(buffer)
        response = HttpResponse(
            buffer.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition'] = f'attachment; filename="{safe_title}.xlsx"'
        return response

    if file_format == 'pdf':
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_LEFT, TA_RIGHT
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

        terracotta = colors.HexColor('#B85C38')
        burnt_orange = colors.HexColor('#D98250')
        cream = colors.HexColor('#FAF5EF')
        olive = colors.HexColor('#78845A')
        dark_brown = colors.HexColor('#392F2A')
        muted_brown = colors.HexColor('#786B63')
        line = colors.HexColor('#E8DED4')
        white = colors.white
        buffer = BytesIO()
        margin = 15 * mm
        document = SimpleDocTemplate(
            buffer,
            pagesize=landscape(A4),
            leftMargin=margin,
            rightMargin=margin,
            topMargin=13 * mm,
            bottomMargin=17 * mm,
            title=report['title'],
            author='Tiffin Business Management',
        )
        available_width = landscape(A4)[0] - 2 * margin
        styles = {
            'brand': ParagraphStyle(
                'ReportBrand', fontName='Helvetica-Bold', fontSize=7.5,
                leading=10, textColor=white,
            ),
            'title': ParagraphStyle(
                'ReportTitle', fontName='Helvetica-Bold', fontSize=17,
                leading=21, textColor=white,
            ),
            'period_label': ParagraphStyle(
                'ReportPeriodLabel', fontName='Helvetica-Bold', fontSize=7,
                leading=9, textColor=colors.HexColor('#F4D8C9'), alignment=TA_RIGHT,
            ),
            'period_value': ParagraphStyle(
                'ReportPeriodValue', fontName='Helvetica-Bold', fontSize=9,
                leading=12, textColor=white, alignment=TA_RIGHT,
            ),
            'section': ParagraphStyle(
                'ReportSection', fontName='Helvetica-Bold', fontSize=10,
                leading=13, textColor=terracotta,
            ),
            'card_label': ParagraphStyle(
                'ReportCardLabel', fontName='Helvetica', fontSize=7.5,
                leading=10, textColor=muted_brown,
            ),
            'card_value': ParagraphStyle(
                'ReportCardValue', fontName='Helvetica-Bold', fontSize=12,
                leading=15, textColor=dark_brown,
            ),
            'table_header': ParagraphStyle(
                'ReportTableHeader', fontName='Helvetica-Bold', fontSize=7,
                leading=9, textColor=white,
            ),
            'table_cell': ParagraphStyle(
                'ReportTableCell', fontName='Helvetica', fontSize=6.8,
                leading=8.5, textColor=dark_brown,
            ),
            'table_cell_right': ParagraphStyle(
                'ReportTableCellRight', fontName='Helvetica', fontSize=6.8,
                leading=8.5, textColor=dark_brown, alignment=TA_RIGHT,
            ),
            'note': ParagraphStyle(
                'ReportNote', fontName='Helvetica', fontSize=7.5,
                leading=10, textColor=muted_brown,
            ),
        }

        def display_value(value, kind='text', key=''):
            if value is None or value == '':
                return '—'
            if kind == 'money' or isinstance(value, Decimal):
                return f'INR {Decimal(str(value)):,.2f}'
            if isinstance(value, date):
                return value.strftime('%B %Y' if key == 'month' else '%d %b %Y')
            if isinstance(value, int):
                return f'{value:,}'
            return str(value)

        title_content = [
            Paragraph('BUSINESS ANALYTICS', styles['brand']),
            Spacer(1, 3),
            Paragraph(escape(report['title']), styles['title']),
        ]
        date_content = [
            Paragraph('REPORT PERIOD', styles['period_label']),
            Spacer(1, 5),
            Paragraph(escape(_report_period_text(report)), styles['period_value']),
        ]
        header = Table(
            [[title_content, date_content]],
            colWidths=[available_width * 0.68, available_width * 0.32],
        )
        header.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), terracotta),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 13),
            ('RIGHTPADDING', (0, 0), (-1, -1), 13),
            ('TOPPADDING', (0, 0), (-1, -1), 12),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 12),
        ]))
        content = [header, Spacer(1, 9)]

        metric_cards = _report_metric_cards(report)
        if metric_cards:
            content.extend([Paragraph('REPORT SUMMARY', styles['section']), Spacer(1, 5)])
            for offset in range(0, len(metric_cards), 4):
                row_cards = metric_cards[offset:offset + 4]
                cells = []
                for label, value, kind in row_cards:
                    value_style = ParagraphStyle(
                        f'ReportMetricValue{offset}{len(cells)}',
                        parent=styles['card_value'],
                        textColor=olive if kind == 'count' else terracotta,
                    )
                    card = Table(
                        [[Paragraph(escape(label), styles['card_label'])],
                         [Paragraph(escape(display_value(value, kind)), value_style)]],
                        colWidths=[available_width / 4 - 9],
                    )
                    card.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, -1), white),
                        ('BOX', (0, 0), (-1, -1), 0.6, line),
                        ('LINEBEFORE', (0, 0), (0, -1), 2, burnt_orange if kind == 'money' else olive),
                        ('LEFTPADDING', (0, 0), (-1, -1), 8),
                        ('RIGHTPADDING', (0, 0), (-1, -1), 6),
                        ('TOPPADDING', (0, 0), (-1, -1), 6),
                        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                    ]))
                    cells.append(card)
                while len(cells) < 4:
                    cells.append('')
                cards_row = Table([cells], colWidths=[available_width / 4] * 4)
                cards_row.setStyle(TableStyle([
                    ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                    ('LEFTPADDING', (0, 0), (-1, -1), 3),
                    ('RIGHTPADDING', (0, 0), (-1, -1), 3),
                    ('TOPPADDING', (0, 0), (-1, -1), 3),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
                ]))
                content.extend([cards_row, Spacer(1, 4)])

        categories = _report_category_totals(report)
        if categories:
            content.extend([Spacer(1, 3), Paragraph('REVENUE BREAKDOWN', styles['section']), Spacer(1, 5)])
            total_categories = sum(categories.values(), Decimal('0.00'))
            category_rows = [
                [Paragraph(key.title(), styles['card_label']) for key in ('breakfast', 'lunch', 'extra')],
                [Paragraph(escape(display_value(categories[key], 'money')), styles['card_value']) for key in ('breakfast', 'lunch', 'extra')],
                [Paragraph(
                    f'{(categories[key] / total_categories * 100):.1f}% of sales' if total_categories else '0.0% of sales',
                    styles['card_label'],
                ) for key in ('breakfast', 'lunch', 'extra')],
            ]
            category_table = Table(category_rows, colWidths=[available_width / 3] * 3)
            category_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), cream),
                ('BOX', (0, 0), (-1, -1), 0.6, line),
                ('INNERGRID', (0, 0), (-1, -1), 0.4, line),
                ('LINEABOVE', (0, 0), (0, -1), 2, terracotta),
                ('LINEABOVE', (1, 0), (1, -1), 2, burnt_orange),
                ('LINEABOVE', (2, 0), (2, -1), 2, olive),
                ('LEFTPADDING', (0, 0), (-1, -1), 10),
                ('RIGHTPADDING', (0, 0), (-1, -1), 10),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ]))
            content.extend([category_table, Spacer(1, 10)])

        for table in report['tables']:
            content.extend([Paragraph(escape(table['title']), styles['section']), Spacer(1, 5)])
            columns = table['columns']
            wide_keys = {'description', 'address'}
            medium_keys = {
                'customer', 'customer_code', 'reference', 'bill', 'order_reference',
                'payment', 'transaction', 'type', 'record_type', 'metric',
            }
            weights = [
                2.2 if column['key'] in wide_keys else 1.35 if column['key'] in medium_keys else 1
                for column in columns
            ]
            total_weight = sum(weights) or 1
            column_widths = [available_width * weight / total_weight for weight in weights]
            cells = [[Paragraph(escape(column['label']), styles['table_header']) for column in columns]]
            if table['rows']:
                for row in table['rows']:
                    cells.append([
                        Paragraph(
                            escape(display_value(row.get(column['key']), key=column['key'])).replace('\n', '<br/>'),
                            styles['table_cell_right'] if isinstance(row.get(column['key']), Decimal) else styles['table_cell'],
                        )
                        for column in columns
                    ])
            else:
                cells.append([
                    Paragraph('No records for the selected filters.', styles['table_cell']),
                    *[Paragraph('', styles['table_cell']) for _ in columns[1:]],
                ])
            report_table = LongTable(
                cells,
                colWidths=column_widths,
                repeatRows=1,
                splitByRow=1,
                hAlign='LEFT',
            )
            report_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), burnt_orange),
                ('LINEBELOW', (0, 0), (-1, 0), 0.8, terracotta),
                ('LINEBELOW', (0, 1), (-1, -1), 0.35, line),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [white, cream]),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'),
                ('LEFTPADDING', (0, 0), (-1, -1), 5),
                ('RIGHTPADDING', (0, 0), (-1, -1), 5),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ]))
            content.extend([report_table, Spacer(1, 9)])

        note = report.get('summary', {}).get('note')
        if note:
            content.extend([Spacer(1, 3), Paragraph(escape(str(note)), styles['note'])])

        def draw_footer(canvas, doc):
            page_width, _ = landscape(A4)
            canvas.saveState()
            canvas.setStrokeColor(line)
            canvas.setLineWidth(0.5)
            canvas.line(margin, 11 * mm, page_width - margin, 11 * mm)
            canvas.setFillColor(muted_brown)
            canvas.setFont('Helvetica', 7)
            canvas.drawString(margin, 7 * mm, 'TIFFIN BUSINESS MANAGEMENT')
            canvas.drawRightString(page_width - margin, 7 * mm, f'Page {doc.page}')
            canvas.restoreState()

        document.build(content, onFirstPage=draw_footer, onLaterPages=draw_footer)
        response = HttpResponse(buffer.getvalue(), content_type='application/pdf')
        response['Content-Disposition'] = f'attachment; filename="{safe_title}.pdf"'
        return response

    raise ValidationError({'format': 'Supported download formats are csv, xlsx, and pdf.'})
