# API documentation

OpenAPI schema: `/api/schema/`; Swagger UI: `/api/docs/`. Obtain a JWT at `/api/auth/token/` with username/password and send `Authorization: Bearer <access>`. All API errors should be treated as actionable validation feedback; clients must not assume a request succeeded until a 2xx response is received.
