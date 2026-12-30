const IS_STATIC = Boolean(window.M2_STATIC_MODE);
const DEFAULT_TICK = { "1m": "5", "5m": "10", "15m": "25", "30m": "25", "1h": "50" };
const STATIC_TIP = "Static 30m GitHub Pages snapshot; run python run.py on 127.0.0.1:8028 for live WebSocket, custom ticks & UTC date replay";
const MAX_STRIP_ROWS = 160;
const REF_STORAGE_KEY = "m2_ref_levels_v1";

let lastHealth = null;
let lastEnv = null;
let lastDataEpochMs = null;
let stalenessThresholdSec = 120;

function parseRefLevels(raw) {
  if (!raw || !raw.trim()) return [];
  const nums = raw
    .split(/[\s,;]+/)
    .map((s) => Number(s.replace(/[$,]/g, "").trim()))
    .filter((n) => Number.isFinite(n) && n > 0);
  return [...new Set(nums)].sort((a, b) => b - a);
}

function fmtPDelta(rel) {
  if (rel === "up_delta_neg") return `<span class="pd-up">UP/Δ-</span>`;
  if (rel === "dn_delta_pos") return `<span class="pd-dn">DN/Δ+</span>`;
  if (rel === "aligned") return `<span class="muted">ALIGN</span>`;
  return `<span class="muted">FLAT</span>`;
}

function computeWindowVolumeProfile(bars, tickW, toIdx) {
  const bins = new Map();
  let totalVol = 0;
  for (const b of bars) {
    for (const r of (b.levels || [])) {
      const idx = toIdx(r.bin_lo);
      const cur = bins.get(idx) || { total: 0, delta: 0, bid: 0, ask: 0 };
      cur.total += r.total_btc;
      cur.delta += r.delta_btc;
      cur.bid += r.bid_exec_btc;
      cur.ask += r.ask_exec_btc;
      bins.set(idx, cur);
      totalVol += r.total_btc;
    }
  }
  if (!bins.size || totalVol <= 0) return null;

  let pocIdx = null;
  let pocVol = -1;
  let minI = Infinity;
  let maxI = -Infinity;
  for (const [idx, cell] of bins.entries()) {
    if (idx < minI) minI = idx;
    if (idx > maxI) maxI = idx;
    if (cell.total > pocVol) {
      pocVol = cell.total;
      pocIdx = idx;
    }
  }

  let covered = pocVol;
  const target = totalVol * 0.70;
  let loIdx = pocIdx;
  let hiIdx = pocIdx;
  while (covered < target && (loIdx > minI || hiIdx < maxI)) {
    const upV = (bins.get(hiIdx + 1)?.total) || 0;
    const dnV = (bins.get(loIdx - 1)?.total) || 0;
    if (upV === 0 && dnV === 0) {
      if (hiIdx < maxI) hiIdx += 1;
      if (loIdx > minI) loIdx -= 1;
      continue;
    }
    if (upV >= dnV && hiIdx < maxI) {
      hiIdx += 1;
      covered += upV;
    } else if (loIdx > minI) {
      loIdx -= 1;
      covered += dnV;
    } else {
      break;
    }
  }

  const closedSum = bars.reduce((s, b) => s + (b.closed_minutes ?? 0), 0);
  const liveSum = bars.reduce((s, b) => s + (b.live_minutes ?? 0), 0);
  const expectedSum = bars.reduce((s, b) => s + (b.expected_minutes ?? 0), 0);
  const allComplete = bars.every((b) => b.bar_coverage_state === "COMPLETE");

  return {
    bins,
    totalVol,
    pocIdx,
    pocVol,
    pocUsd: (pocIdx + 0.5) * tickW,
    vaLoIdx: loIdx,
    vaHiIdx: hiIdx,
    valUsd: loIdx * tickW,
    vahUsd: (hiIdx + 1) * tickW,
    closedSum,
    liveSum,
    expectedSum,
    allComplete,
  };
}

const fmtUtc = (d) =>
  new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(d) + " UTC";

const fmtSgt = (d) =>
  new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Singapore", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(d) + " SGT";

function fmtAge(sec) {
  if (sec == null || !Number.isFinite(sec)) return "—";
  const s = Math.max(0, Math.floor(sec));
  if (s < 60) return `${s}s`;
  if (s < 3600) {
    const m = Math.floor(s / 60);
    return `${m}m ${String(s % 60).padStart(2, "0")}s`;
  }
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return `${h}h ${String(m).padStart(2, "0")}m`;
}

function fmtUnf(v) {
  if (v === true) return "Y";
  if (v === false) return "N";
  return "N/A";
}

function pillClass(s) {
  if (["LIVE_WS", "OK", "COMPLETE"].includes(s)) return "badge badge-ok";
  if (s === "STATIC_SNAPSHOT") return "badge badge-warn";
  if (["REST_POLL", "PARTIAL_CAPPED", "RECONNECTING", "DEGRADED", "PARTIAL"].includes(s)) return "badge badge-warn";
  return "badge badge-err";
}

function updateFreshnessUi() {
  const pillAge = document.getElementById("pill-age");
  const pillFresh = document.getElementById("pill-freshness");
  const staleBanner = document.getElementById("stale-banner");
  const dateVal = document.getElementById("sel-date").value;

  if (dateVal !== "LIVE" && dateVal !== "STATIC" && !IS_STATIC) {
    pillAge.textContent = "Age: ARCHIVE";
    pillAge.className = "badge badge-neutral";
    pillFresh.textContent = `ARCHIVE (${dateVal} UTC)`;
    pillFresh.className = "badge badge-neutral";
    staleBanner.classList.add("hidden");
    return;
  }

  const ageSec = lastDataEpochMs != null ? Math.max(0, (Date.now() - lastDataEpochMs) / 1000) : null;
  const ageTxt = fmtAge(ageSec);
  pillAge.textContent = `Data Age: ${ageTxt}`;

  const isStale = ageSec == null || ageSec > stalenessThresholdSec || IS_STATIC;
  const isCritical = ageSec != null && ageSec > (IS_STATIC ? 2700 : stalenessThresholdSec * 2);

  if (IS_STATIC) {
    const cls = isCritical ? "badge badge-err" : "badge badge-warn";
    pillAge.className = cls;
    pillFresh.textContent = `STALE · STATIC (${ageTxt} ago)`;
    pillFresh.className = cls;
    const pktUtc = lastEnv?.generated_at?.utc || "N/A";
    const pktSgt = lastEnv?.generated_at?.sgt || "N/A";
    staleBanner.innerHTML = `<strong>STATIC_SNAPSHOT (not an active feed)</strong> — Data timestamp: <code>${pktUtc}</code> | <code>${pktSgt}</code> (${ageTxt} old). Run <code>python run.py</code> on <code>127.0.0.1:8028</code> for live WebSocket telemetry.`;
    staleBanner.classList.remove("hidden");
    staleBanner.classList.toggle("is-err", isCritical);
  } else if (isStale) {
    const cls = isCritical ? "badge badge-err" : "badge badge-warn";
    pillAge.className = cls;
    pillFresh.textContent = `STALE (${ageTxt} ago)`;
    pillFresh.className = cls;
    staleBanner.innerHTML = `<strong>STALE DATA WARNING</strong> — Last executed trade / packet is <strong>${ageTxt}</strong> old (threshold: ${stalenessThresholdSec}s). Verify Binance Vision connectivity.`;
    staleBanner.classList.remove("hidden");
    staleBanner.classList.toggle("is-err", isCritical);
  } else {
    pillAge.className = "badge badge-ok";
    pillFresh.textContent = `FRESH (${ageTxt})`;
    pillFresh.className = "badge badge-ok";
    staleBanner.classList.add("hidden");
  }
}

function startClocks() {
  const tick = () => {
    const now = new Date();
    document.getElementById("clock-utc").textContent = fmtUtc(now);
    document.getElementById("clock-sgt").textContent = fmtSgt(now);
    updateFreshnessUi();
  };
  tick();
  setInterval(tick, 1000);
}

function renderHealth(h) {
  lastHealth = h;
  if (typeof h.staleness_threshold_seconds === "number" && h.staleness_threshold_seconds > 0) {
    stalenessThresholdSec = h.staleness_threshold_seconds;
  }
  const tp = document.getElementById("pill-transport");
  tp.textContent = IS_STATIC ? "STATIC_SNAPSHOT" : h.transport_state;
  tp.className = pillClass(IS_STATIC ? "STATIC_SNAPSHOT" : h.transport_state);
  document.getElementById("pill-coverage").textContent = `backfill: ${h.backfill_status} (${h.backfill_pages_used}p)`;
  document.getElementById("pill-mins").textContent = `RAM: ${h.minutes_in_memory ?? 0}m`;
  document.getElementById("pill-archive").textContent = `Archived 1m (UTC): ${h.archived_1m_bars_today ?? 0}`;

  if (!IS_STATIC && Array.isArray(h.archive_dates_available)) {
    const sel = document.getElementById("sel-date");
    const cur = sel.value;
    const opts = [`<option value="LIVE">LIVE</option>`].concat(
      h.archive_dates_available.map((d) => `<option value="${d}">${d} (UTC)</option>`)
    );
    const joined = opts.join("");
    if (sel.dataset.lastOpts !== joined) {
      sel.innerHTML = joined;
      sel.dataset.lastOpts = joined;
      if ([...sel.options].some((o) => o.value === cur)) sel.value = cur;
    }
  }

  // Derive data age strictly from data timestamp (NOT fetch time)
  if (!IS_STATIC && h.last_trade_utc) {
    const parsed = Date.parse(h.last_trade_utc);
    if (Number.isFinite(parsed)) lastDataEpochMs = parsed;
  }
  updateFreshnessUi();
}

function fmtZoneTs(utcIso, sgtIso, refUtcDate, refSgtDate) {
  if (!utcIso || !sgtIso) return "—";
  const uDate = utcIso.slice(0, 10);
  const sDate = sgtIso.slice(0, 10);
  const uPart = uDate !== refUtcDate ? `${uDate.slice(5)} ${utcIso.slice(11, 16)}Z` : `${utcIso.slice(11, 16)}Z`;
  const sPart = sDate !== refSgtDate ? `${sDate.slice(5)} ${sgtIso.slice(11, 16)} SGT` : `${sgtIso.slice(11, 16)} SGT`;
  return `${uPart} / ${sPart}`;
}

function renderSessionZones(zones) {
  const showMit = document.getElementById("chk-show-mitigated").checked;
  const allZones = zones || [];
  const mitCount = allZones.filter((z) => z.state === "MITIGATED").length;
  const list = allZones.filter((z) => showMit || z.state === "ACTIVE");
  const el = document.getElementById("stack-list");
  if (!list.length) {
    const mitHint = !showMit && mitCount > 0 ? ` (${mitCount} MITIGATED hidden — tick Show MITIGATED to inspect.)` : "";
    el.innerHTML = `<li class="muted">No ${showMit ? "" : "ACTIVE "}session stacked zones recorded (PARTIAL/FORMING bars excluded).${mitHint}</li>`;
    return;
  }
  const refUtcDate = lastEnv?.generated_at?.utc?.slice(0, 10) || new Date().toISOString().slice(0, 10);
  const refSgtDate = lastEnv?.generated_at?.sgt?.slice(0, 10) || refUtcDate;
  el.innerHTML = list.map((z) => {
    const stCls = z.state === "ACTIVE" ? "badge-ok" : "badge-neutral";
    const sideCls = z.side === "ask_dominant" ? "pos" : "neg";
    const origTxt = fmtZoneTs(z.origin_open_utc, z.origin_open_sgt, refUtcDate, refSgtDate);
    const mitTxt = z.state === "MITIGATED" && z.mitigated_at_utc
      ? ` · mitigated ${fmtZoneTs(z.mitigated_at_utc, z.mitigated_at_sgt, refUtcDate, refSgtDate)}`
      : ` · unmitigated`;
    return `<li class="${z.state === "MITIGATED" ? "zone-mitigated" : ""}">
      <span class="badge ${stCls}">${z.state}</span>
      <strong class="${sideCls}">${z.side}</strong>
      $${z.lo_usd.toFixed(0)}–$${z.hi_usd.toFixed(0)}
      (len=${z.stack_len}, vol=${z.total_btc.toFixed(3)} BTC)
      · origin ${origTxt}${mitTxt}
    </li>`;
  }).join("");
}

function renderFootprint(env) {
  lastEnv = env;
  if (typeof env.staleness_threshold_seconds === "number" && env.staleness_threshold_seconds > 0) {
    stalenessThresholdSec = env.staleness_threshold_seconds;
  }
  if (IS_STATIC && env.generated_at && Number.isFinite(env.generated_at.epoch_ms)) {
    lastDataEpochMs = env.generated_at.epoch_ms;
  } else if (!IS_STATIC && lastDataEpochMs == null && env.generated_at && Number.isFinite(env.generated_at.epoch_ms)) {
    lastDataEpochMs = env.generated_at.epoch_ms;
  }

  document.getElementById("pill-pack").textContent = `Pack #${env.pack_no}`;
  const sp = document.getElementById("pill-scope");
  sp.textContent = `scope: ${env.diagonal_imbalance_scope || "primary"}`;
  sp.className = env.diagonal_imbalance_scope === "attenuated_two_way" ? "badge badge-warn" : "badge badge-neutral";
  document.getElementById("pill-floor").textContent = `floor: ${Number(env.min_imb_btc ?? 0).toFixed(2)} BTC`;
  document.getElementById("scope-banner").classList.toggle("hidden", env.diagonal_imbalance_scope !== "attenuated_two_way");

  const viewMode = document.getElementById("sel-view").value;
  const wrap = document.getElementById("fp-strip-container");
  const noteEl = document.getElementById("strip-note");
  const vpBarEl = document.getElementById("vp-summary-bar");
  const offRangeEl = document.getElementById("ref-offrange-note");
  const bars = env.bars || [];
  const sessionZones = env.session_stacked_zones || [];
  renderSessionZones(sessionZones);
  updateFreshnessUi();

  if (!bars.length) {
    wrap.innerHTML = `<div class="muted" style="padding:12px">Awaiting executed aggTrades…</div>`;
    noteEl.classList.add("hidden");
    vpBarEl.classList.add("hidden");
    offRangeEl.classList.add("hidden");
    return;
  }

  const tickW = Number(env.tick_width_usd || 10);
  const toIdx = (px) => Math.floor((px + 1e-6) / tickW);
  const barMaps = bars.map((b) => {
    const m = new Map();
    let maxV = 0.0001;
    for (const r of (b.levels || [])) {
      const idx = toIdx(r.bin_lo);
      m.set(idx, r);
      if (r.total_btc > maxV) maxV = r.total_btc;
    }
    return { map: m, maxVol: maxV };
  });

  let minIdx = Infinity;
  let maxIdx = -Infinity;
  for (const bm of barMaps) {
    for (const idx of bm.map.keys()) {
      if (idx < minIdx) minIdx = idx;
      if (idx > maxIdx) maxIdx = idx;
    }
  }
  if (!Number.isFinite(minIdx) || !Number.isFinite(maxIdx)) {
    wrap.innerHTML = `<div class="muted" style="padding:12px">No price bins in current window.</div>`;
    vpBarEl.classList.add("hidden");
    offRangeEl.classList.add("hidden");
    return;
  }

  // Visible-window Volume Profile (vwPOC & 70% VAH/VAL) computed across full visible bars before row cap
  const vp = computeWindowVolumeProfile(bars, tickW, toIdx);
  if (vp) {
    const covBadge = vp.allComplete
      ? `<span class="badge badge-ok">${vp.closedSum}/${vp.expectedSum}m CLOSED</span>`
      : `<span class="badge badge-warn">${vp.closedSum}/${vp.expectedSum}m CLOSED${vp.liveSum > 0 ? ` + ${vp.liveSum} LIVE` : ""} PARTIAL</span>`;
    vpBarEl.innerHTML = `<strong>Window VP (${bars.length}×${env.timeframe})</strong> ${covBadge} · vwPOC: <strong>$${vp.pocUsd.toFixed(0)}</strong> · 70% VA: <strong>$${vp.valUsd.toFixed(0)}–$${vp.vahUsd.toFixed(0)}</strong> · Vol: <strong>${vp.totalVol.toFixed(2)} BTC</strong>`;
    vpBarEl.classList.remove("hidden");
  } else {
    vpBarEl.classList.add("hidden");
  }

  const fullSpan = maxIdx - minIdx + 1;
  if (fullSpan > MAX_STRIP_ROWS) {
    const latest = bars[bars.length - 1];
    const center = toIdx(latest.bpoc_usd || latest.close_usd);
    const half = Math.floor(MAX_STRIP_ROWS / 2);
    maxIdx = Math.min(maxIdx, center + half);
    minIdx = Math.max(minIdx, maxIdx - MAX_STRIP_ROWS + 1);
    noteEl.textContent = `Showing ${MAX_STRIP_ROWS} of ${fullSpan} price levels centered near latest bPOC ($${(latest.bpoc_usd || latest.close_usd).toFixed(0)}). Increase Tick ($) to view the full span.`;
    noteEl.classList.remove("hidden");
  } else {
    noteEl.classList.add("hidden");
  }

  // Guardrail: passive Ref $ lines NEVER stretch minIdx/maxIdx beyond the bar strip
  const refInput = document.getElementById("inp-ref-levels");
  const refPrices = parseRefLevels(refInput ? refInput.value : "");
  const refRowLabels = new Map();
  const offRange = [];
  for (const px of refPrices) {
    const ri = toIdx(px);
    if (ri > maxIdx) {
      offRange.push(`$${px.toLocaleString("en-US", { maximumFractionDigits: 2 })} (above)`);
    } else if (ri < minIdx) {
      offRange.push(`$${px.toLocaleString("en-US", { maximumFractionDigits: 2 })} (below)`);
    } else {
      const existing = refRowLabels.get(ri) || [];
      existing.push(px);
      refRowLabels.set(ri, existing);
    }
  }
  if (offRange.length) {
    offRangeEl.textContent = `Off-range Ref $ (omitted to keep Y-axis bounded): ${offRange.join(", ")}`;
    offRangeEl.classList.remove("hidden");
  } else {
    offRangeEl.classList.add("hidden");
  }

  const activeZones = sessionZones.filter((z) => z.state === "ACTIVE");
  const showImb = env.diagonal_imbalance_scope === "primary";
  const subLabels = viewMode === "delta_vol"
    ? `<div class="sub-hdr"><span class="sp-hdr"></span><span>Δ</span><span>Vol</span></div>`
    : `<div class="sub-hdr"><span class="sp-hdr"></span><span>Bid</span><span>Ask</span></div>`;

  const theadCols = bars.map((b) => {
    const covCls = b.bar_coverage_state === "COMPLETE" ? "badge-ok" : "badge-warn";
    const covTxt = b.coverage_label || `${b.minutes_covered}/${b.expected_minutes}m`;
    return `<th class="bar-th mono">
      <div class="bh-time">${b.open_utc.slice(11, 16)}Z <span class="muted">/ ${b.open_sgt.slice(11, 16)}</span></div>
      <div class="bh-badges">
        <span class="badge ${covCls}">${covTxt}</span>
        <span class="badge ${b.bar_state === "CLOSED" ? "badge-neutral" : "badge-accent"}">${b.bar_state}</span>
      </div>
      ${subLabels}
    </th>`;
  }).join("");

  const rowsHtml = [];
  for (let idx = maxIdx; idx >= minIdx; idx--) {
    const binLo = idx * tickW;
    const binHi = (idx + 1) * tickW;
    const hasRefLine = refRowLabels.has(idx);
    const refTitle = hasRefLine ? ` title="Ref $: ${refRowLabels.get(idx).map((p) => "$" + p).join(", ")}"` : "";

    const railAsk = activeZones.some((z) => z.side === "ask_dominant" && binLo >= z.lo_usd - 1e-6 && binHi <= z.hi_usd + 1e-6);
    const railBid = activeZones.some((z) => z.side === "bid_dominant" && binLo >= z.lo_usd - 1e-6 && binHi <= z.hi_usd + 1e-6);

    const cells = bars.map((b, bi) => {
      const r = barMaps[bi].map.get(idx);
      const zoneAsk = activeZones.some(
        (z) => z.side === "ask_dominant" && b.open_ms >= z.origin_open_ms && binLo >= z.lo_usd - 1e-6 && binHi <= z.hi_usd + 1e-6
      );
      const zoneBid = activeZones.some(
        (z) => z.side === "bid_dominant" && b.open_ms >= z.origin_open_ms && binLo >= z.lo_usd - 1e-6 && binHi <= z.hi_usd + 1e-6
      );
      const zoneCls = [
        zoneAsk ? "zone-ask-active" : "",
        zoneBid ? "zone-bid-active" : "",
        hasRefLine ? "ref-line-row" : "",
      ].filter(Boolean).join(" ");

      // Thin OHLC candle spine mapped to the shared Y-axis
      const bodyLo = Math.min(b.open_usd, b.close_usd);
      const bodyHi = Math.max(b.open_usd, b.close_usd);
      const inWick = b.high_usd >= binLo - 1e-6 && b.low_usd < binHi + 1e-6;
      const inBody = (bodyHi >= binLo - 1e-6 && bodyLo < binHi + 1e-6) || (Math.abs(b.open_usd - b.close_usd) < 1e-6 && toIdx(b.open_usd) === idx);
      const spDir = b.close_usd > b.open_usd ? "sp-up" : (b.close_usd < b.open_usd ? "sp-dn" : "sp-flat");
      const spineHtml = `<span class="spine">${inWick ? `<i class="sp-wick ${spDir}"></i>` : ""}${inBody ? `<i class="sp-body ${spDir}"></i>` : ""}</span>`;

      if (!r) {
        return `<td class="fp-cell empty-cell ${zoneCls}"${refTitle}><div class="cell-inner">${spineHtml}<span class="c1"></span><span class="c2"></span></div></td>`;
      }
      const pct = Math.min(100, (r.total_btc / barMaps[bi].maxVol) * 100);
      const heatBg = r.delta_btc >= 0 ? "rgba(34,197,94,0.14)" : "rgba(239,68,68,0.14)";
      const hasBidImb = showImb && Boolean(r.bid_imb);
      const hasAskImb = showImb && Boolean(r.ask_imb);
      const cellCls = [
        "fp-cell", "mono",
        r.is_bpoc ? "is-bpoc" : "",
        zoneCls,
      ].filter(Boolean).join(" ");

      const leftHtml = viewMode === "delta_vol"
        ? `<span class="c1 ${r.delta_btc >= 0 ? "pos" : "neg"}">${r.delta_btc >= 0 ? "+" : ""}${r.delta_btc.toFixed(2)}</span>`
        : `<span class="c1 ${hasBidImb ? "bid-imb" : ""}">${r.bid_exec_btc.toFixed(2)}</span>`;
      const rightHtml = viewMode === "delta_vol"
        ? `<span class="c2">${r.total_btc.toFixed(2)}</span>`
        : `<span class="c2 ${hasAskImb ? "ask-imb" : ""}">${r.ask_exec_btc.toFixed(2)}</span>`;

      return `<td class="${cellCls}"${refTitle}><div class="cell-inner"><span class="heat" style="width:${pct.toFixed(1)}%;background:${heatBg}"></span>${spineHtml}${leftHtml}${rightHtml}</div></td>`;
    }).join("");

    const railCls = [
      "price-rail", "mono",
      railAsk ? "zone-ask-active" : "",
      railBid ? "zone-bid-active" : "",
      hasRefLine ? "ref-line-row ref-rail-mark" : "",
    ].filter(Boolean).join(" ");

    // Row-aligned Visible-Window Volume Profile rail cell
    const vpCell = vp ? vp.bins.get(idx) : null;
    const isVpPoc = vp && idx === vp.pocIdx;
    const inVpVa = vp && idx >= vp.vaLoIdx && idx <= vp.vaHiIdx;
    const vpPct = vpCell && vp && vp.pocVol > 0 ? Math.min(100, (vpCell.total / vp.pocVol) * 100) : 0;
    const vpBg = vpCell && vpCell.delta >= 0 ? "rgba(34,197,94,0.28)" : "rgba(239,68,68,0.28)";
    const vpCls = [
      "vp-rail", "mono",
      isVpPoc ? "vp-is-poc" : "",
      inVpVa ? "vp-in-va" : "",
      hasRefLine ? "ref-line-row" : "",
    ].filter(Boolean).join(" ");
    const vpInner = vpCell
      ? `<div class="vp-inner"><span class="vp-bar" style="width:${vpPct.toFixed(1)}%;background:${vpBg}"></span><span class="vp-val">${vpCell.total.toFixed(1)}</span></div>`
      : `<div class="vp-inner"><span class="vp-val muted"></span></div>`;

    rowsHtml.push(`<tr>${cells}<td class="${railCls}"${refTitle}>$${binLo.toFixed(0)}</td><td class="${vpCls}">${vpInner}</td></tr>`);
  }

  const vpFoot = (txt) => `<td class="vp-rail tf-vp mono">${txt}</td>`;
  const footerRow = (label, fn, vpTxt = "") =>
    `<tr>${bars.map((b) => `<td class="tf-cell mono">${fn(b)}</td>`).join("")}<th class="price-rail tf-label mono">${label}</th>${vpFoot(vpTxt)}</tr>`;

  const tfootHtml = [
    footerRow("Vol", (b) => `<strong>${b.total_btc.toFixed(2)}</strong>`, vp ? `<strong>${vp.totalVol.toFixed(1)}</strong>` : ""),
    footerRow("Δ / Δ%", (b) => `<span class="${b.delta_btc >= 0 ? "pos" : "neg"}">${b.delta_btc >= 0 ? "+" : ""}${b.delta_btc.toFixed(2)} (${b.delta_pct.toFixed(1)}%)</span>`),
    footerRow("P/Δ", (b) => fmtPDelta(b.price_delta_relation)),
    footerRow("Δ Min/Max", (b) => `${b.delta_min_btc.toFixed(1)} / ${b.delta_max_btc.toFixed(1)}`),
    footerRow("Δ Fin", (b) => `${b.delta_finish_ratio.toFixed(2)}`),
    footerRow("bPOC", (b) => {
      const sh = b.bpoc_shift_usd != null ? ` (${b.bpoc_shift_usd >= 0 ? "+" : ""}${b.bpoc_shift_usd.toFixed(0)})` : "";
      return `<strong>$${b.bpoc_usd.toFixed(0)}</strong>${sh}`;
    }, vp ? `<strong>$${vp.pocUsd.toFixed(0)}</strong>` : ""),
    footerRow("Conc/Rel", (b) => `${b.bpoc_concentration_pct.toFixed(0)}% / ${b.bpoc_rel_pos.toFixed(2)}`, vp ? `VA $${vp.valUsd.toFixed(0)}` : ""),
    footerRow("CVD", (b) => `${b.cumulative_delta_btc >= 0 ? "+" : ""}${b.cumulative_delta_btc.toFixed(1)}`, vp ? `–$${vp.vahUsd.toFixed(0)}` : ""),
    footerRow("Thin/Unf", (b) => `${b.thin_bins_count} | ${fmtUnf(b.unfinished_high)}/${fmtUnf(b.unfinished_low)}`, vp ? (vp.allComplete ? "OK" : "PART") : ""),
    footerRow("Imb A/B", (b) => `${b.ask_imbalance_count} / ${b.bid_imbalance_count}`),
  ].join("");

  wrap.innerHTML = `<table class="fp-table">
    <thead><tr>${theadCols}<th class="price-rail rail-head mono">Price ($)</th><th class="vp-rail vp-rail-head mono" data-slot="session-vp-rail">Win VP</th></tr></thead>
    <tbody>${rowsHtml.join("")}</tbody>
    <tfoot>${tfootHtml}</tfoot>
  </table>`;
}

async function fetchAll() {
  const tf = document.getElementById("sel-tf").value;
  const tickEl = document.getElementById("sel-tick");
  const dateVal = document.getElementById("sel-date").value;
  const bars = Number(document.getElementById("sel-bars").value);
  const tick = tickEl.value;

  const rh = await fetch(IS_STATIC ? "./data/health.json" : "/api/health", { cache: "no-store" });
  if (rh.ok) renderHealth(await rh.json());

  let rf;
  if (IS_STATIC) {
    rf = await fetch(`./data/footprint_${encodeURIComponent(tf)}.json`, { cache: "no-store" });
  } else if (dateVal !== "LIVE" && dateVal !== "STATIC") {
    rf = await fetch(`/api/archive?date=${encodeURIComponent(dateVal)}&tf=${encodeURIComponent(tf)}&bars=${encodeURIComponent(bars)}&tick=${encodeURIComponent(tick)}`);
  } else {
    rf = await fetch(`/api/footprint?tf=${encodeURIComponent(tf)}&bars=${encodeURIComponent(bars)}&tick=${encodeURIComponent(tick)}`);
  }
  if (rf.ok) {
    const env = await rf.json();
    if (IS_STATIC && Array.isArray(env.bars)) {
      env.bars = env.bars.slice(-bars);
      env.bar_count = env.bars.length;
    }
    renderFootprint(env);
  }
}

document.addEventListener("DOMContentLoaded", async () => {
  startClocks();
  if (IS_STATIC) {
    const selDate = document.getElementById("sel-date");
    selDate.innerHTML = `<option value="STATIC" selected>STATIC SNAPSHOT</option>`;
    ["sel-tick", "sel-date"].forEach((id) => {
      const el = document.getElementById(id);
      el.disabled = true;
      el.title = STATIC_TIP;
    });
  }

  document.getElementById("sel-tf").addEventListener("change", () => {
    const tf = document.getElementById("sel-tf").value;
    if (DEFAULT_TICK[tf]) document.getElementById("sel-tick").value = DEFAULT_TICK[tf];
    document.getElementById("sel-view").value = tf === "1h" ? "delta_vol" : "bid_ask";
    fetchAll();
  });

  document.getElementById("chk-show-mitigated").addEventListener("change", () => {
    if (lastEnv) renderSessionZones(lastEnv.session_stacked_zones || []);
  });

  const inpRef = document.getElementById("inp-ref-levels");
  if (inpRef) {
    try {
      const saved = localStorage.getItem(REF_STORAGE_KEY);
      if (saved) inpRef.value = saved;
    } catch (_) {}
    const onRefChange = () => {
      try { localStorage.setItem(REF_STORAGE_KEY, inpRef.value); } catch (_) {}
      if (lastEnv) renderFootprint(lastEnv);
    };
    inpRef.addEventListener("input", onRefChange);
    inpRef.addEventListener("change", onRefChange);
  }

  ["sel-date", "sel-tick", "sel-view", "sel-bars"].forEach((id) =>
    document.getElementById(id).addEventListener("change", fetchAll)
  );
  document.getElementById("btn-refresh").addEventListener("click", fetchAll);

  const btnCopy = document.getElementById("btn-copy");
  btnCopy.addEventListener("click", async () => {
    const tf = document.getElementById("sel-tf").value;
    const tick = document.getElementById("sel-tick").value;
    const bars = document.getElementById("sel-bars").value;
    const orig = btnCopy.textContent;
    btnCopy.textContent = "Copying…";
    try {
      const url = IS_STATIC
        ? (tf === "1h" ? "./data/packet_1h.md" : "./data/packet_5m.md")
        : `/api/packet?tf=${encodeURIComponent(tf)}&bars=${encodeURIComponent(bars)}&tick=${encodeURIComponent(tick)}&format=md`;
      const r = await fetch(url, { cache: "no-store" });
      const text = await r.text();
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement("textarea");
        ta.value = text; ta.style.position = "fixed"; ta.style.left = "-9999px";
        document.body.appendChild(ta); ta.select(); document.execCommand("copy"); document.body.removeChild(ta);
      }
      btnCopy.textContent = "Copied!";
    } catch (_) {
      btnCopy.textContent = "Copy failed";
    } finally {
      setTimeout(() => { btnCopy.textContent = orig; }, 1800);
    }
  });

  await fetchAll();
  if (!IS_STATIC) {
    setInterval(() => {
      if (document.getElementById("sel-date").value === "LIVE") fetchAll();
    }, 2000);
  }
});
