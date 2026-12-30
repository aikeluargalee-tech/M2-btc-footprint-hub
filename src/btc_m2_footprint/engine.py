"""Pure deterministic 1m $5-bucket Footprint rollup engine (V1.3).

Record once at 1m ($5 base buckets), then roll up additively in milliseconds
into 1m / 5m / 15m / 30m / 1h at any exact multiple of base_tick_usd.
"""

from __future__ import annotations

import math

from btc_m2_footprint.models import (
    AggTrade,
    BarState,
    BaseMinuteBucket,
    CoverageState,
    DominanceFlag,
    FootprintBar,
    ImbalanceScope,
    PriceDeltaRelation,
    PriceLevelRow,
    SessionStackedZone,
    StackedImbalance,
    TimeframeType,
)
from btc_m2_footprint.time_utils import TF_MINUTES, TF_SECONDS, bar_open_ms, to_iso_sgt, to_iso_utc, utc_now_ms


def imbalance_scope_for_tf(timeframe: TimeframeType) -> ImbalanceScope:
    """Diagonal 3:1 imbalances are primary on 1m/5m/15m and wash out on 30m/1h two-way rotation."""
    return "primary" if timeframe in ("1m", "5m", "15m") else "attenuated_two_way"


def _compute_value_area(bins: dict[int, list[float]], poc_idx: int, total_btc: float, target_frac: float = 0.70) -> tuple[int, int]:
    covered = bins[poc_idx][0] + bins[poc_idx][1]
    target = total_btc * target_frac
    lo_idx = hi_idx = poc_idx
    min_i, max_i = min(bins), max(bins)
    while covered < target and (lo_idx > min_i or hi_idx < max_i):
        up_vol = (bins[hi_idx + 1][0] + bins[hi_idx + 1][1]) if (hi_idx + 1) in bins else 0.0
        dn_vol = (bins[lo_idx - 1][0] + bins[lo_idx - 1][1]) if (lo_idx - 1) in bins else 0.0
        if up_vol == 0.0 and dn_vol == 0.0:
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
    levels_asc: list[PriceLevelRow],
    side: DominanceFlag,
    min_levels: int,
) -> tuple[list[StackedImbalance], int]:
    stacks: list[StackedImbalance] = []
    max_len = 0
    run: list[PriceLevelRow] = []
    for row in levels_asc:
        has_side = row.ask_imb if side == "ask_dominant" else row.bid_imb
        contiguous = bool(run) and abs(row.bin_lo - run[-1].bin_hi) < 1e-6
        if has_side and (not run or contiguous):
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
            run = [row] if has_side else []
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


def build_base_minute_buckets(trades: list[AggTrade], base_tick_usd: float = 5.0) -> list[BaseMinuteBucket]:
    """Aggregate raw AggTrades into exact 1m base buckets at $5 resolution (plus native extreme volumes)."""
    if not trades or base_tick_usd <= 0:
        return []
    dedup: dict[int, AggTrade] = {t.agg_id: t for t in trades}
    ordered = sorted(dedup.values(), key=lambda t: (t.ts_ms, t.agg_id))
    grouped: dict[int, list[AggTrade]] = {}
    for tr in ordered:
        b_open = bar_open_ms(tr.ts_ms, 60)
        grouped.setdefault(b_open, []).append(tr)

    out: list[BaseMinuteBucket] = []
    for m_open in sorted(grouped.keys()):
        m_trades = grouped[m_open]
        m_close = m_open + 60_000 - 1
        bins: dict[str, list[float]] = {}
        bid_sum = 0.0
        ask_sum = 0.0
        run_delta = 0.0
        d_min = 0.0
        d_max = 0.0
        high_px = max(t.price for t in m_trades)
        low_px = min(t.price for t in m_trades)
        hi_bid = 0.0
        hi_ask = 0.0
        lo_bid = 0.0
        lo_ask = 0.0
        for idx_i, tr in enumerate(m_trades):
            b_idx = str(int(math.floor(tr.price / base_tick_usd)))
            cell = bins.setdefault(b_idx, [0.0, 0.0])
            if tr.maker_is_bid:
                cell[0] += tr.qty_btc
                bid_sum += tr.qty_btc
                run_delta -= tr.qty_btc
                if abs(tr.price - high_px) < 1e-9:
                    hi_bid += tr.qty_btc
                if abs(tr.price - low_px) < 1e-9:
                    lo_bid += tr.qty_btc
            else:
                cell[1] += tr.qty_btc
                ask_sum += tr.qty_btc
                run_delta += tr.qty_btc
                if abs(tr.price - high_px) < 1e-9:
                    hi_ask += tr.qty_btc
                if abs(tr.price - low_px) < 1e-9:
                    lo_ask += tr.qty_btc
            if idx_i == 0:
                d_min = d_max = run_delta
            else:
                d_min = min(d_min, run_delta)
                d_max = max(d_max, run_delta)

        rounded_bins = {k: [round(v[0], 6), round(v[1], 6)] for k, v in bins.items()}
        out.append(
            BaseMinuteBucket(
                open_ms=m_open,
                close_ms=m_close,
                open_utc=to_iso_utc(m_open) or "",
                open_sgt=to_iso_sgt(m_open) or "",
                base_tick_usd=base_tick_usd,
                open_usd=round(m_trades[0].price, 2),
                high_usd=round(high_px, 2),
                low_usd=round(low_px, 2),
                close_usd=round(m_trades[-1].price, 2),
                trade_count=len(m_trades),
                bid_exec_btc=round(bid_sum, 6),
                ask_exec_btc=round(ask_sum, 6),
                delta_btc=round(ask_sum - bid_sum, 6),
                delta_min_btc=round(d_min, 6),
                delta_max_btc=round(d_max, 6),
                high_bid_btc=round(hi_bid, 6),
                high_ask_btc=round(hi_ask, 6),
                low_bid_btc=round(lo_bid, 6),
                low_ask_btc=round(lo_ask, 6),
                bins=rounded_bins,
            )
        )
    return out


def validate_tick_multiple(tick_width_usd: float, base_tick_usd: float = 5.0) -> None:
    if tick_width_usd < base_tick_usd:
        raise ValueError(f"tick_width_usd ({tick_width_usd}) must be >= base_tick_usd ({base_tick_usd})")
    ratio = tick_width_usd / base_tick_usd
    if abs(ratio - round(ratio)) > 1e-6:
        raise ValueError(f"tick_width_usd ({tick_width_usd}) must be an exact multiple of base_tick_usd ({base_tick_usd})")


def _native_extreme_unfinished(mins: list[BaseMinuteBucket], target_px: float, is_high: bool) -> bool | None:
    """Evaluate unfinished high/low at native exchange tick; return None if any touching minute lacks native fields."""
    touching = [m for m in mins if abs((m.high_usd if is_high else m.low_usd) - target_px) < 1e-6]
    if not touching:
        return None
    bid_sum = 0.0
    ask_sum = 0.0
    for m in touching:
        b_v = m.high_bid_btc if is_high else m.low_bid_btc
        a_v = m.high_ask_btc if is_high else m.low_ask_btc
        if b_v is None or a_v is None:
            return None
        bid_sum += b_v
        ask_sum += a_v
    return bid_sum > 0.0 and ask_sum > 0.0


def rollup_footprint_session(
    minute_buckets: list[BaseMinuteBucket],
    timeframe: TimeframeType = "5m",
    tick_width_usd: float = 10.0,
    bars_limit: int = 12,
    imbalance_ratio: float = 3.0,
    min_level_btc: float = 0.25,
    min_imb_btc: float | None = None,
    stack_min_levels: int = 3,
    thin_bin_max_btc: float = 0.05,
    base_tick_usd: float = 5.0,
    exclude_partial_stacks: bool = True,
    max_session_zones: int = 50,
    now_ms: int | None = None,
) -> tuple[list[FootprintBar], list[SessionStackedZone]]:
    """Roll up 1m $5 BaseMinuteBuckets across full session, track ACTIVE/MITIGATED stacked zones, and return viewport slice."""
    if not minute_buckets:
        return [], []
    validate_tick_multiple(tick_width_usd, base_tick_usd)

    tf_sec = TF_SECONDS[timeframe]
    expected_min = TF_MINUTES[timeframe]
    step_ms = tf_sec * 1000
    ref_ms = utc_now_ms() if now_ms is None else int(now_ms)
    scope = imbalance_scope_for_tf(timeframe)
    imb_floor = float(min_level_btc if min_imb_btc is None else min_imb_btc)

    # Deduplicate by minute open_ms & group into target TF
    by_min: dict[int, BaseMinuteBucket] = {m.open_ms: m for m in minute_buckets}
    grouped: dict[int, list[BaseMinuteBucket]] = {}
    for m_open in sorted(by_min.keys()):
        mb = by_min[m_open]
        target_open = bar_open_ms(mb.open_ms, tf_sec)
        grouped.setdefault(target_open, []).append(mb)

    all_open_keys = sorted(grouped.keys())
    all_bars: list[FootprintBar] = []
    prev_bpoc_usd: float | None = None

    for b_open in all_open_keys:
        mins = sorted(grouped[b_open], key=lambda m: m.open_ms)
        b_close = b_open + step_ms - 1
        bar_state: BarState = "CLOSED" if b_close <= ref_ms else "FORMING"
        mins_covered = len(mins)
        closed_mins = sum(1 for m in mins if m.close_ms <= ref_ms)
        live_mins = mins_covered - closed_mins
        cov_state: CoverageState = "COMPLETE" if (bar_state == "CLOSED" and closed_mins >= expected_min) else "PARTIAL"
        if cov_state == "COMPLETE":
            cov_label = f"{closed_mins}/{expected_min} CLOSED"
        elif live_mins > 0:
            cov_label = f"{closed_mins}/{expected_min} CLOSED + {live_mins} LIVE"
        else:
            cov_label = f"{closed_mins}/{expected_min} CLOSED PARTIAL"

        open_px = mins[0].open_usd
        close_px = mins[-1].close_usd
        high_px = max(m.high_usd for m in mins)
        low_px = min(m.low_usd for m in mins)
        trade_count = sum(m.trade_count for m in mins)

        # Track cumulative intrabar delta min/max across rolled-up minutes
        cum_d = 0.0
        d_min = mins[0].delta_min_btc
        d_max = mins[0].delta_max_btc
        bins: dict[int, list[float]] = {}
        bid_sum = 0.0
        ask_sum = 0.0

        for m in mins:
            d_min = min(d_min, cum_d + m.delta_min_btc)
            d_max = max(d_max, cum_d + m.delta_max_btc)
            cum_d += m.delta_btc
            bid_sum += m.bid_exec_btc
            ask_sum += m.ask_exec_btc
            m_base = m.base_tick_usd
            for k_str, pair in m.bins.items():
                src_idx = int(k_str)
                dst_idx = int(math.floor((src_idx * m_base + 1e-9) / tick_width_usd))
                cell = bins.setdefault(dst_idx, [0.0, 0.0])
                cell[0] += pair[0]
                cell[1] += pair[1]

        total_btc = bid_sum + ask_sum
        delta_btc = ask_sum - bid_sum
        delta_pct = (delta_btc / total_btc * 100.0) if total_btc > 0 else 0.0
        delta_span = d_max - d_min
        delta_finish_ratio = (delta_btc - d_min) / delta_span if delta_span > 1e-9 else 0.5

        poc_idx = max(bins.keys(), key=lambda i: bins[i][0] + bins[i][1])
        poc_btc = bins[poc_idx][0] + bins[poc_idx][1]
        poc_mid = round((poc_idx + 0.5) * tick_width_usd, 2)
        span_px = high_px - low_px
        rel_pos = max(0.0, min(1.0, (poc_mid - low_px) / span_px)) if span_px > 0 else 0.5
        poc_conc_pct = (poc_btc / total_btc * 100.0) if total_btc > 0 else 0.0

        bpoc_shift_usd = round(poc_mid - prev_bpoc_usd, 2) if prev_bpoc_usd is not None else None
        bpoc_shift_bins = int(round((poc_mid - prev_bpoc_usd) / tick_width_usd)) if prev_bpoc_usd is not None else None
        prev_bpoc_usd = poc_mid

        va_lo_idx, va_hi_idx = _compute_value_area(bins, poc_idx, total_btc, 0.70)
        sorted_idxs = sorted(bins.keys())
        min_i, max_i = sorted_idxs[0], sorted_idxs[-1]
        thin_bins_cnt = 0
        for check_i in range(min_i, max_i + 1):
            vol_i = (bins[check_i][0] + bins[check_i][1]) if check_i in bins else 0.0
            if vol_i <= thin_bin_max_btc:
                thin_bins_cnt += 1

        levels_asc: list[PriceLevelRow] = []
        ask_imb_cnt = 0
        bid_imb_cnt = 0
        for idx in sorted_idxs:
            bid_v, ask_v = bins[idx]
            tot_v = bid_v + ask_v
            del_v = ask_v - bid_v
            prev_bid = bins[idx - 1][0] if (idx - 1) in bins else 0.0
            next_ask = bins[idx + 1][1] if (idx + 1) in bins else 0.0

            ask_imb = idx > min_i and ask_v >= imb_floor and (
                (prev_bid == 0.0 and ask_v > bid_v)
                or (prev_bid > 0.0 and ask_v >= prev_bid * imbalance_ratio)
            )
            bid_imb = idx < max_i and bid_v >= imb_floor and (
                (next_ask == 0.0 and bid_v > ask_v)
                or (next_ask > 0.0 and bid_v >= next_ask * imbalance_ratio)
            )
            if ask_imb:
                ask_imb_cnt += 1
            if bid_imb:
                bid_imb_cnt += 1

            flag: DominanceFlag
            if ask_imb and bid_imb:
                flag = "dual_dominant"
            elif ask_imb:
                flag = "ask_dominant"
            elif bid_imb:
                flag = "bid_dominant"
            else:
                flag = "none"

            levels_asc.append(
                PriceLevelRow(
                    bin_lo=round(idx * tick_width_usd, 2),
                    bin_hi=round((idx + 1) * tick_width_usd, 2),
                    bid_exec_btc=round(bid_v, 6),
                    ask_exec_btc=round(ask_v, 6),
                    total_btc=round(tot_v, 6),
                    delta_btc=round(del_v, 6),
                    bid_imb=bid_imb,
                    ask_imb=ask_imb,
                    imbalance_flag=flag,
                    is_bpoc=(idx == poc_idx),
                )
            )

        ask_stacks, max_ask_stack = _find_stacks(levels_asc, "ask_dominant", stack_min_levels)
        bid_stacks, max_bid_stack = _find_stacks(levels_asc, "bid_dominant", stack_min_levels)
        unf_high = _native_extreme_unfinished(mins, high_px, is_high=True)
        unf_low = _native_extreme_unfinished(mins, low_px, is_high=False)
        if close_px > open_px and delta_btc < 0.0:
            p_delta_rel: PriceDeltaRelation = "up_delta_neg"
        elif close_px < open_px and delta_btc > 0.0:
            p_delta_rel = "dn_delta_pos"
        elif abs(close_px - open_px) < 1e-6 or abs(delta_btc) < 1e-9:
            p_delta_rel = "flat"
        else:
            p_delta_rel = "aligned"

        all_bars.append(
            FootprintBar(
                timeframe=timeframe,
                bar_state=bar_state,
                minutes_covered=mins_covered,
                expected_minutes=expected_min,
                closed_minutes=closed_mins,
                live_minutes=live_mins,
                bar_coverage_state=cov_state,
                coverage_label=cov_label,
                diagonal_imbalance_scope=scope,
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
                delta_min_btc=round(d_min, 6),
                delta_max_btc=round(d_max, 6),
                delta_finish_ratio=round(max(0.0, min(1.0, delta_finish_ratio)), 3),
                cumulative_delta_btc=0.0,
                trade_count=trade_count,
                bpoc_usd=poc_mid,
                bpoc_btc=round(poc_btc, 6),
                bpoc_rel_pos=round(rel_pos, 3),
                bpoc_concentration_pct=round(poc_conc_pct, 2),
                bpoc_shift_usd=bpoc_shift_usd,
                bpoc_shift_bins=bpoc_shift_bins,
                bar_val_usd=round(va_lo_idx * tick_width_usd, 2),
                bar_vah_usd=round((va_hi_idx + 1) * tick_width_usd, 2),
                ask_imbalance_count=ask_imb_cnt,
                bid_imbalance_count=bid_imb_cnt,
                max_ask_stack=max_ask_stack,
                max_bid_stack=max_bid_stack,
                thin_bins_count=thin_bins_cnt,
                stacked_imbalances=ask_stacks + bid_stacks,
                unfinished_high=unf_high,
                unfinished_low=unf_low,
                price_delta_relation=p_delta_rel,
                levels=list(reversed(levels_asc)),
            )
        )

    # Persistent mitigation-aware stacked zone scan across the full session
    session_zones: list[SessionStackedZone] = []
    if scope == "primary":
        for bar in all_bars:
            for z in session_zones:
                if z.state != "ACTIVE" or bar.open_ms <= z.origin_open_ms:
                    continue
                if (z.side == "ask_dominant" and bar.low_usd <= z.lo_usd) or (
                    z.side == "bid_dominant" and bar.high_usd >= z.hi_usd
                ):
                    z.state = "MITIGATED"
                    z.mitigated_at_ms = bar.open_ms
                    z.mitigated_at_utc = bar.open_utc
                    z.mitigated_at_sgt = bar.open_sgt

            from_partial = bar.bar_coverage_state == "PARTIAL" or bar.bar_state == "FORMING"
            if exclude_partial_stacks and from_partial:
                continue
            for st in bar.stacked_imbalances:
                session_zones.append(
                    SessionStackedZone(
                        side=st.side,
                        lo_usd=st.lo_usd,
                        hi_usd=st.hi_usd,
                        stack_len=st.stack_len,
                        total_btc=st.total_btc,
                        state="ACTIVE",
                        from_partial=from_partial,
                        origin_open_ms=bar.open_ms,
                        origin_open_utc=bar.open_utc,
                        origin_open_sgt=bar.open_sgt,
                    )
                )

    session_zones.sort(key=lambda z: (0 if z.state == "ACTIVE" else 1, -z.origin_open_ms, -z.hi_usd))
    session_zones = session_zones[:max_session_zones]

    visible_bars = all_bars[-max(1, bars_limit):]
    running_cvd = 0.0
    for vb in visible_bars:
        running_cvd += vb.delta_btc
        vb.cumulative_delta_btc = round(running_cvd, 6)

    return visible_bars, session_zones


def rollup_footprint_bars(
    minute_buckets: list[BaseMinuteBucket],
    timeframe: TimeframeType = "5m",
    tick_width_usd: float = 10.0,
    bars_limit: int = 12,
    imbalance_ratio: float = 3.0,
    min_level_btc: float = 0.25,
    min_imb_btc: float | None = None,
    stack_min_levels: int = 3,
    thin_bin_max_btc: float = 0.05,
    base_tick_usd: float = 5.0,
    exclude_partial_stacks: bool = True,
    now_ms: int | None = None,
) -> list[FootprintBar]:
    """Backward-compatible wrapper returning visible FootprintBars from rollup_footprint_session."""
    visible_bars, _ = rollup_footprint_session(
        minute_buckets,
        timeframe=timeframe,
        tick_width_usd=tick_width_usd,
        bars_limit=bars_limit,
        imbalance_ratio=imbalance_ratio,
        min_level_btc=min_level_btc,
        min_imb_btc=min_imb_btc,
        stack_min_levels=stack_min_levels,
        thin_bin_max_btc=thin_bin_max_btc,
        base_tick_usd=base_tick_usd,
        exclude_partial_stacks=exclude_partial_stacks,
        now_ms=now_ms,
    )
    return visible_bars


def aggregate_footprint_bars(
    trades: list[AggTrade],
    timeframe: TimeframeType = "5m",
    tick_width_usd: float = 10.0,
    bars_limit: int = 12,
    imbalance_ratio: float = 3.0,
    min_level_btc: float = 0.25,
    min_imb_btc: float | None = None,
    stack_min_levels: int = 3,
    thin_bin_max_btc: float = 0.05,
    base_tick_usd: float = 5.0,
    exclude_partial_stacks: bool = True,
    now_ms: int | None = None,
) -> list[FootprintBar]:
    """Backward-compatible wrapper: raw trades -> 1m $5 base buckets -> rolled-up Footprint bars."""
    base_mins = build_base_minute_buckets(trades, base_tick_usd=base_tick_usd)
    return rollup_footprint_bars(
        base_mins,
        timeframe=timeframe,
        tick_width_usd=tick_width_usd,
        bars_limit=bars_limit,
        imbalance_ratio=imbalance_ratio,
        min_level_btc=min_level_btc,
        min_imb_btc=min_imb_btc,
        stack_min_levels=stack_min_levels,
        thin_bin_max_btc=thin_bin_max_btc,
        base_tick_usd=base_tick_usd,
        exclude_partial_stacks=exclude_partial_stacks,
        now_ms=now_ms,
    )
