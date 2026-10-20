# Security

This is a teaching sample. It contains **no secrets, real customer data, or real payment data**: all fixtures are synthetic (`@example.invalid` addresses, fake card digits).

- Servers bind to `127.0.0.1` only and have no authentication. Do not expose them.
- Shadow pairs tokenize sensitive fields with a per-run random HMAC key; this demonstrates the idea and is not a compliance control.
- The `/_admin/fault` endpoint of the invoice service is a test hook; never ship such an endpoint.
- Never commit real keys, tokens, or production data to this repo.

## Reporting a problem

Open a GitHub issue for non-sensitive problems. For anything sensitive, use GitHub's private vulnerability reporting on the repository (Security tab) rather than a public issue.
