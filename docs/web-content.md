# Web content and layout audits

A hybrid app draws much of its screen in a web view: a WKWebView on iOS, a WebView on Android. Accessibility often
reads such a screen as one empty element, and pixels read its words but not its markup, so an agent cannot tell why a
paragraph stops after two lines or a button does not answer. Two tools read the page itself:

- [`sim_web`](reference/tools.md#sim_web) reads a page through its engine's inspector -- the DOM, computed style, the
  lines of a paragraph and its last glyph, scroll and client sizes, the console -- and, when a person turns it on, runs
  JavaScript of the agent's own.
- [`sim_audit`](reference/tools.md#sim_audit) measures what is on the screen now for the glitches an agent otherwise
  looks for by eye: small or overlapping controls, controls off the screen or under a bar, unlabeled controls, cut
  text, and, in a page, text clamped with content hidden and content wider than the viewport.

## Where it works

| Device | Web content |
|---|---|
| iOS simulator | Yes: the simulator's Web Inspector socket (`simctl getenv <udid> RWI_LISTEN_SOCKET`), the protocol Safari's Develop menu speaks |
| Android emulator or phone | Yes: each debuggable WebView's DevTools socket (`webview_devtools_remote_<pid>`, and Chrome's), through adb |
| Real iPhone or iPad | Not yet: its inspector is reached through usbmux or the device's RemoteXPC tunnel, which SimMirror does not speak. `sim_web` says so; use Safari's Develop menu |
| macOS app | Not yet: a Mac app's inspector is reached over XPC. `sim_web` says so; use Safari's Develop menu |

`sim_audit`'s native checks work on every device, from the element tree it reads for `sim_snapshot`.

A page must be inspectable. A WKWebView is when its app sets `webView.isInspectable = true` -- iOS 16.4 and later, in
a debug build -- and an Android WebView when its app calls `WebView.setWebContentsDebuggingEnabled(true)`. Without
either, `sim_web` answers that no page can be inspected and names the setting; it never changes the app.

## Pages

`sim_web` `pages` lists every page that can be read: its id, app, process, title and address, and which is the app in
front's. Every other action reads the app in front's page unless `page` names another -- by its id, its app's name or
bundle id, or its process id.

```
page PID:4812/1: Shop pid 4812 (in front) "Cart" https://shop.example/cart
```

## Reading a page

Every element is given twice: in the page's CSS pixels, and in the screen's points with a tap point `sim_act` takes
as `[x, y]`.

```
sim_web {"action": "text", "selector": "#tip"}

page PID:4812/1: ... · 1 css px = 1pt, viewport at (0,62)
p#tip (#tip): display -webkit-box, overflow hidden, ... line-clamp 2, line-height 22px
...
scroll 240x110, client 240x44: 66px of content below the box hidden
103 glyphs, 56 outside the visible part (text cut short)
...
  last glyph "." css 136,156 5.59x22 · pt 136,218 5.59x22 · tap (139,229) -- hidden
```

| Action | Gives |
|---|---|
| `pages` | The pages that can be read |
| `dom` | Elements under `selector` (default `body`) to `depth` levels, at most `max_nodes`; `hidden: true` also lists what is not shown. Each line names a control, a fixed or sticky element, and a box whose content is clipped |
| `style` | The computed style of `selector`: the layout properties by default, or `properties`; `all: true` for every match |
| `text` | An element's lines, which are hidden, its last glyph's rect, its scroll and client sizes and how much of its text is hidden by a clamp or an ellipsis |
| `box` | Scroll, client and offset sizes, how far it is scrolled, its position, overflow, margin, padding and border |
| `console` | What the page logged in the last `since_s` seconds. Its console is watched from the first call, and a `timeline` on `sim_act` or `sim_motion` reads the same watch ([Step timeline](step-timeline.md)) |
| `eval` | The value of the agent's own `expression`, as JSON, at most 8000 characters -- only while `agent.web_evaluate` is on |

`structuredContent` carries the page and where it is on the screen (`layout`: `x`, `y`, `scale`, `flipped`).

### Where a page is on the screen

An inspector says where an element is in its page, never where the page is on the screen. The first read that needs
points has the inspector outline a square on the page for a moment -- the highlight Safari's Develop menu draws --
and finds it in two screenshots, one before and one after, which gives the page's place and scale on the screen in
whatever way the app is turned. The answer is kept for a minute, and found again when the device turns or the
viewport changes size. A page that could not be found -- a screen still moving, a page under a sheet -- is given in
CSS pixels only, with why.

### In a snapshot

When `perception.web` is on (the default) and accessibility reads nothing in the app in front, `sim_snapshot` reads
the page in front -- its controls, headings, text and fields, as refs a tap reaches -- before it reads pixels.
Elements read this way are marked by their source (`web`), and a note says how many lines came from the page. A page
is never read in place of accessibility that read something of the app, nor when accessibility fails, and not while
`perception.ocr` is `merge`.

**By name.** What a page says of itself is what a step names ([Names](screen-understanding.md#names)):
`{"tap": {"button": "Remove", "in": "Bread"}}`. A control goes by its `aria-labelledby`, `aria-label` or label, else by
its words, its title or the picture in it; a field never by what is written in it. A box, a radio button and a tab say
whether they are on, a picker what is chosen, and `id` is the element's `id`, or its `data-testid`. Dialogs, lists, rows
and tables say what stands in them. Open shadow roots are read; the page of an `iframe` is not.

**What is in front.** What the page draws over an element -- a dialog, a bar that stays -- is said as `covered by`, and
such an element is not pressed.

**While the keyboard is up** accessibility reads the keyboard, which is not the app's, and so seems to say something.
When that is all it says, the page behind it, or the screen's pixels, are read all the same, and what lies under the keys
is `covered by keyboard`.

**Several web views** of one app are each read, at most four, where each stands. What lies under a smaller one is covered
by it, and one that says it is not shown is left out.

**A page that is not inspectable** is read from its pixels: words, but no kinds, no icons and no `id`. The snapshot, and
a step that names something the picture does not show, say how a test build is opened to inspection.

**What a page answers is not trusted.** A page can put its own code in place of the browser's. Of its answer SimMirror
reads as many elements as it asked for, none deeper than 60 in one another, and puts each text on one line, cut to 200
characters, so a page cannot write a line of its own into a snapshot. An element whose place is no number is left out.

### Running JavaScript

`eval` is off until a person turns `agent.web_evaluate` on, and that setting is sensitive: a page cannot change it
alone ([Settings from a page](settings.md)). In observe mode an `eval` call must also say `confirm: true`. The
expression runs in the page with the page's own permissions; the other actions run only SimMirror's own scripts,
which read and change nothing but the outline the square draws.

## Audits

```
sim_audit {}

5 findings: 2 errors, 3 warnings, 0 info (min_target 44)
#1 error clamped_text web #tip "p#tip" at (136,152) 240x44pt: text is cut off: 66px of it is hidden below a 2-line clamp [...]
#2 error obscured web #hidden "button#hidden" at (...): a tap at its middle lands on div.cover [...]
#3 warning small_target web #more "button#more" at (37,215) 42.83x24pt: 42.83x24px, under 44px
#4 warning horizontal_overflow web #wide "div#wide" at (...): reaches 134px past the right edge of the viewport [...]
#5 warning page_overflow web document: the page is 134px wider than its viewport: it scrolls sideways [...]
web: page PID:4812/1 ...
native: 9 elements of the snapshot checked
```

| Check | Where | Finds |
|---|---|---|
| `small_target` | native, web | A control smaller than `min_target` (44 points by default, 48 on Android) on either side |
| `overlap` | native | Two controls sharing a quarter or more of the smaller one |
| `off_screen` | native | A control reaching past the screen's edge, or wholly off it |
| `covered` | native | A control under a tab bar, toolbar or the keyboard |
| `unlabeled` | native, web | A control that says nothing to accessibility |
| `truncated_text` | native | Text read as cut short with an ellipsis |
| `clamped_text` | web | Text clamped or ellipsized with content hidden (`scrollHeight` greater than `clientHeight`) |
| `horizontal_overflow`, `page_overflow` | web | An element, or the page, wider than its box or the viewport |
| `obscured` | web | A control another element covers at its middle, so a tap there lands on that element |
| `fixed_off_viewport` | web | A fixed element outside the viewport |
| `off_viewport_control` | web | A control whose middle is outside the viewport (`info`) |

`checks` is `all` (the default), `native` or `web`. Each finding has its ref -- a snapshot ref, or the element's CSS
path -- its kind, severity (`error`, `warning`, `info`), what was measured, and where it is on the screen;
`return_image: true` also shows a screenshot with each finding outlined in its severity's colour and numbered. A
control a page check found is not found again by the native checks. Without a page, the web checks say why and the
native checks still run.

These checks are measured from what SimMirror reads, so they find what is there rather than everything a person
would notice. Apple's own accessibility audit (`performAccessibilityAudit`) runs only inside UI tests: run it with
[`sim_test`](reference/tools.md#sim_test).

## Trying it

[`examples/web-view-app`](../examples/web-view-app/) is a small app whose one screen is a WKWebView, built for a
simulator with `./build.sh`. It holds a paragraph cut to two lines, a button smaller than a finger, a button another
element covers and a row wider than the screen, so `sim_web text` and `sim_audit` have something to find.

## The page's frames in `sim_motion`

`sim_motion` with `web_timings: true` measures the frames of the page in front -- or the app `app` names -- through
the same inspector ([Frame timings](motion-checks.md#frame-timings)). As the capture begins, a script starts a
`requestAnimationFrame` loop that keeps each frame's interval, and a `PerformanceObserver` for each of `longtask` and
`layout-shift` that the engine lists in `PerformanceObserver.supportedEntryTypes`; once the capture settles, a second
script stops them and takes them away. A frame is janky when it took longer than one and a half of the page's own
frame interval (the shortest tenth of its frames, no faster than 120 a second).

**What WebKit lacks.** WebKit lists neither `longtask` nor `layout-shift` (measured on an iOS 26.5 simulator), so a
WKWebView's timings give frame intervals only and say so: `unmeasured` lists `long_tasks` and `layout_shifts`, and
`max_long_task_ms` and `{"no_layout_shift": true}` are not judged from them rather than passed on nothing. Chrome's
WebView on Android reports both. A page loaded again while it was measured loses what was kept, and is said.
