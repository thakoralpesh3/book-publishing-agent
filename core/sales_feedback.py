"""Import KDP / Flipkart sales CSV reports into data/sales_feedback.json."""

import csv
import json
from pathlib import Path
from typing import Dict, Any, List


def import_sales_csv(csv_path: Path, output_json: Path) -> Dict[str, Any]:
    """Parses a sales CSV (title, units, royalty/revenue, keywords) and updates aggregated feedback."""
    if not csv_path.exists():
        raise FileNotFoundError(f"Sales CSV not found: {csv_path}")

    records: List[Dict[str, Any]] = []
    total_units = 0
    total_revenue = 0.0

    with open(csv_path, "r", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        for row in reader:
            title = (row.get("Title") or row.get("title") or "").strip()
            if not title:
                continue
            units = int(float(row.get("Units") or row.get("units") or 0))
            rev = float(row.get("Royalty") or row.get("Revenue") or row.get("revenue") or 0.0)
            total_units += units
            total_revenue += rev
            records.append({"title": title, "units": units, "revenue": round(rev, 2)})

    records.sort(key=lambda r: (r["revenue"], r["units"]), reverse=True)
    summary = {
        "total_units": total_units,
        "total_revenue": round(total_revenue, 2),
        "top_titles": records[:20],
    }
    output_json.parent.mkdir(parents=True, exist_ok=True)
    output_json.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary
