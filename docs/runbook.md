# Runbook

Day-to-day operation of the fleet readiness stack. Commands assume the repository root.

## Start, stop, reset

| Task | Command |
|---|---|
| Start everything (build images, run pipeline job, API, web) | `make up` |
| Stop (keep data) | `make down` |
| Start over: new datasets, empty database, no Action edits | `make reset` |
| Follow API and web logs | `make logs` |
| Local development with reload | `make db`, then `make dev-api` and `make dev-web` |
| Rebuild datasets and reindex objects without containers | `make data seed` |

Ports: web 3101, API 8101 (OpenAPI docs at `/docs`), Postgres 5401.

## Health and telemetry

- `GET /health`: 200 `{"status":"ok"}` when the API can reach Postgres; 503
  `{"status":"unavailable","database":"unreachable"}` otherwise. Readiness probes use it. Liveness
  probes use the TCP port, so a database outage doesn't restart every pod.
- `GET /metrics` (Prometheus):
  - `http_requests_total{method,route,status}` and the `http_request_duration_seconds` histogram;
  - `ontology_actions_total{action_type,outcome}`;
  - `copilot_turns_total{mode,stop_reason}` and `copilot_tokens_total{kind}`.
- Logs are structured JSON (structlog) outside local development. Every response carries
  `x-request-id`, which also appears in the logs.
- Traces: set `OTEL_EXPORTER_OTLP_ENDPOINT` to send OpenTelemetry spans over OTLP/HTTP.

## Common problems

| Symptom | Likely cause | Fix |
|---|---|---|
| API 503 on `/health`, pods not ready | Postgres unreachable or still starting | Check `docker compose ps db` or the Postgres pod. The API recovers on its own once the database is up. |
| Copilot returns 503 "No Ontology data yet" | The seed job hasn't finished | Wait for the pipeline job (`docker compose logs pipeline`, or `kubectl get jobs`). The copilot builds itself on the next request. |
| Copilot says a question isn't recorded | Replay mode and no fixture for that conversation | Expected in the public demo. Use a suggested question, or run with `LLM_MODE=live` and credentials. |
| Browser shows CORS errors | The web origin isn't in `CORS_ORIGINS` | Set `CORS_ORIGINS='["https://your-web-origin"]'` on the API. |
| 429 Too Many Requests | Per-client rate limit (`RATE_LIMIT_PER_MINUTE`, default 600) | Respect `Retry-After`. Raise the limit only for trusted clients. |
| Numbers differ from `docs/benchmarks.md` | Objects edited by Actions, or a different seed | `make reset` to return to the seeded world. |
| Seed job fails with "is not empty" | A previous dataset build exists and the job tried a fresh build | The job reuses an existing build. For a clean slate, `make reset` (Compose) or delete the release's data. |
| Action rejected with 422 | Submission criteria failed (role, stock, state) | The response lists each failed criterion. The web form shows them before you submit. |

## Recording copilot responses (costs money)

1. Sign in on your own machine: `ant auth login` (or set `ANTHROPIC_API_KEY`).
2. `make reset`, so expected answers are computed from the seeded world.
3. `make eval-record`. It asks for confirmation, then records all 50 golden questions into
   `backend/fixtures/llm/` and writes `docs/eval/copilot-latest.json`.
4. Commit the fixtures. CI turns on the eval gate when they exist.

## Secrets

| Secret | Where it lives | Rotate |
|---|---|---|
| `JWT_SECRET` | Compose env (local default), the chart's generated Secret, Secret Manager on Cloud Run | Set a new value and restart the API. Existing sessions get 401 and sign in again (tokens last 4 hours). |
| `DATABASE_URL` | Chart Secret or `secrets.existingSecret`, Secret Manager | Update the secret and roll the API and seed job. |
| `ANTHROPIC_API_KEY` | Only for live mode: Secret Manager or the chart Secret | Add a new version; never pass it through Terraform variables or commit it. |

In production the API refuses to start with the development JWT secret or one shorter than 32 characters.

## Deploying

- **Kubernetes:** `helm upgrade --install fleet infra/helm/fleet-readiness -n fleet --create-namespace`,
  with image repositories and tags set. Then run `helm test fleet -n fleet --logs`.
  `make kind-test` does all of this on a throwaway kind cluster (15-minute limit).
- **Google Cloud:**
  1. `terraform -chdir=infra/terraform apply -var-file=example.tfvars`, with `TF_VAR_database_url` set.
  2. Push the API image to the `image_repository` output.
  3. Run the seed job (`gcloud run jobs execute <seed_job> --region <region> --wait`).
  4. Build the web app with `NEXT_PUBLIC_API_URL` set to the `api_url` output.
