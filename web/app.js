// Garden Tool — front-end logic (zero dependencies)
"use strict";

const $ = (id) => document.getElementById(id);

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

// Plants scoring at/above this are considered "viable to plant right now".
const VIABLE_MIN = 60;

function isViable(p) {
  const v = p.planting_viability;
  return !!(v && typeof v.score === "number" && v.score >= VIABLE_MIN);
}

function viableIcon(p) {
  return isViable(p)
    ? `<span class="material-symbols-outlined viable-icon" title="Viable to plant now" aria-label="Viable to plant now">potted_plant</span>`
    : "";
}

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({ error: res.statusText }));
    throw new Error(err.error || res.statusText);
  }
  return res.json();
}

async function loadLocale() {
  try {
    const loc = await api("/api/locale");
    $("locale-badge").innerHTML =
      `<strong>${loc.label}</strong><br>` +
      `USDA Zone ${loc.usda_zone} · ${loc.state}`;
  } catch (e) {
    $("locale-badge").textContent = "Locale unavailable";
  }
}

async function loadFacets() {
  const f = await api("/api/facets");
  fillSelect("family", f.families);
  fillSelect("growth_habit", f.growth_habits);
  fillSelect("duration", f.durations);
  fillSelect("moisture_use", f.moisture_use);
  fillSelect("shade_tolerance", f.shade_tolerance.map((s) => s.charAt(0) + s.slice(1).toLowerCase()));
}

function fillSelect(id, values) {
  const sel = $(id);
  const current = sel.value;
  sel.innerHTML = "";
  const def = document.createElement("option");
  def.value = "";
  def.textContent = sel.id === "moisture_use" || sel.id === "shade_tolerance" ? "Any" : (sel.getAttribute("placeholder") || "All");
  sel.appendChild(def);
  for (const v of values) {
    const o = document.createElement("option");
    o.value = v;
    o.textContent = v;
    sel.appendChild(o);
  }
  sel.value = current;
}

function buildQuery() {
  const params = new URLSearchParams();
  if (state.q) params.set("q", state.q);
  if (state.family) params.set("family", state.family);
  if (state.growth_habit) params.set("growth_habit", state.growth_habit);
  if (state.duration) params.set("duration", state.duration);
  if (state.native) params.set("native", "true");
  if (state.min_temperature_f) params.set("min_temperature_f", state.min_temperature_f);
  if (state.moisture_use) params.set("moisture_use", state.moisture_use);
  if (state.shade_tolerance) params.set("shade_tolerance", state.shade_tolerance);
  params.set("sort_by", state.sort_by);
  params.set("sort_dir", state.sort_dir);
  params.set("limit", String(state.per_page));
  params.set("offset", String((state.page - 1) * state.per_page));
  return params.toString();
}

async function search() {
  try {
    const data = await api("/api/plants/search?" + buildQuery());
    state.total = data.total;
    renderResults(data.results, data.total);
    renderPagination();
  } catch (e) {
    $("result-count").textContent = "Error: " + e.message;
    $("plant-list").innerHTML = "";
    $("pagination").innerHTML = "";
  }
}

function escapeHtml(s) {
  return (s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

function applyView() {
  const list = $("plant-list");
  list.classList.remove("list", "grid", "cols-2", "cols-3", "cols-4", "cols-5");
  list.classList.add(state.view_mode);
  if (state.view_mode === "grid") list.classList.add(`cols-${state.columns}`);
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

function renderResults(plants, total) {
  const start = total === 0 ? 0 : (state.page - 1) * state.per_page + 1;
  const end = Math.min(state.page * state.per_page, total);
  const range = total === 0 ? "" : ` · showing ${start}–${end}`;
  $("result-count").textContent =
    total === 1 ? "1 plant" : `${total} plants matching your filters${range}`;
  applyView();
  const list = $("plant-list");
  if (!plants.length) {
    list.innerHTML = `<li class="empty">No plants match these filters. Try broadening your search.</li>`;
    return;
  }
  list.innerHTML = plants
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
  list.querySelectorAll(".plant-card").forEach((card) => {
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

async function openDetail(symbol) {
  try {
    const p = await api(`/api/plants/${encodeURIComponent(symbol)}`);
    $("modal-body").innerHTML = renderDetail(p);
    $("modal").classList.remove("hidden");
  } catch (e) {
    alert("Could not load plant detail: " + e.message);
  }
}

function renderViability(v) {
  if (!v || typeof v !== "object" || v.score === undefined) return "";
  const colors = {
    Excellent: "#2f855a",
    Good: "#2f855a",
    Fair: "#b7791f",
    Poor: "#c05621",
    "Not recommended": "#c53030",
  };
  const color = colors[v.label] || "#718096";
  const reasons = (v.reasons || []).map((r) => `<li>${escapeHtml(r)}</li>`).join("");
  const weatherBits = [];
  const w = v.weather || {};
  if (w.current_temp_f != null) weatherBits.push(`now ${escapeHtml(String(w.current_temp_f))}°F`);
  if (w.forecast_low_f != null) weatherBits.push(`${escapeHtml(String(w.forecast_low_f))}°F forecast low`);
  return `
    <div class="viability" style="border-left:4px solid ${color};background:${color}1a;margin:0 0 16px;padding:12px 14px;border-radius:8px;">
      <div style="font-weight:700;font-size:1.05rem;color:${color};margin-bottom:4px;">
        Planting viability now: ${escapeHtml(v.label)} (${v.score}/100)
      </div>
      ${weatherBits.length ? `<div class="api-hint" style="margin:0 0 6px;">${weatherBits.join(" · ")}</div>` : ""}
      ${reasons ? `<ul style="margin:6px 0 0 18px;padding:0;font-size:.92rem;">${reasons}</ul>` : ""}
    </div>
  `;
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

  const hero = p.profile_image_url
    ? `<img class="detail-hero" src="${escapeHtml(p.profile_image_url)}" alt="${escapeHtml(p.common_name || p.scientific_name)}">`
    : "";

  const galleryItems = (p.images || [])
    .filter((i) => i.thumbnail_url)
    .map(
      (i) =>
        `<a class="gallery-item" href="${escapeHtml(i.large_url || i.url || i.thumbnail_url)}" target="_blank" rel="noopener"` +
        ` title="${escapeHtml([i.photographer, i.location].filter(Boolean).join(" · "))}">` +
        `<img src="${escapeHtml(i.thumbnail_url)}" alt="${escapeHtml(i.title || p.common_name || p.scientific_name)}" loading="lazy"></a>`
    )
    .join("");
  const gallery = galleryItems
    ? `<div class="section-head">Photos (${(p.images || []).filter((i) => i.thumbnail_url).length})</div><div class="gallery">${galleryItems}</div><p class="photo-credit">Photos from the USDA PLANTS Database image library. Credit: USDA PLANTS and individual photographers.</p>`
    : "";

  return `
    <h2>${escapeHtml(p.common_name || p.scientific_name)}</h2>
    <p class="sci">${escapeHtml(p.scientific_name)}</p>
    <div class="meta">${tags.join("")}</div>
    ${hero}

    <div class="section-head">Growing conditions & care data</div>
    ${renderViability(dp.planting_viability)}
    ${dpCards ? `<div class="dp-grid">${dpCards}</div>` : "<p>No detailed data points available.</p>"}

    ${gallery}

    <div class="section-head">Use the API</div>
    <div class="api-hint">GET /api/plants/${escapeHtml(p.symbol)}<br>→ returns .data_points (temperature, moisture, sunlight, seasonality)</div>

    <p class="source-link">
      Source: <a href="${escapeHtml(p.source.url)}" target="_blank" rel="noopener">${escapeHtml(p.source.name)}</a>
      — <a href="${escapeHtml(p.source.profile_url)}" target="_blank" rel="noopener">view full profile</a>
    </p>
  `;
}

function bind() {
  const debounce = (fn, ms) => {
    let t;
    return (...args) => {
      clearTimeout(t);
      t = setTimeout(() => fn(...args), ms);
    };
  };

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
    ["q", "family", "growth_habit", "duration", "min_temperature_f", "moisture_use", "shade_tolerance"].forEach((id) => {
      $(id).value = "";
    });
    $("native").checked = false;
    syncSortLabels();
    search();
  });

  $("modal-close").addEventListener("click", () => $("modal").classList.add("hidden"));
  $("modal").addEventListener("click", (e) => {
    if (e.target === $("modal")) $("modal").classList.add("hidden");
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") $("modal").classList.add("hidden");
  });
}

async function init() {
  bind();
  syncViewControls();
  syncSortLabels();
  await Promise.all([loadLocale(), loadFacets()]);
  await search();
}

init();
