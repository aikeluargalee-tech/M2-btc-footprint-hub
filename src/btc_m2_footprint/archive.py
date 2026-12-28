"""UTC date-partitioned JSONL archive for closed 1m $5 base Footprint buckets."""

from __future__ import annotations

import json
import re
from pathlib import Path

from btc_m2_footprint.models import BaseMinuteBucket
from btc_m2_footprint.time_utils import utc_date_partition, utc_now_ms

_DATE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")


class FootprintArchive:
    """Persists completed CLOSED 1m $5 BaseMinuteBuckets deduplicated by open_ms."""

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

    def append_closed_minutes(self, buckets: list[BaseMinuteBucket], now_ms: int | None = None) -> int:
        ref = utc_now_ms() if now_ms is None else int(now_ms)
        written = 0
        for b in buckets:
            if b.close_ms > ref:
                continue  # Never archive forming minute
            date_utc = utc_date_partition(b.open_ms)
            seen = self._ensure_loaded(date_utc)
            if b.open_ms in seen:
                continue
            path = self.file_for_date(date_utc)
            with path.open("a", encoding="utf-8") as fh:
                fh.write(b.model_dump_json() + "\n")
            seen.add(b.open_ms)
            written += 1
        return written

    def read_minute_buckets(self, date_utc: str | None = None) -> list[BaseMinuteBucket]:
        d = date_utc or utc_date_partition()
        path = self.file_for_date(d)
        if not path.exists():
            return []
        by_open: dict[int, BaseMinuteBucket] = {}
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    mb = BaseMinuteBucket.model_validate_json(line)
                    by_open[mb.open_ms] = mb
                except ValueError:
                    continue
        return [by_open[k] for k in sorted(by_open.keys())]

    def count_minutes_for_date(self, date_utc: str | None = None) -> int:
        d = date_utc or utc_date_partition()
        return len(self._ensure_loaded(d))

    def list_dates(self) -> list[str]:
        dates: list[str] = []
        if not self.archive_dir.exists():
            return dates
        for p in self.archive_dir.iterdir():
            m = _DATE_FILE_RE.match(p.name)
            if m and p.is_file():
                dates.append(m.group(1))
        return sorted(dates, reverse=True)
