from decimal import Decimal
from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from .models import Customer, Order, Bill, BillItem, Payment, PaymentAllocation, DailyReconciliation, InvoiceSettings
from .services import finalize_bill, allocate_payment
from .reporting import bill_financial_summary

class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    password_confirm = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_username(self, value):
        user_model = get_user_model()
        if user_model.objects.filter(username__iexact=value).exists():
            raise serializers.ValidationError('A user with this username already exists.')
        return value

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({'password_confirm': 'Passwords do not match.'})

        user = get_user_model()(username=attrs['username'], email=attrs.get('email', ''))
        try:
            password_validation.validate_password(attrs['password'], user=user)
        except DjangoValidationError as error:
            raise serializers.ValidationError({'password': list(error.messages)}) from error
        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        return get_user_model().objects.create_user(**validated_data)

class CustomerSerializer(serializers.ModelSerializer):
    class Meta: model=Customer; fields='__all__'; read_only_fields=('id','customer_code','created_at','updated_at','created_by','updated_by')
    def validate_name(self,value):
        qs=Customer.objects.filter(name__iexact=value.strip())
        if self.instance: qs=qs.exclude(pk=self.instance.pk)
        if qs.exists(): self.context['duplicate_warning']=True
        return value.strip()
    def create(self,validated_data): validated_data['created_by']=self.context['request'].user; return super().create(validated_data)

class OrderSerializer(serializers.ModelSerializer):
    total=serializers.DecimalField(max_digits=12,decimal_places=2,read_only=True)
    customer_name=serializers.CharField(source='customer.name',read_only=True)
    class Meta: model=Order; fields='__all__'; read_only_fields=('id','order_number','billing_status','source_payment_status','status','created_at','updated_at','created_by','updated_by','version')
    def validate(self,data):
        for f in ('breakfast_amount','lunch_amount','extra_amount'):
            if data.get(f,Decimal('0'))<0: raise serializers.ValidationError({f:'Amount cannot be negative.'})
        vals=[data.get(f,getattr(self.instance,f,Decimal('0')) if self.instance else Decimal('0')) for f in ('breakfast_amount','lunch_amount','extra_amount')]
        if sum(vals)<=0: raise serializers.ValidationError('At least one order amount must be greater than zero.')
        if self.instance and self.instance.billing_status=='BILLED': raise serializers.ValidationError('Billed orders cannot be edited. Use a correction workflow.')
        return data
    def create(self,validated_data): validated_data['created_by']=self.context['request'].user; return super().create(validated_data)
    def update(self,instance,validated_data): validated_data['updated_by']=self.context['request'].user; return super().update(instance,validated_data)

class OrderInvoiceSerializer(OrderSerializer):
    bill=serializers.SerializerMethodField()
    class Meta(OrderSerializer.Meta):
        fields='__all__'
    def get_bill(self,obj):
        bill_item=next(iter(obj.bill_items.all()),None)
        if not bill_item:
            return None
        return {'id':str(bill_item.bill_id),'bill_number':bill_item.bill.bill_number}

class BillItemSerializer(serializers.ModelSerializer):
    order_number=serializers.CharField(source='order.order_number',read_only=True)
    class Meta: model=BillItem; fields='__all__'
class BillSerializer(serializers.ModelSerializer):
    items=BillItemSerializer(many=True,read_only=True); customer_name=serializers.CharField(source='customer.name',read_only=True)
    customer_code=serializers.CharField(source='customer.customer_code',read_only=True)
    paid_amount=serializers.SerializerMethodField(); balance_due=serializers.SerializerMethodField(); payment_status=serializers.SerializerMethodField()
    class Meta: model=Bill; fields='__all__'
    def get_paid_amount(self,obj):
        if hasattr(obj,'paid_amount_total'): return obj.paid_amount_total
        return bill_financial_summary(obj)['paid_amount']
    def get_balance_due(self,obj):
        if hasattr(obj,'paid_amount_total'): return max(Decimal('0.00'),obj.grand_total-obj.paid_amount_total)
        return bill_financial_summary(obj)['balance_due']
    def get_payment_status(self,obj):
        if hasattr(obj,'paid_amount_total'):
            paid=obj.paid_amount_total
            due=max(Decimal('0.00'),obj.grand_total-paid)
            return 'PAID' if due==0 else 'PARTIAL' if paid>0 else 'UNPAID'
        return bill_financial_summary(obj)['payment_status']

class InvoiceSettingsSerializer(serializers.ModelSerializer):
    clear_logo=serializers.BooleanField(write_only=True,required=False)
    class Meta:
        model=InvoiceSettings
        fields=('business_name','tagline','business_address','phone_number','email','logo','upi_id','payment_instructions','footer_message','theme','clear_logo')
    def validate_logo(self,value):
        if value.size>3*1024*1024:
            raise serializers.ValidationError('Logo must be 3 MB or smaller.')
        return value
    def update(self,instance,validated_data):
        clear_logo=validated_data.pop('clear_logo',False)
        old_logo=instance.logo
        if clear_logo:
            validated_data['logo']=None
        updated=super().update(instance,validated_data)
        if old_logo and (clear_logo or old_logo.name!=updated.logo.name):
            old_logo.delete(save=False)
        return updated

class FinalizeBillSerializer(serializers.Serializer):
    customer_id=serializers.UUIDField(); order_ids=serializers.ListField(child=serializers.UUIDField(),allow_empty=False)
    billing_period_start=serializers.DateField(); billing_period_end=serializers.DateField(); bill_date=serializers.DateField(required=False)
    def validate(self,data):
        if data['billing_period_end']<data['billing_period_start']: raise serializers.ValidationError('End date must be on or after start date.')
        return data
    def create(self,validated_data):
        from .models import Customer
        customer=Customer.objects.get(pk=validated_data.pop('customer_id'))
        return finalize_bill(
            customer=customer,
            order_ids=validated_data['order_ids'],
            start_date=validated_data['billing_period_start'],
            end_date=validated_data['billing_period_end'],
            bill_date=validated_data.get('bill_date'),
            user=self.context['request'].user,
        )

class PreviewBillItemSerializer(serializers.Serializer):
    order_id=serializers.UUIDField()
    description=serializers.CharField(required=False,allow_blank=True)
    breakfast_amount=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=Decimal('0'))
    lunch_amount=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=Decimal('0'))
    extra_amount=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=Decimal('0'))

class PreviewBillSerializer(serializers.Serializer):
    customer_id=serializers.UUIDField()
    order_ids=serializers.ListField(child=serializers.UUIDField(),allow_empty=False)
    billing_period_start=serializers.DateField()
    billing_period_end=serializers.DateField()
    bill_date=serializers.DateField(required=False)
    customer_name=serializers.CharField(required=False,allow_blank=True)
    customer_code=serializers.CharField(required=False,allow_blank=True)
    customer_phone=serializers.CharField(required=False,allow_blank=True)
    customer_address=serializers.CharField(required=False,allow_blank=True)
    items=PreviewBillItemSerializer(many=True,required=False)

    def validate(self,data):
        if data['billing_period_end']<data['billing_period_start']:
            raise serializers.ValidationError('End date must be on or after start date.')
        item_ids=[str(item['order_id']) for item in data.get('items',[])]
        if len(item_ids)!=len(set(item_ids)):
            raise serializers.ValidationError({'items':'Each order may appear only once.'})
        return data

    def create(self,validated_data):
        from django.utils import timezone
        from .models import Customer, Order
        from .services import build_preview_bill_pdf
        customer=Customer.objects.get(pk=validated_data['customer_id'])
        order_ids=list(dict.fromkeys(str(x) for x in validated_data['order_ids']))
        orders=list(Order.objects.filter(
            pk__in=order_ids,
            customer=customer,
            status=Order.Status.ACTIVE,
            billing_status=Order.BillingStatus.NOT_BILLED,
        ).order_by('order_date','created_at'))
        if len(orders)!=len(order_ids):
            raise serializers.ValidationError({'order_ids':'One or more orders are missing, inactive, billed, or belong to another customer.'})
        if any(order.order_date<validated_data['billing_period_start'] or order.order_date>validated_data['billing_period_end'] for order in orders):
            raise serializers.ValidationError({'order_ids':'Every selected order must be inside the billing period.'})
        customer_overrides={
            'name':validated_data.get('customer_name',customer.name),
            'customer_code':validated_data.get('customer_code',customer.customer_code),
            'phone_number':validated_data.get('customer_phone',customer.phone_number),
            'address':validated_data.get('customer_address',customer.address),
        }
        return build_preview_bill_pdf(
            customer=customer,
            orders=orders,
            start_date=validated_data['billing_period_start'],
            end_date=validated_data['billing_period_end'],
            bill_date=validated_data.get('bill_date',timezone.localdate()),
            customer_overrides=customer_overrides,
            item_overrides=validated_data.get('items'),
        )

class PreviewExistingBillSerializer(serializers.Serializer):
    bill_date=serializers.DateField(required=False)
    billing_period_start=serializers.DateField(required=False)
    billing_period_end=serializers.DateField(required=False)
    customer_name=serializers.CharField(required=False,allow_blank=True)
    customer_code=serializers.CharField(required=False,allow_blank=True)
    customer_phone=serializers.CharField(required=False,allow_blank=True)
    customer_address=serializers.CharField(required=False,allow_blank=True)
    items=PreviewBillItemSerializer(many=True,required=False)

    def validate(self,data):
        start=data.get('billing_period_start')
        end=data.get('billing_period_end')
        if start and end and end<start:
            raise serializers.ValidationError('End date must be on or after start date.')
        item_ids=[str(item['order_id']) for item in data.get('items',[])]
        if len(item_ids)!=len(set(item_ids)):
            raise serializers.ValidationError({'items':'Each order may appear only once.'})
        return data

class PaymentAllocationSerializer(serializers.ModelSerializer):
    class Meta: model=PaymentAllocation; fields='__all__'; read_only_fields=('id','created_at','created_by')
class PaymentSerializer(serializers.ModelSerializer):
    customer_name=serializers.CharField(source='customer.name',read_only=True)
    customer_code=serializers.CharField(source='customer.customer_code',read_only=True)
    allocations=PaymentAllocationSerializer(many=True,read_only=True); allocated_amount=serializers.DecimalField(max_digits=12,decimal_places=2,read_only=True); unallocated_amount=serializers.DecimalField(max_digits=12,decimal_places=2,read_only=True)
    class Meta: model=Payment; fields='__all__'; read_only_fields=('id','payment_number','created_at','updated_at','received_by')
    def validate_amount(self,value):
        if value<=0: raise serializers.ValidationError('Payment must be greater than zero.')
        return value
    def create(self,validated_data): validated_data['received_by']=self.context['request'].user; return super().create(validated_data)
class AllocateSerializer(serializers.Serializer):
    allocations=serializers.ListField(child=serializers.DictField(),allow_empty=False)
class BillPaymentSerializer(serializers.Serializer):
    amount=serializers.DecimalField(max_digits=12,decimal_places=2,min_value=Decimal('0.01'))
    payment_date=serializers.DateField(required=False)
    payment_mode=serializers.ChoiceField(choices=Payment.Mode.choices,default=Payment.Mode.UNKNOWN)
    reference_number=serializers.CharField(max_length=120,required=False,allow_blank=True)
    remarks=serializers.CharField(required=False,allow_blank=True)
class ReconciliationSerializer(serializers.ModelSerializer):
    class Meta: model=DailyReconciliation; fields='__all__'; read_only_fields=('id','application_order_count','difference','verified_by','verified_at','created_at','updated_at')
