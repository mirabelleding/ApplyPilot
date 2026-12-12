# Contributing to ApplyPilot-Laboratoire

ApplyPilot-Laboratoire is maintained as an extended fork of ApplyPilot.
Focused improvements to correctness, reliability, security and maintainability
are welcome.

## Development Environment

Use Python 3.11 or newer, Git and [uv](https://docs.astral.sh/uv/).
The development setup uses an editable installation; the README describes
installation for end users.

```bash
git clone https://github.com/mirabelleding/ApplyPilot-Laboratoire.git
cd ApplyPilot-Laboratoire
uv sync --locked --all-extras
uv run --no-sync playwright install --with-deps --only-shell chromium
uv run --no-sync pilot --version
uv run --no-sync pytest tests/ -v
```

On platforms where Playwright's system dependencies are already available,
`playwright install --only-shell chromium` is sufficient. JobSpy is optional
for development and requires the separate installation described in the README.

Run targeted tests while developing a change:

```bash
uv run --no-sync pytest tests/test_telemetry.py -v
uv run --no-sync pytest tests/test_config_diagnostics.py -v
uv run --no-sync ruff check src/ tests/
```

The GitHub Actions test workflow runs the suite on Python 3.11, 3.12 and 3.13.
Tests should use synthetic data, temporary databases and controlled browser
pages, not live employer applications, personal accounts or credentials.
When changing dependency metadata, run `uv lock` and include the updated lockfile.

## Implementation Guidelines

- Branch from `mi77-lab` and keep changes focused on a clear responsibility.
- Preserve existing interfaces, configuration compatibility and database records
  unless a deliberate migration is documented.
- Use descriptive names, appropriate type annotations and clear module boundaries.
  The Ruff configuration in `pyproject.toml` specifies Python 3.11 compatibility
  and a 120-character line length.
- Include regression tests for behavioural changes and correct configuration
  examples or documentation where appropriate.
- For discovery configuration, use the packaged YAML files under
  `src/applypilot_lab/runtime/config/resources/` and follow the existing schemas. Provider-specific
  discovery can be selected with `pilot run discover --source PROVIDER`.
- Keep security-sensitive changes separate where practical; read
  [Security and Privacy](docs/security.md) before handling application artefacts.

## Project Organization

| Location | Responsibility |
|---|---|
| `src/applypilot_lab/vacancies/discovery/` | Vacancy discovery, provider adapters and availability tracking |
| `src/applypilot_lab/vacancies/enrichment/` | Job description extraction |
| `src/applypilot_lab/vacancies/scoring.py` and `src/applypilot_lab/documents/` | Compatibility scoring and application document preparation |
| `src/applypilot_lab/automation/apply/` | Browser-driven execution, process control and scheduling |
| `src/applypilot_lab/automation/learning/` | Persistent learning and applicant knowledge resolution |
| `src/applypilot_lab/automation/integrations/` | Optional Gmail and Simplify integrations |
| `src/applypilot_lab/runtime/config/resources/` | Packaged configuration templates and provider registries |
| `src/applypilot_lab/interfaces/cli/wizard/` | Interactive initialization |
| `tests/` | Regression and synthetic integration tests |
| `examples/`, `docs/` | Configuration examples and technical documentation |

Open issues and pull requests against the
[Laboratoire repository](https://github.com/mirabelleding/ApplyPilot-Laboratoire/issues).
Describe the rationale, expected behavioural change and verification performed.
Keep applicant data, authentication details and unredacted logs out of public
reports. See the [security reporting guidance](docs/security.md#reporting) for
sensitive issues.

Contributions are distributed under the project's [AGPL-3.0 licence](LICENSE).
The original project and its contributors are acknowledged in the README.
