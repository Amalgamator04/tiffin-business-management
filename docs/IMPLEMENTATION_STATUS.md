# Implementation status at handoff

## Included in this workspace

- Separate React + TypeScript + Vite frontend and Django REST backend.
- PostgreSQL local development configuration.
- Customer, order, bill, bill-item, payment, allocation, reconciliation, audit, import, sync-job/conflict and legacy financial models.
- JWT authentication endpoints, public user registration and Django admin.
- Customer/order/bill/payment/reconciliation REST endpoints.
- Transactional bill finalization with order row locks and exact order-ID linking.
- Manual payment allocation validation and customer/bill ownership checks.
- Bill PDF generation and regeneration from bill-item snapshots.
- Dashboard and order summary endpoints.
- XLSX dry-run/commit import command preserving ambiguous old bills/payments as unverified legacy facts.
- Initial React dashboard, customer/order/billing/payment/report/settings screens.
- Backend financial workflow tests and operational documentation.

## Not yet complete / not verified

This is an initial runnable project foundation, not a certified production release. Django checks, PostgreSQL connectivity and local schema setup have been verified, and the frontend production build passes. The full automated Django test suite is not yet verified: the unmigrated core app causes Django's test database setup to create core tables before the built-in auth tables they reference.

The following need completion before real business use:

- Generate and review formal initial Django migrations. The current local setup applies built-in migrations and creates the unmigrated app tables with `migrate --run-syncdb`.
- Complete the React customer creation, grouped bill preview/finalization and payment allocation user interfaces.
- Complete ledger-based statement with running balance, outstanding ageing and advance-credit application semantics.
- Complete controlled bill cancellation/correction and payment reversal services.
- Complete granular owner/operator/reviewer role matrix and endpoint permissions.
- Complete Google Sheets API adapter, Apps Script inbound webhook, OAuth/service-account configuration, outbox worker and conflict resolution UI. The current sync tables are groundwork only.
- Add PDF statement/report exports, CSV/XLSX exports and batch PDF ZIP generation.
- Add a full import review UI, historical reconciliation and source workbook acceptance checks.
- Add PostgreSQL concurrency, frontend and Playwright end-to-end tests.
- Verify backup/restore and production deployment.

Do not import the workbook into a live production database until the dry-run report is reviewed and historical bill/payment links have been reconciled.
