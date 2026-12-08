# Google Sheets integration

PostgreSQL remains the source of truth. The current repository defines SyncJob and SyncConflict persistence models but does not yet include a completed Google API adapter or inbound Apps Script webhook. Do not enable live two-way sync until the adapter is implemented, tested, and the owner has supplied Google credentials and spreadsheet ID.

Recommended implementation: Google service account stored only in backend secrets; protected metadata column containing the immutable database UUID; transactional outbox; outbound worker; inbound Apps Script webhook authenticated with a rotating shared secret; optimistic version checks; protected financial columns; conflict review queue. Never identify records by row number and never allow edits to finalized bills, allocations or audit logs.
