"""The status line of every tool family: its Turkish verb and its safe target. Pure, so tested without a run."""

import pytest

from lekas.core.runs import StatusEvent
from lekas.core.status import StatusTracker, safe_app, safe_host

type Case = tuple[str, dict[str, object], str, str | None]

B = "mcp__lekas__browser_"
D = "mcp__lekas__desktop_"
URL = "https://www.duunitori.fi/tyopaikat?q=ilmoitus&u=me@x.fi#top"


def act(*actions: str) -> dict[str, object]:
    return {"steps": [{"do": do, "ref": "e1", "text": "secret", "files": ["/p"]} for do in actions]}


# Each case is run on a fresh tracker after a browser_open of URL, so browser calls know their host.
CASES: list[Case] = [
    ("Bash", {"command": "rm -rf /tmp/x"}, "Komut çalıştırıyor", None),
    ("Read", {"file_path": "/home/me/cv.pdf"}, "Dosya okuyor", None),
    ("Edit", {"file_path": "/a"}, "Dosya düzenliyor", None),
    ("Write", {"file_path": "/a", "content": "x"}, "Dosya yazıyor", None),
    ("Grep", {"pattern": "p"}, "Dosyalarda arıyor", None),
    ("Glob", {"pattern": "*"}, "Dosyalarda arıyor", None),
    ("WebSearch", {"query": "my private query"}, "Web'de arıyor", None),
    ("WebFetch", {"url": "https://docs.python.org/3/x?y=1"}, "Sayfa okuyor", "docs.python.org"),
    ("WebFetch", {"url": "not a url"}, "Sayfa okuyor", None),
    ("WebFetch", {}, "Sayfa okuyor", None),
    ("Task", {"prompt": "p"}, "Yardımcı ajan çalıştırıyor", None),
    ("Agent", {"prompt": "p"}, "Yardımcı ajan çalıştırıyor", None),
    ("TodoWrite", {"todos": []}, "Plan güncelliyor", None),
    ("Unknown", {}, "Çalışıyor", None),
    (f"{B}open", {"url": "https://jobs.example.com:8443/a?b=c"}, "Sayfa açılıyor", "jobs.example.com"),
    (f"{B}open", {"url": "file:///Users/me/a.html"}, "Sayfa açılıyor", None),
    (f"{B}snapshot", {}, "Sayfa okunuyor", "duunitori.fi"),
    (f"{B}read_text", {"ref": "e4"}, "Sayfa okunuyor", "duunitori.fi"),
    (f"{B}screenshot", {}, "Sayfanın görüntüsü alınıyor", "duunitori.fi"),
    (f"{B}eval", {"script": "document.cookie"}, "Sayfada betik çalıştırılıyor", "duunitori.fi"),
    (f"{B}wait_for", {"until": "quiet"}, "Sayfa bekleniyor", "duunitori.fi"),
    (f"{B}act", act("click"), "Sayfada tıklanıyor", "duunitori.fi"),
    (f"{B}act", act("click", "fill", "click"), "Form dolduruluyor", "duunitori.fi"),
    (f"{B}act", act("type"), "Form dolduruluyor", "duunitori.fi"),
    (f"{B}act", act("select"), "Form dolduruluyor", "duunitori.fi"),
    (f"{B}act", act("check"), "Form dolduruluyor", "duunitori.fi"),
    (f"{B}act", act("uncheck"), "Form dolduruluyor", "duunitori.fi"),
    (f"{B}act", act("upload"), "Dosya yükleniyor", "duunitori.fi"),
    (f"{B}act", act("press"), "Sayfada tuşa basılıyor", "duunitori.fi"),
    (f"{B}act", act("scroll"), "Sayfa kaydırılıyor", "duunitori.fi"),
    (f"{B}act", {"steps": "wrong"}, "Sayfada çalışılıyor", "duunitori.fi"),
    (f"{B}tabs", {"do": "list"}, "Sekmelere bakılıyor", "duunitori.fi"),
    (f"{B}tabs", {"do": "switch", "tab": "t2"}, "Sekme değiştiriliyor", "duunitori.fi"),
    (f"{B}tabs", {"do": "close", "tab": "t2"}, "Sekme kapatılıyor", "duunitori.fi"),
    (f"{B}future_tool", {}, "Tarayıcıda çalışıyor", "duunitori.fi"),
    (f"{D}apps", {"do": "list"}, "Uygulamalara bakılıyor", None),
    (f"{D}apps", {"do": "open", "name": "Takvim"}, "Uygulama açılıyor", "Takvim"),
    (f"{D}apps", {"do": "activate", "name": "Calendar.app"}, "Uygulama öne getiriliyor", "Calendar"),
    (f"{D}apps", {"do": "open", "name": "/Users/me/Secret.app"}, "Uygulama açılıyor", None),
    (f"{D}apps", {"do": "bogus"}, "Uygulamalara bakılıyor", None),
    (f"{D}snapshot", {"app": "Takvim"}, "Pencere okunuyor", "Takvim"),
    (f"{D}snapshot", {}, "Pencere okunuyor", None),
    (f"{D}screenshot", {"app": "Safari"}, "Ekran görüntüsü alınıyor", "Safari"),
    (f"{D}screenshot", {"x": 0, "y": 0, "width": 9, "height": 9}, "Ekran görüntüsü alınıyor", None),
    (f"{D}apple_script", {"script": 'tell application "Notes" to make new note'}, "AppleScript çalışıyor", "Notes"),
    (f"{D}apple_script", {"script": 'do shell script "id"'}, "AppleScript çalışıyor", None),
    (f"{D}act", {"steps": [{"do": "type", "text": "my password"}]}, "Mac'te çalışıyor", None),
    (f"{D}future_tool", {}, "Mac'te çalışıyor", None),
    ("mcp__lekas__memory_search", {"query": "kahve"}, "Bellekte arıyor", None),
    ("mcp__lekas__memory_save", {"topic": "t", "text": "x", "origin": "owner_said"}, "Belleğe kaydediyor", None),
    ("mcp__lekas__memory_forget", {"memory_id": "m1"}, "Bellekten siliyor", None),
    ("mcp__lekas__memory_future", {}, "Belleğe bakıyor", None),
    ("mcp__lekas__mail_search", {}, "Postaya bakıyor", None),
    ("mcp__lekas__vault_get", {}, "Araç kullanıyor", None),
    ("mcp__github__list", {}, "Araç kullanıyor", None),
]


@pytest.mark.parametrize(("tool", "tool_input", "text", "target"), CASES)
def test_every_tool_says_its_verb_and_a_safe_target(
    tool: str, tool_input: dict[str, object], text: str, target: str | None
) -> None:
    status = StatusTracker()
    if tool.startswith(B) and tool != f"{B}open":
        status.on_tool_use("t0", f"{B}open", {"url": URL})
    assert status.on_tool_use("t1", tool, tool_input) == StatusEvent(kind="status", text=text, target=target)


@pytest.mark.parametrize(
    ("url", "host"),
    [
        ("https://user:pw@www.Example.COM:8080/a/b?c=d#e", "example.com"),
        ("http://127.0.0.1:3000/", "127.0.0.1"),
        ("https://xn--tyopaikat-0cb.fi/", "xn--tyopaikat-0cb.fi"),
        ("https://" + "a" * 80 + ".com/", "a" * 47 + "…"),
        ("about:blank", None),
        ("file:///etc/passwd", None),
        ("http://[::1/", None),
        ("mailto:me@x.fi", None),
        ("", None),
    ],
)
def test_a_host_is_shown_without_credentials_port_path_or_query(url: str, host: str | None) -> None:
    assert safe_host(url) == host


@pytest.mark.parametrize(
    ("name", "app"),
    [
        ("Takvim", "Takvim"),
        ("Calendar.app", "Calendar"),
        (" Mail \n", "Mail"),
        ("/Applications/X.app", None),
        ("", None),
        (None, None),
        ("a\x07b", None),
    ],
)
def test_an_app_name_is_shown_only_when_it_is_a_plain_name(name: str | None, app: str | None) -> None:
    assert safe_app(name) == app
