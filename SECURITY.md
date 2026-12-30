# Security Policy

## Supported versions

Zolvane is in pre-release development (0.1.0b11, beta). Until the first
stable release, only the latest code on the `main` branch is supported with
security fixes.

| Version     | Supported |
| ----------- | --------- |
| 0.1.0b11    | Yes (main branch only) |
| < 0.1       | No        |

## Reporting a vulnerability

Please do **not** report security vulnerabilities through public GitHub
issues.

Instead, use GitHub's private vulnerability reporting ("Report a
vulnerability" under the repository's Security tab). Include:

- a description of the vulnerability and its impact,
- steps to reproduce (a minimal proof of concept if possible),
- affected versions/commits,
- any suggested fix, if you have one.

We aim to acknowledge reports within 5 working days and to keep you informed
while we investigate and prepare a fix.

## Security design principles

- Secure defaults: the development server binds to localhost by default.
- Session state is isolated per session by construction; user state is never
  kept in process-global mutable containers.
- Styling and script assets are self-hosted/bundled with the package — no
  production CDN dependencies.
- No secrets in the repository: credentials, tokens and keys must never be
  committed (see `.gitignore`).
- Sessions are bearer capabilities, and unauthenticated resource use is
  bounded by explicit caps (live sessions, per-session upload bytes,
  stream buffer size and concurrency) — see `docs/THREAT_MODEL.md` for
  the full threat model, including what Zolvane deliberately does
  **not** protect against (authentication, TLS and network rate
  limiting are deployer responsibilities).
