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

const state = {
  q: "",
  family: "",
  growth_habit: "",
  duration: "",
  native: false,
  min_temperature_f: "",
  moisture_use: "",
  shade_tolerance: "",
  sort_by: "common_name",
  sort_dir: "asc",
};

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
  const filtered = sortPlants(PLANTS.filter(matches));
  renderResults(filtered);
}

function escapeHtml(s) {
  return (s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

function renderResults(list) {
  $("result-count").textContent =
    list.length === 1 ? "1 plant" : `${list.length} plants matching your filters`;
  const el = $("plant-list");
  if (!list.length) {
    el.innerHTML = `<li class="empty">No plants match these filters. Try broadening your search.</li>`;
    return;
  }
  // limit displayed results for performance
  const display = list.slice(0, 300);
  if (list.length > display.length) {
    $("result-count").textContent =
      `${list.length} plants matching (showing first ${display.length} — refine your filters to see more)`;
  }
  el.innerHTML = display
    .map((p) => {
      const tags = [];
      if (p.family) tags.push(`<span class="tag family">${escapeHtml(p.family)}</span>`);
      if (p.is_native) tags.push(`<span class="tag native">Native</span>`);
      (p.growth_habits || []).forEach((h) => tags.push(`<span class="tag">${escapeHtml(h)}</span>`));
      return `
        <li class="plant-card" data-symbol="${escapeHtml(p.symbol)}">
          <h3>${escapeHtml(p.common_name || p.scientific_name)}</h3>
          <div class="sci">${escapeHtml(p.scientific_name)}</div>
          <div class="meta">${tags.join("")}</div>
        </li>`;
    })
    .join("");
  el.querySelectorAll(".plant-card").forEach((card) => {
    card.addEventListener("click", () => openDetail(card.dataset.symbol));
  });
}

function openDetail(symbol) {
  const p = PLANTS.find((x) => x.symbol === symbol);
  if (!p) return;
  $("modal-body").innerHTML = renderDetail(p);
  $("modal").classList.remove("hidden");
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
    ${dpCards ? `<div class="dp-grid">${dpCards}</div>` : "<p>No detailed data points available.</p>"}

    <div class="section-head">About this data</div>
    <div class="api-hint">symbol: ${escapeHtml(p.symbol)}<br>source: USDA PLANTS Database (bundled snapshot)</div>

    <p class="source-link">
      Source: <a href="https://plants.usda.gov" target="_blank" rel="noopener">USDA PLANTS Database</a>
      — <a href="https://plants.usda.gov/home/plantProfile?symbol=${encodeURIComponent(p.symbol)}" target="_blank" rel="noopener">view full profile online</a>
    </p>
  `;
}

function bind() {
  const sync = (el, key) => {
    el.addEventListener("input", () => {
      state[key] = el.type === "checkbox" ? el.checked : el.value;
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

  $("sort_by").addEventListener("change", (e) => { state.sort_by = e.target.value; search(); });
  $("sort_dir").addEventListener("change", (e) => { state.sort_dir = e.target.value; search(); });

  $("reset").addEventListener("click", () => {
    Object.keys(state).forEach((k) => {
      if (typeof state[k] === "boolean") state[k] = false;
      else state[k] = "";
    });
    state.sort_by = "common_name";
    state.sort_dir = "asc";
    ["q", "family", "growth_habit", "duration", "min_temperature_f", "moisture_use", "shade_tolerance", "sort_by", "sort_dir"].forEach((id) => $(id).value = "");
    $("native").checked = false;
    search();
  });

  $("modal-close").addEventListener("click", () => $("modal").classList.add("hidden"));
  $("modal").addEventListener("click", (e) => { if (e.target === $("modal")) $("modal").classList.add("hidden"); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") $("modal").classList.add("hidden"); });
}

init();
