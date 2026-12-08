# User guide

1. Create the owner account with `python manage.py createsuperuser`.
2. Sign in to the React app.
3. Create customer records first; distinguish similar names using the label field.
4. Add daily orders and verify their date/customer/amounts.
5. Review `/api/bills/unbilled/` before finalizing a bill.
6. Finalize only the exact order IDs reviewed by the owner.
7. Record payments separately and allocate them manually.
8. Review customer statements and reports.
9. Back up PostgreSQL and media regularly.
