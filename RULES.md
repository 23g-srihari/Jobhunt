# JobHunt Engineering Rules

**Status:** Active project conventions  
**Last updated:** 2026-11-13  
**Companion document:** [ARCHITECTURE.md](./ARCHITECTURE.md)

These rules apply to all application, worker, infrastructure, and test code. Follow them pragmatically: clarity and reliable behavior matter more than architectural ceremony.

## 1. Architecture

JobHunt uses **client–server architecture with API-based separation** inside a monorepo.

```text
Next.js frontend: presentation and interaction
        |
        | HTTPS JSON /v1/* + Cognito JWT
        v
FastAPI backend: application and business rules
        |
        +--> DynamoDB
        +--> Google Sheets
        +--> SQS / collectors
        +--> Google Calendar
```

- Frontend: feature-based modular Next.js application.
- Backend: Python modular monolith.
- External backend integrations: pragmatic Hexagonal Architecture (Ports and Adapters).
- API communication: versioned JSON over HTTPS with OpenAPI contracts.
- Repository: monorepo containing independently deployable applications.
- Asynchronous work: durable SQS tasks, checkpoints, receipts, and scheduled workers.

A monorepo does not mean frontend/backend coupling. Each application has separate dependencies, builds, tests, and deployments.

## 2. Frontend/backend decoupling rules

1. The frontend must not access DynamoDB, Sheets, JobSpy, Google credentials, or AWS secrets directly.
2. Business rules must not live in React components, Next.js route handlers, or browser code.
3. Next.js Server Components may request presentation data from FastAPI, but do not become a second backend.
4. FastAPI returns documented JSON, not HTML or UI-specific implementation instructions.
5. Frontend API types are generated or validated from the backend OpenAPI schema; do not maintain two drifting contracts.
6. Authentication is based on verified Cognito JWTs. Browser tokens are never logged.
7. Public API changes are backward-compatible or deliberately versioned.
8. Secrets and privileged external operations remain server-side.
9. Frontend feature modules depend on the typed API client, not backend source code.

## 3. Core coding principles

### KISS: Keep It Simple, Stupid

Use the simplest design that meets current requirements. Do not introduce OpenSearch, additional databases, complex state libraries, or generic frameworks before measured need exists.

### YAGNI: You Aren't Gonna Need It

Do not create abstractions for hypothetical futures. An interface is justified by real implementations or a real test/substitution boundary.

Example: `JobSource` is justified because LinkedIn, Indeed, and Naukri are real implementations. A universal repository interface for every object is not automatically justified.

### Separation of Concerns

Each layer has one kind of responsibility:

```text
Route          -> Validate/parse transport input and return HTTP responses
Service        -> Coordinate one application use case
Domain model   -> Enforce business invariants
Repository     -> Persist and retrieve domain data
Gateway        -> Define an external integration boundary
Adapter        -> Translate to/from an external system
Worker handler -> Adapt Lambda/SQS/local events to an application service
```

### High cohesion, low coupling

- Related behavior belongs in the same feature/module.
- Modules expose deliberate public interfaces.
- Do not import another module's private persistence implementation.
- Keep `shared/` small and genuinely shared; no miscellaneous dumping ground.

### Pragmatic SOLID

- **Single responsibility:** each module/class/function has one clear purpose.
- **Open/closed:** new sources can implement the source contract without modifying unrelated use cases.
- **Liskov substitution:** every source adapter honors the same result/error semantics.
- **Interface segregation:** prefer focused interfaces over a universal gateway.
- **Dependency inversion:** application services depend on domain-facing interfaces; concrete AWS/Google/JobSpy adapters point inward.

Do not create empty layers or deep inheritance merely to claim SOLID compliance.

### Fail fast, fail visibly

- Validate external input at the boundary.
- Distinguish a legitimate empty result from a blocked/failed source.
- Return stable errors and correlation IDs instead of stack traces.
- A partially failed crawl is `partial`, never falsely reported as fully successful.
- Do not hide unexpected exceptions with broad empty `except` blocks.

### Idempotency by design

Repeating collector delivery, Sheets export, AI review, selected import, or UI mutation retries must not create duplicates or erase user progress.

## 4. Dependency direction

```text
HTTP route / Lambda handler / local entry point
                    |
                    v
            Application service
                    |
                    v
          Domain models and contracts
                    ^
                    |
         Repository/gateway interfaces
                    ^
                    |
     DynamoDB/Sheets/JobSpy/Google implementations
```

Rules:

1. Domain code does not import FastAPI, boto3, pandas, JobSpy, React, or Google client libraries.
2. Routes/handlers do not contain scraping, AI, DynamoDB-query, or board business logic.
3. Application services coordinate use cases, retries, idempotency, and checkpoints.
4. Adapters validate and translate external records at system boundaries.
5. Dependency injection happens in composition roots, not mutable global service objects.
6. Cross-module calls use public application interfaces or durable tasks.
7. New abstractions must remove real complexity or support real alternatives.

## 5. Naming conventions

### Python

- Modules, functions, variables: `snake_case`.
- Classes and Pydantic models: `PascalCase`.
- Enum members/constants: `UPPER_SNAKE_CASE`.

Examples:

```python
search_profile
profile_revision_id
source_job_id
collection_run
raw_job_version
normalized_job
discovered_at
lookback_minutes
max_attempts
is_remote
has_description
```

```python
SearchProfileRevision
CollectionRun
JobSource
JobSpySourceAdapter
SelectedJob
DynamoDBJobRepository
```

```python
plan_collection_run()
collect_source_batch()
normalize_job_posting()
export_pending_jobs()
import_selected_jobs()
move_board_card()
```

### TypeScript

- Variables/functions: `camelCase`.
- Components/classes/types: `PascalCase`.
- CSS design tokens: kebab-case custom properties.

Examples:

```typescript
searchProfile
profileRevisionId
sourceJobId
discoveredAt
isSaving
hasUnsavedChanges
```

```typescript
BoardColumn
JobDetailsDrawer
InterviewSlotDialog
SelectedJobView
CollectionRunStatus
```

### Universal naming rules

- Do not use vague names such as `data`, `item`, `temp`, `result2`, `process`, or `handleStuff`.
- Do not use a context-free `id`; use `job_id`, `run_id`, or `event_id`.
- Persisted timestamps end in `_at` and use UTC.
- Durations include units: `timeout_seconds`, `lookback_minutes`.
- Booleans answer a question: `is_selected`, `can_transition`.
- Collections use plural names: `role_names`, `selected_jobs`.
- Monetary values explicitly model currency and units.
- Function names describe intent and return behavior.
- API transport fields follow the published schema; do not invent a second conflicting naming convention.
- Exact emoji/status/source labels have one enum/schema definition and are not repeated as arbitrary literals throughout business logic.
- Configuration owns batch sizes, timeouts, retry limits, windows, and concurrency. No unexplained magic numbers or strings.

For example, the bootstrap window is expressed through a named setting/domain duration, not scattered `336` literals.

## 6. Function and module responsibility

A function should have **one responsibility and generally operate at one level of abstraction**. It may contain several operations when they form one coherent use case.

For example, `move_board_card` may:

1. Validate the target status.
2. Check the expected revision.
3. Calculate the target position.
4. Set `applied_at` when first entering Applied.
5. Conditionally persist the update.
6. Record an audit event.

These steps form one operation. By contrast, parsing a request, crawling sources, exporting Sheets, invoking AI, importing jobs, and moving a card must never be one function.

Split a function when it:

- Has unrelated reasons to change.
- Mixes orchestration with low-level parsing or provider queries.
- Requires deeply nested branching.
- Cannot be named accurately.
- Is difficult to test without excessive mocking.

There is no arbitrary maximum line count. Prefer small, explicit functions and early validation over deep inheritance or fragmented one-line helpers.

## 7. Duplication and redundancy

Use **DRY: Don't Repeat Yourself** for shared knowledge, not blindly for similar syntax.

### One source of truth is mandatory for

- Status, source, resume, CTC, and strategy definitions.
- Match validation and Fit calculation.
- Job identity and content-hash rules.
- Sheets column mappings.
- API schemas/contracts.
- Timestamp and canonical URL normalization.
- Retry settings and stable error categories.

### Ownership examples

- Backend deterministically calculates Fit; frontend displays it.
- AI supplies match components/evidence; AI does not independently invent Fit.
- Sheets export uses the validated derived result.
- User-owned fields are not overwritten during AI re-import.

### Acceptable duplication

Similar syntax in LinkedIn and Naukri adapters may be acceptable because their behavior and failure modes differ. Do not force unrelated implementations into a complex base class just to remove a few repeated lines.

> Duplicate knowledge is dangerous; similar syntax is not automatically duplication.

Refactor duplication when a shared rule changes or tests demonstrate inconsistent behavior.

## 8. Error and state rules

- Validate all external source, Sheets, AI, browser, and Calendar data before use.
- Use typed/domain-specific errors where they improve behavior.
- Preserve cause/context when translating infrastructure exceptions.
- Use explicit statuses such as `pending`, `running`, `completed`, `partial`, and `failed` according to the domain schema.
- Retries must be bounded, idempotent, and use appropriate backoff/jitter.
- SQS visibility expiration and duplicate delivery must be harmless.
- AI failure is not automatic job rejection.
- Collector failure must not delete previously stored jobs.
- Existing user status, notes, referral edits, applied timestamps, and meeting links survive imports.

## 9. Logging and observability

Use structured JSON logs with allowlisted fields. Do not use print statements for production application logging.

Example:

```json
{
  "event": "collection_task_completed",
  "level": "INFO",
  "run_id": "run_123",
  "task_id": "task_456",
  "source": "Naukri",
  "attempt": 1,
  "duration_ms": 1840,
  "discovered_count": 42,
  "duplicate_count": 8,
  "outcome": "completed"
}
```

### Correlation fields

Propagate relevant identifiers through the workflow:

- `request_id`: API request.
- `run_id`: collection/import run.
- `task_id`: SQS batch.
- `profile_revision_id`: search criteria revision.
- `batch_id`: Sheets/AI/import batch.

A request may produce a run, and a run may contain many tasks. Use the appropriate correlation IDs rather than pretending all work is one request.

### Log levels

| Level | Purpose |
|---|---|
| `DEBUG` | Local diagnostics without sensitive payloads |
| `INFO` | State transitions and batch/run summaries |
| `WARNING` | Retryable failures, throttling, partial source results |
| `ERROR` | Request/task failure after recovery attempts |
| `CRITICAL` | Rare systemic failure needing urgent attention |

Do not log every job at INFO during large crawls. Log useful batch summaries and actionable individual failures to control noise and cost.

### Durable state versus logs

- CloudWatch: operational logs, metrics, and alarms.
- DynamoDB: checkpoints, processing state, receipts, and selected jobs.
- Sheets `Collection_Runs`: collection summaries and source health.
- Audit records: user board/autosave/calendar mutations.
- Local Antigravity run record: local automation execution state.

Logs are not a substitute for durable checkpoints or business state.

### Sensitive logging prohibition

Never log:

- Passwords, access/refresh tokens, cookies, or authorization headers.
- Google/AWS credentials, proxy credentials, or secrets.
- Resume contents.
- Full job descriptions or personal-data-bearing AI prompts.
- Personal notes or referral-message contents.

Return stable error codes and correlation IDs to clients, not stack traces or provider credentials.

## 10. Testing and delivery rules

1. Build one vertical step at a time.
2. Write focused tests alongside the behavior being implemented.
3. Test public behavior, boundaries, and recovery—not trivial implementation details.
4. Use sanitized deterministic fixtures for source/parser tests.
5. Keep live scraping tests opt-in, small, conservative, and outside ordinary unit CI.
6. Test success and failure: duplicate delivery, timeouts, malformed input, throttling, stale revisions, and partial writes.
7. Do not start live/full crawls to compensate for incomplete unit/integration testing.
8. Run formatting, linting, static typing, and relevant tests before declaring a step complete.
9. Demonstrate the acceptance result before moving to the next step.
10. Keep documentation current when structure, contracts, workflows, or operational commands change.
11. Do not mutate git history, commit, push, reset, or rebase unless explicitly requested and confirmed.
12. Keep secrets out of source control and use isolated dependency environments.

## 11. Implementation gate 1: minimal repository and source contract

The first implementation step is deliberately small. It proves project organization and the normalized collection boundary before adding queues, AWS infrastructure, AI, Sheets, or UI.

### Scope

1. Create the minimal backend Python workspace and test configuration.
2. Add documented configuration primitives for source/time-window values without scattering magic constants.
3. Define the initial domain enums and normalized source-job contract.
4. Define a small `JobSource` port with explicit result/error semantics.
5. Implement the LinkedIn JobSpy adapter first, keeping external details out of domain models.
6. Add deterministic tests using sanitized JobSpy-like fixtures/mocks.
7. Add only the project instructions needed to run formatting, linting, typing, and tests.

LinkedIn goes first only as the initial vertical proof. Indeed and Naukri are the next source adapters after the shared contract is validated; they are not silently omitted from the product.

### Explicitly not in gate 1

- Full 14-day or hourly crawl.
- SQS, Lambda, API Gateway, DynamoDB, Amplify, or Cognito deployment.
- Google Sheets, Antigravity, or Calendar integration.
- Frontend feature implementation beyond the minimum workspace decision if needed.
- Large-volume live scraping or proxy configuration.

### Gate 1 tests

- Valid source records normalize into the stable domain contract.
- Missing platform IDs use the documented canonical-URL fallback.
- Source fields and timestamp precision are preserved without fabricated dates.
- Empty legitimate results differ from provider failures.
- Rate-limit and malformed-response errors become typed adapter outcomes/errors.
- Unexpected optional fields do not break required identity validation.
- Query settings pass the correct role, location, and window to the source adapter.
- Static quality commands and all gate 1 unit tests pass.

### Gate 1 completion criteria

- The architecture can be imported and tested without AWS, Sheets, AI, or browser credentials.
- No domain model imports JobSpy or other infrastructure packages.
- No secrets or live personal data are required by unit tests.
- Test output and a concise implementation summary are reviewed before adding Indeed/Naukri or asynchronous orchestration.

### First live smoke test: separate approval gate

After gate 1 is reviewed, run a bounded metadata-only test for Python Developer in Bengaluru. Record result count, duplicates, missing fields, elapsed time, and source errors. Only after that behavior is understood do we expand to the other four roles and sources.

A live smoke test is not proof of 95% coverage or permission to launch a full crawl.

## 12. Immediate sequence

```text
1. Approve rules and gate 1 scope
2. Implement minimal backend contract + LinkedIn adapter
3. Run deterministic tests and quality checks
4. Review results together
5. Approve/run bounded live LinkedIn smoke test
6. Add and test Indeed and Naukri adapters
7. Expand controlled smoke tests to all five roles
8. Review measurements before designing/implementing durable full collection
```

Each transition requires the preceding gate to be completed and reviewed.
