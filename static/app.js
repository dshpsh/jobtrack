"use strict";

const state = {
  meta: null,
  sortables: [],
  dumpPollTimer: null,
  dumpErrors: [],
};

const $ = (sel) => document.querySelector(sel);

function toast(message, isError = false) {
  const el = $("#toast");
  el.textContent = message;
  el.classList.toggle("error", isError);
  el.hidden = false;
  clearTimeout(el._timer);
  el._timer = setTimeout(() => { el.hidden = true; }, 3000);
}

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

function filtersFromInputs() {
  return {
    q: $("#f-q").value.trim(),
    location: $("#f-location").value,
    remote: $("#f-remote").checked ? "true" : "",
    salary_min: $("#f-salary").value,
    source: $("#f-source").value,
    fit: $("#f-fit").value,
    show_closed: $("#f-closed").checked ? "true" : "false",
  };
}

function syncFiltersToUrl(filters) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value && value !== "false" || (key === "show_closed" && value === "false")) {
      params.set(key, value);
    }
  }
  const qs = params.toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
}

function applyFiltersFromUrl() {
  const params = new URLSearchParams(location.search);
  if (params.has("q")) $("#f-q").value = params.get("q");
  if (params.has("location")) $("#f-location").value = params.get("location");
  if (params.has("remote")) $("#f-remote").checked = params.get("remote") === "true";
  if (params.has("salary_min")) $("#f-salary").value = params.get("salary_min");
  if (params.has("source")) $("#f-source").value = params.get("source");
  if (params.has("fit")) $("#f-fit").value = params.get("fit");
  if (params.has("show_closed")) $("#f-closed").checked = params.get("show_closed") !== "false";
}

function formatSalary(card) {
  if (card.salary_eur_min || card.salary_eur_max) {
    const min = card.salary_eur_min, max = card.salary_eur_max;
    let range;
    if (min && max && min !== max) range = `${min.toLocaleString("en-GB")}–${max.toLocaleString("en-GB")}`;
    else if (min && max) range = min.toLocaleString("en-GB");
    else if (min) range = `from ${min.toLocaleString("en-GB")}`;
    else range = `up to ${max.toLocaleString("en-GB")}`;
    return `${range} €/month`;
  }
  return card.salary_raw || "";
}

const SOURCE_SHORT = { telegram: "TG", linkedin: "LI", manual: "M", scout: "SC" };

const FIT_EMOJI = { strong: "🟢", maybe: "🟡" };

function fitLabel(fit) {
  const found = (state.meta?.fits || []).find((f) => f.key === fit);
  return found ? found.label : fit;
}

function renderCard(card) {
  const el = document.createElement("div");
  el.className = "card";
  el.dataset.id = card.vacancy_id;

  const salary = formatSalary(card);
  const posted = card.posted_at ? new Date(card.posted_at).toLocaleDateString("en-GB") : "";
  el.innerHTML = `
    <div class="card-title"></div>
    <div class="card-company"></div>
    <div class="card-row">
      ${card.location ? '<span class="badge badge-loc"></span>' : ""}
      ${salary ? '<span class="salary"></span>' : ""}
    </div>
    <div class="card-footer">
      <span class="badge badge-fit" hidden></span>
      <span class="badge badge-source"></span>
      ${card.possible_duplicate ? '<span class="badge badge-dup" title="Same company and position">possible duplicate</span>' : ""}
      <span class="posted">${posted}</span>
    </div>`;
  el.querySelector(".badge-source").textContent = SOURCE_SHORT[card.source] || card.source;
  if (FIT_EMOJI[card.fit]) {
    const fitEl = el.querySelector(".badge-fit");
    fitEl.hidden = false;
    fitEl.textContent = FIT_EMOJI[card.fit];
    fitEl.classList.add(`fit-${card.fit}`);
    fitEl.title = fitLabel(card.fit);
  }
  el.querySelector(".card-title").textContent = card.position || "(untitled)";
  el.querySelector(".card-company").textContent = card.company || "";
  if (card.location) el.querySelector(".badge-loc").textContent = card.location;
  if (salary) {
    const salaryEl = el.querySelector(".salary");
    salaryEl.textContent = salary;
    if (card.salary_raw) salaryEl.title = card.salary_raw;
  }
  el.addEventListener("click", () => openCardModal(card.vacancy_id));
  return el;
}

function renderBoard(board) {
  const container = $("#board");
  state.sortables.forEach((s) => s.destroy());
  state.sortables = [];
  container.innerHTML = "";

  const collapsedState = JSON.parse(sessionStorage.getItem("collapsed") || "{}");

  for (const column of board.columns) {
    const col = document.createElement("section");
    col.className = "column";
    col.dataset.status = column.status;
    const collapsed = collapsedState[column.status] ?? column.collapsed;
    if (collapsed) col.classList.add("collapsed");

    const header = document.createElement("header");
    header.className = "column-header";
    header.innerHTML = `<span class="column-title"></span><span class="count">${column.cards.length}</span>`;
    header.querySelector(".column-title").textContent = column.label;
    header.addEventListener("click", () => {
      col.classList.toggle("collapsed");
      collapsedState[column.status] = col.classList.contains("collapsed");
      sessionStorage.setItem("collapsed", JSON.stringify(collapsedState));
    });
    col.appendChild(header);

    const list = document.createElement("div");
    list.className = "card-list";
    for (const card of column.cards) list.appendChild(renderCard(card));
    col.appendChild(list);
    container.appendChild(col);

    state.sortables.push(new Sortable(list, {
      group: "board",
      animation: 150,
      onEnd: onDragEnd,
    }));
  }
}

async function onDragEnd(evt) {
  const toStatus = evt.to.closest(".column").dataset.status;
  const fromStatus = evt.from.closest(".column").dataset.status;
  if (toStatus === fromStatus) return;
  const id = evt.item.dataset.id;
  try {
    await api(`/api/vacancies/${id}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status: toStatus }),
    });
    refreshCounts();
  } catch (err) {
    evt.from.insertBefore(evt.item, evt.from.children[evt.oldIndex] || null);
    refreshCounts();
    toast(`Could not change status: ${err.message}`, true);
  }
}

function refreshCounts() {
  document.querySelectorAll(".column").forEach((col) => {
    col.querySelector(".count").textContent = col.querySelectorAll(".card").length;
  });
}

async function loadBoard() {
  const filters = filtersFromInputs();
  syncFiltersToUrl(filters);
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) if (value) params.set(key, value);
  try {
    const board = await api(`/api/board?${params}`);
    renderBoard(board);
  } catch (err) {
    toast(`Could not load the board: ${err.message}`, true);
  }
}

async function loadMeta() {
  state.meta = await api("/api/meta");
  const locSelect = $("#f-location");
  locSelect.querySelectorAll("option:not(:first-child)").forEach((o) => o.remove());
  for (const loc of state.meta.locations) {
    const opt = document.createElement("option");
    opt.value = loc;
    opt.textContent = loc;
    locSelect.appendChild(opt);
  }
  const srcSelect = $("#f-source");
  srcSelect.querySelectorAll("option:not(:first-child)").forEach((o) => o.remove());
  for (const src of state.meta.sources) {
    const opt = document.createElement("option");
    opt.value = src;
    opt.textContent = src;
    srcSelect.appendChild(opt);
  }
  const statusSelect = $("#m-status");
  statusSelect.innerHTML = "";
  for (const st of state.meta.statuses) {
    const opt = document.createElement("option");
    opt.value = st.key;
    opt.textContent = st.label;
    statusSelect.appendChild(opt);
  }
}

let modalVacancyId = null;

async function openCardModal(vacancyId) {
  try {
    const card = await api(`/api/vacancies/${vacancyId}`);
    modalVacancyId = vacancyId;
    $("#m-position").textContent = card.position || "(untitled)";
    $("#m-company").textContent = card.company || "";
    $("#m-location").textContent = card.location || "";
    $("#m-location").hidden = !card.location;
    $("#m-salary").textContent = formatSalary(card);
    $("#m-salary").title = card.salary_raw || "";
    $("#m-salary-raw").textContent = card.salary_raw || "";
    $("#m-salary-raw").hidden = !card.salary_raw;
    $("#m-source").textContent = SOURCE_SHORT[card.source] || card.source;
    const fitEl = $("#m-fit");
    if (FIT_EMOJI[card.fit]) {
      fitEl.hidden = false;
      fitEl.textContent = `${FIT_EMOJI[card.fit]} ${fitLabel(card.fit)}`;
      fitEl.className = `badge badge-fit fit-${card.fit}`;
    } else {
      fitEl.hidden = true;
    }
    $("#m-posted").textContent = card.posted_at ? new Date(card.posted_at).toLocaleString("en-GB") : "";
    const link = $("#m-url");
    if (card.url) { link.href = card.url; link.hidden = false; } else { link.hidden = true; }
    $("#m-description").textContent = card.description || "";
    $("#m-note").value = card.note || "";
    $("#m-status").value = card.status;
    $("#card-modal").hidden = false;
  } catch (err) {
    toast(err.message, true);
  }
}

async function saveCardModal() {
  try {
    await api(`/api/vacancies/${modalVacancyId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status: $("#m-status").value, note: $("#m-note").value }),
    });
    $("#card-modal").hidden = true;
    toast("Saved");
    loadBoard();
  } catch (err) {
    toast(err.message, true);
  }
}

async function saveManual() {
  const url = $("#manual-url").value.trim();
  const text = $("#manual-text").value.trim();
  if (!url || !text) { toast("Both a link and a description are required", true); return; }
  try {
    const result = await api("/api/vacancies/manual", {
      method: "POST",
      body: JSON.stringify({ url, text, fit: $("#manual-fit").value }),
    });
    $("#manual-modal").hidden = true;
    $("#manual-url").value = "";
    $("#manual-text").value = "";
    $("#manual-fit").value = "";
    toast(result.created ? "Job added" : "Job updated");
    loadBoard();
    loadMeta();
  } catch (err) {
    toast(err.message, true);
  }
}

function statusLabel(key) {
  const found = (state.meta?.statuses || []).find((s) => s.key === key);
  return found ? found.label : key;
}

function renderMetricsList(container, rows) {
  container.innerHTML = "";
  if (!rows.length) {
    container.textContent = "no data";
    return;
  }
  for (const [label, value] of rows) {
    const row = document.createElement("div");
    row.className = "metrics-row";
    const labelEl = document.createElement("span");
    labelEl.textContent = label;
    const valueEl = document.createElement("span");
    valueEl.className = "metrics-value";
    valueEl.textContent = value;
    row.append(labelEl, valueEl);
    container.appendChild(row);
  }
}

async function openMetricsModal() {
  try {
    const metrics = await api("/api/metrics");
    $("#metrics-new7d").textContent = `New in the last 7 days: ${metrics.new_last_7d}`;

    const funnel = $("#metrics-funnel");
    funnel.innerHTML = "";
    const maxReached = Math.max(1, ...metrics.funnel.map((s) => s.reached));
    for (const stage of metrics.funnel) {
      const row = document.createElement("div");
      row.className = "funnel-row";
      const bar = document.createElement("div");
      bar.className = "funnel-bar";
      bar.style.width = `${(stage.reached / maxReached) * 60}%`;
      const label = document.createElement("span");
      label.className = "funnel-label";
      label.textContent = `${statusLabel(stage.status)} — ${stage.reached} (${stage.conversion}%)`;
      row.append(bar, label);
      funnel.appendChild(row);
    }

    renderMetricsList(
      $("#metrics-statuses"),
      Object.entries(metrics.status_counts).map(([key, count]) => [statusLabel(key), String(count)]),
    );
    renderMetricsList(
      $("#metrics-avg-days"),
      Object.entries(metrics.avg_days_in_status).map(([key, days]) => [statusLabel(key), `${days} d`]),
    );
    $("#metrics-modal").hidden = false;
  } catch (err) {
    toast(`Could not load metrics: ${err.message}`, true);
  }
}

function updateDumpErrorsIndicator(perSource) {
  state.dumpErrors = Object.entries(perSource || {})
    .filter(([, s]) => (s.error_messages || []).length)
    .map(([src, s]) => [src, s.error_messages]);
  const total = state.dumpErrors.reduce((sum, [, messages]) => sum + messages.length, 0);
  const btn = $("#btn-dump-errors");
  btn.hidden = total === 0;
  if (total) btn.textContent = `⚠ Errors (${total})`;
  return total;
}

function openErrorsModal() {
  const list = $("#errors-list");
  list.innerHTML = "";
  for (const [src, messages] of state.dumpErrors) {
    const title = document.createElement("h3");
    title.className = "errors-source";
    title.textContent = `Source: ${src}`;
    list.appendChild(title);
    const ul = document.createElement("ul");
    ul.className = "errors-messages";
    for (const msg of messages) {
      const li = document.createElement("li");
      li.textContent = msg;
      ul.appendChild(li);
    }
    list.appendChild(ul);
  }
  $("#errors-modal").hidden = false;
}

async function triggerDump() {
  const btn = $("#btn-dump");
  try {
    await api("/api/dump", { method: "POST" });
    btn.disabled = true;
    $("#dump-spinner").hidden = false;
    state.dumpErrors = [];
    $("#btn-dump-errors").hidden = true;
    pollDumpStatus();
  } catch (err) {
    toast(err.message, true);
  }
}

function pollDumpStatus() {
  clearInterval(state.dumpPollTimer);
  state.dumpPollTimer = setInterval(async () => {
    try {
      const status = await api("/api/dump/status");
      if (!status.running) {
        clearInterval(state.dumpPollTimer);
        $("#btn-dump").disabled = false;
        $("#dump-spinner").hidden = true;
        const errorCount = updateDumpErrorsIndicator(status.per_source);
        if (errorCount) {
          toast("Import finished with errors. Click ⚠ Errors for details", true);
        } else {
          const parts = Object.entries(status.per_source || {})
            .map(([src, s]) => `${src}: +${s.new}`);
          toast(parts.length ? `Import finished. ${parts.join(", ")}` : "Import finished");
        }
        loadBoard();
        loadMeta();
      }
    } catch (err) {
      clearInterval(state.dumpPollTimer);
      $("#btn-dump").disabled = false;
      $("#dump-spinner").hidden = true;
    }
  }, 1500);
}

async function syncDumpState() {
  try {
    const status = await api("/api/dump/status");
    if (status.running) {
      $("#btn-dump").disabled = true;
      $("#dump-spinner").hidden = false;
      pollDumpStatus();
    } else {
      updateDumpErrorsIndicator(status.per_source);
    }
  } catch (err) {
    console.warn("dump status sync failed:", err.message);
  }
}

function debounce(fn, ms) {
  let timer;
  return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), ms); };
}

function init() {
  document.querySelectorAll("[data-close]").forEach((btn) =>
    btn.addEventListener("click", () => { btn.closest(".modal-backdrop").hidden = true; }));
  document.querySelectorAll(".modal-backdrop").forEach((bd) =>
    bd.addEventListener("click", (e) => { if (e.target === bd) bd.hidden = true; }));

  $("#btn-add").addEventListener("click", () => { $("#manual-modal").hidden = false; });
  $("#btn-metrics").addEventListener("click", openMetricsModal);
  $("#btn-dump").addEventListener("click", triggerDump);
  $("#btn-dump-errors").addEventListener("click", openErrorsModal);
  $("#m-save").addEventListener("click", saveCardModal);
  $("#manual-save").addEventListener("click", saveManual);

  $("#f-q").addEventListener("input", debounce(loadBoard, 300));
  $("#f-salary").addEventListener("input", debounce(loadBoard, 300));
  for (const id of ["#f-location", "#f-remote", "#f-source", "#f-fit", "#f-closed"]) {
    $(id).addEventListener("change", loadBoard);
  }

  loadMeta().then(() => {
    applyFiltersFromUrl();
    loadBoard();
  }).catch((err) => toast(err.message, true));
  syncDumpState();
}

init();
