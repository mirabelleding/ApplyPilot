"""Operate Simplify's visible autofill controls through the worker's existing browser."""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass
from typing import Literal
from urllib.parse import urlsplit

from playwright.sync_api import Error, Locator, Page, sync_playwright


Status = Literal["ready", "unconfirmed", "not_detected", "ambiguous", "failed"]
_STATUSES = frozenset({"ready", "unconfirmed", "not_detected", "ambiguous", "failed"})
_REASONS = frozenset({
    "multiple_controls", "continue_enabled", "readiness_not_confirmed",
    "no_owned_controls", "browser_interaction_error", "invalid_target",
    "target_not_unique", "cdp_connection_error", "page_changed", "ownership_changed",
})


@dataclass(frozen=True)
class AutofillResult:
    status: Status
    ready: bool = False
    activated: bool = False
    reason: str = ""


@dataclass(frozen=True)
class Controls:
    autofill: Locator | None = None
    advance: Locator | None = None
    ambiguous: bool = False

    @property
    def ready(self) -> bool:
        return self.advance is not None and self.advance.is_enabled(timeout=500)


# Require local, visible branding in the same UI container. Playwright's role
# locators pierce open shadow DOM; traverse shadow hosts for ownership too.
# Never inspect extension storage, internals, or private APIs.
_OWNERSHIP = r"""button => {
    const brand = /^simplify(?: copilot)?(?: logo)?$/i;
    const visible = element => {
        const rect = element.getBoundingClientRect();
        const style = getComputedStyle(element);
        return rect.width > 0 && rect.height > 0 &&
            style.display !== 'none' && style.visibility !== 'hidden';
    };
    const branded = root => Array.from(root.querySelectorAll(
        'img[alt], [aria-label], [title], h1, h2, h3, span, strong'
    )).some(element => visible(element) && [
        element.getAttribute('alt'), element.getAttribute('aria-label'),
        element.getAttribute('title'),
        element.children.length === 0 ? element.textContent : null
    ].some(value => value && brand.test(value.trim())));
    for (let node = button, depth = 0; node && depth < 10; depth++) {
        // A whole employer page is not evidence of control ownership.
        if (node.nodeName === 'BODY' || node.nodeName === 'HTML') {
            return location.protocol === 'chrome-extension:' && branded(node);
        }
        if (node.matches('main, form, [role="main"]')) return false;
        if (node.matches('aside, [role="complementary"], [role="dialog"], ' +
            '[id*="simplify" i], [class*="simplify" i]') && branded(node)) return true;
        const root = node.getRootNode();
        if (node.parentElement) node = node.parentElement;
        else if (root instanceof ShadowRoot) {
            if (branded(root)) return true;
            node = root.host;
        } else return false;
    }
    return false;
}"""


def _owned_buttons(page: Page, name: str) -> list[Locator]:
    buttons = []
    # Accessible names can come from aria-label rather than rendered text.
    pattern = re.compile(rf"^{re.escape(name)}$", re.I)

    for frame in page.frames:
        matches = frame.get_by_role("button", name=pattern)

        for button in matches.all():
            if button.is_visible() and button.evaluate(_OWNERSHIP, timeout=500):
                buttons.append(button)

    return buttons


def inspect_controls(page: Page) -> Controls:
    """Recognize application-page controls only, not posting-level autofill."""
    autofill = _owned_buttons(page, "Autofill This Page")
    advance = _owned_buttons(page, "Continue Application")

    if len(autofill) > 1 or len(advance) > 1:
        return Controls(ambiguous=True)

    return Controls(
        autofill=autofill[0] if autofill else None,
        advance=advance[0] if advance else None,
    )


def autofill_page(page: Page, *, initialization_timeout: float = 3.0,
                  completion_timeout: float = 8.0) -> AutofillResult:
    """Use visible controls only; never advance or submit the employer's form."""
    activated = False
    initial_url = page.url
    deadline = time.monotonic() + initialization_timeout

    try:
        while True:
            if page.is_closed() or page.url != initial_url:
                return AutofillResult("ambiguous", activated=activated, reason="page_changed")

            controls = inspect_controls(page)

            if controls.ambiguous:
                return AutofillResult("ambiguous", activated=activated, reason="multiple_controls")

            if controls.ready:
                return AutofillResult("ready", ready=True, activated=activated, reason="continue_enabled")

            if (not activated and time.monotonic() >= deadline
                and controls.autofill is not None and controls.autofill.is_enabled(timeout=500)):
                # Resolve ownership again immediately before the interaction.
                if not controls.autofill.evaluate(_OWNERSHIP, timeout=500):
                    return AutofillResult("ambiguous", reason="ownership_changed")
                # A click can have taken effect even if the browser reports an error.
                # Mark the attempt first and never automatically retry it.
                activated = True
                controls.autofill.click(timeout=1500)
                deadline = time.monotonic() + completion_timeout

            if time.monotonic() >= deadline:
                if activated or controls.autofill is not None or controls.advance is not None:
                    return AutofillResult("unconfirmed", activated=activated, reason="readiness_not_confirmed")

                return AutofillResult("not_detected", reason="no_owned_controls")

            time.sleep(0.25)
    except Error:
        return AutofillResult("failed", activated=activated, reason="browser_interaction_error")


def simplify_autofill(cdp_port: int, page_url: str) -> dict:
    """Connect to a unique already-open application tab; do not navigate."""
    try:
        valid_target = 1 <= cdp_port <= 65535 and urlsplit(page_url).scheme in {"http", "https"}
    except ValueError:
        valid_target = False

    if not valid_target:
        return asdict(AutofillResult("ambiguous", reason="invalid_target"))

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.connect_over_cdp(
                f"http://127.0.0.1:{cdp_port}", timeout=3000,
            )
            pages = [
                page for context in browser.contexts for page in context.pages
                if page.url == page_url and not page.is_closed()
            ]

            if len(pages) != 1:
                return asdict(AutofillResult("ambiguous", reason="target_not_unique"))

            # Stopping this Playwright client disconnects it from the existing
            # worker browser. Do not close the browser, context, or page.
            return asdict(autofill_page(pages[0]))
    except Error:
        return asdict(AutofillResult("failed", reason="cdp_connection_error"))


def _decode_outcome(value: object) -> dict | None:
    """Accept the compact structured MCP result or its JSON text representation."""
    if isinstance(value, str):
        try:
            return _decode_outcome(json.loads(value))
        except ValueError:
            return None

    if isinstance(value, list):
        for item in value:
            if (outcome := _decode_outcome(item)) is not None:
                return outcome

    if isinstance(value, dict):
        status = value.get("status")

        if (isinstance(status, str) and status in _STATUSES
            and type(value.get("ready")) is bool
            and type(value.get("activated")) is bool):
            return value

        for key in ("structuredContent", "structured_content", "content", "text"):
            if (outcome := _decode_outcome(value.get(key))) is not None:
                return outcome

    return None


def format_outcome(value: object) -> str:
    """Produce a bounded diagnostic without logging page data or applicant information."""
    result = _decode_outcome(value)

    if result is None:
        return "SIMPLIFY:UNCONFIRMED - no structured tool outcome"

    reason = result.get("reason")

    if not isinstance(reason, str) or reason not in _REASONS:
        reason = "status_reported"

    return (f"SIMPLIFY:{result['status'].upper()} - {reason}; "
            f"activated={result['activated']}; ready={result['ready']}")
