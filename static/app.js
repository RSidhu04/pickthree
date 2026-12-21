/* PickThree frontend. No framework: the server does all the math, this file only shows it. */
"use strict";

const state = {
  strategy: "flip",
  stress: false,
  includePending: false,
  view: "list",
  filters: { search: "", city: "", price: "", beds: "" },
  listings: [],
  pendingHidden: 0,
  assumptions: null,
  shortlist: [],
  selectedId: null,
  detailExtra: null,     // a listing fetched directly (e.g. pending, hidden from the list)
  showOtherMath: false,
  health: { ai_summaries: false },
  summaries: {},         // `${id}:${strategy}` -> { loading, summary, verified, mismatches, error }
};

const $ = (sel) => document.querySelector(sel);

/* ---------- formatting ---------- */

const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
));

function money(x) {
  if (x == null || Number.isNaN(x)) return "n/a";
  const s = `$${Math.round(Math.abs(x)).toLocaleString("en-US")}`;
  return x < 0 ? `−${s}` : s;
}

function moneyShort(x) {
  if (x == null || Number.isNaN(x)) return "n/a";
  const a = Math.abs(x);
  let s;
  if (a >= 1e6) s = `$${(a / 1e6).toFixed(1)}M`;
  else if (a >= 1e3) s = `$${(a / 1e3).toFixed(a >= 1e5 ? 0 : 1)}k`;
  else s = `$${Math.round(a)}`;
  return x < 0 ? `−${s}` : s;
}

function pct(x, digits = 1) {
  if (x == null || Number.isNaN(x)) return "n/a";
  const s = `${Math.abs(x * 100).toFixed(digits)}%`;
  return x < 0 ? `−${s}` : s;
}

const strategyName = (s) => (s === "flip" ? "flip" : "rental");

/* ---------- API ---------- */

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  let body = null;
  try { body = await res.json(); } catch { /* empty body */ }
  if (!res.ok) {
    let message = `Request failed (${res.status}).`;
    if (body && typeof body.detail === "string") message = body.detail;
    else if (body && Array.isArray(body.detail) && body.detail[0]) {
      const d = body.detail[0];
      const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : "";
      message = `${field ? `${field}: ` : ""}${d.msg}`;
    }
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  return body;
}

function toast(message) {
  const el = $("#toast");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 2600);
}

/* ---------- data loading ---------- */

async function loadListings() {
  const params = new URLSearchParams({
    strategy: state.strategy,
    stress: state.stress,
    include_pending: state.includePending,
  });
  const body = await api(`/api/listings?${params}`);
  state.listings = body.listings;
  state.pendingHidden = body.pending_hidden;
  state.assumptions = body.assumptions;
  fillCityFilter();
}

async function loadShortlist() {
  const params = new URLSearchParams({ strategy: state.strategy, stress: state.stress });
  const body = await api(`/api/shortlist?${params}`);
  state.shortlist = body.listings;
}

async function refresh() {
  try {
    await Promise.all([loadListings(), loadShortlist()]);
    $("#loading").hidden = true;
    if (state.selectedId && !findListing(state.selectedId)) await fetchDetail(state.selectedId);
    render();
  } catch (err) {
    $("#loading").hidden = false;
    $("#loading").textContent = `Could not load listings: ${err.message} Refresh the page to try again.`;
  }
}

async function fetchDetail(id) {
  try {
    const params = new URLSearchParams({ strategy: state.strategy, stress: state.stress });
    state.detailExtra = await api(`/api/listings/${encodeURIComponent(id)}?${params}`);
  } catch {
    state.detailExtra = null;
    state.selectedId = null;
  }
}

function findListing(id) {
  return state.listings.find((l) => l.id === id)
    || state.shortlist.find((l) => l.id === id)
    || (state.detailExtra && state.detailExtra.id === id ? state.detailExtra : null);
}

/* ---------- filters ---------- */

function fillCityFilter() {
  const select = $("#f-city");
  if (select.options.length > 1) return;
  const cities = [...new Set(state.listings.map((l) => `${l.city}, ${l.state}`))].sort();
  for (const c of cities) select.add(new Option(c, c));
}

function filtered() {
  const f = state.filters;
  const q = f.search.trim().toLowerCase();
  return state.listings.filter((l) => {
    if (q && !`${l.address} ${l.city} ${l.zip}`.toLowerCase().includes(q)) return false;
    if (f.city && `${l.city}, ${l.state}` !== f.city) return false;
    if (f.price && l.list_price > Number(f.price)) return false;
    if (f.beds && (l.beds ?? 0) < Number(f.beds)) return false;
    return true;
  });
}

/* ---------- shared pieces ---------- */

function evaluation(l, strategy = state.strategy) {
  return l.evaluations ? l.evaluations[strategy] : null;
}

function headline(l, strategy = state.strategy) {
  const ev = evaluation(l, strategy);
  if (!ev) return { big: "n/a", unit: "", sub: "Missing data" };
  const m = ev.metrics;
  if (strategy === "flip") {
    return { big: pct(m.roi), unit: "return", sub: `${money(m.net_profit)} projected profit` };
  }
  return { big: pct(m.cash_on_cash), unit: "cash-on-cash", sub: `${money(m.monthly_cash_flow)}/mo cash flow` };
}

function checksPill(ev) {
  if (!ev) return `<span class="checks-pill none">Can't rank</span>`;
  const cls = ev.passed === ev.total ? "all" : ev.passed === 0 ? "none" : "some";
  return `<span class="checks-pill ${cls}">${ev.passed}/${ev.total} checks</span>`;
}

function warnings(l) {
  return (l.issues || []).filter((i) => i.severity === "warning");
}

function warningFlag(l) {
  const n = warnings(l).length;
  return n ? `<span class="flag" title="${esc(warnings(l).map((w) => w.message).join(" "))}">⚠ ${n} to check</span>` : "";
}

function verdict(l) {
  const ev = evaluation(l);
  if (!ev) return { cls: "stop", text: "Can't judge: data missing" };
  const hasWarnings = warnings(l).length > 0;
  if (ev.passed === ev.total) {
    return hasWarnings
      ? { cls: "caution", text: "Looks good, if the data holds" }
      : { cls: "go", text: "Worth a closer look" };
  }
  if (ev.passed >= ev.total - 1) return { cls: "caution", text: "Borderline" };
  return { cls: "stop", text: "Pass on this one" };
}

/* ---------- list view ---------- */

function renderList() {
  const rows = filtered();
  const ranked = rows.filter((l) => l.rankable);
  const unranked = rows.filter((l) => !l.rankable);
  const top = ranked.slice(0, 3);
  const rest = ranked.slice(3);

  const topEl = $("#top-three");
  const restEl = $("#rest");

  if (!rows.length) {
    topEl.innerHTML = `<p class="empty">No listings match these filters. Clear a filter to see more.</p>`;
    restEl.innerHTML = "";
    return;
  }

  const filteredNote = rows.length < state.listings.length
    ? `Showing ${rows.length} of ${state.listings.length} listings. Rank numbers are out of all ${state.listings.filter((l) => l.rankable).length}.`
    : `Ranked for a ${strategyName(state.strategy)}: checks passed first, then ${state.strategy === "flip" ? "return on cash" : "cash-on-cash return"}.`;

  topEl.innerHTML = top.length ? `
    <h2 class="section-title">Look here first</h2>
    <p class="section-sub">${esc(filteredNote)}</p>
    <div class="top-three">
      ${top.map((l) => {
        const h = headline(l);
        return `
        <button type="button" class="pick" data-id="${esc(l.id)}" aria-pressed="${l.id === state.selectedId}">
          <span class="rank-numeral" aria-label="Rank ${l.rank}">${l.rank}</span>
          <span class="pick-address">${esc(l.address)}</span>
          <span class="pick-place">${esc(l.city)}, ${esc(l.state)}. ${money(l.list_price)}</span>
          <span class="pick-metric">${h.big}<small>${h.unit}</small></span>
          <span class="pick-sub">${esc(h.sub)}<br>${checksPill(evaluation(l))}${warningFlag(l)}</span>
        </button>`;
      }).join("")}
    </div>` : "";

  restEl.innerHTML = `
    ${rest.length ? `<h2 class="section-title">The rest</h2><div class="rows">${rest.map(rowHtml).join("")}</div>` : ""}
    ${unranked.length ? `
      <h2 class="section-title" style="margin-top:1.75rem">Can't rank for a ${strategyName(state.strategy)}</h2>
      <p class="section-sub">These are missing a number the math needs. Open one to see which.</p>
      <div class="rows">${unranked.map(rowHtml).join("")}</div>` : ""}
  `;
}

function rowHtml(l) {
  const h = headline(l);
  return `
    <button type="button" class="row${l.rankable ? "" : " unranked"}" data-id="${esc(l.id)}" aria-pressed="${l.id === state.selectedId}">
      <span class="row-rank">${l.rank ?? "–"}</span>
      <span class="row-address">${esc(l.address)}</span>
      <span class="row-metric">${h.big}</span>
      <span class="row-place">${esc(l.city)}, ${esc(l.state)}. ${money(l.list_price)}. ${esc(h.sub)}</span>
      <span class="row-checks">${checksPill(evaluation(l))}${warningFlag(l)}</span>
    </button>`;
}

/* ---------- detail ---------- */

function renderDetail() {
  const panel = $("#detail");
  const layout = document.querySelector(".layout");
  const l = state.selectedId ? findListing(state.selectedId) : null;
  if (!l) {
    panel.hidden = true;
    layout.classList.add("no-detail");
    document.body.style.overflow = "";
    return;
  }
  panel.hidden = false;
  layout.classList.remove("no-detail");
  if (window.matchMedia("(max-width: 959px)").matches) document.body.style.overflow = "hidden";

  const ev = evaluation(l);
  const v = verdict(l);
  const other = state.strategy === "flip" ? "rental" : "flip";
  const mathStrategy = state.showOtherMath ? other : state.strategy;
  const mathEv = evaluation(l, mathStrategy);
  const issues = l.issues || [];
  const a = state.assumptions || {};
  const rankable = state.listings.filter((x) => x.rankable).length;

  const facts = [
    [l.beds != null && `${l.beds} bd`, l.baths != null && `${l.baths} ba`, l.sqft && `${Number(l.sqft).toLocaleString()} sq ft`]
      .filter(Boolean).join(", "),
    [l.property_type, l.year_built && `built ${l.year_built}`].filter(Boolean).join(", "),
    `${l.status || "Unknown status"}, listed ${l.days_listed ?? "?"} days, from ${l.source || "unknown source"}`,
  ];

  let stressHtml = "";
  if (ev && ev.stress) {
    const sm = ev.stress.metrics;
    const what = `repairs run ${pct(a.stress_repairs_pct, 0)} over and the ${state.strategy === "flip" ? `ARV comes in ${pct(a.stress_arv_pct, 0)} low` : `rent comes in ${pct(a.stress_rent_pct, 0)} low`}`;
    const result = state.strategy === "flip"
      ? `profit is ${money(sm.net_profit)} (${pct(sm.roi)} return)`
      : `cash flow is ${money(sm.monthly_cash_flow)}/mo (${pct(sm.cash_on_cash)} cash-on-cash)`;
    stressHtml = state.stress
      ? `<p class="muted">Stress test is on, so every number here already assumes ${esc(what)}.</p>`
      : `<p>If ${esc(what)}, ${esc(result)} and it passes ${ev.stress.passed} of ${ev.stress.total} checks.</p>`;
  }

  const key = `${l.id}:${state.strategy}`;
  const s = state.summaries[key];
  let aiHtml = "";
  if (state.health.ai_summaries && ev) {
    aiHtml = `
      <h3>AI summary</h3>
      <div class="ai-summary">
        ${s && s.summary ? `
          <p>${esc(s.summary)}</p>
          ${s.verified
            ? `<p class="verified">✓ Every number matches the worksheet.</p>`
            : `<p class="unverified">✗ These numbers don't match the worksheet: ${esc(s.mismatches.join(", "))}. Trust the worksheet, not this summary.</p>`}
        ` : ""}
        ${s && s.error ? `<p class="unverified">${esc(s.error)}</p>` : ""}
        <button type="button" class="btn ghost" data-action="summary" ${s && s.loading ? "disabled" : ""}>
          ${s && s.loading ? "Writing summary…" : s && s.summary ? "Write a new summary" : "Write a summary"}
        </button>
        <p class="muted" style="font-size:var(--s-1)">Written by an AI from the numbers below, then checked against them automatically.</p>
      </div>`;
  }

  panel.innerHTML = `
    <div class="detail-head">
      <div>
        <h2 id="detail-title">${esc(l.address)}</h2>
        <p class="facts">${esc(l.city)}, ${esc(l.state)} ${esc(l.zip || "")}<br>${facts.map(esc).join("<br>")}</p>
      </div>
      <button type="button" class="icon-btn" data-action="close" aria-label="Close listing">✕</button>
    </div>

    <div class="verdict ${v.cls}">${esc(v.text)}</div>
    <p class="muted" style="margin:0">${l.rank ? `Ranked ${l.rank} of ${rankable} for a ${strategyName(state.strategy)}.` : `Not ranked for a ${strategyName(state.strategy)}.`}
      Asking ${money(l.list_price)}.</p>
    <p class="why">${esc(l.why)}</p>

    ${issues.map((i) => `<div class="notice ${i.severity === "info" ? "info" : i.severity === "error" ? "error" : ""}">${esc(i.message)}</div>`).join("")}

    ${ev ? `
      <h3>Checks for a ${strategyName(state.strategy)}</h3>
      <ul class="checklist">
        ${ev.checks.map((c) => `
          <li class="${c.passed ? "pass" : "fail"}">
            <span class="mark" aria-hidden="true">${c.passed ? "✓" : "✗"}</span>
            <span><span class="visually-hidden">${c.passed ? "Passes: " : "Fails: "}</span>${esc(c.label)}</span>
            <span class="detail-text">${esc(c.detail)}</span>
          </li>`).join("")}
      </ul>
      <h3>Stress test</h3>
      ${stressHtml}
    ` : ""}

    <h3>The math for a ${strategyName(mathStrategy)}</h3>
    ${mathEv ? `
      <table class="worksheet">
        <tbody>
          ${mathEv.worksheet.map((w) => `
            <tr class="${w.total ? "total" : ""}">
              <td>${esc(w.label)}<span class="formula">${esc(w.formula)}</span></td>
              <td>${esc(w.value)}</td>
            </tr>`).join("")}
        </tbody>
      </table>` : `<p class="muted">Can't compute: a required number is missing.</p>`}
    <button type="button" class="link-btn" data-action="other-math">
      ${state.showOtherMath ? `Back to the ${strategyName(state.strategy)} math` : `See the ${strategyName(other)} math too`}
    </button>
    <p class="muted" style="font-size:var(--s-1)">ARV, repairs and rent are estimates from the listing. Change the cost assumptions under Assumptions.</p>

    ${aiHtml}

    <div class="actions">
      ${l.shortlisted
        ? `<button type="button" class="btn ghost" data-action="unsave">Remove from shortlist</button>`
        : `<button type="button" class="btn" data-action="save">Add to shortlist</button>`}
    </div>
    ${l.shortlisted ? `
      <div class="note-box">
        <label for="note-input">Note</label>
        <textarea id="note-input" maxlength="2000" placeholder="What to check on a visit, questions for the agent">${esc(l.note || "")}</textarea>
        <div><button type="button" class="btn ghost" data-action="note">Save note</button></div>
      </div>` : ""}
  `;
}

function openDetail(id) {
  state.selectedId = id;
  state.showOtherMath = false;
  history.replaceState(null, "", `#${id}`);
  render();
  if (window.matchMedia("(max-width: 959px)").matches) {
    $("#detail [data-action='close']")?.focus();
  } else {
    $("#detail").scrollTop = 0;
  }
}

function closeDetail() {
  const id = state.selectedId;
  state.selectedId = null;
  history.replaceState(null, "", location.pathname);
  render();
  if (id) document.querySelector(`[data-id="${CSS.escape(id)}"]`)?.focus();
}

/* ---------- shortlist actions ---------- */

async function saveListing(id, note = "") {
  await api(`/api/shortlist/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ note }) });
}

async function onDetailAction(action) {
  const l = findListing(state.selectedId);
  if (!l) return;
  try {
    if (action === "close") return closeDetail();
    if (action === "other-math") { state.showOtherMath = !state.showOtherMath; return renderDetail(); }
    if (action === "save") { await saveListing(l.id, l.note || ""); toast("Added to shortlist"); }
    if (action === "unsave") {
      await api(`/api/shortlist/${encodeURIComponent(l.id)}`, { method: "DELETE" });
      toast("Removed from shortlist");
    }
    if (action === "note") {
      await saveListing(l.id, $("#note-input").value);
      toast("Note saved");
    }
    if (action === "summary") return requestSummary(l.id);
    await refresh();
  } catch (err) {
    toast(err.message);
  }
}

async function requestSummary(id) {
  const key = `${id}:${state.strategy}`;
  state.summaries[key] = { loading: true };
  renderDetail();
  try {
    const body = await api(`/api/listings/${encodeURIComponent(id)}/summary?strategy=${state.strategy}`, { method: "POST" });
    state.summaries[key] = { ...body, loading: false };
  } catch (err) {
    state.summaries[key] = { loading: false, error: err.message };
  }
  if (state.selectedId === id) renderDetail();
}

/* ---------- shortlist compare view ---------- */

function renderShortlist() {
  const el = $("#view-shortlist");
  const items = state.shortlist;
  $("#shortlist-count").textContent = items.length;
  if (!items.length) {
    el.innerHTML = `
      <h2 class="section-title">Shortlist</h2>
      <p class="empty">Nothing saved yet. Open a listing and choose Add to shortlist.</p>`;
    return;
  }

  const flip = (l) => l.evaluations.flip?.metrics;
  const rent = (l) => l.evaluations.rental?.metrics;
  const best = (values, higher) => {
    const nums = values.filter((v) => typeof v === "number");
    if (nums.length < 2) return null;
    return higher ? Math.max(...nums) : Math.min(...nums);
  };
  const row = (label, getter, fmt, higher, cellClass = "") => {
    const values = items.map((l) => { try { return getter(l); } catch { return null; } });
    const b = higher === undefined ? null : best(values, higher);
    return `<tr><td>${esc(label)}</td>${values.map((v) =>
      `<td class="${cellClass} ${b !== null && v === b ? "best" : ""}">${v == null ? "n/a" : esc(fmt(v))}</td>`).join("")}</tr>`;
  };
  const group = (label) => `<tr class="group"><td colspan="${items.length + 1}">${esc(label)}</td></tr>`;
  const checks = (l, s) => {
    const ev = l.evaluations[s];
    return ev ? `${ev.passed} of ${ev.total}` : "n/a";
  };

  el.innerHTML = `
    <h2 class="section-title">Shortlist</h2>
    <p class="section-sub">Side by side. The best value in each row is in green. ${state.stress ? "Stress test is on." : ""}</p>
    <div class="compare-wrap">
      <table class="compare">
        <thead>
          <tr><th>Listing</th>${items.map((l) => `
            <th><button type="button" data-id="${esc(l.id)}">${esc(l.address)}</button><br>
            <span class="muted">${esc(l.city)}, ${esc(l.state)}</span></th>`).join("")}</tr>
        </thead>
        <tbody>
          ${group("The house")}
          ${row("Asking price", (l) => l.list_price, money, false)}
          ${row("Repairs (estimate)", (l) => l.repair_estimate, money, false)}
          ${row("ARV (estimate)", (l) => l.arv_estimate, money)}
          ${row("Rent (estimate)", (l) => l.rent_estimate_monthly, (v) => `${money(v)}/mo`)}
          ${row("Beds and baths", (l) => `${l.beds} bd, ${l.baths} ba`, String)}
          ${row("Days listed", (l) => l.days_listed, String)}
          ${group("As a flip")}
          ${row("Projected profit", (l) => flip(l).net_profit, money, true)}
          ${row("Return on cash", (l) => flip(l).roi, (v) => pct(v), true)}
          ${row("Max offer, 70% rule", (l) => flip(l).max_offer_70, money)}
          ${row("Checks passed", (l) => checks(l, "flip"), String)}
          ${group("As a rental")}
          ${row("Cash flow", (l) => rent(l).monthly_cash_flow, (v) => `${money(v)}/mo`, true)}
          ${row("Cash-on-cash", (l) => rent(l).cash_on_cash, (v) => pct(v), true)}
          ${row("Cap rate", (l) => rent(l).cap_rate, (v) => pct(v), true)}
          ${row("Checks passed", (l) => checks(l, "rental"), String)}
          ${group("Watch out for")}
          ${row("Data warnings", (l) => (warnings(l).length ? warnings(l).map((w) => w.message.split(".")[0]).join("; ") : "None"), String, undefined, "wrap-cell")}
          <tr><td>Note</td>${items.map((l) => `<td class="note-cell">${esc(l.note || "")}</td>`).join("")}</tr>
        </tbody>
      </table>
    </div>`;
}

/* ---------- assumptions dialog ---------- */

const ASSUMPTION_GROUPS = [
  ["Flip", [
    ["purchase_closing_pct", "Buying costs", "pct", "Share of asking price"],
    ["holding_months", "Months to resell", "int", "Purchase to sale"],
    ["holding_cost_monthly_pct", "Holding cost per month", "pct", "Share of price: interest, tax, insurance, utilities"],
    ["selling_cost_pct", "Selling costs", "pct", "Share of ARV: commissions and closing"],
    ["seventy_rule_pct", "Max-offer rule", "pct", "Share of ARV, minus repairs"],
    ["min_flip_profit", "Minimum profit", "money", "Below this, the deal fails a check"],
    ["min_flip_roi", "Minimum return on cash", "pct", ""],
  ]],
  ["Rental", [
    ["down_payment_pct", "Down payment", "pct", "Share of price; repairs are paid in cash"],
    ["interest_rate", "Mortgage rate", "pct", "Annual, fixed"],
    ["loan_term_years", "Loan term (years)", "int", ""],
    ["rental_closing_pct", "Closing costs", "pct", "Share of price"],
    ["vacancy_pct", "Vacancy", "pct", "Share of gross rent"],
    ["management_pct", "Management", "pct", "Share of collected rent"],
    ["maintenance_capex_pct", "Maintenance and reserves", "pct", "Share of gross rent"],
    ["insurance_pct", "Insurance", "pct", "Yearly, share of all-in cost"],
    ["min_cash_on_cash", "Minimum cash-on-cash", "pct", ""],
    ["min_cap_rate", "Minimum cap rate", "pct", ""],
    ["one_percent_rule", "Rent-to-cost rule", "pct", "Monthly rent as a share of all-in cost"],
  ]],
  ["Stress test", [
    ["stress_repairs_pct", "Repairs overrun", "pct", ""],
    ["stress_arv_pct", "ARV shortfall", "pct", ""],
    ["stress_rent_pct", "Rent shortfall", "pct", ""],
  ]],
];

function inputFor(key, label, kind, hint, value) {
  const shown = kind === "pct" ? +(value * 100).toFixed(3) : value;
  const unit = kind === "pct" ? "%" : kind === "money" ? "$" : "";
  const step = kind === "pct" ? "0.01" : kind === "money" ? "1000" : "1";
  return `
    <label>
      <span>${esc(label)}</span>
      <span class="input-unit">
        ${unit === "$" ? "<span>$</span>" : ""}
        <input type="number" inputmode="decimal" step="${step}" name="${esc(key)}" data-kind="${kind}" value="${esc(shown)}" required>
        ${unit === "%" ? "<span>%</span>" : ""}
      </span>
      ${hint ? `<span class="hint">${esc(hint)}</span>` : ""}
    </label>`;
}

function renderAssumptionFields(a) {
  const taxes = Object.entries(a.tax_by_state).sort();
  $("#assumptions-fields").innerHTML = `
    ${ASSUMPTION_GROUPS.map(([title, fields]) => `
      <fieldset>
        <legend>${esc(title)}</legend>
        <div class="assumption-grid">
          ${fields.map(([key, label, kind, hint]) => inputFor(key, label, kind, hint, a[key])).join("")}
        </div>
      </fieldset>`).join("")}
    <fieldset>
      <legend>Property tax</legend>
      <p class="hint">Yearly, as a share of all-in cost. Rough statewide averages; counties vary.</p>
      <div class="assumption-grid">
        ${taxes.map(([st, rate]) => inputFor(`tax:${st}`, st, "pct", "", rate)).join("")}
        ${inputFor("default_tax_rate", "Other states", "pct", "", a.default_tax_rate)}
      </div>
    </fieldset>`;
}

function readAssumptionFields() {
  const out = { ...state.assumptions, tax_by_state: { ...state.assumptions.tax_by_state } };
  for (const input of $("#assumptions-fields").querySelectorAll("input")) {
    const raw = Number(input.value);
    if (input.value === "" || Number.isNaN(raw)) throw new Error("Every assumption needs a number.");
    const value = input.dataset.kind === "pct" ? raw / 100 : raw;
    if (input.name.startsWith("tax:")) out.tax_by_state[input.name.slice(4)] = value;
    else out[input.name] = input.dataset.kind === "int" ? Math.round(value) : value;
  }
  return out;
}

async function openAssumptions() {
  const body = await api("/api/assumptions");
  state.assumptions = body.assumptions;
  renderAssumptionFields(body.assumptions);
  $("#assumptions-error").hidden = true;
  $("#assumptions-dialog").showModal();
}

async function saveAssumptions(event) {
  event.preventDefault();
  const err = $("#assumptions-error");
  try {
    const body = readAssumptionFields();
    await api("/api/assumptions", { method: "PUT", body: JSON.stringify(body) });
    $("#assumptions-dialog").close();
    toast("Assumptions saved. List re-ranked.");
    await refresh();
  } catch (e) {
    err.textContent = e.message;
    err.hidden = false;
  }
}

async function resetAssumptions() {
  const body = await api("/api/assumptions/reset", { method: "POST" });
  state.assumptions = body.assumptions;
  renderAssumptionFields(body.assumptions);
  toast("Assumptions reset to defaults");
  await refresh();
}

/* ---------- top-level render ---------- */

function render() {
  for (const b of document.querySelectorAll("[data-strategy]")) {
    b.setAttribute("aria-checked", String(b.dataset.strategy === state.strategy));
  }
  for (const b of document.querySelectorAll("[data-view]")) {
    if (b.dataset.view === state.view) b.setAttribute("aria-current", "page");
    else b.removeAttribute("aria-current");
  }
  $("#view-list").hidden = state.view !== "list";
  $("#view-shortlist").hidden = state.view !== "shortlist";
  $("#filters").hidden = state.view !== "list";
  $("#pending-count").textContent = state.includePending ? "" : `(${state.pendingHidden} hidden)`;

  const note = $("#stress-note");
  const a = state.assumptions;
  note.hidden = !(state.stress && a);
  if (a) {
    note.textContent = `Stress test on: repairs ${pct(a.stress_repairs_pct, 0)} higher, ARV ${pct(a.stress_arv_pct, 0)} lower, rent ${pct(a.stress_rent_pct, 0)} lower. Every number uses these.`;
  }

  renderList();
  renderShortlist();
  renderDetail();
}

/* ---------- events ---------- */

function bind() {
  document.addEventListener("click", (e) => {
    const strategyBtn = e.target.closest("[data-strategy]");
    if (strategyBtn && strategyBtn.dataset.strategy !== state.strategy) {
      state.strategy = strategyBtn.dataset.strategy;
      refresh();
      return;
    }
    const viewBtn = e.target.closest("[data-view]");
    if (viewBtn) { state.view = viewBtn.dataset.view; render(); return; }

    const action = e.target.closest("#detail [data-action]");
    if (action) { onDetailAction(action.dataset.action); return; }

    const item = e.target.closest("[data-id]");
    if (item) { openDetail(item.dataset.id); }
  });

  $("#f-search").addEventListener("input", (e) => { state.filters.search = e.target.value; renderList(); });
  $("#f-city").addEventListener("change", (e) => { state.filters.city = e.target.value; renderList(); });
  $("#f-price").addEventListener("change", (e) => { state.filters.price = e.target.value; renderList(); });
  $("#f-beds").addEventListener("change", (e) => { state.filters.beds = e.target.value; renderList(); });
  $("#f-stress").addEventListener("change", (e) => { state.stress = e.target.checked; refresh(); });
  $("#f-pending").addEventListener("change", (e) => { state.includePending = e.target.checked; refresh(); });

  $("#open-assumptions").addEventListener("click", () => openAssumptions().catch((err) => toast(err.message)));
  $("#assumptions-form").addEventListener("submit", saveAssumptions);
  $("#assumptions-reset").addEventListener("click", () => resetAssumptions().catch((err) => toast(err.message)));
  $("#assumptions-dialog [data-close]").addEventListener("click", () => $("#assumptions-dialog").close());

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.selectedId && !$("#assumptions-dialog").open) closeDetail();
  });
}

async function init() {
  bind();
  try { state.health = await api("/api/health"); } catch { /* summaries stay off */ }
  const hashId = decodeURIComponent(location.hash.slice(1));
  if (hashId) state.selectedId = hashId;
  await refresh();
}

init();
