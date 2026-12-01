"use strict";
(() => {
  const { api, el, say } = Necro;
  const status = document.getElementById("status");
  const run = document.getElementById("run");
  const text = document.getElementById("text");
  const own = document.getElementById("own");
  const ledger = Necro.ledger(document.getElementById("ledger"));
  let state = null;

  function reset() {
    ledger.reset();
    shownReport = null;
    document.getElementById("stamp").hidden = true;
    document.getElementById("meaning").textContent = "";
    document.getElementById("bytes-section").hidden = true;
    document.getElementById("raw-section").hidden = true;
  }

  let shownReport = null;

  function showReport(report) {
    const fresh = shownReport !== report.schema_sha256 + report.verdict;
    shownReport = report.schema_sha256 + report.verdict;
    Necro.stamp(document.getElementById("stamp"), report.verdict);
    const meaning = document.getElementById("meaning");
    meaning.textContent = Necro.meaning(report);
    const shown = Necro.bars(document.getElementById("bars"), report);
    document.getElementById("files").replaceChildren(Necro.fileTable(report));
    const bytes = document.getElementById("bytes-section");
    bytes.hidden = !shown;
    const rawNote = Necro.rawFields(document.getElementById("raw"), report);
    document.getElementById("raw-note").textContent = rawNote || "";
    const raw = document.getElementById("raw-section");
    raw.hidden = !rawNote;
    if (fresh) {
      Necro.arrive(meaning, 450);
      if (shown) Necro.arrive(bytes, 600);
      if (rawNote) Necro.arrive(raw, 750);
    }
  }

  function showJob(job) {
    document.getElementById("checked").textContent = `Checking: ${job.label}`;
    ledger.showAll(job.stages);
    if (job.error) say(status, `The check stopped: ${job.error}`, true);
    if (job.report) showReport(job.report);
  }

  async function follow(id) {
    while (true) {
      const job = await api(`/api/checks/${id}`);
      showJob(job);
      if (job.done) return job;
      await new Promise(resolve => setTimeout(resolve, 600));
    }
  }

  run.addEventListener("click", async () => {
    const picked = document.querySelector('input[name="schema"]:checked');
    if (!picked) {
      say(status, "Choose a schema first.", true);
      return;
    }
    const body = picked.value === "own"
      ? { source: "text", schema: text.value, label: text.dataset.label || "Your schema" }
      : { source: "example", id: picked.value };
    Necro.busy(run, true);
    reset();
    say(status, "Running…");
    try {
      const job = await api("/api/checks", body);
      const done = await follow(job.id);
      if (!done.error) say(status, "");
      await refresh();
    } catch (error) {
      say(status, error.message, true);
    } finally {
      Necro.busy(run, false);
    }
  });

  function showChoices() {
    const box = document.getElementById("schemas");
    box.querySelectorAll("label").forEach(node => node.remove());
    const options = (state.schemas || []).map(item => [item.id, item.label]);
    if (!state.judge) options.push(["own", "My own schema"]);
    options.forEach(([value, label], index) => {
      const row = el("label");
      const radio = el("input");
      radio.type = "radio";
      radio.name = "schema";
      radio.value = value;
      radio.checked = index === 0;
      radio.addEventListener("change", () => { own.hidden = value !== "own"; });
      row.append(radio, el("span", "", label));
      box.append(row);
    });
    own.hidden = options.length > 1;
  }

  function showHistory() {
    const list = document.getElementById("history");
    list.replaceChildren();
    const checks = (state.checks || []).slice().reverse();
    if (!checks.length) {
      list.append(el("li", "quiet small", "None yet."));
      return;
    }
    for (const check of checks) {
      const li = el("li");
      const button = el("button");
      button.type = "button";
      button.append(el("span", `v ${check.verdict || ""}`, check.verdict || "unfinished"), el("span", "", check.label));
      button.addEventListener("click", async () => {
        try {
          reset();
          showJob(await api(`/api/checks/${check.id}`));
          document.getElementById("checks-title").scrollIntoView({ behavior: "smooth" });
        } catch (error) {
          say(status, error.message, true);
        }
      });
      li.append(button);
      list.append(li);
    }
  }

  async function refresh() {
    state = await api("/api/state");
    const line = document.getElementById("session-line");
    if (!state.session) {
      line.replaceChildren(document.createTextNode("There is no session yet. "));
      const link = el("a", "", "Choose samples first.");
      link.href = "/samples";
      line.append(link);
      run.disabled = true;
      return;
    }
    line.textContent = `Session ${state.session.name}: ${state.train.length} training files, ${state.heldout.length} held out.`;
    if (state.judge && !(state.schemas || []).length) {
      // A recorded agent run brings no schemas to try here; say where the runnable ones are.
      line.append(document.createTextNode(" This is a recorded agent run, so there is no schema to choose here. "));
      const link = el("a", "", "Choose an invented format under Samples");
      link.href = "/samples";
      line.append(link, document.createTextNode(" to run the checks, or read this run under Results."));
      run.disabled = true;
    }
    showHistory();
  }

  document.getElementById("ksy").addEventListener("change", async event => {
    const file = event.target.files[0];
    if (!file) return;
    text.value = await file.text();
    text.dataset.label = file.name;
  });
  text.addEventListener("input", () => { delete text.dataset.label; });

  Necro.key(document.getElementById("key"));
  reset();
  refresh().then(() => { if (state && state.session) showChoices(); }).catch(error => say(status, error.message, true));
})();
