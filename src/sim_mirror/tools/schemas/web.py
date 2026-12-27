# SPDX-License-Identifier: Apache-2.0
"""`sim_web`: its bounds, its description and its input schema."""

from __future__ import annotations

from sim_mirror.tools.schemas.common import Schema, schema

#: `sim_web`'s actions and bounds.
WEB_ACTIONS = ("pages", "dom", "style", "text", "box", "console", "eval")
WEB_SELECTOR_MAX = 500
WEB_DEPTH = (0, 12)
WEB_NODES = (1, 300)
WEB_PROPERTIES_MAX = 40
WEB_SINCE_S = (1, 3600)
WEB_EXPRESSION_MAX = 4000
#: The tool's description and input schema.
SCHEMA: Schema = (
    "Read the web content of an app's web view (WKWebView on a simulator, WebView on Android) through its engine's "
    "inspector -- for a hybrid app whose screen accessibility cannot read. The web view must be inspectable: "
    "isInspectable = true in a debug build on iOS 16.4+, WebView.setWebContentsDebuggingEnabled(true) on Android. "
    "pages lists what can be read; dom gives elements under selector (default body) with their bounds in the "
    "page's CSS pixels and in screen points, and a tap point sim_act takes as [x, y]; style gives computed style "
    "of selector; text gives an element's lines, its last glyph's rect, its scroll and client sizes and how much "
    "of its text is hidden (a clamp, an ellipsis); box gives scroll, client and offset sizes; console gives what "
    "the page logged since since_s, watched from the first call; eval runs your own JavaScript, only when "
    "agent.web_evaluate is on. The first read that needs screen points draws a square on the page for a moment "
    "to find it on the screen.",
    schema(
        {
            "action": {"type": "string", "enum": list(WEB_ACTIONS)},
            "page": {
                "type": "string",
                "maxLength": 200,
                "description": "a page's id from pages, or its app's name, bundle id or pid (default: the first "
                "page of the app in front)",
            },
            "selector": {
                "type": "string",
                "maxLength": WEB_SELECTOR_MAX,
                "description": "a CSS selector: dom's root (default body); required by style, text and box",
            },
            "depth": {
                "type": "integer",
                "minimum": WEB_DEPTH[0],
                "maximum": WEB_DEPTH[1],
                "description": "dom: how many levels below the root (default 3)",
            },
            "max_nodes": {
                "type": "integer",
                "minimum": WEB_NODES[0],
                "maximum": WEB_NODES[1],
                "description": "dom: the most elements listed (default 60)",
            },
            "hidden": {"type": "boolean", "description": "dom: list elements that are not shown too"},
            "properties": {
                "type": "array",
                "maxItems": WEB_PROPERTIES_MAX,
                "items": {"type": "string", "maxLength": 64},
                "description": "style: the CSS properties to read (default: those that decide whether text and "
                "boxes show)",
            },
            "all": {"type": "boolean", "description": "style: every element selector matches, up to 10"},
            "since_s": {
                "type": "integer",
                "minimum": WEB_SINCE_S[0],
                "maximum": WEB_SINCE_S[1],
                "description": "console: only messages from the last this many seconds",
            },
            "expression": {
                "type": "string",
                "maxLength": WEB_EXPRESSION_MAX,
                "description": "eval: JavaScript whose value is answered as JSON",
            },
            "confirm": {
                "type": "boolean",
                "description": "eval: run it under observe mode (agent.observe); only when the person asked",
            },
        },
        ("action",),
    ),
)
