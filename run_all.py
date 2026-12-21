"""Rebuild everything from the raw files: database, 12 answers, experiment, scenarios, forecast, dashboard, report."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
import analysis, export_dashboard

con, m, u, R = analysis.main()
export_dashboard.export(con)
print("Rebuilt outputs/ and docs/index.html")
try:
    import build_report

    build_report.main()
    print("Rebuilt the report and memo HTML")
except ImportError as e:
    print("Report skipped:", e)
