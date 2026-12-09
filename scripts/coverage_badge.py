"""Generate an SVG badge from a coverage.py JSON report."""

import argparse
import json
import math
from pathlib import Path


def main() -> None:
    """Write a badge showing combined line and branch coverage."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    report = json.loads(args.report.read_text(encoding="utf-8"))
    percentage = report["totals"]["percent_covered"]
    if (
        report["meta"]["branch_coverage"] is not True
        or isinstance(percentage, bool)
        or not isinstance(percentage, int | float)
        or not math.isfinite(percentage)
        or not 0 <= percentage <= 100
    ):
        raise ValueError("Coverage report must contain a valid combined line and branch percentage.")

    value = f"{percentage:.1f}%"
    colour = "#4c1" if percentage >= 80 else "#dfb317" if percentage >= 60 else "#e05d44"
    label_width = 61
    value_width = {4: 39, 5: 47, 6: 53}[len(value)]
    width = label_width + value_width
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="20" role="img" aria-label="coverage: {value}">
  <title>coverage: {value}</title>
  <clipPath id="rounded"><rect width="{width}" height="20" rx="3"/></clipPath>
  <g clip-path="url(#rounded)">
    <rect width="{label_width}" height="20" fill="#555"/>
    <rect x="{label_width}" width="{value_width}" height="20" fill="{colour}"/>
  </g>
  <g fill="#fff" text-anchor="middle" font-family="Verdana, Geneva, DejaVu Sans, sans-serif" font-size="11">
    <text x="{label_width / 2}" y="14" textLength="{label_width - 10}">coverage</text>
    <text x="{label_width + value_width / 2}" y="14" textLength="{value_width - 10}">{value}</text>
  </g>
</svg>
"""
    args.output.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
