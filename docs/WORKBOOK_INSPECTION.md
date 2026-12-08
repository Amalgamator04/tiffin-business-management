# Supplied workbook inspection

Inspected `Tiffin_Business_RecordBook (1).xlsx` with openpyxl. It contains seven worksheets:

| Worksheet | Used row count (including headers) | Non-empty data rows after header | Columns |
|---|---:|---:|---:|
| Daily Orders | 17,244 | 9,842 | 29 |
| Month Summary | 1,000 | 208 | 26 |
| Bill Prepared | 4,999 | 353 | 6 |
| Payment Marking | 5,008 | 132 | 6 |
| Billing Control | 10,005 | 1,013 | 12 |
| Customer Statement | 7,962 | 37 | 26 |
| Date Range Billing | 1,000 | 67 | 30 |

The workbook contains formula-driven and dynamic report cells. The importer reads source transaction columns from Daily Orders, Bill Prepared and Payment Marking; formula-derived summary/status tabs are not treated as source transactions. Exact historical bill-item and payment-allocation relationships are not guaranteed by customer/date-range data, so the importer preserves legacy bill/payment rows as UNVERIFIED records.

Counts above are physical non-empty rows, not a claim that every row is a valid transaction. The importer performs row-level validation and reports rejected or duplicate candidates.
