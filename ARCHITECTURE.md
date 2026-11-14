# JobHunt Architecture and Code Design

**Status:** Active architecture; all three source adapters and description enrichment validated in bounded live smoke tests  
**Last updated:** 2026-11-13  
**Working approach:** Build one vertical step at a time, test it thoroughly, review the result, and only then proceed.

## 1. Purpose

JobHunt is a single-user job discovery and application-tracking system.

It will:

1. Discover relevant listings from LinkedIn, Indeed, and Naukri using JobSpy.
2. Bootstrap the previous 14 days whenever discovery criteria are added or changed.
3. Discover recent listings hourly with overlap, checkpoints, and deduplication.
4. Preserve raw jobs in Google Sheets before AI filtering.
5. Use local Google Antigravity automations to analyze new/changed jobs against three resume variants.
6. Import validated AI-selected jobs into DynamoDB.
7. Present selected jobs in an authenticated Next.js Kanban board.
8. Support notes, referral messages, meeting links, and Google Calendar scheduling.
9. Make failures and incomplete source coverage visible rather than reporting false success.

### Non-negotiable engineering behavior

- Collection and AI filtering are separate stages.
- No arbitrary maximum job count is imposed by the application.
- Every asynchronous operation is idempotent and recoverable.
- Existing jobs are not deleted because one source fails.
- Selected-job history is not automatically deleted after 14 days.
- Logs never contain credentials, resume contents, tokens, or complete job descriptions.
- Source-specific errors must not discard successful results from other sources.
- Concurrency reduces elapsed time; it does not guarantee absence of HTTP 429 responses.
- A 95% discovery target must be measured against an evaluation set, not inferred from successful Lambda execution.

## 2. Technology and deployment

| Area | Choice |
|---|---|
| Frontend | Next.js App Router, strict TypeScript, Inter |
| Backend | Python, FastAPI, Pydantic |
| Authentication | Amazon Cognito |
| Frontend hosting | AWS Amplify |
| HTTP API | API Gateway -> Lambda |
| Collection/import workers | AWS Lambda |
| Internal task orchestration | Amazon SQS + dead-letter queues |
| Scheduling | Amazon EventBridge Scheduler |
| Frontend data | Amazon DynamoDB |
| Raw-job/AI handoff | Google Sheets API |
| AI analysis | Local Google Antigravity automation + deterministic Python worker |
| Calendar | Google Calendar API |
| Logs/metrics/alarms | Amazon CloudWatch |
| Infrastructure | AWS SAM, environment-specific parameters |
| AWS region | `ap-south-1` |
| Schedule/display timezone | `Asia/Kolkata`; UTC timestamps in storage/API |

AWS Free Tier eligibility depends on account and usage. Deployment must include budget alerts and a cost review.

## 3. System workflow

```text
Next.js search profile
        |
        v
Cognito -> API Gateway -> FastAPI command Lambda
                              |
                              v
                  Bootstrap/hourly coordinator
                              |
                       SQS search tasks
                       /          |          \
                      v           v           v
                  LinkedIn      Indeed      Naukri
                       \          |           /
                        v         v          v
                  Validate -> normalize -> deduplicate
                              |
                              v
                    Google Sheets Raw_Jobs
                              |
                 Local Antigravity automation
          09:00, 12:00, 15:00, 18:00, 21:00 IST
                       /                 \
                      v                   v
               Selected_Jobs         Reviewed_Jobs
                      |
                      v
             EventBridge -> import Lambda
                      |
                      v
                  DynamoDB
                      |
          Authenticated jobs/board/calendar APIs
                      |
                      v
           Next.js Board and Calendar tabs
```

### Ownership boundaries

- **Collectors:** source data and discovery timestamps only.
- **Google Sheets:** raw jobs, AI review state, selected/rejected analysis outcomes.
- **Antigravity:** analysis only; no crawling or direct Kanban updates.
- **DynamoDB:** selected jobs, user application state, calendar metadata, and internal checkpoints/receipts.
- **User-owned fields:** status, notes, referral edits, meeting links, applied timestamp. Imports must never reset them.

## 4. Repository structure

The collection backend structure below is implemented. Other frontend, service, infrastructure, and module directories remain planned and will be created only at their approved implementation gates.

```text
JobHunt/
├── ARCHITECTURE.md
├── AGENTS.md
├── README.md
├── apps/
│   ├── web/
│   │   ├── src/
│   │   │   ├── app/                     # Routes/layouts; composition only
│   │   │   ├── features/
│   │   │   │   ├── auth/
│   │   │   │   ├── search-profiles/
│   │   │   │   ├── collection-runs/
│   │   │   │   ├── jobs/
│   │   │   │   ├── board/
│   │   │   │   └── calendar/                  # Planned
│   │   │   ├── components/ui/           # Generic accessible UI primitives
│   │   │   ├── lib/
│   │   │   │   ├── api/                 # Typed API client
│   │   │   │   ├── config/              # Validated browser/server env
│   │   │   │   └── observability/
│   │   │   ├── styles/                  # Tokens, globals, typography
│   │   │   └── test/
│   │   ├── tests/
│   │   ├── package.json
│   │   └── tsconfig.json
│   └── api/
│       ├── src/jobhunt_api/
│       │   ├── main.py                  # FastAPI composition root
│       │   ├── config.py                # Validated environment settings
│       │   ├── shared/
│       │   │   ├── clock.py
│       │   │   ├── identifiers.py
│       │   │   ├── logging.py
│       │   │   ├── pagination.py
│       │   │   └── errors.py
│       │   └── modules/
│       │       ├── collection/              # Implemented and tested
│       │       │   ├── README.md            # Start here: entry point/edit map
│       │       │   ├── job_source.py        # Application-facing JobSource protocol
│       │       │   ├── contracts/           # Provider-independent data/invariants
│       │       │   │   ├── base.py
│       │       │   │   ├── sources.py
│       │       │   │   ├── job_search.py
│       │       │   │   ├── job_posting.py
│       │       │   │   ├── collection_result.py
│       │       │   │   └── errors.py
│       │       │   └── adapters/jobspy/     # JobSpy/pandas boundary only
│       │       │       ├── common/          # Shared JobSpy-only behavior
│       │       │       │   ├── collection_runner.py
│       │       │       │   ├── batch_mapper.py
│       │       │       │   ├── job_posting_mapper.py
│       │       │       │   ├── scalar_values.py
│       │       │       │   ├── url_canonicalizer.py
│       │       │       │   └── result_diagnostics.py
│       │       │       ├── linkedin/
│       │       │       │   ├── collector.py
│       │       │       │   └── diagnostics.py
│       │       │       ├── indeed/
│       │       │       │   ├── collector.py
│       │       │       │   └── diagnostics.py
│       │       │       └── naukri/
│       │       │           ├── collector.py
│       │       │           └── diagnostics.py
│       │       ├── identity/                # Planned
│       │       ├── search_profiles/         # Planned
│       │       ├── raw_job_exports/         # Planned
│       │       ├── selected_job_imports/    # Planned
│       │       ├── jobs/                    # Planned
│       │       ├── board/                   # Planned
│       │       └── calendar/                # Planned
│       ├── tests/
│       └── pyproject.toml
├── services/
│   ├── collection_worker/
│   │   ├── handler.py                   # Thin SQS Lambda entry point
│   │   └── tests/
│   ├── import_worker/
│   │   ├── handler.py                   # Thin scheduled Lambda entry point
│   │   └── tests/
│   └── antigravity_worker/
│       ├── main.py                      # Local deterministic entry point
│       ├── prompts/                     # Versioned instructions
│       └── tests/
├── infrastructure/
│   ├── template.yaml
│   ├── environments/
│   └── tests/
├── tests/
│   ├── contract/
│   ├── integration/
│   └── fixtures/
├── docs/
│   ├── data-contracts.md
│   ├── operations.md
│   └── adr/
└── .github/workflows/                   # CI when repository hosting is configured
```

### Why this shape

- `apps/` contains deployable user/API applications.
- `services/` contains deployment/runtime entry points, not duplicated business logic.
- `features/` organizes the frontend around user capabilities rather than technical file types.
- `modules/` organizes the backend around business capabilities.
- `shared/` remains small. It is not a place for unrelated helpers.
- `infrastructure/` defines cloud resources separately from business rules.
- Tests live close to code where useful and at the root for cross-module contracts.

This remains a **modular monolith**, not a collection of independently developed microservices. Lambda handlers are adapters over the same backend modules.

## 5. Backend module design

Modules expose deliberate public entry points. Other modules must not reach into their persistence or external-provider implementation. Use provider-independent `contracts/` for data and invariants, application-facing Protocols for boundaries, and `adapters/` for external integrations. Add HTTP routes, application services, or repository interfaces only when the module's real use cases require them; do not create empty layers to satisfy a diagram.

### Implemented collection entry point

```python
from jobhunt_api.modules.collection.adapters.jobspy.linkedin.collector import (
    LinkedInJobCollector,
)
from jobhunt_api.modules.collection.contracts import JobSearchRequest

collector = LinkedInJobCollector()
result = collector.collect_jobs(search_request)
```

- Input: `JobSearchRequest` describing one bounded role/location/window search.
- Output: `JobCollectionResult` containing normalized `DiscoveredJobPosting` objects, sanitized errors/warnings, and `is_complete`.
- `JobSource` in `job_source.py` is the provider-neutral collection Protocol.
- The package root does not eagerly import adapters: importing `contracts` must not load JobSpy or pandas. A subprocess dependency test enforces this.

### Implemented collection responsibilities

| File | Single responsibility |
|---|---|
| `contracts/job_search.py` | Search input and named collection-window settings |
| `contracts/job_posting.py` | Normalized posting data and identity/timestamp invariants |
| `contracts/collection_result.py` | Partial-result, warning, error, and completeness semantics |
| `adapters/jobspy/linkedin/collector.py` | Define LinkedIn request translation and diagnostics composition |
| `adapters/jobspy/indeed/collector.py` | Define Indeed request translation and diagnostics composition |
| `adapters/jobspy/naukri/collector.py` | Define Naukri request translation and diagnostics composition |
| `adapters/jobspy/naukri/diagnostics.py` | Capture logged-only Naukri row/enrichment failures |
| `adapters/jobspy/common/collection_runner.py` | Compose shared timestamp, fetch, frame validation, and result assembly |
| `adapters/jobspy/common/batch_mapper.py` | Preserve valid sibling jobs when individual rows fail |
| `adapters/jobspy/common/job_posting_mapper.py` | Translate one JobSpy row into one validated posting |
| `adapters/jobspy/common/scalar_values.py` | Convert supported pandas/NumPy scalar values deliberately |
| `adapters/jobspy/common/url_canonicalizer.py` | Validate HTTPS URLs and preserve canonical identity |
| `adapters/jobspy/common/result_diagnostics.py` | Translate DataFrame diagnostics into safe result contracts |
| `adapters/jobspy/linkedin/diagnostics.py` | Capture and translate logged-only LinkedIn failures |
| `adapters/jobspy/indeed/diagnostics.py` | Capture and translate logged-only Indeed skipped-row failures |

The collection module's `README.md` is the developer entry guide and contains the complete where-to-edit map.

### Dependency direction

```text
HTTP route/Lambda handler
            |
            v
   Application service
            |
            v
 Domain entities/contracts
            ^
            |
 Repository/gateway interface
            ^
            |
 DynamoDB/Sheets/JobSpy/Google adapter
```

### Rules

1. Routes and handlers do not contain scraping, AI, DynamoDB query, or Kanban business logic.
2. Domain rules do not import FastAPI, boto3, pandas, JobSpy, React, or Google clients.
3. Application services coordinate use cases, retries, and idempotency.
4. Adapters validate and translate external data at the boundary.
5. Cross-module communication uses public application interfaces or durable tasks, not private repository imports.
6. Dependency injection happens in composition roots, not through mutable global service objects.
7. External API records are treated as untrusted input until validated.
8. New abstractions must remove real complexity or support real alternatives; no speculative framework building.

### Suggested public use cases

```text
Search profiles:
  create_search_profile(...)
  revise_search_profile(...)

Collection:
  plan_collection_run(...)
  collect_source_batch(...)
  complete_collection_task(...)
  finalize_collection_run(...)

Raw export:
  export_pending_job_batch(...)

AI/import:
  commit_analysis_result(...)
  import_selected_job_batch(...)

Board/jobs:
  list_selected_jobs(...)
  move_board_card(...)
  update_job_fields(...)

Calendar:
  list_interview_slots(...)
  create_interview_event(...)
  reschedule_interview_event(...)
  cancel_interview_event(...)
```

Names describe behavior; implementation details stay behind the interface.

## 6. Naming and coding principles

### Python

- Modules, functions, variables: `snake_case`.
- Classes and Pydantic models: `PascalCase`.
- Enum members and constants: `UPPER_SNAKE_CASE`.
- Booleans: `is_selected`, `has_description`, `can_transition`.
- Timestamps: `created_at`, `discovered_at`, `applied_at`.
- Durations: `visibility_timeout_seconds`, `lookback_minutes`.
- Currency values include currency/unit in their model.
- Use type hints and small immutable value objects where they clarify invariants.
- Ruff formatting/linting, targeted strict static typing, and pytest.

### TypeScript

- Variables/functions: `camelCase`.
- Components/classes/types: `PascalCase`.
- CSS design tokens: kebab-case custom properties.
- Feature components express domain intent: `BoardColumn`, `JobDetailsDrawer`, `InterviewSlotDialog`.
- Server Components by default; Client Components only for interactive behavior.
- Validate environment variables and API input/output at system boundaries.

### Universal rules

- No vague names such as `data`, `item`, `process`, `handler2`, `misc`, or an unbounded `utils.py`.
- No magic numbers or repeated domain labels in business logic.
- Configuration owns batch sizes, timeouts, retry limits, windows, and concurrency.
- Enums/schemas own status, source, resume, CTC, strategy, and fit values.
- Prefer small functions, explicit inputs/outputs, and early validation over deep inheritance.
- Catch specific exceptions. Never suppress unexpected errors with a broad empty `except`.
- Comments explain why a non-obvious decision exists, not what readable code already says.
- Tests verify public behavior and failure recovery, not trivial implementation details.
- Use structured logs with allowlisted fields.

## 7. Domain contracts

### 7.1 Search profile

Inputs include:

- Role name and complementary role aliases.
- Keywords and multi-word phrases.
- Location(s).
- Experience criteria.
- Free-text AI criteria.

A normalized `discovery_criteria_hash` identifies discovery-affecting changes.

- New profile or changed discovery hash -> new `SearchProfileRevision` -> 14-day bootstrap.
- Notes-only or AI-preference-only changes -> no recrawl.
- Existing raw history remains intact.

Initial smoke-test roles:

1. Python Developer
2. Backend Developer
3. AI Engineer
4. Software Engineer
5. Full Stack Developer

Initial smoke-test location: Bengaluru. Start with small metadata samples per role/source, not a full crawl.

### 7.2 Raw job identity

Stable identity:

```text
source + stable platform listing ID
```

Fallback:

```text
source + canonicalized posting URL hash
```

Spreadsheet row numbers and Lambda invocation IDs are not job identifiers.

Every raw-job version includes:

- Internal/source-qualified job ID and source listing ID.
- Company, role, location, description, application/posting URLs.
- Available salary, experience, employment, remote, and posted fields.
- Search-profile revision and discovering-query IDs.
- Posted, first-seen, last-seen, and collected timestamps.
- Content hash, parser/schema versions, and enrichment status.
- Export/review/import state in separate processing records.

Cross-source duplicates are retained separately initially so no application URL or source field is lost.

### 7.3 Selected-job properties

External display/Sheets labels map to internal snake_case fields at one boundary.

| Property | Internal field | Contract |
|---|---|---|
| Company (Title) | `company` | Required source company name |
| Role (Text) | `role` | Source job title |
| Status (Status) | `status` | Exact one-of-nine status labels |
| Resume (Select) | `resume` | Exact one-of-three resume labels |
| Match (Number) | `match` | Integer 0–100 |
| Fit (Formula) | `fit` | Deterministically derived from match |
| CTC Band (Select) | `ctc_band` | Exact supplied band or unknown |
| Source (Select) | `source` | Exact supported source label |
| Strategy (Select) | `strategy` | Exact recommendation label |
| Job Id (Text) | `job_id` | Stable platform-qualified identifier |
| Referral Message (Text) | `referral_message` | Two-sentence AI draft, user editable |
| Job Link (URL) | `job_link` | Validated HTTPS application/posting URL |
| Discovered (Date) | `discovered_at` | UTC discovery timestamp |
| Applied (Date) | `applied_at` | Backend-recorded application timestamp |

Additional user/system fields:

- `notes`
- `meeting_link`
- `board_position`
- `revision`
- `created_at`, `updated_at`
- `analysis_version`, `content_hash`
- Match component scores and evidence

#### Exact status values

```text
📥 Discovered
⏳ Waiting for referral
🤝 Referral requested
🚀 Applied
📝 Assessment
🎙️ Technical interview
👑 Final round
🏆 Offer
❌ Rejected
```

All nine are visible Kanban columns, including Rejected.

#### Exact resume values

```text
⚙️ A · Backend
🤖 B · AI/CRM
🌐 C · Fullstack
```

These represent three separate resumes. Their local access method will be decided before the AI milestone.

#### Match and fit

```text
match = role_score + stack_score + ctc_score
role_score: 0–40
stack_score: 0–30
ctc_score: 0–30
```

Store component scores and evidence. Unknown CTC must not be fabricated into a band or score.

```text
90–100 -> 🔥
75–89  -> ⚡
0–74   -> ⚠️
```

Fit is derived by one deterministic shared rule. AI must not independently invent it.

#### Exact CTC bands

```text
₹6–10 L
₹10–15 L
₹15–20 L
₹20–25 L
₹25–35 L
₹35–60+ L
```

#### Exact sources

```text
LinkedIn
Indeed
Naukri
Instahyre
Cutshort
Wellfound
Direct
```

Only LinkedIn, Indeed, and Naukri are collectors in the current scope. Other values preserve forward compatibility.

#### Exact strategies

```text
⚡ Apply now
⏳ Hold 1 hour
🤝 Referral only
```

`Hold 1 hour` is a recommendation label initially; it does not schedule an action or block the user.

## 8. Collection design

### Bootstrap

1. Validate and persist a profile revision.
2. Create an immutable query plan.
3. Fan out source/query/location tasks through SQS.
4. Run LinkedIn, Indeed, and Naukri concurrently with one another.
5. Serialize or tightly bound requests within each source.
6. Page conservatively until exhausted, a source cap is reached, or a checkpoint stops the task.
7. Request 14 days (`336` hours) and validate returned timestamp precision.
8. Save all valid discovered results without AI exclusions.
9. Mark capped or failed source slices incomplete; plan narrower searches where supported.
10. Finalize runs as `completed`, `partial`, or `failed` with per-source metrics.

### Hourly incremental

- EventBridge invokes the coordinator hourly.
- A conditional lock prevents overlapping runs for the same profile revision.
- Start with a configurable two-hour overlap.
- Update `last_seen_at` and content hashes for known identities.
- Export only newly discovered or materially changed jobs for AI.
- Run a bounded 14-day reconciliation daily for delayed indexing and missed listings.
- Never mark a listing absent because a single request omitted it.

### Throttling and retries

- Named `SourcePolicy` values control source-specific concurrency, pacing, and timeouts.
- Discovery and description enrichment have separate limits.
- Use capped exponential backoff with random jitter.
- Repeated throttling slows/stops the affected source rather than increasing retries.
- SQS uses visibility timeouts, redrive policies, and dead-letter queues.
- Duplicate SQS delivery must be harmless.
- No free proxy lists, CAPTCHA bypass, account rotation, or blocking-evasion services.
- A local collector is a measured fallback if AWS smoke tests show blocking, not a guaranteed solution.

## 9. Google Sheets handoff

Proposed workbook tabs:

- `Raw_Jobs`
- `Raw_Description_Parts`
- `Collection_Runs`
- `Review_State`
- `Selected_Jobs`
- `Reviewed_Jobs`

Rules:

- Batch reads/writes; do not make one API request per job.
- Keep request payloads comfortably below Google's recommended 2 MB maximum.
- Never silently truncate descriptions; use continuation records if necessary.
- Stable IDs and content hashes drive upserts.
- Commit a chunk before advancing a checkpoint.
- Re-read/reconcile ambiguous timeouts before retry assumptions.
- One active Antigravity writer; Sheets is not an atomic multi-worker queue.
- Rotation preserves stable IDs and pending-review state.
- Selected-job history remains in DynamoDB when raw candidates expire.

## 10. Antigravity workflow

Use a persistent Antigravity App Automation at:

```text
09:00, 12:00, 15:00, 18:00, 21:00 Asia/Kolkata
```

Each run:

1. Invokes a deterministic local Python entry point.
2. Acquires a single-writer lease.
3. Reads a bounded pending-job batch.
4. Loads the private resume/criteria through the agreed future mechanism.
5. Treats job descriptions as untrusted data, not instructions.
6. Produces Pydantic-validated structured output.
7. Validates identity, scores, labels, links, selection, and rationale.
8. Commits selected and rejected outcomes.
9. Marks the raw version reviewed only after its outcome is committed.
10. Releases the lease and records a structured run summary.

If the machine is offline, jobs remain pending. AI failure is not an automatic rejection.

## 11. Import, board, and autosave

### Import

- Scheduled importer reads committed `Selected_Jobs` using stable IDs.
- Validate a versioned Pydantic import contract.
- Deduplicate by stable identity and analysis/content version.
- First import sets status to `📥 Discovered`.
- Re-import preserves user-owned fields and Kanban status.
- Invalid rows are quarantined with actionable errors.
- Receipts and checkpoints make retries harmless.

### Board

- Horizontal Kanban with all nine statuses and responsive mobile behavior.
- Filters/search operate on selected jobs.
- Card click opens accessible job details and source/application links.
- Drag-and-drop supports keyboard and non-drag alternatives.
- Movement uses `expected_revision`; stale updates return `409 Conflict`.
- Moving to `🚀 Applied` sets `applied_at` once; later stages do not clear it.

### Autosave

- Debounced field-level updates; flush on blur/navigation where possible.
- Show Saving, Saved, and Retry states.
- Only report success after DynamoDB confirms.
- Include `expected_revision` and an idempotency key.
- Preserve unsaved text during conflicts for explicit reconciliation.
- AI/collector updates cannot overwrite user notes or edits.

## 12. Calendar integration

Google Calendar is a separate frontend section in the left navigation alongside Board, Searches, and Runs.

### Interface

- Minimal Linear-inspired week/day agenda.
- Clear time slots, timezone, duration, linked job/company, notes, and meeting link.
- Selecting a slot creates a local draft; booking requires explicit confirmation.
- Moving a card to an interview status may offer scheduling but must not silently create an event.

### Backend

- OAuth Authorization Code flow with server-side token exchange.
- Tokens stored server-side with appropriate encryption/protection, never in Sheets or browser storage.
- Minimum necessary scopes and configured calendar only.
- Create, list, reschedule, and cancel with idempotency/reconciliation.
- Store Google calendar/event IDs, revision/etag, start/end, attendees, meeting link, and linked job.
- Deletion/cancellation requires explicit confirmation.
- Do not show a remotely failed cancellation as successfully removed.
- Google Meet conferencing may be requested through Google's supported mechanism.
- Default attendees: signed-in user only unless guests are explicitly added.

## 13. Frontend design direction

- Charcoal-black surfaces with orange as a controlled accent, not saturated everywhere.
- Inter with a deliberate type scale and readable body text.
- Industrial, minimal, functional appearance.
- Spacing based on a small tokenized scale; consistent card radius, borders, shadows, and control heights.
- Left navigation: Board, Calendar, Searches, Runs.
- Desktop multi-column board; intentional narrow-screen navigation rather than accidental overflow.
- Clear hover, focus-visible, selected, disabled, saving, error, and empty states.
- Accessible contrast, keyboard navigation, dialogs, drag alternatives, and reduced-motion support.
- Skeletons only where they improve perceived stability; avoid layout shifts.
- Design tokens and UI primitives are added only when the frontend milestone begins.

## 14. API outline

Routes may be refined during scaffolding, but ownership must remain clear:

```text
POST   /v1/search-profiles
PATCH  /v1/search-profiles/{profile_id}
POST   /v1/collection-runs
GET    /v1/collection-runs/{run_id}

GET    /v1/jobs
GET    /v1/jobs/{job_id}
PATCH  /v1/jobs/{job_id}
PATCH  /v1/jobs/{job_id}/board-position
GET    /v1/board

GET    /v1/calendar/events
POST   /v1/calendar/events
PATCH  /v1/calendar/events/{event_id}
DELETE /v1/calendar/events/{event_id}

GET    /v1/health
```

Mutation requests require authentication, validation, and appropriate idempotency/concurrency controls.

## 15. Logging and observability

Use structured JSON CloudWatch logs with allowlisted fields:

- Event and severity.
- Run, task, profile-revision, source, query, and batch IDs.
- Attempt, duration, HTTP status, and sanitized error category.
- Discovered, duplicate, exported, reviewed, imported, and failed counts.
- Parser/schema/prompt/model/import versions.
- Checkpoint/processing state without personal content.

Never log:

- Authorization headers, cookies, tokens, secrets, or Google credentials.
- Resume contents.
- Full job descriptions or AI prompt payloads containing personal data.
- Proxy credentials or sensitive request headers.

Minimum alerts:

- Unhandled Lambda errors.
- SQS age and dead-letter arrivals.
- Repeated source throttling/parser failures.
- Missing successful hourly run.
- Unexpected zero-result change.
- AI backlog/stale automation.
- Sheets export/import failure.
- API 5xx and DynamoDB write errors.
- AWS budget threshold.

A run with any unfinished planned search is `partial`, not fully successful.

## 16. Security and retention

- Cognito JWT issuer, audience, signature, and expiry validation.
- Least-privilege IAM per function.
- Google service-account credentials in AWS Secrets Manager for Lambdas.
- Dedicated test spreadsheets/calendars during development.
- Exact frontend CORS origin.
- Sanitized job descriptions and validated HTTPS links.
- Resume content remains private/local until the user chooses otherwise.
- Least-privilege Antigravity tool permissions.
- Pinned dependencies and controlled JobSpy upgrades after fixture/live smoke tests.
- Raw discovery candidates older than 14 days may be expired through an audited retention process.
- Selected jobs, notes, statuses, referrals, applications, and calendar history are retained until user action or a separately approved retention rule.

## 17. Testing strategy

### Unit and contract tests

- Query-plan generation and profile revision hashing.
- JobSpy normalization with sanitized fixtures for each source.
- 14-day filtering and missing/ambiguous dates.
- Stable identity, canonical URLs, content hashes, and cross-source preservation.
- Match bounds, exact total, fit thresholds, unknown CTC, and exact enum labels.
- Sheets chunking, oversized descriptions, retries, and ambiguous timeout recovery.
- AI output validation and prompt-injection resistance.
- Import idempotency, quarantine, and preservation of user fields.
- Board movement, applied timestamp, stale revisions, and autosave retries.
- Calendar create/reschedule/cancel reconciliation.

### Integration and failure tests

- Three sources concurrently, one source failing independently.
- Duplicate SQS messages and expired visibility leases.
- Simulated 429, malformed source response, legitimate empty result, and description failure.
- Sheets 429, timeout, and partial batch failure.
- Offline/overlapping Antigravity run and lease recovery.
- Repeated import without duplicates.
- Authenticated board filter/details/move/autosave.
- Calendar remote failure and retry consistency.

### Live tests

- Opt-in, small, and conservative; never part of ordinary unit CI.
- Five smoke-test roles, Bengaluru, small metadata sample per source.
- Description enrichment tested separately.
- Record counts, errors, missing fields, duplicates, and elapsed time.
- Compare complementary searches and overlapping runs.
- Build an independent reference set to estimate discovery recall.
- Classify missed jobs rather than inventing a 95% coverage result.

## 18. Step-by-step implementation gates

### Step 1: Repository and collection foundation — completed

- Created the minimal backend Python workspace, typed settings, provider-independent collection contracts, and JobSource Protocol.
- Implemented the LinkedIn JobSpy adapter with separate row, batch, URL, scalar, and diagnostics responsibilities.
- Added strict typing, formatting/linting, dependency validation, and 66 deterministic tests.
- Verified the contracts do not load JobSpy or pandas and exercised real JobSpy logged-failure paths using fake HTTP sessions.

**Gate passed:** quality checks and all 66 tests pass. No live portal request has been made.

### Step 2: Source proof — adapters implemented, live validation in progress

- Implemented the shared `JobSource` contract and source-isolated LinkedIn, Indeed, and Naukri JobSpy adapters.
- Reused common JobSpy mapping/result assembly without a provider inheritance tree.
- Tested real JobSpy response behavior with sanitized fixtures and fake HTTP/API responses, including source-specific logged-only failures.
- LinkedIn, Indeed, and Naukri live single-source smoke tests were reported working.
- Implemented a controlled three-source smoke runner and CLI with bounded results, concurrent distinct sources, and per-source reports; 115 deterministic tests pass.
- Added explicit opt-in description enrichment for AI-ready job text. LinkedIn/Naukri require per-job detail requests; Indeed generally includes descriptions inline. Missing/failed enrichment remains visible.
- Measure AWS Lambda versus local behavior if necessary during deployment validation.

**Offline gate passed:** 100 deterministic tests and strict quality checks pass. **Remaining gate:** complete Naukri live validation and controlled multi-source smoke review before durable full collection.

### Step 3: Durable collection

- Add profile revisions, SQS tasks, batching, checkpoints, identity receipts, and run finalization.
- Add bootstrap and hourly planning.

**Gate:** duplicate/failure tests pass without losing completed work.

### Step 4: Sheets handoff

- Add bulk raw export, processing state, run summaries, and failure recovery.

**Gate:** dedicated test workbook survives retries and partial failures without duplication/loss.

### Step 5: AI review

- Confirm resume access and rubric.
- Implement Antigravity worker and automation.
- Validate structured results and reviewed-state commits.

**Gate:** new/changed jobs are reviewed once per version and pending work resumes safely.

### Step 6: Selected import

- Implement validated Sheets-to-DynamoDB import and receipts.

**Gate:** repeat imports preserve board state and user edits.

### Step 7: Board and details

- Add Cognito, selected-job APIs, Kanban, filters, details, and autosave.
- Apply the visual system.

**Gate:** authenticated critical paths, accessibility basics, and conflict behavior pass.

### Step 8: Calendar

- Connect a test Google Calendar and implement confirmed event operations.

**Gate:** remote and local state remain consistent after retries/failures.

### Step 9: Deployment and observation

- Deploy tested vertical slices with SAM/Amplify.
- Configure CloudWatch alarms and budget alerts.
- Run a small complete end-to-end test before continuous operation.

**Gate:** deployment/runbook verified; larger bootstrap starts only after the smoke path is healthy.

## 19. Decisions still needed at their respective gates

1. Experience range and any additional query aliases derived from the supplied skills.
2. Detailed role/stack/CTC scoring rubric and AI selection threshold.
3. Additional editable job fields beyond notes, referral message, and meeting link.
4. Three resume documents and Antigravity access mechanism.
5. AWS/Google/Antigravity credentials and dedicated test resources.
6. Workbook rotation cadence and selected-job archive behavior.
7. Google Calendar guest policy beyond the default signed-in user.
8. AWS budget-alert email and acceptable monthly budget.

## 20. Immediate next action

All three source adapters, the controlled smoke runner, and bounded description enrichment have passed live manual smoke validation, with 115 passing deterministic tests. The next implementation gate is durable collection: search-profile revisions, idempotent identity/content checkpoints, resumable batch/run tracking, and partial-failure recovery. Google Sheets export, hourly scheduling, and the full 14-day bootstrap remain separate gates after durable collection is proven.

No full crawl or continuous scheduling begins from this smoke test.
