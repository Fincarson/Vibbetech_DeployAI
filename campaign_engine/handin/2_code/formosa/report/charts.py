"""House style for every chart in Parts 2 to 6. Each helper returns a matplotlib Figure for ctx.write_png.

bar_chart(labels, values, title, unit, footnote, accent=None, horizontal=False, log=False)
stacked_bar_chart(labels, series, title, unit, footnote, accent_names=())
line_chart(x_labels, series, title, unit, footnote, bands=None, marks=None)
grouped_bar_chart(labels, series, title, unit, footnote, errors=None, ref_line=None)
range_chart(labels, lows, bases, highs, title, unit, footnote): one horizontal bar per label from low to high, the base marked
tornado_chart(labels, value_at_low, value_at_high, base_value, title, unit, footnote): horizontal bars around the base,
    one per input, sorted by swing (largest on top)
timeline_chart(events, title, unit, footnote): one marker per (day, label, accent) on a line of days
The title states the takeaway in one sentence; numbers are printed on the bars; greys plus one accent colour
for the point; the unit sits in the axis label; the footnote names the source and the row or customer count.
Fixed size; dpi is fixed by formosa.core.io.write_png.
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

GREY = "#9a9a9a"
DARK = "#4d4d4d"
LIGHT = "#d9d9d9"
ACCENT = "#1f5f8b"
TEXT = "#222222"
FIGSIZE = (10, 5.5)
FONT = {"family": "DejaVu Sans"}


def _top(title: str) -> float:
    """Top margin: a title longer than about one line wraps onto two and needs more room."""
    return 0.9 if len(title) <= 95 else 0.84


def _fmt(value) -> str:
    if isinstance(value, float) and not value.is_integer():
        return "%.1f" % value
    return "{:,}".format(int(round(value)))


def _plain(text: str) -> str:
    """Stop matplotlib reading a pair of dollar signs (NT$ twice) as maths."""
    return str(text).replace("$", "\\$")


def _style(ax, title, unit, footnote, fig, horizontal):
    title, unit, footnote = _plain(title), _plain(unit), _plain(footnote)
    ax.set_title(title, loc="left", fontsize=13, color=TEXT, pad=14, wrap=True)
    if horizontal:
        ax.set_xlabel(unit, color=DARK)
        ax.xaxis.grid(True, color=LIGHT, linewidth=0.8)
    else:
        ax.set_ylabel(unit, color=DARK)
        ax.yaxis.grid(True, color=LIGHT, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(LIGHT)
    ax.tick_params(colors=DARK)
    fig.text(0.01, 0.01, footnote, fontsize=8, color=DARK, ha="left", va="bottom")


def bar_chart(labels, values, title, unit, footnote, accent=None, horizontal=False, log=False, figsize=None,
              left_margin=None):
    """One bar per label; `accent` is a list of booleans marking the bars drawn in the accent colour."""
    accent = list(accent) if accent is not None else [False] * len(labels)
    colours = [ACCENT if a else GREY for a in accent]
    fig, ax = plt.subplots(figsize=figsize or FIGSIZE)
    plt.rc("font", **FONT)
    if horizontal:
        bars = ax.barh(list(labels), list(values), color=colours)
        ax.invert_yaxis()
        if log:
            ax.set_xscale("log")
        for bar, value in zip(bars, values):
            ax.text(bar.get_width(), bar.get_y() + bar.get_height() / 2, " " + _fmt(value), va="center", ha="left",
                    fontsize=8, color=TEXT)
    else:
        bars = ax.bar(list(labels), list(values), color=colours)
        if log:
            ax.set_yscale("log")
        for bar, value in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height(), _fmt(value), va="bottom", ha="center",
                    fontsize=9, color=TEXT)
    _style(ax, title, unit, footnote, fig, horizontal)
    fig.subplots_adjust(left=left_margin or (0.2 if horizontal else 0.09), right=0.97, top=_top(title), bottom=0.12)
    return fig


def stacked_bar_chart(labels, series, title, unit, footnote, accent_names=(), figsize=None):
    """`series` maps a name to a list of values (one per label); names in accent_names use the accent colour."""
    fig, ax = plt.subplots(figsize=figsize or FIGSIZE)
    plt.rc("font", **FONT)
    bottom = [0] * len(labels)
    bars = None
    for name, values in series.items():
        colour = ACCENT if name in accent_names else GREY
        bars = ax.bar(list(labels), list(values), bottom=bottom, color=colour, label=name)
        bottom = [b + v for b, v in zip(bottom, values)]
    # one label above each bar: every segment on its own line, so nothing overlaps
    for i, bar in enumerate(bars):
        lines = ["%s %s" % (_fmt(values[i]), name) for name, values in series.items() if values[i]]
        ax.text(bar.get_x() + bar.get_width() / 2, bottom[i], "\n".join(reversed(lines)), va="bottom", ha="center",
                fontsize=8, color=TEXT, linespacing=1.4)
    ax.legend(frameon=False, fontsize=9)
    _style(ax, title, unit, footnote, fig, False)
    fig.subplots_adjust(left=0.09, right=0.97, top=0.9, bottom=0.12)
    return fig


PALETTE = [ACCENT, GREY, DARK, "#7fa6c4", "#bfbfbf", "#2d2d2d"]


def line_chart(x_labels, series, title, unit, footnote, bands=None, marks=None, figsize=None, value_labels=True,
               label_series=None):
    """`series` maps a name to a list of values (one per x label); `bands` maps a name to (lows, highs) drawn as a
    shaded 95% band; `marks` is a list of x labels drawn with a dotted vertical line (for example a month to note).
    The first series takes the accent colour; `label_series` limits the printed numbers to the named series."""
    fig, ax = plt.subplots(figsize=figsize or FIGSIZE)
    plt.rc("font", **FONT)
    x = list(range(len(x_labels)))
    for i, (name, values) in enumerate(series.items()):
        colour = PALETTE[i % len(PALETTE)]
        ax.plot(x, list(values), color=colour, marker="o", linewidth=2, label=name)
        if bands and name in bands:
            lows, highs = bands[name]
            ax.fill_between(x, list(lows), list(highs), color=colour, alpha=0.12, linewidth=0)
        if value_labels and (label_series is None or name in label_series):
            for xi, value in zip(x, values):
                if value is not None and value == value:
                    ax.text(xi, value, " " + _fmt_small(value), fontsize=8, color=TEXT, va="bottom", ha="left")
    for mark in marks or []:
        if mark in x_labels:
            ax.axvline(x_labels.index(mark), color=DARK, linestyle=":", linewidth=1)
    ax.set_xticks(x)
    ax.set_xticklabels(list(x_labels))
    ax.legend(frameon=False, fontsize=9)
    _style(ax, title, unit, footnote, fig, False)
    fig.subplots_adjust(left=0.09, right=0.97, top=_top(title), bottom=0.12)
    return fig


def grouped_bar_chart(labels, series, title, unit, footnote, errors=None, ref_line=None, figsize=None,
                      accent_names=None):
    """`series` maps a name to a list of values (one per label); `errors` maps a name to (lows, highs) drawn as
    error bars (absolute values, not offsets); `ref_line` is (value, text) drawn as a dashed horizontal line.
    By default the first series takes the accent colour; `accent_names` chooses instead."""
    fig, ax = plt.subplots(figsize=figsize or FIGSIZE)
    plt.rc("font", **FONT)
    n_series = max(1, len(series))
    width = 0.8 / n_series
    x = list(range(len(labels)))
    for i, (name, values) in enumerate(series.items()):
        if accent_names is None:
            colour = PALETTE[i % len(PALETTE)]
        else:
            colour = ACCENT if name in accent_names else GREY
        offsets = [xi - 0.4 + width * (i + 0.5) for xi in x]
        values = [0 if v is None or v != v else v for v in values]
        bars = ax.bar(offsets, values, width=width * 0.95, color=colour, label=name)
        if errors and name in errors:
            lows, highs = errors[name]
            lower = [max(0.0, v - lo) if lo == lo else 0 for v, lo in zip(values, lows)]
            upper = [max(0.0, hi - v) if hi == hi else 0 for v, hi in zip(values, highs)]
            ax.errorbar(offsets, values, yerr=[lower, upper], fmt="none", ecolor=DARK, elinewidth=1, capsize=3)
        for bar, value in zip(bars, values):
            top = bar.get_height()
            ax.text(bar.get_x() + bar.get_width() / 2, top, _fmt_small(value), va="bottom", ha="center", fontsize=8,
                    color=TEXT)
    if ref_line is not None:
        value, text = ref_line
        ax.axhline(value, color=DARK, linestyle="--", linewidth=1)
        ax.text(len(labels) - 0.5, value, text, fontsize=8, color=DARK, va="bottom", ha="right")
    ax.set_xticks(x)
    ax.set_xticklabels(list(labels))
    if len(series) > 1:
        ax.legend(frameon=False, fontsize=9)
    _style(ax, title, unit, footnote, fig, False)
    fig.subplots_adjust(left=0.09, right=0.97, top=_top(title), bottom=0.12)
    return fig


def _fmt_small(value) -> str:
    """Numbers on line charts and grouped bars: two decimals under 10, one under 100, else whole."""
    value = float(value)
    if abs(value) < 10:
        return "%.2f" % value
    if abs(value) < 100:
        return "%.1f" % value
    return "{:,}".format(int(round(value)))


def _fmt_signed(value) -> str:
    value = float(value)
    text = "{:,}".format(int(round(abs(value))))
    return ("-" + text) if value < 0 else text


def range_chart(labels, lows, bases, highs, title, unit, footnote, figsize=None, left_margin=None):
    """One horizontal bar per label spanning low to high, with the base marked and all three numbers printed."""
    fig, ax = plt.subplots(figsize=figsize or FIGSIZE)
    plt.rc("font", **FONT)
    y = list(range(len(labels)))
    lows, bases, highs = [float(v) for v in lows], [float(v) for v in bases], [float(v) for v in highs]
    ax.barh(y, [h - lo for lo, h in zip(lows, highs)], left=lows, color=LIGHT, height=0.5)
    ax.scatter(bases, y, color=ACCENT, zorder=3, s=60)
    span = max(abs(v) for v in lows + highs) or 1.0
    for yi, lo, base, hi in zip(y, lows, bases, highs):
        ax.text(lo, yi + 0.36, "low " + _fmt_signed(lo), fontsize=8, color=DARK, ha="left", va="bottom")
        ax.text(hi, yi - 0.36, "high " + _fmt_signed(hi), fontsize=8, color=DARK, ha="right", va="top")
        ax.text(base, yi + 0.1, " base " + _fmt_signed(base), fontsize=8, color=ACCENT, ha="left", va="bottom")
    ax.set_yticks(y)
    ax.set_yticklabels(list(labels))
    ax.invert_yaxis()
    ax.axvline(0, color=DARK, linewidth=1)
    ax.set_xlim(min(lows) - 0.08 * span, max(highs) + 0.3 * span)
    _style(ax, title, unit, footnote, fig, True)
    fig.subplots_adjust(left=left_margin or 0.28, right=0.97, top=_top(title), bottom=0.12)
    return fig


def timeline_chart(events, title, unit, footnote, figsize=None):
    """`events`: list of (day, label, accent); a horizontal line of days with one marker per event, labels alternating above and below."""
    fig, ax = plt.subplots(figsize=figsize or FIGSIZE)
    plt.rc("font", **FONT)
    days = [float(d) for d, _, _ in events]
    ax.hlines(0, min(days) - 2, max(days) + 2, color=LIGHT, linewidth=3)
    for i, (day, label, accent) in enumerate(events):
        colour = ACCENT if accent else DARK
        ax.plot([day], [0], marker="o", color=colour, markersize=9 if accent else 6)
        y = 0.6 if i % 2 == 0 else -0.6
        ax.vlines(day, 0, y * 0.75, color=colour, linewidth=1)
        ax.text(day, y, _plain(label), ha="center", va="bottom" if y > 0 else "top", fontsize=8, color=colour, wrap=True)
    ax.set_ylim(-1.6, 1.6)
    ax.set_yticks([])
    ax.set_xlim(min(days) - 3, max(days) + 3)
    ax.set_xlabel(_plain(unit), color=DARK)
    ax.set_title(_plain(title), loc="left", fontsize=13, color=TEXT, pad=14, wrap=True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color(LIGHT)
    ax.tick_params(colors=DARK)
    fig.text(0.01, 0.01, _plain(footnote), fontsize=8, color=DARK, ha="left", va="bottom")
    fig.subplots_adjust(left=0.04, right=0.98, top=_top(title), bottom=0.16)
    return fig


def tornado_chart(labels, value_at_low, value_at_high, base_value, title, unit, footnote, figsize=None, left_margin=None):
    """Horizontal bars from the value at each input's low to its value at the high, around the base; largest swing on top."""
    rows = sorted(zip(labels, value_at_low, value_at_high), key=lambda r: -abs(float(r[2]) - float(r[1])))
    fig, ax = plt.subplots(figsize=figsize or FIGSIZE)
    plt.rc("font", **FONT)
    y = list(range(len(rows)))
    base_value = float(base_value)
    for yi, (label, lo, hi) in zip(y, rows):
        lo, hi = float(lo), float(hi)
        left, right = min(lo, hi), max(lo, hi)
        ax.barh(yi, right - left, left=left, color=GREY if abs(hi - lo) < abs(rows[0][2] - rows[0][1]) else ACCENT, height=0.6)
        ax.text(left, yi, _fmt_signed(left) + " ", fontsize=8, color=TEXT, ha="right", va="center")
        ax.text(right, yi, " " + _fmt_signed(right), fontsize=8, color=TEXT, ha="left", va="center")
    ax.axvline(base_value, color=DARK, linestyle="--", linewidth=1)
    ax.text(base_value, -0.7, " base " + _fmt_signed(base_value), fontsize=8, color=DARK, ha="left", va="bottom")
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows])
    ax.invert_yaxis()
    values = [float(v) for r in rows for v in r[1:]] + [base_value]
    span = (max(values) - min(values)) or 1.0
    ax.set_xlim(min(values) - 0.22 * span, max(values) + 0.22 * span)
    _style(ax, title, unit, footnote, fig, True)
    fig.subplots_adjust(left=left_margin or 0.34, right=0.97, top=_top(title), bottom=0.12)
    return fig
