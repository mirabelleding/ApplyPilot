# Shared agent learning

All workers share `~/.applypilot/learning/memory.db`. The database persists
execution reflections, operational lessons, account observations and open issues.

- `MEMORY.md`: generated view of operational lessons and registered accounts.
- `OPEN_ISSUES.md`: generated backlog. Check a resolved item to acknowledge it;
  deleting the file does not close issues.
- `KNOWLEDGE.md`: human-confirmed applicant facts, editable as Markdown and
  included in subsequent application prompts. Existing `profile.json` screening
  answers remain supported and take precedence over conflicting Markdown facts.

## Resolve applicant knowledge

```sh
applypilot --agent-resolve
```

Answer the outstanding applicant-knowledge questions in natural language.
Use `/skip`, `/back`, `/done` or `/quit` during the initial questions. The
configured Codex or Claude backend prepares a consolidated Markdown proposal,
asks focused follow-ups when necessary, and displays a diff and proposed issue
closures. Approve explicitly to save; cancellation leaves knowledge unchanged.
Technical and instruction issues remain available for manual resolution:

```sh
applypilot --agent-open-issues
```

The resolver sends existing applicant knowledge, structured screening answers,
issue descriptions and your responses to the configured agent backend, but not
portal credentials. Do not enter credentials or other secrets in the answers.
Stop application workers before running the resolver or editing knowledge
manually. The resolver also checks that its knowledge snapshot has not changed.
The legacy screening-question migration issue remains a manual review item.

## Account registry

Agents record observed registration, pending verification and successful login
for the configured portal email through the final `REFLECTION` object. Account
observations are saved even when a later application step fails, including dry
runs that perform real account registration. Existing accounts are used for
sign-in before registration is considered. A failed login does not establish that
an account is absent. Required human verification and site access restrictions
still apply.

Records are keyed by a hash of the configured email and the actual HTTPS
account realm (origin plus a stable tenant/site path when needed). Passwords
and raw email addresses are not stored in the registry. No account is inferred
from an unknown-identity session or an unconfirmed registration attempt. Account
records are advisory and potentially stale. Application prompts receive only
compact job-relevant hints matched by HTTPS host and tenant path (or an explicit
employer name on a separate origin), not the full registry. Unknown redirects
and unmatched realms may have no hints; this does not prove account absence.
The complete registry for the configured identity remains visible in `MEMORY.md`.
Accounts are learned from new reflections rather than inferred from historical
applications. An interrupted worker that never emits a reflection may lose its
account observation.

Application context also excludes the unresolved-issue backlog and legacy
question evidence. Both remain persisted for human resolution and diagnostics.
Human-confirmed `KNOWLEDGE.md` and bounded reusable operational lessons remain
available to the application agent.

## Upgrade

No destructive database migration is required. Existing reflections, lessons,
issues, legacy evidence, and historical mapping tables are retained. New agents
no longer emit or consume screening mappings or automatic issue-resolution
observations. Human-confirmed knowledge is stored separately, and issue closure
is performed through the resolution command or the existing Markdown checkbox.
