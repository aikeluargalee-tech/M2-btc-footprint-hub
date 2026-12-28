const IS_STATIC = Boolean(window.M2_STATIC_MODE);
const DEFAULT_TICK = { "1m": "5", "5m": "10", "15m": "25", "30m": "25", "1h": "50" };
const STATIC_TIP = "Static 30m GitHub Pages snapshot; run python run.py locally on 127.0.0.1:8028 for live WebSocket, custom ticks & date replay";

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

function startClocks() {
  const tick = () => {
    const now = new Date();
    document.getElementById("clock-utc").textContent = fmtUtc(now);
    document.getElementById("clock-sgt").textContent = fmtSgt(now);
  };
  tick();
  setInterval(tick, 1000);
}

function pillClass(s) {
  if (["LIVE_WS", "OK", "COMPLETE"].includes(s)) return "badge badge-ok";
  if (s === "STATIC_SNAPSHOT") return "badge badge-accent";
  if (["REST_POLL", "PARTIAL_CAPPED", "RECONNECTING", "DEGRADED", "PARTIAL"].includes(s)) return "badge badge-warn";
  return "badge badge-err";
}

function renderHealth(h) {
  const tp = document.getElementById("pill-transport");
  tp.textContent = h.transport_state;
  tp.className = pillClass(h.transport_state);
  document.getElementById("pill-coverage").textContent = `backfill: ${h.backfill_status} (${h.backfill_pages_used}p)`;
  document.getElementById("pill-mins").textContent = `RAM: ${h.minutes_in_memory ?? 0}m`;
  document.getElementById("pill-archive").textContent = `Archived 1m (UTC): ${h.archived_1m_bars_today ?? 0}`;
  document.getElementById("pill-age").textContent = `Age: ${h.last_trade_age_seconds ?? "—"}s`;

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
}

function renderFootprint(env) {
  document.getElementById("pill-pack").textContent = `Pack #${env.pack_no}`;
  const sp = document.getElementById("pill-scope");
  sp.textContent = `scope: ${env.diagonal_imbalance_scope || "primary"}`;
  sp.className = env.diagonal_imbalance_scope === "attenuated_two_way" ? "badge badge-warn" : "badge badge-neutral";
  document.getElementById("scope-banner").classList.toggle("hidden", env.diagonal_imbalance_scope !== "attenuated_two_way");

  const viewMode = document.getElementById("sel-view").value;
  const grid = document.getElementById("ladder-grid");
  const stacks = [];
  const colHeader = viewMode === "delta_vol"
    ? `<span>Bin</span><span class="c1">Net Δ</span><span class="c2">Total</span>`
    : `<span>Bin</span><span class="c1">BidEx</span><span class="c2">AskEx</span>`;

  grid.innerHTML = (env.bars || []).map((b) => {
    for (const st of (b.stacked_imbalances || [])) {
      stacks.push(`<li>${b.open_utc} | ${b.open_sgt} — <strong>${st.side}</strong> $${st.lo_usd.toFixed(0)}–$${st.hi_usd.toFixed(0)} (len=${st.stack_len}, vol=${st.total_btc.toFixed(3)} BTC)</li>`);
    }
    const maxVol = Math.max(0.0001, ...(b.levels || []).map((r) => r.total_btc));
    const rowsHtml = (b.levels || []).slice(0, 32).map((r) => {
      const pct = Math.min(100, (r.total_btc / maxVol) * 100);
      const heatBg = r.delta_btc >= 0 ? "rgba(34,197,94,0.16)" : "rgba(239,68,68,0.16)";
      const showImb = b.diagonal_imbalance_scope === "primary";
      const cls = [
        "lvl", "mono",
        r.is_bpoc ? "is-bpoc" : "",
        (showImb && r.imbalance_flag === "ask_dominant") ? "ask-dom" : "",
        (showImb && r.imbalance_flag === "bid_dominant") ? "bid-dom" : "",
      ].join(" ");
      const c1 = viewMode === "delta_vol"
        ? `<span class="c1 ${r.delta_btc >= 0 ? "pos" : "neg"}">${r.delta_btc >= 0 ? "+" : ""}${r.delta_btc.toFixed(2)}</span>`
        : `<span class="c1">${r.bid_exec_btc.toFixed(2)}</span>`;
      const c2 = viewMode === "delta_vol"
        ? `<span class="c2">${r.total_btc.toFixed(2)}</span>`
        : `<span class="c2">${r.ask_exec_btc.toFixed(2)}</span>`;
      return `<div class="${cls}"><span class="heat" style="width:${pct.toFixed(1)}%;background:${heatBg}"></span><span class="px">${r.bin_lo.toFixed(0)}</span>${c1}${c2}</div>`;
    }).join("");

    const shiftTxt = b.bpoc_shift_usd != null ? `${b.bpoc_shift_usd >= 0 ? "+" : ""}$${b.bpoc_shift_usd.toFixed(0)}` : "—";
    const covCls = b.bar_coverage_state === "COMPLETE" ? "badge-ok" : "badge-warn";
    return `
      <div class="bar-card">
        <div class="bar-head mono">
          <span>${b.open_utc.slice(11, 16)}Z / ${b.open_sgt.slice(11, 16)} SGT</span>
          <span>
            <span class="badge ${covCls}">${b.minutes_covered}/${b.expected_minutes}m</span>
            <span class="badge ${b.bar_state === "CLOSED" ? "badge-neutral" : "badge-accent"}">${b.bar_state}</span>
          </span>
        </div>
        <div class="lvl mono muted" style="background:transparent">${colHeader}</div>
        <div class="ladder-rows">${rowsHtml}</div>
        <div class="bar-footer mono">
          <span>Vol: <strong>${b.total_btc.toFixed(2)}</strong></span>
          <span>Δ: <strong class="${b.delta_btc >= 0 ? "pos" : "neg"}">${b.delta_btc >= 0 ? "+" : ""}${b.delta_btc.toFixed(2)} (${b.delta_pct.toFixed(1)}%)</strong></span>
          <span>Δ Min/Max: <strong>${b.delta_min_btc.toFixed(1)}/${b.delta_max_btc.toFixed(1)}</strong></span>
          <span>Δ Fin: <strong>${b.delta_finish_ratio.toFixed(2)}</strong></span>
          <span>bPOC: <strong>$${b.bpoc_usd.toFixed(0)} (${shiftTxt})</strong></span>
          <span>Conc/Rel: <strong>${b.bpoc_concentration_pct.toFixed(0)}% / ${b.bpoc_rel_pos.toFixed(2)}</strong></span>
          <span>CVD: <strong>${b.cumulative_delta_btc >= 0 ? "+" : ""}${b.cumulative_delta_btc.toFixed(1)}</strong></span>
          <span>Thin/Unf: <strong>${b.thin_bins_count} | ${b.unfinished_high ? "H" : "-"}${b.unfinished_low ? "L" : "-"}</strong></span>
        </div>
      </div>`;
  }).join("") || `<div class="muted">Awaiting executed aggTrades…</div>`;

  document.getElementById("stack-list").innerHTML = stacks.length ? stacks.join("") : `<li class="muted">No stacked imbalances in current window.</li>`;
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
  } else if (dateVal !== "LIVE") {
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
    ["sel-tick", "sel-date"].forEach((id) => {
      const el = document.getElementById(id);
      el.disabled = true;
      el.title = STATIC_TIP;
    });
  }

  document.getElementById("sel-tf").addEventListener("change", () => {
    const tf = document.getElementById("sel-tf").value;
    if (DEFAULT_TICK[tf]) document.getElementById("sel-tick").value = DEFAULT_TICK[tf];
    // Auto-switch to Net Delta | Vol for 1h (and back to Bid × Ask for 1m/5m/15m)
    document.getElementById("sel-view").value = tf === "1h" ? "delta_vol" : "bid_ask";
    fetchAll();
  });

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
