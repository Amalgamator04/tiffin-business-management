# Tiffin Business Manager

A local business-management app for customers, daily orders, invoices, payments, outstanding balances, and owner reports.

- Frontend: React, TypeScript, and Vite (`frontend/`)
- Backend: Django REST Framework (`backend/`)
- Database: PostgreSQL
- Local development uses separate backend and frontend processes; Docker is not required.

The interface and downloadable reports use Terracotta (`#B85C38`), Burnt Orange (`#D98250`), Cream (`#FAF5EF`), White (`#FFFFFF`), Olive (`#78845A`), and Dark Brown (`#392F2A`). Unpaid-bill indicators remain red.

## Requirements

- Windows 10/11 with PowerShell
- Python 3.10 or newer
- Node.js and npm
- PostgreSQL running on this computer

## First-time setup

Run commands from the repository root unless a step says otherwise.

### 1. Configure the local database

Create a local database in PostgreSQL. With the example settings, connect as the PostgreSQL administrator and create `tiffin_db`:

```powershell
psql -h 127.0.0.1 -U postgres -d postgres -c "CREATE DATABASE tiffin_db OWNER postgres;"
```

If that database already exists, do not create it again. The database name, user, password, host, and port in `.env` must match your local PostgreSQL setup.

Create the project environment file without overwriting an existing one:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edit `.env` and set your PostgreSQL password and a private Django secret. To generate a secret locally:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

For local development, keep `DJANGO_DEBUG=1` and `POSTGRES_HOST=127.0.0.1`. These development settings must not be used in production. Django reads `.env` from the repository root.

### 2. Install dependencies

```powershell
py -3 -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
npm --prefix frontend install
```

If `py -3` is not available, create the virtual environment with your installed Python, for example `python -m venv backend\.venv`.

### 3. Create database tables

```powershell
.\backend\.venv\Scripts\python.exe backend\manage.py migrate --fake-initial
```

The core app has an initial schema migration and follow-up migrations. `--fake-initial` lets databases created by earlier `--run-syncdb` setups mark the existing core tables as initialized, then apply new schema changes such as imported paid-status fields. New databases apply all migrations normally.

### 4. Add fictional test/demo data

Use a separate local development database, not a database containing real business information:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\seed-demo-data.ps1 -Customers 30 -Days 90
```

This creates fictional customers and recent orders, finalizes a subset into bills, and records sample payments. The command prints totals for orders, bills, payments, outstanding balances, advances, and unallocated payments. It refuses to run unless Django debug mode is enabled, the database is local PostgreSQL, and the database name does not indicate production.

The generator will not add a second demo dataset if its tagged records already exist. To replace only generator-tagged demo data, run this interactively and type the exact confirmation when prompted:

```powershell
.\backend\.venv\Scripts\python.exe backend\manage.py seed_demo_data --clear
```

It will refuse to remove tagged data if real, untagged business records depend on it. Do not use `--clear` against a database containing real records.

## Clear local business data

`clear_tiffin_data.py` previews the Tiffin business records it would clear while keeping login accounts and invoice settings. The script refuses non-debug, non-local, non-PostgreSQL, and production-named databases. It does not delete media files.

Preview first:

```powershell
.\backend\.venv\Scripts\python.exe .\clear_tiffin_data.py
```

To clear the displayed records, run with `--execute` and type `CLEAR TIFFIN BUSINESS DATA` when prompted:

```powershell
.\backend\.venv\Scripts\python.exe .\clear_tiffin_data.py --execute
```

The script has not been run as part of this change. Back up the database before using it.

## Start the application

Start each service in its own PowerShell window from the repository root.

**Terminal 1 - Django backend:**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-backend.ps1
```

**Terminal 2 - React frontend:**

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\start-frontend.ps1
```

Open <http://localhost:5173/>. Create an account from the sign-in page; this project does not ship with a default username or password.

- Backend health: <http://127.0.0.1:8000/api/health/>
- API documentation: <http://127.0.0.1:8000/api/docs/>

To run either process manually instead of using the scripts:

```powershell
.\backend\.venv\Scripts\python.exe backend\manage.py runserver 127.0.0.1:8000
npm --prefix frontend run dev -- --host 127.0.0.1
```

Run those commands in separate terminals.

## Tests and builds

Run the backend tests:

```powershell
.\backend\.venv\Scripts\python.exe backend\manage.py test apps.core.tests
```

Run the frontend type-check and production build:

```powershell
npm --prefix frontend run build
```

The backend tests use Django's test database. They cover dashboard/report data, invoice generation, payment recording and allocation, and report exports.

## Screen-recorded browser walkthrough

The Playwright walkthrough opens a visible browser, signs into a local account, visits the dashboard pages, checks invoice payment-status filters, and previews all nine report types. It downloads each report as PDF, Excel, and CSV. It does not create or edit business records.

1. Start PostgreSQL and create the fictional demo data above.
2. Start the backend and frontend in their separate terminals.
3. Install Playwright's browser once:

```powershell
Set-Location frontend
npx playwright install chromium
Set-Location ..
```

4. In a PowerShell terminal, provide an existing local app account and start the recording:

```powershell
$env:DEMO_USERNAME = "your-local-username"
$env:DEMO_PASSWORD = "your-local-password"
npm --prefix frontend run demo:record
```

The WebM recording and 27 report downloads are written to `frontend\artifacts\demo-recording\`. The output directory is ignored by Git. Adjust the visible action delay with `$env:DEMO_SLOW_MO = "500"` if needed. Do not record real customer data.

## Main features

- Customer and daily-order management
- Invoice generation from selected unbilled orders
- Invoice search by customer name or customer ID/code
- Paid, partially paid, and unpaid invoice filters
- PDF invoice generation and payment recording for unpaid/partial bills
- Dashboard metrics, charts, and unpaid-bill alerts
- Daily, monthly, customer, billing, payment, outstanding, statement, and closing reports
- PDF, Excel, and CSV report exports
- Invoice/business settings and daily reconciliation

All business API endpoints require JWT authentication. Report exports use `report_type` and `file_format` query parameters, for example:

```text
/api/reports/export/?report_type=daily&from_date=2026-12-01&to_date=2026-12-08&file_format=pdf
```

Invoice PDFs are generated from finalized bill snapshots. Regeneration updates the same bill PDF. A bill is paid only when payments allocated to that bill cover its balance.

## Important data and security notes

- PostgreSQL is the source of truth. Google Sheets is not used to bypass billing or payment controls.
- Public registration creates regular accounts. Role-based business-data separation is not implemented; accounts currently share the same business workspace. Do not use this app with sensitive real customer data until access controls are implemented.
- Never point the demo-data generator at production. It is intentionally limited to a local PostgreSQL database with `DJANGO_DEBUG=1`.
- Back up the database before importing historical data or changing financial records.

## Troubleshooting

- **Database connection error:** Confirm PostgreSQL is running and `.env` has the correct `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST=127.0.0.1`, and `POSTGRES_PORT`.
- **Missing table or column:** Run `.\backend\.venv\Scripts\python.exe backend\manage.py migrate --fake-initial`.
- **CORS error:** Use the local URLs in `.env.example` or add the frontend origin you opened to `CORS_ALLOWED_ORIGINS`.
- **Empty dashboard:** Sign in, then create demo data in a separate local database using the seed command.
- **PowerShell blocks scripts:** Use the documented `powershell -ExecutionPolicy Bypass -File ...` command for the individual local script.

## Historical workbook import

To import daily orders from the workbook in the app, open **Daily Orders**, choose the `.xlsx` file, and select **Import daily orders**. This imports the `Daily Orders` sheet, including its **Bill Prepared** and **Paid** flags, creates customer records when needed, skips exact duplicate orders, and reports the number of rows that need review. The **Paid** flag is saved as workbook status only, not as a payment transaction. Rows with blank/zero amounts are still imported when they have a date and customer, so you can edit the amount before billing; bills still require a positive total. Rows marked not billed remain available for bill generation; the other financial worksheets are not imported.

On the **Dashboard**, **Bills generated (G)** counts daily-order rows marked **BILLED** and shows their order value; **Paid amount (H)** sums rows marked **PAID**. The **Unpaid Bills** page includes rows marked **BILLED/UNPAID** from the workbook as well as unpaid invoices generated in the app. Excel status totals are workbook-reported amounts, not payment transactions or fabricated invoice records. On **Billing**, search by customer name or code to see the date-range order statuses and generated invoices. Open a customer's orders; only **NOT BILLED** entries can be edited or selected for invoice generation. Already billed entries are locked and cannot be billed again. Invoices generated in the app link selected daily orders to bill items.

The workbook import command is separate from demo-data generation. Start with a dry run against a local copy:

```powershell
.\backend\.venv\Scripts\python.exe backend\manage.py import_workbook "D:\path\to\Tiffin_Business_RecordBook.xlsx"
```

Only after reviewing the dry-run report, use `--commit --create-customers` to import valid daily orders. Historical bill/payment rows remain marked `UNVERIFIED` until their exact financial links are reviewed. Back up the database first and do not import directly to production.
