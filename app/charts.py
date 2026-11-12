"""Diagramme als HTML + Inline-SVG, serverseitig erzeugt: kein JavaScript, keine Bibliothek.

Farben kommen aus CSS-Variablen (--c = Farbe des Konflikts, --harm, --rule), damit Hell/Dunkel und die
Konfliktfarbe ohne Sonderfall greifen. Die Balken liegen in einem SVG ohne Text (preserveAspectRatio=none,
skaliert auf jede Breite); Achsenbeschriftungen sind HTML und bleiben auf dem Handy lesbar.
Jedes Diagramm hat eine Wertetabelle zum Aufklappen (Barrierefreiheit, Nachpruefbarkeit).
"""
from __future__ import annotations

import math
from typing import Callable, Optional

from markupsafe import Markup, escape

from app.i18n import MONTHS, fmt_date_short, fmt_month, fmt_num, text

SHORT_MONTHS = {"de": ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"],
                "en": [m[:3] for m in MONTHS["en"]]}


def nice_max(v: float) -> float:
    """Kleinste 'runde' Zahl >= v (1, 2, 2.5, 5 mal Zehnerpotenz) fuer die Achse."""
    if v <= 0:
        return 1
    exp = 10 ** math.floor(math.log10(v))
    for f in (1, 2, 2.5, 5, 10):
        if f * exp >= v:
            return f * exp
    return 10 * exp


def compact(v: Optional[float], lang: str) -> str:
    """12.345 bleibt, 2.400.000 -> '2,4 Mio.' bzw. '2.4M', 1,2 Mrd. bei USD."""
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
    """Saeulen je Zeitpunkt. sub_key: Teilmenge, die in der Saeule dunkler/andersfarbig liegt
    (z. B. Tote durch gezielte Gewalt gegen Zivilisten). back=True: Hauptwert als blasse Flaeche,
    Teilwert davor (z. B. Bedarf und Finanzierung)."""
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
    return Markup(html)


def line(points: list, key: str, lang: str, *, label: str, mode: str = "month", fmt: Callable = compact,
         aria: str = "") -> Markup:
    """Linie mit Flaeche (z. B. kumulierte Zahl oder Bestand ueber die Zeit)."""
    pts = [p for p in points if p.get(key) is not None]
    if len(pts) < 2:
        return Markup("")
    top = nice_max(max(p[key] for p in pts))
    n = len(pts)
    w = 10
    coords = [(i * w + w / 2, 100 - 100 * p[key] / top) for i, p in enumerate(pts)]
    path = "M" + " L".join(f"{x:.2f},{y:.3f}" for x, y in coords)
    area = f"{path} L{coords[-1][0]:.2f},100 L{coords[0][0]:.2f},100 Z"
    last = pts[-1]
    html = (f'<figure class="chart">'
            f'<div class="plot" role="img" aria-label="{escape(aria or label)}">'
            f'<div class="grid" aria-hidden="true">{_grid(top, lang, fmt)}</div>'
            f'<svg viewBox="0 0 {n * w} 100" preserveAspectRatio="none" aria-hidden="true" focusable="false">'
            f'<path class="area" d="{area}"/><path class="ln" d="{path}" vector-effect="non-scaling-stroke"/></svg>'
            f'<span class="endlabel" style="bottom:{100 - coords[-1][1]:.1f}%">{escape(fmt(last[key], lang))}</span>'
            f'</div>{_xaxis(pts, mode, lang)}{_table(pts, [(key, label)], mode, lang, fmt)}</figure>')
    return Markup(html)


def hbars(items: list, lang: str, *, key: str = "value", sub_key: Optional[str] = None, label: str = "",
          sub_label: str = "", fmt: Callable = compact, translate: Optional[Callable] = None) -> Markup:
    """Waagerechte Balken mit Beschriftung (Gebiete, Laender, Sektoren)."""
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
    return Markup(f'{legend}<ul class="hbars">{"".join(lis)}</ul>')


IPC_PHASES = ("1", "2", "3", "4", "5")


def ipc_bar(phases: dict, lang: str) -> Markup:
    """Ein Balken, aufgeteilt nach IPC-Phasen (Farben der IPC-Konvention)."""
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

    templates.env.globals.update(chart_columns=chart_columns, chart_line=chart_line, chart_hbars=chart_hbars,
                                 chart_ipc=chart_ipc, big=big, money=money, fmt_usd=usd, fmt_compact=compact)
