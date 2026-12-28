"""Charts as HTML + inline SVG, generated on the server: no JavaScript, no library.

Colours come from CSS variables (--c = colour of the conflict, --harm, --rule), so that light/dark and the
conflict colour work without special cases. The bars are in an SVG without text (preserveAspectRatio=none,
scales to any width); axis labels are HTML and stay readable on a phone.
Every chart has a table of values that can be unfolded (accessibility, verifiability).

Markup() is safe here: every label and value from outside goes through escape(), the rest is our own markup and numbers.
"""
from __future__ import annotations

import math
from typing import Callable, Optional

from markupsafe import Markup, escape

from app.i18n import MONTHS, fmt_date_short, fmt_month, fmt_num, text

SHORT_MONTHS = {"de": ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"],
                "en": [m[:3] for m in MONTHS["en"]]}


def nice_max(v: float) -> float:
    """Smallest 'round' number >= v (1, 2, 2.5, 5 times a power of ten) for the axis."""
    if v <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(v))
    for f in (1, 2, 2.5, 5, 10):
        if f * exp >= v:
            return f * exp
    return 10 * exp


def compact(v: Optional[float], lang: str) -> str:
    """12.345 stays, 2.400.000 -> '2,4 Mio.' or '2.4M', 1,2 Mrd. for USD."""
    if v is None:
        return "–"
    a = abs(v)
    for size, de, en in ((1e9, " Mrd.", "bn"), (1e6, " Mio.", "M")):
        if a >= size:
            s = f"{v / size:.1f}".rstrip("0").rstrip(".")
            return (s.replace(".", ",") + de) if lang == "de" else (s + en)
    return fmt_num(v, lang)


def x_label(x, mode: str, lang: str, short: bool = True) -> str:
    if mode == "year":
        return str(x.year)
    if mode == "week":
        return fmt_date_short(x, lang)
    if short:
        return f"{SHORT_MONTHS[lang][x.month - 1]} {str(x.year)[2:]}"
    return fmt_month(x, lang)


def _ticks(n: int, want: int = 4) -> list:
    if n <= want:
        return list(range(n))
    step = (n - 1) / (want - 1)
    return sorted({round(i * step) for i in range(want)})


def _grid(top: float, lang: str, fmt: Callable) -> str:
    return "".join(f'<span style="bottom:{p}%"><em>{escape(fmt(top * p / 100, lang))}</em></span>' for p in (100, 50))


def _grid_range(lo: float, hi: float, lang: str, fmt: Callable) -> str:
    """Grid lines at the top, in the middle and -- if the axis does not start at 0 -- at the bottom, with values."""
    marks = [(100, hi), (50, (lo + hi) / 2)] + ([(0, lo)] if lo else [])
    return "".join(f'<span style="bottom:{p}%"><em>{escape(fmt(v, lang))}</em></span>' for p, v in marks)


def _xaxis(points: list, mode: str, lang: str) -> str:
    n = len(points)
    spans = []
    for i in (range(n) if mode == "year" and n <= 8 else _ticks(n)):
        left = 100 * (i + 0.5) / n
        align = "mid" if mode == "year" else "start" if i == 0 else "end" if i == n - 1 else "mid"
        spans.append(f'<span class="{align}" style="left:{left:.2f}%">{escape(x_label(points[i]["x"], mode, lang))}</span>')
    return f'<div class="xaxis" aria-hidden="true">{"".join(spans)}</div>'


def _table(points: list, cols: list, mode: str, lang: str, fmt: Callable) -> str:
    head = "".join(f'<th scope="col" class="n">{escape(lbl)}</th>' for _k, lbl in cols)
    body = "".join(
        f'<tr><th scope="row">{escape(x_label(p["x"], mode, lang, short=False))}</th>'
        + "".join(f'<td class="n">{escape(fmt(p.get(k), lang))}</td>' for k, _l in cols) + "</tr>"
        for p in reversed(points))
    return (f'<details class="chart-data"><summary>{text("chart.table", lang)}</summary>'
            f'<div class="scroll"><table class="data"><thead><tr><th scope="col"></th>{head}</tr></thead>'
            f'<tbody>{body}</tbody></table></div></details>')


def columns(points: list, key: str, lang: str, *, label: str, sub_key: Optional[str] = None,
            sub_label: Optional[str] = None, mode: str = "month", fmt: Callable = compact,
            back: bool = False, aria: str = "", table: bool = True) -> Markup:
    """Columns per point in time. sub_key: a subset shown darker/in another colour inside the column
    (e.g. deaths from violence targeting civilians). back=True: main value as a pale area,
    partial value in front of it (e.g. requirements and funding)."""
    if not points:
        return Markup("")
    top = nice_max(max((p.get(key) or 0) for p in points))
    n = len(points)
    w = 10
    bw = 8 if n <= 40 else 9
    rects = []
    for i, p in enumerate(points):
        v = p.get(key) or 0
        h = 100 * v / top
        x = i * w + (w - bw) / 2
        tip = f"{x_label(p['x'], mode, lang, short=False)}: {label} {fmt(v, lang)}"
        if sub_key:
            tip += f", {sub_label} {fmt(p.get(sub_key), lang)}"
        cls = "bk" if back else "b"
        rects.append(f'<rect class="{cls}" x="{x:.2f}" y="{100 - h:.3f}" width="{bw}" height="{h:.3f}">'
                     f'<title>{escape(tip)}</title></rect>')
        if sub_key and p.get(sub_key):
            sh = 100 * p[sub_key] / top
            rects.append(f'<rect class="{"b" if back else "s"}" x="{x:.2f}" y="{100 - sh:.3f}" width="{bw}" '
                         f'height="{sh:.3f}"><title>{escape(tip)}</title></rect>')
    legend = ""
    if sub_key:
        legend = (f'<p class="legend"><span class="k {"k-back" if back else "k-main"}"></span>{escape(label)}'
                  f'<span class="k {"k-main" if back else "k-sub"}"></span>{escape(sub_label or "")}</p>')
    cols = [(key, label)] + ([(sub_key, sub_label)] if sub_key else [])
    html = (f'<figure class="chart{" paired" if back else ""}">{legend}'
            f'<div class="plot" role="img" aria-label="{escape(aria or label)}">'
            f'<div class="grid" aria-hidden="true">{_grid(top, lang, fmt)}</div>'
            f'<svg viewBox="0 0 {n * w} 100" preserveAspectRatio="none" aria-hidden="true" focusable="false">'
            f'{"".join(rects)}</svg></div>{_xaxis(points, mode, lang)}'
            f'{_table(points, cols, mode, lang, fmt) if table else ""}</figure>')
    return Markup(html)  # nosemgrep: explicit-unescape-with-markup


def line(points: list, key: str, lang: str, *, label: str, mode: str = "month", fmt: Callable = compact,
         aria: str = "", floor: float = 0) -> Markup:
    """Line with area (e.g. a cumulative number or a stock over time). floor: value at the lower edge
    (e.g. 300 ppm for CO2, so that the rise stays visible; the axis is labelled in that case)."""
    pts = [p for p in points if p.get(key) is not None]
    if len(pts) < 2:
        return Markup("")
    top = floor + nice_max(max(p[key] for p in pts) - floor)
    n = len(pts)
    w = 10
    span = (top - floor) or 1
    coords = [(i * w + w / 2, 100 - 100 * (p[key] - floor) / span) for i, p in enumerate(pts)]
    path = "M" + " L".join(f"{x:.2f},{y:.3f}" for x, y in coords)
    area = f"{path} L{coords[-1][0]:.2f},100 L{coords[0][0]:.2f},100 Z"
    last = pts[-1]
    html = (f'<figure class="chart">'
            f'<div class="plot" role="img" aria-label="{escape(aria or label)}">'
            f'<div class="grid" aria-hidden="true">{_grid_range(floor, top, lang, fmt)}</div>'
            f'<svg viewBox="0 0 {n * w} 100" preserveAspectRatio="none" aria-hidden="true" focusable="false">'
            f'<path class="area" d="{area}"/><path class="ln" d="{path}" vector-effect="non-scaling-stroke"/></svg>'
            f'<span class="endlabel" style="bottom:{100 - coords[-1][1]:.1f}%">{escape(fmt(last[key], lang))}</span>'
            f'</div>{_xaxis(pts, mode, lang)}{_table(pts, [(key, label)], mode, lang, fmt)}</figure>')
    return Markup(html)  # nosemgrep: explicit-unescape-with-markup


def hbars(items: list, lang: str, *, key: str = "value", sub_key: Optional[str] = None, label: str = "",
          sub_label: str = "", fmt: Callable = compact, translate: Optional[Callable] = None) -> Markup:
    """Horizontal bars with labels (areas, countries, sectors)."""
    if not items:
        return Markup("")
    top = max((i.get(key) or 0) for i in items) or 1
    lis = []
    for it in items:
        v = it.get(key) or 0
        name = translate(it["label"]) if translate else it["label"]
        sub = ""
        if sub_key and it.get(sub_key):
            sub = f'<span class="s" style="width:{100 * it[sub_key] / top:.1f}%"></span>'
        title = f"{label}: {fmt(v, lang)}" + (f", {sub_label}: {fmt(it.get(sub_key), lang)}" if sub_key else "")
        lis.append(f'<li><span class="l">{escape(name)}</span>'
                   f'<span class="track" title="{escape(title)}"><span class="b" style="width:{100 * v / top:.1f}%"></span>{sub}</span>'
                   f'<span class="v">{escape(fmt(v, lang))}</span></li>')
    legend = ""
    if sub_key:
        legend = (f'<p class="legend"><span class="k k-main"></span>{escape(label)}'
                  f'<span class="k k-sub"></span>{escape(sub_label)}</p>')
    return Markup(f'{legend}<ul class="hbars">{"".join(lis)}</ul>')  # nosemgrep: explicit-unescape-with-markup


def deg(v, lang: str, digits: int = 2) -> str:
    """Temperature anomaly with sign: +1,17 °C or +1.17°C."""
    if v is None:
        return "–"
    s = f"{v:+.{digits}f}".replace("-", "−")
    return (s.replace(".", ",") + " °C") if lang == "de" else (s + "°C")


def deg1(v, lang: str) -> str:
    return deg(v, lang, 1)


def diverging(points: list, key: str, lang: str, *, label: str, aria: str = "", fmt: Callable = deg,
              step: float = 0.25, ref: Optional[float] = None, ref_label: str = "") -> Markup:
    """Anomaly per year as columns above or below the zero line. Colour by strength in fixed steps
    (step, 0.25 °C for temperature), so that the same anomaly looks the same in every excerpt."""
    pts = [p for p in points if p.get(key) is not None]
    if not pts:
        return Markup("")
    # Axis in steps of step*2 (0.5 °C for temperature), so that no space is wasted
    unit = 2 * step
    vals = [p[key] for p in pts]
    hi = max(0.0, math.ceil(max(vals) / unit - 1e-9) * unit)
    if ref is not None and hi <= ref + 1e-9:
        hi = (math.floor(ref / unit + 1e-9) + 1) * unit        # room above the reference line for its label
    lo = min(0.0, math.floor(min(vals) / unit + 1e-9) * unit)
    if hi - lo < 1e-9:
        hi = unit
    span = hi - lo
    zero = 100 * hi / span                  # distance of the zero line from the top edge in %
    n = len(pts)
    w = 10
    rects = []
    for i, p in enumerate(pts):
        v = p[key]
        h = 100 * abs(v) / span
        y = zero - h if v >= 0 else zero
        lvl = min(4, int(abs(v) / step)) if step else 0
        cls = f"{'w' if v >= 0 else 'c'}{lvl}"
        tip = f"{x_label(p['x'], 'year', lang)}: {fmt(v, lang)}"
        rects.append(f'<rect class="{cls}" x="{i * w + .5:.2f}" y="{y:.3f}" width="{w - 1}" height="{max(h, .4):.3f}">'
                     f'<title>{escape(tip)}</title></rect>')
    zero_label = "0 °C" if lang == "de" else "0°C"
    marks = [(100, hi), (100 - zero, 0.0)] + ([(0, lo)] if lo < 0 else [])
    grid = "".join(f'<span style="bottom:{b:.2f}%"><em>{escape(zero_label if v == 0 else fmt(v, lang))}</em></span>'
                   for b, v in marks)
    refline = ""
    if ref is not None:
        rb = 100 * (ref - lo) / span
        refline = (f'<span class="ref" style="bottom:{rb:.2f}%" aria-hidden="true">'
                   f'<em>{escape(ref_label or fmt(ref, lang))}</em></span>')
    html = (f'<figure class="chart diverging">'
            f'<div class="plot" role="img" aria-label="{escape(aria or label)}">'
            f'<div class="grid" aria-hidden="true">{grid}</div>'
            f'<svg viewBox="0 0 {n * w} 100" preserveAspectRatio="none" aria-hidden="true" focusable="false">'
            f'{"".join(rects)}</svg>{refline}</div>{_xaxis(pts, "year", lang)}'
            f'{_table(pts, [(key, label)], "year", lang, fmt)}</figure>')
    return Markup(html)  # nosemgrep: explicit-unescape-with-markup


def decimal(v, lang: str, digits: int = 1) -> str:
    if v is None:
        return "–"
    s = f"{v:,.{digits}f}"
    return s.replace(",", "\u2009").replace(".", ",").replace("\u2009", ".") if lang == "de" else s


def _unit(v, lang: str, unit_de: str, unit_en: str, digits: int = 1) -> str:
    if v is None:
        return "–"
    d = 0 if abs(v - round(v)) < 1e-9 else digits
    return f"{decimal(v, lang, d)} {unit_de if lang == 'de' else unit_en}"


def ppm(v, lang: str) -> str:
    return _unit(v, lang, "ppm", "ppm")


def mkm2(v, lang: str) -> str:
    return _unit(v, lang, "Mio. km²", "million km²", 2)


IPC_PHASES = ("1", "2", "3", "4", "5")


def ipc_bar(phases: dict, lang: str) -> Markup:
    """One bar, split by IPC phases (colours of the IPC convention)."""
    total = sum(phases.get(p) or 0 for p in IPC_PHASES)
    if not total:
        return Markup("")
    segs, keys = [], []
    for p in IPC_PHASES:
        v = phases.get(p) or 0
        name = text(f"ipc.{p}", lang)
        share = 100 * v / total
        if v:
            segs.append(f'<span class="p{p}" style="flex-grow:{v:.0f}" title="{escape(name)}: {escape(compact(v, lang))}"></span>')
        keys.append(f'<li><span class="k p{p}"></span><span class="l"><b>{p}</b> {escape(name)}</span>'
                    f'<span class="v">{escape(compact(v, lang))}</span>'
                    f'<span class="pc">{round(share)}{" %" if lang == "de" else "%"}</span></li>')
    aria = ", ".join(f"{text(f'ipc.{p}', lang)} {compact(phases.get(p) or 0, lang)}" for p in IPC_PHASES)
    # nosemgrep: explicit-unescape-with-markup
    return Markup(f'<div class="ipc" role="img" aria-label="{escape(aria)}">{"".join(segs)}</div>'
                  f'<ul class="ipc-key">{"".join(keys)}</ul>')


def pct(v, lang: str) -> str:
    if v is None:
        return "–"
    return f"{v:.0f} %" if lang == "de" else f"{v:.0f}%"


def usd(v, lang: str) -> str:
    if v is None:
        return "–"
    return f"{compact(v, lang)} $" if lang == "de" else f"${compact(v, lang)}"


def install(templates) -> None:
    from jinja2 import pass_context
    from app.i18n import lang_of

    def _l(ctx):
        return lang_of(ctx.get("request"))

    @pass_context
    def chart_columns(ctx, points, key, **kw):
        return columns(points, key, _l(ctx), **kw)

    @pass_context
    def chart_line(ctx, points, key, **kw):
        return line(points, key, _l(ctx), **kw)

    @pass_context
    def chart_hbars(ctx, items, **kw):
        return hbars(items, _l(ctx), **kw)

    @pass_context
    def chart_ipc(ctx, phases):
        return ipc_bar(phases, _l(ctx))

    @pass_context
    def big(ctx, v):
        return compact(v, _l(ctx))

    @pass_context
    def money(ctx, v):
        return usd(v, _l(ctx))

    @pass_context
    def chart_diverging(ctx, points, key, **kw):
        return diverging(points, key, _l(ctx), **kw)

    @pass_context
    def fmt_deg_ctx(ctx, v, digits=2):
        return deg(v, _l(ctx), digits)

    @pass_context
    def fmt_dec_ctx(ctx, v, digits=1):
        return decimal(v, _l(ctx), digits)

    templates.env.globals.update(chart_diverging=chart_diverging, degc=fmt_deg_ctx, dec=fmt_dec_ctx,
                                 fmt_deg=deg, fmt_deg1=deg1, fmt_dec=decimal,
                                 fmt_ppm=ppm, fmt_mkm2=mkm2)
    templates.env.globals.update(chart_columns=chart_columns, chart_line=chart_line, chart_hbars=chart_hbars,
                                 chart_ipc=chart_ipc, big=big, money=money, fmt_usd=usd, fmt_compact=compact)
