# Database schema

The Django models in `backend/apps/core/models.py` define the PostgreSQL schema. Business entities use UUID primary keys; human-readable codes are separate unique fields.

Tables: Customer, Order, OrderEvent, Bill, BillItem, BillEvent, Payment, PaymentAllocation, AccountAdjustment, DailyReconciliation, AuditLog, ImportBatch, ImportError, SyncJob, SyncConflict and LegacyFinancialRecord.

Amounts use `DecimalField(max_digits=12, decimal_places=2)`. Orders and payments have non-negative/positive database checks. Bill items have a unique order reference, preventing an order from appearing in multiple bills, including competing drafts. This conservative invariant avoids draft collisions; a discarded draft must have its items removed by a controlled service before the order can be selected again.

For production, generate and commit Django migrations (`python manage.py makemigrations core`) and review them before applying. Never use `--fake` to bypass schema errors.
