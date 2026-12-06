"""Running one act step on a page, and telling whether a click changed anything.

A click is judged by the page itself: a counter of DOM mutations and input/change/submit events, read before and
after the click in one round trip each, plus the URL and the number of open tabs. A click after which none of these
moved within ``settle_ms`` is reported as "nothing changed" instead of "ok". The counter leaves out what the page
changes by itself (a clock, a carousel), learned from the changes seen since the document loaded, so a dead click
on a live page still says "nothing changed".

A click, check or uncheck that a dialog covers (a cookie banner) is not retried for the whole action timeout: if
Playwright's first ``_COVER_MS`` show the target still covered by a dialog, the step fails naming it. Other covers (a
spinner, a toast) are waited out like any slowness.

JavaScript dialogs are answered the moment they open, dismissed unless an ``accept_dialog`` step armed the tab's
``DialogDesk``, and each step's note says what the page asked.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from playwright.async_api import Dialog, Locator, Page
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import TimeoutError as PlaywrightTimeout

from lekas.core.act import (
    AskedDialog,
    Step,
    StepOutcome,
    action_done,
    blocked_by_cover,
    covered_note,
    with_dialogs,
)
from lekas.core.outline import outline_lines, parse_snapshot

# Installs the change counter once per document and returns its value. It counts what the page does in answer to a
# click or a key, and not what it does by itself: a small element (at most 100 descendants) that changed on its own
# at least 3 times, each tick 30 ms or more after the last, is ambient, and what happens inside it is not counted
# while its last tick is under 5 s old. Changes while the document loads, and within 300 ms of an input event, are
# never taken as ticks, and the page's root, body and big containers are never ambient: a wrongly ignored change is
# a click reported as dead, which is worse than a click reported as ok.
_COUNT = """() => {
  if (window.__lekasChanges !== undefined) return window.__lekasChanges;
  const QUIET = 300, GAP = 30, TICKS = 3, STALE = 5000, SMALL = 100;
  const state = new WeakMap();
  let lastInput = -Infinity;
  const bump = () => { window.__lekasChanges += 1; };
  const ambient = (e, now) => {
    for (; e !== null; e = e.parentElement) {
      const s = state.get(e);
      if (s !== undefined && s.ambient && now - s.last < STALE) { s.last = now; return true; }
    }
    return false;
  };
  const learn = (e, now) => {
    const s = state.get(e) ?? {ticks: 0, last: -Infinity, ambient: false};
    if (now - s.last < GAP) return;
    s.ticks = now - s.last > STALE ? 1 : s.ticks + 1;
    s.last = now;
    s.ambient = s.ticks >= TICKS && e.querySelectorAll("*").length <= SMALL;
    state.set(e, s);
  };
  const onMutations = (records) => {
    const now = performance.now();
    const quiet = now - lastInput >= QUIET && document.readyState === "complete";
    for (const record of records) {
      const e = record.target.nodeType === Node.ELEMENT_NODE ? record.target : record.target.parentElement;
      if (e !== null && ambient(e, now)) continue;
      if (quiet && e !== null && e !== document.documentElement && e !== document.body) learn(e, now);
      bump();
    }
  };
  window.__lekasChanges = 0;
  new MutationObserver(onMutations).observe(document,
    {subtree: true, childList: true, attributes: true, characterData: true});
  for (const name of ["pointerdown", "mousedown", "keydown", "click", "input", "change", "submit"])
    document.addEventListener(name, () => { lastInput = performance.now(); }, true);
  for (const name of ["input", "change", "submit"]) document.addEventListener(name, bump, true);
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

# Playwright's words when a navigation replaced the document a script ran in, possibly before `page.url` shows it.
_NAVIGATED = "Execution context was destroyed"

# How long a click, check or uncheck may find its target covered before the step looks at what covers it. Playwright
# retries the hit test several times in this time, so a sticky header it scrolls out from under does not fail it.
_COVER_MS = 250.0

# A cover is a dialog when it fills at least this share of the viewport and is fixed or sticky, or when it is a dialog
# by markup. Smaller covers (a spinner over one card, a toast) are waited out like any other slowness.
_MOST_OF_VIEW = 0.5

# Marks the element that covers the target, so that its outline line can be asked for; removed right after.
_MARK = "data-lekas-cover"

# Marks the dialog on top of the middle of the element and returns true; false when what covers it is not a dialog.
_MARK_DIALOG = f"""(target) => {{
  const box = target.getBoundingClientRect();
  const hit = target.getRootNode().elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
  if (hit === null || target.contains(hit)) return false;
  let found = hit.closest("dialog, [role=dialog], [role=alertdialog], [aria-modal=true]");
  for (let e = hit; found === null && e !== null; e = e.parentElement) {{
    const r = e.getBoundingClientRect();
    const seen = Math.max(0, Math.min(r.right, innerWidth) - Math.max(r.left, 0))
      * Math.max(0, Math.min(r.bottom, innerHeight) - Math.max(r.top, 0));
    const pinned = ["fixed", "sticky"].includes(getComputedStyle(e).position);
    if (pinned && seen >= {_MOST_OF_VIEW} * innerWidth * innerHeight) found = e;
  }}
  if (found === null) return false;
  found.setAttribute("{_MARK}", "");
  return true;
}}"""


class UnknownRefError(LookupError):
    """A step named a ref that is not on the page (any more)."""


class CoveredError(RuntimeError):
    """A step whose target a dialog covers; the message names the dialog."""


@dataclass(frozen=True, slots=True)
class StepLimits:
    """How long one step may wait for its element, and how long a click is watched for a change."""

    action_ms: float
    settle_ms: float


@dataclass(frozen=True, slots=True)
class _Accept:
    """The order to accept the next dialog; a prompt gets ``answer``."""

    answer: str | None


class DialogDesk:
    """One tab's JavaScript dialogs: what the page asked since the last report, and how the next one is answered.

    A dialog blocks the page until it is answered, so each is answered the moment it opens: dismissed, unless an
    ``accept_dialog`` step armed the desk, which accepts exactly the next one (a prompt with the step's text).
    """

    def __init__(self) -> None:
        self._asked: list[AskedDialog] = []
        self._armed: _Accept | None = None

    def arm(self, answer: str | None) -> str:
        """Accept the next dialog instead of dismissing it; returns the step's note."""
        self._armed = _Accept(answer)
        return "ok, the next dialog will be accepted" + (f" with '{answer}'" if answer is not None else "")

    def disarm(self) -> bool:
        """End the batch's arming; true when no dialog came to use it."""
        unused, self._armed = self._armed is not None, None
        return unused

    def take(self) -> list[AskedDialog]:
        """The dialogs asked since the last call."""
        asked, self._asked = self._asked, []
        return asked

    async def answer(self, dialog: Dialog) -> None:
        """The page's ``dialog`` event: answer it now, and remember what it asked."""
        armed, self._armed = self._armed, None
        reply = armed.answer if armed is not None and dialog.type == "prompt" else None
        self._asked.append(
            AskedDialog(kind=dialog.type, message=dialog.message, accepted=armed is not None, answer=reply)
        )
        if armed is None:
            await dialog.dismiss()
        else:
            await dialog.accept(reply)


async def watch(page: Page) -> DialogDesk:
    """Start counting the page's changes from the first moment of each document it loads, so that by the time of a
    click the page's own ticking is already known, and answer its dialogs; the desk holds what they asked."""
    await page.add_init_script(f"({_COUNT})()")
    desk = DialogDesk()
    page.on("dialog", desk.answer)
    return desk


async def _count(page: Page) -> int:
    return int(str(await page.evaluate(_COUNT)))  # pyright: ignore[reportAny] -- the script returns a number


async def element(page: Page, ref: str) -> Locator:
    locator = page.locator(f"aria-ref={ref}")
    if await locator.count() == 0:
        message = f"no element [{ref}] on {page.url}: take a new snapshot, the page has changed"
        raise UnknownRefError(message)
    return locator


async def _dialog_line(page: Page, target: Locator) -> str | None:
    """The outline line of the dialog on top of ``target`` as the model sees it, or None when none is."""
    if not await target.evaluate(_MARK_DIALOG):  # pyright: ignore[reportAny] -- the script returns a boolean
        return None
    marked = page.locator(f"[{_MARK}]").first
    try:
        lines = outline_lines(parse_snapshot(await marked.aria_snapshot(mode="ai", timeout=_COVER_MS)))
        return lines[0].text.strip() if lines else "an overlay"
    finally:
        await marked.evaluate(f"e => e.removeAttribute('{_MARK}')")


async def _unless_covered(
    page: Page, target: Locator, limits: StepLimits, act: Callable[[float], Awaitable[None]]
) -> None:
    """Run ``act`` (a Playwright action taking a timeout); fail within ``_COVER_MS`` when a dialog covers the target.

    Any other wait (not visible yet, a spinner over it) gets the rest of the action timeout, and a cover that clears
    within it is no failure.
    """
    if limits.action_ms <= _COVER_MS:
        await act(limits.action_ms)
        return
    try:
        await act(_COVER_MS)
    except PlaywrightTimeout as error:
        if action_done(str(error)):
            return  # it clicked and timed out waiting for the navigation it started: trying again would click twice
        dialog = await _dialog_line(page, target) if blocked_by_cover(str(error)) else None
        if dialog is not None:
            raise CoveredError(covered_note(dialog)) from error
        await act(limits.action_ms - _COVER_MS)


async def _click(page: Page, ref: str, limits: StepLimits) -> str:
    url, tabs, start = page.url, len(page.context.pages), await _count(page)
    target = await element(page, ref)
    await _unless_covered(page, target, limits, lambda ms: target.click(timeout=ms))
    try:
        end = int(str(await page.evaluate(_SETTLE, [start, limits.settle_ms])))  # pyright: ignore[reportAny] -- a number
    except PlaywrightError as error:
        if page.url == url and _NAVIGATED not in str(error):
            raise
        await page.wait_for_load_state("domcontentloaded", timeout=limits.action_ms)
        return f"ok, now at {page.url}"  # the click navigated and the old document went with the script
    if page.url != url:
        return f"ok, now at {page.url}"
    if len(page.context.pages) > tabs:
        return "ok, it opened a new tab"
    return "ok" if end != start else "nothing changed"


async def _upload(page: Page, ref: str, files: list[str], limits: StepLimits) -> str:
    target = await element(page, ref)
    if await target.evaluate("e => e instanceof HTMLInputElement && e.type === 'file'"):
        await target.set_input_files(files, timeout=limits.action_ms)
    else:
        async with page.expect_file_chooser(timeout=limits.action_ms) as chooser:
            await target.click(timeout=limits.action_ms)
        await (await chooser.value).set_files(files, timeout=limits.action_ms)
    return f"ok, {len(files)} file(s) set"


async def _scroll(page: Page, step: Step) -> str:
    if step.ref is not None:
        await (await element(page, step.ref)).scroll_into_view_if_needed()
    else:
        await page.evaluate("(up) => scrollBy(0, (up ? -0.8 : 0.8) * innerHeight)", step.text == "up")
    return "ok"


async def _run(page: Page, step: Step, limits: StepLimits, desk: DialogDesk) -> str:  # noqa: C901 -- one branch per action
    ref, text = step.ref or "", step.text or ""
    match step.do:
        case "click":
            return await _click(page, ref, limits)
        case "fill":
            await (await element(page, ref)).fill(text, timeout=limits.action_ms)
        case "type":
            await (await element(page, ref)).press_sequentially(text, timeout=limits.action_ms)
        case "press" if step.ref is None:
            await page.keyboard.press(text)
        case "press":
            await (await element(page, ref)).press(text, timeout=limits.action_ms)
        case "select":
            await (await element(page, ref)).select_option(label=text, timeout=limits.action_ms)
        case "check":
            box = await element(page, ref)
            await _unless_covered(page, box, limits, lambda ms: box.check(timeout=ms))
        case "uncheck":
            box = await element(page, ref)
            await _unless_covered(page, box, limits, lambda ms: box.uncheck(timeout=ms))
        case "upload":
            return await _upload(page, ref, step.files or [], limits)
        case "scroll":
            return await _scroll(page, step)
        case "accept_dialog":
            return desk.arm(step.text)
    return "ok"


def _why(error: PlaywrightError) -> str:
    """The useful line of a Playwright error: what blocks the element, else the first line."""
    lines = str(error).splitlines()
    blocker = next((ln.strip(" -") for ln in lines if "intercepts pointer events" in ln), None)
    return f"failed: {blocker}" if blocker else f"failed: {lines[0] if lines else type(error).__name__}"


async def run_step(page: Page, step: Step, limits: StepLimits, desk: DialogDesk) -> StepOutcome:
    """Run one step; a Playwright failure becomes a failed outcome naming what blocked it.

    The note ends with every dialog the page opened since the last step, and how it was answered.
    """
    try:
        note = await _run(page, step, limits, desk)
    except PlaywrightTimeout as error:
        return StepOutcome(step=step, note=with_dialogs(_why(error), desk.take()), failed=True)
    except (UnknownRefError, CoveredError) as error:
        return StepOutcome(step=step, note=with_dialogs(f"failed: {error}", desk.take()), failed=True)
    return StepOutcome(step=step, note=with_dialogs(note, desk.take()), failed=False)
