"""Pass direction maps: where passes start, and which way they usually go from there.

A curve is fitted to each pass's forward and sideways movement from its start point (a quadratic, by least squares). It shows the
average direction only, so arrows are drawn just where there are enough passes to back them up.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .pitch import L, W

NEED = ["date", "half", "up", "across", "end_up", "end_across"]
ROWS, COLS = 12, 8
FEWEST = 40  # passes needed before fitting anything


def clean(p: pd.DataFrame) -> pd.DataFrame:
    """Passes with numbers converted and unusable rows dropped. Empty if the columns aren't there."""
    if any(c not in p for c in NEED):
        return pd.DataFrame(columns=NEED)
    p = p.copy()
    p["date"] = pd.to_datetime(p["date"], errors="coerce").dt.normalize()
    for c in NEED[1:]:
        p[c] = pd.to_numeric(p[c], errors="coerce")
    p = p.dropna(subset=NEED)
    return p[p[NEED[2:]].apply(lambda c: c.between(0, 100)).all(axis=1) & p["half"].isin([1, 2])].reset_index(drop=True)


def _terms(up, across):
    u, a = np.asarray(up, float) / 50 - 1, np.asarray(across, float) / 50 - 1
    return np.column_stack([np.ones_like(u), u, a, u * a, u ** 2, a ** 2])


def cells(p: pd.DataFrame, least: int = 3) -> list[dict]:
    """One dict per area of the pitch with a pass in it: up, across (its middle), n, and forward, sideways in metres.
    forward and sideways are None where fewer than `least` passes started."""
    if len(p) < FEWEST:
        return []
    move = np.column_stack([(p["end_up"] - p["up"]) * L / 100, (p["end_across"] - p["across"]) * W / 100])
    fit, *_ = np.linalg.lstsq(_terms(p["up"], p["across"]), move, rcond=None)
    r = np.minimum((p["up"] / 100 * ROWS).astype(int), ROWS - 1)
    c = np.minimum((p["across"] / 100 * COLS).astype(int), COLS - 1)
    out = []
    for (i, j), n in pd.Series(1, index=pd.MultiIndex.from_arrays([r, c])).groupby(level=[0, 1]).sum().items():
        up, across = (i + .5) * 100 / ROWS, (j + .5) * 100 / COLS
        f, s = (_terms([up], [across]) @ fit)[0] if n >= least else (None, None)
        out.append({"up": up, "across": across, "n": int(n), "forward": f, "sideways": s})
    return out


def summary(p: pd.DataFrame) -> dict:
    gain = (p["end_up"] - p["up"]) * L / 100
    return {"Passes": len(p), "Games": p["date"].nunique(), "Average start, metres from own goal": round((p["up"] * L / 100).mean(), 1),
            "Average metres forward": round(gain.mean(), 1), "Went forward %": round(100 * (gain > 0).mean()),
            "Started in final third %": round(100 * (p["up"] > 200 / 3).mean())}
