# Operations and privacy

Version 0.3, 2026-12-10. Design only: nothing is deployed or provisioned.

Deployment timing and scope follow [D19](07-decisions.md#decision-log) and [M3](06-roadmap.md#m3-remote-mcp-and-deployment). Every number in this document is a working default for a single-author proof of concept. Defaults change with measured use, not by assumption.

## Environments

| Environment | Data | Infrastructure | Rule |
|---|---|---|---|
| Local | Synthetic fixtures from the repository | Docker Compose with PostgreSQL and pgvector, fake model adapters | No production credentials and no real data |
| Cloud | The author's real plan, records and photos | One AWS environment, created at M3 | Allowlisted accounts only ([MCP authentication](04-mcp.md#authentication-and-access)) |
| Demo account | Synthetic plan and records seeded from the repository | An account in the cloud environment, separate from the author's | No access to personal data. Public demos, screenshots and video use it |

There is no continuous staging environment. Real data never leaves the cloud environment and is never copied to local or test databases. The restore test uses a temporary instance inside the same cloud account.

## Deployment target

The target is a minimal AWS deployment. Chat apps reach only remote MCP servers, so the cloud environment must expose public HTTPS ([D07](07-decisions.md#decision-log)). The service choice follows [O5](07-decisions.md#open-questions) and is made at M3.

Candidates to evaluate at M3. None is chosen.

| Need | Candidates |
|---|---|
| API, worker and MCP containers | ECS on Fargate, App Runner, Lightsail containers |
| Database | Managed PostgreSQL that supports the pgvector extension |
| Photos | Private S3 bucket, reached only through short-lived signed URLs |
| Model jobs | The PostgreSQL `jobs` table ([D23](07-decisions.md#decision-log)). A managed queue such as SQS only for a measured need |
| PWA static files | S3 with CloudFront, or served by the API container |
| Secrets | A managed secret store, such as Secrets Manager or Systems Manager Parameter Store |
| Identity | Chosen after the OAuth spike ([O2](07-decisions.md#open-questions)) |

Each candidate's current availability, pgvector support, HTTPS endpoint and always-on cost are checked at M3.

Before any resource is created, a new estimate of the full configuration is made with the [AWS Pricing Calculator](https://calculator.aws/) and recorded with its date and region. The estimate covers every billed component, including hourly items such as load balancers, public IPv4 addresses and NAT gateways. Earlier price quotes are not reused. If the estimate does not fit the [cost guardrails](#cost-guardrails), the scope or the service choice changes before anything is provisioned.

## Infrastructure and delivery

- Terraform defines every cloud resource. Its state lives in remote storage, outside the repository and apart from user photos.
- Pull requests show the Terraform plan once infrastructure code exists. `terraform apply` does not run until the estimate is accepted.
- Besides the [M0](06-roadmap.md#m0-repository-foundations) checks, pull requests apply migrations to a disposable PostgreSQL and build the PWA and the container images.
- A manually triggered workflow deploys a release. It builds images tagged with the commit SHA, pushes them to a private registry, runs migrations once under a lock and updates the services.
- GitHub Actions reaches AWS through [OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws). There are no long-lived AWS keys in GitHub. The trust policy is limited to this repository, the expected audience and the deployment environment.
- Secrets live in the managed secret store, never in the repository, container images or the PWA bundle. Local development uses an untracked `.env` file. The model provider key never reaches a client.
- IAM follows least privilege. Each service role reaches only its own queue, storage prefixes and secrets.
- The database has no public endpoint and accepts connections only from the application services.
- Only the HTTPS entry point accepts traffic from the internet. Plain HTTP is redirected or refused. The worker opens no inbound port.
- The PWA ships a strict Content Security Policy, loads no third-party analytics scripts and pins its dependencies.
- Resources carry the cost allocation tags `project=bitelens`, `environment` and `release`.

Upload limits, signed URL lifetimes, queue settings and worker retries are defined in [architecture](03-architecture.md).

## Cost guardrails

These are working limits for the POC, not guarantees. They are checked against the M3 estimate and revised with measured use. Model work triggered from MCP tools, such as the verdict, counts against the same quotas and ceilings ([MCP limits](04-mcp.md#limits-and-auditing)).

| Guardrail | Default | Notes |
|---|---|---|
| Cloud ceiling | 100 USD/month | All AWS spend for the environment |
| Cloud alerts | Actual and forecast spend at 50 %, 80 % and 100 % of the cloud ceiling, through [AWS Budgets](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html) | Budgets data is not real time, and an alert does not stop spending |
| Model ceiling | 15 USD/month | All model calls made by the service. Warnings at 70 % and 90 % |
| Account quota | 120 analyses per month, 6 per day, 2 concurrent jobs | Per account. The demo account gets a lower quota, set at M3 |
| Cost reservation | The estimated cost of a job is reserved before the model call and reconciled with actual usage afterwards | The amount is set from the measured cost of the model chosen at [O3](07-decisions.md#open-questions) |
| Evaluation runs | A separate API key with a limit per run | Kept outside the service ceiling |

- A job is admitted only if the account quota and the remaining model budget cover its reservation.
- Before each attempt, if the reservation no longer covers the expected cost, the job either extends it within the remaining budget or stops and offers manual logging.
- A repeated request with the same idempotency key does not consume quota again.
- A circuit breaker stops new model calls during persistent provider errors such as 429 or 5xx.
- Every model call logs provider, model, prompt version, tokens, cost, latency and job ID. Cost data is stored apart from meal content and reconciled with the provider's billing.
- When a quota or ceiling is reached, manual logging, editing, per-block facts and queries keep working in the PWA and over MCP. The PWA says when analysis becomes available again.
- Spend is reviewed weekly per service, using the tags above.
- Application caps limit new model calls. They do not cap infrastructure overruns or requests already in flight.

## Observability

- Structured logs carry `request_id`, `job_id`, the release SHA, duration, status and error class. MCP calls also carry the tool name and client.
- Logs exclude cookies, email addresses, tokens, signed URLs, plan contents, meal descriptions, photos, full request bodies and provider responses with content.
- Traces follow a request from the API or MCP entrypoint through the database, the queue and the model call.
- Metrics cover latency, error rate, queue age, cost per model call and cost per MCP query.
- A dashboard shows flow success, queue state, failures, token use, cost per analysis, and model and prompt versions, with no sensitive content.
- Logs and traces stay in the cloud provider's services. Personal records are not sent to third-party tracing or analytics services by default.

The alarms below are pilot defaults, not an SLA. Percentages need enough traffic to be meaningful.

| Signal | Default threshold | First response |
|---|---|---|
| API 5xx rate | Over 2 % for 10 min | Check the release, database and dependencies. Roll back if a deploy caused it |
| Model job latency | p95 over 60 s, a target still to validate | Split queue wait, provider time and validation time |
| Queue age | Oldest job over 120 s for 5 min | Check the worker, rate limits and concurrency. Do not scale past the ceilings |
| Failed jobs | Any job ending `failed` outside a known provider outage | Check the error class before requesting the job again |
| Database | Free storage under 20 %, connections over 80 % of the limit, or burst credits near exhaustion | Fix queries or pooling, then review size and cost |
| Spend | Any budget alert | Apply the unexpected cost runbook |
| Retention | Objects or deletions past their deadline | Block access, run the purge reconciliation and record it |

A single instance of each service can be interrupted by a failure or by maintenance. Alerts go to a destination configured at deployment. The author is the only operator, and there is no on-call.

## Backups and recovery

- Automated database backups are kept for 7 days, as in [RDS automated backups](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_WorkingWithAutomatedBackups.html) or the chosen service's equivalent.
- If the chosen service supports point-in-time recovery, the recovery point target is 15 min, once its reported latest restorable time confirms it is reachable. The recovery time target is 4 h from when the author starts handling the incident. Neither is a guarantee, and there is no multi-region recovery.
- A restore test runs in a temporary instance before backups are relied on. It measures restore time and checks plans, meals, block snapshots, account ownership and that deleted data stays deleted. The temporary instance is then deleted, and the test's cost is recorded.
- Before a restored database receives traffic, deletions and expirations are applied again, so deleted data does not reappear. Deletion records are kept only as long as this requires.
- Photos deleted by policy or by request have no restore objective. Bucket versioning is not a backup. If versioning is enabled, noncurrent versions expire too.
- A deployment rolls back by redeploying the previous compatible image by SHA. A rollback does not revert data.
- Migrations follow expand and contract. A destructive migration requires a tested restore and a fresh snapshot. A data incompatibility is fixed with a corrective migration or a planned restore.
- The previous release's PWA static files stay available during a deploy, so open tabs keep working.

## Runbooks

| Incident | Response | Closed when |
|---|---|---|
| API down | Check health, release, service and database. Redeploy the previous compatible SHA. Log a synthetic meal | Sign-in and manual logging work, cause recorded |
| Model provider down | Open the circuit breaker, keep recoverable jobs, offer manual logging, test one synthetic request before resuming | No retry storm, budget reconciled, no duplicate results |
| Unexpected cost | Stop new model calls and redrives, block scaling past the ceiling, review spend by service, tag and token usage. Keep the database | Cause contained, estimate and caps revised |
| Compromised credential | Disable it, rotate the secret and the affected sessions or tokens, review audit logs and network access | Old credential unusable, scope recorded |
| Database restore | Freeze writes, restore to a new instance, reapply deletions and compatible migrations, validate, switch the endpoint and secret | Recovery point and time measured, no deleted data back |
| Incomplete deletion | Revoke access, rerun the database and storage purge, check backups against their schedule | Live data inaccessible, purge recorded |
| Retire the service | Confirm deletion, run `terraform destroy`, check for remaining snapshots, addresses, secrets and storage | No unexpected billed resources |

## Retention

| Data | Retention |
|---|---|
| Original uploaded photo | Up to 24 h, purged after normalization or rejection |
| Normalized photo | 30 days from upload. It can be deleted earlier without deleting its meal |
| Meal drafts | Expire after 24 h ([MCP limits](04-mcp.md#limits-and-auditing)) |
| Application logs | 14 days |
| Audit log of API writes and MCP tool calls | 90 days. It holds no prompts, chat content or photos |
| Private evaluation set | Until the evaluation-use consent is revoked or the account is deleted |
| Database backups | 7 days, on the backup service's own schedule |
| Plan, equivalences and meal records | While the account exists, with history snapshots |
| Copies held by the model provider | The provider's terms, reviewed when the provider is chosen ([O3](07-decisions.md#open-questions)) |
| Content sent to a chat app | The chat provider's own retention. Bite Lens cannot delete it |

Retention ends in two steps. The API stops authorizing access when the period ends, then a purge job deletes the data, with storage lifecycle rules as a backstop. [Storage expiry is asynchronous](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-expire-general-considerations.html), so deletion is not instantaneous.

Account deletion blocks new reads, revokes PWA sessions and MCP OAuth tokens, cancels pending jobs, and deletes the account's database rows and media. Backups are not edited. Copies inside them age out within the 7-day backup window. Model provider copies follow the provider's terms. The deletion confirmation states both windows.

## Privacy

The plan, meals, block records and photos can reveal health information and are treated as sensitive health data. The repository holds only synthetic data ([D04](07-decisions.md#decision-log)). The real plan is loaded through the PWA and never committed ([O1](07-decisions.md#open-questions)).

Only two accounts exist: the author's and the synthetic demo account. Sign-in is limited to an allowlist ([D20](07-decisions.md#decision-log)). If anyone else ever uses the service, a legal review under Argentina's [Ley 25.326](https://www.argentina.gob.ar/normativa/nacional/ley-25326-64790/texto) comes first, including [international transfers](https://www.argentina.gob.ar/transferencias-internacionales).

### Data flows

| Recipient | Receives | When |
|---|---|---|
| Cloud provider | All stored data: database, photos, logs and backups | From M3 |
| Identity provider | Sign-in identifiers | Every PWA or MCP sign-in. The provider is chosen at [O2](07-decisions.md#open-questions) |
| Model provider | Recognizer: the normalized image and minimal context. Judge: the meal facts it needs. Embeddings: equivalence names and query text. No identity data, and no full plan when it is not needed | PWA photo logging and verdicts, from M4 ([AI and evaluation](05-ai-and-evaluation.md)) |
| Chat provider | Plan, meals, blocks and summaries returned by MCP tools, plus whatever the author types or sends in the chat | When the author uses Bite Lens from a chat app, as a deliberate choice ([MCP privacy](04-mcp.md#privacy)) |

### Consent

Two consents are separate from using the service and from each other. Both start off and can be revoked at any time.

| Consent | Covers | If refused or revoked |
|---|---|---|
| Photo analysis | Sending PWA photos to the model provider for recognition | Manual logging and the chat path keep working |
| Evaluation use | Using meal records, photos and corrections in evaluation sets | The service is unaffected. The records leave future evaluation sets |

Logging a meal implies neither consent. Training on photos is deferred ([D15](07-decisions.md#decision-log)) and would need its own consent.
