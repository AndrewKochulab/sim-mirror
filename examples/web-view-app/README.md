# A web view to inspect

A hybrid app's smallest form: one WKWebView, inspectable in a Debug build (`isInspectable = true`), showing a page
with things a person would notice and accessibility would not explain:

- a paragraph (`#tip`) clamped to two lines, its last words out of sight, and a **More** button that opens it;
- a **More** button (`#more`) smaller than a finger;
- a row (`#wide`) wider than the screen;
- a button (`#hidden`) another element covers;
- a list whose two rows each have a **Remove**, and a **Note** field that brings the keyboard up.

Its accessibility reads one empty web view, so a snapshot reads the page instead of the pixels, and `sim_web` and
`sim_audit` ([Web content](../../docs/web-content.md)) say what is wrong and where.

## Run it

On a Mac with Xcode, for a booted iOS 17 or later simulator:

```sh
./build.sh
xcrun simctl install <udid> build/WebViewApp.app
xcrun simctl launch <udid> dev.simmirror.example.webview
```

Then ask your agent, for example:

- `sim_web {"action": "text", "selector": "#tip"}` -- how much of the paragraph is hidden, and where its last glyph is;
- `sim_act {"steps": [{"tap": {"button": "Remove", "in": "Bread"}}, {"tap": {"field": "Note"}, "expect": {"see": "Milk"}}]}`
  -- the page's own elements pressed by name, and the page still read with the keyboard up;
- `sim_audit {}` -- the clamped text, the small and covered buttons and the overflowing row;
- `sim_web {"action": "console"}`, then tap **More** -- the page logs whether the tip opened.
