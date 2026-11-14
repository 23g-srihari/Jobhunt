# Collection Module: Start Here

## What this module does

Given one role/location/window, collect job postings from a supported job board and return normalized jobs plus explicit errors and warnings.

It does **not** schedule crawls, retry requests, store data, call AI, or manage the Kanban board.

## Public entry points

Choose one source-specific implementation of the shared `JobSource` contract:

```python
from jobhunt_api.modules.collection.adapters.jobspy.indeed.collector import (
    IndeedJobCollector,
)
from jobhunt_api.modules.collection.adapters.jobspy.linkedin.collector import (
    LinkedInJobCollector,
)
from jobhunt_api.modules.collection.adapters.jobspy.naukri.collector import (
    NaukriJobCollector,
)
from jobhunt_api.modules.collection.contracts import JobSearchRequest

search_request = JobSearchRequest(
    role="Python Developer",
    location="Bengaluru",
    hours_old=336,
    results_wanted=5,
)

linkedin_result = LinkedInJobCollector().collect_jobs(search_request)
indeed_result = IndeedJobCollector().collect_jobs(search_request)
naukri_result = NaukriJobCollector().collect_jobs(search_request)
```

The example constructs three collectors for illustration. Manual smoke tests must run one source at a time unless explicitly approved otherwise.

### Input: `JobSearchRequest`

A provider-independent description of one bounded search: role, location, age window, result bound, offset, description choice, and country.

### Output: `JobCollectionResult`

| Field/property | Type | Meaning |
|---|---|---|
| `jobs` | `tuple[DiscoveredJobPosting, ...]` | Valid normalized postings, including partial successes |
| `errors` | `tuple[CollectionError, ...]` | Sanitized provider, record, or adapter failures |
| `warnings` | `tuple[CollectionWarning, ...]` | Sanitized non-fatal conditions |
| `is_complete` | `bool` | True only when `errors` is empty |

An empty `jobs` tuple with no errors means a legitimate empty response. Empty jobs with errors means an incomplete/failed collection.

## Directory map

```text
collection/
├── README.md                         # Start here
├── job_source.py                    # JobSource Protocol: shared input/output boundary
├── contracts/                       # No JobSpy, pandas, AWS, or Google imports
│   ├── base.py                      # Shared Pydantic validation base
│   ├── sources.py                   # JobSourceName
│   ├── job_search.py                # JobSearchRequest, CollectionSettings
│   ├── job_posting.py               # DiscoveredJobPosting and identity invariant
│   ├── collection_result.py         # Result, warnings, and error categories
│   └── errors.py                    # InvalidJobPostingError
└── adapters/jobspy/                 # Everything specific to JobSpy/pandas
    ├── common/                      # Only genuinely shared JobSpy behavior
    │   ├── collection_runner.py     # Shared timestamp/fetch/result pipeline
    │   ├── batch_mapper.py          # Isolate bad rows from valid sibling rows
    │   ├── job_posting_mapper.py    # One provider row -> one discovered job
    │   ├── scalar_values.py         # pandas/NumPy scalar conversion
    │   ├── url_canonicalizer.py     # Safe canonical URLs/fallback identity input
    │   └── result_diagnostics.py    # DataFrame errors/warnings -> safe contracts
    ├── linkedin/
    │   ├── collector.py             # LinkedInJobCollector public entry point
    │   └── diagnostics.py           # Logged-only LinkedIn failure capture
    ├── indeed/
    │   ├── collector.py             # IndeedJobCollector public entry point
    │   └── diagnostics.py           # Logged-only Indeed skipped-row capture
    └── naukri/
        ├── collector.py             # NaukriJobCollector public entry point
        └── diagnostics.py           # Logged-only Naukri row/enrichment capture
```

## Where to make a change

| Requirement | File to enter |
|---|---|
| Change search inputs or window defaults | `contracts/job_search.py` |
| Add/change normalized job fields | `contracts/job_posting.py`, then `adapters/jobspy/common/job_posting_mapper.py` |
| Change result/error semantics | `contracts/collection_result.py` |
| Change source-neutral collector interface | `job_source.py` |
| Change LinkedIn request parameters | `adapters/jobspy/linkedin/collector.py` |
| Change Indeed request parameters | `adapters/jobspy/indeed/collector.py` |
| Change Naukri request parameters | `adapters/jobspy/naukri/collector.py` |
| Change Naukri logged-only failures | `adapters/jobspy/naukri/diagnostics.py` |
| Change shared timestamp/result assembly | `adapters/jobspy/common/collection_runner.py` |
| Change one-row field translation | `adapters/jobspy/common/job_posting_mapper.py` |
| Change missing/scalar value handling | `adapters/jobspy/common/scalar_values.py` |
| Change URL safety or canonical identity | `adapters/jobspy/common/url_canonicalizer.py` |
| Change DataFrame diagnostics handling | `adapters/jobspy/common/result_diagnostics.py` |
| Change LinkedIn logged-only failures | `adapters/jobspy/linkedin/diagnostics.py` |
| Change Indeed logged-only failures | `adapters/jobspy/indeed/diagnostics.py` |
| Add another job board | Add a source-specific adapter implementing `JobSource`; reuse common code only where behavior is genuinely shared |

## Responsibility and design rules

- `LinkedInJobCollector`, `IndeedJobCollector`, and `NaukriJobCollector` translate source requests and supply source-specific diagnostics. All return `JobCollectionResult`.
- `JobSpyCollectionRunner` composes common timestamp, fetch, frame validation, and result assembly. It does not schedule or retry work.
- `JobSpyBatchMapper.map_batch()` maps all rows, retaining valid siblings. It returns postings and row errors.
- `JobSpyJobPostingMapper.map_job_posting()` maps one row. It returns `DiscoveredJobPosting` or raises `InvalidJobPostingError`.
- URL/scalar helpers do only their named conversion/validation.
- Diagnostics translators return sanitized error/warning contracts.
- Contract modules validate data and invariants. They do not call external services.
- `JobSource` is the application-facing Protocol for all source adapters.
- Composition is used instead of a provider inheritance tree; source-specific behavior is not forced into generic base classes.

The synchronous source-log capture must be reassessed before concurrent calls for the same source share one process. LinkedIn, Indeed, and Naukri diagnostics use distinct loggers, but no claim of same-source concurrent safety is made.

## Controlled multi-source smoke runner

`smoke/runner.py` composes the three source collectors with one worker per distinct source. `smoke/reporting.py` produces per-role/source `completed`, `partial`, and `failed` reports with counts and sanitized diagnostics. It has no persistence, scheduler, retry policy, or full-crawl responsibility.

From the repository root, run the bounded manual command:

```powershell
.\.venv\Scripts\python.exe apps\api\scripts\smoke_sources.py --limit-per-source 5
```

Defaults: five agreed roles, Bengaluru, previous 14 days, five results per source/role. Roles run sequentially; sources run concurrently. For one role:

```powershell
.\.venv\Scripts\python.exe apps\api\scripts\smoke_sources.py --role "Python Developer" --limit-per-source 5
```

The script is opt-in and writes no files. It prints safe metadata and status only, never full descriptions or raw provider payloads.

### Description enrichment for later AI analysis

Descriptions are disabled by default in the smoke command. Enable them explicitly for a small bounded test:

```powershell
.\.venv\Scripts\python.exe apps\api\scripts\smoke_sources.py --role "Python Developer" --limit-per-source 3 --fetch-descriptions
```

LinkedIn and Naukri make an additional detail request per job when enabled; Indeed generally includes descriptions inline without another request. `DiscoveredJobPosting.description` retains full returned text for the later Sheets/AI stage. The CLI shows `description_length` and per-source missing-description counts, not full text. Enrichment failures remain visible as incomplete results.

## Indeed-specific behavior verified offline

- `country_indeed="india"` is forwarded, with JobSpy's `IN`/`en-IN` headers verified.
- Indeed `in-` IDs become `indeed:<platform-id>`; missing/null artifacts are rejected.
- Identity-bearing `jk` query parameters survive canonicalization.
- Inline descriptions can be returned without an additional description HTTP request.
- Skipped/malformed records, throttling, null IDs, and partial failures produce incomplete results.

## Naukri-specific behavior verified offline

- Bengaluru and the 14-day window are forwarded; JobSpy converts `336` hours to `jobAge=14`.
- Naukri `nk-` IDs become `naukri:<platform-id>`; canonical `www.naukri.com` URLs preserve meaningful listing paths.
- HTTP 406 throttling is retryable and sanitized rather than becoming a successful empty result.
- Search-only collection does not request details; enabled enrichment can add descriptions, and enrichment failures produce incomplete results.
