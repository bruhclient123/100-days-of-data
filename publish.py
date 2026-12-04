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


if __name__ == "__main__":
    print(f"Indexed {len(rebuild_index())} days")
