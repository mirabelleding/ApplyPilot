# Architecture

The preparation pipeline and application execution are independent orchestration layers.
The distribution is `applypilot-laboratoire`; its Python namespace is `applypilot_lab`.
Runtime data remains under `~/.applypilot/`. Database schemas and application
outcome values are unchanged by this structural refactor.

The top-level packages separate vacancy processing, document preparation, pipeline
orchestration, agentic automation, interfaces and runtime infrastructure.

| Package | Responsibility |
|---|---|
| `automation/ai/` | Autonomous agent protocol adapters, model clients and response parsing |
| `automation/apply/` | Application management, outcome policies, prompts and execution |
| `interfaces/cli/` | Command registration, command handlers and initialization wizard |
| `runtime/config/` | Runtime configuration, validated schemas and packaged YAML resources |
| `documents/` | Résumé ingestion, tailoring, cover letters, validation and PDF rendering |
| `runtime/infrastructure/` | Shared process, network, browser, provenance, security and telemetry services |
| `automation/integrations/` | Optional external services and MCP servers |
| `automation/learning/` | Persistent applicant knowledge, account observations and agent reflection |
| `pipeline/` | Preparation stage orchestration |
| `interfaces/ui/` | Terminal and HTML presentation |
| `vacancies/` | Identity, canonicalization, discovery, enrichment, scoring and storage |

## Execution lifecycle

`automation.apply.execution.runner` creates one run control, browser manager and dashboard.
Workers claim vacancies transactionally through `execution.scheduling`, execute
one session through `execution.session`, and persist classified outcomes.
`automation.ai.agents.events` translates provider streams into normalized events; the
application stream consumer owns telemetry, dashboard updates, limits and cancellation.

The Claude and Codex tool-count and quota policies are preserved independently.
Chrome cleanup only terminates processes owned by the run; an occupied CDP port is
reported rather than treated as proof of ownership. Fixed runtime paths and ports
still assume a single execution per application data directory.

## Compatibility

Install the distribution rather than importing individual implementation files
from a source directory. The `applypilot` and `pilot` console commands invoke Laboratoire.
MCP module entry points and internal imports use the new `applypilot_lab` namespace.

Employer exclusion belongs to the vacancy domain. `vacancies.exclusions`
normalizes explicit employer identities and supplies a connection-local eligible
work queue over canonical aliases. Discovery providers reject known excluded
employers early; enrichment persists newly resolved identity. Operational queues
apply current preferences without overwriting historical application status.
