# SPDX-License-Identifier: Apache-2.0
"""The scripts SimMirror runs in a page: each reads, and none changes the page.

Each is a function of one argument, called with the JSON of what the tool was asked (`call`), and answers JSON text --
a string survives every inspector's way of returning a value. Rectangles are the CSS pixels of the layout viewport,
from ``getBoundingClientRect``, kept to two decimals: `geometry` puts them on the screen.
"""

from __future__ import annotations

import json
from typing import Any

#: Shared by every script: a rectangle, a short name for an element, its text, and whether it is a control.
_COMMON = r"""
const R = (n) => Math.round(n * 100) / 100;
const rect = (r) => ({x: R(r.x), y: R(r.y), w: R(r.width), h: R(r.height)});
const esc = (s) => s.replace(/([^A-Za-z0-9_-])/g, '\\$1');
const name = (e) => {
  let s = e.tagName.toLowerCase();
  if (e.id) s += '#' + esc(e.id);
  const cls = typeof e.className === 'string' ? e.className.trim().split(/\s+/).filter(Boolean).slice(0, 2) : [];
  for (const c of cls) s += '.' + esc(c);
  return s;
};
const path = (e) => {
  const parts = [];
  for (let n = e; n && n.nodeType === 1 && parts.length < 6; n = n.parentElement) {
    if (n.id) { parts.unshift('#' + esc(n.id)); break; }
    let s = n.tagName.toLowerCase();
    const p = n.parentElement;
    if (p) {
      const same = Array.from(p.children).filter((c) => c.tagName === n.tagName);
      if (same.length > 1) s += ':nth-of-type(' + (same.indexOf(n) + 1) + ')';
    }
    parts.unshift(s);
    if (n === document.body) break;
  }
  return parts.join(' > ');
};
const own = (e) => Array.from(e.childNodes).filter((n) => n.nodeType === 3).map((n) => n.textContent).join(' ')
  .replace(/\s+/g, ' ').trim();
const said = (e) => (e.getAttribute('aria-label') || e.getAttribute('alt') || e.getAttribute('title') ||
  (e.labels && e.labels[0] && e.labels[0].innerText) || e.innerText || e.value || e.placeholder || '')
  .replace(/\s+/g, ' ').trim();
const CONTROL = 'a[href],button,input,select,textarea,summary,label[for],[role=button],[role=link],' +
  '[role=checkbox],[role=switch],[role=tab],[role=menuitem],[role=radio],[onclick],[tabindex]:not([tabindex="-1"]),' +
  '[contenteditable=""],[contenteditable=true]';
const control = (e) => e.matches(CONTROL) && !e.disabled && e.getAttribute('aria-hidden') !== 'true';
const shown = (e, r) => {
  const s = getComputedStyle(e);
  return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' && Number(s.opacity) > 0;
};
const clipped = (e, s) => {
  const hides = (v) => v === 'hidden' || v === 'clip' || v === 'auto' || v === 'scroll';
  const down = e.scrollHeight > e.clientHeight + 1 && hides(s.overflowY);
  const across = e.scrollWidth > e.clientWidth + 1 && hides(s.overflowX);
  return down || across ? {scroll: [e.scrollWidth, e.scrollHeight], client: [e.clientWidth, e.clientHeight]} : null;
};
const viewport = () => ({
  iw: innerWidth, ih: innerHeight, ow: outerWidth, oh: outerHeight, dpr: devicePixelRatio,
  vx: R(visualViewport ? visualViewport.offsetLeft : 0), vy: R(visualViewport ? visualViewport.offsetTop : 0),
  vs: R(visualViewport ? visualViewport.scale : 1), title: document.title, url: location.href,
  sw: document.scrollingElement ? document.scrollingElement.scrollWidth : 0,
});
const pick = (sel) => {
  try { return sel ? Array.from(document.querySelectorAll(sel)) : [document.body]; }
  catch (err) { throw new Error('not a CSS selector: ' + sel); }
};
"""

GEOMETRY = "(a) => viewport()"

DOM = r"""(a) => {
  const roots = pick(a.selector);
  const out = [];
  let more = 0;
  const walk = (e, depth) => {
    if (out.length >= a.max_nodes) { more += 1; return; }
    const r = e.getBoundingClientRect();
    const s = getComputedStyle(e);
    const visible = shown(e, r);
    if (!visible && !a.hidden) return;
    out.push({depth, name: name(e), path: path(e), text: own(e).slice(0, 80),
      label: control(e) ? said(e).slice(0, 80) : '',
      rect: rect(r), visible, control: control(e), clipped: clipped(e, s), position: s.position,
      children: e.children.length});
    if (depth < a.depth) for (const c of e.children) walk(c, depth + 1);
    else if (e.children.length) out[out.length - 1].folded = e.children.length;
  };
  for (const root of roots.slice(0, 5)) walk(root, 0);
  return {viewport: viewport(), nodes: out, more, matched: roots.length};
}"""

STYLE = r"""(a) => {
  const found = pick(a.selector);
  return {viewport: viewport(), matched: found.length, elements: found.slice(0, a.all ? 10 : 1).map((e) => {
    const s = getComputedStyle(e);
    const props = {};
    for (const p of a.properties) props[p] = s.getPropertyValue(p);
    return {name: name(e), path: path(e), rect: rect(e.getBoundingClientRect()), style: props};
  })};
}"""

TEXT = r"""(a) => {
  const found = pick(a.selector);
  const e = found[0];
  if (!e) return {viewport: viewport(), matched: 0};
  const s = getComputedStyle(e);
  const box = e.getBoundingClientRect();
  // What of the element can be seen: its padding box, cut by every ancestor that clips.
  let clip = {l: box.left + e.clientLeft, t: box.top + e.clientTop, r: box.left + e.clientLeft + e.clientWidth,
    b: box.top + e.clientTop + e.clientHeight};
  for (let p = e.parentElement; p; p = p.parentElement) {
    const ps = getComputedStyle(p);
    if (ps.overflowX === 'visible' && ps.overflowY === 'visible') continue;
    const pr = p.getBoundingClientRect();
    clip = {l: Math.max(clip.l, pr.left), t: Math.max(clip.t, pr.top), r: Math.min(clip.r, pr.right),
      b: Math.min(clip.b, pr.bottom)};
  }
  const walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  const lines = [];
  let last = null, current = null, hidden = 0, total = 0, seen = 0;
  for (let n = walker.nextNode(); n && seen < a.max_chars; n = walker.nextNode()) {
    const t = n.textContent;
    for (let i = 0; i < t.length && seen < a.max_chars; i += 1, seen += 1) {
      if (/\s/.test(t[i])) { if (current && !current.text.endsWith(' ')) current.text += ' '; continue; }
      range.setStart(n, i); range.setEnd(n, i + 1);
      const g = range.getClientRects()[0];
      if (!g) continue;
      total += 1;
      const inside = g.left >= clip.l - 0.5 && g.right <= clip.r + 0.5
        && g.top >= clip.t - 0.5 && g.bottom <= clip.b + 0.5;
      if (!inside) hidden += 1;
      last = {char: t[i], rect: rect(g), visible: inside};
      const line = lines.find((l) => Math.abs(l.top - g.top) < g.height / 2);
      if (line) { if (line !== current && !line.text.endsWith(' ')) line.text += ' ';
        line.text += t[i]; line.l = Math.min(line.l, g.left); line.r = Math.max(line.r, g.right);
        line.b = Math.max(line.b, g.bottom); if (!inside) line.hidden = true; current = line; }
      else { if (current) current.text = current.text.trimEnd();
        current = {top: g.top, l: g.left, r: g.right, b: g.bottom, text: t[i], hidden: !inside}; lines.push(current); }
    }
  }
  return {viewport: viewport(), matched: found.length, name: name(e), path: path(e), rect: rect(box),
    clip: {x: R(clip.l), y: R(clip.t), w: R(Math.max(0, clip.r - clip.l)), h: R(Math.max(0, clip.b - clip.t))},
    scroll: [e.scrollWidth, e.scrollHeight], client: [e.clientWidth, e.clientHeight],
    style: {overflow: s.overflow, textOverflow: s.textOverflow, whiteSpace: s.whiteSpace, lineClamp:
      s.getPropertyValue('-webkit-line-clamp'), lineHeight: s.lineHeight, display: s.display},
    text: (e.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 400), glyphs: total, hidden, last,
    lines: lines.slice(0, 40).map((l) => ({text: l.text.trim().slice(0, 120), hidden: !!l.hidden,
      rect: {x: R(l.l), y: R(l.top), w: R(l.r - l.l), h: R(l.b - l.top)}})), truncated: seen >= a.max_chars};
}"""

BOX = r"""(a) => {
  const found = pick(a.selector);
  return {viewport: viewport(), matched: found.length, elements: found.slice(0, 10).map((e) => {
    const s = getComputedStyle(e);
    const r = e.getBoundingClientRect();
    return {name: name(e), path: path(e), rect: rect(r), visible: shown(e, r),
      scroll: [e.scrollWidth, e.scrollHeight], client: [e.clientWidth, e.clientHeight],
      offset: [e.offsetWidth, e.offsetHeight], scrolled: [R(e.scrollLeft), R(e.scrollTop)],
      margin: s.margin, padding: s.padding, border: s.borderWidth, position: s.position, overflow: s.overflow,
      clipped: clipped(e, s)};
  })};
}"""

#: What a snapshot reads of a page whose accessibility says nothing: controls, and the text on screen, as elements.
ELEMENTS = r"""(a) => {
  const out = [];
  const seen = new Set();
  const add = (e, kind, label) => {
    if (out.length >= a.max_nodes || seen.has(e)) return;
    const r = e.getBoundingClientRect();
    if (!shown(e, r) || r.bottom <= 0 || r.right <= 0 || r.top >= innerHeight || r.left >= innerWidth) return;
    seen.add(e);
    out.push({kind, label: label.slice(0, 200), rect: rect(r), id: e.id || '', disabled: !!e.disabled,
      value: (e.matches('input,textarea,select') && e.type !== 'password') ? String(e.value || '').slice(0, 200) : ''});
  };
  for (const e of document.querySelectorAll(CONTROL)) {
    const tag = e.tagName.toLowerCase(), role = e.getAttribute('role') || '';
    const kind = tag === 'a' || role === 'link' ? 'Link' : (tag === 'input' || tag === 'textarea') &&
      !['button', 'submit', 'checkbox', 'radio'].includes(e.type) ? 'TextField' : e.type === 'checkbox' ||
      role === 'checkbox' || role === 'switch' ? 'Switch' : 'Button';
    add(e, kind, said(e));
  }
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let n = walker.nextNode(); n && out.length < a.max_nodes; n = walker.nextNode()) {
    const e = n.parentElement;
    if (!e || seen.has(e) || e.closest(CONTROL) || ['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(e.tagName)) continue;
    const t = own(e);
    if (!t) continue;
    add(e, /^H[1-6]$/.test(e.tagName) ? 'Heading' : 'StaticText', t);
  }
  return {viewport: viewport(), elements: out};
}"""

#: Layout and glitch checks of a page (`sim_audit`): each finding names its element and what was measured.
AUDIT = r"""(a) => {
  const found = [];
  const note = (e, kind, severity, measured, message) => {
    if (found.length < a.max_findings) found.push({kind, severity, name: name(e), path: path(e),
      rect: rect(e.getBoundingClientRect()), measured, message});
  };
  const all = Array.from(document.body.querySelectorAll('*'));
  const W = innerWidth, H = innerHeight;
  for (const e of all) {
    const r = e.getBoundingClientRect();
    if (!shown(e, r)) continue;
    const s = getComputedStyle(e);
    const text = (e.innerText || '').trim();
    const leafish = text && Array.from(e.children).every((c) => getComputedStyle(c).display.startsWith('inline'));
    if (leafish && s.overflowY !== 'visible' && e.scrollHeight > e.clientHeight + 1) {
      const clamp = s.getPropertyValue('-webkit-line-clamp');
      note(e, 'clamped_text', 'error', {scroll_height: e.scrollHeight, client_height: e.clientHeight,
        line_clamp: clamp === 'none' ? null : clamp}, 'text is cut off: ' + (e.scrollHeight - e.clientHeight) +
        'px of it is hidden below' + (clamp && clamp !== 'none' ? ' a ' + clamp + '-line clamp' : ''));
    } else if (leafish && s.overflowX !== 'visible' && e.scrollWidth > e.clientWidth + 1) {
      note(e, 'clamped_text', s.textOverflow === 'ellipsis' ? 'warning' : 'error', {scroll_width: e.scrollWidth,
        client_width: e.clientWidth, text_overflow: s.textOverflow}, (s.textOverflow === 'ellipsis' ? 'ellipsized: ' :
        'cut off: ') + (e.scrollWidth - e.clientWidth) + 'px of its text is hidden');
    }
    if (r.right > W + 1 && s.position !== 'fixed' && r.left < W) {
      const parentWide = e.parentElement && e.parentElement.getBoundingClientRect().right > W + 1;
      if (!parentWide) note(e, 'horizontal_overflow', 'warning', {right: R(r.right), viewport_width: W},
        'reaches ' + R(r.right - W) + 'px past the right edge of the viewport');
    }
    if (s.position === 'fixed' && (r.bottom <= 0 || r.right <= 0 || r.top >= H || r.left >= W)) {
      note(e, 'fixed_off_viewport', 'warning', {rect: rect(r), viewport: [W, H]}, 'fixed, but outside the viewport');
    }
    if (control(e)) {
      if (r.width < a.min_target - 0.5 || r.height < a.min_target - 0.5) {
        note(e, 'small_target', 'warning', {width: R(r.width), height: R(r.height), minimum: a.min_target},
          R(r.width) + 'x' + R(r.height) + 'px, under ' + a.min_target + 'px');
      }
      const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
      if (cx >= 0 && cy >= 0 && cx < W && cy < H) {
        const top = document.elementFromPoint(cx, cy);
        if (top && top !== e && !e.contains(top) && !top.contains(e)) {
          note(e, 'obscured', 'error', {at: [R(cx), R(cy)], in_front: name(top)},
            'a tap at its middle lands on ' + name(top));
        }
      } else if (s.position !== 'fixed') {
        note(e, 'off_viewport_control', 'info', {center: [R(cx), R(cy)]}, 'its middle is outside the viewport');
      }
      if (!said(e)) note(e, 'unlabeled', 'warning', {}, 'a control with no text, label or title');
    }
  }
  const sw = document.scrollingElement ? document.scrollingElement.scrollWidth : 0;
  return {viewport: viewport(), findings: found, page_overflow: sw > W + 1 ? sw - W : 0, checked: all.length};
}"""


def call(script: str, argument: dict[str, Any] | None = None) -> str:
    """An expression that runs `script` with `argument` and answers its result as JSON text."""
    return f"(() => {{ {_COMMON}\nreturn JSON.stringify(({script})({json.dumps(argument or {})})); }})()"
