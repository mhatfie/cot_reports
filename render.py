"""Render weekly COT data into static HTML reports and an archive index.

All presentation lives in templates/ (Jinja2). This module's job is to compute
the derived display values (deltas, shares, colors, badges) and hand a clean
context to the template. Keeping computation here and markup in the templates is
the standard separation-of-concerns split.
"""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import Contract
from .fetch import WeeklyReport

TEMPLATE_DIR = Path(__file__).parent / "templates"


def _signed(value: object) -> str:
    if value is None:
        return "—"
    n = int(value)
    return f"{n:+,}"


def _comma(value: object) -> str:
    if value is None:
        return "—"
    return f"{int(value):,}"


def _make_env() -> Environment:
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    env.filters["signed"] = _signed
    env.filters["comma"] = _comma
    return env


def _net_style(net: int) -> tuple[str, str, str]:
    """Return (word, badge_class, color) for a net position."""
    if net > 0:
        return "long", "bs", "var(--green)"
    if net < 0:
        return "short", "bd", "var(--red)"
    return "flat", "bn", "var(--text)"


class Renderer:
    def __init__(self, output_dir: Path) -> None:
        self.output_dir = Path(output_dir)
        self.reports_dir = self.output_dir / "reports"
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.env = _make_env()

    def render_report(
        self, contract: Contract, series: list[WeeklyReport]
    ) -> Path:
        """Render one pair's report from its full history; return the file path."""
        if not series:
            raise ValueError(f"No data to render for {contract.slug}")

        latest = series[-1]
        prev = series[-2] if len(series) >= 2 else None

        delta = (latest.nc_net - prev.nc_net) if prev else None
        delta_long = (latest.nc_long - prev.nc_long) if prev else None
        delta_short = (latest.nc_short - prev.nc_short) if prev else None

        net_word, net_badge_class, net_color = _net_style(latest.nc_net)
        delta_color = "var(--text2)"
        delta_arrow = ""
        if delta is not None:
            delta_arrow = "▲" if delta >= 0 else "▼"
            delta_color = "var(--green)" if delta >= 0 else "var(--red)"

        # Long/short split for the bar (of the two gross sides only).
        gross = latest.nc_long + latest.nc_short
        long_share = round(100.0 * latest.nc_long / gross, 1) if gross else 50.0
        short_share = round(100.0 - long_share, 1)

        # Recent table rows (last 6 weeks) with per-row week-over-week net change.
        recent = series[-6:]
        recent_rows = []
        for i, r in enumerate(recent):
            if i == 0:
                # only compute chg if there is a predecessor in the full series
                idx = series.index(r)
                chg = (r.nc_net - series[idx - 1].nc_net) if idx > 0 else None
            else:
                chg = r.nc_net - recent[i - 1].nc_net
            recent_rows.append(
                {"date": r.report_date, "long": r.nc_long, "short": r.nc_short,
                 "net": r.nc_net, "chg": chg}
            )

        chart_labels = [r.report_date for r in series]
        chart_values = [r.nc_net for r in series]

        ctx = {
            "pair": contract.display_pair,
            "futures_label": contract.futures_label,
            "cftc_code": contract.cftc_code,
            "contract_size": contract.contract_size,
            "inverted": contract.inverted,
            "net_note": contract.net_note,
            "latest": latest,
            "prev": prev,
            "delta": delta,
            "delta_long": delta_long,
            "delta_short": delta_short,
            "net_word": net_word,
            "net_badge_class": net_badge_class,
            "net_color": net_color,
            "delta_color": delta_color,
            "delta_arrow": delta_arrow,
            "long_share": long_share,
            "short_share": short_share,
            "recent_rows": recent_rows,
            "chart_labels": chart_labels,
            "chart_values": chart_values,
            "generated_on": dt.date.today().isoformat(),
        }

        html = self.env.get_template("report.html.j2").render(**ctx)
        path = self.reports_dir / f"{contract.slug}-{latest.report_date}.html"
        path.write_text(html, encoding="utf-8")
        return path

    def render_index(
        self,
        contracts: list[Contract],
        histories: dict[str, list[WeeklyReport]],
    ) -> Path:
        """Build the archive index from all report files on disk.

        Groups by report date (newest first) so each week shows both pairs.
        """
        # Collect every (date, contract) that has a rendered report file.
        weeks: dict[str, list[dict]] = {}
        by_code = {c.cftc_code: c for c in contracts}

        for slug, series in histories.items():
            contract = next(c for c in contracts if c.slug == slug)
            for r in series:
                report_file = self.reports_dir / f"{slug}-{r.report_date}.html"
                if not report_file.exists():
                    continue
                net_word, badge_class, _ = _net_style(r.nc_net)
                weeks.setdefault(r.report_date, []).append({
                    "pair": contract.display_pair,
                    "href": f"reports/{slug}-{r.report_date}.html",
                    "badge_class": badge_class,
                    "net_word": net_word,
                    "net": _signed(r.nc_net),
                    "long": _comma(r.nc_long),
                    "short": _comma(r.nc_short),
                    "oi": _comma(r.open_interest),
                    "chg": None,
                })

        week_list = [
            {"date": date, "cards": cards}
            for date, cards in sorted(weeks.items(), reverse=True)
        ]

        ctx = {
            "weeks": week_list,
            "contracts": contracts,
            "generated_on": dt.date.today().isoformat(),
        }
        html = self.env.get_template("index.html.j2").render(**ctx)
        path = self.output_dir / "index.html"
        path.write_text(html, encoding="utf-8")
        return path
