const IS_STATIC = Boolean(window.M2_STATIC_MODE);
const STATIC_DEFAULT_TICK = { "1m": "5", "5m": "10", "15m": "25" };
const STATIC_TIP = "Static 30m GitHub Pages snapshot; run python run.py locally on 127.0.0.1:8028 for live WebSocket & custom ticks";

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
  if (["LIVE_WS", "OK"].includes(s)) return "badge badge-ok";
  if (s === "STATIC_SNAPSHOT") return "badge badge-accent";
  if (["REST_POLL", "PARTIAL_CAPPED", "RECONNECTING", "DEGRADED"].includes(s)) return "badge badge-warn";
  return "badge badge-err";
}

function renderHealth(h) {
  const tp = document.getElementById("pill-transport");
  tp.textContent = h.transport_state;
  tp.className = pillClass(h.transport_state);
  document.getElementById("pill-coverage").textContent = `backfill: ${h.backfill_status} (${h.backfill_pages_used}p)`;
  document.getElementById("pill-trades").textContent = `Trades: ${h.buffered_trades}`;
  document.getElementById("pill-age").textContent = `Last age: ${h.last_trade_age_seconds ?? "—"}s`;
  document.getElementById("pill-archive").textContent = `Archived 5m today (UTC): ${h.archived_5m_bars_today}`;
}

function renderFootprint(env) {
  document.getElementById("pill-pack").textContent = `Pack #${env.pack_no}`;
  const grid = document.getElementById("ladder-grid");
  const stacks = [];
  grid.innerHTML = (env.bars || []).map((b) => {
    for (const st of (b.stacked_imbalances || [])) {
      stacks.push(`<li>${b.open_utc} | ${b.open_sgt} — <strong>${st.side}</strong> $${st.lo_usd.toFixed(0)}–$${st.hi_usd.toFixed(0)} (len=${st.stack_len}, vol=${st.total_btc.toFixed(3)} BTC)</li>`);
    }
    const rowsHtml = (b.levels || []).slice(0, 32).map((r) => {
      const cls = ["lvl", r.is_bpoc ? "is-bpoc" : "", r.imbalance_flag === "ask_dominant" ? "ask-dom" : "", r.imbalance_flag === "bid_dominant" ? "bid-dom" : ""].join(" ");
      return `<div class="${cls} mono"><span class="px">${r.bin_lo.toFixed(0)}</span><span class="bid">${r.bid_exec_btc.toFixed(2)}</span><span class="ask">${r.ask_exec_btc.toFixed(2)}</span></div>`;
    }).join("");
    return `
      <div class="bar-card">
        <div class="bar-head mono">
          <span>${b.open_utc.slice(11, 16)} UTC / ${b.open_sgt.slice(11, 16)} SGT</span>
          <span class="badge ${b.bar_state === "CLOSED" ? "badge-neutral" : "badge-accent"}">${b.bar_state}</span>
        </div>
        <div class="bar-stats mono">
          <span>Close: <strong>$${b.close_usd.toLocaleString()}</strong></span>
          <span>Delta: <strong>${b.delta_btc >= 0 ? "+" : ""}${b.delta_btc.toFixed(2)} (${b.delta_pct.toFixed(1)}%)</strong></span>
          <span>bPOC: <strong>$${b.bpoc_usd.toFixed(0)} (${b.bpoc_rel_pos.toFixed(2)})</strong></span>
          <span>Imb A/B: <strong>${b.ask_imbalance_count}/${b.bid_imbalance_count}</strong></span>
        </div>
        <div class="lvl mono muted" style="background:transparent"><span>Bin</span><span class="bid">BidEx</span><span class="ask">AskEx</span></div>
        <div class="ladder-rows">${rowsHtml}</div>
      </div>`;
  }).join("") || `<div class="muted">Awaiting executed aggTrades…</div>`;

  document.getElementById("stack-list").innerHTML = stacks.length ? stacks.join("") : `<li class="muted">No stacked imbalances in current window.</li>`;
}

async function fetchAll() {
  const tf = document.getElementById("sel-tf").value;
  const tickEl = document.getElementById("sel-tick");
  if (IS_STATIC && STATIC_DEFAULT_TICK[tf]) tickEl.value = STATIC_DEFAULT_TICK[tf];
  const tick = tickEl.value;
  const bars = Number(document.getElementById("sel-bars").value);
  const [rh, rf] = IS_STATIC
    ? await Promise.all([
        fetch("./data/health.json", { cache: "no-store" }),
        fetch(`./data/footprint_${encodeURIComponent(tf)}.json`, { cache: "no-store" }),
      ])
    : await Promise.all([
        fetch("/api/health"),
        fetch(`/api/footprint?tf=${encodeURIComponent(tf)}&bars=${encodeURIComponent(bars)}&tick=${encodeURIComponent(tick)}`),
      ]);
  if (rh.ok) renderHealth(await rh.json());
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
    const tickEl = document.getElementById("sel-tick");
    tickEl.disabled = true;
    tickEl.title = STATIC_TIP;
  }
  ["sel-tf", "sel-tick", "sel-bars"].forEach((id) => document.getElementById(id).addEventListener("change", fetchAll));
  document.getElementById("btn-refresh").addEventListener("click", fetchAll);

  const btnCopy = document.getElementById("btn-copy");
  btnCopy.addEventListener("click", async () => {
    const tf = document.getElementById("sel-tf").value;
    const tick = document.getElementById("sel-tick").value;
    const bars = document.getElementById("sel-bars").value;
    const orig = btnCopy.textContent;
    btnCopy.textContent = "Copying…";
    try {
      const r = IS_STATIC
        ? await fetch("./data/packet_5m.md", { cache: "no-store" })
        : await fetch(`/api/packet?tf=${encodeURIComponent(tf)}&bars=${encodeURIComponent(bars)}&tick=${encodeURIComponent(tick)}&format=md`);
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
  if (!IS_STATIC) setInterval(fetchAll, 2000);
});
