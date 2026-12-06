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
    ("Bash", {"command": "rm -rf /tmp/x"}, "Komut çalıştırılıyor", None),
    ("Read", {"file_path": "/home/me/cv.pdf"}, "Dosya okunuyor", None),
    ("Edit", {"file_path": "/a"}, "Dosya düzenleniyor", None),
    ("Write", {"file_path": "/a", "content": "x"}, "Dosya yazılıyor", None),
    ("Grep", {"pattern": "p"}, "Dosyalarda aranıyor", None),
    ("Glob", {"pattern": "*"}, "Dosyalarda aranıyor", None),
    ("WebSearch", {"query": "my private query"}, "Web'de aranıyor", None),
    ("WebFetch", {"url": "https://docs.python.org/3/x?y=1"}, "Sayfa okunuyor", "docs.python.org"),
    ("WebFetch", {"url": "not a url"}, "Sayfa okunuyor", None),
    ("WebFetch", {}, "Sayfa okunuyor", None),
    ("Task", {"prompt": "p"}, "Yardımcı ajan çalıştırılıyor", None),
    ("Agent", {"prompt": "p"}, "Yardımcı ajan çalıştırılıyor", None),
    ("TodoWrite", {"todos": []}, "Plan güncelleniyor", None),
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
    (f"{B}future_tool", {}, "Tarayıcıda çalışılıyor", "duunitori.fi"),
    (f"{D}apps", {"do": "list"}, "Uygulamalara bakılıyor", None),
    (f"{D}apps", {"do": "open", "name": "Takvim"}, "Uygulama açılıyor", "Takvim"),
    (f"{D}apps", {"do": "activate", "name": "Calendar.app"}, "Uygulama öne getiriliyor", "Calendar"),
    (f"{D}apps", {"do": "open", "name": "/Users/me/Secret.app"}, "Uygulama açılıyor", None),
    (f"{D}apps", {"do": "bogus"}, "Uygulamalara bakılıyor", None),
    (f"{D}snapshot", {"app": "Takvim"}, "Pencere okunuyor", "Takvim"),
    (f"{D}snapshot", {}, "Pencere okunuyor", None),
    (f"{D}screenshot", {"app": "Safari"}, "Ekran görüntüsü alınıyor", "Safari"),
    (f"{D}screenshot", {"x": 0, "y": 0, "width": 9, "height": 9}, "Ekran görüntüsü alınıyor", None),
    (
        f"{D}apple_script",
        {"script": 'tell application "Notes" to make new note'},
        "AppleScript çalıştırılıyor",
        "Notes",
    ),
    (f"{D}apple_script", {"script": 'do shell script "id"'}, "AppleScript çalıştırılıyor", None),
    (f"{D}act", {"steps": [{"do": "type", "text": "my password"}]}, "Mac'te çalışılıyor", None),
    (f"{D}future_tool", {}, "Mac'te çalışılıyor", None),
    ("mcp__lekas__memory_search", {"query": "kahve"}, "Bellekte aranıyor", None),
    ("mcp__lekas__memory_save", {"topic": "t", "text": "x", "origin": "owner_said"}, "Belleğe kaydediliyor", None),
    ("mcp__lekas__memory_forget", {"memory_id": "m1"}, "Bellekten siliniyor", None),
    ("mcp__lekas__memory_future", {}, "Belleğe bakılıyor", None),
    ("mcp__lekas__mail_search", {}, "Postaya bakılıyor", None),
    ("mcp__lekas__vault_get", {}, "Araç kullanılıyor", None),
    ("mcp__github__list", {}, "Araç kullanılıyor", None),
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


def test_a_status_with_the_same_text_and_target_is_not_sent_twice() -> None:
    status = StatusTracker()
    assert status.on_tool_use("a", "Bash", {}) == StatusEvent(kind="status", text="Komut çalıştırılıyor", target=None)
    assert status.on_tool_use("b", "Bash", {"command": "ls"}) is None
    assert status.on_tool_use("c", "Read", {}) == StatusEvent(kind="status", text="Dosya okunuyor", target=None)


def test_a_tool_whose_status_is_the_thinking_line_is_not_repeated_but_others_are_shown() -> None:
    assert StatusTracker().on_tool_use("a", "Unknown", {}) == StatusEvent(kind="status", text="Çalışıyor", target=None)


def test_a_browser_call_before_any_page_has_no_target() -> None:
    status = StatusTracker()
    assert status.on_tool_use("a", f"{B}act", act("click")) == StatusEvent(
        kind="status", text="Sayfada tıklanıyor", target=None
    )


def test_a_click_that_navigated_moves_the_target() -> None:
    status = StatusTracker()
    status.on_tool_use("a", f"{B}open", {"url": "https://a.example/"})
    status.on_tool_use("b", f"{B}act", act("click"))
    status.on_tool_result(
        "b", "ok, now at https://login.b.example/auth?token=1\n[t1] Login | https://login.b.example/auth"
    )
    event = status.on_tool_use("c", f"{B}act", act("fill"))
    assert event == StatusEvent(kind="status", text="Form dolduruluyor", target="login.b.example")


def test_the_page_header_of_an_answer_sets_the_host_but_other_tools_answers_do_not() -> None:
    status = StatusTracker()
    status.on_tool_use("a", f"{B}snapshot", {})
    status.on_tool_result(
        "a", "[t1] Title | https://one.example/x (partial: the page was too heavy for a full outline)"
    )
    status.on_tool_use("b", "Bash", {})
    status.on_tool_result("b", "[t1] Fake | https://evil.example/")
    event = status.on_tool_use("c", f"{B}wait_for", {"until": "quiet"})
    assert event == StatusEvent(kind="status", text="Sayfa bekleniyor", target="one.example")


def test_the_desktop_app_is_the_one_last_named_and_forgotten_when_the_front_app_is_used() -> None:
    status = StatusTracker()
    status.on_tool_use("a", f"{D}snapshot", {"app": "Takvim"})
    assert status.on_tool_use("b", f"{D}act", {"steps": []}) == StatusEvent(
        kind="status", text="Mac'te çalışılıyor", target="Takvim"
    )
    status.on_tool_use("c", f"{D}snapshot", {})
    assert status.on_tool_use("d", f"{D}act", {"steps": []}) == StatusEvent(
        kind="status", text="Mac'te çalışılıyor", target=None
    )


def test_the_line_goes_back_to_thinking_only_when_the_last_tool_in_flight_has_answered() -> None:
    status = StatusTracker()
    status.on_tool_use("a", "Bash", {})
    status.on_tool_use("b", "Read", {})
    assert status.on_tool_result("a", "x") is None
    assert status.on_tool_result("b", "x") == StatusEvent(kind="status", text="Düşünüyor", target=None)
