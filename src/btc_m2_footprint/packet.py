"""Neutral Markdown packet renderer for M2 BTC Footprint Hub V1.3.1 (UTC & SGT)."""

from __future__ import annotations

import math

from btc_m2_footprint.engine import _compute_value_area
from btc_m2_footprint.models import FootprintEnvelope, HealthStatus

MAX_MITIGATED_IN_PACKET = 5


def _fmt_unf(val: bool | None) -> str:
    if val is None:
        return "N/A"
    return "Y" if val else "N"


def _fmt_imb_flags(bid_imb: bool, ask_imb: bool) -> str:
    if bid_imb and ask_imb:
        return "B+A"
    if bid_imb:
        return "B"
    if ask_imb:
        return "A"
    return "-"


def _fmt_p_delta(rel: str) -> str:
    return {
        "up_delta_neg": "UP/Δ-",
        "dn_delta_pos": "DN/Δ+",
        "flat": "FLAT",
        "aligned": "ALIGN",
    }.get(rel, "FLAT")


def _compute_window_vp_line(envelope: FootprintEnvelope) -> str | None:
    tick_w = float(envelope.tick_width_usd or 10.0)
    bins: dict[int, list[float]] = {}
    total_vol = 0.0
    for b in envelope.bars:
        for row in b.levels:
            idx = int(math.floor((row.bin_lo + 1e-6) / tick_w))
            cell = bins.setdefault(idx, [0.0, 0.0])
            cell[0] += row.bid_exec_btc
            cell[1] += row.ask_exec_btc
            total_vol += row.total_btc
    if not bins or total_vol <= 0.0:
        return None
    poc_idx = max(bins.keys(), key=lambda i: bins[i][0] + bins[i][1])
    poc_usd = (poc_idx + 0.5) * tick_w
    va_lo_idx, va_hi_idx = _compute_value_area(bins, poc_idx, total_vol, 0.70)
    val_usd = va_lo_idx * tick_w
    vah_usd = (va_hi_idx + 1) * tick_w
    closed_sum = sum(b.closed_minutes for b in envelope.bars)
    live_sum = sum(b.live_minutes for b in envelope.bars)
    expected_sum = sum(b.expected_minutes for b in envelope.bars)
    all_complete = all(b.bar_coverage_state == "COMPLETE" for b in envelope.bars)
    if all_complete:
        cov_txt = f"{closed_sum}/{expected_sum}m CLOSED"
    else:
        live_part = f" + {live_sum} LIVE" if live_sum > 0 else ""
        cov_txt = f"{closed_sum}/{expected_sum}m CLOSED{live_part} PARTIAL"
    return (
        f"- **Window VP ({len(envelope.bars)}×{envelope.timeframe}):** "
        f"vwPOC=`${poc_usd:,.0f}` | 70% VA=`${val_usd:,.0f}`–`${vah_usd:,.0f}` | "
        f"Vol=`{total_vol:.2f} BTC` | Coverage=`{cov_txt}`"
    )


def render_footprint_packet(envelope: FootprintEnvelope, health: HealthStatus) -> str:
    """Render a strictly neutral Footprint Markdown packet (m2_btc_footprint_v1 v1.3) with UTC & SGT timestamps."""
    scope_note = (
        "primary (diagonal 3:1 imbalances meaningful)"
        if envelope.diagonal_imbalance_scope == "primary"
        else "attenuated_two_way (prioritize bPOC, net delta per level, bar VA, and Delta Finish)"
    )
    staleness_note = (
        "STATIC_SNAPSHOT (check data timestamp age before using for real-time decisions)"
        if envelope.transport_state == "STATIC_SNAPSHOT"
        else f"staleness_ttl={envelope.staleness_threshold_seconds}s"
    )
    lines: list[str] = [
        f"# M2 BTC Footprint Hub — Pack #{envelope.pack_no} ({envelope.timeframe})",
        f"- **Pack #:** `#{envelope.pack_no}` | **Schema:** `{envelope.schema_name}` v`{envelope.schema_version}`",
        f"- **Timestamp (UTC):** `{envelope.generated_at.utc}`",
        f"- **Timestamp (SGT / UTC+8):** `{envelope.generated_at.sgt}` (`{envelope.generated_at.display}`)",
        f"- **Venue / Symbol:** `{envelope.vendor}` · `{envelope.symbol}` | **Transport:** `{envelope.transport_state}` ({staleness_note}) | **Coverage:** `{envelope.coverage_status}`",
        f"- **Params:** TF=`{envelope.timeframe}` | Base=`${envelope.base_tick_usd:.0f}` → Tick=`${envelope.tick_width_usd:.0f}` | Imb Ratio=`{envelope.imbalance_ratio}x` | Min Imb Floor=`{envelope.min_imb_btc:.2f} BTC` | Scope=`{scope_note}`",
        f"- **Archive Today (UTC):** `{health.archived_1m_bars_today}` closed 1m buckets | **Minutes in RAM:** `{envelope.minutes_in_memory}`",
    ]
    vp_line = _compute_window_vp_line(envelope)
    if vp_line:
        lines.append(vp_line)
    lines.extend([
        "",
        "## 1. Bar Summary (Neutral Executed Order-Flow Facts)",
        "| Open (UTC / SGT) | State (Coverage) | Close | Total BTC | Delta (Delta%) | P/Δ | Min/Max Delta (Fin) | bPOC (Rel / Shift / Conc%) | Ask/Bid Imb | Thin | Unf H/L |",
        "|---|---|---:|---:|---:|---|---|---|---:|---:|---|",
    ])
    for b in envelope.bars:
        unf = f"{_fmt_unf(b.unfinished_high)}/{_fmt_unf(b.unfinished_low)}"
        shift = f"{b.bpoc_shift_usd:+.0f}" if b.bpoc_shift_usd is not None else "N/A"
        cov_txt = b.coverage_label or f"{b.minutes_covered}/{b.expected_minutes} {b.bar_coverage_state}"
        p_delta = _fmt_p_delta(b.price_delta_relation)
        lines.append(
            f"| `{b.open_utc}` / `{b.open_sgt}` | {b.bar_state} ({cov_txt}) | "
            f"${b.close_usd:,.2f} | {b.total_btc:.3f} | {b.delta_btc:+.3f} ({b.delta_pct:+.1f}%) | `{p_delta}` | "
            f"{b.delta_min_btc:+.2f}/{b.delta_max_btc:+.2f} ({b.delta_finish_ratio:.2f}) | "
            f"${b.bpoc_usd:,.0f} ({b.bpoc_rel_pos:.2f} / {shift} / {b.bpoc_concentration_pct:.1f}%) | "
            f"{b.ask_imbalance_count}/{b.bid_imbalance_count} | {b.thin_bins_count} | {unf} |"
        )

    active_zones = [z for z in envelope.session_stacked_zones if z.state == "ACTIVE"]
    mitigated_zones = sorted(
        (z for z in envelope.session_stacked_zones if z.state == "MITIGATED"),
        key=lambda z: (-(z.mitigated_at_ms or z.origin_open_ms), -z.origin_open_ms, -z.hi_usd),
    )
    shown_mitigated = mitigated_zones[:MAX_MITIGATED_IN_PACKET]
    omitted_mitigated = len(mitigated_zones) - len(shown_mitigated)

    zone_lines: list[str] = []
    for z in active_zones + shown_mitigated:
        mit_txt = (
            f"mitigated=`{z.mitigated_at_utc}` / `{z.mitigated_at_sgt}`"
            if z.state == "MITIGATED" and z.mitigated_at_utc
            else "unmitigated"
        )
        zone_lines.append(
            f"- **`{z.state}`** | `{z.side}` | `${z.lo_usd:,.0f}`–`${z.hi_usd:,.0f}` | len=`{z.stack_len}` | "
            f"vol=`{z.total_btc:.3f} BTC` | origin=`{z.origin_open_utc}` / `{z.origin_open_sgt}` | {mit_txt}"
        )
    if omitted_mitigated > 0:
        zone_lines.append(f"- *(+{omitted_mitigated} older MITIGATED zones omitted)*")

    lines.extend(["", "## 2. Session Stacked Imbalances (Active & Mitigated; PARTIAL/FORMING excluded)"])
    lines.extend(zone_lines if zone_lines else ["- None in current session"])

    if envelope.bars:
        latest = envelope.bars[-1]
        cov_txt = latest.coverage_label or f"{latest.minutes_covered}/{latest.expected_minutes}m"
        lines.extend([
            "",
            f"## 3. Latest Bar Ladder (`{latest.open_utc}` | `{latest.open_sgt}` · `{latest.bar_state}` · `{cov_txt}`)",
            "| Bin (USDT) | Bid Exec BTC | Ask Exec BTC | Net Delta BTC | Total BTC | Imb (B/A) | bPOC |",
            "|---|---:|---:|---:|---:|---|---|",
        ])
        for row in latest.levels[:28]:
            poc_mark = "bPOC" if row.is_bpoc else ""
            imb_mark = _fmt_imb_flags(row.bid_imb, row.ask_imb)
            lines.append(
                f"| ${row.bin_lo:,.0f}–${row.bin_hi:,.0f} | {row.bid_exec_btc:.4f} | {row.ask_exec_btc:.4f} | "
                f"{row.delta_btc:+.4f} | {row.total_btc:.4f} | `{imb_mark}` | {poc_mark} |"
            )

    lines.extend([
        "",
        "---",
        "Neutral telemetry only: `bid_exec_btc` = executed against resting bid (`maker_is_bid=true`); `ask_exec_btc` = executed against resting ask (`maker_is_bid=false`); `Imb (B/A)` flags independent `bid_imb` (`B`), `ask_imb` (`A`), or both (`B+A`). `Unf H/L` is evaluated at native exchange tick (`N/A` on legacy buckets). All timestamps strictly **`UTC` and `SGT (UTC+8)`**.",
    ])
    return "\n".join(lines)
