import {byId, el} from "./dom.js";
import {renderTask, specification} from "./task-form.js";
let datasets = [], selectedJob = null, previewed = null;
let previousList, previousDetail, revision = 0;
const names = {aggregate: "Grouped sum", filter: "Filter records", profile: "Column profile"};
async function api(path, options) {
  const response = await fetch("/api/" + path, options);
  const data = await response.json();
  if (!response.ok) throw Error(data.detail || response.statusText);
  return data;
}
function notice(message) { byId("notice").textContent = message; }
function options() {
  const columns = datasets.find(d => d.id === byId("dataset").value)?.columns || [];
  renderTask(columns);
  byId("delete-dataset").disabled = !columns.length;
  byId("submit-job").disabled = !columns.length;
}
async function loadDatasets(preferred) {
  datasets = await api("datasets");
  const field = byId("dataset");
  const previous = preferred || field.value;
  field.replaceChildren(...datasets.map(d => new Option(d.name, d.id)));
  if (datasets.some(d => d.id === previous)) field.value = previous;
  options();
}
byId("end-session").onclick = async () => {
  if (!confirm("End this session and remove its temporary files after queued jobs finish?")) return;
  try {
    await api("session/end", {method: "POST"});
    await loadDatasets(); await refresh(); notice("Session ended");
  } catch (error) { notice(error.message); }
};
byId("delete-dataset").onclick = async () => {
  if (!confirm("Delete the selected dataset?")) return;
  try {
    await api("datasets/" + byId("dataset").value, {method: "DELETE"});
    await loadDatasets(); notice("Dataset deleted");
  } catch (error) { notice(error.message); }
};
byId("dataset").onchange = options;
byId("task").onchange = options;
byId("upload-form").onsubmit = async event => {
  event.preventDefault();
  const button = event.submitter;
  button.disabled = true;
  try {
    const file = byId("file").files[0];
    notice("Uploading " + file.name + "…");
    const dataset = await api("datasets?name=" + encodeURIComponent(file.name), {method: "POST", body: file});
    await loadDatasets(dataset.id);
    notice("Uploaded " + dataset.name);
  } catch (error) { notice(error.message); }
  finally { button.disabled = false; }
};
byId("job-form").onsubmit = async event => {
  event.preventDefault();
  try {
    const spec = specification();
    const job = await api("jobs", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({dataset_id: byId("dataset").value, spec})});
    selectedJob = job.id;
    notice("Queued job " + job.id.slice(0, 8));
    await refresh();
  } catch (error) { notice(error.message); }
};
async function details(job) {
  byId("detail-panel").hidden = false;
  const metrics = el("div"); metrics.className = "metrics";
  for (const [label, number] of [["Rows processed", job.processed], [job.spec.task === "filter" ? "Rows excluded" : "Rows skipped", job.skipped],
    ["Rows included", job.processed - job.skipped], ["Workers", job.workers ?? "—"],
    ["Elapsed", job.elapsed.toFixed(2) + " s"], ["Rows / sec", job.elapsed ? Math.round(job.processed / job.elapsed) : "—"]]) {
    const item = el("div", label); item.className = "metric";
    item.append(el("strong", number)); metrics.append(item);
  }
  byId("details").replaceChildren(metrics);
  if (job.error) byId("details").append(el("p", job.error));
  if (job.available) {
    const link = el("a", "Download CSV"); link.className = "download";
    link.href = "/api/jobs/" + job.id + "/result"; byId("details").append(link);
  }
  if (job.available) {
    const remove = el("button", "Delete result"); remove.className = "secondary";
    remove.onclick = async () => {
      if (!confirm("Delete this result CSV? Job metrics will remain available.")) return;
      try {
        await api("jobs/" + job.id + "/result", {method: "DELETE"}); await refresh();
      } catch (error) { notice(error.message); }
    };
    byId("details").append(remove);
  } else if (job.status === "completed") {
    byId("details").append(el("p", "Result file expired or deleted."));
  }
  if (!job.available) {
    previewed = null; byId("preview").replaceChildren();
  } else if (previewed !== job.id) {
    const data = await api("jobs/" + job.id + "/preview");
    if (selectedJob !== job.id) return;
    const table = el("table");
    const head = table.createTHead().insertRow();
    data.columns.forEach(v => head.append(el("th", v)));
    const body = table.createTBody();
    data.rows.forEach(row => { const tr = body.insertRow(); row.forEach(v => tr.insertCell().textContent = v); });
    byId("preview").replaceChildren(table); previewed = job.id;
  }
}
async function refresh() {
  const version = ++revision;
  const jobs = await api("jobs");
  if (version !== revision) return;
  selectedJob ??= jobs[0]?.id;
  const listKey = JSON.stringify([selectedJob, jobs.map(job => [job.id, job.status])]);
  if (previousList !== listKey) {
    previousList = listKey;
    const list = jobs.map(job => {
      const button = el("button"); button.className = "job";
      button.setAttribute("aria-pressed", String(job.id === selectedJob));
      const badge = el("span", job.status); badge.className = "status";
      button.append(el("span", names[job.spec.task] + " · " + job.dataset_name + " · " + job.id.slice(0, 8)), badge);
      button.onclick = () => { selectedJob = job.id; refresh().catch(e => notice(e.message)); };
      return button;
    });
    byId("jobs").replaceChildren(...(list.length ? list : [el("p", "Your submitted jobs will appear here.")]));
  }
  const job = jobs.find(j => j.id === selectedJob);
  const detailKey = JSON.stringify(job);
  if (job && previousDetail !== detailKey) {
    await details(job);
    if (version === revision) previousDetail = detailKey;
  }
}
async function poll() {
  try { await refresh(); } catch (error) { notice(error.message); }
  setTimeout(poll, 1500);
}
loadDatasets().catch(error => notice(error.message));
poll();
