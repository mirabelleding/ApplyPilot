<!-- logo here -->

> **⚠️ ApplyPilot** is the original open-source project, created by [Pickle-Pixel](https://github.com/Pickle-Pixel) and first published on GitHub on **February 17, 2026**. We are **not affiliated** with applypilot.app, useapplypilot.com, or any other product using the "ApplyPilot" name. These sites are **not associated with this project** and may misrepresent what they offer. If you're looking for the autonomous, open-source job application agent — you're in the right place.

# ApplyPilot

**Applied to 1,000 jobs in 2 days. Fully autonomous. Open source.**

[![PyPI version](https://img.shields.io/pypi/v/applypilot?color=blue)](https://pypi.org/project/applypilot/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: AGPL-3.0](https://img.shields.io/badge/license-AGPL--3.0-green.svg)](LICENSE)
[![GitHub stars](https://img.shields.io/github/stars/Pickle-Pixel/ApplyPilot?style=social)](https://github.com/Pickle-Pixel/ApplyPilot)
[![ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/S6S01UL5IO)


https://github.com/user-attachments/assets/7ee3417f-43d4-4245-9952-35df1e77f2df


## About This Fork

Built upon the original ApplyPilot with an emphasis on application
success, execution efficiency, adaptability, and user experience.

Developed around the idea that autonomous systems should evolve through
experience, reduce repetitive intervention, and accommodate individual
preferences without introducing unnecessary complexity.

## What It Does

ApplyPilot is a 6-stage autonomous job application pipeline. It discovers jobs across 5+ boards, scores them against your resume with AI, tailors your resume per job, writes cover letters, and **submits applications for you**. It navigates forms, uploads documents, answers screening questions, all hands-free.

Three commands. That's it.

```bash
pip install applypilot
pip install --no-deps python-jobspy && pip install pydantic tls-client requests markdownify regex
applypilot init          # one-time setup: resume, profile, preferences, API keys
applypilot doctor        # verify your setup — shows what's installed and what's missing
applypilot run           # discover > enrich > score > tailor > cover letters
applypilot run -w 4      # same but parallel (4 threads for discovery/enrichment)
applypilot apply         # autonomous browser-driven submission
applypilot apply -w 3    # parallel apply (3 Chrome instances)
applypilot apply --dry-run  # fill forms without submitting
```

> **Why two install commands?** `python-jobspy` pins an exact numpy version in its metadata that conflicts with pip's resolver, but works fine at runtime with any modern numpy. The `--no-deps` flag bypasses the resolver; the second command installs jobspy's actual runtime dependencies. Everything except `python-jobspy` installs normally.

---

## Two Paths

### Full Pipeline (recommended)
**Requires:** Python 3.11+, Node.js (for npx), Gemini API key (free), Claude Code CLI, Chrome

Runs all 6 stages, from job discovery to autonomous application submission. This is the full power of ApplyPilot.

### Discovery + Tailoring Only
**Requires:** Python 3.11+, Gemini API key (free)

Runs stages 1-5: discovers jobs, scores them, tailors your resume, generates cover letters. You submit applications manually with the AI-prepared materials.

---

## The Pipeline

| Stage | What Happens |
|-------|-------------|
| **1. Discover** | Discovers vacancies via JobSpy, Workday, Greenhouse, Lever, Ashby, and direct career sites; tracks availability and canonical vacancy identities |
| **2. Enrich** | Fetches full job descriptions via JSON-LD, CSS selectors, or AI-powered extraction |
| **3. Score** | AI rates every job 1-10 based on your resume and preferences. Only high-fit jobs proceed |
| **4. Tailor** | AI rewrites your resume per job: reorganizes, emphasizes relevant experience, adds keywords. Never fabricates |
| **5. Cover Letter** | AI generates a targeted cover letter per job |
| **6. Auto-Apply** | Claude Code navigates application forms, fills fields, uploads documents, answers questions, and submits |

Each stage is independent. Run them all or pick what you need.

---

## ApplyPilot vs The Alternatives

| Feature | ApplyPilot | AIHawk | Manual |
|---------|-----------|--------|--------|
| Job discovery | 5 boards + Workday + direct sites | LinkedIn only | One board at a time |
| AI scoring | 1-10 fit score per job | Basic filtering | Your gut feeling |
| Resume tailoring | Per-job AI rewrite | Template-based | Hours per application |
| Auto-apply | Full form navigation + submission | LinkedIn Easy Apply only | Click, type, repeat |
| Supported sites | Indeed, LinkedIn, Glassdoor, ZipRecruiter, Google Jobs, 46 Workday portals, 28 direct sites | LinkedIn | Whatever you open |
| License | AGPL-3.0 | MIT | N/A |

---

## Requirements

| Component | Required For | Details |
|-----------|-------------|---------|
| Python 3.11+ | Everything | Core runtime |
| Node.js 18+ | Auto-apply | Needed for `npx` to run Playwright MCP server |
| Gemini API key | Scoring, tailoring, cover letters | Free tier (15 RPM / 1M tokens/day) is enough |
| Chrome/Chromium | Auto-apply | Auto-detected on most systems |
| Claude Code CLI | Auto-apply | Install from [claude.ai/code](https://claude.ai/code) |

**Gemini API key is free.** Get one at [aistudio.google.com](https://aistudio.google.com). OpenAI and local models (Ollama/llama.cpp) are also supported.

### Optional

| Component | What It Does |
|-----------|-------------|
| CapSolver API key | Solves CAPTCHAs during auto-apply (hCaptcha, reCAPTCHA, Turnstile, FunCaptcha). Without it, CAPTCHA-blocked applications just fail gracefully |

> **Note:** python-jobspy is installed separately with `--no-deps` because it pins an exact numpy version in its metadata that conflicts with pip's resolver. It works fine with modern numpy at runtime.

---

## Configuration

All generated by `applypilot init`:

### `profile.json`
Your personal data in one structured file: contact info, work authorization, compensation, experience, skills, resume facts (preserved during tailoring), and EEO defaults. Powers scoring, tailoring, and form auto-fill.

### `searches.yaml`
Job search queries, target titles, locations, and discovery providers. Configuration is validated before execution.
*Unknown posting dates are retained. Failed board requests do not mark vacancies closed. Remote eligibility is inferred from available posting metadata and must still be verified before applying.*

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
| `LLM_MODEL` | Model used for LLM-powered pipeline stages |
| `APPLYPILOT_AGENT` | Browser automation backend: `claude` or `codex` |
| `APPLYPILOT_TAILOR_RESUME` | Use tailored résumés (`true`) or the original résumé (`false`). Defaults to `true`. |
| `APPLYPILOT_SIMPLIFY_ENABLED` | Enable Simplify Copilot autofill integration. Defaults to `false`. |

*When tailoring is disabled, the original résumé is used for applications.*

### Package configs (shipped with ApplyPilot)
- `config/employers.yaml` - Workday employer registry
- `config/greenhouse.yaml`, `config/lever.yaml`, `config/ashby.yaml` - Public ATS employer registries; optional overrides in `~/.applypilot/`
- `config/sites.yaml` - Direct career sites (30+), blocked sites, base URLs, manual ATS domains
- `config/searches.example.yaml` - Example search configuration

---

## How Stages Work

### Discover
Queries supported job boards via JobSpy, Workday employer portals, Greenhouse, Lever and Ashby public APIs, and direct career sites via SmartExtract. Tracks board health and ATS vacancy availability. Original discovery records are retained; recognized duplicate vacancies share a canonical processing queue for enrichment, scoring, tailoring, cover letters, and application acquisition.

### Enrich
Visits each job URL and extracts the full description. 3-tier cascade: JSON-LD structured data, then CSS selector patterns, then AI-powered extraction for unknown layouts.

### Score
AI scores every job 1-10 against your profile. 9-10 = strong match, 7-8 = good, 5-6 = moderate, 1-4 = skip. Only jobs above your threshold proceed to tailoring.

### Tailor
Generates a custom resume per job: reorders experience, emphasizes relevant skills, incorporates keywords from the job description. Your `resume_facts` (companies, projects, metrics) are preserved exactly. The AI reorganizes but never fabricates.

### Cover Letter
Writes a targeted cover letter per job referencing the specific company, role, and how your experience maps to their requirements.

### Auto-Apply
Claude Code launches a Chrome instance, navigates to each application page, detects the form type, fills personal information and work history, uploads the tailored resume and cover letter, answers screening questions with AI, and submits. A live dashboard shows progress in real-time.

The Playwright MCP server is configured automatically at runtime per worker. No manual MCP setup needed.

```bash
# Utility modes (no Chrome/Claude needed)
applypilot apply --mark-applied URL    # manually mark a job as applied
applypilot apply --mark-failed URL     # manually mark a job as failed
applypilot apply --reset-failed        # reset all failed jobs for retry
applypilot apply --gen --url URL       # generate prompt file for manual debugging
```

---

## CLI Reference

### General

```bash
applypilot --version                    # Display installed version
applypilot init                         # First-time setup
applypilot doctor                       # Verify environment and configuration
applypilot doctor --check-boards        # Check public ATS employer boards
```

### Pipeline

```bash
applypilot run                          # Run all pipeline stages
applypilot run discover enrich score    # Run selected stages
applypilot run discover --source greenhouse  # Run a single discovery provider
applypilot run --workers 4              # Parallel discovery/enrichment
applypilot run --stream                 # Concurrent pipeline execution
applypilot run --min-score 8            # Override score threshold
applypilot run --dry-run                # Preview pipeline execution
applypilot run --validation lenient     # Relax validation
applypilot run --validation normal      # Standard validation (default)
applypilot run --validation strict      # Strict validation
```

Available stages: `discover`, `enrich`, `score`, `tailor`, `cover`, `pdf`.

Available discovery sources: `jobspy`, `workday`, `greenhouse`, `lever`, `ashby`, `smartextract`.

Repeat `--source` to select multiple providers:

```bash
applypilot run discover --source greenhouse --source lever --source ashby --workers 4
```

Without `--source`, the default discovery sequence is used. Disabled ATS providers remain skipped. The discovery summary reports new and existing records, errors, attempts, elapsed time, and status (`ok`, `partial`, `failed`, or `skipped`). A partial result indicates that some discovery operations failed while others succeeded.

### Auto-Apply

```bash
applypilot apply                        # Process available applications
applypilot apply --limit 10             # Limit application attempts
applypilot apply --workers 3            # Parallel browser workers
applypilot apply --min-score 8          # Minimum fit score
applypilot apply --agent codex          # Use Codex CLI
applypilot apply --agent claude         # Use Claude Code CLI
applypilot apply --model MODEL          # Override agent model
applypilot apply --dry-run              # Preview without submitting
applypilot apply --continuous           # Poll for new jobs indefinitely
applypilot apply --headless             # Headless browser execution
applypilot apply --show-log             # Display terminal logs
applypilot apply --save-page            # Archive final review page screenshots
applypilot apply --url URL              # Target a specific application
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

Terminal logging is hidden by default. Detailed execution logs remain available under `~/.applypilot/logs/`.

### Agent Learning

```bash
applypilot --agent-open-issues          # Display outstanding issues
applypilot --agent-resolve              # Interactive knowledge resolution
applypilot --agent-curate               # Consolidate and curate learned memory
```

The pipeline status includes the number of unresolved agent issues.

Learning data is shared across workers and retained between execution
sessions.

### Application Outcomes

Applications are classified into distinct outcomes rather than a binary success/failure result.

| Status | Description |
|---|---|
| `applied` | Application successfully submitted |
| `failed` | Recoverable execution failure |
| `excluded` | Ineligible or inapplicable job posting |
| `needs_review` | Requires additional applicant information, configuration, or clarification |
| `human_required` | Requires direct human participation, such as CAPTCHA or identity verification |

Only unprocessed and retry-eligible failed applications are selected for autonomous execution.

The live terminal dashboard displays worker activity, processed application counts, unsuccessful attempts, aggregate application outcomes, and a dynamically coloured success rate.

The success rate measures successful autonomous submissions relative to applicable processed jobs, excluding jobs classified as `excluded`.

#### Execution Diagnostics

- Timestamped execution logs are stored under `~/.applypilot/logs/`.
- Final application review screenshots can be archived under `~/.applypilot/reviews/` using `--save-page`.
- Terminal logging is enabled explicitly with `--show-log`.


### Application Management

```bash
applypilot apply --mark-applied URL     # Manually mark as applied
applypilot apply --mark-failed URL      # Manually mark as failed
applypilot apply --mark-failed URL --fail-reason REASON
applypilot apply --reset-failed         # Reset failed applications for retry
applypilot apply --gen --url URL        # Generate an application prompt
```

### Monitoring

```bash
applypilot status                       # Pipeline overview and score distribution
applypilot status --show-sources        # Include job counts by discovery source
applypilot dashboard                    # Open HTML dashboard
```

The pipeline overview adapts to the résumé tailoring configuration. Tailoring and cover letter statistics are omitted when tailoring is disabled.

## Persistent Learning

Application agents share persistent operational memory and applicant
knowledge across workers and execution sessions.

### Knowledge Architecture

Learning data is stored under `~/.applypilot/learning/`.

| File | Description |
|---|---|
| `KNOWLEDGE.md` | Human-confirmed applicant knowledge supplementing `profile.json` |
| `MEMORY.md` | Learned operational lessons and registered recruitment accounts |
| `OPEN_ISSUES.md` | Unresolved knowledge gaps, instruction ambiguities, and technical limitations |
| `memory.db` | Persistent SQLite storage for reflections, lessons, accounts, and issues |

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

Related applicant knowledge gaps are consolidated into generalized questions.
Responses are provided interactively in natural language.

The configured agent consolidates responses with existing knowledge and
presents proposed changes for approval. Upon approval, `KNOWLEDGE.md`
is updated and addressed issues are marked as resolved.

| Input | Behaviour |
|---|---|
| `/skip` | Skip the current question |
| `/back` | Return to the previous question |
| `/done` | Review proposed changes |
| `/quit` | Exit without saving |

*`MEMORY.md` and `OPEN_ISSUES.md` are generated views of the underlying
SQLite database.*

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

Install the optional Gmail dependencies:

```bash
pip install -e ".[gmail]"
```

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
python -m applypilot.integrations.gmail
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
python -m applypilot.integrations.gmail_mcp --correspondence
```

Use this mode only with a supervised MCP client. Application workers retain
the default scoped tools and cannot select correspondence mode while their
application context is present. Existing `gmail_reader_mcp` configurations
remain compatible through a forwarding entry point.

### Security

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

Install the optional MCP dependency (already included in the Gmail extra):

```bash
pip install -e ".[simplify]"
```

Install and configure the Simplify Copilot extension in the Chrome
profile used by ApplyPilot.

Enable the integration in `.env`:

```dotenv
APPLYPILOT_SIMPLIFY_ENABLED=true
```

When disabled, ApplyPilot uses native agent-driven form completion
without requiring an external autofill extension.

*Defaults to `false`.*

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup, coding standards, and PR guidelines.

---

## License

ApplyPilot is licensed under the [GNU Affero General Public License v3.0](LICENSE).

You are free to use, modify, and distribute this software. If you deploy a modified version as a service, you must release your source code under the same license.
