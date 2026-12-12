"""Apply normalized agent events to one execution attempt."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from applypilot_lab.automation.ai.agents.events.claude import ClaudeParser
from applypilot_lab.automation.ai.agents.events.codex import CodexParser
from applypilot_lab.automation.ai.agents.events.models import (
    LogEvent,
    MessageEvent,
    QuotaEvent,
    SubmissionRiskEvent,
    ToolEvent,
    UsageEvent,
)
from applypilot_lab.automation.ai.agents.usage import (
    is_usage_exhausted_line,
    normalize_usage,
)
from applypilot_lab.automation.apply.execution.control import RunControl
from applypilot_lab.automation.learning.memory import record_agent_reflection
from applypilot_lab.interfaces.ui.application import ApplicationDashboard
from applypilot_lab.runtime import config
from applypilot_lab.runtime.infrastructure import telemetry


@dataclass
class SessionStream:
    backend: str
    worker_id: int
    control: RunControl
    dashboard: ApplicationDashboard
    telemetry_attempt_id: int | None = None
    dry_run: bool = False
    secrets: tuple[str, ...] = ()
    tool_calls: int = 0
    submission_possible: bool = False
    local_quota: bool = False
    final_message: str = ""
    text_parts: list[str] = field(default_factory=list)

    def consume(self, lines, log) -> str | None:
        parser = (
            ClaudeParser(self.secrets)
            if self.backend == "claude"
            else CodexParser()
        )

        for raw in lines:
            line = raw.strip()

            if not line:
                continue

            try:
                msg = json.loads(line)

            except json.JSONDecodeError:
                log.write(line + "\n")

                if is_usage_exhausted_line(line):
                    self._stop_for_quota()

                    return None
                self.text_parts.append(line)
                continue

            for event in parser.parse(msg):
                result = self._consume_event(event, log)

                if result is not None:
                    return result

                if isinstance(event, QuotaEvent):
                    return None

        return None

    def _stop_for_quota(self):
        self.local_quota = True

        if self.control.stop_for_quota(self.worker_id):
            self.dashboard.add_event(
                f"[W{self.worker_id}] Token allowance exhausted — stopping",
            )

    def _consume_event(self, event, log):
        if isinstance(event, SubmissionRiskEvent):
            self.submission_possible = True

        elif isinstance(event, MessageEvent):
            self.text_parts.append(event.text)

            if event.final:
                self.final_message = event.text

            if event.write_log:
                log.write(event.text + "\n")

        elif isinstance(event, LogEvent):
            log.write(event.text + "\n")

        elif isinstance(event, UsageEvent):
            self._usage(event, log)

        elif isinstance(event, QuotaEvent):
            self._stop_for_quota()

            if event.write_notice:
                log.write("Token allowance exhausted.\n")

        elif isinstance(event, ToolEvent):
            return self._tool(event, log)

        return None

    def _usage(self, event, log):
        telemetry.record_usage_report(
            self.telemetry_attempt_id, event.backend, event.usage,
            cost_usd=event.cost_usd,
            terminal=event.terminal,
        )

        if not event.update_dashboard:
            return
        usage = normalize_usage(event.backend, event.usage or {})
        self.dashboard.record_usage(
            self.worker_id, usage,
            event.cost_usd or 0.0,
        )

        if event.write_summary:
            log.write(
                f"Usage: {usage.input_tokens:,} input, {usage.cached_input_tokens:,} cached, {usage.output_tokens:,} output\n",
            )

    def _tool(self, event, log):
        self.tool_calls += event.mcp_calls
        self.submission_possible |= event.submission_possible
        log.write(f"  >> {event.description}\n")

        if event.simplify_outcome is not None:
            log.write(event.simplify_outcome + "\n")

        if event.flush:
            log.flush()
        ws = self.dashboard.get_state(self.worker_id)
        self.dashboard.update_state(
            self.worker_id,
            actions=(ws.actions if ws else 0) + 1,
            last_action=event.description,
        )

        if (event.enforce_limit and not self.control.quota_exhausted.is_set()
                and (
                    self.tool_calls
                    >= config.DEFAULTS["max_tool_calls"]
                )):
            self.dashboard.add_event(
                f"[W{self.worker_id}] Tool-call limit reached",
            )
            log.write(f"Tool-call limit reached: {self.tool_calls}\n")
            record_agent_reflection(
                "",
                "needs_review:tool_call_limit",
                dry_run=self.dry_run,
            )

            return "needs_review:tool_call_limit"

        return None
