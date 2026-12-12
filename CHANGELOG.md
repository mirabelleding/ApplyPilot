# Laboratoire Development
Selected changes introduced by ApplyPilot-Laboratoire.
Git history provides the detailed development record.

## [0.4.0] — Unreleased

### Added

- Introduced run-scoped persistent diagnostics and early worker logs; prevented
  concurrent application runners within the same runtime directory.

- Introduced a human-authored narrative screening answer bank and retrieval-augmented screening with verbatim answer reuse rather than generative synthesis.
- Integrated local BGE semantic embeddings through FastEmbed/ONNX Runtime, persistent SQLite vector caching, exact cosine similarity ranking and lexical fallback, exposed through a read-only screening MCP tool for Claude and Codex.
- Introduced employer exclusions across discovery and canonical work queues, with reversible preferences and explicit employer identity.

- Introduced Codex support for preparation and browser-driven application execution.
- Expanded public ATS discovery with posting freshness tracking, geographic filtering and canonical vacancy deduplication.
- Introduced persistent agent learning, grouped knowledge resolution and scoped recruitment account hints.
- Integrated optional Simplify Copilot and read-only recruitment mailbox services.
- Introduced persistent execution telemetry, normalized token usage and quota exhaustion handling.
- Introduced strict nested Pydantic configuration validation.
- Added configurable browser dimensions and the `pilot` CLI alias.
- Enabled automated cross-version testing on Python 3.11–3.13.
- Introduced Git source provenance for installed distributions and local checkout dirty-state detection.
- Encapsulated agent process management and cancellation logic in a run-scoped control object.
- Enhanced sensitive artefact handling, credential redaction and security documentation.

### Changed

- Replaced LLM-driven knowledge consolidation and issue grouping with human-controlled grouping, direct narrative answer persistence, targeted factual clarifications and explicit issue closure.
- Documented the limitations of LLM-generated résumé quality and the design rationale for retrieval-augmented screening.
- Organized runtime settings and SQLite databases into dedicated directories.
- Created generated resume and cover letter directories only when their respective stages need them.

- Restructured the package into cohesive functional subsystems, grouping automation, interfaces and runtime infrastructure.
- Decomposed application orchestration, worker coordination, session supervision and backend-specific event processing.
- Replaced global dashboard and browser process state with run-scoped instances.
- Separated vacancy scoring from application document preparation.
- Consolidated shared networking, process management and LLM response parsing infrastructure.
- Reorganized configuration schemas, loaders and packaged YAML resources while preserving runtime configuration paths.
- Renamed the distribution to `applypilot-laboratoire` and the import namespace to `applypilot_lab`; retained the `applypilot` and `pilot` console commands.
- Resolved version information from installed package metadata.
- Reorganized the README, example configurations and development documentation.

### Removed

- Removed inherited manual ATS domain detection while preserving historical application records.
- Removed obsolete CI and PyPI publication workflows.


# Upstream release history

Release notes from the original ApplyPilot project,
retained for historical reference and provenance.

## [0.2.0] - 2026-02-17

### Added
- **Parallel workers for discovery/enrichment** - `applypilot run --workers N` enables
  ThreadPoolExecutor-based parallelism for Workday scraping, smart extract, and detail
  enrichment. Default is sequential (1); power users can scale up.
- **Apply utility modes** - `--gen` (generate prompt for manual debugging), `--mark-applied`,
  `--mark-failed`, `--reset-failed` flags on `applypilot apply`
- **Dry-run mode** - `applypilot apply --dry-run` fills forms without clicking Submit
- **5 new tracking columns** - `agent_id`, `last_attempted_at`, `apply_duration_ms`,
  `apply_task_id`, `verification_confidence` for better apply-stage observability
- **Manual ATS detection** - `manual_ats` list in `config/sites.yaml` skips sites with
  unsolvable CAPTCHAs (e.g. TCS iBegin)
- **Qwen3 `/no_think` optimization** - automatically saves tokens when using Qwen models
- **`config.DEFAULTS`** - centralized dict for magic numbers (`min_score`, `max_apply_attempts`,
  `poll_interval`, `apply_timeout`, `viewport`)

### Fixed
- **Config YAML not found after install** - moved `config/` into the package at
  `src/applypilot/config/` so YAML files (employers, sites, searches) ship with `pip install`
- **Search config format mismatch** - wizard wrote `searches:` key but discovery code
  expected `queries:` with tier support. Aligned wizard output and example config
- **JobSpy install isolation** - removed python-jobspy from package dependencies due to
  broken numpy==1.26.3 exact pin in jobspy metadata. Installed separately with `--no-deps`
- **Scoring batch limit** - default limit of 50 silently left jobs unscored across runs.
  Changed to no limit (scores all pending jobs in one pass)
- **Missing logging output** - added `logging.basicConfig(INFO)` so per-job progress for
  scoring, tailoring, and cover letters is visible during pipeline runs

### Changed
- **Blocked sites externalized** - moved from hardcoded sets in launcher.py to
  `config/sites.yaml` under `blocked:` key
- **Site base URLs externalized** - moved from hardcoded dict in detail.py to
  `config/sites.yaml` under `base_urls:` key
- **SSO domains externalized** - moved from hardcoded list in prompt.py to
  `config/sites.yaml` under `blocked_sso:` key
- **Prompt improvements** - screening context uses `target_role` from profile,
  salary section includes `currency_conversion_note` and dynamic hourly rate examples
- **`acquire_job()` fixed** - writes `agent_id` and `last_attempted_at` to proper columns
  instead of misusing `apply_error`
- **`profile.example.json`** - added `currency_conversion_note` and `target_role` fields

## [0.1.0] - 2026-02-17

### Added
- 6-stage pipeline: discover, enrich, score, tailor, cover letter, apply
- Multi-source job discovery: Indeed, LinkedIn, Glassdoor, ZipRecruiter, Google Jobs
- Workday employer portal support (46 preconfigured employers)
- Direct career site scraping (28 preconfigured sites)
- 3-tier job description extraction cascade (JSON-LD, CSS selectors, AI fallback)
- AI-powered job scoring (1-10 fit scale with rationale)
- Resume tailoring with factual preservation (no fabrication)
- Cover letter generation per job
- Autonomous browser-based application submission via Playwright
- Interactive setup wizard (`applypilot init`)
- Cross-platform Chrome/Chromium detection (Windows, macOS, Linux)
- Multi-provider LLM support (Gemini, OpenAI, local models via OpenAI-compatible endpoints)
- Pipeline stats and HTML results dashboard
- YAML-based configuration for employers, career sites, and search queries
- Job deduplication across sources
- Configurable score threshold filtering
- Safety limits for maximum applications per run
- Detailed application results logging
