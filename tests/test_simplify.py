"""Synthetic browser tests: no employer sites or actual application data."""

import shutil
from unittest.mock import Mock

import pytest
from playwright.sync_api import Error, sync_playwright

from applypilot.integrations import simplify


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        executable = shutil.which("chromium") or shutil.which("chromium-browser")
        try:
            browser = playwright.chromium.launch(executable_path=executable)
        except Error:
            pytest.skip("No local Chromium installation")

        yield browser
        browser.close()


@pytest.fixture
def page(browser):
    page = browser.new_page()
    yield page
    page.close()


SIDEBAR = """
<aside aria-label="Simplify Copilot">
  <h2>Simplify</h2>
  <button id="autofill" onclick="window.activations++; this.disabled=true;
      document.getElementById('advance').disabled=false">Autofill This Page</button>
  <button id="advance" disabled onclick="window.advances++">Continue Application</button>
</aside>
"""


def test_activates_owned_control_never_advances(page):
    page.set_content("<script>window.activations=0; window.advances=0;</script>" + SIDEBAR)
    result = simplify.autofill_page(page, initialization_timeout=0, completion_timeout=1)
    assert result.status == "ready"
    assert result.activated and result.ready
    assert page.evaluate("window.activations") == 1
    assert page.evaluate("window.advances") == 0


def test_accessible_names_are_case_insensitive(page):
    sidebar = SIDEBAR.replace('id="autofill"', 'id="autofill" aria-label="Autofill this page"')
    sidebar = sidebar.replace('id="advance"', 'id="advance" aria-label="continue application"')
    sidebar = sidebar.replace('<h2>Simplify</h2>',
                              '<h2>Simplify</h2><button onclick="window.tabClicks++">Autofill</button>')
    page.set_content('''<script>window.activations=0; window.advances=0;
        window.tabClicks=0; window.native=0;</script>
        <main><button onclick="window.native++">Autofill my application</button>
        <button aria-label="Autofill this page" onclick="window.native++">Native</button></main>''' + sidebar)
    result = simplify.autofill_page(page, initialization_timeout=0, completion_timeout=1)
    assert result.ready and result.activated
    assert page.evaluate("window.activations") == 1
    assert page.evaluate("window.advances") == 0
    assert page.evaluate("window.tabClicks") == 0
    assert page.evaluate("window.native") == 0


def test_ready_page_does_not_reactivate(page):
    page.set_content("<script>window.activations=0;</script>" + SIDEBAR.replace('id="advance" disabled', 'id="advance"'))
    result = simplify.autofill_page(page, initialization_timeout=0)
    assert result.ready and not result.activated
    assert page.evaluate("window.activations") == 0


def test_native_autofill_is_ignored(page):
    page.set_content('''<script>window.activations=0;</script>
        <main><h2>Simplify</h2><button onclick="window.activations++">Autofill This Page</button>
        <button>Autofill my application</button></main>''')
    result = simplify.autofill_page(page, initialization_timeout=0)
    assert result.status == "not_detected"
    assert not result.activated
    assert page.evaluate("window.activations") == 0


def test_native_and_simplify_controls_are_distinguished(page):
    page.set_content('''<script>window.activations=0; window.native=0; window.advances=0;</script>
        <main><button onclick="window.native++">Autofill This Page</button></main>''' + SIDEBAR)
    result = simplify.autofill_page(page, initialization_timeout=0, completion_timeout=1)
    assert result.ready and result.activated
    assert page.evaluate("window.activations") == 1
    assert page.evaluate("window.native") == 0


def test_open_shadow_dom(page):
    page.set_content('<div id="host"></div>')
    page.evaluate('''() => {
        const root = document.querySelector('#host').attachShadow({mode:'open'});
        root.innerHTML = '<h2>Simplify Copilot</h2><button>Autofill This Page</button>';
    }''')
    assert simplify.inspect_controls(page).autofill is not None


def test_iframe(page):
    page.set_content('<iframe></iframe>')
    page.frames[1].set_content(SIDEBAR)
    assert simplify.inspect_controls(page).autofill is not None


def test_ambiguous_controls_are_not_clicked(page):
    page.set_content('<script>window.activations=0;</script>' + SIDEBAR + SIDEBAR)
    result = simplify.autofill_page(page, initialization_timeout=0)
    assert result.status == "ambiguous"
    assert not result.activated
    assert page.evaluate("window.activations") == 0


def test_disabled_controls_are_unconfirmed(page):
    page.set_content(SIDEBAR.replace('id="autofill"', 'id="autofill" disabled'))
    result = simplify.autofill_page(page, initialization_timeout=0)
    assert result.status == "unconfirmed"
    assert not result.activated and not result.ready


def test_partial_autofill_never_reclicks(page):
    page.set_content('''<script>window.activations=0;</script>
        <aside><h2>Simplify</h2><button onclick="window.activations++">Autofill This Page</button>
        <button disabled>Continue Application</button></aside>''')
    result = simplify.autofill_page(page, initialization_timeout=0, completion_timeout=0.3)
    assert result.status == "unconfirmed" and result.activated
    assert not result.ready
    assert page.evaluate("window.activations") == 1


def test_invalid_cdp_target():
    assert simplify.simplify_autofill(0, "https://example.com")["status"] == "ambiguous"
    assert simplify.simplify_autofill(9222, "file:///tmp/resume.pdf")["status"] == "ambiguous"


def test_page_change_before_action(monkeypatch):
    page = Mock()
    page.url = "https://example.com/apply"
    page.is_closed.return_value = True
    inspect = Mock()
    monkeypatch.setattr(simplify, "inspect_controls", inspect)
    assert simplify.autofill_page(page).status == "ambiguous"
    inspect.assert_not_called()


@pytest.mark.parametrize("wrap", [
    lambda value: value,
    lambda value: {"structuredContent": value},
    lambda value: {"structured_content": value},
    lambda value: [{"type": "text", "text": simplify.json.dumps(value)}],
])
def test_format_outcome(wrap):
    result = {"status": "ready", "ready": True, "activated": True, "reason": "continue_enabled"}
    assert simplify.format_outcome(wrap(result)) == "SIMPLIFY:READY - continue_enabled; activated=True; ready=True"


def test_format_outcome_does_not_log_untrusted_details():
    result = {"status": "failed", "ready": False, "activated": False, "reason": "private page text"}
    assert "private page text" not in simplify.format_outcome(result)
    assert simplify.format_outcome({}) == "SIMPLIFY:UNCONFIRMED - no structured tool outcome"
