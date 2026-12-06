"""Waiting for what a page does: a new URL, an element going or showing, or the page going quiet.

Dot's wait_text failed 22-37 % of the time because models guessed the thank-you text after a submit. These conditions
need no guess: the form or spinner the model already has a ref for goes, the URL moves, or the DOM stops changing.
"""

import time

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from lekas.core.blockers import PageBlockers, blockers_lines
from lekas.core.reading import WaitInput

# Resolves when the DOM had no mutation for 500 ms, or after `limit` ms; returns whether it went quiet.
_QUIET = """async (limit) => {
  let last = performance.now();
  const watch = new MutationObserver(() => { last = performance.now(); });
  watch.observe(document, {subtree: true, childList: true, attributes: true, characterData: true});
  const began = performance.now();
  while (performance.now() - last < 500 && performance.now() - began < limit) {
    await new Promise((done) => setTimeout(done, 50));
  }
  watch.disconnect();
  return performance.now() - last >= 500;
}"""

# The visible fields the page marks invalid (the browser's own message, else the one aria points to), the visible
# role=alert texts, and the visible dialogs by name: what explains a form that did not send.
_BLOCKERS = """() => {
  const flat = (t) => (t || "").replace(/\\s+/g, " ").trim();
  const shown = (e) => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none";
  };
  const named = (e, attr) => (e.getAttribute(attr) || "").split(/\\s+/).map((id) => document.getElementById(id))
    .filter((n) => n !== null).map((n) => n.textContent).join(" ");
  const label = (e) => flat(e.getAttribute("aria-label") || named(e, "aria-labelledby")
    || [...(e.labels || [])].map((n) => n.textContent).join(" ") || e.getAttribute("placeholder") || e.name || e.id
    || e.tagName.toLowerCase());
  const invalid = [...document.querySelectorAll("input, select, textarea")]
    .filter((e) => shown(e) && (e.matches(":invalid") || e.getAttribute("aria-invalid") === "true"))
    .map((e) => ({field: label(e), message: flat(e.validationMessage || named(e, "aria-errormessage")
      || named(e, "aria-describedby"))}));
  const alerts = [...document.querySelectorAll("[role=alert]")].filter(shown).map((e) => flat(e.innerText))
    .filter((t) => t !== "");
  const dialogs = [...document.querySelectorAll("dialog[open], [role=dialog], [role=alertdialog], [aria-modal=true]")]
    .filter(shown).map((e) => flat(e.getAttribute("aria-label") || named(e, "aria-labelledby")
      || (e.querySelector("h1, h2, h3, [role=heading]") || e).textContent).slice(0, 80));
  return {invalid, alerts, dialogs};
}"""


async def _met(page: Page, condition: WaitInput) -> bool:
    timeout = condition.timeout_ms
    match condition.until:
        case "url_change":
            start, part = page.url, condition.text or ""
            if part and part in start:  # the page already moved there before the wait began (a fast redirect)
                return True
            await page.wait_for_url(lambda url: url != start and part in url, timeout=timeout)
        case "gone":
            # A ref already gone is met at once: "hidden" also holds for an element no longer in the DOM.
            await page.locator(f"aria-ref={condition.ref}").wait_for(state="hidden", timeout=timeout)
        case "appears":
            await page.get_by_text(condition.text or "", exact=True).first.wait_for(state="visible", timeout=timeout)
        case "quiet":
            return bool(await page.evaluate(_QUIET, timeout))  # pyright: ignore[reportAny] -- the script returns a bool
    return True


async def _blockers(page: Page) -> list[str]:
    try:
        found = PageBlockers.model_validate(await page.evaluate(_BLOCKERS))  # pyright: ignore[reportAny] -- JSON
    except PlaywrightError as error:
        return [f"The page could not be inspected: {str(error).splitlines()[0]}"]
    return blockers_lines(found)


async def wait_until(page: Page, condition: WaitInput) -> list[str]:
    """The verdict line (met or not, in how many milliseconds), then for a miss what the page shows instead.

    A page that never went quiet is only busy; for every other condition a miss usually means a blocker on the page.
    """
    began = time.perf_counter()
    try:
        met = await _met(page, condition)
    except PlaywrightTimeout:
        met = False
    took = (time.perf_counter() - began) * 1000
    verdict = f"met in {took:.0f} ms" if met else f"not met in {condition.timeout_ms} ms"
    lead = f"wait {condition.until}: {verdict}"
    return [lead] if met or condition.until == "quiet" else [lead, *await _blockers(page)]
