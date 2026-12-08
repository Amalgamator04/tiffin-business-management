# Workbook migration

The importer reads `Daily Orders`, `Bill Prepared`, and `Payment Marking`. Formula-derived statuses in the workbook are not imported as authoritative facts. Daily Orders can be imported after a dry-run and customer mapping. Bill and payment rows are preserved in LegacyFinancialRecord as UNVERIFIED until exact relationships are confirmed. Summary, control and statement worksheets are derived views and are not imported as transactions.

Recommended process: backup → dry run → review errors/duplicates → commit into staging environment → compare counts and totals → resolve customer mappings and legacy bill/payment links → owner sign-off → production import.
