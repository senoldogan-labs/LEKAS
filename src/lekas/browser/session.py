"""One run's view of the browser: the tabs it opened, and the outline of each.

A run closes only the tabs it opened; the owner's other tabs in the same profile are never touched.
"""

import contextlib
import itertools
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from playwright.async_api import BrowserContext, Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from lekas.browser.act import StepLimits, run_step, watch
from lekas.browser.waiting import wait_until
from lekas.core.act import Step, StepOutcome, change_report, check_steps, outcome_lines
from lekas.core.browser import PageView, page_view_text
from lekas.core.outline import Outline, fit_outline, outline_lines, parse_snapshot
from lekas.core.reading import WaitInput, check_wait

_SCHEMES = frozenset({"http", "https", "file", "about"})


class UnknownTabError(LookupError):
    """A tool named a tab this run did not open, or one that has closed."""


class BadUrlError(ValueError):
    """A URL a tool may not open: relative, or of a scheme the browser tools do not serve."""


class SnapshotTimeoutError(TimeoutError):
    """Even the partial outline of a page did not finish in time."""


@dataclass(frozen=True, slots=True)
class Limits:
    """How long the browser may take and how much text an outline may hold."""

    outline_chars: int  # the budget of one outline; the main token cost of every browser step
    snapshot_ms: float  # the full snapshot's time limit before the partial one is taken
    partial_depth: int  # how many levels the partial snapshot of a heavy page keeps
    load_ms: float  # how long opening waits for the page's load event after its DOM is ready
    steps: StepLimits  # how long an act step waits for its element, and how long a click is watched
    read_chars: int  # how much text one read_text answer holds


class BrowserSession:
    """The tabs one run opened in a browser context, by short ids (``t1``, ``t2`` …)."""

    def __init__(self, context: BrowserContext, limits: Limits) -> None:
        self._context = context
        self._limits = limits
        self._tabs: dict[str, Page] = {}
        self._ids = (f"t{n}" for n in itertools.count(1))
        self._last: str | None = None
        self._on_current: Callable[[Page | None], None] | None = None
        self._outlines: dict[str, list[str]] = {}  # the outline each tab showed last, to report what an act changed
        context.on("page", self._adopt_popup)

    async def _adopt_popup(self, page: Page) -> None:
        """A tab opened by one of this run's tabs (a popup, a target=_blank link) belongs to the run too."""
        opener = await page.opener()
        if opener is not None and opener in self._tabs.values():
            await watch(page)
            self._tabs[next(self._ids)] = page

    def follow_current(self, listener: Callable[[Page | None], None]) -> None:
        """Tell ``listener`` the current tab now and whenever it changes (None: the run has no tab)."""
        self._on_current = listener
        listener(self.current_page())

    def current_page(self) -> Page | None:
        """The tab the run used last, or None when it has none open."""
        page = self._tabs.get(self._last) if self._last is not None else None
        return None if page is None or page.is_closed() else page

    def _set_last(self, tab_id: str | None) -> None:
        changed = tab_id != self._last
        self._last = tab_id
        if changed and self._on_current is not None:
            self._on_current(self.current_page())

    @property
    def read_chars(self) -> int:
        """How much text one read_text answer holds."""
        return self._limits.read_chars

    def page(self, tab: str | None) -> tuple[str, Page]:
        """The tab of the given id, or the tab used last; raises when there is none."""
        tab_id = tab or self._last
        page = self._tabs.get(tab_id) if tab_id is not None else None
        if tab_id is None or page is None or page.is_closed():
            message = f"no open tab {tab_id!r} in this run; open tabs: {sorted(self._open_ids())}"
            raise UnknownTabError(message)
        self._set_last(tab_id)
        return tab_id, page

    def _open_ids(self) -> list[str]:
        return [tab_id for tab_id, page in self._tabs.items() if not page.is_closed()]

    async def open(self, url: str, tab: str | None) -> PageView:
        """Load ``url`` in a new tab (or the given one) and return its outline in the same result."""
        if urlsplit(url).scheme not in _SCHEMES:
            message = f"cannot open {url!r}: give an absolute http(s) URL"
            raise BadUrlError(message)
        if tab is None:
            tab_id, page = next(self._ids), await self._context.new_page()
            await watch(page)
            self._tabs[tab_id] = page
            self._set_last(tab_id)
        else:
            tab_id, page = self.page(tab)
        await page.goto(url, wait_until="domcontentloaded")
        # A page still loading images or ads after load_ms is read as it is: its DOM is ready.
        with contextlib.suppress(PlaywrightTimeout):
            await page.wait_for_load_state("load", timeout=self._limits.load_ms)
        return await self.view(tab_id)

    async def view(self, tab: str | None) -> PageView:
        """The tab's current outline, partial on a page too heavy for a full snapshot in time."""
        tab_id, page = self.page(tab)
        partial = False
        try:
            snapshot = await page.aria_snapshot(mode="ai", boxes=True, timeout=self._limits.snapshot_ms)
        except PlaywrightTimeout:
            partial = True
            snapshot = await self._partial(page)
        height = float(str(await page.evaluate("String(innerHeight)")))  # pyright: ignore[reportAny] -- a JS string
        outline: Outline = fit_outline(outline_lines(parse_snapshot(snapshot)), self._limits.outline_chars, height)
        self._outlines[tab_id] = outline.text.split("\n")
        return PageView(tab=tab_id, url=page.url, title=await page.title(), outline=outline.text, partial=partial)

    async def act(self, steps: list[Step], tab: str | None) -> str:
        """Run a batch of steps, stopping at the first failure; report each step and what changed on the page."""
        check_steps(steps)
        tab_id, page = self.page(tab)
        before = await self._last_outline(tab_id)
        outcomes: list[StepOutcome] = []
        for step in steps:
            outcomes.append(await run_step(page, step, self._limits.steps))
            if outcomes[-1].failed:
                break
        return await self._report(tab_id, outcome_lines(outcomes), before)

    async def wait_for(self, condition: WaitInput) -> str:
        """Wait for a condition on the page; report whether it was met, how long it took, and what changed."""
        check_wait(condition)
        tab_id, page = self.page(condition.tab)
        before = await self._last_outline(tab_id)
        lead = await wait_until(page, condition)
        return await self._report(tab_id, [lead], before)

    async def _last_outline(self, tab_id: str) -> list[str]:
        return self._outlines.get(tab_id) or (await self.view(tab_id)).outline.split("\n")

    async def _report(self, tab_id: str, lead: list[str], before: list[str]) -> str:
        view = await self.view(tab_id)
        return change_report(lead, page_view_text(view).split("\n", 1)[0], before, view.outline.split("\n"))

    async def _partial(self, page: Page) -> str:
        try:
            return await page.locator("body").aria_snapshot(
                mode="ai", boxes=True, depth=self._limits.partial_depth, timeout=self._limits.snapshot_ms
            )
        except PlaywrightTimeout as error:
            limits = self._limits
            message = f"{page.url}: no outline in {limits.snapshot_ms:.0f} ms, even at depth {limits.partial_depth}"
            raise SnapshotTimeoutError(message) from error

    def tabs_text(self) -> str:
        """This run's open tabs, one line each; the one used last is marked with ``*``."""
        lines = [f"[{t}]{'*' if t == self._last else ''} {p.url}" for t, p in self._tabs.items() if not p.is_closed()]
        return "\n".join(lines) or "No open tabs in this run."

    async def close_tab(self, tab: str) -> None:
        """Close one tab this run opened."""
        tab_id, page = self.page(tab)
        await page.close()
        del self._tabs[tab_id]
        self._set_last(next(iter(self._open_ids()), None))

    async def close(self) -> None:
        """Close every tab this run opened, and only those."""
        for page in self._tabs.values():
            if not page.is_closed():
                await page.close()
        self._tabs.clear()
        self._set_last(None)
