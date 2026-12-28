"""Neutral Markdown packet renderer for M2 BTC Footprint Hub V1.1 (UTC & SGT)."""

from __future__ import annotations

from btc_m2_footprint.models import FootprintEnvelope, HealthStatus


def render_footprint_packet(envelope: FootprintEnvelope, health: HealthStatus) -> str:
    """Render a strictly neutral Footprint Markdown packet with UTC & SGT timestamps."""
    scope_note = (
        "primary (diagonal 3:1 imbalances meaningful)"
        if envelope.diagonal_imbalance_scope == "primary"
        else "attenuated_two_way (prioritize bPOC, net delta per level, bar VA, and Delta Finish)"
    )
    lines: list[str] = [
        f"# M2 BTC Footprint Hub — Pack #{envelope.pack_no} ({envelope.timeframe})",
        f"- **Pack #:** `#{envelope.pack_no}` | **Schema:** `{envelope.schema_name}` v`{envelope.schema_version}`",
        f"- **Timestamp (UTC):** `{envelope.generated_at.utc}`",
        f"- **Timestamp (SGT / UTC+8):** `{envelope.generated_at.sgt}` (`{envelope.generated_at.display}`)",
        f"- **Venue / Symbol:** `{envelope.vendor}` · `{envelope.symbol}` | **Transport:** `{envelope.transport_state}` | **Coverage:** `{envelope.coverage_status}`",
        f"- **Params:** TF=`{envelope.timeframe}` | Base=`${envelope.base_tick_usd:.0f}` → Tick=`${envelope.tick_width_usd:.0f}` | Imbalance Ratio=`{envelope.imbalance_ratio}x` | Scope=`{scope_note}`",
        f"- **Archive Today (UTC):** `{health.archived_1m_bars_today}` closed 1m buckets | **Minutes in RAM:** `{envelope.minutes_in_memory}`",
        "",
        "## 1. Bar Summary (Neutral Executed Order-Flow Facts)",
        "| Open (UTC / SGT) | State (Cov) | Close | Total BTC | Delta (Delta%) | Min/Max Delta (Fin) | bPOC (Rel / Shift / Conc%) | Ask/Bid Imb | Thin | Unf H/L |",
        "|---|---|---:|---:|---:|---|---|---:|---:|---|",
    ]
    for b in envelope.bars:
        unf = f"{'Y' if b.unfinished_high else 'N'}/{'Y' if b.unfinished_low else 'N'}"
        shift = f"{b.bpoc_shift_usd:+.0f}" if b.bpoc_shift_usd is not None else "N/A"
        lines.append(
            f"| `{b.open_utc}` / `{b.open_sgt}` | {b.bar_state} ({b.minutes_covered}/{b.expected_minutes} {b.bar_coverage_state}) | "
            f"${b.close_usd:,.2f} | {b.total_btc:.3f} | {b.delta_btc:+.3f} ({b.delta_pct:+.1f}%) | "
            f"{b.delta_min_btc:+.2f}/{b.delta_max_btc:+.2f} ({b.delta_finish_ratio:.2f}) | "
            f"${b.bpoc_usd:,.0f} ({b.bpoc_rel_pos:.2f} / {shift} / {b.bpoc_concentration_pct:.1f}%) | "
            f"{b.ask_imbalance_count}/{b.bid_imbalance_count} | {b.thin_bins_count} | {unf} |"
        )

    stacks_lines: list[str] = []
    for b in envelope.bars:
        for st in b.stacked_imbalances:
            stacks_lines.append(
                f"- `{b.open_utc}` | `{st.side}` | `${st.lo_usd:,.0f}`–`${st.hi_usd:,.0f}` | len=`{st.stack_len}` | vol=`{st.total_btc:.3f} BTC`"
            )
    lines.extend(["", "## 2. Stacked Imbalances"])
    lines.extend(stacks_lines if stacks_lines else ["- None in current window"])

    if envelope.bars:
        latest = envelope.bars[-1]
        lines.extend([
            "",
            f"## 3. Latest Bar Ladder (`{latest.open_utc}` | `{latest.open_sgt}` · `{latest.bar_state}` · `{latest.minutes_covered}/{latest.expected_minutes}m`)",
            "| Bin (USDT) | Bid Exec BTC | Ask Exec BTC | Net Delta BTC | Total BTC | Dominance | bPOC |",
            "|---|---:|---:|---:|---:|---|---|",
        ])
        for row in latest.levels[:28]:
            poc_mark = "bPOC" if row.is_bpoc else ""
            lines.append(
                f"| ${row.bin_lo:,.0f}–${row.bin_hi:,.0f} | {row.bid_exec_btc:.4f} | {row.ask_exec_btc:.4f} | "
                f"{row.delta_btc:+.4f} | {row.total_btc:.4f} | `{row.imbalance_flag}` | {poc_mark} |"
            )

    lines.extend([
        "",
        "---",
        "Neutral telemetry only: `bid_exec_btc` = executed against resting bid (`maker_is_bid=true`); `ask_exec_btc` = executed against resting ask (`maker_is_bid=false`). All timestamps strictly **`UTC` and `SGT (UTC+8)`**.",
    ])
    return "\n".join(lines)
