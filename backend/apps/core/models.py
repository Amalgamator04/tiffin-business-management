import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q, Sum
from django.utils import timezone

class TimeStamped(models.Model):
    created_at=models.DateTimeField(auto_now_add=True)
    updated_at=models.DateTimeField(auto_now=True)
    class Meta: abstract=True

class Customer(TimeStamped):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    customer_code=models.CharField(max_length=24,unique=True,blank=True)
    name=models.CharField(max_length=160,db_index=True)
    display_name=models.CharField(max_length=160,blank=True)
    phone_number=models.CharField(max_length=30,blank=True,db_index=True)
    alternate_phone=models.CharField(max_length=30,blank=True)
    address=models.TextField(blank=True)
    area=models.CharField(max_length=120,blank=True)
    distinguishing_label=models.CharField(max_length=100,blank=True)
    notes=models.TextField(blank=True)
    is_active=models.BooleanField(default=True)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name='customers_created')
    updated_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name='customers_updated')
    class Meta: ordering=['name','customer_code']
    def save(self,*args,**kwargs):
        if not self.customer_code: self.customer_code='CUS-'+uuid.uuid4().hex[:8].upper()
        if not self.display_name: self.display_name=self.name
        super().save(*args,**kwargs)
    def __str__(self): return f'{self.name} ({self.customer_code})'

class Order(TimeStamped):
    class Status(models.TextChoices): ACTIVE='ACTIVE'; CANCELLED='CANCELLED'
    class BillingStatus(models.TextChoices): NOT_BILLED='NOT_BILLED'; BILLED='BILLED'
    class SourcePaymentStatus(models.TextChoices): UNKNOWN='UNKNOWN'; PAID='PAID'; UNPAID='UNPAID'
    class Source(models.TextChoices): MANUAL='MANUAL'; BULK='BULK'; IMPORT='IMPORT'; GOOGLE_SHEETS='GOOGLE_SHEETS'
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    order_number=models.CharField(max_length=32,unique=True,blank=True)
    customer=models.ForeignKey(Customer,on_delete=models.PROTECT,related_name='orders')
    order_date=models.DateField(db_index=True)
    breakfast_amount=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    lunch_amount=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    extra_amount=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    remarks=models.TextField(blank=True)
    status=models.CharField(max_length=12,choices=Status.choices,default=Status.ACTIVE)
    billing_status=models.CharField(max_length=12,choices=BillingStatus.choices,default=BillingStatus.NOT_BILLED,db_index=True)
    source_payment_status=models.CharField(max_length=8,choices=SourcePaymentStatus.choices,default=SourcePaymentStatus.UNKNOWN,db_index=True)
    entry_source=models.CharField(max_length=20,choices=Source.choices,default=Source.MANUAL)
    created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name='orders_created')
    updated_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name='orders_updated')
    version=models.PositiveIntegerField(default=1)
    class Meta:
        ordering=['-order_date','-created_at']
        indexes=[models.Index(fields=['customer','order_date']),models.Index(fields=['billing_status','order_date'])]
        constraints=[models.CheckConstraint(condition=Q(breakfast_amount__gte=0)&Q(lunch_amount__gte=0)&Q(extra_amount__gte=0),name='order_amounts_nonnegative')]
    @property
    def total(self): return self.breakfast_amount+self.lunch_amount+self.extra_amount
    def save(self,*args,**kwargs):
        if not self.order_number: self.order_number='ORD-'+uuid.uuid4().hex[:10].upper()
        self.version=(self.version or 0)+1
        super().save(*args,**kwargs)

class OrderEvent(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    order=models.ForeignKey(Order,on_delete=models.PROTECT,related_name='events')
    event_type=models.CharField(max_length=40)
    old_values=models.JSONField(default=dict,blank=True); new_values=models.JSONField(default=dict,blank=True)
    reason=models.TextField(blank=True)
    performed_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL)
    performed_at=models.DateTimeField(default=timezone.now)

class Bill(TimeStamped):
    class Status(models.TextChoices): DRAFT='DRAFT'; FINALIZED='FINALIZED'; CANCELLED='CANCELLED'
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    bill_number=models.CharField(max_length=32,unique=True,blank=True)
    customer=models.ForeignKey(Customer,on_delete=models.PROTECT,related_name='bills')
    billing_period_start=models.DateField(); billing_period_end=models.DateField(); bill_date=models.DateField(default=timezone.localdate)
    subtotal=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    adjustment_total=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    grand_total=models.DecimalField(max_digits=12,decimal_places=2,default=0)
    status=models.CharField(max_length=12,choices=Status.choices,default=Status.DRAFT,db_index=True)
    finalized_at=models.DateTimeField(null=True,blank=True); finalized_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name='bills_finalized')
    cancellation_reason=models.TextField(blank=True); pdf_file=models.FileField(upload_to='bills/%Y/%m/',blank=True)
    pdf_checksum=models.CharField(max_length=64,blank=True)
    class Meta: ordering=['-bill_date','-created_at']; indexes=[models.Index(fields=['customer','status','bill_date'])]
    def save(self,*args,**kwargs):
        if not self.bill_number: self.bill_number='BILL-'+timezone.now().strftime('%Y%m')+'-'+uuid.uuid4().hex[:6].upper()
        super().save(*args,**kwargs)

class InvoiceSettings(TimeStamped):
    class Theme(models.TextChoices):
        TERRACOTTA='TERRACOTTA','Terracotta, Burnt Orange & Olive'

    id=models.PositiveSmallIntegerField(primary_key=True,default=1,editable=False)
    business_name=models.CharField(max_length=160,blank=True)
    tagline=models.CharField(max_length=200,blank=True)
    business_address=models.TextField(blank=True)
    phone_number=models.CharField(max_length=30,blank=True)
    email=models.EmailField(blank=True)
    logo=models.ImageField(upload_to='business/invoices/',blank=True,null=True)
    upi_id=models.CharField(max_length=120,blank=True)
    payment_instructions=models.TextField(blank=True)
    footer_message=models.CharField(
        max_length=240,
        blank=True,
        default='Thank you for choosing us. We appreciate your business!',
    )
    theme=models.CharField(max_length=20,choices=Theme.choices,default=Theme.TERRACOTTA)

class BillItem(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    bill=models.ForeignKey(Bill,on_delete=models.PROTECT,related_name='items')
    order=models.ForeignKey(Order,on_delete=models.PROTECT,related_name='bill_items')
    description_snapshot=models.TextField(blank=True); order_date_snapshot=models.DateField()
    breakfast_amount_snapshot=models.DecimalField(max_digits=12,decimal_places=2)
    lunch_amount_snapshot=models.DecimalField(max_digits=12,decimal_places=2)
    extra_amount_snapshot=models.DecimalField(max_digits=12,decimal_places=2)
    line_total=models.DecimalField(max_digits=12,decimal_places=2)
    class Meta: constraints=[models.UniqueConstraint(fields=['order'],name='one_bill_item_per_order')]

class BillEvent(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    bill=models.ForeignKey(Bill,on_delete=models.PROTECT,related_name='events')
    event_type=models.CharField(max_length=40); previous_state=models.CharField(max_length=20,blank=True); new_state=models.CharField(max_length=20,blank=True)
    reason=models.TextField(blank=True); performed_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL); performed_at=models.DateTimeField(default=timezone.now)

class Payment(TimeStamped):
    class Mode(models.TextChoices): CASH='CASH'; UPI='UPI'; BANK_TRANSFER='BANK_TRANSFER'; OTHER='OTHER'; UNKNOWN='UNKNOWN'
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    payment_number=models.CharField(max_length=32,unique=True,blank=True)
    customer=models.ForeignKey(Customer,on_delete=models.PROTECT,related_name='payments')
    payment_date=models.DateField(default=timezone.localdate,db_index=True)
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    payment_mode=models.CharField(max_length=20,choices=Mode.choices,default=Mode.UNKNOWN)
    reference_number=models.CharField(max_length=120,blank=True)
    covered_period_start=models.DateField(null=True,blank=True); covered_period_end=models.DateField(null=True,blank=True)
    remarks=models.TextField(blank=True); status=models.CharField(max_length=12,default='ACTIVE')
    received_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL)
    class Meta: ordering=['-payment_date']; constraints=[models.CheckConstraint(condition=Q(amount__gt=0),name='payment_amount_positive')]
    def save(self,*args,**kwargs):
        if not self.payment_number: self.payment_number='PAY-'+uuid.uuid4().hex[:10].upper()
        super().save(*args,**kwargs)
    @property
    def allocated_amount(self): return self.allocations.aggregate(v=Sum('amount'))['v'] or Decimal('0.00')
    @property
    def unallocated_amount(self): return self.amount-self.allocated_amount

class PaymentAllocation(models.Model):
    class Type(models.TextChoices): BILL='BILL_PAYMENT'; ADVANCE='ADVANCE_CREDIT'; UNALLOCATED='UNALLOCATED'
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    payment=models.ForeignKey(Payment,on_delete=models.PROTECT,related_name='allocations')
    bill=models.ForeignKey(Bill,null=True,blank=True,on_delete=models.PROTECT,related_name='allocations')
    allocation_type=models.CharField(max_length=20,choices=Type.choices)
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    remarks=models.TextField(blank=True); created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL); created_at=models.DateTimeField(auto_now_add=True)
    class Meta: constraints=[models.CheckConstraint(condition=Q(amount__gt=0),name='allocation_amount_positive')]

class AccountAdjustment(TimeStamped):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    customer=models.ForeignKey(Customer,on_delete=models.PROTECT,related_name='adjustments')
    adjustment_number=models.CharField(max_length=32,unique=True,blank=True)
    adjustment_type=models.CharField(max_length=8,choices=[('CREDIT','CREDIT'),('DEBIT','DEBIT')])
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    reason=models.TextField(); reference_bill=models.ForeignKey(Bill,null=True,blank=True,on_delete=models.PROTECT)
    status=models.CharField(max_length=12,default='ACTIVE'); created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL)
    def save(self,*args,**kwargs):
        if not self.adjustment_number: self.adjustment_number='ADJ-'+uuid.uuid4().hex[:8].upper()
        super().save(*args,**kwargs)

class DailyReconciliation(TimeStamped):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    reconciliation_date=models.DateField(unique=True)
    physical_register_count=models.PositiveIntegerField(); application_order_count=models.PositiveIntegerField(default=0)
    difference=models.IntegerField(default=0); status=models.CharField(max_length=16,default='PENDING')
    remarks=models.TextField(blank=True); verified_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL); verified_at=models.DateTimeField(null=True,blank=True)

class AuditLog(models.Model):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL)
    action=models.CharField(max_length=60); entity_type=models.CharField(max_length=60); entity_id=models.CharField(max_length=64)
    before_data=models.JSONField(default=dict,blank=True); after_data=models.JSONField(default=dict,blank=True); reason=models.TextField(blank=True)
    created_at=models.DateTimeField(auto_now_add=True)

class ImportBatch(TimeStamped):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    filename=models.CharField(max_length=255); status=models.CharField(max_length=20,default='UPLOADED')
    summary=models.JSONField(default=dict,blank=True); created_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL)

class ImportError(models.Model):
    batch=models.ForeignKey(ImportBatch,on_delete=models.CASCADE,related_name='errors')
    sheet_name=models.CharField(max_length=100); source_row=models.PositiveIntegerField(); error_message=models.TextField(); source_data=models.JSONField(default=dict)

class SyncJob(TimeStamped):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    direction=models.CharField(max_length=20); entity_type=models.CharField(max_length=60); entity_id=models.CharField(max_length=64)
    status=models.CharField(max_length=20,default='PENDING'); attempts=models.PositiveIntegerField(default=0); last_error=models.TextField(blank=True)

class SyncConflict(TimeStamped):
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    entity_type=models.CharField(max_length=60); entity_id=models.CharField(max_length=64); database_value=models.JSONField(); sheet_value=models.JSONField(); status=models.CharField(max_length=20,default='OPEN')

class LegacyFinancialRecord(TimeStamped):
    """Preserves historical bill/payment facts whose exact ledger links are unverified."""
    id=models.UUIDField(primary_key=True,default=uuid.uuid4,editable=False)
    record_type=models.CharField(max_length=12,choices=[('BILL','BILL'),('PAYMENT','PAYMENT')])
    customer=models.ForeignKey(Customer,null=True,blank=True,on_delete=models.PROTECT)
    customer_name_raw=models.CharField(max_length=160)
    source_sheet=models.CharField(max_length=100)
    source_row=models.PositiveIntegerField()
    transaction_date=models.DateField(null=True,blank=True)
    period_start=models.DateField(null=True,blank=True)
    period_end=models.DateField(null=True,blank=True)
    amount=models.DecimalField(max_digits=12,decimal_places=2)
    remarks=models.TextField(blank=True)
    verification_status=models.CharField(max_length=20,default='UNVERIFIED')
    raw_data=models.JSONField(default=dict)
    class Meta: constraints=[models.UniqueConstraint(fields=['source_sheet','source_row','record_type'],name='unique_legacy_source_row')]
