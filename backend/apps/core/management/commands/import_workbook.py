import json
from datetime import datetime, date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from django.core.management.base import BaseCommand, CommandError
from openpyxl import load_workbook
from apps.core.models import Customer, Order, LegacyFinancialRecord, ImportBatch, ImportError

class Command(BaseCommand):
    help='Import historical tiffin workbook data. Defaults to dry-run; pass --commit to write.'
    def add_arguments(self,parser):
        parser.add_argument('workbook'); parser.add_argument('--commit',action='store_true'); parser.add_argument('--create-customers',action='store_true')
    def handle(self,*args,**opts):
        path=Path(opts['workbook'])
        if not path.exists(): raise CommandError(f'File not found: {path}')
        wb=load_workbook(path,data_only=True,read_only=True)
        if 'Daily Orders' not in wb.sheetnames: raise CommandError('Workbook does not contain Daily Orders sheet.')
        orders=[]; errors=[]; customer_names=set()
        ws=wb['Daily Orders']
        for rownum,row in enumerate(ws.iter_rows(min_row=2,values_only=True),start=2):
            vals=list(row[:8]);
            if not vals or not vals[0] and not vals[1]: continue
            d,name,b,l,e,remarks=vals[:6]
            if not d or not name: errors.append(('Daily Orders',rownum,'Missing date or customer',vals)); continue
            if isinstance(d,datetime): d=d.date()
            if not isinstance(d,date): errors.append(('Daily Orders',rownum,'Invalid date',vals)); continue
            try: amounts=[Decimal(str(x or 0)) for x in (b,l,e)]
            except InvalidOperation: errors.append(('Daily Orders',rownum,'Invalid amount',vals)); continue
            if any(x<0 for x in amounts) or sum(amounts)<=0: errors.append(('Daily Orders',rownum,'Amounts must be non-negative and total greater than zero',vals)); continue
            name=str(name).strip(); customer_names.add(name); orders.append((rownum,d,name,amounts,str(remarks or '')))
        bill_rows=[]
        if 'Bill Prepared' in wb.sheetnames:
            for rn,row in enumerate(wb['Bill Prepared'].iter_rows(min_row=2,values_only=True),2):
                vals=list(row[:6]);
                if len(vals)>=5 and vals[0] and vals[4] not in (None,''):
                    bill_rows.append((rn,str(vals[0]).strip(),vals[1],vals[2],vals[3],vals[4],str(vals[5] or '') if len(vals)>5 else '',vals))
        payment_rows=[]
        if 'Payment Marking' in wb.sheetnames:
            for rn,row in enumerate(wb['Payment Marking'].iter_rows(min_row=2,values_only=True),2):
                vals=list(row[:6]);
                if len(vals)>=5 and vals[0] and vals[4] not in (None,''):
                    payment_rows.append((rn,str(vals[0]).strip(),vals[1],vals[2],vals[3],vals[4],str(vals[5] or '') if len(vals)>5 else '',vals))
        summary={'sheets':wb.sheetnames,'valid_daily_orders':len(orders),'invalid_daily_orders':len(errors),'unique_customer_names_in_orders':len(customer_names),'legacy_bill_rows':len(bill_rows),'legacy_payment_rows':len(payment_rows),'mode':'COMMIT' if opts['commit'] else 'DRY_RUN'}
        self.stdout.write(json.dumps(summary,indent=2,default=str))
        if not opts['commit']: self.stdout.write(self.style.WARNING('Dry run only. Re-run with --commit after reviewing the report.')); return
        batch=ImportBatch.objects.create(filename=path.name,status='PROCESSING',summary=summary)
        for sheet,rn,msg,vals in errors: ImportError.objects.create(batch=batch,sheet_name=sheet,source_row=rn,error_message=msg,source_data={'values':list(vals)})
        customer_map={}
        for name in customer_names:
            matches=Customer.objects.filter(name__iexact=name)
            if matches.count()==1: customer_map[name]=matches.first(); continue
            if matches.count()>1: continue
            if opts['create_customers']: customer_map[name]=Customer.objects.create(name=name)
        imported=0
        for rn,d,name,amounts,remarks in orders:
            customer=customer_map.get(name)
            if not customer:
                ImportError.objects.create(batch=batch,sheet_name='Daily Orders',source_row=rn,error_message='Customer mapping unresolved; no order imported.',source_data={'customer_name':name,'date':str(d),'amounts':[str(x) for x in amounts]}); continue
            exists=Order.objects.filter(customer=customer,order_date=d,breakfast_amount=amounts[0],lunch_amount=amounts[1],extra_amount=amounts[2],remarks=remarks).exists()
            if exists:
                ImportError.objects.create(batch=batch,sheet_name='Daily Orders',source_row=rn,error_message='Possible duplicate; skipped.',source_data={'customer_name':name,'date':str(d)}); continue
            Order.objects.create(customer=customer,order_date=d,breakfast_amount=amounts[0],lunch_amount=amounts[1],extra_amount=amounts[2],remarks=remarks,entry_source='IMPORT'); imported+=1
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
        summary.update({'imported_orders':imported,'legacy_financial_records_preserved':legacy_count,'errors':len(errors)})
        batch.status='COMPLETED_WITH_REVIEW' if ImportError.objects.filter(batch=batch).exists() else 'COMPLETED'; batch.summary=summary; batch.save()
        self.stdout.write(self.style.SUCCESS(json.dumps(summary,indent=2,default=str)))
