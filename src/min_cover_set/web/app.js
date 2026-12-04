"use strict";

const $ = (id) => document.getElementById(id);
const form = $("settings-form");
const canvas = $("map");
const context = canvas.getContext("2d");
const modes = { generated: 2, geographic: 8 };
const statusLabels = {
  optimal: "Optimal", feasible: "Feasible", infeasible: "Infeasible",
  timeout: "Timeout", resource_limit: "Resource limit", error: "Error",
};
const completed = new Set(["optimal", "feasible"]);
const number = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
let options;
let coverageMode = "generated";
let view = "coverage";
let instance;
let results = [];
let selectedResult;
let selectedSite;
let hits = [];
let requestController;
let previewTimer;
let solving = false;

function element(tag, value) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  return node;
}

function externalLink(label, url) {
  try {
    const parsed = new URL(url);
    if (!["https:", "http:"].includes(parsed.protocol)) return null;
    const link = element("a", label);
    link.href = parsed.href;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    return link;
  } catch {
    return null;
  }
}

function updateCases() {
  const group = options.experiments.find((dataset) => dataset.id === $("dataset").value);
  $("case").replaceChildren(...(group?.cases ?? []).map(({ id, label }) => new Option(label, id)));
}

function populate(data) {
  options = data;
  $("algorithm-options").replaceChildren(...options.algorithms.map((algorithm) => {
    const label = element("label");
    label.className = "algorithm-option";
    const checkbox = element("input");
    checkbox.type = "checkbox";
    checkbox.name = "algorithm";
    checkbox.value = algorithm.id;
    checkbox.checked = ["greedy", "randomized_greedy"].includes(algorithm.id);
    label.append(checkbox, element("span", algorithm.label), element("span", algorithm.exact ? "Exact" : "Heuristic"));
    return label;
  }));
  $("dataset").replaceChildren(...options.experiments.map(({ id, label }) => new Option(label, id)));
  updateCases();
  modes.geographic = options.geography.default_radius ?? modes.geographic;
  $("geography-name").textContent = options.geography.name;
  $("geography-description").textContent = options.geography.description;
  for (const { label, url } of options.geography.sources ?? []) {
    const link = externalLink(label, url);
    if (link) {
      const item = element("li");
      item.append(link);
      $("geography-sources").append(item);
    }
  }
}

function currentMode() {
  return view === "experiments" ? "experiment" : coverageMode;
}

function updateRadius() {
  const geographic = coverageMode === "geographic";
  const input = $("radius");
  input.max = geographic ? 100 : 25;
  input.step = geographic ? "0.5" : "0.25";
  input.value = modes[coverageMode];
  $("radius-label").textContent = number.format(input.valueAsNumber);
  $("radius-unit").textContent = geographic ? "km" : "grid units";
}

function switchView() {
  const experiments = view === "experiments";
  const geographic = coverageMode === "geographic";
  $("page-title").textContent = experiments ? "Explore solver performance" : "Plan wireless coverage";
  $("page-description").textContent = experiments
    ? "Compare the runtime and solution size of each algorithm on the same instance."
    : "Find the smallest set of candidate sites that can cover every target.";
  $("settings-title").textContent = experiments ? "Experiment" : "Scenario";
  $("coverage-inputs").hidden = experiments;
  $("experiment-inputs").hidden = !experiments;
  $("generated-fields").hidden = geographic;
  $("geographic-fields").hidden = !geographic;
  for (const field of $("generated-fields").querySelectorAll("input")) {
    field.disabled = experiments || geographic;
  }
  $("map-card").hidden = experiments;
  $("experiment-card").hidden = !experiments;
  $("target-metric-label").textContent = experiments ? "Universe size" : "Targets";
  $("candidate-metric-label").textContent = experiments ? "Candidate subsets" : "Candidate sites";
  $("quality-metric-label").textContent = experiments ? "Incidence density" : "Coverable targets";
  $("cardinality-label").textContent = experiments ? "Subsets selected" : "Sites selected";
  $("solution-label").textContent = experiments ? "Selected subsets" : "Selected sites";
  $("comparison-description").textContent = experiments
    ? "Select a completed result to inspect its subsets."
    : "Select a completed result to highlight it on the map.";
  $("map-subtitle").textContent = geographic ? options?.geography.name ?? "Real geography" : "Generated grid";
  $("radius-description").textContent = geographic
    ? "Equal site costs. The distance model omits terrain, interference and measured signal strength."
    : "Coverage uses a straight-line distance from each site.";
  for (const button of document.querySelectorAll("button[data-view]")) {
    const active = button.dataset.view === view;
    button.classList.toggle("active", active);
    if (active) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  for (const button of document.querySelectorAll("button[data-mode]")) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === coverageMode));
  }
  updateRadius();
}

function selectedAlgorithms() {
  return Array.from(form.querySelectorAll('input[name="algorithm"]:checked'), (item) => item.value);
}

function payload() {
  const mode = currentMode();
  const data = { mode, algorithms: selectedAlgorithms() };
  if (mode === "experiment") {
    return { ...data, dataset: $("dataset").value, case: $("case").value };
  }
  if (mode === "geographic") return { ...data, radius: $("radius").valueAsNumber };
  return {
    ...data, width: $("width").valueAsNumber, height: $("height").valueAsNumber,
    candidates: $("candidates").valueAsNumber, seed: $("seed").valueAsNumber,
    radius: $("radius").valueAsNumber,
  };
}

function setNotice(text, error = false) {
  const notice = $("notice");
  notice.hidden = !text;
  notice.textContent = text;
  notice.classList.toggle("error", error);
}

function setSolving(active) {
  solving = active;
  $("run").disabled = active || !options || !selectedAlgorithms().length;
  for (const checkbox of $("algorithm-options").querySelectorAll("input")) checkbox.disabled = active;
  $("run").setAttribute("aria-busy", String(active));
  $("run").querySelector("span").textContent = active ? "Running comparison…" : "Run comparison";
  document.querySelector(".comparison").setAttribute("aria-busy", String(active));
}

function stopRequest() {
  clearTimeout(previewTimer);
  requestController?.abort();
  requestController = null;
  setSolving(false);
}

function clearScenario(message = "Updating scenario…") {
  instance = undefined;
  results = [];
  selectedResult = undefined;
  selectedSite = undefined;
  $("result-empty").textContent = "Run the selected algorithms to compare their solutions.";
  $("map-empty").textContent = message;
  $("instance-name").textContent = message;
  $("map-tooltip").hidden = true;
  setNotice("");
  renderInstance();
  renderResults();
}

function queuePreview(immediate = false) {
  stopRequest();
  if (!options) return;
  if (!form.checkValidity()) {
    clearScenario("Enter valid scenario settings to preview the map.");
    return;
  }
  clearScenario();
  if (immediate) void requestScenario("preview");
  else previewTimer = setTimeout(() => void requestScenario("preview"), 220);
}

async function requestScenario(action) {
  stopRequest();
  const isSolve = action === "solve";
  const controller = new AbortController();
  requestController = controller;
  if (isSolve) {
    results = [];
    selectedResult = undefined;
    selectedSite = undefined;
    setSolving(true);
    $("result-empty").textContent = "Running the selected algorithms…";
    renderResults();
    drawMap();
  }
  try {
    const response = await fetch(`/api/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload()),
      signal: controller.signal,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error ?? "The local server could not process this scenario.");
    if (requestController !== controller) return;
    instance = data.instance;
    results = data.results ?? [];
    selectedResult = results.find((result) => completed.has(result.status));
    selectedSite = undefined;
    renderInstance();
    renderResults();
  } catch (error) {
    if (requestController === controller && error.name !== "AbortError") {
      setNotice(error.message, true);
      $("map-empty").textContent = "Scenario unavailable.";
      $("result-empty").textContent = "The comparison could not be completed.";
    }
  } finally {
    if (requestController === controller) {
      requestController = null;
      setSolving(false);
    }
  }
}

function renderReference(reference) {
  const line = $("reference-line");
  line.replaceChildren();
  line.hidden = !reference || reference.kind === "unknown";
  if (line.hidden) return;
  const label = reference.kind === "optimal" ? "Known optimum" : "Published best-known value";
  line.append(element("strong", `${label} · ${reference.value}`));
  if (!reference.source) return;
  const url = reference.source.match(/https?:\/\/[^\s]+$/)?.[0];
  const note = url ? reference.source.slice(0, -url.length).trim() : reference.source;
  if (note) line.append(document.createTextNode(` — ${note}`));
  const link = url && externalLink("Source", url);
  if (link) line.append(document.createTextNode(" "), link);
}

function renderInstance() {
  const experiment = view === "experiments";
  const gap = instance?.uncoverable?.length ?? 0;
  $("target-count").textContent = instance ? number.format(instance.n) : "–";
  $("candidate-count").textContent = instance ? number.format(instance.m) : "–";
  const percentage = instance ? 100 * instance.density : 0;
  const coverable = instance ? `${number.format(instance.n - gap)} / ${number.format(instance.n)}` : "–";
  $("quality-stat").textContent = experiment ? (instance ? `${number.format(percentage)}%` : "–") : coverable;
  $("quality-stat").toggleAttribute("data-warning", Boolean(gap));
  $("map-empty").hidden = Boolean(instance);
  const notes = instance?.source_notes ?? [];
  $("map-notes").hidden = notes.length === 0;
  $("map-note-list").replaceChildren(...notes.map((note) => element("li", note)));
  if (instance) {
    updateMapSubtitle();
    $("instance-name").textContent = instance.family ? `${instance.label} · ${instance.family}` : instance.label;
    setNotice("");
    if (gap) {
      const firstGaps = instance.targets.filter((target) => instance.uncoverable.includes(target.id)).slice(0, 3);
      const exampleText = firstGaps.length
        ? ` ${firstGaps.map(({ label }) => label).join(", ")}${gap > firstGaps.length ? ", …" : "."}`
        : "";
      $("notice").setAttribute("role", "status");
      setNotice(`${gap} ${gap === 1 ? "target has" : "targets have"} no candidate within range.${exampleText} Increase the radius or change the scenario.`);
    }
  }
  renderReference(instance?.reference);
  drawMap();
}

function updateMapSubtitle() {
  if (!instance) return;
  const solution = selectedResult ? ` · ${selectedResult.label}` : "";
  $("map-subtitle").textContent = `${instance.label}${solution}`;
}

function formatTime(value) {
  if (value == null) return "–";
  if (value < 0.01) return "< 0.01 ms";
  if (value >= 1000) return `${number.format(value / 1000)} s`;
  return `${number.format(value)} ms`;
}

function selectResult(result) {
  selectedResult = result;
  selectedSite = undefined;
  for (const row of $("result-body").rows) {
    const selected = row.dataset.algorithm === result.algorithm;
    row.classList.toggle("active", selected);
    row.querySelector(".result-selector")?.setAttribute("aria-pressed", String(selected));
  }
  renderSolution();
  updateMapSubtitle();
  drawMap();
}

function renderResults() {
  const available = Boolean(results.length);
  $("result-empty").hidden = available;
  $("result-table").hidden = !available;
  $("result-body").replaceChildren(...results.map((result) => {
    const row = element("tr");
    const active = result === selectedResult;
    row.dataset.algorithm = result.algorithm;
    row.className = `result-row${active ? " active" : ""}`;
    const name = element("td");
    if (completed.has(result.status)) {
      const selector = element("button", result.label);
      selector.type = "button";
      selector.className = "result-selector";
      selector.setAttribute("aria-pressed", String(active));
      selector.addEventListener("click", () => selectResult(result));
      name.append(selector);
    } else {
      name.textContent = result.label;
      if (result.detail && result.status !== "infeasible") {
        const detail = element("small", result.detail);
        detail.className = "result-note";
        name.append(detail);
      }
    }
    const status = element("td");
    const pill = element("span", statusLabels[result.status] ?? result.status);
    pill.className = "status";
    pill.dataset.state = result.status;
    status.append(pill);
    const cardinality = element("td", result.cardinality == null ? "–" : number.format(result.cardinality));
    const time = element("td", formatTime(result.time_ms));
    cardinality.className = time.className = "number";
    row.append(name, status, cardinality, time);
    return row;
  }));
  renderSolution();
}

function focusSite(identifier) {
  selectedSite = selectedSite === identifier ? undefined : identifier;
  for (const button of $("solution-list").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.site === selectedSite));
  }
  drawMap();
}

function renderSolution() {
  const solution = $("solution");
  solution.hidden = !selectedResult;
  $("solution-list").replaceChildren();
  if (!selectedResult) return;
  $("solution-total").textContent = `(${number.format(selectedResult.cardinality)})`;
  const candidates = new Map(instance.candidates.map((candidate) => [candidate.id, candidate]));
  for (const identifier of selectedResult.selected) {
    const candidate = candidates.get(identifier);
    const item = element(candidate ? "button" : "span", candidate?.label ?? identifier);
    if (candidate) {
      item.type = "button";
      item.dataset.site = identifier;
      item.setAttribute("aria-pressed", String(selectedSite === identifier));
      item.addEventListener("click", () => focusSite(identifier));
    }
    $("solution-list").append(item);
  }
  if (selectedResult.selected.length === 0) $("solution-list").append(element("span", "Empty cover"));
}

function niceStep(value) {
  const factor = 10 ** Math.floor(Math.log10(value));
  return factor * ([1, 2, 5, 10].find((item) => item >= value / factor) ?? 10);
}

function pointCoordinates(point) {
  return Array.isArray(point) ? point : [point.x, point.y];
}

function drawMap() {
  hits = [];
  const width = canvas.clientWidth;
  const height = canvas.clientHeight;
  if (!context || !width || !height) return;
  const ratio = window.devicePixelRatio || 1;
  if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(height * ratio);
  }
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.fillStyle = "#edf4f2";
  context.fillRect(0, 0, width, height);
  if (!instance?.targets.length) return;

  const candidates = instance.candidates;
  const outline = instance.outline ?? [];
  const points = [...instance.targets, ...candidates, ...outline.flat()].map(pointCoordinates);
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const limits = {
    left: Math.min(...xs), right: Math.max(...xs),
    bottom: Math.min(...ys), top: Math.max(...ys),
  };
  const padding = Math.min(42, width * 0.13);
  const scale = Math.min(
    (width - 2 * padding) / Math.max(1, limits.right - limits.left),
    (height - 2 * padding) / Math.max(1, limits.top - limits.bottom),
  );
  const x = (horizontal) => width / 2 + (horizontal - (limits.left + limits.right) / 2) * scale;
  const y = (vertical) => height / 2 - (vertical - (limits.top + limits.bottom) / 2) * scale;
  const unitStep = niceStep(40 / scale);
  const gridStep = unitStep * scale;
  context.strokeStyle = "#d8e6e3";
  context.lineWidth = 1;
  context.beginPath();
  for (let column = x(limits.left) % gridStep; column <= width; column += gridStep) {
    context.moveTo(column, 0);
    context.lineTo(column, height);
  }
  for (let row = y(limits.top) % gridStep; row <= height; row += gridStep) {
    context.moveTo(0, row);
    context.lineTo(width, row);
  }
  context.stroke();

  for (const path of outline) {
    if (path.length < 2) continue;
    context.beginPath();
    for (const point of path) {
      const [horizontal, vertical] = pointCoordinates(point);
      context.lineTo(x(horizontal), y(vertical));
    }
    context.closePath();
    context.fillStyle = "#dfede8b0";
    context.fill();
    context.strokeStyle = "#728e87";
    context.stroke();
  }

  const chosen = new Set(selectedResult?.selected ?? []);
  const covered = new Set();
  const unreachable = new Set(instance.uncoverable);
  const focussed = candidates.find(({ id }) => id === selectedSite);
  const focusTargets = new Set(focussed?.targets ?? []);
  for (const candidate of candidates) {
    if (!chosen.has(candidate.id)) continue;
    for (const id of candidate.targets) covered.add(id);
    if (!$("show-radius").checked || !instance.radius) continue;
    context.beginPath();
    context.arc(x(candidate.x), y(candidate.y), instance.radius * scale, 0, Math.PI * 2);
    const highlight = candidate.id === selectedSite;
    context.fillStyle = highlight ? "#1c9a8140" : "#4aab9624";
    context.strokeStyle = highlight ? "#006853" : "#26795e80";
    context.lineWidth = highlight ? 2 : 1;
    context.fill();
    context.stroke();
  }

  for (const target of instance.targets) {
    const px = x(target.x);
    const py = y(target.y);
    const missing = unreachable.has(target.id);
    const inCover = covered.has(target.id);
    const highlight = focusTargets.has(target.id);
    context.strokeStyle = missing ? "#983f20" : highlight ? "#075b47" : inCover ? "#28705e" : "#496b76";
    context.fillStyle = missing ? "#f4af80" : highlight ? "#17856c" : inCover ? "#5aac95" : "#fbfdfc";
    context.lineWidth = highlight ? 2 : 1.3;
    context.beginPath();
    context.arc(px, py, highlight || missing ? 5 : 3.6, 0, Math.PI * 2);
    context.fill();
    context.stroke();
    hits.push({ x: px, y: py, label: `${target.label} · ${missing ? "outside every candidate radius" : inCover ? "covered by selected sites" : "target"}` });
  }

  for (const candidate of candidates) {
    const coLocated = hits.some((hit) => Math.abs(hit.x - x(candidate.x)) < 5 && Math.abs(hit.y - y(candidate.y)) < 5);
    const offset = coLocated ? 7 : 0;
    const px = x(candidate.x) + offset;
    const py = y(candidate.y) - offset;
    const selected = chosen.has(candidate.id);
    const highlight = candidate.id === selectedSite;
    const size = highlight ? 10 : selected ? 8 : 6;
    context.lineWidth = selected ? 1.5 : 1.1;
    context.strokeStyle = highlight ? "#07355b" : selected ? "#134e86" : "#557297";
    context.fillStyle = highlight ? "#1f5996" : selected ? "#286eac" : "#f8fbff";
    context.fillRect(px - size / 2, py - size / 2, size, size);
    context.strokeRect(px - size / 2, py - size / 2, size, size);
    const state = selected ? "selected site" : "candidate site";
    hits.push({ x: px, y: py, id: selected ? candidate.id : undefined, label: `${candidate.label} · ${state} · ${candidate.targets.length} targets in range` });
  }

  drawScale(width, height, gridStep, unitStep);
}

function drawScale(width, height, pixels, units) {
  const originX = 12;
  const originY = height - 19;
  context.lineWidth = 1.3;
  context.strokeStyle = "#3a5a64";
  context.fillStyle = "#3a5a64";
  context.beginPath();
  context.moveTo(originX, originY - 5);
  context.lineTo(originX, originY);
  context.lineTo(originX + pixels, originY);
  context.lineTo(originX + pixels, originY - 5);
  context.stroke();
  context.font = "10px system-ui, sans-serif";
  context.textAlign = "left";
  const unit = instance.mode === "geographic" ? "km" : units === 1 ? "grid unit" : "grid units";
  context.fillText(`${number.format(units)} ${unit}`, originX, originY + 13);
  if (instance.mode === "geographic") {
    const north = width - 18;
    context.beginPath();
    context.moveTo(north, 22);
    context.lineTo(north - 4, 33);
    context.lineTo(north + 4, 33);
    context.closePath();
    context.fill();
    context.textAlign = "center";
    context.fillText("N", north, 17);
  }
}

function hitAt(event) {
  const bounds = canvas.getBoundingClientRect();
  const px = event.clientX - bounds.left;
  const py = event.clientY - bounds.top;
  let nearest;
  let distance = 10;
  for (const point of hits) {
    const candidate = Math.hypot(point.x - px, point.y - py);
    if (candidate < distance) {
      nearest = point;
      distance = candidate;
    }
  }
  return nearest;
}

function showHit(point) {
  const tooltip = $("map-tooltip");
  tooltip.hidden = !point;
  tooltip.textContent = point?.label ?? "";
  canvas.style.cursor = point?.id ? "pointer" : "default";
}

new ResizeObserver(drawMap).observe($("map-wrap"));
$("show-radius").addEventListener("change", drawMap);
canvas.addEventListener("pointermove", (event) => showHit(hitAt(event)));
canvas.addEventListener("pointerleave", () => showHit(undefined));
canvas.addEventListener("click", (event) => {
  const point = hitAt(event);
  showHit(point);
  if (point?.id) focusSite(point.id);
});

for (const button of document.querySelectorAll("button[data-view]")) {
  button.addEventListener("click", () => {
    if (view === button.dataset.view) return;
    view = button.dataset.view;
    switchView();
    queuePreview(true);
  });
}
for (const button of document.querySelectorAll("button[data-mode]")) {
  button.addEventListener("click", () => {
    if (coverageMode === button.dataset.mode) return;
    coverageMode = button.dataset.mode;
    switchView();
    queuePreview(true);
  });
}
$("radius").addEventListener("input", () => {
  modes[coverageMode] = $("radius").valueAsNumber;
  $("radius-label").textContent = number.format(modes[coverageMode]);
  queuePreview();
});
for (const field of $("generated-fields").querySelectorAll("input")) {
  field.addEventListener("input", () => {
    if (field.id === "width" || field.id === "height") {
      const maximum = Math.min(120, $("width").valueAsNumber * $("height").valueAsNumber);
      if (Number.isFinite(maximum) && maximum >= 1) {
        $("candidates").max = maximum;
        if ($("candidates").valueAsNumber > maximum) $("candidates").value = maximum;
      }
    }
    queuePreview();
  });
}
$("dataset").addEventListener("change", () => {
  updateCases();
  queuePreview(true);
});
$("case").addEventListener("change", () => queuePreview(true));
$("algorithm-options").addEventListener("change", () => setSolving(solving));
form.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!solving && selectedAlgorithms().length && form.reportValidity()) void requestScenario("solve");
});

async function initialize() {
  try {
    const response = await fetch("/api/options");
    if (!response.ok) throw new Error("The local server could not load app settings.");
    populate(await response.json());
    switchView();
    if (currentMode() === "generated" && selectedAlgorithms().length) void requestScenario("solve");
    else queuePreview(true);
  } catch (error) {
    setNotice(error.message, true);
    $("map-empty").textContent = "Scenario unavailable.";
  }
}

void initialize();
