# Architecture

React/Vite is an independently deployed SPA. It calls the Django REST API over HTTP. Django owns validation and business rules. PostgreSQL is authoritative. External integrations are server-side adapters and must never mutate financial records outside Django services.

## Transaction boundaries

Bill finalization uses `transaction.atomic()` and `select_for_update()` on selected order rows. It rechecks ownership, active state, billing status and date range, snapshots amounts in bill items, creates a unique bill, updates only selected orders, and writes an audit event.

Payment allocation locks the payment row, computes the existing allocation total, validates the remaining amount, validates bill/customer ownership, and creates allocation rows atomically.

## Core entities

Customer 1—many Orders, Bills, Payments, Adjustments. Bill 1—many BillItems. Order is linked to at most one BillItem. Payment 1—many PaymentAllocations. DailyReconciliation is unique per date. LegacyFinancialRecord preserves unverified source facts.
