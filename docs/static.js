// Garden Tool — static client-side app (GitHub Pages, no server).
// Loads the pre-generated JSON bundle from /data/ and does everything locally.
"use strict";

const $ = (id) => document.getElementById(id);

let PLANTS = [];
let HP = null; // "hardiness profile" = locale config

const DP_LABELS = {
  temperature_min_f: "Min winter temp (°F)",
  frost_free_days_min: "Frost-free days (min)",
  precipitation_min_in: "Precip. min (in)",
  precipitation_max_in: "Precip. max (in)",
  moisture_use: "Moisture use",
  drought_tolerance: "Drought tolerance",
  shade_tolerance: "Shade tolerance",
  ph_min: "Soil pH min",
  ph_max: "Soil pH max",
  salinity_tolerance: "Salinity tolerance",
  fire_tolerance: "Fire tolerance",
  fertility_requirement: "Fertility need",
  caCO3_tolerance: "CaCO₃ tolerance",
  anaerobic_tolerance: "Anaerobic tolerance",
  cold_stratification_required: "Cold stratification",
  growth_rate: "Growth rate",
  height_mature_ft: "Mature height (ft)",
  active_growth_period: "Active growth period",
  bloom_period: "Bloom period",
  fruit_seed_period_begin: "Seed period begin",
  fruit_seed_period_end: "Seed period end",
  flower_color: "Flower color",
  foliage_color: "Foliage color",
  lifespan: "Lifespan",
};

// Persist layout preferences (view mode, columns, page size) across visits.
const VIEW_PREFS = (() => {
  try {
    return JSON.parse(localStorage.getItem("garden.view")) || {};
  } catch (e) {
    return {};
  }
})();

const state = {
  q: "",
  family: "",
  growth_habit: "",
  duration: "",
  native: false,
  min_temperature_f: "",
  moisture_use: "",
  shade_tolerance: "",
  sort_by: "planting_viability",
  sort_dir: "desc",
  view_mode: VIEW_PREFS.view_mode === "grid" ? "grid" : "list",
  columns: [2, 3, 4, 5].includes(VIEW_PREFS.columns) ? VIEW_PREFS.columns : 3,
  per_page: [12, 24, 48, 96].includes(VIEW_PREFS.per_page) ? VIEW_PREFS.per_page : 24,
  page: 1,
  total: 0,
};

let RESULTS = [];
let WEATHER = null; // cached Open-Meteo snapshot (client-side)

// Plants scoring at/above this are considered "viable to plant right now".
const VIABLE_MIN = 60;

function viabilityScore(p) {
  const v = p.viability;
  return v && typeof v.score === "number" ? v.score : null;
}

function isViable(p) {
  const s = viabilityScore(p);
  return s !== null && s >= VIABLE_MIN;
}

function viableIcon(p) {
  return isViable(p)
    ? `<span class="material-symbols-outlined viable-icon" title="Viable to plant now" aria-label="Viable to plant now">potted_plant</span>`
    : "";
}

async function loadJSON(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`Failed to load ${path}: ${res.status}`);
  return res.json();
}

async function init() {
  try {
    const [plants, facets, locale] = await Promise.all([
      loadJSON("data/plants.json"),
      loadJSON("data/facets.json"),
      loadJSON("data/locale.json"),
    ]);
    PLANTS = plants;
    HP = locale;
    $("locale-badge").innerHTML =
      `<strong>${locale.label}</strong><br>` +
      `USDA Zone ${locale.usda_zone} · ${locale.state}`;
    fillSelect("family", facets.families);
    fillSelect("growth_habit", facets.growth_habits);
    fillSelect("duration", facets.durations);
    fillSelect("moisture_use", facets.moisture_use);
    fillSelect("shade_tolerance", facets.shade_tolerance);
    bind();
    syncViewControls();
    syncSortLabels();
    await loadWeatherForAll();
    search();
  } catch (e) {
    $("locale-badge").textContent = "Data failed to load";
    $("result-count").textContent = "Error: " + e.message;
  }
}

function fillSelect(id, values) {
  const sel = $(id);
  values.forEach((v) => {
    const o = document.createElement("option");
    o.value = v;
    o.textContent = v;
    sel.appendChild(o);
  });
}

function matches(p) {
  const q = state.q.toLowerCase();
  if (q) {
    const hay = [p.common_name, p.scientific_name, p.symbol, p.family]
      .filter(Boolean)
      .join(" ")
      .toLowerCase();
    if (!hay.includes(q)) return false;
  }
  if (state.family && p.family !== state.family) return false;
  if (state.growth_habit && !(p.growth_habits || []).includes(state.growth_habit)) return false;
  if (state.duration && !(p.durations || []).includes(state.duration)) return false;
  if (state.native && !p.is_native) return false;

  const dp = p.data_points || {};
  if (state.min_temperature_f) {
    const v = parseFloat(dp.temperature_min_f);
    if (!Number.isFinite(v) || v > parseFloat(state.min_temperature_f)) return false;
  }
  if (state.moisture_use && dp.moisture_use !== state.moisture_use) return false;
  if (state.shade_tolerance && dp.shade_tolerance !== state.shade_tolerance) return false;
  return true;
}

function sortPlants(list) {
  const key = state.sort_by;
  if (key === "planting_viability") {
    const descending = state.sort_dir === "desc";
    return list.slice().sort((a, b) => {
      const va = viabilityScore(a), vb = viabilityScore(b);
      if (va === null && vb === null) return 0;
      if (va === null) return 1;   // plants without a score sort last
      if (vb === null) return -1;
      return descending ? (vb - va) : (va - vb);
    });
  }
  const dir = state.sort_dir === "desc" ? -1 : 1;
  const val = (p) => {
    const v =
      key === "common_name" ? p.common_name || p.scientific_name :
      key === "scientific_name" ? p.scientific_name :
      key === "family" ? p.family :
      p.symbol;
    return (v || "").toLowerCase();
  };
  return list.slice().sort((a, b) => {
    const va = val(a), vb = val(b);
    return va < vb ? -1 * dir : va > vb ? 1 * dir : 0;
  });
}

function search() {
  RESULTS = sortPlants(PLANTS.filter(matches));
  state.total = RESULTS.length;
  state.page = Math.min(state.page, Math.max(1, Math.ceil(state.total / state.per_page)));
  renderResults();
  renderPagination();
}

function escapeHtml(s) {
  return (s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

function applyView() {
  const el = $("plant-list");
  el.classList.remove("list", "grid", "cols-2", "cols-3", "cols-4", "cols-5");
  el.classList.add(state.view_mode);
  if (state.view_mode === "grid") el.classList.add(`cols-${state.columns}`);
}

function saveViewPrefs() {
  try {
    localStorage.setItem("garden.view", JSON.stringify({
      view_mode: state.view_mode,
      columns: state.columns,
      per_page: state.per_page,
    }));
  } catch (e) { /* storage unavailable — ignore */ }
}

function setView(mode) {
  state.view_mode = mode === "grid" ? "grid" : "list";
  syncViewControls();
  saveViewPrefs();
}

function syncViewControls() {
  $("view-list").classList.toggle("active", state.view_mode === "list");
  $("view-grid").classList.toggle("active", state.view_mode === "grid");
  $("view-list").setAttribute("aria-pressed", String(state.view_mode === "list"));
  $("view-grid").setAttribute("aria-pressed", String(state.view_mode === "grid"));
  $("columns").value = String(state.columns);
  $("per_page").value = String(state.per_page);
  $("columns").disabled = state.view_mode === "list";
  applyView();
}

function renderResults() {
  const total = RESULTS.length;
  const start = total === 0 ? 0 : (state.page - 1) * state.per_page + 1;
  const end = Math.min(state.page * state.per_page, total);
  const range = total === 0 ? "" : ` · showing ${start}–${end}`;
  $("result-count").textContent =
    total === 1 ? "1 plant" : `${total} plants matching your filters${range}`;
  applyView();
  const el = $("plant-list");
  const pageItems = RESULTS.slice((state.page - 1) * state.per_page, state.page * state.per_page);
  if (!pageItems.length) {
    el.innerHTML = `<li class="empty">No plants match these filters. Try broadening your search.</li>`;
    return;
  }
  el.innerHTML = pageItems
    .map((p) => {
      const tags = [];
      if (p.family) tags.push(`<span class="tag family">${escapeHtml(p.family)}</span>`);
      if (p.is_native) tags.push(`<span class="tag native">Native</span>`);
      (p.growth_habits || []).forEach((h) => tags.push(`<span class="tag">${escapeHtml(h)}</span>`));
      (p.durations || []).forEach((d) => tags.push(`<span class="tag duration">${escapeHtml(d)}</span>`));
      const thumb = p.profile_image_url
        ? `<img class="thumb" src="${escapeHtml(p.profile_image_url)}" alt="" loading="lazy">`
        : `<div class="thumb thumb-placeholder">🌱</div>`;
      return `
        <li class="plant-card" data-symbol="${escapeHtml(p.symbol)}">
          ${viableIcon(p)}
          ${thumb}
          <div class="plant-card-body">
            <h3>${escapeHtml(p.common_name || p.scientific_name)}</h3>
            <div class="sci">${escapeHtml(p.scientific_name)}</div>
            <div class="meta">${tags.join("")}</div>
          </div>
        </li>`;
    })
    .join("");
  el.querySelectorAll(".plant-card").forEach((card) => {
    card.addEventListener("click", () => openDetail(card.dataset.symbol));
  });
}

function paginationItems(page, totalPages) {
  const items = [];
  if (totalPages <= 7) {
    for (let i = 1; i <= totalPages; i++) items.push(i);
    return items;
  }
  items.push(1);
  if (page > 3) items.push("…");
  for (let i = Math.max(2, page - 1); i <= Math.min(totalPages - 1, page + 1); i++) items.push(i);
  if (page < totalPages - 2) items.push("…");
  items.push(totalPages);
  return items;
}

function renderPagination() {
  const nav = $("pagination");
  const totalPages = Math.max(1, Math.ceil(state.total / state.per_page));
  if (state.total <= state.per_page) {
    nav.innerHTML = "";
    return;
  }
  const page = state.page;
  let html = `<button class="page-btn" data-page="${page - 1}" ${page === 1 ? "disabled" : ""} aria-label="Previous page">‹ Prev</button>`;
  for (const item of paginationItems(page, totalPages)) {
    if (item === "…") {
      html += `<span class="page-ellipsis">…</span>`;
    } else {
      html += `<button class="page-btn${item === page ? " active" : ""}" data-page="${item}" aria-current="${item === page ? "page" : "false"}">${item}</button>`;
    }
  }
  html += `<button class="page-btn" data-page="${page + 1}" ${page === totalPages ? "disabled" : ""} aria-label="Next page">Next ›</button>`;
  html += `<span class="page-info">${state.total} total</span>`;
  nav.innerHTML = html;
}

function openDetail(symbol) {
  const p = PLANTS.find((x) => x.symbol === symbol);
  if (!p) return;
  $("modal-body").innerHTML = renderDetail(p);
  $("modal").classList.remove("hidden");
  loadViability(p);
}

function renderDetail(p) {
  const dp = p.data_points || {};
  const tags = [];
  if (p.family) tags.push(`<span class="tag family">${escapeHtml(p.family)}</span>`);
  if (p.is_native) tags.push(`<span class="tag native">Native to USA</span>`);
  (p.growth_habits || []).forEach((h) => tags.push(`<span class="tag">${escapeHtml(h)}</span>`));
  (p.durations || []).forEach((d) => tags.push(`<span class="tag duration">${escapeHtml(d)}</span>`));

  const dpCards = Object.entries(DP_LABELS)
    .filter(([k]) => dp[k] !== undefined && dp[k] !== null && dp[k] !== "")
    .map(
      ([k, label]) =>
        `<div class="dp"><div class="k">${escapeHtml(label)}</div><div class="v">${escapeHtml(String(dp[k]))}</div></div>`
    )
    .join("");

  return `
    <h2>${escapeHtml(p.common_name || p.scientific_name)}</h2>
    <p class="sci">${escapeHtml(p.scientific_name)}</p>
    <div class="meta">${tags.join("")}</div>

    <div class="section-head">Growing conditions & care data</div>
    <div id="viability-box"></div>
    ${dpCards ? `<div class="dp-grid">${dpCards}</div>` : "<p>No detailed data points available.</p>"}

    <div class="section-head">About this data</div>
    <div class="api-hint">symbol: ${escapeHtml(p.symbol)}<br>source: USDA PLANTS Database (bundled snapshot)</div>

    <p class="source-link">
      Source: <a href="https://plants.usda.gov" target="_blank" rel="noopener">USDA PLANTS Database</a>
      — <a href="https://plants.usda.gov/home/plantProfile?symbol=${encodeURIComponent(p.symbol)}" target="_blank" rel="noopener">view full profile online</a>
    </p>
  `;
}

// ---- current weather + planting viability (computed client-side) ----

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

function seasonFactor(month, hemisphere) {
  let m = month;
  if (hemisphere === "south") m = ((m + 5) % 12) + 1;
  if ([4, 5, 6, 9, 10].includes(m)) return 1.0;
  if ([7, 8].includes(m)) return 0.7;
  if ([3, 11].includes(m)) return 0.5;
  return 0.0;
}

function seasonReason(month, factor) {
  if (factor >= 1.0) return `Month ${month} is a good planting window (spring/fall).`;
  if (factor >= 0.7) return `Month ${month} is midsummer — plantable but transplants face heat stress.`;
  if (factor >= 0.5) return `Month ${month} is a shoulder season — frost is still possible.`;
  return `Month ${month} is deep winter — not a planting season.`;
}

function frostThreshold(plantMin) {
  if (plantMin <= 20) return plantMin + 5;
  return Math.max(plantMin + 5, 32);
}

function daysUntil(mmdd, now) {
  if (!mmdd) return null;
  const parts = String(mmdd).split("-");
  if (parts.length < 2) return null;
  const m = parseInt(parts[0], 10);
  const d = parseInt(parts[1], 10);
  if (!Number.isFinite(m) || !Number.isFinite(d)) return null;
  const target = new Date(now.getFullYear(), m - 1, d);
  return Math.round((target - now) / 86400000);
}

function labelFor(score) {
  if (score == null) return "Unknown";
  if (score >= 80) return "Excellent";
  if (score >= 60) return "Good";
  if (score >= 40) return "Fair";
  if (score >= 20) return "Poor";
  return "Not recommended";
}

function normalizeWeather(raw) {
  const daily = raw.daily || {};
  const tmin = daily.temperature_2m_min || [];
  const tmax = daily.temperature_2m_max || [];
  const precip = daily.precipitation_sum || [];
  const mins = tmin.filter((v) => v != null);
  const maxs = tmax.filter((v) => v != null);
  const pvals = precip.filter((v) => v != null);
  return {
    forecast_low_f: mins.length ? Math.min(...mins) : null,
    forecast_high_f: maxs.length ? Math.max(...maxs) : null,
    forecast_precipitation_in: pvals.length ? pvals.reduce((a, b) => a + b, 0) : null,
    current: { temperature_f: (raw.current || {}).temperature_2m },
  };
}

async function fetchWeather() {
  if (WEATHER) return WEATHER;
  if (!HP || HP.latitude == null || HP.longitude == null) return null;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000); // fail fast if offline
  try {
    const params = new URLSearchParams({
      latitude: String(HP.latitude),
      longitude: String(HP.longitude),
      current: "temperature_2m,precipitation,weather_code",
      daily: "temperature_2m_max,temperature_2m_min,precipitation_sum",
      forecast_days: "10",
      temperature_unit: "fahrenheit",
      precipitation_unit: "inch",
      timezone: "auto",
    });
    const res = await fetch("https://api.open-meteo.com/v1/forecast?" + params.toString(), { signal: controller.signal });
    if (!res.ok) return null;
    const raw = await res.json();
    WEATHER = normalizeWeather(raw);
    return WEATHER;
  } catch (e) {
    return null; // offline / blocked: quietly omit viability
  } finally {
    clearTimeout(timer);
  }
}

function computeViability(dp, durations, weather, locale) {
  if (!weather) return null;
  const now = new Date();
  const month = now.getMonth() + 1;
  const hemisphere = (Number(locale.latitude || 0) < 0) ? "south" : "north";

  const plantMin = parseFloat(dp.temperature_min_f);
  const ffd = parseFloat(dp.frost_free_days_min);
  const isAnnualLike = (durations || []).some((d) => /annual|biennial/.test(String(d).toLowerCase()));
  const forecastLow = weather.forecast_low_f;
  const daysToFrost = daysUntil(locale.average_first_frost_date, now);
  const current = weather.current || {};

  const reasons = [];
  const season = seasonFactor(month, hemisphere);
  reasons.push(seasonReason(month, season));

  if (season <= 0) {
    return {
      score: 0,
      label: labelFor(0),
      reasons,
      weather: { current_temp_f: current.temperature_f, forecast_low_f: forecastLow, forecast_high_f: weather.forecast_high_f },
    };
  }

  let score = 100 * season;

  if (!Number.isFinite(plantMin)) {
    reasons.push("This plant's minimum temperature is not recorded, so frost safety was not assessed.");
  } else if (forecastLow == null) {
    reasons.push("Forecast low is unavailable, so frost safety was not assessed.");
  } else {
    const threshold = frostThreshold(plantMin);
    const safety = clamp((forecastLow - threshold) / 5 + 1, 0, 1);
    score -= 40 * (1 - safety);
    if (safety >= 1) reasons.push(`Forecast low (${forecastLow.toFixed(0)}°F) stays safely above this plant's cold limit (${plantMin.toFixed(0)}°F).`);
    else if (safety > 0) reasons.push(`Forecast low (${forecastLow.toFixed(0)}°F) is near this plant's cold limit (${plantMin.toFixed(0)}°F) — frost risk is marginal.`);
    else reasons.push(`Forecast low (${forecastLow.toFixed(0)}°F) is at/below this plant's cold limit (${plantMin.toFixed(0)}°F) — frost would damage it.`);
  }

  if (!isAnnualLike) {
    reasons.push("Perennial: it overwinters, so it does not need to mature before first frost.");
  } else if (!Number.isFinite(ffd)) {
    reasons.push("Frost-free-day requirement is not recorded, so time-to-maturity was not assessed.");
  } else if (daysToFrost == null) {
    reasons.push("Average first-frost date is not configured, so time-to-maturity was not assessed.");
  } else {
    const maturity = clamp(daysToFrost / ffd, 0, 1);
    score -= 30 * (1 - maturity);
    if (maturity >= 1) reasons.push(`About ${daysToFrost} days until the average first frost vs ${ffd.toFixed(0)} needed — enough time to mature.`);
    else if (maturity > 0) reasons.push(`Only about ${daysToFrost} days until the average first frost vs ${ffd.toFixed(0)} needed — it may not mature in time.`);
    else reasons.push(`The average first frost has already passed (${daysToFrost} days) — too late to mature this year.`);
  }

  return {
    score: Math.round(clamp(score, 0, 100)),
    label: labelFor(Math.round(clamp(score, 0, 100))),
    reasons,
    weather: { current_temp_f: current.temperature_f, forecast_low_f: forecastLow, forecast_high_f: weather.forecast_high_f },
  };
}

function renderViability(v) {
  if (!v || v.score === undefined) return "";
  const colors = {
    Excellent: "#2f855a",
    Good: "#2f855a",
    Fair: "#b7791f",
    Poor: "#c05621",
    "Not recommended": "#c53030",
  };
  const color = colors[v.label] || "#718096";
  const reasons = (v.reasons || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("");
  const bits = [];
  const w = v.weather || {};
  if (w.current_temp_f != null) bits.push(`now ${escapeHtml(String(w.current_temp_f))}°F`);
  if (w.forecast_low_f != null) bits.push(`${escapeHtml(String(w.forecast_low_f))}°F forecast low`);
  return `
    <div class="viability" style="border-left:4px solid ${color};background:${color}1a;margin:0 0 16px;padding:12px 14px;border-radius:8px;">
      <div style="font-weight:700;font-size:1.05rem;color:${color};margin-bottom:4px;">
        Planting viability now: ${escapeHtml(v.label)} (${v.score}/100)
      </div>
      ${bits.length ? `<div class="api-hint" style="margin:0 0 6px;">${bits.join(" · ")}</div>` : ""}
      ${reasons ? `<ul style="margin:6px 0 0 18px;padding:0;font-size:.92rem;">${reasons}</ul>` : ""}
    </div>
  `;
}

async function loadViability(p) {
  const box = $("viability-box");
  if (!box) return;
  try {
    const w = await fetchWeather();
    const v = computeViability(p.data_points || {}, p.durations || [], w, HP || {});
    box.innerHTML = renderViability(v);
  } catch (e) {
    box.innerHTML = ""; // quietly omit if weather is unavailable
  }
}

async function loadWeatherForAll() {
  try {
    const w = await fetchWeather();
    if (!w) return;
    for (const p of PLANTS) {
      p.viability = computeViability(p.data_points || {}, p.durations || [], w, HP || {});
    }
  } catch (e) {
    // Offline / weather unavailable: leave viability undefined (no icons, stable sort).
  }
}

function syncSortLabels() {
  const viab = state.sort_by === "planting_viability";
  const dir = $("sort_dir");
  if (dir && dir.options.length >= 2) {
    dir.options[0].textContent = viab ? "Least viable first" : "A → Z";
    dir.options[1].textContent = viab ? "Most viable first" : "Z → A";
  }
  if ($("sort_by")) $("sort_by").value = state.sort_by;
  if (dir) dir.value = state.sort_dir;
}

function bind() {
  const sync = (el, key) => {
    el.addEventListener("input", () => {
      state[key] = el.type === "checkbox" ? el.checked : el.value;
      state.page = 1;
      search();
    });
  };

  sync($("q"), "q");
  sync($("family"), "family");
  sync($("growth_habit"), "growth_habit");
  sync($("duration"), "duration");
  sync($("native"), "native");
  sync($("min_temperature_f"), "min_temperature_f");
  sync($("moisture_use"), "moisture_use");
  sync($("shade_tolerance"), "shade_tolerance");

  $("sort_by").addEventListener("change", (e) => {
    state.sort_by = e.target.value;
    state.page = 1;
    syncSortLabels();
    search();
  });
  $("sort_dir").addEventListener("change", (e) => {
    state.sort_dir = e.target.value;
    state.page = 1;
    search();
  });

  $("view-list").addEventListener("click", () => setView("list"));
  $("view-grid").addEventListener("click", () => setView("grid"));

  $("columns").addEventListener("change", (e) => {
    state.columns = parseInt(e.target.value, 10) || 3;
    applyView();
    saveViewPrefs();
  });

  $("per_page").addEventListener("change", (e) => {
    state.per_page = parseInt(e.target.value, 10) || 24;
    state.page = 1;
    saveViewPrefs();
    search();
  });

  $("pagination").addEventListener("click", (e) => {
    const btn = e.target.closest(".page-btn[data-page]");
    if (!btn || btn.disabled) return;
    const target = parseInt(btn.dataset.page, 10);
    const totalPages = Math.max(1, Math.ceil(state.total / state.per_page));
    if (target < 1 || target > totalPages || target === state.page) return;
    state.page = target;
    search();
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  $("reset").addEventListener("click", () => {
    state.q = "";
    state.family = "";
    state.growth_habit = "";
    state.duration = "";
    state.native = false;
    state.min_temperature_f = "";
    state.moisture_use = "";
    state.shade_tolerance = "";
    state.sort_by = "planting_viability";
    state.sort_dir = "desc";
    state.page = 1;
    ["q", "family", "growth_habit", "duration", "min_temperature_f", "moisture_use", "shade_tolerance"].forEach((id) => $(id).value = "");
    $("native").checked = false;
    syncSortLabels();
    search();
  });

  $("modal-close").addEventListener("click", () => $("modal").classList.add("hidden"));
  $("modal").addEventListener("click", (e) => { if (e.target === $("modal")) $("modal").classList.add("hidden"); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("modal").classList.add("hidden"); });
}

init();
