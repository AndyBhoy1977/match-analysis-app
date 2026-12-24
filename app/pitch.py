"""Pitch drawings as SVG. Your team always attacks up the page."""

from __future__ import annotations

import base64
import html
import re

import streamlit as st

from .look import T

W, L = 68, 105  # metres
SPREAD = {1: [50], 2: [35, 65], 3: [20, 50, 80], 4: [12, 37, 63, 88], 5: [9, 29, 50, 71, 91], 6: [8, 25, 42, 58, 75, 92]}


def spots(shape, low=6.0, high=88.0) -> list[tuple[float, float]]:
    """Eleven (x, y) percentages for a shape such as 4-2-3-1: goalkeeper first, then back to front, left to right.
    These are textbook positions, not where players stood. Empty when the shape doesn't add up to ten."""
    if not re.fullmatch(r"[1-6](-[1-6]){1,4}", str(shape or "").strip()):
        return []
    lines = [int(n) for n in str(shape).strip().split("-")]
    if sum(lines) != 10:
        return []
    first = low + (high - low) * .2
    step = (high - first) / (len(lines) - 1)
    out = [(50.0, low)]
    for i, n in enumerate(lines):
        for j, x in enumerate(SPREAD[n]):
            # wide players in a line of four or five in midfield sit a little higher
            lift = step * .12 if i and n >= 4 and j in (0, n - 1) else 0
            out.append((float(x), min(high, first + i * step + lift)))
    return out


def _lines(half=False) -> str:
    s = f'fill="none" stroke="{T("muted")}" stroke-width=".35" opacity=".75"'
    top = (f'<rect x="13.84" y="0" width="40.32" height="16.5" {s}/><rect x="24.84" y="0" width="18.32" height="5.5" {s}/>'
           f'<path d="M26.7 16.5A9.15 9.15 0 0 0 41.3 16.5" {s}/><circle cx="34" cy="11" r=".4" fill="{T("muted")}"/>'
           f'<rect x="30.34" y="-1.6" width="7.32" height="1.6" {s}/>')
    if half:
        return (f'<rect x="0" y="0" width="{W}" height="52.5" {s}/>' + top + f'<path d="M24.85 52.5A9.15 9.15 0 0 1 43.15 52.5" {s}/>')
    return (f'<rect x="0" y="0" width="{W}" height="{L}" {s}/><path d="M0 52.5H{W}" {s}/><circle cx="34" cy="52.5" r="9.15" {s}/>'
            + top + f'<g transform="rotate(180 34 52.5)">{top}</g>')


def _show(body: str, alt: str, half=False, width=460):
    h = 57.5 if half else 111
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-3 -3 74 {h}" font-family="Arial, sans-serif">'
           f'<rect x="-3" y="-3" width="74" height="{h}" rx="2" fill="{T("panel")}"/>{_lines(half)}{body}</svg>')
    src = base64.b64encode(svg.encode()).decode()
    st.markdown(f'<img alt="{html.escape(alt, quote=True)}" src="data:image/svg+xml;base64,{src}" '
                f'style="width:100%;max-width:{width}px;display:block;margin:0 auto">', unsafe_allow_html=True)


def _text(x, y, t, size=2.6, colour=None, weight=600):
    return (f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" text-anchor="middle" font-weight="{weight}" '
            f'fill="{colour or T("ink")}" stroke="{T("panel")}" stroke-width=".9" paint-order="stroke" stroke-linejoin="round">{html.escape(str(t))}</text>')


def _join(points, colour) -> str:
    """A faint line through the back line, so three and four at the back are easy to tell apart."""
    p = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    return f'<polyline points="{p}" fill="none" stroke="{colour}" stroke-width=".8" opacity=".55"/>'


def shape(form, colour_key="one", caption="") -> bool:
    pts = [(x / 100 * W, L - y / 100 * L) for x, y in spots(form)]
    if not pts:
        return False
    c, n = T(colour_key), int(str(form).strip()[0])
    body = _join(pts[1:n + 1], c) + "".join(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.9" fill="{c}"/>' for x, y in pts)
    _show(body, caption or f"Starting shape {form}", width=340)
    return True


def matchup(ours, theirs, us, them) -> bool:
    """Both starting shapes on one pitch, each in its own half and pushing just past halfway."""
    a, b = spots(ours, 4, 52), spots(theirs, 4, 52)
    if not a and not b:
        return False
    body = ""
    for pts, form, key, flip in ((a, ours, "one", False), (b, theirs, "two", True)):
        if not pts:
            continue
        q = [((100 - x if flip else x) / 100 * W, (y if flip else 100 - y) / 100 * L) for x, y in pts]
        # sit the two front lines side by side rather than on top of each other
        q = [(x + (2.6 if flip else -2.6) if abs(y - 52.5) < 9 else x, y) for x, y in q]
        c, n = T(key), int(str(form).strip()[0])
        body += _join(q[1:n + 1], c)
        for x, y in q:
            body += (f'<rect x="{x - 2.3:.1f}" y="{y - 2.3:.1f}" width="4.6" height="4.6" rx=".8" fill="{c}"/>' if flip
                     else f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.6" fill="{c}"/>')
    _show(body, f"{us} in a {ours} against {them} in a {theirs}")
    return True


def lineup(form, players: list[dict], alt="Line-up") -> bool:
    """players: name, starts, out_of, gone; in goalkeeper-first, back-to-front, left-to-right order."""
    pts = spots(form, 7, 90)
    if not pts or len(players) != 11:
        return False
    body = ""
    for (px, py), p in zip(pts, players):
        x, y = px / 100 * W, L - py / 100 * L
        share = max(0, min(1, p["starts"] / p["out_of"])) if p["out_of"] else 0
        r, ring = 4.1, T("muted") if p["gone"] else T("one")
        round_ = 2 * 3.14159 * r
        body += (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{T("bg")}" stroke="{T("grid")}" stroke-width="1.1"/>'
                 f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="none" stroke="{ring}" stroke-width="1.1" '
                 f'stroke-dasharray="{share * round_:.2f} {round_:.2f}" transform="rotate(-90 {x:.1f} {y:.1f})"/>'
                 + _text(x, y + 1, f"{p['starts']:.0f}", 3) + _text(x, y + 7.6, p["name"], 2.7, T("muted") if p["gone"] else None))
    _show(body, alt)
    return True


def shots(rows, alt="Shot map"):
    """rows: x (0-100 towards the goal), y (0-100, left to right), xg or None, goal. Shown on the attacking half."""
    body = ""
    for r in sorted(rows, key=lambda r: r["goal"]):
        cx, cy = r["y"] / 100 * W, (100 - r["x"]) / 100 * L
        size = 1.3 if r["xg"] is None else .8 + 3.4 * r["xg"] ** .5
        body += (f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{size:.2f}" fill="{T("one") if r["goal"] else "none"}" '
                 f'stroke="{T("one") if r["goal"] else T("two")}" stroke-width=".5" opacity=".9"/>')
    _show(body, alt, half=True, width=640)


def positions(rows, colour_key="one", alt="Average positions"):
    """rows: number, across (0-100, left to right), up (0-100, own goal to the other goal), sub. Attacking up."""
    c, body = T(colour_key), ""
    for r in sorted(rows, key=lambda r: not r["sub"]):
        x, y = r["across"] / 100 * W, L - r["up"] / 100 * L
        body += (f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.9" fill="{T("panel") if r["sub"] else c}" stroke="{c if r["sub"] else T("panel")}" '
                 f'stroke-width=".5"/><text x="{x:.1f}" y="{y + 1:.1f}" font-size="2.8" font-weight="700" text-anchor="middle" '
                 f'fill="{c if r["sub"] else T("bg")}">{int(r["number"])}</text>')
    _show(body, alt)


def flow(cells, most, colour_key="one", alt="Pass directions"):
    """cells from passes.cells. Shading = how many passes started there (most = the darkest value). Arrows = usual direction."""
    c, cw, ch, body, arrows = T(colour_key), W / 8, L / 12, "", ""
    for q in cells:
        x, y = q["across"] / 100 * W, L - q["up"] / 100 * L
        body += (f'<rect x="{x - cw / 2:.1f}" y="{y - ch / 2:.1f}" width="{cw:.1f}" height="{ch:.1f}" fill="{c}" '
                 f'opacity="{.08 + .5 * min(1, q["n"] / max(1, most)):.2f}"/>')
        if q["forward"] is None:
            continue
        dx, dy = q["sideways"], -q["forward"]
        size = (dx * dx + dy * dy) ** .5
        if size < .5:
            continue
        k = min(8.5, 2 + .5 * size) / size
        dx, dy = dx * k, dy * k
        arrows += (f'<line x1="{x - dx / 2:.1f}" y1="{y - dy / 2:.1f}" x2="{x + dx / 2:.1f}" y2="{y + dy / 2:.1f}" '
                   f'stroke="{T("ink")}" stroke-width=".6" marker-end="url(#a)"/>')
    head = (f'<defs><marker id="a" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="4.5" markerHeight="4.5" orient="auto">'
            f'<path d="M0 0L6 3L0 6z" fill="{T("ink")}"/></marker></defs>')
    _show(head + body + arrows, alt)
