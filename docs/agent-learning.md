# Shared agent learning

All workers share `~/.applypilot/db/memory.db`. The database persists
execution reflections, operational lessons, account observations, open issues
and a rebuildable screening-answer index.

## Knowledge architecture

The human-maintained files and generated views reside in `~/.applypilot/learning/`.
Their authority and intended use are deliberately distinct:

| File | Authority and purpose |
|---|---|
| `KNOWLEDGE.md` | Human-confirmed facts and preferences; included in application prompts |
| `EXPERIENCE_ANSWERS.md` | Human-authored narrative question-answer pairs; retrieved on demand, not rewritten |
| `MEMORY.md` | Generated, advisory operational lessons and recruitment account observations |
| `OPEN_ISSUES.md` | Generated backlog; check an item to acknowledge resolution |

Structured `profile.json` values take precedence over conflicting Markdown
facts. Operational memory does not establish applicant facts or permissions.
Deleting `OPEN_ISSUES.md` does not close issues. The SQLite database remains the
persistent record of the issue lifecycle and advisory observations.

## Retrieval-augmented screening

The answer bank is a separate source of authority for authored narrative
responses, rather than another collection of summarized applicant facts.
Application agents retrieve semantically relevant reference questions through
a read-only screening MCP tool and are instructed to reuse compatible answers
verbatim. Mandatory unmatched narrative questions are recorded for human
resolution rather than answered through generative synthesis.

See [Retrieval-augmented screening](screening-retrieval.md) for the Markdown
schema, pretrained embedding model, mathematical formulation, persistent
index, fallback behaviour and design rationale.

## Resolve applicant knowledge

```sh
applypilot --agent-resolve
```

The applicant selects and groups outstanding issue numbers manually. Enter a
single number or a comma-separated group (e.g. `1,3`), supply a topic and
reference question, and author the answer. Choose the storage destination:

| Selection | Behaviour |
|---|---|
| `1` — Reusable screening answer | Append the original question and answer to `EXPERIENCE_ANSWERS.md` |
| `2` — Factual knowledge | Append a human-confirmed clarification to `KNOWLEDGE.md` |

Use `/editor` at the answer prompt for multiline responses; the resolver uses
`VISUAL` or `EDITOR` (falling back to `vi` or `notepad`). At group selection,
`/back` undoes the previous staged group, `/skip` skips the next available
issue, `/done` proceeds to review and `/quit` cancels. A selected group may also
be skipped at the answer or storage prompt.

For factual clarifications, the resolver offers an optional editor step to
replace superseded or conflicting facts. No LLM groups questions, rewrites
answers, asks follow-ups or determines issue closure. Review the proposed
Markdown diffs and selected issue closures before confirming that every
selected issue has been addressed. Cancellation before confirmation leaves the
answer and knowledge sources unchanged. Duplicate reference questions with a
different answer require explicit editing of the bank; they are not silently
overwritten. The screening index refreshes on the next retrieval.

Technical and instruction issues remain available for manual resolution:

```sh
applypilot --agent-open-issues
```

The resolution command no longer sends knowledge, issue descriptions or
responses to a configured LLM backend. Do not store credentials or other
secrets in either knowledge source; retrieved candidates may be sent to the
application agent. Stop application workers before running the resolver or
editing knowledge manually. Both source snapshots are checked before saving,
and changed issues remain unresolved. The legacy screening-question migration
issue remains a manual review item.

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
