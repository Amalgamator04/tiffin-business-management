# Numericals and terminology

This guide explains what the numbers and status terms in TiffinDesk mean as the app currently calculates them. Amounts are in Indian rupees (₹) unless noted. Values depend on the selected dates and the records currently in the database.

## The two kinds of billing data

The app keeps workbook flags separate from invoices and payments recorded in TiffinDesk:

- **Workbook bill flag (Daily Orders column G):** `BILLED` or `NOT BILLED`. This is copied to the order's billing status.
- **Workbook paid flag (Daily Orders column H):** `PAID`, `UNPAID`, or `UNKNOWN`. This is copied to the order's source payment status. It is a workbook-reported flag, not a payment transaction.
- **App invoice:** A finalized bill created in TiffinDesk from selected orders. It has a bill number and bill items.
- **App payment:** Money recorded in TiffinDesk. Its amount affects an invoice only when an active payment allocation links it to that finalized invoice.

Therefore, a workbook row marked `BILLED` does not by itself create an app invoice, and a workbook row marked `PAID` does not by itself create a payment or mark an app invoice paid. The workbook's G/H statuses do not contain a `PARTIAL` value.

## Basic arithmetic

| Term | Calculation |
| --- | --- |
| **Order total / order value** | Breakfast amount + lunch amount + extra amount |
| **Daily sales** | Sum of the totals of active orders in the selected day or date range |
| **Invoice subtotal** | Sum of the saved line totals for the orders selected for that invoice |
| **Invoice grand total** | Current finalization sets this equal to the subtotal; the adjustment total starts at ₹0.00 |
| **Paid on an app invoice** | Sum of active `BILL_PAYMENT` allocations linked to that finalized invoice, as of the selected date |
| **Invoice balance due** | `max(₹0.00, invoice grand total - paid on that invoice)` |
| **Average order value** | Sales total ÷ order count for that report group; zero-value orders still count as orders |

**Example:** An order with ₹50 breakfast, ₹100 lunch, and ₹10 extras has a total of ₹160. If an app invoice for ₹500 has ₹200 in linked bill-payment allocations, its status is `PARTIAL`, paid is ₹200, and balance due is ₹300.

## Invoice payment statuses

These statuses describe **app invoices**, based on linked bill-payment allocations. Advance credits and unallocated receipts do not count as money paid on a particular invoice.

| Status | Rule |
| --- | --- |
| **UNPAID** | No active bill-payment allocation is linked to the invoice |
| **PARTIAL** | Linked payments are greater than zero but less than the invoice total |
| **PAID** | Linked payments meet or exceed the invoice total; balance due is clamped to zero |

One payment can be split among multiple invoices. Allocations cannot exceed the payment amount, and an invoice allocation must belong to the same customer as the payment. Payments are not auto-allocated.

The **Invoices** table and its Paid / Partially paid / Unpaid filter use app invoices and their linked app payment allocations. Workbook G/H flags do not populate this table or those invoice statuses.

## Dashboard numbers

Dashboard totals include active records unless a row below says otherwise. They are all-time totals, not just the current month.

| Dashboard label | Meaning |
| --- | --- |
| **Total orders** | Count of active daily order rows |
| **Total customers** | Count of active customer records |
| **Total sales / order value** | Sum of breakfast + lunch + extras for all active orders, whether billed or unbilled |
| **Breakfast / lunch / extra revenue** | Sum of that category across active orders |
| **Bills generated (G)** | Count of active order rows marked `BILLED` in the workbook/app order status |
| **Amount shown with Bills generated** | Sum of the daily order totals for those `BILLED` rows. It is not necessarily the sum of app invoice totals |
| **Paid amount (H)** | Sum of active order totals whose workbook source payment status is `PAID`; the accompanying entry count is the number of such rows |
| **Outstanding amount** | Open app-invoice balances plus full totals of eligible workbook rows marked `BILLED` and `UNPAID` |
| **Unbilled orders / amount** | Count and total of active orders marked `NOT_BILLED` |
| **Total payments received** | Sum of all active app payment records; it is not limited to amounts allocated to invoices |
| **Advance payments** | Active `ADVANCE_CREDIT` allocations |
| **Unallocated payments** | Explicit `UNALLOCATED` allocations plus the remaining amount of active payments that has not been allocated |

For the workbook portion of **Outstanding amount**, an order is eligible when it is active, marked `BILLED` and `UNPAID`, dated on or before today, and is not already attached to a finalized app invoice. Its full order total is counted as due; the workbook flag does not provide an app payment amount.

### Dashboard charts and alerts

- **Daily sales trend:** Active orders grouped by order date for today and the previous 29 days; sales are the sum of the three order categories.
- **Monthly revenue trend:** Active orders grouped by month for the current month and the previous 11 months; the chart breaks sales into breakfast, lunch, and extras.
- **Breakfast vs lunch vs extra:** All-time category totals from active orders.
- **Top 10 customers:** Customers ordered by the sum of their active order totals.
- **Billed vs unbilled orders:** Counts of active order rows grouped by `BILLED` and `NOT_BILLED`; these are order statuses, not invoice-record counts.
- **Customers with pending dues:** Number of distinct customers with a positive app invoice balance or eligible workbook `BILLED`/`UNPAID` order total. The amount is the sum of those dues.
- **Unpaid bills:** Count and amount of positive-balance app invoices plus eligible workbook `BILLED`/`UNPAID` rows.
- **Orders not yet billed / Bills pending generation:** Both use the count and total of active `NOT_BILLED` orders. An unbilled order is not yet a finalized receivable.
- **Daily order count mismatches:** Pending daily reconciliation records whose stored difference is non-zero. The alert shows up to 10 records.
- **Unallocated payments alert:** Count of active payment records with an unallocated allocation or remaining unallocated amount; its amount is the unallocated total.
- **Unresolved adjustments:** Count of adjustments whose status is not `ACTIVE`, `CANCELLED`, `RESOLVED`, or `POSTED`.

The dashboard's monthly payments-vs-outstanding chart uses app records: monthly payments received are grouped by payment date, while outstanding is carried forward from finalized app bills minus their linked allocations. It does not include workbook-only unpaid rows in that chart.

## Billing and customer summaries

- **Order entries** count active daily order rows for the customer and selected order-date range.
- **Billed / Not billed** count rows by their billing status.
- **Billed amount / Not billed amount** sum order totals for rows in each status.
- **PAID (Excel) / UNPAID (Excel) / Unknown** count rows by their workbook source payment status. These counts do not represent app invoices or allocated payments.
- **Unbilled amount** is the sum of order totals still marked `NOT_BILLED`.
- Only active `NOT_BILLED` rows can be edited or selected for a new app invoice. Finalization checks the exact selected order IDs, customer, date range, and positive total.

## Unpaid Bills and ageing

The Unpaid Bills page combines two record types:

1. **Invoice:** A finalized app invoice with a positive balance due. Paid and due amounts come from active allocations linked to that invoice.
2. **Workbook billed order:** An active order marked `BILLED` and `UNPAID` in the workbook, unless it is already attached to a finalized app invoice. The workbook row's paid amount is treated as ₹0.00 for this separate record and its balance due is the full order total.

The page's **Total outstanding** adds the visible detail rows after applying the customer search. **Open bills / Excel rows** counts those visible detail rows, not customers.

Ageing is calculated from each invoice's bill date or each workbook order's order date to the selected **Outstanding as of** date:

| Age bucket | Days old |
| --- | --- |
| 0–30 days | 0 through 30 |
| 31–60 days | 31 through 60 |
| 61–89 days | 61 through 89 |
| 90+ days | 90 or more |

The customer table's age buckets sum positive due amounts in each range. They are not counts of bills.

## Reports

Report date filters are applied to the date relevant to each record: order date for orders, bill date for invoices, payment date for payments, and reconciliation date for reconciliations. The customer filter uses the customer's permanent ID.

| Report | Main calculations |
| --- | --- |
| **Daily Business Report** | By order date: order count, distinct customer count, category totals, total sales, and counts of `BILLED` and `NOT_BILLED` order rows |
| **Monthly Sales Report** | By order month: order count, category totals, sales, and average order value. With a start date, it can compare selected sales with the immediately preceding period of the same length |
| **Customer-wise Report** | Per active customer: active order count/value and finalized app invoice count/amount in the selected period |
| **Billing Report** | Finalized app invoices and their paid/due amounts and payment statuses; when status is `All` or `Not yet billed`, also lists active unbilled order rows |
| **Bill Payment Timeline** | Finalized app invoices with payment status, last linked payment date, balance due, and days outstanding; it does not add unbilled orders |
| **Payment Collection Report** | Active payments by payment date: count and amount received, allocated amount, and unallocated amount |
| **Outstanding Report** | Customer balances as of the report end date, age buckets, advance and unallocated amounts, plus details for open app invoices and eligible workbook unpaid rows |
| **Customer Account Statement** | Running balance from finalized app bills, allocations, and active account adjustments; daily orders appear as memo rows and do not change the balance |
| **Month Closing Report** | Period order count/sales, finalized app invoices, unbilled order amount, payments received, outstanding as of period end, advances, unallocated funds, and non-zero reconciliation differences |

### Report-specific notes

- In the **Billing Report**, `UNPAID` and `PARTIAL` counts refer to app invoices. `Not yet billed` rows are orders, not invoices.
- In the **Payment Collection Report**, allocated includes bill-payment and advance-credit allocations. Unallocated includes explicit unallocated allocations and the remaining unassigned part of a payment.
- In the **Outstanding Report**, the customer-level outstanding value is the total open balance as of the report end date, even if a narrower start date is selected. `Current bills` and `Paid (Excel)` are period figures; the unpaid-detail table is restricted to the selected date range.
- In the **Customer Account Statement**, bills are debits; bill payments and advance credits are credits; credit adjustments are credits; debit adjustments are debits. Unallocated receipts are listed but do not reduce the balance. Daily orders show order value as memo information only.
- In the **Month Closing Report**, payments received are grouped by payment date, while outstanding is the full account outstanding at the report end date.

## Terminology

| Term | Meaning in this app |
| --- | --- |
| **Active order / payment** | A record not marked cancelled/inactive; dashboard and reports generally exclude inactive records |
| **Billed order** | A daily order row whose billing flag is `BILLED`; this alone does not prove an app invoice exists |
| **Invoice / bill** | An app record finalized for one customer and a selected group of daily orders |
| **Finalized** | Invoice state after bill creation is confirmed; its selected orders become billed and are locked from another invoice |
| **Source payment status** | The workbook's H-column status copied to an order (`PAID`, `UNPAID`, or `UNKNOWN`) |
| **Payment allocation** | A recorded part of a payment linked to a bill, held as advance credit, or left unallocated |
| **Advance credit** | Money recorded as customer credit but not linked to a particular bill; it does not count as paid on an invoice |
| **Unallocated** | Money received but not assigned to a bill or advance category |
| **Outstanding / balance due** | Positive amount still due on finalized invoices, plus the separate eligible workbook-unpaid order amounts where the dashboard/report says it includes them |
| **Previous outstanding** | Open balance as of the day before the selected period starts, including eligible workbook `BILLED`/`UNPAID` rows |
| **Order value** | Value of daily order rows; it can exist before an invoice is finalized |
| **Billing period** | The order-date range printed on an app invoice; the bill date is the date the invoice was issued |
| **Payment date** | Date money was received; an allocation links some or all of it to a bill |
| **Legacy financial record** | Preserved historical bill/payment data whose exact app-ledger links have not been verified |
| **Reconciliation difference** | The stored comparison between a physical register count and the application's order count for a date |
| **As of date** | The date at which due balances and ageing are evaluated; later records are excluded |

## Implementation references

- [Dashboard and report formulas](../backend/apps/core/reporting.py)
- [Invoice finalization and payment allocation](../backend/apps/core/services.py)
- [Order billing summaries](../backend/apps/core/views.py)
- [Order, invoice, payment, and allocation fields](../backend/apps/core/models.py)
- [Workbook import behavior](../backend/apps/core/management/commands/import_workbook.py)
