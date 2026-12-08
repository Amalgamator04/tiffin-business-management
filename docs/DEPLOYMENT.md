# Deployment

Use managed PostgreSQL, HTTPS reverse proxy, separate frontend hosting and backend hosting. Configure `DJANGO_DEBUG=0`, strong `DJANGO_SECRET_KEY`, exact `DJANGO_ALLOWED_HOSTS`, exact CORS origins, secure cookies and HTTPS. Store media in durable object storage in production. Run migrations as a release step, not on every web worker startup. Use a dedicated least-privilege database user and scheduled encrypted backups.
