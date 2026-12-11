# Security and Privacy

ApplyPilot-Laboratoire processes personal information and operates an authenticated
browser on the applicant's behalf. Use it only for applications you are authorized
to submit, with truthful applicant information and the account owner's consent.
A dedicated operating-system account or isolated environment, dedicated Chrome
profile and separate recruitment mailbox are strongly recommended.

## Local data and permissions

The default data directory is `~/.applypilot/`. If `APPLYPILOT_DIR` is set, use a
**dedicated, private application directory**, not a shared directory, a home
folder or a repository root. On POSIX systems, application-managed directories
created or initialized by the application are restricted to mode `0700`.
Sensitive configuration files written by the initialization wizard, OAuth token
files, generated diagnostic prompts, MCP configuration files and application
logs are written with mode `0600`. Review images are restricted before archival.
The directory restriction also protects files produced by browsers and other
components that do not use the private-file helpers.

These permissions are not encryption and do not protect data from the same OS
user, privileged processes, backups, or the services receiving the data. On
Windows, use appropriate per-user directory ACLs; POSIX mode bits are not an
equivalent Windows access-control mechanism. Existing files and nested artefacts
are not recursively rewritten; review their permissions and remove or restrict
old exports, logs, credentials and browser copies. Do not place sensitive data in
version control or shared/cloud-synchronized directories.

| Artefact | Sensitive contents |
|---|---|
| `profile.json`, `.env` | Applicant facts, portal credentials, provider credentials |
| `resume.*`, `tailored_resumes/`, `cover_letters/` | Personal application documents |
| `gmail/` | OAuth client credentials and refresh/access tokens |
| `chrome-workers/`, `apply-workers/` | Browser sessions, cookies, working documents and agent artefacts |
| `logs/`, `reviews/` | Agent messages, diagnostic prompts, page screenshots and application details |
| `learning/`, `applypilot.db`, `telemetry.db` | Applicant knowledge, account observations, vacancy and execution history |

## Diagnostic exports and logs

`pilot apply --gen --url URL` explicitly exports a diagnostic prompt. The portal
password is omitted and known configured credential values are redacted from
the export. The remaining prompt can still contain applicant information,
application instructions, account hints and document paths. Review it before
using the displayed manual command; authenticate through an authorized workflow
if required. Do not share the file without reviewing and removing personal data.

Application worker logs redact exact known reusable secrets, including common
JSON-escaped representations. These safeguards are best-effort, not comprehensive
PII filtering: transformed, split, unknown or independently logged values may
remain. Browser logs, screenshots, agent-provider transcripts, tool artefacts
and third-party caches are not comprehensively redacted. Keep them private and
retain them only as long as necessary. Rotate credentials and revoke exposed
OAuth tokens if an exposure is suspected.

## Agent execution and trust boundaries

The current Claude Code and Codex launchers use broad agent execution permissions.
Prompt instructions constrain intended behaviour but are **not a technical
sandbox**. A malicious job page, attachment, tool output or persistent memory
entry may attempt prompt injection or misdirect an agent. Treat all externally
retrieved content as untrusted; verify the destination and intended action before
providing credentials or personal information. The current implementation does
not guarantee filesystem, network or subprocess isolation. Run it in an isolated,
least-privilege environment with no unrelated credentials or sensitive files
available to the agent. Do not run concurrent independent application sessions
against the same browser profiles, CDP ports or data directory.

The application agent and the preparation LLM provider may receive personal
information and job descriptions according to their configured role. Their own
retention, privacy, and usage policies apply. Do not assume local-only processing.
Simplify Copilot and employer portals are separate external services. Browser
profiles may contain authenticated sessions; do not clone a personal browsing
profile with unrelated accounts or extensions.

## Authorization and human participation

Security challenges, CAPTCHA, identity verification and other interactions that
require direct human participation must be handled by the applicant. Access
restrictions and unsupported or uncertain workflows should be recorded for
review. The optional inherited CapSolver configuration is not validated by this
security change and should not be used to circumvent access controls or human
verification requirements.

Gmail integration uses read-only OAuth authorization and a dedicated recruitment
mailbox. Application workers receive scoped delivery diagnostics, not a general
correspondence reader. Supervised correspondence is a separate mode. Revoke
OAuth authorization when no longer required.

A dry run prevents the intended final submission; it does not guarantee the
absence of side effects, such as account registration or saved form state. Review
uncertain submission states rather than retrying them blindly.

## Reporting

Report suspected security issues privately to the maintainer through an available
private contact or GitHub private vulnerability reporting (if enabled). Do not
include credentials, applicant information, or unredacted diagnostic files in
public issues or pull requests. Provide a minimal synthetic reproduction instead.
