"""iv_chart.py - final-report chart: 30d ATM IV (cme_black76) vs realised vol
vs EVZ overlap, 2024-09 .. 2026-09. Prints an ASCII-safe inline SVG to stdout.

Usage:
    python scripts/iv_chart.py

Data comes from the newest vault term-structure CSV (data/vault/), the ECB
EUR/USD reference rates (data/eurofxref-hist.csv) and EVZCLS (data/EVZCLS.csv).
All three series are sampled point-in-time at each month end via iv_sources.
"""

import calendar
import math
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import iv_sources as ivsrc            # noqa: E402


def month_ends(start, end):
    """First day of each month in [start, end] as (asof, label)."""
    out = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        last = calendar.monthrange(y, m)[1]
        out.append((date(y, m, last), "{0:02d}-{1:02d}".format(y % 100, m)))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def main():
    src_cme = ivsrc.SOURCES["cme_black76"]
    src_rv = ivsrc.SOURCES["realised"]
    src_evz = ivsrc.SOURCES["evz"]

    points = []          # (asof, label, cme, realised, evz)
    for asof, label in month_ends(date(2024, 9, 1), date(2026, 9, 30)):
        cme = src_cme.get_ann_iv(asof, 30)
        rv = src_rv.get_ann_iv(asof, 30)
        evz = src_evz.get_ann_iv(asof, 30)
        if cme is not None or rv is not None or evz is not None:
            points.append((asof, label, cme, rv, evz))
    if not points:
        sys.exit("error: no chart data - run iv_termstructure.py first")

    print("month-end point-in-time samples (annualised decimal):")
    print("  date       cme_black76  realised   evz")
    for asof, label, cme, rv, evz in points:
        print("  {0}  {1:>10}  {2:>8}  {3:>8}".format(
            asof.isoformat(),
            "n/a" if cme is None else "{0:.4f}".format(cme),
            "n/a" if rv is None else "{0:.4f}".format(rv),
            "n/a" if evz is None else "{0:.4f}".format(evz)))

    # --- SVG layout ---------------------------------------------------------
    W, H = 1000, 520
    ML, MR, MT, MB = 70, 30, 46, 72
    pw, ph = W - ML - MR, H - MT - MB

    vals = [v for _, _, c, r, e in points for v in (c, r, e) if v is not None]
    vmax = max(vals)
    ymax = max(0.06, math.ceil(vmax * 100 / 2.0) * 2 / 100.0)  # nice % step
    d0 = points[0][0]
    d1 = points[-1][0]
    od0 = d0.toordinal()
    od1 = d1.toordinal()

    def xof(d):
        return ML + (d.toordinal() - od0) / max(1, od1 - od0) * pw

    def yof(v):
        return MT + ph - (v / ymax) * ph

    parts = []
    parts.append('<svg xmlns="http://www.w3.org/2000/svg" '
                 'viewBox="0 0 {0} {1}" width="{0}" height="{1}">'.format(W, H))
    parts.append('<rect x="0" y="0" width="{0}" height="{1}" fill="#ffffff" />'
                 .format(W, H))
    parts.append('<text x="{0}" y="22" font-size="17" font-family="Arial" '
                 'font-weight="bold" fill="#222222">CME 6E 30d ATM IV vs '
                 'realised vol vs EVZ (overlap) - annualised vol %</text>'
                 .format(ML))

    # y gridlines + labels
    steps = int(ymax * 100 / 2)
    for i in range(steps + 1):
        v = i * 2 / 100.0
        y = yof(v)
        parts.append('<line x1="{0}" y1="{1:.1f}" x2="{2}" y2="{1:.1f}" '
                     'stroke="#dddddd" stroke-width="1" />'.format(ML, y, W - MR))
        parts.append('<text x="{0}" y="{1:.1f}" font-size="11" '
                     'font-family="Arial" text-anchor="end" fill="#555555">'
                     '{2:.0f}%</text>'.format(ML - 6, y + 4, v * 100))

    # x labels (every month, but print every other label to avoid crowding)
    for asof, label, _c, _r, _e in points:
        if asof.month % 2 == 0:
            parts.append('<text x="{0:.1f}" y="{1}" font-size="11" '
                         'font-family="Arial" text-anchor="middle" '
                         'fill="#555555">{2}</text>'.format(xof(asof), H - MB + 16,
                                                           label))

    # series (EVZ only on its real overlap, before the 2025-03-11 freeze)
    EVZ_CAP = date(2025, 3, 11)
    evz_pts = [(a, l, None if e is None or a > EVZ_CAP else e)
               for a, l, _c, _r, e in points]

    def series_path_from(series_pts, dash=None):
        segs = []
        prev = None
        for asof, _label, v in series_pts:
            if v is None:
                prev = None
                continue
            x, y = xof(asof), yof(v)
            if prev is None:
                segs.append("M{0:.1f} {1:.1f}".format(x, y))
            else:
                segs.append("L{0:.1f} {1:.1f}".format(x, y))
            prev = (x, y)
        d = " ".join(segs)
        if not d:
            return ""
        attrs = ['d="{}"'.format(d), 'fill="none"', 'stroke-width="2.2"']
        if dash:
            attrs.append('stroke-dasharray="{}"'.format(dash))
        return '<path {} />'.format(" ".join(attrs))

    # series
    parts.append(series_path_from([(a, l, c) for a, l, c, _r, _e in points]))
    parts.append(series_path_from([(a, l, r) for a, l, _c, r, _e in points]))
    parts.append(series_path_from(evz_pts, dash="5 4"))

    # legend
    ly = MT - 10
    items = [("cme", "#1f6fd6", "cme_black76 30d ATM IV"),
             ("rv", "#e07b00", "realised 60d"),
             ("evz", "#1f9d55", "EVZ (overlap to 2025-03)")]
    lx = ML + 40
    for key, color, lab in items:
        parts.append('<line x1="{0}" y1="{1}" x2="{2}" y2="{1}" stroke="{3}" '
                     'stroke-width="3" />'.format(lx, ly - 5, lx + 26, color))
        parts.append('<text x="{0}" y="{1}" font-size="12" font-family="Arial" '
                     'fill="#333333">{2}</text>'.format(lx + 32, ly, lab))
        lx += 320

    parts.append('</svg>')
    print("\n".join(parts))


if __name__ == "__main__":
    main()
