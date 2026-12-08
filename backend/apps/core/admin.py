from django.contrib import admin
from .models import Customer, Order, Bill, BillItem, Payment, PaymentAllocation, DailyReconciliation, AuditLog, AccountAdjustment
admin.site.register([Customer,Order,Bill,BillItem,Payment,PaymentAllocation,DailyReconciliation,AuditLog,AccountAdjustment])
