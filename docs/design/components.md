# LEKAS components

Every component, its states and its numbers. Tokens (colour, type roles, spacing, radii, glass, motion) are defined in
[tokens.md](tokens.md); this file only refers to them. Measures are written iPhone / Mac. UI strings are Turkish and
live in the string catalogue.

## Navigation

One code path: `NavigationSplitView` with `preferredCompactColumn = .detail`.

| | iPhone (collapsed to a stack) | Mac (two columns + inspector) |
|---|---|---|
| Opens on | Chat | Chat (`Sohbet` selected) |
| List column | Pushed back to with leading `sidebar.leading`; inset list, rows 52 / 64 | Sidebar, system glass, width 240 (min 200, max 320), ⌃⌘S toggles |
| List items | `Sohbet`, sections `Çalışmalar`, `Bellek`, `Zamanlamalar`, then `Ayarlar` | Same, without `Ayarlar` (Settings scene, ⌘,) |
| Title | Custom principal item: `LEKAS` 17 / 22 Semibold + subtitle row 13 / 16 | System title `Sohbet` + `.navigationSubtitle` |
| Trailing toolbar | One `ellipsis` menu: `Yeni konu`, `Çalışmalar`, `Ayarlar` (one item per side, so the system draws circles, not capsule groups) | Group: `sidebar.trailing` (inspector), `ellipsis` |
| Run detail | Push | `.inspector`, width 360 (min 320, max 420) |
| Tab bar | None: a tab bar plus the composer stacks two glass bars, and one main chat needs no tabs | — |
| Window | — | Min 720 × 480; detail column starts at the sidebar's edge |
| Shortcuts | hardware keyboard as Mac | ⌘1 Sohbet, ⌘2 Çalışmalar, ⌘3 Bellek, ⌘4 Zamanlamalar, ⌘F search, ⌘, settings |
| Hover | none | message actions, row and chip overlays 4 %, chip tooltips; pointer stays the system arrow |
| Haptics | `.impact(weight: .light)` on send, `.success` when a watched run ends, `.warning` on an approval | none |

No status mirror in the toolbar or subtitle: the run's status lives in its status line and, when that is scrolled
away, in the jump capsule above the composer.

## Sidebar and list rows

| Element | iPhone | Mac |
|---|---|---|
| Height | 52, two-line 64 | 28 |
| Leading state slot | 20 | 16 |
| Title / detail | row title / row detail (`ink.secondary`) | 13 / 11 `ink.secondary` |
| Trailing | relative time, caption `ink.secondary` | relative time, 11 `ink.secondary` |

| State | Look |
|---|---|
| Rest | No fill, title `ink.primary` |
| Hover (Mac) | `bg.raised` at 60 %, 0.12 s |
| Pressed (iPhone) | `bg.raised` |
| Selected | `signal.selectionFill`; title and detail stay ink (signals shown as dots only, see tokens.md) |
| Selected, window not key | `ink.primary` at 5 % (half of `signal.selectionFill`) |
| Keyboard focus | System focus ring, `accent` (ink, via `AccentColor`) |
| Run running | Leading static face 14 in the current pose (no loop in the sidebar); detail = status text, e.g. `Tarayıcıda çalışıyor` |
| Run waiting | 6 pt `signal.waiting` dot; detail `Seni bekliyor` |
| Run failed | 6 pt `signal.error` dot; detail `Başarısız · <reason>` |
| Unread | 6 pt `ink.primary` dot; title Medium |
| Done and read | No glyph; runs older than 7 days fold under `Daha eski` (system collapsible section) |

## Messages

**User message.** Trailing bubble, `bg.raised`, radius 20 / 16, padding 10 × 14 / 8 × 12, max width 80 % of the
column / 70 % (max 520). No tail, no border. Answer body type, `ink.primary`. Attachments above the text: 64 pt
thumbnails, radius 10 / 8, 8 apart.

| State | Look |
|---|---|
| Sent | Default |
| Sending (until the daemon returns the run id; normally < 150 ms) | Default; nothing shown |
| Gönderilecek (in the outbox) | Default bubble; under it, trailing: `clock` 11 / 10 + `Gönderilecek` caption `ink.secondary`. Context menu / swipe: `Sil`. On delivery the caption fades (0.20 s) |
| Gönderilemedi (non-retryable 4xx) | `exclamationmark.triangle.fill` `signal.error` + `Gönderilemedi` caption; tap: menu `Tekrar gönder`, `Sil`, `Ayrıntılar` |
| Editing (Mac, ↑ in an empty composer) | Bubble gets a `hairline.strong` border |

Past 12 lines a user message folds, with `Devamını göster` (caption Medium, `ink.primary`) under the text and
`Daralt` once open (decision 8). Long-press (right-click on the Mac) on a user message: `Kopyala`, `Düzenle` (the
text goes into the composer, focused), `Yeniden dene` (the same prompt as a new run). On an answer: `Kopyala` (the
answer as Markdown) and, once the run ended, `Yeniden dene`.

**LEKAS turn.** No bubble, no avatar, no label, full column width, leading-aligned, `ink.primary`. Order: chips →
text → (chips → text)… → status line while running, finished line after.

The transcript is a `ScrollView` over a plain `VStack` of equatable turns, not a `LazyVStack`: on macOS 26 a
`LazyVStack` scrolled away from a turn that is still growing spins in layout at 100 % CPU and never recovers
(reproduced 6 times, main thread looping in `LazyLayoutViewCache` / `LazySubviewPlacements`; gone with `VStack`). The
chat holds the last 20 runs. The Release bench measures both.

Streaming text flows at a steady pace: each answer keeps a reveal buffer and releases characters at the measured
arrival rate, never more than 250 ms behind what arrived, and drains the rest within 150 ms after the run ends. No
fade per word; the screen updates at most every 50 ms. While the owner is at the bottom the transcript follows
without animation; once they scroll up it stays put.

- Headings: answer heading 1 / 2; 16 above, 8 below. Lists: `•` or numbers in `ink.secondary`, indent 20 / 16,
  4 between items.
- Links: `ink.primary` with a 1 px underline at 35 % `ink.primary`; underline 100 % on hover or press. Tap opens
  Safari / the default browser; long-press is the system preview. Never blue.
- Inline code: SF Mono at 0.9 × body, `bg.code`, radius 5 / 4, padding 1 × 4.
- Action row after a finished turn, trailing on the finished line's row: `doc.on.doc` (`Kopyala`),
  `arrow.clockwise` (`Yeniden dene`), `square.and.arrow.up` (`Paylaş`); glyphs 15 / 13 `ink.secondary`, hit 44 / 28,
  8 apart. iPhone: latest answer only (older answers: long-press menu, which also has `Metni seç`). Mac: latest
  answer always, older ones on hover (0.12 s).

## Status line and finished line

Running: `[face 20]  Tarayıcıda çalışıyor · finnair.com      0:14` as the last row of the turn, 12 below the last
content, leading-aligned with the text. Content layer, never glass.

| Part | iPhone | Mac |
|---|---|---|
| Height | 20 (`@ScaledMetric`, `.subheadline`) | 18 |
| Face | 20, gap 8 | 16, gap 6 |
| Text | status line role, `ink.secondary` + shimmer | same |
| Detail after ` · ` | `ink.secondary`, truncated tail | same |
| Elapsed time | caption, trailing, appears after 5 s | 11, trailing |

Shimmer: a band 30 % of the text width in `ink.primary` sweeps left to right over the `ink.secondary` text in 1.35 s,
then rests 1.45 s, as a `LinearGradient` mask. Its timeline ticks at 30 Hz during the sweep only and stops while the
line is off screen, with Reduce Motion, and in low-frequency mode.

| State | Text | Shimmer | Face pose |
|---|---|---|---|
| From send until the first status | `Düşünüyor` | on | working |
| A status from the daemon | its text, then ` · ` and its target when it names one (`Sayfayı okuyor · finnair.com`) | on | working |
| Writing the answer | none: the line hides while text streams | — | — |
| Usage limit | `Kullanım sınırı doldu · 14:05'te sürer` | off | waiting |
| Browser handed to the owner | `Tarayıcı sende` | off | waiting |

The face has three poses only: idle, working, waiting.

Text changes < 600 ms apart are coalesced. Accessibility: the line is one element, label = status + detail + elapsed;
the face is `accessibilityHidden(true)`.

**Finished line.** When the run ends, the status line turns (0.24 s) into one quiet line and stays:

| Outcome | Line (caption, `ink.secondary`) | Glyph 11 / 10 |
|---|---|---|
| Done | `Tamamlandı · 3 adım · 0:42` | `checkmark`, `ink.secondary` |
| Failed | `Başarısız · 2 adım · 0:18` (`Başarısız` in `signal.error`) | `exclamationmark.triangle.fill`, `signal.error` |
| Stopped | `Durduruldu · 4 adım · 1:05` | `stop.circle`, `ink.secondary` |

Duration `m:ss`, `h:mm:ss` from one hour. Tap → run detail (push / inspector). Hit height 44 / 28.

## Tool chips

One chip per tool call. Its label is a sentence the daemon sends with the event (present tense while running, past
when done), never a tool name: `Gmail'de faturalar aranıyor` → `Gmail'de 3 fatura bulundu`, `3 PDF okundu`,
`Numbers'a yazılıyor`.

| Part | iPhone | Mac |
|---|---|---|
| Shape | rect radius 10, height 30 (`@ScaledMetric`, `.footnote`) | radius 8, height 24 |
| Padding / gap symbol-label | 0 × 10 / 6 | 0 × 8 / 4 |
| Fill / border | `bg.raised`; hairline in dark only | same |
| Symbol | 13 | 12 |
| Label / detail | chip label role; detail `ink.secondary`, truncated middle (`finnair.com/…/HEL-IST`) | same |
| Width | hugs content, max column width; chips wrap | same |

Symbols: browser `globe`, search `magnifyingglass`, Mac app `macwindow`, terminal `terminal`, file `doc`, memory
`brain`, schedule `clock`, mail `envelope`, code `chevron.left.forwardslash.chevron.right`.

| State | Symbol | Label | Detail |
|---|---|---|---|
| Running | tool symbol, `ink.primary`, static (no symbol effect: the status line is the one moving thing) | present sentence, `ink.primary` | optional |
| Done | `checkmark`, `ink.secondary` (replace transition) | past sentence, `ink.secondary` | optional |
| Failed | `exclamationmark.triangle.fill`, `signal.error` | sentence of what failed, `ink.primary` | short reason (`zaman aşımı`) |
| Waiting | `hand.raised.fill`, `signal.waiting` | `ink.primary` | — |
| Pressed | + `ink.primary` 8 % / 10 % overlay (light / dark) | | |
| Hover (Mac) | + 4 % overlay; tooltip with the full URL or command after 0.6 s | | |

Collapse rule: more than 3 consecutive done chips become one chip `n adım` with `chevron.down` (trailing, 11 / 10)
as soon as the fourth one finishes; tap expands in place (0.18 s), `chevron.up` collapses. Running, failed and waiting
chips never collapse and break a group. Tap on a chip: run detail scrolled to that step (push / inspector).
AX sizes: one chip per line, full width, label wraps to 2 lines.

## Composer

| | iPhone | Mac |
|---|---|---|
| Material | Liquid Glass `.regular`, no tint, not interactive | Solid `bg.raised` + `hairline` |
| Shape | radius 25 (capsule at one line) | radius 18 |
| Position | floating; 12 from the screen sides, `max(21, keyboard + 8)` above the screen bottom: 21 with the keyboard down, 8 above it while up, and it rides on the keyboard's top edge as a swipe drags it down (never under it) | docked in the column (max 720), 16 above the window bottom |
| Height | 50 single line; grows to 6 lines, then scrolls inside | 44; grows to 10 lines |
| Leading | attach `plus` 20 pt `ink.primary`, circle hit 44, no fill | `plus` 15 pt, hit 28 |
| Field | `TextField(axis: .vertical)`, answer body type, text inset 12 | same |
| Trailing slot | circle 36, 7 from the trailing edge; while a run works it keeps room for two circles, so the field never narrows as text appears | circle 28, 8 from the trailing edge; same |
| Chat bottom inset | composer height + 29 | composer height + 24 |
| Focus | caret only | border becomes `hairline.strong` |

| State | Placeholder (`ink.secondary`) | Trailing slot |
|---|---|---|
| Idle, empty | `LEKAS'a yaz` | mic: plain `mic` glyph `ink.primary`, no fill (`Dikte et`) |
| Dictating | live transcript in the field | `waveform` in the solid accent circle, variable-colour effect (`Dikteyi bitir`) |
| Typing | — | send |
| Sending (button press) | field clears, keeps focus | send glyph scales to 0.9 for 0.12 s |
| Running, empty | `LEKAS'a yaz` | stop |
| Running, typed | — | stop and send side by side, 8 apart; send starts another run (steering through `POST /runs/{id}/messages` comes next) |
| Offline (`Bağlantı yok`, `Mac'e ulaşılamıyor`) | `LEKAS'a yaz` | send stays enabled: the message goes to the outbox as `Gönderilecek` |
| Device unpaired (401) | `Bağlantı kaldırıldı` | send disabled; field read-only |

**Send and stop buttons** (solid, inside the glass: never glass on glass).

| Button | Shape | Fill | Glyph |
|---|---|---|---|
| Send | circle 36 / 28 | `accent` | `arrow.up` 15 / 12 bold, `onAccent` |
| Send, disabled | same | `ink.disabled` | `arrow.up`, `onAccent` |
| Stop (alone) | same | `accent` | `stop.fill` 11 / 9, `onAccent` |
| Stop (next to send) | same | none, 1.5 pt `ink.secondary` stroke | `stop.fill` 11 / 9, `ink.primary` |
| Pressed | scale 0.92, 0.12 s | | |

Send ↔ stop swap: `.symbolEffect(.replace)` 0.18 s. Accessibility labels `Gönder`, `Durdur`, `Ekle`.
Keys: iPhone Return = newline (a hardware keyboard behaves like the Mac). Mac Return sends, ⇧Return newline, ⌘.
stops, Esc stops only when the field is empty, ↑ in an empty field edits the last message, ⌘L focuses the composer.
Drafts survive app restarts.

**Attachments.** `plus` opens a menu: `Fotoğraflar` (photos and videos), `Kamera` (iPhone), `Dosyalar`. It shows only
when `GET /health` says `attachments: true`. Added files sit above the field inside the composer: image thumbnails
64 / 56, radius `thumbnail`, other files as a `bg.code` tile with `film` or `doc` and the name; each has a remove
button (`xmark.circle.fill`). A file uploads (`POST /attachments`) the moment it is picked: its tile dims under a small
spinner until then, and a failed one shows `exclamationmark.triangle.fill` in `signal.error` and uploads again when
tapped. Photos go at most 2048 px on the long edge as JPEG (HEIC too); videos and files go as they are. Send stays off
until every file is up; the message then names them by id. A message into a running run carries no files.

**Dictation.** Turkish (`tr-TR`) through `SFSpeechRecognizer`, on the device whenever the recognizer can, fed by
`AVAudioEngine`. The microphone and speech permissions are asked on the first tap only. The transcript fills the
field live; tapping the glyph or sending ends it. A denied permission or a failure shows one alert with the place to
fix it (`Mikrofon izni yok`, `Konuşma tanıma izni yok`, `Türkçe dikte şu an kullanılamıyor`, `Dikte durdu`).

**Jump to the newest message.** Shown once the owner is more than one screen above the bottom, 10 above the
composer and laid out inside the bottom bar (an iPhone bar takes touches only within its own frame), centred: a glass circle 44 / 32 with `arrow.down` (`En yeni mesaja git`). While a run works it widens into
a capsule with the face (16 / 14) and the run's status in `ink.primary`, which changes only when the status does.
Tap: animated scroll to the bottom, and following resumes. Following stops only when the owner moves the view away
from the bottom (the content and the visible area keeping their heights); a growing answer, a re-flowing block or
the composer growing (more lines, attachments) never stops it, and the newest line stays above the composer.
iPhone: a scroll drags the keyboard down (`.interactively`) and a tap on the transcript dismisses it.

## Code block

| Part | iPhone | Mac |
|---|---|---|
| Container | `bg.code`, radius 14, hairline border, aligned to the 20 pt text column | radius 10, column width |
| Header | 32 high; language name caption SF Pro `ink.secondary` at 12 leading; copy trailing | 28 high, 11 pt |
| Header divider | hairline | hairline |
| Body | SF Mono 13 / 20 (Dynamic Type capped at `.xxxLarge`), padding 12, no wrap, horizontal scroll (≈ 43 characters visible on a 402 pt iPhone) | SF Mono 12 / 18, padding 12 |
| Overflow | 12 pt trailing fade from clear to `bg.code`, only while more content is to the right | same |
| Line numbers | never (run-detail diffs only) | same |

| State | Look |
|---|---|
| Streaming | Plain `code.text`, no copy button, no syntax colour |
| Closed | Syntax colour fades in (0.18 s); copy shown: `doc.on.doc` 13 / 12 `ink.secondary` |
| Copied | Glyph becomes `checkmark` for 1.5 s; VoiceOver announces `Kopyalandı` |
| Long (> 24 lines) | Shows 12 lines, bottom 24 pt fade into `bg.code`, text button `Tümünü göster` (`ink.primary`, caption Medium) |
| Expanded | All lines; `Daralt` at the bottom |

Syntax: keywords `code.text` weight 600; strings and numbers `code.string`; comments `code.comment`; everything else
`code.text`. No italics.

## Table

| Part | iPhone | Mac |
|---|---|---|
| Container | radius 14, `hairline.strong` outline, clipped, aligned to the text column | radius 10 |
| Header row | `bg.code`, table header role `ink.secondary` | same |
| Cell | table cell role `ink.primary`, padding 10 × 12, row min 40 | padding 6 × 10, row min 28 |
| Rules | horizontal hairlines between rows only; no vertical rules, no zebra | same |
| Numbers | trailing-aligned, `.monospacedDigit()`; unit or currency after the number in `ink.secondary` | same |
| Wider than the column | horizontal scroll inside the container, first column pinned | same |

Deltas always carry a direction glyph before the number: `arrowtriangle.up.fill` (▲) / `arrowtriangle.down.fill`
(▼) at 0.7 × cell size. Colour says favourable (`data.positive`) or unfavourable (`data.negative`) for the owner, so a
price drop is `▼ 18 €` in green; with no judgement the number and glyph are `ink.secondary`.

| State | Look |
|---|---|
| Streaming | Appears once header + separator exist; rows append; column widths only grow |
| Closed | Final; long-press / right-click `Kopyala (TSV)` |
| AX sizes | Each row becomes a block of `Başlık: değer` lines, hairline between rows |

## Run detail

| Part | Spec |
|---|---|
| Header | Face 28 / 22 in the run's last pose; title (iPhone `.title3` Semibold, Mac 18 / 23); status text static; caption line `Başladı 14:02 · 0:42` monospaced digits; second caption line model and cost (`claude-…  · 0,12 $`) |
| Steps | Vertical list; each step = glyph column 24 with a 1 px `hairline` vertical connector, title (chip sentence, row title role), detail `ink.secondary`, duration trailing monospaced digits; optional screenshot thumbnail radius 10 / 8, max height 160, tap = full screen |
| Failed step | Error block (see Errors) inside the step + `Tekrar dene` |
| Waiting step | `hand.raised.fill` `signal.waiting` + `Seni bekliyor`; the approval card is repeated here |
| Footer | `Tekrar çalıştır`, `Paylaş`, `Sil` (destructive, confirmation dialog `Bu çalışma silinsin mi?`) |
| Running | Steps append live; the status line sits under the last step; toolbar `Durdur` |

## Memory row

| Part | Spec |
|---|---|
| Title | The remembered fact, row title role, max 3 lines |
| Detail | caption `ink.secondary`: source and date, `Sohbetten · 4 Ara` |
| New (first 24 h) | 6 pt `ink.primary` dot leading, title Medium |
| Actions | iPhone swipe: `Düzenle`, `Unut` (destructive role); Mac context menu, plus a trailing `trash` glyph on hover |
| Editing | Inline `TextField`, `hairline.strong` border, radius 12 / 7; `Kaydet` / `Vazgeç` |
| List | `.searchable` (`Bellekte ara`); source filter as a toolbar menu, not segmented pills |

## Schedule row

| Part | Spec |
|---|---|
| Title | Row title role |
| Detail | rule in row detail `ink.secondary` (`Her gün 08:00`) + ` · ` + next run caption (`yarın 08:00`) |
| Trailing | system `Toggle`, tint `accent` |
| Off | Title `ink.secondary`; detail `Kapalı` |
| Running now | Leading static face 16 in its pose; detail = status text |
| Last run failed | 6 pt `signal.error` dot before the detail + `son: başarısız` |
| Actions | Swipe / context menu: `Şimdi çalıştır`, `Düzenle`, `Sil` |

## Settings rows

System `Form`, `.formStyle(.grouped)`. iPhone: pushed from the list or the `ellipsis` menu. Mac: Settings scene,
width 640, toolbar panes `Genel`, `Modeller`, `İzinler`, `Kanallar`, `Gelişmiş`.

| Variant | Spec |
|---|---|
| Navigation | Leading SF Symbol 17 / 13 `ink.secondary` in a 28 / 20 column (no coloured tile), title, trailing value `ink.secondary`, system chevron |
| Toggle | system `Toggle`, tint `accent` |
| Picker | `.pickerStyle(.menu)` |
| Text field | trailing-aligned value; secrets as `SecureField` |
| Destructive | `signal.error` text, alone in the last section, confirmation dialog |
| Info | `.footnote` section footer, `ink.secondary` |

## Icons

Every glyph LEKAS draws (toolbars, menus, popovers, context menus, swipe actions, chips, rows, buttons) is an SF
Symbol, so it matches the system on iPhone and Mac and scales with the text.

- SF Symbols only. A glyph SF Symbols lacks is drawn as SVG, exported as a custom SF Symbol template and added to
  the asset catalogue (`Image("name")` with symbol rendering). No emoji, no bitmaps (PNG/PDF glyphs), no
  third-party icon fonts or icon packages.
- Rendering `.monochrome` or `.hierarchical`, in ink colours (`ink.primary`, `ink.secondary`, `ink.disabled`,
  `onAccent`). Never `.multicolor` or `.palette` with hues. The only hued glyphs are the state glyphs in tokens.md
  (State redundancy): `hand.raised.fill` in `signal.waiting`, `exclamationmark.triangle.fill` in `signal.error`, the
  ▲/▼ data glyphs in `data.positive` / `data.negative`.
- Size and weight follow the adjacent text: set the font on the symbol (or inherit it) and use `.imageScale`
  (`.small`, `.medium`, `.large`) instead of fixed frames; the symbol weight matches the label's weight. Variants
  (`.fill`, `.circle`) through `.symbolVariant`, and the system's own variant choice in toolbars, tab-like lists and
  swipe actions is kept.
- Menus and popovers use `Label(title, systemImage:)`, so the system places and sizes the glyph; no coloured tiles
  behind glyphs (Settings rows included).
- The face is LEKAS's mark, not an icon: it is a drawn `Shape` and appears only where this file says.

## Empty states

`ContentUnavailableView` with the face (56, idle pose, blinking) instead of a symbol; title + one line
`ink.secondary` + at most one action.

| Screen | Title | Line | Action |
|---|---|---|---|
| Chat, first launch | `Ne yapalım?` (`.title3` Semibold) | — | Three suggestion rows: 44 high, full width, hairline separators, answer body text, trailing `arrow.up.left` `ink.secondary`; tap fills the composer. Rows, not chips or pills |
| Çalışmalar | `Henüz çalışma yok` | `Bir iş verdiğinde burada görünür.` | — |
| Bellek | `LEKAS henüz bir şey hatırlamıyor` | `Sohbet ettikçe burada birikir.` | — |
| Zamanlamalar | `Zamanlama yok` | `Tekrarlanan işler burada durur.` | `Ekle` (`.bordered`, radius 12 / 7) |
| Search, no result | system `ContentUnavailableView.search` | | |

Face at 40 % of the visible height on iPhone, centred in the column on Mac.

## Errors

**In a turn (the run failed).** Block, not a toast: `bg.raised`, hairline, radius 18 / 12, padding 16 / 14.

| Line | Spec |
|---|---|
| Label | `exclamationmark.triangle.fill` 13 / 11 + `Başarısız`, card label role, `signal.error` |
| Sentence | What failed and why in plain Turkish, answer body `ink.primary` (`Chrome yanıt vermedi.`) |
| Detail | `Ayrıntılar` disclosure: raw error, status and body in SF Mono caption `ink.secondary` (it is code) |
| Action | `Tekrar dene`, `.bordered`, height 44 / 28, radius 12 / 7, ink |

- Failed step inside a running run: the chip's failed state only; the run continues.
- Alerts only for destructive confirmations. Never a modal for a run error. No hue wash on any block.

## Connection states

From [connectivity.md](../connectivity.md). Shown in one **connection bar**: solid `bg.raised`, hairline, radius
12 / 7, min height 36 / 28 (`@ScaledMetric`), padding 8 × 12, glyph 15 / 12 + text caption-to-row-detail size. iPhone:
12 from the screen sides, 8 above the composer, never glass. Mac: column width, 8 above the docked composer. Appears
only after a state has lasted 3 s (no flicker), 0.20 s fade in and out, never shimmers.

| State | Trigger | Where | Glyph | Text |
|---|---|---|---|---|
| Bağlanıyor | retrying with backoff, < 60 s | nav subtitle / toolbar subtitle (also with no run), no bar | — | `Bağlanıyor` |
| Bağlantı yok | no usable network path | bar | `wifi.slash` `ink.secondary` | `Bağlantı yok` · `Gönderdiklerin bağlantı gelince gider` |
| Mac'e ulaşılamıyor | daemon unreachable > 60 s | bar | `exclamationmark.triangle.fill` `signal.error` | `Mac'e ulaşılamıyor` · `Son bağlantı 14:02 · Mac uyuyor ya da bu telefonda Tailscale kapalı olabilir` + `Tekrar dene` |
| Mac uyuyor | the daemon announced sleep before going quiet | bar | `moon.zzz` `ink.secondary` | `Mac uyuyor` · `Uyanınca devam eder` |
| Bağlantı kaldırıldı | 401 | bar | `exclamationmark.triangle.fill` `signal.error` | `Bu cihazın bağlantısı kaldırıldı` + `Yeniden eşleştir` |
| Sürüm uyuşmuyor | other major contract version | bar | `exclamationmark.triangle.fill` `signal.error` | `Bu sürüm Mac'teki LEKAS ile uyumlu değil` · `Uygulamayı güncelle` |
| Reconnected | stream back | bar fades out; queued messages leave the outbox in order | — | — |

Outbox messages show `Gönderilecek` (see Messages) and are never shown as sent until the daemon returns a run id.
Bar text: first part row detail `ink.primary`, after ` · ` `ink.secondary`, truncated tail (full text in the
accessibility label). Buttons in the bar: text buttons, `ink.primary` Medium, hit 44 / 28.

## Payment approval card

The only approval in LEKAS (payments). Inline where the run stopped, repeated in run detail, and sent as a
time-sensitive notification with the same two actions; whichever answers first wins, the other mirrors it.

| Part | Spec |
|---|---|
| Card | `bg.raised`, hairline, radius 18 / 12, padding 16 / 14, column width (max 520 on Mac). No hue fill, no coloured border |
| Label | `hand.raised.fill` + `Ödeme onayı`, card label role, `signal.waiting` (the only hue on the card) |
| Merchant | `.headline` / 15 Semibold, `ink.primary`, 8 below the label |
| Amount | approval amount role, `ink.primary`; currency after it in `ink.secondary` (`214,00 €`) |
| Account | `•••• 4821`, row detail `ink.secondary` |
| Why | one line, row detail `ink.primary` (`Finnair AY1771, 12 Ara, 1 yetişkin`) |
| Expiry | caption `ink.secondary` (`14:59'a kadar`) |
| Buttons | one row, 8 apart, equal width, height 44 / 28, radius 12 / 7: `Reddet` (`.bordered`, ink) leading, `Onayla` (`.borderedProminent`, tint `accent`) trailing; 16 / 14 above |

| State | Look |
|---|---|
| Pending | As above; status line `Seni bekliyor`, face waiting pose; haptic `.warning` on iPhone |
| Authenticating | `Onayla` asks Face ID / Touch ID (`LAContext`); the button shows a small `ProgressView` |
| Approved | Card collapses (0.24 s) to one line: `checkmark` + `Onaylandı · 214,00 €` caption `ink.secondary` |
| Rejected | One line: `xmark` + `Reddedildi` caption `ink.secondary` |
| Expired | One line: `clock` + `Süresi doldu` caption `ink.secondary` |
| Offline | Buttons disabled, caption `Bağlantı yok: onay gönderilemez`; an approval is never queued in the outbox |

## The face

LEKAS's face: a squircle tile in `ink.primary` with two vertical capsule eyes in `bg.canvas`. No mouth, no outline,
no gradient, no colour of its own. One SwiftUI `Shape` / `Canvas` (three paths), no images. Accessibility hidden.

Geometry on a 20-unit grid (scale linearly): tile 20 × 20, continuous corner radius 6; eyes 3.0 × 6.0, corner radius
1.5; eye centres x 6.0 and 14.0, y 9.0 (one unit above the middle). At 16 pt and smaller the eyes are 3.5 wide.
Bold Text: eyes 4.0 wide.

| Pose | Eye size (w × h) | Offset (dx, dy) | Motion (inside the 30 Hz timeline; none under Reduce Motion) |
|---|---|---|---|
| Idle, done, stopped | 3.0 × 6.0 | 0, 0 | blink to height 0.6 every 4-7 s (idle only) |
| Düşünüyor | 3.0 × 6.0 | −1, −1 | none |
| Tarayıcı | 3.0 × 6.0 | −1 → +1 | glance left to right and back every 2.4 s |
| Mac | 3.0 × 6.0 | 0, +1 | none |
| Kod | 3.0 × 4.0 | 0, +1 | none |
| Hatırlıyor | 3.0 × 6.0 | +1, −1.5 | none |
| Bağlanıyor | 3.0 × 3.0 | 0, +1 | none |
| Bekliyor | 3.5 × 6.5 | 0, 0 | none; plus a 5 pt `signal.waiting` dot centred on the tile's top-right corner (18, 2), with a 1.5 pt `bg.canvas` ring |
| Başarısız | 4.0 × 1.4 dashes, radius 0.7 | 0, +1 | none |

Pose changes animate 0.30 s (house curve). Sizes: status line 20 / 16, sidebar 14, schedule row 16, run header
28 / 22, empty state 56.

## App icon

Icon Composer, layered, iOS 26+ / macOS 26+.

| Layer / variant | Spec |
|---|---|
| Background | Flat Graphite-900 `#1F1E1C`, no gradient, matte |
| Foreground | The face's two eyes in Paper-50 `#F3F1EC` (14.76:1); the icon shape is the face's tile, so the icon is the face |
| Geometry (1024 canvas) | Eyes 112 × 225 (22 % of the height), corner radius 56, centres x 362 and 662, y 474 |
| Glass | On the foreground layer only (specular edge on the eyes) |
| Dark | Same as default |
| Light | Background Paper-50 `#F3F1EC`, eyes Graphite-900 `#1F1E1C` |
| Tinted, Clear | System, from the layers |
| Small sizes (Mac 16, 32) | Eyes 131 wide (3.5 units) so they do not dissolve |

