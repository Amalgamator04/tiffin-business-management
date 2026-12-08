# Testing

Run `python manage.py test apps.core`. The financial workflow tests exercise preview invariance, transactional finalization and duplicate billing, payment over-allocation, and cross-customer bill allocation rejection. Before production, add PostgreSQL-backed concurrency tests, permission tests, import fixtures from the supplied workbook, frontend component tests and Playwright end-to-end coverage.
