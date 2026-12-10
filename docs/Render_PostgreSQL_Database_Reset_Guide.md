# Render PostgreSQL Database Reset Guide

## Tiffin Business Management

This guide explains two different ways to reset the application's Render
PostgreSQL database.

-   **Option 1 --- Clear records (`flush`)**: Deletes application data
    but keeps database tables and Django migration history.
-   **Option 2 --- Delete and recreate the database**: Deletes the
    PostgreSQL database resource and creates a new one. This is a much
    bigger operation.

> **Recommendation:** Use Option 1 if you want an empty application
> while keeping the existing backend schema. You have already run
> `python manage.py flush` successfully against the database named
> `tiffin_dbname`; do not repeat it unless you have verified that data
> still exists.

------------------------------------------------------------------------

## Important security warning

A PostgreSQL connection URL contains a username and password. Do not
paste the full URL into chats, screenshots, GitHub, or logs.

A database password was previously shared in chat. Rotate it in Render
before continuing, then update the backend's environment variables with
the new password.

## Option 1: Clear all application records and retain the schema

### 1. Open the backend project

Open PowerShell and navigate to the backend folder:

``` powershell
cd D:\tiffin_business\tiffin-business-management\tiffin-business-management\backend
```

Activate the virtual environment if it is not already active:

``` powershell
.\.venv\Scripts\Activate.ps1
```

### 2. Get the Render PostgreSQL connection details

In the Render Dashboard:

1.  Open your PostgreSQL database.
2.  Open **Connect**.
3.  Copy the **External Database URL**.
4.  Use the URL only to identify the database name, username, password,
    hostname, and port. Keep the password private.

The URL has this general structure:

``` text
postgresql://USERNAME:PASSWORD@EXTERNAL_HOST:5432/DATABASE_NAME
```

### 3. Set the environment variables in PowerShell

The Django settings for this project read these variables:

-   `POSTGRES_DB`
-   `POSTGRES_USER`
-   `POSTGRES_PASSWORD`
-   `POSTGRES_HOST`
-   `POSTGRES_PORT`

Set them in the current PowerShell session. Replace the placeholders
with the values from Render and the newly rotated password:

``` powershell
$env:POSTGRES_DB="YOUR_RENDER_DATABASE_NAME"
$env:POSTGRES_USER="YOUR_RENDER_USERNAME"
$env:POSTGRES_PASSWORD="YOUR_NEW_PASSWORD"
$env:POSTGRES_HOST="YOUR_COMPLETE_EXTERNAL_HOSTNAME"
$env:POSTGRES_PORT="5432"
$env:PGSSLMODE="require"
```

These PowerShell variables apply to the current terminal session. They
do not overwrite the project's `.env` file.

### 4. Verify the database connection --- do not skip this

Run:

``` powershell
python manage.py shell -c "from django.db import connection; connection.ensure_connection(); print('DATABASE:', connection.settings_dict['NAME']); print('HOST:', connection.settings_dict['HOST']); print('CONNECTED:', connection.is_usable())"
```

Check all three values:

-   `DATABASE` must be the intended Render database name.
-   `HOST` must be the complete external Render hostname.
-   `CONNECTED` must be `True`.

**Stop if the host is `db`, `127.0.0.1`, or `localhost`, or if the
database name/host does not match the Render database you intend to
clear.**

If the connection fails, do not run `flush`. Check the hostname,
credentials, network access, and SSL requirement.

### 5. Back up data you may need

Before deleting records, make a backup using Render's available database
backup/export features or PostgreSQL backup tools. A flush is
destructive.

### 6. Clear all records

Only after verifying the connection, run:

``` powershell
python manage.py flush
```

Django displays a warning and asks for confirmation. Type:

``` text
yes
```

This deletes rows from the database tables while retaining the schema
and Django migration history. It also deletes application user accounts,
so users will need to register again.

### 7. Verify the reset

Run:

``` powershell
python manage.py shell
```

At the Python `>>>` prompt, run:

``` python
from apps.core.models import Customer, Order, Bill, Payment
from django.contrib.auth.models import User

print("Customers:", Customer.objects.count())
print("Orders:", Order.objects.count())
print("Bills:", Bill.objects.count())
print("Payments:", Payment.objects.count())
print("Users:", User.objects.count())
```

The counts should be zero for these models. Your project may contain
other models too; `flush` clears their records as well.

Exit the shell:

``` python
exit()
```

### 8. Restart/check the application

A database flush does not require rebuilding the frontend or backend.
Check the backend health endpoint:

<https://tiffin-business-management.onrender.com/api/health/>

Then open the frontend, register a new account, and add/import your data
again.

Do not run unnecessary migrations just because the database is empty.
The migration history is retained by `flush`.

------------------------------------------------------------------------

## Option 2: Delete and recreate the PostgreSQL database resource

Use this only if you intentionally want to remove the existing database
itself, including its tables, schema, and migration history.

### 1. Back up anything important

Export the data you may need. Deleting the database resource can
permanently destroy its contents.

### 2. Delete the correct Render PostgreSQL resource

1.  Open the Render Dashboard.
2.  Select the PostgreSQL database used by this application.
3.  Confirm its name and that it is the correct database.
4.  Use the database's deletion option and follow Render's confirmation
    steps.

Do not delete the Django backend web service by mistake.

### 3. Create a new PostgreSQL database

Create a new PostgreSQL database in Render. Record its new database
name, username, password, internal hostname, external hostname, and
port.

The new database has new connection details. The old hostname and
credentials must not be reused.

### 4. Update the backend environment variables

In Render, open the Django backend web service and update:

``` text
POSTGRES_DB
POSTGRES_USER
POSTGRES_PASSWORD
POSTGRES_HOST
POSTGRES_PORT
```

For a backend service running inside Render, use the new database's
internal hostname when the service and database are in the same
supported Render network/region. Use the external hostname for
connections from your Windows computer.

### 5. Deploy and create the schema

Ensure the selected Git commit contains valid Django migration files.
The start command can run migrations before Gunicorn:

``` bash
python manage.py migrate && gunicorn config.wsgi:application --bind 0.0.0.0:$PORT --workers 1 --threads 2 --timeout 300 --max-requests 300 --max-requests-jitter 30
```

If migrations fail, fix the migration problem before trying to start the
application. Do not use `--fake` to bypass migration errors without
first checking the actual database schema.

### 6. Verify

Check the backend health endpoint:

<https://tiffin-business-management.onrender.com/api/health/>

Then register a new account through the frontend.

------------------------------------------------------------------------

## What each option deletes

  Item                                  Option 1: `flush`   Option 2: Recreate database
  ------------------------------------- ------------------- -----------------------------
  Customers, orders, bills, payments    Deleted             Deleted
  Application user accounts             Deleted             Deleted
  Audit and other application records   Deleted             Deleted
  Database tables/schema                Retained            Recreated by migrations
  Django migration history              Retained            Starts fresh
  Backend source code                   Unchanged           Unchanged
  Frontend source code                  Unchanged           Unchanged

## Troubleshooting and safety checklist

-   [ ] Confirm the correct Render PostgreSQL database before deleting
    anything.
-   [ ] Rotate the previously exposed database password.
-   [ ] Keep the new password out of Git and chat messages.
-   [ ] Verify the database name and external hostname before `flush`.
-   [ ] Make a backup if any data may be needed later.
-   [ ] Do not run `flush` against `127.0.0.1`, `localhost`, or a local
    Docker hostname by mistake.
-   [ ] Do not delete the Render database resource if an empty database
    with the existing schema is all you need.
-   [ ] Do not run `makemigrations` or `--fake` merely because the
    database is empty.
-   [ ] Check that the deployed code has valid migrations before
    importing data again.

## Which option should this project use?

For a clean start with the existing Tiffin Business Management backend,
**Option 1 is normally sufficient**. It empties the data while
preserving the tables and migration history.

Option 2 is only for a deliberate database replacement. It requires new
credentials, environment-variable updates, and a successful migration
deployment.
