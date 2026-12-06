"""Running one act step on a page, and telling whether a click changed anything.

A click is judged by the page itself: a counter of DOM mutations and input/change/submit events, read before and
after the click in one round trip each, plus the URL and the number of open tabs. A click after which none of these
moved within ``settle_ms`` is reported as "nothing changed" instead of "ok".
"""

from dataclasses import dataclass

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from lekas.core.act import Step, StepOutcome

# Installs the change counter once per document and returns its value.
_COUNT = """() => {
  if (window.__lekasChanges === undefined) {
    window.__lekasChanges = 0;
    const bump = () => { window.__lekasChanges += 1; };
    const watch = {subtree: true, childList: true, attributes: true, characterData: true};
    new MutationObserver(bump).observe(document, watch);
    for (const name of ["input", "change", "submit"]) document.addEventListener(name, bump, true);
  }
  return window.__lekasChanges;
}"""

# Waits until the counter moved past `start` and then stayed still for 100 ms, or until `limit` ms passed.
_SETTLE = """async ([start, limit]) => {
  const began = performance.now();
  let seen = window.__lekasChanges ?? 0, still = performance.now();
  while (performance.now() - began < limit) {
    await new Promise((done) => setTimeout(done, 25));
    const now = window.__lekasChanges ?? 0;
    if (now !== seen) { seen = now; still = performance.now(); }
    else if (seen !== start && performance.now() - still >= 100) break;
  }
  return seen;
}"""


class UnknownRefError(LookupError):
    """A step named a ref that is not on the page (any more)."""


@dataclass(frozen=True, slots=True)
class StepLimits:
    """How long one step may wait for its element, and how long a click is watched for a change."""

    action_ms: float
    settle_ms: float


async def _count(page: Page) -> int:
    return int(str(await page.evaluate(_COUNT)))  # pyright: ignore[reportAny] -- the script returns a number


async def _target(page: Page, ref: str) -> Locator:
    locator = page.locator(f"aria-ref={ref}")
    if await locator.count() == 0:
        message = f"no element [{ref}] on {page.url}: take a new snapshot, the page has changed"
        raise UnknownRefError(message)
    return locator


async def _click(page: Page, ref: str, limits: StepLimits) -> str:
    url, tabs, start = page.url, len(page.context.pages), await _count(page)
    await (await _target(page, ref)).click(timeout=limits.action_ms)
    try:
        end = int(str(await page.evaluate(_SETTLE, [start, limits.settle_ms])))  # pyright: ignore[reportAny] -- a number
    except PlaywrightError:
        if page.url == url:
            raise
        return f"ok, now at {page.url}"  # the click navigated and the old document went with the script
    if page.url != url:
        return f"ok, now at {page.url}"
    if len(page.context.pages) > tabs:
        return "ok, it opened a new tab"
    return "ok" if end != start else "nothing changed"


async def _upload(page: Page, ref: str, files: list[str], limits: StepLimits) -> str:
    target = await _target(page, ref)
    if await target.evaluate("e => e instanceof HTMLInputElement && e.type === 'file'"):
        await target.set_input_files(files, timeout=limits.action_ms)
    else:
        async with page.expect_file_chooser(timeout=limits.action_ms) as chooser:
            await target.click(timeout=limits.action_ms)
        await (await chooser.value).set_files(files, timeout=limits.action_ms)
    return f"ok, {len(files)} file(s) set"


async def _scroll(page: Page, step: Step) -> str:
    if step.ref is not None:
        await (await _target(page, step.ref)).scroll_into_view_if_needed()
    else:
        await page.evaluate("(up) => scrollBy(0, (up ? -0.8 : 0.8) * innerHeight)", step.text == "up")
    return "ok"


async def _run(page: Page, step: Step, limits: StepLimits) -> str:  # noqa: C901 -- one branch per action
    ref, text = step.ref or "", step.text or ""
    match step.do:
        case "click":
            return await _click(page, ref, limits)
        case "fill":
            await (await _target(page, ref)).fill(text, timeout=limits.action_ms)
        case "type":
            await (await _target(page, ref)).press_sequentially(text, timeout=limits.action_ms)
        case "press" if step.ref is None:
            await page.keyboard.press(text)
        case "press":
            await (await _target(page, ref)).press(text, timeout=limits.action_ms)
        case "select":
            await (await _target(page, ref)).select_option(label=text, timeout=limits.action_ms)
        case "check":
            await (await _target(page, ref)).check(timeout=limits.action_ms)
        case "uncheck":
            await (await _target(page, ref)).uncheck(timeout=limits.action_ms)
        case "upload":
            return await _upload(page, ref, step.files or [], limits)
        case "scroll":
            return await _scroll(page, step)
    return "ok"


def _why(error: PlaywrightError) -> str:
    """The useful line of a Playwright error: what blocks the element, else the first line."""
    lines = str(error).splitlines()
    blocker = next((ln.strip(" -") for ln in lines if "intercepts pointer events" in ln), None)
    return f"failed: {blocker}" if blocker else f"failed: {lines[0] if lines else type(error).__name__}"


async def run_step(page: Page, step: Step, limits: StepLimits) -> StepOutcome:
    """Run one step; a Playwright failure becomes a failed outcome naming what blocked it."""
    try:
        note = await _run(page, step, limits)
    except PlaywrightTimeout as error:
        return StepOutcome(step=step, note=_why(error), failed=True)
    except UnknownRefError as error:
        return StepOutcome(step=step, note=f"failed: {error}", failed=True)
    return StepOutcome(step=step, note=note, failed=False)
