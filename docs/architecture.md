# Architecture

The preparation pipeline and application execution are independent orchestration layers.
The public commands, runtime configuration filenames, database schemas and application
outcome values are unchanged by the structural refactor.

| Package | Responsibility |
|---|---|
| `ai/` | Autonomous agent protocol adapters, model clients and response parsing |
| `apply/` | Application management, outcome policies, prompts and execution |
| `cli/` | Command registration, command handlers and initialization wizard |
| `config/` | Runtime configuration, validated schemas and packaged YAML resources |
| `documents/` | Résumé ingestion, tailoring, cover letters, validation and PDF rendering |
| `infrastructure/` | Shared process, network, browser, provenance, security and telemetry services |
| `integrations/` | Optional external services and MCP servers |
| `learning/` | Persistent applicant knowledge, account observations and agent reflection |
| `pipeline/` | Preparation stage orchestration |
| `ui/` | Terminal and HTML presentation |
| `vacancies/` | Identity, canonicalization, discovery, enrichment, scoring and storage |

## Execution lifecycle

`apply.execution.runner` creates one run control, browser manager and dashboard.
Workers claim vacancies transactionally through `execution.scheduling`, execute
one session through `execution.session`, and persist classified outcomes.
`ai.agents.events` translates provider streams into normalized events; the
application stream consumer owns telemetry, dashboard updates, limits and cancellation.

The Claude and Codex tool-count and quota policies are preserved independently.
Chrome cleanup only terminates processes owned by the run; an occupied CDP port is
reported rather than treated as proof of ownership. Fixed runtime paths and ports
still assume a single execution per application data directory.

## Compatibility

Install the distribution rather than importing individual implementation files
from a source directory. The `applypilot` and `pilot` console commands and existing
MCP module entry points are retained. Internal import paths have changed.

Employer exclusions remain a separate feature: reliable employer identity and
source-independent enforcement require an explicit vacancy-domain change.
