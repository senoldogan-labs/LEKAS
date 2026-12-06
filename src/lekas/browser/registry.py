"""The browsers of the runs that are running, so the server can reach a run's screen."""

from lekas.browser.shared import RunBrowser


class RunBrowsers:
    """Each running run's browser by run id: the tool runner adds it when the run starts, removes it at the end."""

    def __init__(self) -> None:
        self._by_run: dict[str, RunBrowser] = {}

    def add(self, run_id: str, browser: RunBrowser) -> None:
        """Register the browser of a run that started."""
        self._by_run[run_id] = browser

    def remove(self, run_id: str) -> None:
        """Forget the browser of a run that ended."""
        del self._by_run[run_id]

    def get(self, run_id: str) -> RunBrowser | None:
        """The run's browser, or None when the run has none (it ended, or it runs without browser tools)."""
        return self._by_run.get(run_id)
