"""Helpers for saving a day's chart and rebuilding the project index.

    from publish import save_day
    save_day(chart, __file__, meta)

`save_day` writes chart.html (interactive), chart.png (thumbnail) and
meta.json next to the calling chart.py, then rebuilds days.json and the
progress table in README.md.

Run `python publish.py` on its own to rebuild the index only.
"""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DAYS = ROOT / "days"
REPO_URL = "https://github.com/bruhclient123/100-days-of-data"
PAGES_URL = "https://bruhclient123.github.io/100-days-of-data"

REQUIRED = ["day", "date", "title", "summary", "dataset", "chart_type", "skills"]


def save_day(chart, chart_py: str, meta: dict) -> None:
    missing = [k for k in REQUIRED if k not in meta]
    if missing:
        raise ValueError(f"meta is missing: {missing}")
    folder = Path(chart_py).resolve().parent
    chart.save(folder / "chart.html")
    chart.save(folder / "chart.png", scale_factor=2)
    (folder / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    rebuild_index()


PLOTLY_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Day {day:03d} · {title}</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<script src="../../assets/plotly.min.js"></script>
<style>
  body {{ margin:0; background:#0b0f17; color:#e5e7eb; font-family:Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }}
  #wrap {{ max-width:1100px; margin:0 auto; padding:24px 16px 32px; background:#0b0f17; }}
  h1 {{ font-size:22px; font-weight:700; margin:0 0 6px; }}
  .sub {{ color:#94a3b8; font-size:14px; line-height:1.5; margin:0 0 14px; }}
  .sub b {{ color:#e5e7eb; }}
  .fig {{ width:100%; margin-bottom:14px; }}
  .foot {{ color:#94a3b8; font-size:12px; margin-top:8px; line-height:1.5; }}
  .foot a {{ color:#94a3b8; }}
</style>
</head>
<body>
<div id="wrap">
<h1>{title}</h1>
<p class="sub">{subtitle}</p>
{figures}
<div class="foot">{footer}</div>
</div>
</body>
</html>
"""


def save_plotly_day(figs, script: str, meta: dict, subtitle: str = "", footer: str = "",
                    heights: list[int] | None = None) -> None:
    """Plotly days: write chart.html (one or more Plotly figures on a themed page, using the
    local assets/plotly.min.js), chart.png (Playwright screenshot), meta.json, and rebuild the index.

    `figs` is a figure or a list of figures, stacked top to bottom.
    """
    import plotly.io as pio

    missing = [k for k in REQUIRED if k not in meta]
    if missing:
        raise ValueError(f"meta is missing: {missing}")
    figs = figs if isinstance(figs, (list, tuple)) else [figs]
    folder = Path(script).resolve().parent
    parts = []
    for i, fig in enumerate(figs):
        h = (heights or [None] * len(figs))[i] or fig.layout.height or 560
        parts.append(f'<div class="fig" style="height:{h}px">' + pio.to_html(
            fig, full_html=False, include_plotlyjs=False, div_id=f"fig{i}", default_width="100%", auto_play=False,
            default_height=f"{h}px", config={"responsive": True, "displaylogo": False}) + "</div>")
    html = PLOTLY_PAGE.format(day=meta["day"], title=meta["title"], subtitle=subtitle,
                              figures="\n".join(parts), footer=footer)
    (folder / "chart.html").write_text(html)
    _screenshot(folder / "chart.html", folder / "chart.png")
    (folder / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n")
    rebuild_index()


def _screenshot(html: Path, png: Path) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 900}, device_scale_factor=2)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(html.as_uri())
        page.wait_for_function("window.Plotly && document.querySelectorAll('.js-plotly-plot .main-svg').length > 0")
        page.wait_for_timeout(1500)
        page.locator("#wrap").screenshot(path=str(png))
        browser.close()
        if errors:
            raise RuntimeError(f"page errors: {errors}")


def rebuild_index() -> list[dict]:
    entries = []
    for meta_file in sorted(DAYS.glob("day-*/meta.json")):
        meta = json.loads(meta_file.read_text())
        slug = meta_file.parent.name
        meta["slug"] = slug
        meta["chart_url"] = f"{PAGES_URL}/days/{slug}/chart.html"
        meta["thumb_url"] = f"{PAGES_URL}/days/{slug}/chart.png"
        meta["code_url"] = f"{REPO_URL}/tree/main/days/{slug}"
        entries.append(meta)
    entries.sort(key=lambda m: m["day"], reverse=True)
    (ROOT / "days.json").write_text(json.dumps(entries, indent=2) + "\n")
    _update_readme(entries)
    _update_tracks(entries)
    return entries


def _update_readme(entries: list[dict]) -> None:
    readme = ROOT / "README.md"
    text = readme.read_text()
    rows = ["| Day | Date | Project | Chart type | Live |", "|---|---|---|---|---|"]
    for m in entries:
        rows.append(
            f"| {m['day']:03d} | {m['date']} | [{m['title']}](days/{m['slug']}) "
            f"| {m['chart_type']} | [open ↗]({m['chart_url']}) |"
        )
    table = "\n".join(rows)
    text = re.sub(
        r"<!-- PROGRESS:START -->.*<!-- PROGRESS:END -->",
        f"<!-- PROGRESS:START -->\n**{len(entries)} / 100 days complete**\n\n{table}\n<!-- PROGRESS:END -->",
        text,
        flags=re.S,
    )
    readme.write_text(text)


def _update_tracks(entries: list[dict]) -> None:
    """Rebuild tracks.json (for the gallery filters) and the README specializations table."""
    from tracks import TRACKS

    counts = {k: [m for m in entries if k in m.get("tracks", [])] for k in TRACKS}
    (ROOT / "tracks.json").write_text(json.dumps(
        [{"id": k, **v, "days": [m["day"] for m in counts[k]]} for k, v in TRACKS.items()], indent=2) + "\n")
    rows = ["| Track | What internship postings ask for | Roles it lines up with | Days so far |", "|---|---|---|---|"]
    for k, v in TRACKS.items():
        days = sorted(counts[k], key=lambda m: m["day"])
        links = ", ".join(f"[{m['day']:03d}](days/{m['slug']})" for m in days) or "coming soon"
        rows.append(f"| **{v['name']}** | {v['asks']} | {v['seen_in']} | {links} |")
    readme = ROOT / "README.md"
    text = readme.read_text()
    block = "<!-- TRACKS:START -->\n" + "\n".join(rows) + "\n<!-- TRACKS:END -->"
    if "<!-- TRACKS:START -->" in text:
        text = re.sub(r"<!-- TRACKS:START -->.*<!-- TRACKS:END -->", block, text, flags=re.S)
    else:
        intro = ("## Specializations\n\nEvery day is tagged with one or more specialization tracks. The tracks follow the skills "
                 "that data science and data analyst internship postings ask for, so the project builds toward those roles "
                 "and not only toward charts.\n\n")
        text = text.replace("## Progress", intro + block + "\n\n## Progress", 1)
    readme.write_text(text)


if __name__ == "__main__":
    print(f"Indexed {len(rebuild_index())} days")
