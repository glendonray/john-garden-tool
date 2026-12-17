// Garden Tool — front-end logic (zero dependencies)
"use strict";

const $ = (id) => document.getElementById(id);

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
  params.set("limit", "200");
  return params.toString();
}

async function search() {
  try {
    const data = await api("/api/plants/search?" + buildQuery());
    renderResults(data.results, data.total);
  } catch (e) {
    $("result-count").textContent = "Error: " + e.message;
    $("plant-list").innerHTML = "";
  }
}

function escapeHtml(s) {
  return (s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

function renderResults(plants, total) {
  $("result-count").textContent =
    total === 1 ? "1 plant" : `${total} plants matching your filters`;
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
      const thumb = p.profile_image_url
        ? `<img class="thumb" src="${escapeHtml(p.profile_image_url)}" alt="" loading="lazy">`
        : `<div class="thumb thumb-placeholder">🌱</div>`;
      return `
        <li class="plant-card" data-symbol="${escapeHtml(p.symbol)}">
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

async function openDetail(symbol) {
  try {
    const p = await api(`/api/plants/${encodeURIComponent(symbol)}`);
    $("modal-body").innerHTML = renderDetail(p);
    $("modal").classList.remove("hidden");
  } catch (e) {
    alert("Could not load plant detail: " + e.message);
  }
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
    search();
  });
  $("sort_dir").addEventListener("change", (e) => {
    state.sort_dir = e.target.value;
    search();
  });

  $("reset").addEventListener("click", () => {
    Object.keys(state).forEach((k) => {
      if (typeof state[k] === "boolean") state[k] = false;
      else state[k] = "";
    });
    state.sort_by = "common_name";
    state.sort_dir = "asc";
    ["q", "family", "growth_habit", "duration", "min_temperature_f", "moisture_use", "shade_tolerance", "sort_by", "sort_dir"].forEach((id) => {
      $(id).value = "";
    });
    $("native").checked = false;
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
  await Promise.all([loadLocale(), loadFacets()]);
  await search();
}

init();
