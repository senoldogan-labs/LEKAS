"""What the one status line says while a tool runs: the tool's verb in Turkish and, where known, its target.

The target is only ever a safe host (``duunitori.fi``) or an app name (``Takvim``): never a full URL, a path, a query
string, file content or typed text. The verb names the family and what the call does, so the line says what LEKAS is
doing instead of a generic "Tarayıcıda çalışılıyor".

The page a browser call acts on is not in its input (a click carries a ref), so the tracker remembers the host the
run last opened or was last told it is at; the app a computer-use step acts on is the one the run last named.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, ValidationError

from lekas.core.act import ActInput
from lekas.core.browser import OpenInput
from lekas.core.reading import TabsInput
from lekas.core.runs import THINKING_STATUS, StatusEvent, summarize_input

LEKAS_PREFIX = "mcp__lekas__"
TARGET_LIMIT = 48

_SAFE_HOST = re.compile(r"[\w.-]+")
_PAGE_HEADER = re.compile(r"^\[t\d+\][^\n]*? \| (\w+://\S+)", re.MULTILINE)
_NOW_AT = re.compile(r"^ok, now at (\w+://\S+)", re.MULTILINE)
_TELL_APP = re.compile(r'\btell\s+application\s+"([^"\n]+)"', re.IGNORECASE)

_BUILT_IN: dict[str, str] = {
    "Bash": "Komut çalıştırılıyor",
    "Read": "Dosya okunuyor",
    "Edit": "Dosya düzenleniyor",
    "Write": "Dosya yazılıyor",
    "Grep": "Dosyalarda aranıyor",
    "Glob": "Dosyalarda aranıyor",
    "WebSearch": "Web'de aranıyor",
    "Task": "Yardımcı ajan çalıştırılıyor",
    "Agent": "Yardımcı ajan çalıştırılıyor",
    "TodoWrite": "Plan güncelleniyor",
}
_WEB_FETCH = "Sayfa okunuyor"

_BROWSER: dict[str, str] = {
    "browser_open": "Sayfa açılıyor",
    "browser_snapshot": "Sayfa okunuyor",
    "browser_read_text": "Sayfa okunuyor",
    "browser_screenshot": "Sayfanın görüntüsü alınıyor",
    "browser_eval": "Sayfada betik çalıştırılıyor",
    "browser_wait_for": "Sayfa bekleniyor",
}
_BROWSER_ACT = "Sayfada çalışılıyor"
_FORM = "Form dolduruluyor"
# What a batch of act steps is called, by the first of these actions it holds: a form beats a click that sends it.
_ACT_VERBS: tuple[tuple[frozenset[str], str], ...] = (
    (frozenset({"fill", "type", "select", "check", "uncheck"}), _FORM),
    (frozenset({"upload"}), "Dosya yükleniyor"),
    (frozenset({"click"}), "Sayfada tıklanıyor"),
    (frozenset({"press"}), "Sayfada tuşa basılıyor"),
    (frozenset({"scroll"}), "Sayfa kaydırılıyor"),
)
_TABS: dict[str, str] = {"list": "Sekmelere bakılıyor", "switch": "Sekme değiştiriliyor", "close": "Sekme kapatılıyor"}

_DESKTOP: dict[str, str] = {
    "desktop_act": "Mac'te çalışılıyor",
    "desktop_snapshot": "Pencere okunuyor",
    "desktop_screenshot": "Ekran görüntüsü alınıyor",
    "desktop_apple_script": "AppleScript çalıştırılıyor",
}
_APPS: dict[str, str] = {
    "list": "Uygulamalara bakılıyor",
    "open": "Uygulama açılıyor",
    "activate": "Uygulama öne getiriliyor",
}

_MEMORY: dict[str, str] = {
    "memory_search": "Bellekte aranıyor",
    "memory_save": "Belleğe kaydediliyor",
    "memory_forget": "Bellekten siliniyor",
}
_MEMORY_OTHER = "Belleğe bakılıyor"
_MAIL = "Postaya bakılıyor"
_OTHER_MCP = "Araç kullanılıyor"
_UNKNOWN = "Çalışıyor"


class _UrlArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    url: str


class _AppArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    app: str | None = None


class _AppsArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    do: Literal["list", "open", "activate"]
    name: str | None = None


class _ScriptArgs(BaseModel):
    model_config = ConfigDict(extra="ignore")

    script: str


@dataclass(frozen=True, slots=True)
class Status:
    """A status line: what LEKAS is doing, and on which host or app when that is known and safe to show."""

    text: str
    target: str | None


def safe_host(url: str) -> str | None:
    """The host of ``url`` without ``www.``, or None for a URL with no plain host (a file, about:blank, a mistake)."""
    try:
        host = urlsplit(url.strip()).hostname
    except ValueError:
        return None
    host = (host or "").removeprefix("www.")
    return summarize_input(host, TARGET_LIMIT) if _SAFE_HOST.fullmatch(host) else None


def safe_app(name: str | None) -> str | None:
    """An app name fit to show (no ``.app``, no path, one printable line), or None."""
    flat = " ".join((name or "").split()).removesuffix(".app")
    if not flat or "/" in flat or not flat.isprintable():
        return None
    return summarize_input(flat, TARGET_LIMIT)


def _args[M: BaseModel](model: type[M], tool_input: Mapping[str, object]) -> M | None:
    """The input as ``model``, or None when the model sent another shape (the tool then fails with the reason)."""
    try:
        return model.model_validate(dict(tool_input))
    except ValidationError:
        return None


def _act_verb(tool_input: Mapping[str, object]) -> str:
    args = _args(ActInput, tool_input)
    done: set[str] = {step.do for step in args.steps} if args else set()
    return next((verb for actions, verb in _ACT_VERBS if actions & done), _BROWSER_ACT)


def _tabs_verb(tool_input: Mapping[str, object]) -> str:
    args = _args(TabsInput, tool_input)
    return _TABS[args.do] if args else _TABS["list"]


class StatusTracker:
    """The status line of one run: the verb of each tool call, with the page or app it acts on, coalesced.

    ``on_tool_use`` answers the event to show, or None when it would repeat what is shown. ``on_tool_result`` lets the
    browser's own answer (a page header, "now at …") correct the host after a click that navigated, and takes the line
    back to thinking when the last tool in flight has answered: then the model is what the run waits on.
    """

    def __init__(self) -> None:
        self._shown = Status(THINKING_STATUS, None)
        self._host: str | None = None  # where the run's browser is: opened last, or told so
        self._app: str | None = None
        self._calls: dict[str, str] = {}

    def on_tool_use(self, tool_id: str, tool: str, tool_input: Mapping[str, object]) -> StatusEvent | None:
        """The status event for a tool call, or None when the line already says it."""
        self._calls[tool_id] = tool
        return self._show(self._status(tool, tool_input))

    def on_tool_result(self, tool_id: str, text: str) -> StatusEvent | None:
        """Learn the host a browser call ended on from its answer; the thinking line once no tool is in flight."""
        if self._calls.pop(tool_id, "").startswith(f"{LEKAS_PREFIX}browser_"):
            found = _NOW_AT.search(text) or _PAGE_HEADER.search(text)
            self._host = safe_host(found.group(1)) if found is not None else self._host
        return None if self._calls else self._show(Status(THINKING_STATUS, None))

    def _show(self, status: Status) -> StatusEvent | None:
        if status == self._shown:
            return None
        self._shown = status
        return StatusEvent(kind="status", text=status.text, target=status.target)

    @property
    def current(self) -> Status:
        """The line of the latest tool call (what ``on_tool_use`` showed or found already shown)."""
        return self._shown

    def _status(self, tool: str, tool_input: Mapping[str, object]) -> Status:
        if tool == "WebFetch":
            url = _args(_UrlArgs, tool_input)
            return Status(_WEB_FETCH, safe_host(url.url) if url else None)
        if tool.startswith(LEKAS_PREFIX):
            return self._lekas(tool.removeprefix(LEKAS_PREFIX), tool_input)
        if tool.startswith("mcp__"):
            return Status(_OTHER_MCP, None)
        return Status(_BUILT_IN.get(tool, _UNKNOWN), None)

    def _lekas(self, name: str, tool_input: Mapping[str, object]) -> Status:
        if name.startswith("browser_"):
            return self._browser(name, tool_input)
        if name.startswith("desktop_"):
            return self._desktop(name, tool_input)
        if name.startswith("memory_"):
            return Status(_MEMORY.get(name, _MEMORY_OTHER), None)
        return Status(_MAIL if name.startswith("mail_") else _OTHER_MCP, None)

    def _browser(self, name: str, tool_input: Mapping[str, object]) -> Status:
        if name == "browser_open":
            opened = _args(OpenInput, tool_input)
            self._host = safe_host(opened.url) if opened else self._host
        if name == "browser_act":
            text = _act_verb(tool_input)
        elif name == "browser_tabs":
            text = _tabs_verb(tool_input)
        else:
            text = _BROWSER.get(name, "Tarayıcıda çalışılıyor")
        return Status(text, self._host)

    def _desktop(self, name: str, tool_input: Mapping[str, object]) -> Status:
        if name == "desktop_apps":
            return self._apps(tool_input)
        if name == "desktop_apple_script":
            script = _args(_ScriptArgs, tool_input)
            found = _TELL_APP.search(script.script) if script else None
            self._app = safe_app(found.group(1) if found else None)
        elif name in {"desktop_snapshot", "desktop_screenshot"}:
            shot = _args(_AppArgs, tool_input)
            self._app = safe_app(shot.app if shot else None)  # no app named: the front one, which is not known here
        return Status(_DESKTOP.get(name, _DESKTOP["desktop_act"]), self._app)

    def _apps(self, tool_input: Mapping[str, object]) -> Status:
        args = _args(_AppsArgs, tool_input)
        if args is None or args.do == "list":
            return Status(_APPS["list"], None)
        self._app = safe_app(args.name)
        return Status(_APPS[args.do], self._app)
