# LEKAS design tokens

The single source of truth for colour, type, space, shape, glass and motion in the SwiftUI app (Mac and iPhone).
Components and their states are in [components.md](components.md). Machine-readable values for code generation are
in [tokens.json](tokens.json); a change to a value changes both files in the same PR.

## Principles

1. Content is solid, controls float: Liquid Glass is the navigation frame, never the picture.
2. Ink, not hue: the accent is the text colour, and so are selection, focus and unread; hue only means waiting,
   error, or a data direction (plus strings in code).
3. Result first: answers are plain text on the canvas; no bubble, avatar, label or timestamp per LEKAS message.
4. One moving thing: while LEKAS works only the status line (face + shimmer) moves, at most 30 Hz.
5. Every state is glyph + word + colour, so no state depends on colour alone.
6. Stock SwiftUI first (split view, toolbar, Form, menus, sheets); style only what the system does not provide.

Hard rules: warm paper and graphite neutrals only (the owner's Paper and Graphite scales, below; never a cool grey,
never a stray hue), no italic accent words, no numbered section labels, no monospace outside
code, no gradients (purple-blue or any), no emoji, no tinted glass, no glass on glass, no shadows on content. Every
button LEKAS draws is a circle or a rounded rectangle (radius 12 iPhone / 7 Mac). The iPhone composer is a capsule
because it is a text field (the system shape for floating inputs), not a button.

## Colour

sRGB hex. Asset-catalogue colour sets with four appearances (Any, Dark, Any + High Contrast, Dark + High Contrast).
Swift access through one generated `enum Tokens`; no hex in views. Alpha tokens are `#RRGGBBAA`; the hex in
brackets is the token composited on `bg.canvas` of the same appearance. IC = Increase Contrast.

### Scales

Every neutral comes from the owner's two warm scales, or from a mix of two adjacent steps of one scale (written
`P100→200 30 %`: 30 % of the way from Paper-100 to Paper-200, per sRGB channel). No other grey exists in the app.

| Step | 50 | 100 | 200 | 300 | 400 | 500 | 600 | 700 | 800 | 900 |
|---|---|---|---|---|---|---|---|---|---|---|
| Paper (canvas) | `#F3F1EC` | `#EDEBE6` | `#D9D7D2` | `#BFBDB9` | `#A3A19D` | `#888681` | `#6D6C67` | `#54524E` | `#3C3A36` | `#252420` |
| Graphite (ink) | `#F8F7F4` | `#ECEBE8` | `#D9D7D4` | `#BFBDBB` | `#A3A19F` | `#878683` | `#6D6C69` | `#535250` | `#3B3A38` | `#1F1E1C` |

Two extremes exist for Increase Contrast only: Graphite-950 `#141311` (Graphite-900 at half its linear light, so
the same warm chromaticity) and Paper-25 `#FAF9F7` (P50→white 60 %).

### Tokens

| Token | Light | Dark | IC light | IC dark | Use |
|---|---|---|---|---|---|
| `bg.canvas` | `#F3F1EC` | `#1F1E1C` | `#F8F7F4` | `#141311` | Chat canvas, Mac detail column, sheet content |
| `bg.raised` | `#E7E5E0` | `#292826` | `#E7E5E0` | `#2D2C2A` | User bubble, tool chip, cards, connection bar, Mac composer, hover |
| `bg.elevated` | `#F8F7F4` | `#302F2D` | `#F8F7F4` | `#302F2D` | Inset-grouped cells, inspector, popover content |
| `bg.grouped` | `#EDEBE6` | `#1F1E1C` | `#E7E5E0` | `#141311` | Form / list background behind grouped cells |
| `bg.code` | `#EDEBE6` | `#232220` | `#EDEBE6` | `#1F1E1C` | Code blocks, inline code, table header row |
| `ink.primary` | `#1F1E1C` | `#F3F1EC` | `#141311` | `#FAF9F7` | Body, titles, answers, every text on glass, unread dot |
| `ink.secondary` | `#605F5C` | `#A3A19F` | `#3B3A38` | `#D9D7D4` | Status line rest colour, meta, row detail, table header, done chips, placeholders |
| `ink.disabled` | `#A3A19F` | `#535250` | `#878683` | `#6D6C69` | Disabled glyphs and fills only. Never text |
| `hairline` | `#1F1E1C1A` [`#DDDBD7`] | `#F3F1EC1A` [`#353431`] | `#1F1E1C33` [`#CDCCC9`] | `#F3F1EC33` [`#413F3D`] | Dividers; chip (dark), card, code, bar borders |
| `hairline.strong` | `#1F1E1C29` [`#D1CFCB`] | `#F3F1EC29` [`#41403D`] | `#1F1E1C4D` [`#B6B5B3`] | `#F3F1EC4D` [`#575653`] | Table outline, focused Mac composer, editing field |
| `accent` | `#1F1E1C` | `#F3F1EC` | `#141311` | `#FAF9F7` | Send/stop fill, toggles, `.borderedProminent`, links, focus ring, text selection (`AccentColor` asset) |
| `onAccent` | `#F3F1EC` | `#1F1E1C` | `#F8F7F4` | `#141311` | Glyph or text on `accent` |
| `signal.selectionFill` | `#1F1E1C1A` [`#DDDBD7`] | `#F3F1EC1A` [`#353431`] | `#1F1E1C29` [`#D5D4D1`] | `#F3F1EC33` [`#413F3D`] | Selected sidebar / list row; text on it stays ink |
| `signal.waiting` | `#A05200` | `#FFB547` | `#7F4000` | `#FFCB7A` | Waiting for the owner: label, glyph, face dot |
| `signal.error` | `#C12264` | `#FF6188` | `#A8164F` | `#FF8AA6` | Failed: chip glyph, error label, failed-run dot |
| `data.positive` | `#1C7639` | `#5AD486` | `#145C2C` | `#86E3A6` | Favourable number in a table, always with ▲/▼ |
| `data.negative` | `#C12264` | `#FF6188` | `#A8164F` | `#FF8AA6` | Unfavourable number, always with ▲/▼ (= `signal.error`) |
| `code.text` | `#1F1E1C` | `#EDEBE6` | `#141311` | `#FAF9F7` | Code; keywords use it at weight 600 |
| `code.string` | `#1C7639` | `#8FD19E` | `#145C2C` | `#B0E3BB` | Strings and numbers in code |
| `code.comment` | `#605F5C` | `#A3A19F` | `#3B3A38` | `#D9D7D4` | Comments in code |

Where each neutral comes from (light / dark / IC light / IC dark):

| Token | Source |
|---|---|
| `bg.canvas` | P50 / G900 / G50 / G950 |
| `bg.raised` | P100→200 30 % / G900→800 35 % / P100→200 30 % / G900→800 50 % |
| `bg.elevated` | G50 / G900→800 60 % / G50 / G900→800 60 % |
| `bg.grouped` | P100 / G900 / P100→200 30 % / G950 |
| `bg.code` | P100 / G900→800 15 % / P100 / G900 |
| `ink.primary`, `accent`, `code.text` | G900 / P50 (code.text P100) / G950 / P25 |
| `ink.secondary`, `code.comment` | G600→700 50 % / G400 / G800 / G200 |
| `ink.disabled` | G400 / G700 / G500 / G600 |
| `onAccent` | = `bg.canvas` |
| `hairline`, `hairline.strong`, `signal.selectionFill` | `ink.primary` (light G900, dark P50) at 10 % / 16 % / 10 %; IC 20 % / 30 % / 16 % light, 20 % / 30 % / 20 % dark |

- Light is warm paper with graphite ink, dark is graphite with paper ink; the two scales are the only neutrals.
  Inset-grouped screens follow iOS: `bg.elevated` cells (Graphite-50) on a `bg.grouped` (Paper-100) background,
  1.11:1 apart.
- Three ink levels: `primary`, `secondary`, `disabled` (non-text). The old tertiary level is gone: a third text level is
  made with size and weight (caption vs subheadline), never with a lighter grey. Primary/secondary step: 2.61 light,
  2.28 dark.
- Neutrals are warm: R ≥ G ≥ B, never a cool grey. There is no success UI colour: a finished step is a grey
  `checkmark`.
- Four hues and no more: waiting amber, error raspberry (also `data.negative`), `data.positive` green and
  `code.string` green. No blue anywhere: selection, focus and unread are ink.
- `AccentColor` = `accent` (ink): the system draws the focus ring, text selection and caret, and Mac list selection
  from it. Our prominent controls also set `.tint(Tokens.accent)` explicitly.
- No fill tokens for waiting or error: cards and blocks stay `bg.raised`; hue sits only on the label, glyph and dot.

### Contrast (WCAG 2.x, computed by script from the table above; alpha composited on the stated surface)

Text tokens on the surfaces they sit on. `selRow` = `signal.selectionFill` over `bg.canvas`. Bold = below 4.5, used
only as non-text there (dots and glyphs, ≥ 3:1).

| Text | canvas L / D | raised L / D | code L / D | elevated L / D | selRow L / D |
|---|---|---|---|---|---|
| `ink.primary` | 14.76 / 14.76 | 13.23 / 13.05 | 13.98 / 14.08 | 15.55 / 11.85 | 12.05 / 11.03 |
| `ink.secondary` | 5.66 / 6.47 | 5.07 / 5.72 | 5.36 / 6.17 | 5.96 / 5.19 | 4.62 / 4.83 |
| `signal.waiting` | 5.03 / 9.48 | 4.51 / 8.38 | 4.76 / 9.05 | 5.30 / 7.61 | **4.10** / 7.09 |
| `signal.error` | 5.06 / 5.80 | 4.53 / 5.13 | 4.79 / 5.54 | 5.33 / 4.66 | **4.13** / **4.34** |
| `data.positive` | 5.03 / 8.88 | 4.51 / 7.85 | 4.76 / 8.47 | 5.30 / 7.13 | **4.11** / 6.64 |
| `code.string` | 5.03 / 9.35 | 4.51 / 8.26 | 4.76 / 8.92 | — | — |

Increase Contrast, same pairs (light / dark): `ink.primary` on canvas 17.33 / 17.65, on raised 14.75 / 13.26, on
elevated 17.33 / 12.71; `ink.secondary` on canvas 10.61 / 12.93, on raised 9.03 / 9.71, on elevated 10.61 / 9.31, on
selRow 7.67 / 7.30; `signal.error` on raised 5.77 / 6.27; `signal.waiting` on raised 6.33 / 9.35; `data.positive` on
raised 6.42 / 9.00.

Other measured pairs: `onAccent` on `accent` 14.76 / 14.76 (IC 17.33 / 17.65). `ink.disabled` on canvas 2.28 / 2.13
(never text; `onAccent` on the disabled send fill is the same 2.28 / 2.13). `bg.raised` on canvas 1.12 / 1.13, so
dark chips need their hairline. `bg.code` on canvas 1.06 / 1.05. `bg.elevated` on `bg.grouped` 1.11 / 1.25. selRow on
canvas 1.23 / 1.34. Hairline on canvas 1.22 / 1.34 (decorative); `hairline.strong` 1.38 / 1.61.

Rules from the numbers:
- Every text pair used is ≥ 4.5:1. The light hues sit at 4.51-4.53 on `bg.raised` (waiting, data, error): that is
  why they are a shade darker than their first values (`#A35400`, `#1E7B3C`, `#CC256A`, same hue, scaled in linear
  light by 0.96 / 0.92 / 0.885, the least that passes). A snapshot test recomputes contrast from the asset catalogue
  for all four appearances and fails below 4.5.
- On a selected row (`selRow`) text is ink only (`ink.secondary` 4.62 / 4.83 is the floor, which is why the fill is
  10 %); state shows as a 6 pt dot or glyph (non-text, ≥ 3:1: min 4.10).
- Colour-blind check (CIE76 ΔE after Machado-2009, normal / deuteranopia / protanopia / tritanopia): waiting vs error
  light 61 / 42 / 58 / 25, dark 72 / 49 / 70 / 39. Unread (ink) vs error dot light 72 / 37 / 27 / 82, vs waiting
  67 / 62 / 53 / 59. `data.positive` vs `data.negative` light 107 / **14** / 45 / 105, dark 117 / **10** / 45 / 116:
  the ▲/▼ glyph is what carries data direction, which is why it is mandatory.

### State redundancy (mandatory everywhere)

| State | Glyph (SF Symbol) | Word | Colour |
|---|---|---|---|
| Running | tool symbol, or face in the status line | present-tense sentence (`… aranıyor`) | `ink.primary` |
| Done | `checkmark` | past-tense sentence, `Tamamlandı` | `ink.secondary` |
| Waiting for the owner | `hand.raised.fill` | `Seni bekliyor`, `Ödeme onayı` | `signal.waiting` |
| Failed | `exclamationmark.triangle.fill` | `Başarısız`, reason | `signal.error` |
| Stopped by the owner | `stop.circle` | `Durduruldu` | `ink.secondary` |
| Unread | 6 pt dot | title in Medium weight | `ink.primary` |
| Queued offline | `clock` | `Gönderilecek` | `ink.secondary` |
| Data direction | `arrowtriangle.up.fill` / `arrowtriangle.down.fill` | sign on the number | `data.positive` / `data.negative`; `ink.secondary` when LEKAS makes no judgement |

## Type

SF Pro through text styles; SF Mono (`design: .monospaced`) only inside code. One family: no SF Pro Rounded. Never
set tracking in SwiftUI (the system applies SF optical tracking). Numbers that change or align use
`.monospacedDigit()`.

### iPhone (Dynamic Type default "Large")

| Role | SwiftUI | Size / line | Weight |
|---|---|---|---|
| Large title (Çalışmalar, Bellek, Zamanlamalar, Ayarlar) | `.largeTitle` | 34 / 41 | Bold |
| Nav title / subtitle | system inline / custom principal item | 17 / 22, 13 / 16 | Semibold / Regular |
| Answer heading 1 | `.title3.weight(.semibold)` | 20 / 25 | Semibold |
| Answer heading 2 | `.headline` | 17 / 22 | Semibold |
| Answer body, user message | `.body` + `.lineSpacing(3)` | 17 / 25 | Regular |
| Status line | `.subheadline.weight(.medium)` | 15 / 20 | Medium |
| Row title | `.body` | 17 / 22 | Regular (Medium when unread) |
| Row detail | `.subheadline` | 15 / 20 | Regular |
| Table cell | `.subheadline` + `.monospacedDigit()` | 15 / 20 | Regular |
| Table header, card label | `.footnote.weight(.semibold)` | 13 / 18 | Semibold |
| Tool chip label | `.footnote.weight(.medium)` | 13 / 18 | Medium |
| Meta, finished line, timestamps, elapsed time | `.caption` + `.monospacedDigit()` | 12 / 16 | Regular |
| Code | `.system(.footnote, design: .monospaced)` | 13 / 20 | Regular (keywords 600) |
| Approval amount | `.title.weight(.semibold).monospacedDigit()` | 28 / 34 | Semibold |

### Mac (no Dynamic Type; app setting `Metin boyutu`: Küçük / Orta / Büyük, default Orta)

Window title, toolbar subtitle, sidebar section headers and sidebar rows are system-drawn (13, 11, 11 Semibold, 13)
and do not follow the setting. Values are size / line height in pt.

| Role | Weight | Küçük | Orta | Büyük |
|---|---|---|---|---|
| Answer heading 1 | Semibold | 17 / 22 | 18 / 23 | 20 / 26 |
| Answer heading 2 | Semibold | 14 / 19 | 15 / 20 | 17 / 22 |
| Answer body, user message | Regular | 13 / 19 | 14 / 21 | 16 / 24 |
| Status line | Medium | 12 / 17 | 13 / 18 | 14 / 19 |
| List row title / detail | Regular | 12 / 16, 10 / 13 | 13 / 16, 11 / 14 | 14 / 18, 12 / 16 |
| Table cell | Regular | 12 / 17 | 13 / 18 | 14 / 19 |
| Table header, card label | Semibold | 10 / 13 | 11 / 14 | 12 / 16 |
| Tool chip label | Medium | 11 / 14 | 12 / 15 | 13 / 17 |
| Meta, finished line | Regular | 10 / 13 | 11 / 14 | 12 / 16 |
| Code (SF Mono) | Regular | 11 / 16 | 12 / 18 | 13 / 20 |
| Approval amount | Semibold | 20 / 26 | 22 / 28 | 26 / 32 |

Mac answer column: max 720 pt wide (about 85 characters at 14 pt), centred in the detail column.

### Dynamic Type rules (iPhone)

- Every font is a text style or `Font.system(_:design:)` of a text style; every fixed dimension that holds text (chip
  height, composer min height, row min height, status-line face, connection bar) is `@ScaledMetric(relativeTo:)`
  against the same style.
- xSmall to xxxLarge: layout unchanged, everything scales.
- AX1 to AX5: tool chips go full width, one per line, label wraps to 2 lines; tables leave the grid and render each
  row as `label: value` pairs; the status line may wrap to 2 lines; the composer grows to 6 lines; approval buttons
  stack vertically.
- Code is capped: `.dynamicTypeSize(...DynamicTypeSize.xxxLarge)` on the code block (max 18 pt); it never wraps, it
  scrolls horizontally.
- Bold Text: honoured by text styles; the face's eyes grow 1 unit wider (see components.md, Face).

## Spacing

4 pt base. Allowed steps: 2, 4, 8, 12, 16, 20, 24, 32, 48. Exceptions are named in the table.

| Measure | iPhone | Mac |
|---|---|---|
| Screen / column edge to text (code blocks, tables and cards align to it too) | 20 | 24 |
| Between turns | 24 | 24 |
| Between paragraphs | 12 | 10 (exception: the 14 / 21 rhythm) |
| Chip row ↔ text, text ↔ status line | 12 | 12 |
| Between chips (h / v) | 8 / 8 | 6 / 6 (exception) |
| Turn text ↔ finished line / action row | 8 | 8 |
| User bubble padding (v × h) | 10 × 14 (exception: optical) | 8 × 12 |
| Card padding (approval, error) | 16 | 14 (exception) |
| Composer: inner padding / text inset | 8 / 12 | 8 / 12 |
| Composer: side inset / bottom | 12 / 21 above screen bottom (iOS 26 floating-bar line), 8 above the keyboard | column width / 16 |
| List row min height | 52 (two-line 64) | 28 sidebar, 44 lists |
| Hit target min | 44 | 28 buttons, 24 inline glyphs |

## Corner radii

Continuous corners everywhere: `.rect(cornerRadius:style: .continuous)`. Nested shape inset `p` inside radius `R`:
`max(R - p, 6)`; inside the iPhone composer use `ConcentricRectangle` / `.containerConcentric`.

| Component | iPhone | Mac | Material |
|---|---|---|---|
| Composer | 25 (capsule at the 50 pt single line; stays 25 when it grows) | 18 | iPhone glass / Mac solid |
| Send, stop, attach, jump-to-latest | circle 36 (jump 44) | circle 28 (jump 32) | solid ink / plain glyph / jump glass |
| Text buttons (Onayla, Reddet, Tekrar dene) | 12 | 7 | solid |
| User bubble | 20 | 16 | solid |
| Tool chip | 10 | 8 | solid, never a capsule |
| Code block, table container | 14 | 10 | solid |
| Inline cards (approval, error, run summary) | 18 | 12 | solid |
| Connection bar | 12 | 7 | solid |
| Screenshot thumbnail | 10 | 8 | solid |
| Inline code | 5 | 4 | solid |
| Sidebar row selection | system | system (≈ 6) | system |
| Toolbar items, sidebar, inset-grouped sections, sheets | system | system | never overridden |

## Hairlines

One physical pixel: `1 / displayScale` (0.33 pt on 3x iPhone, 0.5 pt on 2x Mac), token `hairline`. Used for: dark-mode
chip border (raised/canvas is 1.13:1), code block and card borders, table row rules (horizontal only, no vertical
rules, no zebra), connection bar, Mac composer, separators. Never doubled: a bordered element never sits on a
separator. `hairline.strong` only for the table outline, the focused Mac composer and an editing field.

## Elevation

| Level | Material | What | Why |
|---|---|---|---|
| 0 Content | solid `bg.*` | Messages, chips, code, tables, cards, rows, status line, face, connection bar, Mac composer (docked) | Text you read never sits on something that refracts |
| 1 Navigation | Liquid Glass `.regular` | The list under Liquid Glass below | HIG: glass is the control layer floating over content |
| 2 Transient | system | Menus, popovers, sheets, alerts, notifications | The system owns their glass and shadow; we add nothing |

No shadows on content. A raised element is told apart by fill or hairline, never by a shadow.

## Liquid Glass

| Surface | Platform | Implementation |
|---|---|---|
| Toolbar items (one per side: `sidebar.leading`, `ellipsis`) | iPhone | System toolbar; glass is automatic, no `glassEffect` added |
| Toolbar groups (inspector, `ellipsis`) | Mac | System toolbar, `ToolbarItemGroup` |
| Sidebar | Mac | System `NavigationSplitView` sidebar |
| Composer | iPhone | `.glassEffect(.regular, in: .rect(cornerRadius: 25, style: .continuous))` |
| Jump-to-latest | both | `.buttonStyle(.glass)` + `.buttonBorderShape(.circle)`; on iPhone in one `GlassEffectContainer(spacing: 12)` with the composer, morphing out of it via `glassEffectID` |
| Sheets at partial detents | iPhone | System; content inside is solid |

That is the whole list. At most 4 custom-or-system glass shapes on the iPhone chat (2 toolbar items, composer, jump
button only while scrolled up); on Mac sidebar, one toolbar group, jump button.

- Never glass: messages, chips, status line, face, code, tables, cards, rows, settings cells, run detail, empty
  states, connection bar, the Mac composer, the send/stop button.
- Never glass on glass: the send/stop button inside the glass composer is a solid `accent` circle; no glass button
  sits in a glass toolbar group we draw; no `.glassEffect` inside a system glass bar or sheet.
- Variant `.regular` only (`.clear` is for media backgrounds; LEKAS has none). Tint: none, anywhere.
  `.interactive()` only on the jump button (via `.glass`); the composer is a text container, not a button.
- Legibility: only `ink.primary` text and glyphs (and `onAccent` inside a solid accent circle) on glass. Worst case
  modelled as a 72 % veil of untinted system glass (white light / `#1C1C1E` dark) over the worst content:
  `ink.primary` 8.40 light, 5.92 dark; `ink.secondary` 3.22 / 2.59, so secondary is banned on glass. One exception:
  the composer placeholder (`ink.secondary`), because the bottom scroll-edge effect fades content to the canvas
  behind it (5.66 light, 6.47 dark over canvas).
- Paper through glass: the glass stays untinted system glass; the warmth comes only from what it samples. A bar
  over the bare canvas reads as a lighter, near-neutral paper (light `#FCFBFA`, the veil over Paper-50) or a deep
  graphite (dark `#1D1D1D`), with `ink.primary` at 16.12 / 14.93; content scrolling under it shows through as usual.
  Never tint glass to make it look warmer.
- Scroll edges: iPhone `.scrollEdgeEffectStyle(.soft, for: .top)` and `.soft` for `.bottom`; Mac `.hard` top,
  `.soft` bottom.
- Mac: the chat column never runs under the sidebar; no `backgroundExtensionEffect()` behind the chat, so the sidebar
  glass samples only the window background.
- Reduce Transparency (`accessibilityReduceTransparency`) and the iOS 27 glass slider: system bars and sheets go
  opaque on their own. Our two glass shapes (iPhone composer, jump button) become solid `bg.raised` + `hairline`,
  the same as the Mac composer: light `#E7E5E0`, dark `#292826` (`ink.primary` 13.23 / 13.05, placeholder
  `ink.secondary` 5.07 / 5.72). Paper-100 / Graphite-800 was the first choice, but `ink.secondary` on Graphite-800
  is 4.41, below 4.5.
- Cost: no glass inside the `ScrollView`; no glass shape resizes per token (the composer changes height only on a
  line break the owner types); toolbar subtitle text changes only on status changes.

## Motion

House curve `Animation.timingCurve(0.22, 1, 0.36, 1, duration:)`. Glass morphs, sheets, pushes and sidebar use
system springs (glass morphing is tuned to them).

| Transition | Duration | Curve |
|---|---|---|
| Hover / press fill | 0.12 s | house |
| Chip appears (opacity + 4 pt rise) | 0.18 s | house |
| Chip state change (symbol) | 0.18 s | `.contentTransition(.symbolEffect(.replace))` |
| Chip group collapse / expand | 0.18 s | house |
| Status text change (crossfade, old −4 pt, new from +4 pt) | 0.20 s | house |
| Status line → finished line | 0.24 s | house |
| Face eyes move to a new pose | 0.30 s | house |
| Face blink (close + open), idle only, every 4-7 s random | 0.12 + 0.12 s | house |
| New user message (8 pt rise + fade) | 0.22 s | house |
| Closed code block / table gets syntax colour or final layout | 0.18 s | opacity only |
| Send ↔ stop glyph | 0.18 s | `.symbolEffect(.replace)` |
| Composer height change | 0.20 s | house |
| Jump button in / out | system morph (iPhone), 0.18 s fade (Mac) | `glassEffectID` + `.smooth` |
| Connection bar in / out | 0.20 s | opacity only |
| Shimmer sweep | 1.6 s per pass | linear, repeating |
| Three-dot loader | 1.2 s cycle, dots offset 0.2 s | ease in-out, opacity 0.3 → 1 |
| Streamed text | none | — |

Frame rate and pause rules:
- Shimmer, face poses with motion and the three-dot loader all draw in one
  `TimelineView(.animation(minimumInterval: 1/30, paused: isPaused))` per visible status line: never above 30 Hz.
- `isPaused` is true when: the view is off screen (`onScrollVisibilityChange`), `scenePhase != .active`, the Mac
  window is not key, the run is idle, waiting or finished, Reduce Motion is on, or Low Power Mode is on.
- Idle blink is a `Task` sleeping 4-7 s, then one animated change: no timeline runs while idle.
- Elapsed time: `TimelineView(.periodic(from:by: 1))` scoped to that one `Text`.
- Status-text changes that arrive less than 600 ms after the last shown change are coalesced; the newest wins.

Reduce Motion: shimmer off (static `ink.secondary`), loader = three static dots at 60 %, face eyes jump to the pose
with a 0.15 s crossfade (no glance, no blink), all rises and slides become opacity-only, glass morph becomes the
`.materialize` transition.

## Streaming

- Tokens arrive on a background actor and are committed to the view model every 50 ms (20 Hz), batched. One commit
  = one state change; main-thread work per commit < 4 ms.
- No animation on streamed text at launch: no fade, no typewriter, no caret, no per-word views. A fade may be added
  later only after an Instruments run on the owner's iPhone shows zero hitches with it, and then only on the run
  appended by the latest commit, non-overlapping (a new commit settles the previous fade).
- The answer is a list of blocks (paragraph, heading, list, code, table). A closed block is an immutable `Equatable`
  value rendered once; only the open tail block re-lays out. Markdown is parsed once per block, when it closes; the
  open tail is a plain `AttributedString` with inline bold and code only.
- Code while open: plain `code.text` in its final container (no reflow later); syntax colour applies when the fence
  closes (0.18 s opacity). Highlighting runs once, off the main thread.
- Table while open: the container appears once the header and separator rows exist; rows append as they complete;
  column widths only grow, never shrink.
- The transcript is a `ScrollView` + `LazyVStack` of turns keyed by stable ids (not `List`). No `GeometryReader` in
  turn rows, no `.drawingGroup()` or `.compositingGroup()` on text, no blur or material inside cells. Images decode
  and downsample off the main thread.
- Follow mode: `defaultScrollAnchor(.bottom)` + `scrollPosition` while the owner is within 80 pt of the bottom.
  Scrolling further up stops following and shows the jump button; tapping it scrolls down (system 0.3 s) and
  resumes.
- iPhone text selection: long-press a turn → `Metni seç` opens a sheet with selectable text; no
  `textSelection(.enabled)` on the streaming list. Mac: `textSelection(.enabled)` on closed blocks only.
- Acceptance, Instruments (SwiftUI + Hitches) on the owner's iPhone (iOS 27.2) and Mac (macOS 26.6), streaming a
  2,000-token answer with a code block and a table while flicking the list: hitch-time ratio < 5 ms/s, zero hitches
  > 33 ms, 120 Hz scroll on iPhone. A PR that touches the transcript, streaming or motion states its measured numbers.
