"""Pure deterministic Footprint aggregation engine (neutral executed order-flow facts)."""

from __future__ import annotations

import math

from btc_m2_footprint.models import (
    AggTrade,
    BarState,
    DominanceFlag,
    FootprintBar,
    PriceLevelRow,
    StackedImbalance,
    TimeframeType,
)
from btc_m2_footprint.time_utils import TF_SECONDS, bar_open_ms, to_iso_sgt, to_iso_utc, utc_now_ms


def _compute_value_area(bins: dict[int, tuple[float, float]], poc_idx: int, total_btc: float, target_frac: float = 0.70) -> tuple[int, int]:
    """Expand outward from bPOC until covering >= 70% of bar executed BTC."""
    covered = bins[poc_idx][0] + bins[poc_idx][1]
    target = total_btc * target_frac
    lo_idx = hi_idx = poc_idx
    min_i, max_i = min(bins), max(bins)
    while covered < target and (lo_idx > min_i or hi_idx < max_i):
        up_vol = (bins[hi_idx + 1][0] + bins[hi_idx + 1][1]) if (hi_idx + 1) in bins else 0.0
        dn_vol = (bins[lo_idx - 1][0] + bins[lo_idx - 1][1]) if (lo_idx - 1) in bins else 0.0
        if up_vol == 0.0 and dn_vol == 0.0:
            # Skip empty holes inside the bar span
            if hi_idx < max_i:
                hi_idx += 1
            if lo_idx > min_i:
                lo_idx -= 1
            continue
        if up_vol >= dn_vol and hi_idx < max_i:
            hi_idx += 1
            covered += up_vol
        elif lo_idx > min_i:
            lo_idx -= 1
            covered += dn_vol
        else:
            break
    return lo_idx, hi_idx


def _find_stacks(
    levels: list[PriceLevelRow],
    side: DominanceFlag,
    min_levels: int,
    tick_width_usd: float,
) -> tuple[list[StackedImbalance], int]:
    stacks: list[StackedImbalance] = []
    max_len = 0
    # Levels sorted ascending by bin_lo
    run: list[PriceLevelRow] = []
    for row in levels:
        contiguous = bool(run) and abs((row.bin_lo - run[-1].bin_hi)) < 1e-6
        if row.imbalance_flag == side and (not run or contiguous):
            run.append(row)
        else:
            if len(run) >= min_levels:
                stacks.append(
                    StackedImbalance(
                        side=side,  # type: ignore[arg-type]
                        lo_usd=run[0].bin_lo,
                        hi_usd=run[-1].bin_hi,
                        stack_len=len(run),
                        total_btc=round(sum(r.total_btc for r in run), 6),
                    )
                )
            max_len = max(max_len, len(run))
            run = [row] if row.imbalance_flag == side else []
    if len(run) >= min_levels:
        stacks.append(
            StackedImbalance(
                side=side,  # type: ignore[arg-type]
                lo_usd=run[0].bin_lo,
                hi_usd=run[-1].bin_hi,
                stack_len=len(run),
                total_btc=round(sum(r.total_btc for r in run), 6),
            )
        )
    max_len = max(max_len, len(run))
    return stacks, max_len


def aggregate_footprint_bars(
    trades: list[AggTrade],
    timeframe: TimeframeType = "5m",
    tick_width_usd: float = 10.0,
    bars_limit: int = 12,
    imbalance_ratio: float = 3.0,
    min_level_btc: float = 0.25,
    stack_min_levels: int = 3,
    now_ms: int | None = None,
) -> list[FootprintBar]:
    """Deterministically aggregate executed AggTrades into neutral Footprint bars."""
    if not trades or tick_width_usd <= 0:
        return []
    tf_sec = TF_SECONDS[timeframe]
    step_ms = tf_sec * 1000
    ref_ms = utc_now_ms() if now_ms is None else int(now_ms)

    # Deduplicate by agg_id & sort chronologically
    dedup: dict[int, AggTrade] = {t.agg_id: t for t in trades}
    ordered = sorted(dedup.values(), key=lambda t: (t.ts_ms, t.agg_id))

    grouped: dict[int, list[AggTrade]] = {}
    for tr in ordered:
        b_open = bar_open_ms(tr.ts_ms, tf_sec)
        grouped.setdefault(b_open, []).append(tr)

    open_keys = sorted(grouped.keys())[-max(1, bars_limit):]
    out_bars: list[FootprintBar] = []
    running_cvd = 0.0

    for b_open in open_keys:
        b_trades = grouped[b_open]
        b_close = b_open + step_ms - 1
        bar_state: BarState = "CLOSED" if b_close <= ref_ms else "FORMING"

        open_px = b_trades[0].price
        close_px = b_trades[-1].price
        high_px = max(t.price for t in b_trades)
        low_px = min(t.price for t in b_trades)

        # bin_idx -> [bid_exec_btc, ask_exec_btc]
        bins: dict[int, list[float]] = {}
        bid_sum = 0.0
        ask_sum = 0.0
        for tr in b_trades:
            idx = int(math.floor(tr.price / tick_width_usd))
            cell = bins.setdefault(idx, [0.0, 0.0])
            if tr.maker_is_bid:
                cell[0] += tr.qty_btc
                bid_sum += tr.qty_btc
            else:
                cell[1] += tr.qty_btc
                ask_sum += tr.qty_btc

        total_btc = bid_sum + ask_sum
        delta_btc = ask_sum - bid_sum
        delta_pct = (delta_btc / total_btc * 100.0) if total_btc > 0 else 0.0
        running_cvd += delta_btc

        poc_idx = max(bins.keys(), key=lambda i: bins[i][0] + bins[i][1])
        poc_btc = bins[poc_idx][0] + bins[poc_idx][1]
        poc_mid = round((poc_idx + 0.5) * tick_width_usd, 2)
        span_px = high_px - low_px
        rel_pos = max(0.0, min(1.0, (poc_mid - low_px) / span_px)) if span_px > 0 else 0.5

        va_tuple_bins = {k: (v[0], v[1]) for k, v in bins.items()}
        va_lo_idx, va_hi_idx = _compute_value_area(va_tuple_bins, poc_idx, total_btc, 0.70)

        sorted_idxs = sorted(bins.keys())
        levels_asc: list[PriceLevelRow] = []
        ask_imb_cnt = 0
        bid_imb_cnt = 0

        for idx in sorted_idxs:
            bid_v, ask_v = bins[idx]
            tot_v = bid_v + ask_v
            del_v = ask_v - bid_v

            # Diagonal imbalance comparison: ask[i] vs bid[i-1]; bid[i] vs ask[i+1]
            prev_bid = bins[idx - 1][0] if (idx - 1) in bins else 0.0
            next_ask = bins[idx + 1][1] if (idx + 1) in bins else 0.0

            flag: DominanceFlag = "none"
            is_ask_dom = ask_v >= min_level_btc and (
                (prev_bid == 0.0 and ask_v >= min_level_btc * 2.0) or (prev_bid > 0.0 and ask_v >= prev_bid * imbalance_ratio)
            )
            is_bid_dom = bid_v >= min_level_btc and (
                (next_ask == 0.0 and bid_v >= min_level_btc * 2.0) or (next_ask > 0.0 and bid_v >= next_ask * imbalance_ratio)
            )
            if is_ask_dom and not is_bid_dom:
                flag = "ask_dominant"
                ask_imb_cnt += 1
            elif is_bid_dom and not is_ask_dom:
                flag = "bid_dominant"
                bid_imb_cnt += 1

            levels_asc.append(
                PriceLevelRow(
                    bin_lo=round(idx * tick_width_usd, 2),
                    bin_hi=round((idx + 1) * tick_width_usd, 2),
                    bid_exec_btc=round(bid_v, 6),
                    ask_exec_btc=round(ask_v, 6),
                    total_btc=round(tot_v, 6),
                    delta_btc=round(del_v, 6),
                    imbalance_flag=flag,
                    is_bpoc=(idx == poc_idx),
                )
            )

        ask_stacks, max_ask_stack = _find_stacks(levels_asc, "ask_dominant", stack_min_levels, tick_width_usd)
        bid_stacks, max_bid_stack = _find_stacks(levels_asc, "bid_dominant", stack_min_levels, tick_width_usd)

        hi_bin = bins[sorted_idxs[-1]]
        lo_bin = bins[sorted_idxs[0]]
        unfinished_high = (hi_bin[0] > 0.0 and hi_bin[1] > 0.0)
        unfinished_low = (lo_bin[0] > 0.0 and lo_bin[1] > 0.0)

        out_bars.append(
            FootprintBar(
                timeframe=timeframe,
                bar_state=bar_state,
                open_ms=b_open,
                close_ms=b_close,
                open_utc=to_iso_utc(b_open) or "",
                open_sgt=to_iso_sgt(b_open) or "",
                close_utc=to_iso_utc(b_close) or "",
                close_sgt=to_iso_sgt(b_close) or "",
                tick_width_usd=tick_width_usd,
                open_usd=round(open_px, 2),
                high_usd=round(high_px, 2),
                low_usd=round(low_px, 2),
                close_usd=round(close_px, 2),
                total_btc=round(total_btc, 6),
                bid_exec_btc=round(bid_sum, 6),
                ask_exec_btc=round(ask_sum, 6),
                delta_btc=round(delta_btc, 6),
                delta_pct=round(delta_pct, 2),
                cumulative_delta_btc=round(running_cvd, 6),
                trade_count=len(b_trades),
                bpoc_usd=poc_mid,
                bpoc_btc=round(poc_btc, 6),
                bpoc_rel_pos=round(rel_pos, 3),
                bar_val_usd=round(va_lo_idx * tick_width_usd, 2),
                bar_vah_usd=round((va_hi_idx + 1) * tick_width_usd, 2),
                ask_imbalance_count=ask_imb_cnt,
                bid_imbalance_count=bid_imb_cnt,
                max_ask_stack=max_ask_stack,
                max_bid_stack=max_bid_stack,
                stacked_imbalances=ask_stacks + bid_stacks,
                unfinished_high=unfinished_high,
                unfinished_low=unfinished_low,
                levels=list(reversed(levels_asc)),  # Highest price at top of ladder
            )
        )
    return out_bars
