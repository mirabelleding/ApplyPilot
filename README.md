> **⚠️ ApplyPilot** is the original open-source project, created by
> [Pickle-Pixel](https://github.com/Pickle-Pixel) and first published
> on GitHub on **February 17, 2026**. Neither this fork nor the original
> project is affiliated with applypilot.app, useapplypilot.com, or
> any other commercial product using the "ApplyPilot" name.

# ApplyPilot-Laboratoire

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue?style=flat-square)](https://www.python.org/downloads/)
&nbsp;
[![License](https://img.shields.io/badge/License-AGPL--3.0-green?style=flat-square)](LICENSE)
&nbsp;
[![Upstream Repository](https://img.shields.io/badge/Upstream-ApplyPilot-lightgrey?style=flat-square&logo=github)](https://github.com/Pickle-Pixel/ApplyPilot)
</br>
[![Tests](https://img.shields.io/github/actions/workflow/status/mirabelleding/ApplyPilot-Laboratoire/tests.yml?branch=mi77-lab&style=flat-square&label=Tests)](https://github.com/mirabelleding/ApplyPilot-Laboratoire/actions/workflows/tests.yml)

An independently maintained fork of [ApplyPilot](https://github.com/Pickle-Pixel/ApplyPilot), by MI77-LAB, exploring adaptive automation with an emphasis on thoughtful engineering, execution quality, and user experience.

## About the Laboratoire ☕️

Built upon the original ApplyPilot, the Laboratoire pursues an independent development direction centred on agent adaptability, execution reliability, computational efficiency, and human–agent interaction.

Developed around the idea that autonomous systems should evolve through experience, reduce repetitive intervention, and accommodate individual preferences without introducing unnecessary complexity.

The Laboratoire explores the intersection of agentic software engineering, machine learning, and information retrieval, incorporating pretrained neural representations, semantic vector search, and deterministic computational methods. Rather than relying exclusively on generative intelligence, it emphasizes the deliberate selection of computational methodologies appropriate to the underlying problem, with particular attention to factual fidelity, reproducibility, and empirical performance.


## Installation

Install ApplyPilot-Laboratoire directly from GitHub:

```bash
pip install "applypilot-laboratoire @ git+https://github.com/mirabelleding/ApplyPilot-Laboratoire.git"
```

To include the optional Gmail and Simplify Copilot integrations:

```bash
pip install "applypilot-laboratoire[gmail,simplify] @ git+https://github.com/mirabelleding/ApplyPilot-Laboratoire.git"
```

Install JobSpy separately if job board discovery is required:

```bash
pip install --no-deps python-jobspy
pip install pydantic tls-client requests markdownify regex
```
*JobSpy is installed separately with `--no-deps` to avoid its
restrictive dependency constraints.*

Initialize and verify your configuration:

```bash
applypilot init
applypilot doctor
```

Both `pilot` and `applypilot` invoke the same CLI and can be used interchangeably.
The upstream and Laboratoire distributions use distinct Python namespaces
but share CLI commands; install them in separate environments.

## Overview

ApplyPilot provides a modular, AI-assisted job application pipeline encompassing vacancy discovery, job-fit evaluation, résumé tailoring, cover letter generation, and autonomous application submission.

Each stage can be executed independently or as part of an integrated workflow, with configurable execution settings, applicant preferences, and human review where necessary.

```bash
applypilot init             # Initialize applicant profile and configuration
applypilot doctor           # Verify environment and configuration
applypilot run              # Execute the application preparation pipeline
applypilot run -w 4         # Use 4 parallel discovery/enrichment workers
applypilot apply            # Execute eligible applications
applypilot apply -w 3       # Use 3 parallel browser workers
applypilot apply --dry-run  # Execute applications without final submission
```


See [Architecture](docs/architecture.md) for the package structure and execution boundaries.

## The Pipeline

ApplyPilot separates vacancy discovery and application preparation from autonomous application execution. The preparation pipeline consists of modular stages that can be executed sequentially, concurrently, or individually.

| Stage | Description |
|---|---|
| Discover | Multi-source vacancy discovery, canonical deduplication, and availability tracking |
| Enrich | Extraction and consolidation of job descriptions |
| Score | LLM-based evaluation of candidate–position compatibility |
| Tailor | Position-specific résumé adaptation |
| Cover | Generation of targeted cover letters |
| PDF | Conversion of application documents to PDF |
| Apply | Autonomous browser-driven application execution |

Stages can be executed independently or combined into an integrated workflow. Résumé tailoring, cover letter generation, and automated submission are optional, allowing the pipeline to accommodate different application strategies.

### 1. Discover

Discovers vacancies across multiple sources:

- Job boards through JobSpy
- Workday employer portals
- Greenhouse, Lever, and Ashby public APIs
- Direct career sites through SmartExtract

Discovery incorporates canonical vacancy identification, cross-source deduplication, posting freshness assessment, provider-level concurrency controls, and employer board health monitoring.

Original discovery records are retained, while recognized duplicate vacancies share a canonical processing queue for subsequent pipeline stages.

*Unknown posting dates are retained. Failed board requests do not mark vacancies closed. Remote eligibility is inferred from available posting metadata and must still be verified before applying.*

### 2. Enrich

Retrieves complete job descriptions from discovered vacancies through a layered extraction strategy:

1. JSON-LD structured data
2. CSS selector-based extraction
3. LLM-assisted extraction for unrecognized page structures

Enriched descriptions provide the contextual information required for compatibility assessment and application document preparation.

### 3. Score

Evaluates vacancies against the applicant's résumé, professional experience, skills, and configured preferences using the selected LLM provider.

Each vacancy receives a fit score on a scale of 1–10, incorporating both candidate suitability and position desirability according to configurable scoring weights.

The minimum score threshold determines eligibility for subsequent processing. Failed LLM invocations remain retryable rather than being interpreted as low-fit evaluations.

### 4. Tailor

Generates a position-specific résumé by reorganizing existing experience, emphasizing relevant qualifications, and incorporating appropriate terminology from the job description.

Applicant-defined `resume_facts` and skill boundaries constrain the tailoring process, preserving factual accuracy without introducing unsupported qualifications or experience.

The quality of generated résumés depends on the capabilities of the configured LLM. Factual constraints and validation mitigate unsupported modifications but do not guarantee the quality, relevance or presentation of generated content.

When résumé tailoring is disabled, the original résumé is retained for application submission.

### 5. Cover

Generates a targeted cover letter based on the job description, applicant profile, and relevant professional experience.

Cover letters are prepared in advance and made available to application agents where required.

### 6. PDF

Converts prepared résumés and cover letters into PDF documents for
application submission.

Document conversion is executed independently of the application agent,
allowing prepared materials to be reused across execution attempts.

### 7. Apply

Executes applications through the configured Claude Code or Codex agent, using Playwright MCP for browser interaction.

Application execution encompasses:

- Form navigation and completion
- Document uploads and screening question responses
- Recruitment account registration and session management
- Optional Simplify Copilot and Gmail integrations
- Application submission and outcome classification
- Structured agent reflection and persistent learning

Parallel workers share applicant knowledge, operational lessons, and recruitment account observations across execution sessions.

Application progress, outcomes, and token consumption are displayed through a live terminal dashboard, with persistent measurements retained for historical analysis.

Applications requiring additional information, explicit authorization, or human participation are classified for subsequent review.

See [CLI Reference](#cli-reference) for stage selection and execution options.


## Requirements

| Component | Required For | Details |
|---|---|---|
| Python 3.11+ | Core runtime | Required for all pipeline stages |
| LLM provider | Scoring, résumé tailoring, cover letter generation | Gemini, OpenAI, Codex, or a local OpenAI-compatible endpoint |
| Node.js 18+ | Browser automation | Required for the Playwright MCP server via `npx` |
| Chrome/Chromium | Browser automation | Automatically detected on supported systems |
| Application agent | Autonomous application execution | Claude Code or Codex CLI |

### LLM Providers

The LLM provider used for scoring and document generation is configured independently of the application agent.

| Provider | Configuration |
|---|---|
| Gemini | `GEMINI_API_KEY` |
| OpenAI | `OPENAI_API_KEY` |
| Local | `LLM_URL` and optional `LLM_API_KEY` |
| Codex | Authenticated Codex CLI |

### Application Agents

- [Claude Code](https://claude.ai/code)
- [Codex CLI](https://github.com/openai/codex)

The application agent and its model can be configured through environment variables or CLI arguments.

Run `applypilot doctor` to verify the configured environment and dependencies.


### Optional

| Component | Usage |
|-----------|-------------|
| CapSolver API key | Solves CAPTCHAs during auto-apply (hCaptcha, reCAPTCHA, Turnstile, FunCaptcha). Without it, CAPTCHA-blocked applications just fail gracefully |

---

## Configuration

User configuration is initialized through `applypilot init`:

### `profile.json`

Structured applicant information, including contact details, work authorization,
compensation, experience, skills, demographic disclosure preferences, consent
preferences, and application-specific instructions.

Configuration is validated using strict nested Pydantic models. Unknown
schema fields and invalid types are rejected, while explicitly extensible
mappings remain supported.

Validation preserves the original configuration values without implicit
coercion or mutation.

See [`examples/profile.example.json`](examples/profile.example.json) for
the supported profile structure.

### `searches.yaml`
Job search queries, target titles, locations, and discovery providers. Configuration is validated before execution.


### `.env`

Runtime configuration, LLM providers, model selection, and application preferences.

```dotenv
# LLM configuration for scoring, tailoring, and cover letters
LLM_PROVIDER=codex
LLM_MODEL=MODEL

# Browser automation backend
APPLYPILOT_AGENT=codex

# Resume tailoring
APPLYPILOT_TAILOR_RESUME=false
```
| Variable | Description |
|---|---|
| `LLM_PROVIDER` | LLM provider: `gemini`, `openai`, `local`, or `codex` |
| `LLM_MODEL` | Model used for LLM-powered preparation stages |
| `APPLYPILOT_AGENT` | Application agent backend: `claude` or `codex` |
| `APPLYPILOT_MODEL` | Model used for application execution |
| `APPLYPILOT_TAILOR_RESUME` | Enable position-specific résumé tailoring. Defaults to `true`. |
| `APPLYPILOT_GMAIL_ENABLED` | Enable recruitment mailbox integration. Defaults to `false`. |
| `APPLYPILOT_SIMPLIFY_ENABLED` | Enable Simplify Copilot integration. Defaults to `false`. |
| `APPLYPILOT_WINDOW_SIZE` | Chrome window dimensions in `width,height` format. Defaults to `1024,768`. |
| `APPLYPILOT_VIEWPORT_SIZE` | Playwright viewport dimensions in `widthxheight` format. Defaults to `1280x900`. |
| `CHROME_PATH` | Override the browser executable path |
| `APPLYPILOT_DIR` | Override the application data directory. Defaults to `~/.applypilot/`. |

See [examples/.env.example](examples/.env.example) for an example
environment configuration.

*When tailoring is disabled, the original résumé is used for applications.*

### Packaged Configuration
- `runtime/config/resources/employers.yaml` - Workday employer registry
- `runtime/config/resources/greenhouse.yaml`, `runtime/config/resources/lever.yaml`, `runtime/config/resources/ashby.yaml` - Public ATS employer registries; optional overrides in `~/.applypilot/settings/`
- `runtime/config/resources/sites.yaml` - Direct career site configurations, blocked sites, base URLs, manual ATS domains
- [`searches.default.yaml`](src/applypilot_lab/runtime/config/resources/searches.default.yaml) - Default search configuration, complete example and initialization template

### Employer Exclusions

In `~/.applypilot/settings/searches.yaml`, configure hiring employers to skip:

```yaml
exclude_employers:
  - Example Company
  - ExampleCo  # Explicit alias, if needed
```

Matching is case-insensitive with whitespace, punctuation and common corporate
suffix normalization. It is not substring matching. Corporate ATS boards are
skipped before fetching; aggregator and SmartExtract results are filtered when
an employer is known. A separate employer column preserves identity without
confusing job boards with employers. Enrichment can resolve employer identity
from structured JobPosting metadata. Canonical aliases are checked when selecting
pending work or claiming applications, including targeted applications. Previously
stored rows and application history are retained. Removing a name restores
eligibility subject to all other filters and statuses. Legacy aggregator rows
without reliable employer metadata cannot be deterministically excluded until
rediscovery or enrichment resolves the name; an explicit conflict encountered
on a live posting is held for review rather than submitting an application.

### Runtime Layout

```text
~/.applypilot/
  settings/       # .env, profile.json, searches.yaml, resume files, ATS overrides
  db/             # applypilot.db, telemetry.db, memory.db, database backups
  learning/       # human-editable knowledge and generated Markdown views
  logs/
  reviews/
  apply-workers/
  chrome-workers/
  gmail/
  tailored_resumes/  # only created when tailoring produces work
  cover_letters/     # only created when cover generation produces work
  dashboard.html
```

The settings and database directories are the canonical runtime locations.
Generated document directories are created only as needed.
Set `APPLYPILOT_DIR` to a separate data directory if using both Laboratoire
and upstream ApplyPilot.


## CLI Reference
Both `applypilot` and `pilot` invoke the same CLI. Commands and options
are interchangeable.

### General

```bash
applypilot --version                # Display the installed version
applypilot init                     # Initialize configuration
applypilot doctor                   # Validate environment and configuration
applypilot doctor --check-boards    # Check public ATS employer boards
```

### Pipeline

#### Stage Selection

```bash
applypilot run                         # Execute all preparation stages
applypilot run discover enrich score   # Execute selected stages
applypilot run --dry-run               # Preview stages without execution
```

Available stages: `discover`, `enrich`, `score`, `tailor`, `cover`, `pdf`.

#### Discovery Providers

```bash
# Select a single discovery provider
applypilot run discover --source greenhouse

# Select multiple discovery providers
applypilot run discover --source greenhouse --source lever --source ashby
```

Available discovery sources: `jobspy`, `workday`, `greenhouse`,
`lever`, `ashby`, `smartextract`.

Without `--source`, the default discovery sequence is used.
Disabled ATS providers remain skipped.

The discovery summary reports new and existing records, errors,
attempts, elapsed time, and execution status (`ok`, `partial`,
`failed`, or `skipped`). A partial result indicates that some
discovery operations failed while others succeeded.

#### Execution and Concurrency

```bash
applypilot run --workers 4   # Shared worker count, subject to discovery cap
applypilot run --stream      # Execute stages concurrently

# Configure discovery and enrichment concurrency independently
applypilot run discover enrich score \
    --discovery-workers 2 \
    --enrichment-workers 4
```

#### Document Preparation

```bash
applypilot run --min-score 8         # Minimum score for tailoring and cover letters
applypilot run --validation strict   # Document validation mode
```

Supported validation modes:

- `lenient`: Skip LLM validation and ignore banned words.
- `normal`: Standard document validation (default).
- `strict`: Enforce strict document validation.


### Application Execution

```bash
applypilot apply                    # Execute eligible applications
applypilot apply --limit 10         # Limit the number of application attempts
applypilot apply --workers 3        # Set browser worker concurrency
applypilot apply --min-score 8      # Set the minimum fit score
applypilot apply --agent auto       # Automatically resolve the agent backend
applypilot apply --agent codex      # Select Codex
applypilot apply --agent claude     # Select Claude Code
applypilot apply --model MODEL      # Override the agent model
applypilot apply --dry-run          # Execute without final submission
applypilot apply --continuous       # Poll continuously for eligible vacancies
applypilot apply --headless         # Run browsers in headless mode
applypilot apply --show-log         # Enable terminal logging
applypilot apply --save-page        # Archive the final application review page
applypilot apply --url URL          # Target a specific vacancy
```

Options can be combined:

```bash
applypilot apply \
    --limit 10 \
    --workers 2 \
    --min-score 7 \
    --agent codex \
    --model MODEL \
    --save-page
```

Without `--limit`, application attempts are unlimited. Batch execution terminates when the application queue is exhausted; `--continuous` polls for newly available jobs.

Terminal logging is disabled by default. Detailed execution logs remain available under `~/.applypilot/logs/`.
Diagnostic exports, logs and review screenshots may contain personal data.
See [Security and Privacy](docs/security.md) before sharing these artefacts.

### Agent Learning

```bash
applypilot --agent-open-issues      # Display unresolved agent issues
applypilot --agent-resolve          # Resolve applicant knowledge gaps interactively
```

The pipeline status includes the number of unresolved agent issues.

Learning data is shared across workers and retained between execution
sessions.

#### Execution Diagnostics

- Timestamped execution logs are stored under `~/.applypilot/logs/`.
- `pipeline.log` records run-level diagnostics even when the queue is empty;
  `worker-N.log` is initialized before job acquisition and includes worker
  lifecycle events and agent transcripts. `chrome-N.log` captures browser output.
- Application runs acquire an advisory lock scoped to their runtime directory.
  A second runner is rejected before creating a run directory; the lock is
  released on process exit. Do not delete `.apply.lock` while a run is active.
- Final application review screenshots can be archived under `~/.applypilot/reviews/` using `--save-page`.
- Terminal logging is enabled explicitly with `--show-log`.

Application agents receive relevant recruitment account observations
rather than the complete account registry. Account hints are scoped to
the identified authentication realm, employer, and configured portal
identity, reducing unnecessary prompt context.

See [Shared Agent Learning](docs/agent-learning.md) for implementation
details and knowledge resolution behaviour.

### Application Management

```bash
applypilot apply --mark-applied URL                     # Record a manual submission
applypilot apply --mark-failed URL                      # Record a manual failure
applypilot apply --mark-failed URL --fail-reason REASON  # Record a failure with its reason
applypilot apply --reset-failed                         # Reset failed applications and attempt counts
applypilot apply --gen --url URL                        # Export a private diagnostic prompt
```

### Monitoring

```bash
applypilot status                   # Display pipeline statistics and score distributions
applypilot status --show-sources    # Include discovery source statistics
applypilot status --min-score 8     # Set the application readiness threshold
applypilot dashboard                # Open the HTML dashboard
```

The pipeline overview adapts to the résumé tailoring configuration. Tailoring and cover letter statistics are omitted when tailoring is disabled.

## Application Outcomes and Error Classification

Application outcomes are classified according to their underlying causes
rather than represented as a binary success or failure.

### Application Outcomes

| Status | Description |
|---|---|
| `applied` | Application submitted with explicit confirmation |
| `dry_run` | Application prepared without final submission |
| `failed` | Technical execution failure eligible for retry under the configured policy |
| `excluded` | Explicitly ineligible, expired, duplicate, or inapplicable vacancy |
| `needs_review` | Unresolved information, authorization, execution, or submission state requiring review |
| `human_required` | Requires direct human participation or involves a restricted workflow |

Application status and its associated reason are persisted separately,
allowing outcomes to be analyzed at different levels of granularity.

### Reason-Based Classification

The application launcher normalizes agent-reported outcomes according
to their underlying reasons.

| Classification | Representative Reasons |
|---|---|
| Eligibility | `not_eligible_location`, `not_eligible_salary`, `not_eligible_work_auth`, `not_eligible_employment_type`, `not_eligible_work_schedule` |
| Vacancy availability | `expired`, `already_applied`, `not_a_job_application` |
| Applicant knowledge and consent | `missing_screening_answer`, `missing_referral_source`, `consent_required`, `ambiguous_location` |
| Account access | `login_issue`, `account_required`, `sso_required`, `authentication_or_account_access` |
| Recruitment correspondence | `gmail_unavailable`, `gmail_auth_required`, `ambiguous_verification`, `email_delivery_timeout` |
| Human verification | `captcha`, `email_verification`, `mobile_verification`, `mfa_required`, `identity_verification` |
| Restricted workflows | `unsafe_verification`, `unsafe_permissions` |
| Access restrictions | `site_blocked`, `cloudflare`-related restrictions |
| Execution uncertainty | `submission_uncertain`, `no_result_line`, `execution_timeout`, `tool_call_limit` |
| Technical interaction | `field_interaction_error` |

Reason-based classification takes precedence over certain agent-reported
statuses. For example, an expired vacancy is classified as `excluded`,
while an unresolved login issue is classified as `needs_review`.

The listed reasons are representative rather than exhaustive.

### Retry Policy

Unprocessed vacancies and retry-eligible failed applications are selected
for autonomous execution, subject to the configured selection criteria.

Applications completed in dry-run mode remain eligible for subsequent
submission in live execution mode.

Automatic retries are subject to an attempt limit and retry interval.
Excluded applications and applications requiring review or human
participation are not automatically retried.

### Browser Interaction Diagnostics

Failed MCP tool calls are classified independently of application-level
outcomes to support granular execution diagnostics.

| Category | Description |
|---|---|
| `pointer_intercepted` | Another element intercepts pointer events |
| `element_not_visible` | Target element is hidden or not visible |
| `element_not_enabled` | Target element is disabled |
| `element_not_stable` | Target element is not sufficiently stable for interaction |
| `element_detached` | Target element has been detached from the DOM |
| `strict_mode_violation` | Locator resolves ambiguously |
| `stale_reference` | Element reference is no longer valid in the current snapshot |
| `browser_disconnected` | Browser or target connection has been lost |
| `cdp_protocol_error` | Chrome DevTools Protocol interaction failure |
| `file_upload_error` | File input or file chooser interaction failure |
| `approval_required` | Tool execution requires approval |
| `timeout` | Tool operation exceeds its permitted duration |
| `unknown_error` | Unclassified tool failure |

Individual tool failures do not necessarily constitute application
failures. Agents may recover from interaction errors during execution.

### Execution Constraints

Application execution is bounded by a per-attempt execution timeout
and MCP tool-call limit. Reaching either limit results in an application
requiring review rather than an unconditional retry.

Execution logs and persistent telemetry retain diagnostic information
for subsequent analysis.

### Success Rate

The live terminal dashboard displays worker activity, application outcomes,
and aggregate execution statistics.

The autonomous submission success rate is calculated as:

```
applied / (processed - excluded)
```

Historical `manual` records are retained for review; no new manual ATS
status is assigned by domain. Explicitly excluded vacancies are omitted from the denominator.
The success rate is not calculated during dry-run execution.

## Persistent Learning

Application agents share persistent operational memory and applicant
knowledge across workers and execution sessions.

### Knowledge Architecture

Learning data is stored under `~/.applypilot/learning/`.

| File | Description |
|---|---|
| `KNOWLEDGE.md` | Human-confirmed applicant knowledge supplementing `profile.json` |
| `EXPERIENCE_ANSWERS.md` | Human-authored narrative screening question-answer pairs |
| `MEMORY.md` | Learned operational lessons and registered recruitment accounts |
| `OPEN_ISSUES.md` | Unresolved knowledge gaps, instruction ambiguities, and technical limitations |
| `db/memory.db` | Persistent SQLite storage for reflections, lessons, accounts, issues and the rebuildable screening index |

### Agent Reflection

Each application agent is instructed to produce a structured reflection
containing its execution conclusion, reusable lessons, unresolved issues,
and recruitment account observations.

Registered accounts are scoped to the authentication realm and configured
portal identity. Account observations are retained independently of
application outcomes, without duplicating credentials.

Learned operational knowledge remains advisory; human-confirmed knowledge
supplements the applicant profile, with structured profile values taking
precedence.

### Interactive Knowledge Resolution

```bash
applypilot --agent-open-issues
applypilot --agent-resolve
```

The applicant selects issue numbers to group related gaps manually, authors
reference questions, and chooses whether each response belongs in factual
knowledge or the reusable screening answer bank. Narrative answers are saved
verbatim; factual clarifications are appended without rewriting unrelated
knowledge. The applicant can edit proposed facts to replace outdated values.
No LLM groups, summarizes or decides which issues to close. Proposed changes
and issue closures are reviewed before saving.

| Input | Behaviour |
|---|---|
| `/skip` | Leave the selected issue or group unresolved |
| `/back` | Undo the last staged group from the group-selection prompt |
| `/editor` | Enter a multiline answer in the configured editor |
| `/done` | Review proposed changes |
| `/quit` | Exit without saving |

*`MEMORY.md` and `OPEN_ISSUES.md` are generated views of the underlying
SQLite database.*

## Semantic Retrieval of Narrative Answers

> **agents shall employ retrieval-augmented screening with verbatim answer reuse, rather than retrieval-augmented text generation.** *(they are not great at it)*

Drawing on representation learning and information retrieval, Laboratoire
separates semantic matching from narrative composition. Instead of summarizing
human-authored responses into facts and asking an LLM to regenerate them,
the application agent retrieves compatible reference questions and reuses the
original answers verbatim. This preserves the applicant's technical precision,
qualifications and intended wording while reducing unnecessary generation.

### Corpus Representation

Human-authored narrative responses are maintained in
`~/.applypilot/learning/EXPERIENCE_ANSWERS.md`. Use level-two category
headings, level-three topic headings, and a one-line `**Question:**` marker
followed by the original answer. The SQLite index is refreshed on demand
when the source changes; deleted entries disappear from retrieval.

```markdown
## Software Engineering

### Backend development

**Question:** Describe your backend engineering experience.

human-provided first-person narrative answer goes here.
```

### Neural Embedding and Similarity Search

Install the optional local embedding dependency with `uv sync --all-extras`
(or include the `screening` extra with your usual extras). The default CPU
model is `BAAI/bge-small-en-v1.5` via FastEmbed; its files are downloaded on
first semantic search and cached under `~/.applypilot/screening-models/`.
FastEmbed runs the pretrained BERT-based encoder locally through ONNX Runtime.
The default model produces 384-dimensional embeddings of reference questions
and their category/title context (not answer bodies). Normalized vectors are
cached in SQLite and ranked by exact cosine similarity; a separate vector
service is unnecessary at this scale.

Inference is local; no embedding API receives the applicant's text. Set
`APPLYPILOT_SCREENING_EMBEDDINGS=lexical` in `settings/.env` to disable neural
inference, or `APPLYPILOT_SCREENING_MODEL` to another supported FastEmbed
model. If the optional dependency/model is unavailable, search uses lexical
ranking and reports the fallback. Exact reference matches need no model.

### Agent Integration

Both supported application agents receive a read-only screening MCP tool.
Agents retrieve candidate answers by question similarity and use a compatible
answer verbatim instead of generating new prose. Similarity is not proof of
suitability; unmatched mandatory narrative fields are held for human review.
Numeric and factual fields continue to use confirmed applicant information.
The model still selects and enters answers; verbatim entry is a prompt policy,
not a deterministic browser-fill guarantee.

See [Dense Semantic Retrieval](docs/dense-semantic-retrieval.md)
for the model architecture, mathematical formulation, indexing
strategy, design rationale and retrieval evaluation methodology,
and [Shared Agent Learning](docs/agent-learning.md) for the
human-controlled resolution workflow.

## Execution Telemetry

ApplyPilot maintains persistent execution telemetry independently of
application state, enabling historical analysis of application outcomes,
computational expenditure, and execution efficiency.

Telemetry is stored in `~/.applypilot/db/telemetry.db`.

| Table / View | Description |
|---|---|
| `runs` | Execution sessions, agent configuration, timestamps, and Git versions |
| `application_attempts` | Individual application attempts and execution measurements |
| `run_usage` | Aggregated execution and token usage statistics per run |
| `attempt_usage` | Detailed execution and token usage statistics per application attempt |

Recorded measurements include application outcomes, execution duration,
browser tool calls, model usage, reasoning tokens when available, and
provider-reported costs.

### Token Economics

The live application dashboard displays cumulative model usage across
workers.

| Metric | Description |
|---|---|
| Input tokens | Total cumulative input tokens across model invocations |
| Cached input tokens | Input tokens served from the provider's prompt cache |
| Uncached input tokens | Input tokens not served from the read cache |
| Output tokens | Tokens generated by the model |
| Cache hit rate | Proportion of input tokens served from the cache |

Usage is normalized across supported agent backends. Missing or incomplete
provider measurements are tracked separately rather than assumed to be zero.

Cache utilization measures computational reuse, not information relevance
or application quality. Execution efficiency should be evaluated alongside
application outcomes, duration, and token expenditure.

### Historical Analysis

```sql
SELECT *
FROM run_usage
ORDER BY started_at DESC;
```

```sql
SELECT
    status,
    reason,
    COUNT(*) AS attempts,
    AVG(duration_ms) / 1000.0 AS avg_duration_seconds,
    SUM(input_tokens) AS input_tokens,
    SUM(output_tokens) AS output_tokens
FROM attempt_usage
GROUP BY status, reason
ORDER BY attempts DESC;
```

Source provenance is recorded as the full Git commit hash, with a `-dirty`
suffix for modified local checkouts. Git installations use the resolved
commit in PEP 610 distribution metadata. The revision remains unknown if
neither source is available; the current remote HEAD is never substituted.

Underlying timestamps are stored in UTC. The `run_usage` view presents
timestamps in the querying system's local timezone.

### Usage Exhaustion

When the configured agent reports quota exhaustion, ApplyPilot stops
application execution across workers without treating quota exhaustion
as an ordinary application failure.

Interrupted jobs are released for subsequent execution. Applications
with uncertain submission states are retained for manual review to
avoid duplicate submissions.

Execution terminates with exit code `75` when agent usage exhaustion
is detected, allowing external orchestration to distinguish exhausted
usage allowances from ordinary execution failures.

## Gmail Integration (Optional)

ApplyPilot supports read-only Gmail access for authorized recruitment
portal registration workflows. A dedicated Gmail account is recommended
to isolate automated account registration from personal correspondence.

### Google OAuth Setup

1. Create a project in the [Google Cloud Console](https://console.cloud.google.com/).
2. Enable the Gmail API.
3. Configure the OAuth consent screen with an External audience
   and add your dedicated Gmail account as a test user.
4. Create an OAuth client ID of type **Desktop app**.
5. Configure the following OAuth scope:

   ```
   https://www.googleapis.com/auth/gmail.readonly
   ```

6. Download the OAuth client credentials and save them to:

   ```
   ~/.applypilot/gmail/credentials.json
   ```

Refer to the [official Gmail API quickstart](https://developers.google.com/workspace/gmail/api/quickstart/python)
for detailed Google Cloud configuration instructions.

### Configuration

Ensure ApplyPilot-Laboratoire is installed with the `gmail` extra.
See [Installation](#installation).

Configure the recruitment portal credentials in `profile.json`:

```json
"portal_credentials": {
  "email": "your-dedicated-account@gmail.com",
  "password": "your-portal-password"
}
```

The portal password is not your Gmail password. Your professional
contact email remains separately configured under `personal.email`.

### Authorization

Run the following command to initiate OAuth authorization:

```bash
python -m applypilot_lab.automation.integrations.gmail
```

Authorize the dedicated Gmail account in the browser.
The resulting OAuth token is stored locally at
`~/.applypilot/gmail/token.json`.

Enable the integration in `.env`:

```bash
APPLYPILOT_GMAIL_ENABLED=true
```

> **Note:** OAuth refresh tokens issued while the Google Cloud
> application is in Testing mode expire after seven days.
> Reauthorization may be required.

### Recruitment email diagnostics

Run `applypilot doctor` to check the authorized mailbox. Both Codex and
Claude receive the scoped Gmail MCP integration when enabled.
The mailbox tool checks recent employer-related verification delivery
metadata only, not message bodies, codes, or authentication links.
Concurrent workers cannot acquire jobs for the same identified employer
while another application is in progress.

Applications requiring human verification are recorded for manual review.
Workers close their browser normally and continue processing eligible jobs;
no timed intervention window is required.

### Supervised correspondence

The same Gmail MCP module also supports a user-supervised correspondence
mode with read-only email search and message-body retrieval:

```bash
python -m applypilot_lab.automation.integrations.gmail_mcp --correspondence
```

Use this mode only with a supervised MCP client. Application workers retain
the default scoped tools and cannot select correspondence mode while their
application context is present. Existing `gmail_reader_mcp` configurations
remain compatible through a forwarding entry point.

### Security and Privacy

- Gmail access is restricted to read-only OAuth permissions.
- Use a dedicated mailbox rather than your personal email account.
- Never commit OAuth credentials or tokens to version control.
- Verification requiring direct human participation remains manual.


## Simplify Copilot Integration (Optional)

ApplyPilot supports [Simplify Copilot](https://simplify.jobs/copilot) as an
optional autofill provider for supported application forms.

When enabled, Simplify Copilot performs initial form completion, while
the application agent addresses outstanding mandatory fields, validation
requirements, and application-specific questions.
ApplyPilot detects and activates visible Simplify controls using a dedicated
Python Playwright MCP tool connected to the existing worker browser. The tool
returns readiness and activation status without sending repeated snapshots to
the model. Visual fallback remains available when semantic detection fails.

### Configuration

Ensure ApplyPilot-Laboratoire is installed with the `simplify` extra.
See [Installation](#installation).

The required MCP dependency is also included in the `gmail` extra.

Install and configure the Simplify Copilot extension in the Chrome
profile used by ApplyPilot.

Enable the integration in `.env`:

```dotenv
APPLYPILOT_SIMPLIFY_ENABLED=true
```

When disabled, ApplyPilot uses native agent-driven form completion
without requiring an external autofill extension.

*Defaults to `false`.*

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and testing.
See [CHANGELOG.md](CHANGELOG.md) for release history.

## Attribution and License

ApplyPilot-Laboratoire is derived from
[ApplyPilot](https://github.com/Pickle-Pixel/ApplyPilot),
originally developed by [Pickle-Pixel](https://github.com/Pickle-Pixel).

The work of the original author and upstream contributors is gratefully
acknowledged.

This fork is distributed under the
[GNU Affero General Public License v3.0](LICENSE),
retaining the licensing terms of the upstream project.

### Discovery request budgets

The optional `discovery` section of `settings/searches.yaml` controls discovery
concurrency, request pacing, retry limits, JobSpy result limits and Workday detail
cache lifetime. See the packaged `searches.default.yaml` for defaults.

`pilot run discover enrich score -w 4` uses at most the configured discovery
worker count (default 1) and four enrichment workers. Explicit
`--discovery-workers` and `--enrichment-workers` override those stage counts,
without disabling the direct HTTP request budgets.

Direct Workday and public ATS requests honour Retry-After (including HTTP dates),
use bounded backoff, and defer further provider requests when the rate limit
cannot be safely retried. Partial results remain stored. JobSpy is invoked
separately per board; logged errors are treated as incomplete searches and a
logged 429 defers that board for the remainder of the run. JobSpy controls its
internal HTTP calls, so the outer scheduler cannot enforce per-request limits
or read swallowed response headers. SmartExtract paces top-level navigation
and filters non-JSON resources before the LLM judge; it does not control all
subresource requests. Browser navigation 429s defer the affected host.
Enrichment shares known provider cooldowns; deferred jobs remain pending
and are not retried in streaming mode during the same pipeline run.

Cooldowns are process-local; do not immediately restart a rate-limited crawl.
Workday caches successful details for 24 hours by default, invalidating on
listing title/location changes. Cache entries are stored in the existing jobs
database. A zero cache lifetime disables cache reads and writes.
