# Widget accessibility and page impact (2026-12-12)

Measured on the demo page (`/`) served locally, in desktop Chrome on a MacBook. These are lab numbers
from one machine, not field data from real customers' phones.

## Accessibility

Automated scan with axe-core 4.14.1, rules for WCAG 2.0/2.1 A and AA, WCAG 2.2 AA and best practice,
run with the chat open and showing a comparison table, an EMI calculator card, clarifying options and a
Hindi conversation (so every part of the widget was on screen).

| | Before | After |
|---|---|---|
| Violations | 6 (2 in the widget, 4 in the demo host page) | 0 |
| Rules passed | | 47 |

Fixed in the widget:

- **Colour contrast (WCAG 1.4.3).** White text on the default orange was 3.3:1; the default accent is now
  `#C2410C` (5.2:1). Brand and accent colours set by the bank are checked when the widget loads; a colour
  too light for white text is ignored, with a console warning, instead of making the text unreadable.
- **Nested controls (4.1.2).** The "Use 8.5% from the website" button contained the source link; they are
  now side by side.
- **Title bar announced as a page banner.** The chat's title bar is no longer a `<header>` landmark.

Found by review, not by axe:

- **Citation badges did nothing.** `[1]` links point to source cards inside the widget's shadow DOM, which
  `#id` links cannot reach. Clicking or pressing Enter on a badge now moves focus to its source card.
- **Language of each message (3.1.2).** Answers are tagged `en-IN`, `hi` or `hi-Latn` (Hinglish), and
  questions typed in Devanagari `hi`, so screen readers use the right voice.
- Icon buttons (👍 👎 🔊 ⧉) keep their text labels; the emoji are hidden from screen readers and every
  icon button has a tooltip.

Already in place: keyboard use throughout (Enter sends, Escape closes, focus returns to the launcher),
visible focus outline, a live region for new messages (silent while an answer is still streaming),
labels on every field, reduced-motion support, full-screen layout under 600 px.

Not yet done: testing with a real screen reader (NVDA, VoiceOver, TalkBack) and by users with
disabilities. Automated tools find only part of real accessibility problems.

## Page impact

| | Value |
|---|---|
| Script size | 42.5 KB source → 32.4 KB minified → **10.8 KB gzipped** (what is downloaded) |
| Run time (parse + run, cached) | 0.3 ms median of 12 |
| Run time (first load from localhost) | 1.8 ms median of 12 |
| Building one widget on the page | 1.3 ms median of 12 |
| Long tasks (> 50 ms) | 0 |
| Requests at page load | 2: the script and `/v1/config` (suggestions load only when the chat is opened) |
| Blocks page rendering | No: the install tag uses `defer` |
| Layout shift, floating chat | 0 (it is fixed-position) |
| Layout shift, search bar | 0.06 if the page reserves no space for it; **0** with one line of host-page CSS: `saathi-chat[mode="search-bar"] { display: block; min-height: 50px; }` |

At a slow 3G speed (about 50 KB/s) the 10.8 KB download takes about 0.2 s, in the background.

How it is served: `npm run build` in `widget/` writes `widget.min.js` with a hash of the source in its
first line. The server sends it gzipped with an ETag (repeat visits get a `304`), and only while the hash
matches `widget.js`; otherwise it sends the readable source and logs a warning. A test fails if the
source was changed without rebuilding.
