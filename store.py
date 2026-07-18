"""Persist the accumulated weekly series to a local JSON file.

Why a store at all: the historical context chart needs depth that a single
fetch does not guarantee, and re-running the script every Friday should extend
the series, not overwrite it. Keying by report_date makes the merge idempotent
(re-running for a week already present just refreshes that week's values).

Best-practice notes:
- One JSON file per contract keeps diffs small and Git-friendly.
- Writes are atomic (write to a temp file, then replace) so an interrupted run
  cannot corrupt the history.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .fetch import WeeklyReport


class HistoryStore:
    def __init__(self, data_dir: Path | str) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def _path(self, cftc_code: str) -> Path:
        return self.data_dir / f"history-{cftc_code}.json"

    def load(self, cftc_code: str) -> list[WeeklyReport]:
        path = self._path(cftc_code)
        if not path.exists():
            return []
        with path.open("r", encoding="utf-8") as fh:
            raw = json.load(fh)
        reports = [WeeklyReport.from_dict(d) for d in raw]
        reports.sort(key=lambda r: r.report_date)
        return reports

    def merge(self, cftc_code: str, incoming: list[WeeklyReport]) -> list[WeeklyReport]:
        """Merge new reports into stored history, keyed by report_date.

        Returns the full merged series (oldest first). Idempotent: an incoming
        week that already exists overwrites the stored copy with fresh values.
        """
        by_date: dict[str, WeeklyReport] = {r.report_date: r for r in self.load(cftc_code)}
        for r in incoming:
            by_date[r.report_date] = r
        merged = sorted(by_date.values(), key=lambda r: r.report_date)
        self._write(cftc_code, merged)
        return merged

    def _write(self, cftc_code: str, reports: list[WeeklyReport]) -> None:
        path = self._path(cftc_code)
        payload = [r.to_dict() for r in reports]
        # Atomic write: temp file in the same dir, then os.replace.
        fd, tmp = tempfile.mkstemp(dir=str(self.data_dir), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
