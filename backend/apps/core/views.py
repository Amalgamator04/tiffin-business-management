import logging
import tempfile
import uuid
from decimal import Decimal
from io import BytesIO, StringIO
from pathlib import Path
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.utils import OperationalError
from django.http import HttpResponse
from django.db.models import Count, DecimalField, F, Max, Min, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.shortcuts import get_object_or_404
from rest_framework import viewsets
from rest_framework.permissions import AllowAny
from rest_framework.decorators import action
from rest_framework.generics import CreateAPIView
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import Customer, Order, Bill, Payment, DailyReconciliation, AuditLog, InvoiceSettings, PaymentAllocation, ImportBatch
from .serializers import (CustomerSerializer, OrderSerializer, OrderInvoiceSerializer, BillSerializer, PaymentSerializer,
    FinalizeBillSerializer, PreviewBillSerializer, PreviewExistingBillSerializer, AllocateSerializer, ReconciliationSerializer, PaymentAllocationSerializer, InvoiceSettingsSerializer,
    RegisterSerializer, BillPaymentSerializer)
from .services import allocate_payment, build_bill_pdf, create_imported_billed_order_invoice
from .reporting import build_dashboard_data, build_report_data, export_report

logger = logging.getLogger(__name__)

class CustomerPagination(PageNumberPagination):
    page_size_query_param='page_size'
    max_page_size=1000

class RegisterView(CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]

class HealthView(APIView):
    permission_classes=[]
    def get(self,request):
        try:
            connection.ensure_connection()
        except OperationalError:
            logger.exception('Health check could not connect to the database.')
            return Response(
                {'status':'error','service':'tiffin-api','database':'unavailable'},
                status=503,
            )
        return Response({
            'status':'ok',
            'service':'tiffin-api',
            'database':'connected',
            'date':timezone.localdate(),
        })

class CustomerViewSet(viewsets.ModelViewSet):
    queryset=Customer.objects.all()
    serializer_class=CustomerSerializer
    pagination_class=CustomerPagination
    search_fields=['name','display_name','customer_code','phone_number','distinguishing_label']
    filterset_fields=['is_active']
    ordering_fields=['name','created_at']
    def perform_update(self,serializer):
        serializer.save(updated_by=self.request.user)
    def destroy(self,request,*args,**kwargs):
        return Response({'detail':'Customers are archived, not deleted. Set is_active=false.'},status=405)

class OrderViewSet(viewsets.ModelViewSet):
    queryset=Order.objects.select_related('customer').prefetch_related('bill_items__bill').all()
    serializer_class=OrderSerializer
    search_fields=['customer__name','customer__customer_code','order_number','remarks']
    filterset_fields=['customer','order_date','billing_status','source_payment_status','status']
    ordering_fields=['order_date','created_at']
    def get_serializer_class(self):
        if self.action in ('list','retrieve'):
            return OrderInvoiceSerializer
        return super().get_serializer_class()
    def get_queryset(self):
        qs=super().get_queryset()
        if self.request.query_params.get('unbilled')=='true': qs=qs.filter(billing_status='NOT_BILLED',status='ACTIVE')
        if self.request.query_params.get('from_date'): qs=qs.filter(order_date__gte=self.request.query_params['from_date'])
        if self.request.query_params.get('to_date'): qs=qs.filter(order_date__lte=self.request.query_params['to_date'])
        return qs
    @action(detail=False,methods=['get'],url_path='billing-summary')
    def billing_summary(self,request):
        date_filters={}
        for parameter,field in (('from_date','order_date__gte'),('to_date','order_date__lte')):
            value=request.query_params.get(parameter)
            if value:
                parsed=parse_date(value)
                if parsed is None:
                    raise ValidationError({parameter:'Enter a valid date in YYYY-MM-DD format.'})
                date_filters[field]=parsed
        if date_filters.get('order_date__gte') and date_filters.get('order_date__lte') and date_filters['order_date__gte']>date_filters['order_date__lte']:
            raise ValidationError({'to_date':'End date must be on or after start date.'})
        unbilled_only=request.query_params.get('unbilled_only')=='true'
        amount=F('breakfast_amount')+F('lunch_amount')+F('extra_amount')
        orders=Order.objects.filter(status=Order.Status.ACTIVE,**date_filters)
        if unbilled_only:
            orders=orders.filter(billing_status=Order.BillingStatus.NOT_BILLED)
        summary=orders.values(
            'customer_id','customer__name','customer__customer_code',
        ).annotate(
            order_count=Count('id'),
            billed_order_count=Count('id',filter=Q(billing_status=Order.BillingStatus.BILLED)),
            unbilled_order_count=Count('id',filter=Q(billing_status=Order.BillingStatus.NOT_BILLED)),
            billed_amount=Sum(amount,filter=Q(billing_status=Order.BillingStatus.BILLED)),
            unbilled_amount=Sum(amount,filter=Q(billing_status=Order.BillingStatus.NOT_BILLED)),
            source_paid_order_count=Count('id',filter=Q(source_payment_status=Order.SourcePaymentStatus.PAID)),
            source_unpaid_order_count=Count('id',filter=Q(source_payment_status=Order.SourcePaymentStatus.UNPAID)),
            unknown_source_payment_order_count=Count('id',filter=Q(source_payment_status=Order.SourcePaymentStatus.UNKNOWN)),
            first_unbilled_date=Min('order_date',filter=Q(billing_status=Order.BillingStatus.NOT_BILLED)),
            last_unbilled_date=Max('order_date',filter=Q(billing_status=Order.BillingStatus.NOT_BILLED)),
        ).order_by('customer__name','customer__customer_code')
        return Response([{
            'customer_id':row['customer_id'],
            'customer_name':row['customer__name'],
            'customer_code':row['customer__customer_code'],
            'order_count':row['order_count'],
            'billed_order_count':row['billed_order_count'],
            'unbilled_order_count':row['unbilled_order_count'],
            'billed_amount':row['billed_amount'] or Decimal('0.00'),
            'unbilled_amount':row['unbilled_amount'] or Decimal('0.00'),
            'source_paid_order_count':row['source_paid_order_count'],
            'source_unpaid_order_count':row['source_unpaid_order_count'],
            'unknown_source_payment_order_count':row['unknown_source_payment_order_count'],
            'first_unbilled_date':row['first_unbilled_date'],
            'last_unbilled_date':row['last_unbilled_date'],
        } for row in summary])
    @action(detail=False,methods=['get'],url_path='billing-orders')
    def billing_orders(self,request):
        customer_id=request.query_params.get('customer')
        if not customer_id:
            raise ValidationError({'customer':'Select a customer to view billing orders.'})
        date_filters={}
        for parameter,field in (('from_date','order_date__gte'),('to_date','order_date__lte')):
            value=request.query_params.get(parameter)
            if value:
                parsed=parse_date(value)
                if parsed is None:
                    raise ValidationError({parameter:'Enter a valid date in YYYY-MM-DD format.'})
                date_filters[field]=parsed
        if date_filters.get('order_date__gte') and date_filters.get('order_date__lte') and date_filters['order_date__gte']>date_filters['order_date__lte']:
            raise ValidationError({'to_date':'End date must be on or after start date.'})
        orders=Order.objects.filter(
            customer_id=customer_id,
            status=Order.Status.ACTIVE,
            **date_filters,
        ).select_related('customer').prefetch_related('bill_items__bill').order_by('order_date','created_at')
        return Response(OrderInvoiceSerializer(orders,many=True,context={'request':request}).data)
    @action(detail=True,methods=['post'],url_path='create-invoice')
    def create_invoice(self,request,pk=None):
        order=self.get_object()
        bill,created=create_imported_billed_order_invoice(order_id=order.pk,user=request.user)
        return Response({
            'bill_id':str(bill.id),
            'bill_number':bill.bill_number,
            'created':created,
        },status=201 if created else 200)
    @action(detail=False,methods=['get'],url_path='export-xlsx')
    def export_xlsx(self,request):
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        workbook=Workbook()
        sheet=workbook.active
        sheet.title='Orders'
        headers=[
            'Order ID','Order number','Customer ID','Customer name','Customer code','Order date',
            'Breakfast (INR)','Lunch (INR)','Extra (INR)','Total (INR)','Remarks',
            'Billing status','Workbook payment status','Order status','Entry source','Created at',
        ]
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font=Font(bold=True,color='FFFFFF')
            cell.fill=PatternFill('solid',fgColor='B85C38')
        orders=Order.objects.select_related('customer').order_by('order_date','created_at')
        for order in orders.iterator():
            sheet.append([
                str(order.id),
                order.order_number,
                str(order.customer_id),
                order.customer.name,
                order.customer.customer_code,
                order.order_date.isoformat(),
                float(order.breakfast_amount),
                float(order.lunch_amount),
                float(order.extra_amount),
                float(order.total),
                order.remarks,
                order.billing_status,
                order.source_payment_status,
                order.status,
                order.entry_source,
                order.created_at.isoformat(),
            ])
        for row in sheet.iter_rows(min_row=2,min_col=7,max_col=10):
            for cell in row:
                cell.number_format='"₹" #,##0.00'
        sheet.freeze_panes='A2'
        sheet.auto_filter.ref=sheet.dimensions
        for column,width in {'A':38,'B':22,'C':38,'D':28,'E':20,'F':14,'G':18,'H':18,'I':18,'J':18,'K':32,'L':18,'M':24,'N':16,'O':20,'P':32}.items():
            sheet.column_dimensions[column].width=width
        output=BytesIO()
        workbook.save(output)
        response=HttpResponse(
            output.getvalue(),
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        response['Content-Disposition']='attachment; filename="database-orders.xlsx"'
        return response
    def perform_create(self,serializer):
        serializer.save(created_by=self.request.user)
    def perform_update(self,serializer):
        instance=self.get_object()
        before={'order_date':str(instance.order_date),'breakfast_amount':str(instance.breakfast_amount),'lunch_amount':str(instance.lunch_amount),'extra_amount':str(instance.extra_amount),'remarks':instance.remarks}
        updated=serializer.save(updated_by=self.request.user)
        after={'order_date':str(updated.order_date),'breakfast_amount':str(updated.breakfast_amount),'lunch_amount':str(updated.lunch_amount),'extra_amount':str(updated.extra_amount),'remarks':updated.remarks}
        from .models import OrderEvent
        OrderEvent.objects.create(order=updated,event_type='UPDATED',old_values=before,new_values=after,performed_by=self.request.user)
        AuditLog.objects.create(actor=self.request.user,action='ORDER_UPDATED',entity_type='Order',entity_id=str(updated.id),before_data=before,after_data=after)
    @action(detail=False,methods=['post'],url_path='bulk')
    def bulk_create(self,request):
        rows=request.data.get('orders',[])
        if not rows: return Response({'detail':'No orders supplied.'},status=400)
        serializer=OrderSerializer(data=rows,many=True,context={'request':request})
        serializer.is_valid(raise_exception=True)
        instances=serializer.save(created_by=request.user,entry_source='BULK')
        return Response(OrderSerializer(instances,many=True).data,status=201)
    @action(detail=True,methods=['post'])
    def cancel(self,request,pk=None):
        order=self.get_object()
        if order.billing_status=='BILLED': return Response({'detail':'Billed order requires bill correction workflow.'},status=409)
        reason=request.data.get('reason','').strip()
        if not reason: return Response({'detail':'Cancellation reason is required.'},status=400)
        before={'status':order.status}
        order.status='CANCELLED'; order.updated_by=request.user; order.save()
        from .models import OrderEvent
        OrderEvent.objects.create(order=order,event_type='CANCELLED',old_values=before,new_values={'status':'CANCELLED'},reason=reason,performed_by=request.user)
        AuditLog.objects.create(actor=request.user,action='ORDER_CANCELLED',entity_type='Order',entity_id=str(order.id),before_data=before,after_data={'status':'CANCELLED'},reason=reason)
        return Response(OrderSerializer(order).data)

class DailyOrdersWorkbookImportView(APIView):
    parser_classes=(MultiPartParser,FormParser)

    def post(self,request):
        workbook=request.FILES.get('workbook')
        if not workbook:
            raise ValidationError({'workbook':'Choose an XLSX workbook to import.'})
        if Path(workbook.name).suffix.lower()!='.xlsx':
            raise ValidationError({'workbook':'Upload an .xlsx workbook.'})
        if workbook.size>25*1024*1024:
            raise ValidationError({'workbook':'Workbook must be 25 MB or smaller.'})
        allow_duplicates=str(request.data.get('allow_duplicates','false')).lower() in ('true','1','on','yes')

        with tempfile.TemporaryDirectory() as directory:
            temp_path=Path(directory)/f'{uuid.uuid4().hex}.xlsx'
            with temp_path.open('wb') as destination:
                for chunk in workbook.chunks():
                    destination.write(chunk)
            try:
                call_command(
                    'import_workbook',
                    str(temp_path),
                    commit=True,
                    create_customers=True,
                    daily_orders_only=True,
                    allow_duplicates=allow_duplicates,
                    created_by=str(request.user.pk),
                    stdout=StringIO(),
                )
            except CommandError as error:
                raise ValidationError({'workbook':str(error)}) from error
            batch=ImportBatch.objects.get(filename=temp_path.name,created_by=request.user)
            batch.filename=workbook.name
            batch.save(update_fields=['filename','updated_at'])

        return Response(batch.summary,status=201)


class BillViewSet(viewsets.ReadOnlyModelViewSet):
    queryset=Bill.objects.select_related('customer').prefetch_related('items__order').all()
    serializer_class=BillSerializer
    search_fields=['bill_number','customer__name','customer__display_name','customer__customer_code']
    filterset_fields=['customer','status']
    ordering_fields=['bill_date','created_at']
    def get_queryset(self):
        queryset=super().get_queryset().annotate(
            paid_amount_total=Coalesce(
                Sum(
                    'allocations__amount',
                    filter=Q(
                        allocations__allocation_type=PaymentAllocation.Type.BILL,
                        allocations__payment__status='ACTIVE',
                    ),
                ),
                Value(Decimal('0.00')),
                output_field=DecimalField(max_digits=12,decimal_places=2),
            )
        )
        payment_status=self.request.query_params.get('payment_status','').upper()
        if payment_status=='PAID':
            queryset=queryset.filter(paid_amount_total__gte=F('grand_total'))
        elif payment_status=='PARTIAL':
            queryset=queryset.filter(paid_amount_total__gt=0,paid_amount_total__lt=F('grand_total'))
        elif payment_status=='UNPAID':
            queryset=queryset.filter(paid_amount_total=0)
        elif payment_status and payment_status!='ALL':
            raise ValidationError({'payment_status':'Choose all, paid, partial, or unpaid.'})
        return queryset
    @action(detail=False,methods=['post'],url_path='finalize')
    def finalize(self,request):
        serializer=FinalizeBillSerializer(data=request.data,context={'request':request})
        serializer.is_valid(raise_exception=True)
        bill=serializer.save()
        return Response(BillSerializer(bill).data,status=201)
    @action(detail=False,methods=['post'],url_path='preview')
    def preview(self,request):
        serializer=PreviewBillSerializer(data=request.data,context={'request':request})
        serializer.is_valid(raise_exception=True)
        payload=serializer.save()
        response=HttpResponse(payload,content_type='application/pdf')
        response['Content-Disposition']='inline; filename="invoice-preview.pdf"'
        return response
    @action(detail=True,methods=['post'],url_path='preview')
    def preview_existing(self,request,pk=None):
        bill=self.get_object()
        serializer=PreviewExistingBillSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data=serializer.validated_data
        from .services import build_existing_bill_preview_pdf
        payload=build_existing_bill_preview_pdf(
            bill=bill,
            customer_overrides={
                'name':data.get('customer_name',bill.customer.name),
                'customer_code':data.get('customer_code',bill.customer.customer_code),
                'phone_number':data.get('customer_phone',bill.customer.phone_number),
                'address':data.get('customer_address',bill.customer.address),
            },
            item_overrides=data.get('items'),
            bill_date=data.get('bill_date'),
            start_date=data.get('billing_period_start'),
            end_date=data.get('billing_period_end'),
        )
        response=HttpResponse(payload,content_type='application/pdf')
        response['Content-Disposition']=f'inline; filename="{bill.bill_number}-preview.pdf"'
        return response
    @action(detail=True,methods=['post'],url_path='record-payment')
    def record_payment(self,request,pk=None):
        serializer=BillPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        from .reporting import bill_financial_summary
        with transaction.atomic():
            bill=Bill.objects.select_for_update().get(pk=pk,status=Bill.Status.FINALIZED)
            balance_due=bill_financial_summary(bill)['balance_due']
            amount=serializer.validated_data['amount']
            if balance_due<=0:
                raise ValidationError('This bill is already paid.')
            if amount>balance_due:
                raise ValidationError({'amount':'Payment cannot exceed the remaining bill balance.'})
            payment=Payment.objects.create(
                customer=bill.customer,
                payment_date=serializer.validated_data.get('payment_date',timezone.localdate()),
                amount=amount,
                payment_mode=serializer.validated_data['payment_mode'],
                reference_number=serializer.validated_data.get('reference_number',''),
                remarks=serializer.validated_data.get('remarks',''),
                received_by=request.user,
            )
            allocate_payment(
                payment=payment,
                allocations=[{
                    'allocation_type':PaymentAllocation.Type.BILL,
                    'bill_id':str(bill.id),
                    'amount':str(amount),
                    'remarks':payment.remarks,
                }],
                user=request.user,
            )
            bill.refresh_from_db()
        return Response({
            'payment':PaymentSerializer(payment).data,
            'bill':BillSerializer(bill).data,
        },status=201)
    @action(detail=True,methods=['post'],url_path='generate-pdf')
    def generate_pdf(self,request,pk=None):
        bill=self.get_object()
        bill=build_bill_pdf(bill)
        return Response({'bill_id':str(bill.id),'bill_number':bill.bill_number,'pdf_url':request.build_absolute_uri(bill.pdf_file.url),'checksum':bill.pdf_checksum})
    @action(detail=True,methods=['get'],url_path='pdf')
    def pdf(self,request,pk=None):
        from django.http import FileResponse
        bill=self.get_object()
        if not bill.pdf_file: return Response({'detail':'PDF has not been generated.'},status=404)
        return FileResponse(bill.pdf_file.open('rb'),content_type='application/pdf',filename=f'{bill.bill_number}.pdf')
    @action(detail=False,methods=['get'],url_path='unbilled')
    def unbilled(self,request):
        qs=Order.objects.filter(status='ACTIVE',billing_status='NOT_BILLED').select_related('customer')
        if request.query_params.get('from_date'): qs=qs.filter(order_date__gte=request.query_params['from_date'])
        if request.query_params.get('to_date'): qs=qs.filter(order_date__lte=request.query_params['to_date'])
        return Response(OrderSerializer(qs,many=True).data)

class InvoiceSettingsView(APIView):
    parser_classes=(JSONParser,FormParser,MultiPartParser)
    def get_settings(self):
        settings,_=InvoiceSettings.objects.get_or_create(pk=1)
        return settings
    def get(self,request):
        serializer=InvoiceSettingsSerializer(self.get_settings(),context={'request':request})
        return Response(serializer.data)
    def patch(self,request):
        settings=self.get_settings()
        serializer=InvoiceSettingsSerializer(
            settings,data=request.data,partial=True,context={'request':request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(InvoiceSettingsSerializer(
            settings,context={'request':request},
        ).data)

class PaymentViewSet(viewsets.ModelViewSet):
    queryset=Payment.objects.select_related('customer').prefetch_related('allocations').all()
    serializer_class=PaymentSerializer
    search_fields=['payment_number','customer__name','reference_number']
    filterset_fields=['customer','payment_date','payment_mode','status']
    http_method_names=['get','post','head','options']
    @action(detail=True,methods=['post'],url_path='allocate')
    def allocate(self,request,pk=None):
        payment=self.get_object()
        serializer=AllocateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        allocations=allocate_payment(payment=payment,allocations=serializer.validated_data['allocations'],user=request.user)
        return Response(PaymentAllocationSerializer(allocations,many=True).data,status=201)

class ReconciliationViewSet(viewsets.ModelViewSet):
    queryset=DailyReconciliation.objects.all()
    serializer_class=ReconciliationSerializer
    http_method_names=['get','post','patch','head','options']
    def perform_create(self,serializer):
        d=serializer.validated_data['reconciliation_date']
        count=Order.objects.filter(order_date=d,status='ACTIVE').count()
        physical=serializer.validated_data['physical_register_count']
        serializer.save(application_order_count=count,difference=physical-count)
    @action(detail=True,methods=['post'])
    def verify(self,request,pk=None):
        rec=self.get_object(); count=Order.objects.filter(order_date=rec.reconciliation_date,status='ACTIVE').count()
        rec.application_order_count=count; rec.difference=rec.physical_register_count-count
        if rec.difference and not request.data.get('override_reason'):
            return Response({'detail':'Count mismatch. Supply override_reason to verify.'},status=400)
        rec.status='VERIFIED'; rec.verified_by=request.user; rec.verified_at=timezone.now(); rec.save()
        return Response(self.get_serializer(rec).data)

class DashboardView(APIView):
    def get(self,request):
        return Response(build_dashboard_data())

class ReportView(APIView):
    def get(self,request):
        report_type=request.query_params.get('report_type')
        if report_type:
            return Response(build_report_data(report_type,request.query_params))
        start=request.query_params.get('from_date'); end=request.query_params.get('to_date')
        qs=Order.objects.filter(status='ACTIVE')
        if start: qs=qs.filter(order_date__gte=start)
        if end: qs=qs.filter(order_date__lte=end)
        return Response({'order_count':qs.count(),'breakfast_total':str(qs.aggregate(v=Sum('breakfast_amount'))['v'] or 0),
            'lunch_total':str(qs.aggregate(v=Sum('lunch_amount'))['v'] or 0),'extra_total':str(qs.aggregate(v=Sum('extra_amount'))['v'] or 0),
            'order_value':str(sum((o.total for o in qs),Decimal('0')))})

class ReportExportView(APIView):
    def get(self,request):
        report_type=request.query_params.get('report_type')
        if not report_type:
            raise ValidationError({'report_type':'Select a report to download.'})
        report=build_report_data(report_type,request.query_params)
        file_format=request.query_params.get('file_format','csv').lower()
        return export_report(report,file_format)

class StatementView(APIView):
    def get(self,request,customer_id):
        from .models import Customer
        customer=get_object_or_404(Customer,pk=customer_id)
        orders=Order.objects.filter(customer=customer,status='ACTIVE').order_by('order_date')
        payments=Payment.objects.filter(customer=customer,status='ACTIVE').order_by('payment_date')
        bills=Bill.objects.filter(customer=customer,status='FINALIZED').order_by('bill_date')
        return Response({'customer':CustomerSerializer(customer).data,'orders':OrderSerializer(orders,many=True).data,
            'bills':BillSerializer(bills,many=True).data,'payments':PaymentSerializer(payments,many=True).data})
