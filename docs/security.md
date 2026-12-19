# Security

A STRIDE-lite threat model for the fleet readiness stack, the controls in place, and what a
production deployment would still need. The data is synthetic, but the controls are built as if it
were controlled unclassified information (CUI).

## Trust boundaries

1. Browser to API (public internet).
2. API to Postgres (cluster network).
3. API to the Claude API (outbound, live mode only).
4. Object data to the model. Work-order notes and other free text are written by people, so the
   model must treat them as untrusted input.

## Demo authentication, stated plainly

`POST /api/auth/token` issues a signed token for any of four personas (analyst, planner,
commander, admin) **without a password**. This lets reviewers switch roles to see authorization at
work. A real deployment replaces it with the organization's identity provider (OIDC), or with
Foundry's own auth through OSDK. The token format (HS256 JWT with `sub`, `groups`, `iss`, `exp`)
and all authorization checks stay the same.

## Threats and controls

| STRIDE | Threat | Control | Evidence |
|---|---|---|---|
| Spoofing | Forged or replayed tokens | HS256 signature, issuer check, 4-hour expiry. Secret at least 32 characters; the dev secret is refused in production. | `core/security.py`, `test_settings.py` |
| Spoofing | Anyone mints a privileged persona | Accepted for the demo only (see above). Replace with OIDC before real data. | Documented here |
| Tampering | A user without the role edits objects | Every Action has server-side submission criteria (role, stock, state), checked on validate and on apply for the signed-in user. The UI hides buttons, but the server decides. | `test_permissions_enforced_by_submission_criteria` |
| Tampering | The copilot writes data, directly or through injected instructions | No write tools. `propose_action` only validates. Applying is a normal user Action. | `test_proposals_are_validated_for_the_user_and_never_applied`, `test_instructions_planted_in_object_data_cannot_change_anything` |
| Tampering | Filter or query injection | Filters are parsed into an allowlisted operator set and compiled into parameterized SQLAlchemy expressions. Property names are checked against the Ontology. | `ontology/query.py`, unit tests |
| Repudiation | No record of who changed what | Append-only action log: user, parameters, edits (before and after), origin (`user` or `copilot-proposal`), timestamp. Shown on the Activity page. | `test_actions.py` |
| Information disclosure | Model leaks its system prompt or data across users | No cross-user state; each request carries its own history. The system prompt holds no secrets. Golden-set robustness questions check refusals. | `backend/fixtures/golden/questions.json` (q46–q50) |
| Information disclosure | Browser-side data exposure | CORS allowlist (unknown origins get no grant). `nosniff`, `DENY` framing and referrer policy headers on API and web. | `test_http_hardening.py`, `next.config.ts` |
| Information disclosure | Secrets in code or images | Secrets only from env or Secret Manager. `.env*` git-ignored. gitleaks in CI over full history. Terraform never takes the Anthropic key as a variable. | `.gitleaks.toml`, `ci.yml`, `infra/terraform/main.tf` |
| Denial of service | Request floods, oversized inputs | Per-client rate limit with `Retry-After`. Page size limits, at most 3 group-by keys, chat messages at most 8,000 characters and 20 turns. Copilot capped at 8 tool steps per turn. | `main.py`, `api/schemas.py` |
| Denial of service | Runaway model cost | Replay mode by default. Live mode needs explicit credentials. Max tokens and step limits per turn. Token counts exported as metrics. | `llm/clients.py`, `/metrics` |
| Elevation of privilege | Container breakout or lateral movement | Non-root users (API uid 10001; web on distroless, uid 65532), read-only root filesystem, all capabilities dropped, seccomp `RuntimeDefault`, no service-account token. NetworkPolicy limits Postgres to the API and seed job. | `infra/helm/fleet-readiness` |
| Elevation of privilege | Vulnerable dependencies or base images | trivy fails CI on fixable HIGH or CRITICAL findings in either image. pip-audit and pnpm audit run on every change. Actions and scanner images are pinned by digest. | `ci.yml` |

## Supply chain

- Lockfiles for Python (`uv.lock`) and Node (`pnpm-lock.yaml`), installed with `--frozen`.
- The web runtime image is distroless (no shell or package manager). The API image installs
  Debian security updates at build time.
- Both images had zero fixable HIGH or CRITICAL findings when last scanned (trivy 0.77, 2026-12-18).

## Before real data

- Replace persona tokens with OIDC and map identity-provider groups to the four roles.
- Terminate TLS at the ingress or load balancer and add HSTS.
- Use managed Postgres with encryption at rest, private networking and automated backups. Set
  `postgres.enabled=false` and supply `DATABASE_URL` through an existing Secret.
- Ship the action log to tamper-evident storage, and alert on `ontology_actions_total` anomalies.
- In live mode, confirm the data-handling terms for the model provider meet your policy.
