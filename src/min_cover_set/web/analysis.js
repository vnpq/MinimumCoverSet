const numbers = new Intl.NumberFormat("en", { maximumFractionDigits: 2 });
const timings = new Intl.NumberFormat("en", { maximumSignificantDigits: 3 });
const statusLabels = {
  infeasible: "Infeasible", timeout: "Timeout", resource_limit: "Resource limit", error: "Error",
};

function item(tag, className = "", label) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (label !== undefined) node.textContent = label;
  return node;
}

function isComplete(result) {
  return (result.status === "optimal" || result.status === "feasible") && Number.isFinite(result.cardinality);
}

function chartValue(result, field) {
  return isComplete(result) && Number.isFinite(result[field]) && result[field] >= 0
    ? result[field] : null;
}

function niceUpperBound(value) {
  const order = 10 ** Math.floor(Math.log10(value));
  const factor = [1, 2, 5, 10].find((candidate) => value / order <= candidate);
  return factor * order;
}

function chartScale(values, field) {
  const valid = values.filter((value) => value !== null);
  if (valid.length === 0) return null;
  const maximum = Math.max(...valid);
  const minimum = Math.min(...valid);
  const isTime = field === "time_ms";
  if (isTime && minimum > 0 && maximum / minimum >= 100) {
    const low = Math.floor(Math.log10(minimum));
    const high = Math.ceil(Math.log10(maximum));
    // Use a dot plot so positions encode elapsed time without implying a zero baseline.
    return {
      label: "Milliseconds · logarithmic scale",
      position: (value) => (Math.log10(value) - low) / (high - low),
      ticks: [10 ** low, 10 ** ((low + high) / 2), 10 ** high],
      log: true,
    };
  }
  const upper = niceUpperBound(maximum || (isTime ? 0.001 : 1));
  return {
    label: `${isTime ? "Milliseconds" : "Sites"} · linear scale`,
    position: (value) => value / upper,
    ticks: isTime || upper > 1 ? [0, upper / 2, upper] : [0, 1],
    log: false,
  };
}

function formatTime(value) {
  return value > 0 && value < 0.000001 ? value.toExponential(2) : timings.format(value);
}

function plot(title, field, results) {
  const isTime = field === "time_ms";
  const format = isTime ? formatTime : (value) => numbers.format(value);
  const values = results.map((result) => chartValue(result, field));
  const scale = chartScale(values, field);
  const figure = item("figure", "evaluation-plot");
  const caption = item("figcaption", "evaluation-caption");
  caption.append(item("strong", "", title), item("span", "", scale?.label ?? "No validated measurements"));
  figure.append(caption);
  const rows = item("ul", "evaluation-plot-data");
  for (const [index, result] of results.entries()) {
    const value = values[index];
    const row = item("li", "evaluation-plot-row");
    const labels = item("div", "evaluation-plot-labels");
    const score = value === null ? statusLabels[result.status] ?? "Unavailable"
      : `${format(value)}${isTime ? " ms" : ""}`;
    labels.append(item("span", "evaluation-method", result.label), item("span", "evaluation-value", score));
    row.append(labels);
    if (value !== null) {
      const track = item("div", "evaluation-track");
      const mark = item("span", scale.log ? "evaluation-dot" : "evaluation-bar");
      track.setAttribute("aria-hidden", "true");
      const percent = Math.min(100, Math.max(0, 100 * scale.position(value)));
      mark.style.setProperty("--evaluation-position", `${percent}%`);
      if (result.status === "optimal") mark.classList.add("evaluation-optimal");
      track.append(mark);
      row.append(track);
    } else {
      row.classList.add("evaluation-no-measurement");
    }
    rows.append(row);
  }
  figure.append(rows);
  if (scale) {
    const axis = item("div", "evaluation-axis");
    axis.setAttribute("aria-hidden", "true");
    axis.append(...scale.ticks.map((value) => {
      const tick = item("span", "", format(value));
      tick.style.setProperty("--evaluation-position", `${100 * scale.position(value)}%`);
      return tick;
    }));
    figure.append(axis);
  }
  return figure;
}

function metric(label, percentage, count) {
  const group = item("div", "evaluation-stat");
  group.append(item("dt", "", label), item("dd", "", percentage), item("dd", "evaluation-count", count));
  return group;
}

function signed(value) {
  return `${value > 0 ? "+" : ""}${numbers.format(value)}`;
}

function gapLabel(cardinality, baseline) {
  if (baseline == null || cardinality == null) return "—";
  const delta = cardinality - baseline;
  const sites = `${signed(delta)} ${Math.abs(delta) === 1 ? "site" : "sites"}`;
  return baseline === 0 ? sites : `${signed(100 * delta / baseline)}% (${sites})`;
}

function gapTable(results, comparison, instance) {
  const baseline = comparison?.best_cardinality ?? null;
  const optimum = comparison?.baseline_kind === "optimal";
  const container = item("div", "evaluation-gap");
  const table = item("table", "evaluation-gap-table");
  const title = baseline === null ? "No solver returned a valid cover."
    : `${optimum ? "Proven optimum" : "Smallest observed cover"} · ${numbers.format(baseline)} ${baseline === 1 ? "site" : "sites"}`;
  table.append(item("caption", "", title));
  const header = item("tr");
  const gapHeading = optimum ? "Optimality gap" : "Gap vs. smallest cover";
  for (const label of ["Algorithm", "Coverage", gapHeading]) {
    const cell = item("th", "", label);
    cell.scope = "col";
    header.append(cell);
  }
  const head = item("thead");
  head.append(header);
  const body = item("tbody");
  for (const result of results) {
    const row = item("tr");
    const method = item("th", "", result.label);
    method.scope = "row";
    const valid = isComplete(result);
    const coverage = valid && Number.isFinite(result.coverage_pct) && Number.isFinite(result.covered_targets)
      ? `${numbers.format(result.coverage_pct)}% (${numbers.format(result.covered_targets)}/${numbers.format(instance.n)})`
      : "—";
    row.append(method, item("td", "", coverage), item("td", "", gapLabel(valid ? result.cardinality : null, baseline)));
    body.append(row);
  }
  table.append(head, body);
  container.append(table);
  if (baseline === 0) container.append(item("p", "evaluation-note", "Percentage gaps are undefined for a zero-site reference."));
  return container;
}

function evaluationContent(results, comparison, instance) {
  const plots = item("div", "evaluation-plots");
  plots.append(plot("Cover size", "cardinality", results), plot("Solver time", "time_ms", results));
  const count = instance.n;
  const coverable = count - instance.uncoverable.length;
  const completed = results.filter(isComplete).length;
  const total = results.length;
  const stats = item("dl", "evaluation-stats");
  stats.append(
    metric("Targets in range", `${numbers.format(count ? 100 * coverable / count : 100)}%`, `${numbers.format(coverable)} / ${numbers.format(count)} targets`),
    metric("Solver completion rate", `${numbers.format(100 * completed / total)}%`, `${completed} / ${total} produced a valid cover`),
  );
  const explanation = item("p", "evaluation-note",
    "A method contributes size, coverage, or time only when it returns a valid cover. Time is measured for one solver run.");
  return [plots, stats, gapTable(results, comparison, instance), explanation];
}

const mount = document.getElementById("evaluation-mount");
if (mount) {
  const toggle = item("button", "evaluation-toggle", "Show charts and metrics");
  toggle.id = "evaluation-toggle";
  toggle.type = "button";
  const panel = item("section", "evaluation-panel");
  panel.id = "evaluation-panel";
  panel.setAttribute("aria-label", "Charts and evaluation metrics");
  toggle.setAttribute("aria-controls", panel.id);
  const expand = (expanded) => {
    panel.hidden = !expanded;
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.textContent = expanded ? "Hide charts and metrics" : "Show charts and metrics";
  };
  mount.hidden = true;
  expand(false);
  mount.append(toggle, panel);
  toggle.addEventListener("click", () => expand(panel.hidden));
  document.addEventListener("coverage:results", ({ detail: { results, comparison, instance } }) => {
    const available = Boolean(results?.length && instance);
    mount.hidden = !available;
    if (!available) {
      expand(false);
      panel.replaceChildren();
      return;
    }
    panel.replaceChildren(...evaluationContent(results, comparison, instance));
  });
}
