"""UTC date-partitioned JSONL archive for closed 5m Footprint bars."""

from __future__ import annotations

import json
from pathlib import Path

from btc_m2_footprint.models import FootprintBar
from btc_m2_footprint.time_utils import utc_date_partition


class FootprintArchive:
    """Appends completed CLOSED 5m Footprint bars without duplicates across restarts."""

    def __init__(self, archive_dir: Path) -> None:
        self.archive_dir = archive_dir
        self.archive_dir.mkdir(parents=True, exist_ok=True)
        self._seen_by_date: dict[str, set[int]] = {}

    def file_for_date(self, date_utc: str) -> Path:
        return self.archive_dir / f"{date_utc}.jsonl"

    def _ensure_loaded(self, date_utc: str) -> set[int]:
        if date_utc in self._seen_by_date:
            return self._seen_by_date[date_utc]
        seen: set[int] = set()
        path = self.file_for_date(date_utc)
        if path.exists():
            try:
                with path.open("r", encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                            if isinstance(rec, dict) and "open_ms" in rec:
                                seen.add(int(rec["open_ms"]))
                        except (ValueError, TypeError):
                            continue
            except OSError:
                pass
        self._seen_by_date[date_utc] = seen
        return seen

    def append_closed_bars(self, bars: list[FootprintBar]) -> int:
        written = 0
        for bar in bars:
            if bar.bar_state != "CLOSED" or bar.timeframe != "5m":
                continue
            date_utc = utc_date_partition(bar.open_ms)
            seen = self._ensure_loaded(date_utc)
            if bar.open_ms in seen:
                continue
            path = self.file_for_date(date_utc)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(bar.model_dump_json() + "\n")
            seen.add(bar.open_ms)
            written += 1
        return written

    def count_bars_for_date(self, date_utc: str | None = None) -> int:
        d = date_utc or utc_date_partition()
        return len(self._ensure_loaded(d))

    def read_bars(self, date_utc: str | None = None) -> list[FootprintBar]:
        d = date_utc or utc_date_partition()
        path = self.file_for_date(d)
        if not path.exists():
            return []
        out: list[FootprintBar] = []
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(FootprintBar.model_validate_json(line))
                except ValueError:
                    continue
        return out
