import json
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from openpyxl import load_workbook
from apps.core.models import Customer, Order, LegacyFinancialRecord, ImportBatch, ImportError
from openpyxl.utils.exceptions import InvalidFileException
from zipfile import BadZipFile

def json_default(value):
    if isinstance(value,(datetime,date)):
        return value.isoformat()
    return str(value)

class Command(BaseCommand):
    help='Import historical tiffin workbook data. Defaults to dry-run; pass --commit to write.'
    def add_arguments(self,parser):
        parser.add_argument('workbook'); parser.add_argument('--commit',action='store_true'); parser.add_argument('--create-customers',action='store_true')
        parser.add_argument('--allow-duplicates',action='store_true')
        parser.add_argument('--daily-orders-only',action='store_true'); parser.add_argument('--created-by')
    def handle(self,*args,**opts):
        path=Path(opts['workbook'])
        if not path.exists(): raise CommandError(f'File not found: {path}')
        try:
            wb=load_workbook(path,data_only=True,read_only=True)
        except (BadZipFile,InvalidFileException) as error:
            raise CommandError('File is not a valid XLSX workbook.') from error
        if 'Daily Orders' not in wb.sheetnames:
            wb.close()
            raise CommandError('Workbook does not contain Daily Orders sheet.')
        orders=[]; errors=[]; status_errors=[]; customer_names=set()
        ws=wb['Daily Orders']
        for rownum,row in enumerate(ws.iter_rows(min_row=2,values_only=True),start=2):
            vals=list(row[:8]);
            vals.extend([None]*(8-len(vals)))
            if not vals or not vals[0] and not vals[1]: continue
            d,name,b,l,e,remarks,bill_status,paid_status=vals[:8]
            if not d or not name: errors.append(('Daily Orders',rownum,'Missing date or customer',vals)); continue
            if isinstance(d,datetime): d=d.date()
            if not isinstance(d,date): errors.append(('Daily Orders',rownum,'Invalid date',vals)); continue
            try: amounts=[Decimal(str(x or 0)) for x in (b,l,e)]
            except InvalidOperation: errors.append(('Daily Orders',rownum,'Invalid amount',vals)); continue
            if any(x<0 for x in amounts): errors.append(('Daily Orders',rownum,'Amounts must be non-negative',vals)); continue
            bill_value=str(bill_status or '').strip().upper().replace('_',' ')
            if bill_value=='BILLED':
                billing_status=Order.BillingStatus.BILLED
            elif bill_value=='NOT BILLED':
                billing_status=Order.BillingStatus.NOT_BILLED
            else:
                billing_status=Order.BillingStatus.NOT_BILLED
                reason='Missing BILL PREPARED status; treated as NOT BILLED.' if not bill_value else f'Unknown BILL PREPARED status "{bill_value}"; treated as NOT BILLED.'
                status_errors.append((rownum,reason,vals))
            paid_value=str(paid_status or '').strip().upper()
            if paid_value in (Order.SourcePaymentStatus.PAID,Order.SourcePaymentStatus.UNPAID):
                source_payment_status=paid_value
            else:
                source_payment_status=Order.SourcePaymentStatus.UNKNOWN
                reason='Missing PAID status; stored as UNKNOWN.' if not paid_value else f'Unknown PAID status "{paid_value}"; stored as UNKNOWN.'
                status_errors.append((rownum,reason,vals))
            name=str(name).strip(); customer_names.add(name)
            orders.append((rownum,d,name,amounts,str(remarks or ''),billing_status,source_payment_status))
        bill_rows=[]
        if not opts['daily_orders_only'] and 'Bill Prepared' in wb.sheetnames:
            for rn,row in enumerate(wb['Bill Prepared'].iter_rows(min_row=2,values_only=True),2):
                vals=list(row[:6]);
                if len(vals)>=5 and vals[0] and vals[4] not in (None,''):
                    bill_rows.append((rn,str(vals[0]).strip(),vals[1],vals[2],vals[3],vals[4],str(vals[5] or '') if len(vals)>5 else '',vals))
        payment_rows=[]
        if not opts['daily_orders_only'] and 'Payment Marking' in wb.sheetnames:
            for rn,row in enumerate(wb['Payment Marking'].iter_rows(min_row=2,values_only=True),2):
                vals=list(row[:6]);
                if len(vals)>=5 and vals[0] and vals[4] not in (None,''):
                    payment_rows.append((rn,str(vals[0]).strip(),vals[1],vals[2],vals[3],vals[4],str(vals[5] or '') if len(vals)>5 else '',vals))
        wb.close()
        summary={'sheets':wb.sheetnames,'valid_daily_orders':len(orders),'invalid_daily_orders':len(errors),'unique_customer_names_in_orders':len(customer_names),'legacy_bill_rows':len(bill_rows),'legacy_payment_rows':len(payment_rows),'allow_duplicates':opts['allow_duplicates'],'mode':'COMMIT' if opts['commit'] else 'DRY_RUN'}
        self.stdout.write(json.dumps(summary,indent=2,default=str))
        if not opts['commit']: self.stdout.write(self.style.WARNING('Dry run only. Re-run with --commit after reviewing the report.')); return
        batch=ImportBatch.objects.create(filename=path.name,status='PROCESSING',summary=summary,created_by_id=opts.get('created_by'))
        for sheet,rn,msg,vals in errors:
            source_values=json.loads(json.dumps(vals,default=json_default))
            ImportError.objects.create(batch=batch,sheet_name=sheet,source_row=rn,error_message=msg,source_data={'values':source_values})
        for rn,msg,vals in status_errors:
            source_values=json.loads(json.dumps(vals,default=json_default))
            ImportError.objects.create(batch=batch,sheet_name='Daily Orders',source_row=rn,error_message=msg,source_data={'values':source_values})
        customer_map={}
        for name in customer_names:
            matches=Customer.objects.filter(name__iexact=name)
            if matches.count()==1: customer_map[name]=matches.first(); continue
            if matches.count()>1: continue
            if opts['create_customers']: customer_map[name]=Customer.objects.create(name=name)
        imported=0; updated_imported=0; duplicate_skipped=0
        billed_imported=0; not_billed_imported=0; paid_imported=0; unpaid_imported=0; unknown_payment_imported=0
        for rn,d,name,amounts,remarks,billing_status,source_payment_status in orders:
            customer=customer_map.get(name)
            if not customer:
                ImportError.objects.create(batch=batch,sheet_name='Daily Orders',source_row=rn,error_message='Customer mapping unresolved; no order imported.',source_data={'customer_name':name,'date':str(d),'amounts':[str(x) for x in amounts]}); continue
            existing=None
            if not opts['allow_duplicates']:
                existing=Order.objects.filter(customer=customer,order_date=d,breakfast_amount=amounts[0],lunch_amount=amounts[1],extra_amount=amounts[2],remarks=remarks).first()
            if existing:
                if existing.entry_source==Order.Source.IMPORT and not existing.bill_items.exists():
                    if existing.billing_status!=billing_status or existing.source_payment_status!=source_payment_status:
                        existing.billing_status=billing_status
                        existing.source_payment_status=source_payment_status
                        existing.updated_by_id=opts.get('created_by')
                        existing.save(update_fields=['billing_status','source_payment_status','updated_by','updated_at','version'])
                        updated_imported+=1
                    duplicate_skipped+=1
                    continue
                ImportError.objects.create(batch=batch,sheet_name='Daily Orders',source_row=rn,error_message='Possible duplicate; skipped.',source_data={'customer_name':name,'date':str(d)}); continue
            Order.objects.create(customer=customer,order_date=d,breakfast_amount=amounts[0],lunch_amount=amounts[1],extra_amount=amounts[2],remarks=remarks,billing_status=billing_status,source_payment_status=source_payment_status,entry_source='IMPORT',created_by_id=opts.get('created_by')); imported+=1
            if billing_status==Order.BillingStatus.BILLED: billed_imported+=1
            else: not_billed_imported+=1
            if source_payment_status==Order.SourcePaymentStatus.PAID: paid_imported+=1
            elif source_payment_status==Order.SourcePaymentStatus.UNPAID: unpaid_imported+=1
            else: unknown_payment_imported+=1
        def as_date(v): return v.date() if isinstance(v,datetime) else v if isinstance(v,date) else None
        legacy_count=0
        for rn,name,start,end,txdate,amount,remarks,raw in bill_rows:
            try: amt=Decimal(str(amount))
            except InvalidOperation: continue
            LegacyFinancialRecord.objects.get_or_create(source_sheet='Bill Prepared',source_row=rn,record_type='BILL',defaults={'customer':customer_map.get(name),'customer_name_raw':name,'period_start':as_date(start),'period_end':as_date(end),'transaction_date':as_date(txdate),'amount':amt,'remarks':remarks,'raw_data':{'values':[str(x) for x in raw]}}); legacy_count+=1
        for rn,name,start,end,txdate,amount,remarks,raw in payment_rows:
            try: amt=Decimal(str(amount))
            except InvalidOperation: continue
            if amt<=0: continue
            LegacyFinancialRecord.objects.get_or_create(source_sheet='Payment Marking',source_row=rn,record_type='PAYMENT',defaults={'customer':customer_map.get(name),'customer_name_raw':name,'period_start':as_date(start),'period_end':as_date(end),'transaction_date':as_date(txdate),'amount':amt,'remarks':remarks,'raw_data':{'values':[str(x) for x in raw]}}); legacy_count+=1
        import_error_count=ImportError.objects.filter(batch=batch).count()
        summary.update({'imported_orders':imported,'updated_imported_orders':updated_imported,'duplicate_imported_orders_skipped':duplicate_skipped,'imported_billed_orders':billed_imported,'imported_not_billed_orders':not_billed_imported,'imported_paid_orders':paid_imported,'imported_unpaid_orders':unpaid_imported,'imported_unknown_payment_status_orders':unknown_payment_imported,'legacy_financial_records_preserved':legacy_count,'errors':len(errors),'import_errors':import_error_count})
        batch.status='COMPLETED_WITH_REVIEW' if import_error_count else 'COMPLETED'; batch.summary=summary; batch.save()
        self.stdout.write(self.style.SUCCESS(json.dumps(summary,indent=2,default=str)))
