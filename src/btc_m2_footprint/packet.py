"""Neutral Markdown packet renderer for M2 BTC Footprint Hub (UTC & SGT)."""

from __future__ import annotations

from btc_m2_footprint.models import FootprintEnvelope, HealthStatus


def render_footprint_packet(envelope: FootprintEnvelope, health: HealthStatus) -> str:
    """Render a strictly neutral Footprint Markdown packet with UTC & SGT timestamps."""
    lines: list[str] = [
        f"# M2 BTC Footprint Hub — Pack #{envelope.pack_no}",
        f"- **Pack #:** `#{envelope.pack_no}` | **Schema:** `{envelope.schema_name}` v`{envelope.schema_version}`",
        f"- **Timestamp (UTC):** `{envelope.generated_at.utc}`",
        f"- **Timestamp (SGT / UTC+8):** `{envelope.generated_at.sgt}` (`{envelope.generated_at.display}`)",
        f"- **Venue / Symbol:** `{envelope.vendor}` · `{envelope.symbol}` | **Transport:** `{envelope.transport_state}` | **Coverage:** `{envelope.coverage_status}`",
        f"- **Params:** TF=`{envelope.timeframe}` | Tick=`${envelope.tick_width_usd:.2f}` | Imbalance Ratio=`{envelope.imbalance_ratio}x` | Min Level=`{envelope.min_level_btc} BTC` | Stack Min=`{envelope.stack_min_levels}`",
        f"- **Archive Today (UTC):** `{health.archived_5m_bars_today}` closed 5m bars | **Buffered Trades:** `{health.buffered_trades}`",
        "",
        "## 1. Bar Summary (Neutral Executed Order-Flow Facts)",
        "| Open (UTC / SGT) | State | Close | Total BTC | Bid Exec | Ask Exec | Delta | Delta% | bPOC (Rel) | Ask/Bid Imb | Max Stack A/B | Unfinished H/L |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---|",
    ]
    for b in envelope.bars:
        unf = f"{'Y' if b.unfinished_high else 'N'}/{'Y' if b.unfinished_low else 'N'}"
        lines.append(
            f"| `{b.open_utc}` / `{b.open_sgt}` | {b.bar_state} | ${b.close_usd:,.2f} | "
            f"{b.total_btc:.3f} | {b.bid_exec_btc:.3f} | {b.ask_exec_btc:.3f} | "
            f"{b.delta_btc:+.3f} | {b.delta_pct:+.1f}% | ${b.bpoc_usd:,.0f} ({b.bpoc_rel_pos:.2f}) | "
            f"{b.ask_imbalance_count}/{b.bid_imbalance_count} | {b.max_ask_stack}/{b.max_bid_stack} | {unf} |"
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
            f"## 3. Latest Bar Ladder (`{latest.open_utc}` | `{latest.open_sgt}` · `{latest.bar_state}`)",
            "| Bin (USDT) | Bid Exec BTC | Ask Exec BTC | Delta BTC | Dominance | bPOC |",
            "|---|---:|---:|---:|---|---|",
        ])
        for row in latest.levels[:24]:
            poc_mark = "bPOC" if row.is_bpoc else ""
            lines.append(
                f"| ${row.bin_lo:,.0f}–${row.bin_hi:,.0f} | {row.bid_exec_btc:.4f} | {row.ask_exec_btc:.4f} | "
                f"{row.delta_btc:+.4f} | `{row.imbalance_flag}` | {poc_mark} |"
            )

    lines.extend([
        "",
        "---",
        "Neutral telemetry only: `bid_exec_btc` = executed against resting bid (`maker_is_bid=true`); `ask_exec_btc` = executed against resting ask (`maker_is_bid=false`). All timestamps strictly **`UTC` and `SGT (UTC+8)`**.",
    ])
    return "\n".join(lines)
