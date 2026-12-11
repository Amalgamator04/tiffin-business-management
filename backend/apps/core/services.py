from decimal import Decimal
from types import SimpleNamespace
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from .models import Order, Bill, BillItem, BillEvent, Payment, PaymentAllocation, AuditLog

@transaction.atomic
def finalize_bill(*, customer, order_ids, start_date, end_date, user, bill_date=None):
    ids=list(dict.fromkeys(str(x) for x in order_ids))
    if not ids: raise ValidationError({'order_ids':'Select at least one order.'})
    orders=list(Order.objects.select_for_update().filter(id__in=ids,customer=customer,status='ACTIVE').order_by('order_date'))
    if len(orders)!=len(ids): raise ValidationError({'order_ids':'One or more orders are missing, inactive, or belong to another customer.'})
    if any(o.billing_status!='NOT_BILLED' or o.bill_items.filter(bill__status='FINALIZED').exists() for o in orders):
        raise ValidationError({'order_ids':'One or more selected orders have already been billed.'})
    if any(o.order_date<start_date or o.order_date>end_date for o in orders):
        raise ValidationError({'order_ids':'Every selected order must be inside the billing period.'})
    subtotal=sum((o.total for o in orders),Decimal('0.00'))
    if subtotal<=0: raise ValidationError({'order_ids':'A bill must have a positive total.'})
    bill=Bill.objects.create(customer=customer,billing_period_start=start_date,billing_period_end=end_date,bill_date=bill_date or timezone.localdate(),subtotal=subtotal,grand_total=subtotal,status='DRAFT')
    for o in orders:
        BillItem.objects.create(bill=bill,order=o,description_snapshot=o.remarks,order_date_snapshot=o.order_date,
            breakfast_amount_snapshot=o.breakfast_amount,lunch_amount_snapshot=o.lunch_amount,extra_amount_snapshot=o.extra_amount,line_total=o.total)
    bill.status='FINALIZED'; bill.finalized_at=timezone.now(); bill.finalized_by=user; bill.save(update_fields=['status','finalized_at','finalized_by','updated_at'])
    Order.objects.filter(id__in=ids).update(billing_status='BILLED',updated_by=user)
    BillEvent.objects.create(bill=bill,event_type='FINALIZED',new_state='FINALIZED',performed_by=user)
    AuditLog.objects.create(actor=user,action='BILL_FINALIZED',entity_type='Bill',entity_id=str(bill.id),after_data={'bill_number':bill.bill_number,'order_ids':ids,'grand_total':str(bill.grand_total)})
    return bill

@transaction.atomic
def create_imported_billed_order_invoice(*, order_id, user):
    try:
        order=Order.objects.select_for_update().select_related('customer').get(pk=order_id)
    except Order.DoesNotExist as error:
        raise ValidationError('Order no longer exists.') from error
    if order.status!=Order.Status.ACTIVE or order.billing_status!=Order.BillingStatus.BILLED:
        raise ValidationError('Only active orders already marked billed can be invoiced here.')
    if order.entry_source!=Order.Source.IMPORT:
        raise ValidationError('This invoice recovery action is only for workbook-imported orders.')
    existing_item=BillItem.objects.select_related('bill').filter(order=order).first()
    if existing_item:
        if existing_item.bill.status==Bill.Status.FINALIZED:
            return existing_item.bill,False
        raise ValidationError('This order is already linked to a non-finalized invoice.')
    if order.total<=0:
        raise ValidationError('A billed order must have a positive total to create an invoice.')

    bill=Bill.objects.create(
        customer=order.customer,
        billing_period_start=order.order_date,
        billing_period_end=order.order_date,
        bill_date=timezone.localdate(),
        subtotal=order.total,
        grand_total=order.total,
        status=Bill.Status.FINALIZED,
        finalized_at=timezone.now(),
        finalized_by=user,
    )
    BillItem.objects.create(
        bill=bill,
        order=order,
        description_snapshot=order.remarks,
        order_date_snapshot=order.order_date,
        breakfast_amount_snapshot=order.breakfast_amount,
        lunch_amount_snapshot=order.lunch_amount,
        extra_amount_snapshot=order.extra_amount,
        line_total=order.total,
    )
    BillEvent.objects.create(
        bill=bill,
        event_type='FINALIZED',
        previous_state='IMPORTED_BILLED',
        new_state=Bill.Status.FINALIZED,
        reason='Invoice created for a workbook-imported order already marked billed.',
        performed_by=user,
    )
    AuditLog.objects.create(
        actor=user,
        action='IMPORTED_BILLED_ORDER_INVOICED',
        entity_type='Order',
        entity_id=str(order.id),
        after_data={'bill_number':bill.bill_number,'grand_total':str(bill.grand_total)},
        reason='Created a formal invoice from an imported order already marked billed.',
    )
    return bill,True

@transaction.atomic
def allocate_payment(*, payment, allocations, user):
    payment=Payment.objects.select_for_update().get(pk=payment.pk)
    already=payment.allocations.aggregate(v=Sum('amount'))['v'] or Decimal('0.00')
    requested=sum((Decimal(str(x['amount'])) for x in allocations),Decimal('0.00'))
    if requested<=0: raise ValidationError('Allocation total must be positive.')
    if already+requested>payment.amount: raise ValidationError({'amount':'Allocations cannot exceed the payment amount.'})
    created=[]
    for item in allocations:
        amount=Decimal(str(item['amount'])); kind=item.get('allocation_type','UNALLOCATED'); bill=None
        if amount<=0: raise ValidationError('Each allocation must be positive.')
        if kind=='BILL_PAYMENT':
            try: bill=Bill.objects.select_for_update().get(pk=item.get('bill_id'),customer=payment.customer,status='FINALIZED')
            except Bill.DoesNotExist: raise ValidationError('Bill must be finalized and belong to the payment customer.')
        elif kind not in ('ADVANCE_CREDIT','UNALLOCATED'): raise ValidationError('Unsupported allocation type.')
        created.append(PaymentAllocation.objects.create(payment=payment,bill=bill,allocation_type=kind,amount=amount,remarks=item.get('remarks',''),created_by=user))
    AuditLog.objects.create(actor=user,action='PAYMENT_ALLOCATED',entity_type='Payment',entity_id=str(payment.id),after_data={'allocation_total':str(requested)})
    return created

def build_bill_pdf(bill):
    """Generate/re-generate a PDF from the immutable finalized bill snapshot."""
    from hashlib import sha256
    from django.core.files.base import ContentFile
    from .invoice_pdf import render_bill_pdf
    from .models import InvoiceSettings
    from .reporting import bill_financial_summary
    if bill.status != 'FINALIZED':
        raise ValidationError('Only finalized bills can generate a customer PDF.')
    business_settings=InvoiceSettings.objects.filter(pk=1).first()
    payload=render_bill_pdf(
        bill,
        business_settings,
        bill_financial_summary(bill),
    )
    checksum=sha256(payload).hexdigest()
    if bill.pdf_file:
        bill.pdf_file.delete(save=False)
    bill.pdf_file.save(f'{bill.bill_number}.pdf',ContentFile(payload),save=False)
    bill.pdf_checksum=checksum; bill.save(update_fields=['pdf_file','pdf_checksum','updated_at'])
    return bill

def build_preview_bill_pdf(*, customer, orders, start_date, end_date, bill_date, customer_overrides=None, item_overrides=None):
    from .invoice_pdf import render_bill_pdf
    from .models import InvoiceSettings

    overrides={str(item['order_id']):item for item in (item_overrides or [])}
    items=[]
    for order in orders:
        override=overrides.get(str(order.pk),{})
        breakfast=Decimal(str(override.get('breakfast_amount',order.breakfast_amount)))
        lunch=Decimal(str(override.get('lunch_amount',order.lunch_amount)))
        extra=Decimal(str(override.get('extra_amount',order.extra_amount)))
        if any(amount<0 for amount in (breakfast,lunch,extra)):
            raise ValidationError({'items':'Amounts cannot be negative.'})
        line_total=breakfast+lunch+extra
        items.append(SimpleNamespace(
            id=str(order.pk),
            order_date_snapshot=order.order_date,
            description_snapshot=override.get('description',order.remarks),
            breakfast_amount_snapshot=breakfast,
            lunch_amount_snapshot=lunch,
            extra_amount_snapshot=extra,
            line_total=line_total,
        ))
    grand_total=sum((item.line_total for item in items),Decimal('0.00'))
    if grand_total<=0:
        raise ValidationError({'items':'The preview invoice must have a positive total.'})

    customer_overrides=customer_overrides or {}
    preview_customer=SimpleNamespace(
        pk=customer.pk,
        name=customer_overrides.get('name',customer.name),
        customer_code=customer_overrides.get('customer_code',customer.customer_code),
        phone_number=customer_overrides.get('phone_number',customer.phone_number),
        address=customer_overrides.get('address',customer.address),
    )
    preview_bill=SimpleNamespace(
        bill_number='PREVIEW',
        bill_date=bill_date,
        billing_period_start=start_date,
        billing_period_end=end_date,
        status='PREVIEW',
        grand_total=grand_total,
        customer=preview_customer,
    )
    financial_summary={
        'paid_amount':Decimal('0.00'),
        'balance_due':grand_total,
        'previous_outstanding':Decimal('0.00'),
        'total_customer_dues':grand_total,
        'payment_status':'UNPAID',
    }
    return render_bill_pdf(
        preview_bill,
        InvoiceSettings.objects.filter(pk=1).first(),
        financial_summary,
        items_override=items,
        customer_override=preview_customer,
    )

def build_existing_bill_preview_pdf(*, bill, customer_overrides=None, item_overrides=None, bill_date=None, start_date=None, end_date=None):
    from .invoice_pdf import render_bill_pdf
    from .models import InvoiceSettings

    overrides={str(item['order_id']):item for item in (item_overrides or [])}
    items=[]
    for source_item in bill.items.select_related('order').all().order_by('order_date_snapshot','id'):
        override=overrides.get(str(source_item.order_id),{})
        breakfast=Decimal(str(override.get('breakfast_amount',source_item.breakfast_amount_snapshot)))
        lunch=Decimal(str(override.get('lunch_amount',source_item.lunch_amount_snapshot)))
        extra=Decimal(str(override.get('extra_amount',source_item.extra_amount_snapshot)))
        if any(amount<0 for amount in (breakfast,lunch,extra)):
            raise ValidationError({'items':'Amounts cannot be negative.'})
        line_total=breakfast+lunch+extra
        items.append(SimpleNamespace(
            id=str(source_item.pk),
            order_date_snapshot=source_item.order_date_snapshot,
            description_snapshot=override.get('description',source_item.description_snapshot),
            breakfast_amount_snapshot=breakfast,
            lunch_amount_snapshot=lunch,
            extra_amount_snapshot=extra,
            line_total=line_total,
        ))
    grand_total=sum((item.line_total for item in items),Decimal('0.00'))
    if grand_total<=0:
        raise ValidationError({'items':'The preview invoice must have a positive total.'})

    customer_overrides=customer_overrides or {}
    preview_customer=SimpleNamespace(
        pk=bill.customer.pk,
        name=customer_overrides.get('name',bill.customer.name),
        customer_code=customer_overrides.get('customer_code',bill.customer.customer_code),
        phone_number=customer_overrides.get('phone_number',bill.customer.phone_number),
        address=customer_overrides.get('address',bill.customer.address),
    )
    preview_bill=SimpleNamespace(
        bill_number=bill.bill_number,
        bill_date=bill_date or bill.bill_date,
        billing_period_start=start_date or bill.billing_period_start,
        billing_period_end=end_date or bill.billing_period_end,
        status='PREVIEW',
        grand_total=grand_total,
        customer=preview_customer,
    )
    financial_summary={
        'paid_amount':Decimal('0.00'),
        'balance_due':grand_total,
        'previous_outstanding':Decimal('0.00'),
        'total_customer_dues':grand_total,
        'payment_status':'UNPAID',
    }
    return render_bill_pdf(
        preview_bill,
        InvoiceSettings.objects.filter(pk=1).first(),
        financial_summary,
        items_override=items,
        customer_override=preview_customer,
    )
