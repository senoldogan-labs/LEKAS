"""Waiting for what a page does: a new URL, an element going or showing, or the page going quiet.

Dot's wait_text failed 22-37 % of the time because models guessed the thank-you text after a submit. These conditions
need no guess: the form or spinner the model already has a ref for goes, the URL moves, or the DOM stops changing.
"""

import time

from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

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


async def wait_until(page: Page, condition: WaitInput) -> str:
    """One line: whether the condition was met and in how many milliseconds."""
    began = time.perf_counter()
    try:
        met = await _met(page, condition)
    except PlaywrightTimeout:
        met = False
    took = (time.perf_counter() - began) * 1000
    verdict = f"met in {took:.0f} ms" if met else f"not met in {condition.timeout_ms} ms"
    return f"wait {condition.until}: {verdict}"
