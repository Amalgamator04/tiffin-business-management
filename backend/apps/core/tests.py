from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO, StringIO
import re
from tempfile import TemporaryDirectory
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import OperationalError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient, APIRequestFactory
from .models import Customer, Order, Bill, BillItem, Payment, PaymentAllocation, OrderEvent, InvoiceSettings, ImportBatch, ImportError, LegacyFinancialRecord
from .services import finalize_bill, allocate_payment, build_bill_pdf
from rest_framework.exceptions import ValidationError
from .views import HealthView
from .management.commands.seed_demo_data import (
 DEMO_PREFIX,
 Command as SeedDemoDataCommand,
 calculate_financial_totals,
)
from .reporting import bill_financial_summary, build_report_data
from openpyxl import Workbook, load_workbook

class HealthViewTests(SimpleTestCase):
 def setUp(self):
  self.request=APIRequestFactory().get('/api/health/')

 @patch('apps.core.views.connection.ensure_connection')
 def test_health_reports_connected_database(self,ensure_connection):
  response=HealthView.as_view()(self.request)
  self.assertEqual(response.status_code,200)
  self.assertEqual(response.data['database'],'connected')
  ensure_connection.assert_called_once_with()

 @patch('apps.core.views.connection.ensure_connection',side_effect=OperationalError('unavailable'))
 def test_health_reports_unavailable_database(self,ensure_connection):
  response=HealthView.as_view()(self.request)
  self.assertEqual(response.status_code,503)
  self.assertEqual(response.data['database'],'unavailable')

class RegistrationTests(TestCase):
 def setUp(self):
  self.client=APIClient()

 def test_registration_creates_non_staff_user_that_can_log_in(self):
  response=self.client.post('/api/auth/register/',{
   'username':'new-owner',
   'email':'owner@example.com',
   'password':'StrongPass123!',
   'password_confirm':'StrongPass123!',
  },format='json')
  self.assertEqual(response.status_code,201)
  user=get_user_model().objects.get(username='new-owner')
  self.assertFalse(user.is_staff)
  self.assertFalse(user.is_superuser)
  self.assertTrue(user.check_password('StrongPass123!'))
  self.assertNotIn('password',response.data)

  login=self.client.post('/api/auth/token/',{
   'username':'new-owner',
   'password':'StrongPass123!',
  },format='json')
  self.assertEqual(login.status_code,200)
  self.assertIn('access',login.data)

 def test_registration_rejects_mismatched_passwords(self):
  response=self.client.post('/api/auth/register/',{
   'username':'new-owner',
   'password':'StrongPass123!',
   'password_confirm':'DifferentPass123!',
  },format='json')
  self.assertEqual(response.status_code,400)
  self.assertFalse(get_user_model().objects.filter(username='new-owner').exists())

 def test_registration_rejects_weak_passwords(self):
  response=self.client.post('/api/auth/register/',{
   'username':'new-owner',
   'password':'password',
   'password_confirm':'password',
  },format='json')
  self.assertEqual(response.status_code,400)
  self.assertFalse(get_user_model().objects.filter(username='new-owner').exists())

class CustomerSearchTests(TestCase):
 def setUp(self):
  user=get_user_model().objects.create_user(username='customer-search-owner',password='StrongPass123!')
  self.client=APIClient()
  self.client.force_authenticate(user=user)

 def test_customer_search_finds_matches_beyond_first_page_and_by_display_name(self):
  for index in range(55):
   Customer.objects.create(name=f'A Customer {index:02}')
  target=Customer.objects.create(name='Z Customer',display_name='Twinkel')

  response=self.client.get('/api/customers/',{'search':'Twinkel'})

  self.assertEqual(response.status_code,200)
  self.assertEqual(response.data['count'],1)
  self.assertEqual(response.data['results'][0]['id'],str(target.id))

 def test_customer_list_honors_requested_page_size(self):
  for index in range(75):
   Customer.objects.create(name=f'Customer {index:03}')

  response=self.client.get('/api/customers/',{'page_size':100})

  self.assertEqual(response.status_code,200)
  self.assertEqual(response.data['count'],75)
  self.assertEqual(len(response.data['results']),75)

class BillingUnbilledDateRangeTests(TestCase):
 def setUp(self):
  user=get_user_model().objects.create_user(username='billing-range-owner',password='StrongPass123!')
  self.client=APIClient()
  self.client.force_authenticate(user=user)

 def test_unbilled_customer_summary_respects_date_range(self):
  customer=Customer.objects.create(name='Range Customer')
  Order.objects.create(customer=customer,order_date=date(2026,6,9),breakfast_amount=25)
  Order.objects.create(customer=customer,order_date=date(2026,6,10),breakfast_amount=40)
  Order.objects.create(customer=customer,order_date=date(2026,6,10),breakfast_amount=60,billing_status=Order.BillingStatus.BILLED)
  Order.objects.create(customer=customer,order_date=date(2026,6,11),breakfast_amount=30)

  response=self.client.get(
   '/api/orders/billing-summary/',
   {'unbilled_only':'true','from_date':'2026-06-10','to_date':'2026-06-10'},
  )

  self.assertEqual(response.status_code,200)
  self.assertEqual(len(response.data),1)
  self.assertEqual(response.data[0]['customer_id'],customer.id)
  self.assertEqual(response.data[0]['unbilled_order_count'],1)
  self.assertEqual(response.data[0]['unbilled_amount'],Decimal('40.00'))

class BillingOrderInvoiceTests(TestCase):
 def setUp(self):
  self.user=get_user_model().objects.create_user(username='billing-invoice-owner',password='StrongPass123!')
  self.client=APIClient()
  self.client.force_authenticate(user=self.user)
  self.customer=Customer.objects.create(name='Invoice Customer')
  self.order=Order.objects.create(
   customer=self.customer,
   order_date=date(2026,6,10),
   breakfast_amount=Decimal('50.00'),
  )

 def test_billed_order_responses_include_linked_invoice(self):
  bill=finalize_bill(
   customer=self.customer,
   order_ids=[self.order.id],
   start_date=date(2026,6,10),
   end_date=date(2026,6,10),
   user=self.user,
  )

  billing_response=self.client.get(
   '/api/orders/billing-orders/',
   {'customer':str(self.customer.id),'from_date':'2026-06-10','to_date':'2026-06-10'},
  )
  orders_response=self.client.get('/api/orders/',{'from_date':'2026-06-10','to_date':'2026-06-10'})

  self.assertEqual(billing_response.status_code,200)
  self.assertEqual(billing_response.data[0]['bill'],{'id':str(bill.id),'bill_number':bill.bill_number})
  self.assertEqual(orders_response.status_code,200)
  self.assertEqual(orders_response.data['results'][0]['bill'],{'id':str(bill.id),'bill_number':bill.bill_number})

 def test_workbook_billed_order_without_invoice_has_no_invoice_reference(self):
  Order.objects.create(
   customer=self.customer,
   order_date=date(2026,6,11),
   breakfast_amount=Decimal('30.00'),
   billing_status=Order.BillingStatus.BILLED,
   entry_source=Order.Source.IMPORT,
  )

  response=self.client.get(
   '/api/orders/billing-orders/',
   {'customer':str(self.customer.id),'from_date':'2026-06-11','to_date':'2026-06-11'},
  )

  self.assertEqual(response.status_code,200)
  self.assertIsNone(response.data[0]['bill'])

 def test_imported_billed_order_creates_one_formal_invoice_dated_today(self):
  imported_order=Order.objects.create(
   customer=self.customer,
   order_date=date(2026,6,11),
   breakfast_amount=Decimal('30.00'),
   billing_status=Order.BillingStatus.BILLED,
   source_payment_status=Order.SourcePaymentStatus.PAID,
   entry_source=Order.Source.IMPORT,
  )

  response=self.client.post(f'/api/orders/{imported_order.id}/create-invoice/')

  self.assertEqual(response.status_code,201,response.data)
  bill=Bill.objects.get(pk=response.data['bill_id'])
  self.assertEqual(bill.bill_date,timezone.localdate())
  self.assertEqual(bill.billing_period_start,date(2026,6,11))
  self.assertEqual(bill.billing_period_end,date(2026,6,11))
  self.assertEqual(bill.grand_total,Decimal('30.00'))
  self.assertEqual(bill.status,Bill.Status.FINALIZED)
  self.assertEqual(imported_order.bill_items.count(),1)
  self.assertEqual(Payment.objects.filter(customer=self.customer).count(),0)

  with TemporaryDirectory() as media_root:
   with override_settings(MEDIA_ROOT=media_root):
    pdf_response=self.client.post(f'/api/bills/{bill.id}/generate-pdf/')
    download_response=self.client.get(f'/api/bills/{bill.id}/pdf/')
    try:
     self.assertEqual(pdf_response.status_code,200,pdf_response.data)
     self.assertEqual(download_response.status_code,200)
     self.assertEqual(download_response['Content-Type'],'application/pdf')
    finally:
     download_response.close()

  repeated_response=self.client.post(f'/api/orders/{imported_order.id}/create-invoice/')
  self.assertEqual(repeated_response.status_code,200)
  self.assertFalse(repeated_response.data['created'])
  self.assertEqual(Bill.objects.filter(customer=self.customer).count(),1)

 def test_only_imported_orders_already_marked_billed_can_create_invoice(self):
  response=self.client.post(f'/api/orders/{self.order.id}/create-invoice/')

  self.assertEqual(response.status_code,400)
  self.assertFalse(Bill.objects.exists())

class OrderExportTests(TestCase):
 def setUp(self):
  user=get_user_model().objects.create_user(username='order-export-owner',password='StrongPass123!')
  self.client=APIClient()
  self.client.force_authenticate(user=user)

 def test_order_export_contains_every_order_as_a_row(self):
  customer=Customer.objects.create(name='Export Customer')
  Order.objects.create(
   customer=customer,
   order_date=date(2026,6,10),
   breakfast_amount=Decimal('25.00'),
   lunch_amount=Decimal('40.00'),
   billing_status=Order.BillingStatus.BILLED,
   source_payment_status=Order.SourcePaymentStatus.PAID,
   entry_source=Order.Source.IMPORT,
  )
  Order.objects.create(
   customer=customer,
   order_date=date(2026,6,11),
   extra_amount=Decimal('15.00'),
   status=Order.Status.CANCELLED,
  )

  response=self.client.get('/api/orders/export-xlsx/')

  self.assertEqual(response.status_code,200)
  self.assertIn('database-orders.xlsx',response['Content-Disposition'])
  workbook=load_workbook(BytesIO(response.content),data_only=True)
  sheet=workbook['Orders']
  self.assertEqual(sheet.max_row,3)
  self.assertEqual(sheet['D2'].value,'Export Customer')
  self.assertEqual(sheet['G2'].value,25)
  self.assertEqual(sheet['H2'].value,40)
  self.assertEqual(sheet['J2'].value,65)
  self.assertEqual(sheet['M2'].value,Order.SourcePaymentStatus.PAID)
  self.assertEqual(sheet['N3'].value,Order.Status.CANCELLED)
  workbook.close()

 def test_order_export_requires_authentication(self):
  response=APIClient().get('/api/orders/export-xlsx/')
  self.assertEqual(response.status_code,401)

class DailyOrdersWorkbookImportTests(TestCase):
 def setUp(self):
  self.user=get_user_model().objects.create_user(username='workbook-owner',password='StrongPass123!')
  self.client=APIClient()
  self.client.force_authenticate(user=self.user)

 def workbook_upload(self,paid_status='UNPAID',include_zero_amount_order=False,include_invalid_row=True):
  workbook=Workbook()
  sheet=workbook.active
  sheet.title='Daily Orders'
  sheet.append(['DATE','CUSTOMER NAME','BREAKFAST AMOUNT','LUNCH AMOUNT','EXTRA CHARGES','REMARKS','BILL PREPARED','PAID'])
  sheet.append([date(2026,12,10),'Imported Customer',0,45,5,'Extra meal','NOT BILLED',paid_status])
  sheet.append([date(2026,12,11),'Imported Customer',0,30,0,'','BILLED','PAID'])
  if include_invalid_row:
   sheet.append([date(2026,12,11),None,None,25,None,None])
  if include_zero_amount_order:
   sheet.append([date(2026,12,9),'Zero Amount Customer',None,None,None,'Awaiting amount','NOT BILLED','UNPAID'])
  bills=workbook.create_sheet('Bill Prepared')
  bills.append(['CUSTOMER NAME','FROM DATE','TO DATE','BILL DATE','BILL AMOUNT'])
  bills.append(['Imported Customer',date(2026,12,1),date(2026,12,10),date(2026,12,10),50])
  payments=workbook.create_sheet('Payment Marking')
  payments.append(['CUSTOMER NAME','FROM DATE','TO DATE','PAYMENT DATE','AMOUNT PAID'])
  payments.append(['Imported Customer',date(2026,12,1),date(2026,12,10),date(2026,12,10),50])
  contents=BytesIO()
  workbook.save(contents)
  return SimpleUploadedFile(
   'daily-orders.xlsx',
   contents.getvalue(),
   content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
  )

 def test_import_upload_adds_only_daily_orders_and_keeps_them_editable(self):
  response=self.client.post(
   '/api/imports/daily-orders/',
   {'workbook':self.workbook_upload()},
   format='multipart',
  )

  self.assertEqual(response.status_code,201,response.data)
  self.assertEqual(response.data['imported_orders'],2)
  self.assertEqual(response.data['imported_billed_orders'],1)
  self.assertEqual(response.data['imported_not_billed_orders'],1)
  self.assertEqual(response.data['imported_paid_orders'],1)
  self.assertEqual(response.data['imported_unpaid_orders'],1)
  self.assertEqual(response.data['legacy_financial_records_preserved'],0)
  self.assertEqual(LegacyFinancialRecord.objects.count(),0)
  self.assertEqual(Bill.objects.count(),0)
  self.assertEqual(Payment.objects.count(),0)
  self.assertEqual(response.data['import_errors'],1)
  import_error=ImportError.objects.get()
  self.assertEqual(import_error.source_data['values'][0],'2026-12-11T00:00:00')
  order=Order.objects.get(order_date=date(2026,12,10))
  self.assertEqual(order.entry_source,Order.Source.IMPORT)
  self.assertEqual(order.billing_status,Order.BillingStatus.NOT_BILLED)
  self.assertEqual(order.source_payment_status,Order.SourcePaymentStatus.UNPAID)
  self.assertEqual(ImportBatch.objects.get().filename,'daily-orders.xlsx')
  billed_order=Order.objects.get(order_date=date(2026,12,11))
  self.assertEqual(billed_order.billing_status,Order.BillingStatus.BILLED)
  self.assertEqual(billed_order.source_payment_status,Order.SourcePaymentStatus.PAID)

  summary_response=self.client.get(
   '/api/orders/billing-summary/',
   {'from_date':'2026-12-10','to_date':'2026-12-11'},
  )
  self.assertEqual(summary_response.status_code,200,summary_response.data)
  customer_summary=summary_response.data[0]
  self.assertEqual(customer_summary['order_count'],2)
  self.assertEqual(customer_summary['billed_order_count'],1)
  self.assertEqual(customer_summary['unbilled_order_count'],1)
  self.assertEqual(customer_summary['billed_amount'],Decimal('30.00'))
  self.assertEqual(customer_summary['unbilled_amount'],Decimal('50.00'))
  self.assertEqual(customer_summary['source_paid_order_count'],1)
  self.assertEqual(customer_summary['source_unpaid_order_count'],1)

  unbilled_customer_response=self.client.get(
   '/api/orders/billing-summary/',
   {'unbilled_only':'true'},
  )
  self.assertEqual(unbilled_customer_response.status_code,200,unbilled_customer_response.data)
  self.assertEqual(len(unbilled_customer_response.data),1)
  self.assertEqual(unbilled_customer_response.data[0]['customer_id'],order.customer_id)
  self.assertEqual(unbilled_customer_response.data[0]['unbilled_order_count'],1)
  self.assertEqual(unbilled_customer_response.data[0]['first_unbilled_date'],date(2026,12,10))
  self.assertEqual(unbilled_customer_response.data[0]['last_unbilled_date'],date(2026,12,10))

  billing_orders_response=self.client.get(
   '/api/orders/billing-orders/',
   {'customer':str(order.customer_id),'from_date':'2026-12-10','to_date':'2026-12-11'},
  )
  self.assertEqual(billing_orders_response.status_code,200,billing_orders_response.data)
  self.assertEqual(len(billing_orders_response.data),2)
  self.assertEqual(
   {row['billing_status'] for row in billing_orders_response.data},
   {Order.BillingStatus.BILLED,Order.BillingStatus.NOT_BILLED},
  )
  self.assertEqual(
   {row['source_payment_status'] for row in billing_orders_response.data},
   {Order.SourcePaymentStatus.PAID,Order.SourcePaymentStatus.UNPAID},
  )

  edit_response=self.client.patch(
   f'/api/orders/{order.id}/',
   {'lunch_amount':'55.00'},
   format='json',
  )
  self.assertEqual(edit_response.status_code,200,edit_response.data)
  order.refresh_from_db()
  self.assertEqual(order.lunch_amount,Decimal('55.00'))
  billed_edit_response=self.client.patch(
   f'/api/orders/{billed_order.id}/',
   {'lunch_amount':'35.00'},
   format='json',
  )
  self.assertEqual(billed_edit_response.status_code,400)

 def test_billing_summary_rejects_reversed_period(self):
  response=self.client.get(
   '/api/orders/billing-summary/',
   {'from_date':'2026-12-12','to_date':'2026-12-01'},
  )

  self.assertEqual(response.status_code,400)
  self.assertIn('to_date',response.data)

 def test_import_keeps_zero_amount_not_billed_order_editable(self):
  response=self.client.post(
   '/api/imports/daily-orders/',
   {'workbook':self.workbook_upload(include_zero_amount_order=True)},
   format='multipart',
  )

  self.assertEqual(response.status_code,201,response.data)
  self.assertEqual(response.data['imported_orders'],3)
  zero_order=Order.objects.get(customer__name='Zero Amount Customer')
  self.assertEqual(zero_order.total,Decimal('0.00'))
  self.assertEqual(zero_order.billing_status,Order.BillingStatus.NOT_BILLED)
  self.assertEqual(zero_order.source_payment_status,Order.SourcePaymentStatus.UNPAID)

  edit_response=self.client.patch(
   f'/api/orders/{zero_order.id}/',
   {'lunch_amount':'35.00'},
   format='json',
  )
  self.assertEqual(edit_response.status_code,200,edit_response.data)
  zero_order.refresh_from_db()
  self.assertEqual(zero_order.total,Decimal('35.00'))

 def test_billing_orders_requires_customer(self):
  response=self.client.get('/api/orders/billing-orders/')

  self.assertEqual(response.status_code,400)
  self.assertIn('customer',response.data)

 def test_reimport_skips_exact_duplicate_orders(self):
  self.client.post('/api/imports/daily-orders/',{'workbook':self.workbook_upload()},format='multipart')
  response=self.client.post(
   '/api/imports/daily-orders/',
   {'workbook':self.workbook_upload()},
   format='multipart',
  )

  self.assertEqual(response.status_code,201,response.data)
  self.assertEqual(response.data['imported_orders'],0)
  self.assertEqual(response.data['duplicate_imported_orders_skipped'],2)
  self.assertEqual(response.data['import_errors'],1)
  self.assertEqual(Order.objects.count(),2)

 def test_reimport_allows_exact_duplicate_orders_when_requested(self):
  self.client.post('/api/imports/daily-orders/',{'workbook':self.workbook_upload(include_invalid_row=False)},format='multipart')
  response=self.client.post(
   '/api/imports/daily-orders/',
   {'workbook':self.workbook_upload(include_invalid_row=False),'allow_duplicates':'true'},
   format='multipart',
  )

  self.assertEqual(response.status_code,201,response.data)
  self.assertEqual(response.data['imported_orders'],2)
  self.assertEqual(response.data['duplicate_imported_orders_skipped'],0)
  self.assertEqual(response.data['allow_duplicates'],True)
  self.assertEqual(Order.objects.count(),4)

 def test_reimport_refreshes_source_status_for_unbilled_imported_orders(self):
  self.client.post('/api/imports/daily-orders/',{'workbook':self.workbook_upload()},format='multipart')
  response=self.client.post(
   '/api/imports/daily-orders/',
   {'workbook':self.workbook_upload(paid_status='PAID')},
   format='multipart',
  )

  self.assertEqual(response.status_code,201,response.data)
  self.assertEqual(response.data['updated_imported_orders'],1)
  order=Order.objects.get(order_date=date(2026,12,10))
  self.assertEqual(order.source_payment_status,Order.SourcePaymentStatus.PAID)

 def test_upload_rejects_non_xlsx_files(self):
  response=self.client.post(
   '/api/imports/daily-orders/',
   {'workbook':SimpleUploadedFile('orders.csv',b'not an xlsx')},
   format='multipart',
  )

  self.assertEqual(response.status_code,400)
  self.assertIn('workbook',response.data)

 def test_upload_rejects_invalid_xlsx_content(self):
  response=self.client.post(
   '/api/imports/daily-orders/',
   {'workbook':SimpleUploadedFile('orders.xlsx',b'not a workbook')},
   format='multipart',
  )

  self.assertEqual(response.status_code,400)
  self.assertIn('workbook',response.data)

class DashboardReportingTests(TestCase):
 def setUp(self):
  self.user=get_user_model().objects.create_user(username='dashboard-owner',password='StrongPass123!')
  self.customer=Customer.objects.create(name='Dashboard Customer')
  self.client=APIClient()
  self.client.force_authenticate(user=self.user)

 def test_dashboard_returns_daily_and_monthly_order_charts(self):
  today=timezone.localdate()
  Order.objects.create(
   customer=self.customer,order_date=today,breakfast_amount=Decimal('45.00'),
  )
  response=self.client.get('/api/dashboard/')
  self.assertEqual(response.status_code,200)
  charts=response.data['charts']
  self.assertTrue(any(row['date']==today.isoformat() for row in charts['daily_sales_trend']))
  current_month=today.strftime('%Y-%m')
  self.assertTrue(any(row['month']==current_month for row in charts['monthly_revenue_trend']))

 def test_dashboard_and_outstanding_report_include_excel_billing_flags(self):
  today=timezone.localdate()
  Order.objects.create(
   customer=self.customer,order_date=today,
   lunch_amount=Decimal('50.00'),
   billing_status=Order.BillingStatus.BILLED,
   source_payment_status=Order.SourcePaymentStatus.UNPAID,
   entry_source=Order.Source.IMPORT,
  )
  Order.objects.create(
   customer=self.customer,order_date=today,
   breakfast_amount=Decimal('25.00'),
   billing_status=Order.BillingStatus.BILLED,
   source_payment_status=Order.SourcePaymentStatus.PAID,
   entry_source=Order.Source.IMPORT,
  )
  linked_unpaid_order=Order.objects.create(
   customer=self.customer,order_date=today,
   extra_amount=Decimal('40.00'),
   source_payment_status=Order.SourcePaymentStatus.UNPAID,
   entry_source=Order.Source.IMPORT,
  )
  unbilled_order=Order.objects.create(
   customer=self.customer,order_date=today,
   lunch_amount=Decimal('30.00'),
   source_payment_status=Order.SourcePaymentStatus.UNPAID,
   entry_source=Order.Source.IMPORT,
  )
  finalize_bill(
   customer=self.customer,order_ids=[linked_unpaid_order.id],start_date=today,
   end_date=today,user=self.user,
  )

  dashboard=self.client.get('/api/dashboard/')
  self.assertEqual(dashboard.status_code,200,dashboard.data)
  self.assertEqual(dashboard.data['total_bills_generated'],3)
  self.assertEqual(Decimal(dashboard.data['total_billed_amount']),Decimal('115.00'))
  self.assertEqual(Decimal(dashboard.data['total_excel_paid_amount']),Decimal('25.00'))
  self.assertEqual(dashboard.data['excel_paid_entries'],1)
  self.assertEqual(Decimal(dashboard.data['total_outstanding_amount']),Decimal('90.00'))
  self.assertEqual(dashboard.data['alerts']['unpaid_bills']['count'],2)
  self.assertEqual(
   {row['record_type'] for row in dashboard.data['alerts']['unpaid_bills']['items']},
   {'Invoice','Workbook billed order'},
  )

  report=self.client.get(
   '/api/reports/',
   {'report_type':'outstanding','to_date':today.isoformat()},
  )
  self.assertEqual(report.status_code,200,report.data)
  self.assertEqual(report.data['summary']['unpaid_bills'],2)
  self.assertEqual(Decimal(report.data['summary']['outstanding']),Decimal('90.00'))
  detail_table=next(table for table in report.data['tables'] if table['title']=='Unpaid bill details')
  self.assertEqual(len(detail_table['rows']),2)
  self.assertIn('Workbook billed order',{row['record_type'] for row in detail_table['rows']})

class FinancialWorkflowTests(TestCase):
 def setUp(self):
  self.user=get_user_model().objects.create_user(username='owner',password='StrongPass123!')
  self.customer=Customer.objects.create(name='Rahul',distinguishing_label='GTB')
  self.order=Order.objects.create(customer=self.customer,order_date=date(2026,12,1),breakfast_amount=Decimal('50'),lunch_amount=Decimal('100'))
 def test_preview_does_not_change_billing_status(self):
  self.assertEqual(self.order.billing_status,'NOT_BILLED')
  self.assertEqual(Bill.objects.count(),0)
 def test_invoice_preview_pdf_does_not_create_or_lock_bill(self):
  client=APIClient()
  client.force_authenticate(user=self.user)
  response=client.post('/api/bills/preview/',{
   'customer_id':str(self.customer.id),
   'order_ids':[str(self.order.id)],
   'billing_period_start':'2026-12-01',
   'billing_period_end':'2026-12-31',
   'bill_date':'2026-12-01',
   'customer_name':'Updated customer name',
   'items':[{
    'order_id':str(self.order.id),
    'description':'Edited description',
    'breakfast_amount':'60.00',
    'lunch_amount':'120.00',
    'extra_amount':'0.00',
   }],
  },format='json')

  self.assertEqual(response.status_code,200)
  self.assertEqual(response['Content-Type'],'application/pdf')
  self.assertTrue(response.content.startswith(b'%PDF-'))
  self.assertEqual(Bill.objects.count(),0)
  self.order.refresh_from_db()
  self.assertEqual(self.order.billing_status,Order.BillingStatus.NOT_BILLED)
 def test_customer_summary_report_filters_and_groups_unique_customers(self):
  client=APIClient()
  client.force_authenticate(user=self.user)
  response=client.get('/api/reports/',{
   'report_type':'customer_summary',
   'from_date':'2026-12-01',
   'to_date':'2026-12-31',
   'billing_status':'NOT_BILLED',
   'source_payment_status':'UNKNOWN',
  })

  self.assertEqual(response.status_code,200,response.data)
  table=response.data['tables'][0]
  self.assertEqual(len(table['rows']),1)
  row=table['rows'][0]
  self.assertEqual(row['customer_id'],str(self.customer.id))
  self.assertEqual(row['orders'],1)
  self.assertEqual(Decimal(row['total_amount']),Decimal('150.00'))
  self.assertEqual(Decimal(row['unknown_amount']),Decimal('150.00'))
 def test_customer_orders_report_respects_editor_filters(self):
  client=APIClient()
  client.force_authenticate(user=self.user)
  response=client.get('/api/reports/',{
   'report_type':'customer_orders',
   'customer':str(self.customer.id),
   'from_date':'2026-12-01',
   'to_date':'2026-12-31',
   'billing_status':'NOT_BILLED',
   'source_payment_status':'UNKNOWN',
  })

  self.assertEqual(response.status_code,200,response.data)
  table=response.data['tables'][0]
  self.assertEqual(len(table['rows']),1)
  row=table['rows'][0]
  self.assertEqual(row['order_number'],self.order.order_number)
  self.assertEqual(row['billing_status'],'NOT_BILLED')
  self.assertEqual(row['source_payment_status'],'UNKNOWN')
 def test_finalize_marks_exact_order_billed(self):
  bill=finalize_bill(customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),end_date=date(2026,12,31),user=self.user)
  self.order.refresh_from_db(); self.assertEqual(bill.grand_total,Decimal('150.00')); self.assertEqual(self.order.billing_status,'BILLED')
  with self.assertRaises(ValidationError): finalize_bill(customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),end_date=date(2026,12,31),user=self.user)
 def test_finalize_endpoint_accepts_billing_period_fields_and_returns_pdf(self):
  client=APIClient()
  client.force_authenticate(user=self.user)
  with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
   response=client.post('/api/bills/finalize/',{
    'customer_id':str(self.customer.id),
    'order_ids':[str(self.order.id)],
    'billing_period_start':'2026-12-01',
    'billing_period_end':'2026-12-31',
    'bill_date':'2026-12-01',
   },format='json')
   self.assertEqual(response.status_code,201,response.data)
   bill_id=response.data['id']
   self.assertEqual(response.data['status'],'FINALIZED')
   pdf_generation=client.post(f'/api/bills/{bill_id}/generate-pdf/',{},format='json')
   self.assertEqual(pdf_generation.status_code,200,pdf_generation.data)
   pdf_response=client.get(f'/api/bills/{bill_id}/pdf/')
   try:
    self.assertEqual(pdf_response.status_code,200)
    self.assertEqual(pdf_response['Content-Type'],'application/pdf')
    self.assertTrue(b''.join(pdf_response.streaming_content).startswith(b'%PDF-'))
   finally:
    pdf_response.close()
 def test_invoice_list_search_matches_customer_name_and_customer_code(self):
  bill=finalize_bill(
   customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),
   end_date=date(2026,12,31),user=self.user,
  )
  client=APIClient()
  client.force_authenticate(user=self.user)

  name_response=client.get('/api/bills/',{'search':'Rahul'})
  self.assertEqual(name_response.status_code,200,name_response.data)
  self.assertEqual([item['id'] for item in name_response.data['results']],[str(bill.id)])

  code_response=client.get('/api/bills/',{'search':self.customer.customer_code})
  self.assertEqual(code_response.status_code,200,code_response.data)
  self.assertEqual([item['id'] for item in code_response.data['results']],[str(bill.id)])
  self.assertEqual(code_response.data['results'][0]['customer_code'],self.customer.customer_code)

 def test_bill_payment_action_records_and_allocates_the_received_amount(self):
   bill=finalize_bill(
    customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),
    end_date=date(2026,12,31),user=self.user,
   )
   client=APIClient()
   client.force_authenticate(user=self.user)
   response=client.post(
    f'/api/bills/{bill.id}/record-payment/',
    {'amount':'150.00','payment_date':'2026-12-08','payment_mode':'UPI'},
    format='json',
   )
   self.assertEqual(response.status_code,201,response.data)
   self.assertEqual(response.data['bill']['payment_status'],'PAID')
   payment=Payment.objects.get(pk=response.data['payment']['id'])
   self.assertEqual(payment.amount,Decimal('150.00'))
   allocation=PaymentAllocation.objects.get(payment=payment)
   self.assertEqual(allocation.bill_id,bill.id)
   self.assertEqual(allocation.amount,Decimal('150.00'))

 def test_bill_payment_action_rejects_amount_above_balance_without_creating_payment(self):
   bill=finalize_bill(
    customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),
    end_date=date(2026,12,31),user=self.user,
   )
   client=APIClient()
   client.force_authenticate(user=self.user)
   response=client.post(
    f'/api/bills/{bill.id}/record-payment/',
    {'amount':'150.01','payment_mode':'CASH'},
    format='json',
   )
   self.assertEqual(response.status_code,400,response.data)
   self.assertEqual(Payment.objects.count(),0)

 def test_invoice_summary_uses_only_linked_bill_allocations(self):
  previous_order=Order.objects.create(
   customer=self.customer,
   order_date=date(2026,11,30),
   breakfast_amount=Decimal('40'),
  )
  previous_bill=finalize_bill(
   customer=self.customer,order_ids=[previous_order.id],start_date=date(2026,11,1),
   end_date=date(2026,11,30),bill_date=date(2026,11,30),user=self.user,
  )
  bill=finalize_bill(
   customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),
   end_date=date(2026,12,31),bill_date=date(2026,12,1),user=self.user,
  )
  self.assertEqual(bill_financial_summary(bill)['payment_status'],'UNPAID')
  payment=Payment.objects.create(customer=self.customer,amount=Decimal('240'),payment_mode='UPI')
  allocate_payment(payment=payment,allocations=[
   {'allocation_type':PaymentAllocation.Type.BILL,'bill_id':str(bill.id),'amount':'50'},
   {'allocation_type':PaymentAllocation.Type.ADVANCE,'amount':'70'},
   {'allocation_type':PaymentAllocation.Type.UNALLOCATED,'amount':'120'},
  ],user=self.user)
  partial=bill_financial_summary(bill)
  self.assertEqual(partial['paid_amount'],Decimal('50.00'))
  self.assertEqual(partial['balance_due'],Decimal('100.00'))
  self.assertEqual(partial['previous_outstanding'],previous_bill.grand_total)
  self.assertEqual(partial['total_customer_dues'],Decimal('140.00'))
  self.assertEqual(partial['payment_status'],'PARTIAL')
  final_payment=Payment.objects.create(customer=self.customer,amount=Decimal('100'),payment_mode='CASH')
  allocate_payment(payment=final_payment,allocations=[
   {'allocation_type':PaymentAllocation.Type.BILL,'bill_id':str(bill.id),'amount':'100'},
  ],user=self.user)
  fully_paid=bill_financial_summary(bill)
  self.assertEqual(fully_paid['paid_amount'],bill.grand_total)
  self.assertEqual(fully_paid['balance_due'],Decimal('0.00'))
  self.assertEqual(fully_paid['payment_status'],'PAID')
  same_name_customer=Customer.objects.create(name=self.customer.name)
  other_order=Order.objects.create(
   customer=same_name_customer,order_date=date(2026,12,2),lunch_amount=Decimal('25'),
  )
  other_bill=finalize_bill(
   customer=same_name_customer,order_ids=[other_order.id],start_date=date(2026,12,1),
   end_date=date(2026,12,31),user=self.user,
  )
  self.assertNotEqual(other_bill.customer_id,bill.customer_id)
  self.assertEqual(bill_financial_summary(other_bill)['previous_outstanding'],Decimal('0.00'))

 def test_invoice_pdf_uses_bill_snapshots_and_regeneration_keeps_same_bill(self):
  bill=finalize_bill(
   customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),
   end_date=date(2026,12,31),user=self.user,
  )
  item=BillItem.objects.get(bill=bill)
  original_snapshot=item.breakfast_amount_snapshot
  self.order.breakfast_amount=Decimal('999.00')
  self.order.save()
  with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
   first=build_bill_pdf(bill)
   first_name=first.pdf_file.name
   second=build_bill_pdf(Bill.objects.get(pk=bill.pk))
   self.assertTrue(second.pdf_file.name.endswith(f'{bill.bill_number}.pdf'))
   self.assertEqual(second.status,Bill.Status.FINALIZED)
   self.assertEqual(Bill.objects.count(),1)
   self.assertEqual(BillItem.objects.get(pk=item.pk).breakfast_amount_snapshot,original_snapshot)
   with second.pdf_file.open('rb') as pdf:
    self.assertTrue(pdf.read().startswith(b'%PDF-'))
   self.assertEqual(first_name,second.pdf_file.name)

 def test_invoice_pdf_supports_many_orders_logo_and_missing_customer_contact(self):
  orders=[
   Order.objects.create(
    customer=self.customer,
    order_date=date(2026,10,1)+timedelta(days=index),
    breakfast_amount=Decimal('10.00'),
   )
   for index in range(70)
  ]
  bill=finalize_bill(
   customer=self.customer,order_ids=[order.id for order in orders],
   start_date=date(2026,10,1),end_date=date(2026,12,9),
   bill_date=date(2026,12,9),user=self.user,
  )
  logo_buffer=BytesIO()
  Image.new('RGB',(32,32),(23,107,96)).save(logo_buffer,format='PNG')
  with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
   settings=InvoiceSettings.objects.create(business_name='Tiffin Test')
   settings.logo.save('brand.png',SimpleUploadedFile(
    'brand.png',logo_buffer.getvalue(),content_type='image/png',
   ))
   generated=build_bill_pdf(bill)
   with generated.pdf_file.open('rb') as pdf:
    payload=pdf.read()
   page_count=len(re.findall(rb'/Type\s*/Page\b',payload))
   self.assertGreater(page_count,1)
   self.assertEqual(generated.items.count(),70)
   self.assertFalse(self.customer.phone_number)
   self.assertFalse(self.customer.address)

 def test_invoice_settings_api_saves_business_details_and_logo(self):
  client=APIClient()
  client.force_authenticate(user=self.user)
  with TemporaryDirectory() as media_root, override_settings(MEDIA_ROOT=media_root):
   initial=client.get('/api/invoice-settings/')
   self.assertEqual(initial.status_code,200)
   image=BytesIO()
   Image.new('RGB',(16,16),(20,45,78)).save(image,format='PNG')
   response=client.patch('/api/invoice-settings/',{
    'business_name':'North Tiffin',
    'email':'owner@example.com',
    'theme':'TERRACOTTA',
    'logo':SimpleUploadedFile('logo.png',image.getvalue(),content_type='image/png'),
   },format='multipart')
   self.assertEqual(response.status_code,200,response.data)
   self.assertEqual(response.data['business_name'],'North Tiffin')
   self.assertEqual(response.data['theme'],'TERRACOTTA')
   self.assertTrue(response.data['logo'])
   clear=client.patch('/api/invoice-settings/',{'clear_logo':'true'},format='multipart')
   self.assertEqual(clear.status_code,200,clear.data)
   self.assertFalse(clear.data['logo'])
 def test_payment_cannot_be_overallocated(self):
  payment=Payment.objects.create(customer=self.customer,amount=Decimal('500'),payment_mode='UPI')
  allocate_payment(payment=payment,allocations=[{'allocation_type':'UNALLOCATED','amount':'300'}],user=self.user)
  with self.assertRaises(ValidationError): allocate_payment(payment=payment,allocations=[{'allocation_type':'UNALLOCATED','amount':'300'}],user=self.user)
 def test_bill_payment_customer_must_match(self):
  bill=finalize_bill(customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),end_date=date(2026,12,31),user=self.user)
  other=Customer.objects.create(name='Other')
  payment=Payment.objects.create(customer=other,amount=Decimal('100'))
  with self.assertRaises(ValidationError): allocate_payment(payment=payment,allocations=[{'allocation_type':'BILL_PAYMENT','bill_id':str(bill.id),'amount':'100'}],user=self.user)

class ReportExportTests(TestCase):
 def setUp(self):
  self.user=get_user_model().objects.create_user(username='report-owner',password='StrongPass123!')
  self.customer=Customer.objects.create(name='Report Customer')
  self.order=Order.objects.create(
   customer=self.customer,order_date=date(2026,12,8),breakfast_amount=Decimal('120.00'),
  )
  finalize_bill(
   customer=self.customer,order_ids=[self.order.id],start_date=date(2026,12,1),
   end_date=date(2026,12,31),user=self.user,
  )
  Payment.objects.create(customer=self.customer,payment_date=date(2026,12,8),amount=Decimal('25.00'))
  self.client=APIClient()
  self.client.force_authenticate(user=self.user)

 def test_all_owner_reports_generate_pdf_excel_and_csv(self):
  report_types=(
   'daily','monthly','customers','billing','bill_timeline','payments',
   'outstanding','statement','closing',
  )
  content_types={
   'pdf':'application/pdf',
   'xlsx':'spreadsheetml',
   'csv':'text/csv',
  }
  for report_type in report_types:
   parameters=(
    f'report_type={report_type}&from_date=2026-12-01&to_date=2026-12-31'
    f'&customer={self.customer.id}'
   )
   report=self.client.get(f'/api/reports/?{parameters}')
   self.assertEqual(report.status_code,200,(report_type,report.data))
   for file_format,content_type in content_types.items():
    with self.subTest(report=report_type,format=file_format):
     response=self.client.get(
      f'/api/reports/export/?{parameters}&file_format={file_format}',
     )
     self.assertEqual(response.status_code,200,(report_type,file_format))
     self.assertIn(content_type,response['Content-Type'])
     if file_format=='pdf':
      self.assertTrue(response.content.startswith(b'%PDF-'))

class DemoDataFinancialCalculationTests(SimpleTestCase):
 def test_calculates_outstanding_advance_and_unallocated_separately(self):
  totals=calculate_financial_totals(
   [Decimal('150.00'),Decimal('25.00')],
   [('bill-1',Decimal('100.00'))],
   [('payment-1',Decimal('80.00')),('payment-2',Decimal('50.00'))],
   [
    ('payment-1','bill-1',PaymentAllocation.Type.BILL,Decimal('30.00')),
    ('payment-2',None,PaymentAllocation.Type.ADVANCE,Decimal('20.00')),
    ('payment-2',None,PaymentAllocation.Type.UNALLOCATED,Decimal('10.00')),
   ],
  )
  self.assertEqual(totals,{
   'order_value':Decimal('175.00'),
   'billed_amount':Decimal('100.00'),
   'payments_received':Decimal('130.00'),
   'outstanding_amount':Decimal('70.00'),
   'advance_amount':Decimal('20.00'),
   'unallocated_payments':Decimal('80.00'),
  })

class DemoDataGeneratorTests(TestCase):
 def test_generates_tagged_financial_data_and_clear_replaces_only_demo_data(self):
  real_customer=Customer.objects.create(name='Existing real customer')
  real_order=Order.objects.create(
   customer=real_customer,
   order_date=date(2026,12,1),
   breakfast_amount=Decimal('50.00'),
   remarks='Existing real order',
  )
  output=StringIO()
  with patch.object(SeedDemoDataCommand,'_ensure_safe_database'):
   call_command('seed_demo_data',customers=4,days=30,stdout=output)
  customers=list(Customer.objects.filter(notes__startswith=DEMO_PREFIX))
  orders=list(Order.objects.filter(remarks__startswith=DEMO_PREFIX))
  payments=list(Payment.objects.filter(remarks__startswith=DEMO_PREFIX))
  bills=list(Bill.objects.filter(
   status=Bill.Status.FINALIZED,
   events__reason__startswith=DEMO_PREFIX,
  ).distinct())
  self.assertEqual(len(customers),4)
  self.assertEqual(len({customer.name for customer in customers}),4)
  self.assertEqual(len({customer.customer_code for customer in customers}),4)
  self.assertGreaterEqual(len(orders),50)
  self.assertLessEqual(len(orders),80)
  self.assertGreaterEqual(len(bills),3)
  self.assertTrue(any(order.billing_status==Order.BillingStatus.NOT_BILLED for order in orders))
  self.assertTrue(any(order.billing_status==Order.BillingStatus.BILLED for order in orders))
  self.assertTrue(all(
   order.billing_status!=Order.BillingStatus.BILLED
   or order.bill_items.filter(bill__status=Bill.Status.FINALIZED).exists()
   for order in orders
  ))
  self.assertTrue(all(
   OrderEvent.objects.filter(order=order,reason__startswith=DEMO_PREFIX).exists()
   for order in orders
  ))
  first_day=timezone.localdate()-timedelta(days=29)
  self.assertTrue(all(first_day<=order.order_date<=timezone.localdate() for order in orders))
  self.assertEqual(set(Payment.objects.filter(
   remarks__startswith=DEMO_PREFIX,
  ).values_list('payment_mode',flat=True)),set(Payment.Mode.values))
  self.assertTrue(all(payment.allocated_amount<=payment.amount for payment in payments))

  totals=calculate_financial_totals(
   [order.total for order in orders],
   [(bill.id,bill.grand_total) for bill in bills],
   [(payment.id,payment.amount) for payment in payments],
   list(PaymentAllocation.objects.filter(
    payment__in=payments,
   ).values_list('payment_id','bill_id','allocation_type','amount')),
  )
  self.assertGreater(totals['order_value'],totals['billed_amount'])
  self.assertGreater(totals['outstanding_amount'],Decimal('0.00'))
  self.assertGreater(totals['advance_amount'],Decimal('0.00'))
  self.assertGreater(totals['unallocated_payments'],Decimal('0.00'))
  self.assertIn(f"Total order value: {totals['order_value']:.2f}",output.getvalue())
  self.assertIn(f"Total billed amount: {totals['billed_amount']:.2f}",output.getvalue())
  self.assertIn(f"Total payments received: {totals['payments_received']:.2f}",output.getvalue())
  self.assertIn(f"Total outstanding amount: {totals['outstanding_amount']:.2f}",output.getvalue())
  self.assertIn(f"Total advance amount: {totals['advance_amount']:.2f}",output.getvalue())
  self.assertIn(f"Total unallocated payments: {totals['unallocated_payments']:.2f}",output.getvalue())
  self.assertTrue(any(
   Decimal('0.00') < bill.grand_total - sum(
    (allocation.amount for allocation in bill.allocations.filter(
     allocation_type=PaymentAllocation.Type.BILL,
    )),
    Decimal('0.00'),
   ) < bill.grand_total
   for bill in bills
  ))
  outstanding_report=build_report_data('outstanding',{
   'to_date':timezone.localdate().isoformat(),
  })
  customer_due_rows=outstanding_report['tables'][0]['rows']
  unpaid_bill_rows=outstanding_report['tables'][1]['rows']
  self.assertTrue(all(row['outstanding']>0 for row in customer_due_rows))
  self.assertTrue(all(row['balance_due']>0 for row in unpaid_bill_rows))
  self.assertIn('phone_number',customer_due_rows[0])
  self.assertIn('address',unpaid_bill_rows[0])

  previous_customer_ids={customer.id for customer in customers}
  with self.assertRaises(CommandError):
   with patch.object(SeedDemoDataCommand,'_ensure_safe_database'):
    call_command('seed_demo_data',customers=4,days=30,stdout=StringIO())
  with patch('builtins.input',return_value='no'):
   with self.assertRaises(CommandError):
    with patch.object(SeedDemoDataCommand,'_ensure_safe_database'):
     call_command('seed_demo_data','--clear',customers=4,days=30,stdout=StringIO())
  self.assertTrue(Customer.objects.filter(pk=real_customer.id).exists())
  self.assertTrue(Order.objects.filter(pk=real_order.id).exists())
  protected_order=Order.objects.create(
   customer=customers[0],
   order_date=date(2026,12,2),
   breakfast_amount=Decimal('65.00'),
   remarks='Created after demo generation',
  )
  with patch('builtins.input',return_value='CLEAR DEMO DATA'):
   with self.assertRaises(CommandError):
    with patch.object(SeedDemoDataCommand,'_ensure_safe_database'):
     call_command('seed_demo_data','--clear',customers=4,days=30,stdout=StringIO())
  self.assertTrue(Order.objects.filter(pk=protected_order.id).exists())
  protected_order.delete()
  with patch('builtins.input',return_value='CLEAR DEMO DATA'):
   with patch.object(SeedDemoDataCommand,'_ensure_safe_database'):
    call_command('seed_demo_data','--clear',customers=4,days=30,stdout=StringIO())
  self.assertFalse(Customer.objects.filter(pk__in=previous_customer_ids).exists())
  self.assertTrue(Customer.objects.filter(pk=real_customer.id).exists())
  self.assertTrue(Order.objects.filter(pk=real_order.id).exists())
  self.assertEqual(Customer.objects.filter(notes__startswith=DEMO_PREFIX).count(),4)
  self.assertGreaterEqual(Order.objects.filter(remarks__startswith=DEMO_PREFIX).count(),50)

class DemoDataSafetyTests(SimpleTestCase):
 @override_settings(DEBUG=False)
 def test_refuses_non_debug_database_configuration(self):
  with self.assertRaises(CommandError):
   SeedDemoDataCommand()._ensure_safe_database()

 @override_settings(DEBUG=True)
 @patch('apps.core.management.commands.seed_demo_data.connection')
 def test_refuses_remote_database_host(self,database):
  database.settings_dict={'HOST':'db.example.com','NAME':'tiffin_local'}
  database.vendor='postgresql'
  with self.assertRaises(CommandError):
   SeedDemoDataCommand()._ensure_safe_database()

 @override_settings(DEBUG=True)
 @patch('apps.core.management.commands.seed_demo_data.connection')
 def test_refuses_production_database_name(self,database):
  database.settings_dict={'HOST':'localhost','NAME':'tiffin_prod_db'}
  database.vendor='postgresql'
  with self.assertRaises(CommandError):
   SeedDemoDataCommand()._ensure_safe_database()
