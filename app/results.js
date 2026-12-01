"use strict";
(() => {
  const { api, el, say } = Necro;
  const status = document.getElementById("status");
  const judge = document.getElementById("judge");
  const ledger = Necro.ledger(document.getElementById("ledger"));
  const KIND = { magic: "fixed signature", typed: "typed value", fixed: "small raw field", bounded: "raw, length known",
    unbounded: "no boundary", undeclared: "not described" };
  const SHOWN = 40;
  let current = null;

  function show(id, visible) {
    document.getElementById(id).hidden = !visible;
  }

  function fields(report) {
    const body = document.getElementById("fields");
    body.replaceChildren();
    const data = report.fields;
    const total = report.train_totals && report.train_totals.bytes;
    if (!data || !data.rows.length || !total) return false;
    for (const row of data.rows.slice(0, SHOWN)) {
      const tr = el("tr");
      const readAs = row.read_as === "bytes" && row.kind === "typed" ? "text" : row.read_as;
      tr.append(el("td", "mono", row.field), el("td", "mono", readAs), el("td", "", KIND[row.kind] || row.kind),
        el("td", "num", `${((100 * row.bytes) / total).toFixed(1)}%`), el("td", "num", row.reads.toLocaleString()));
      body.append(tr);
    }
    const hidden = data.count - Math.min(SHOWN, data.rows.length);
    document.getElementById("fields-more").textContent = hidden > 0
      ? `${hidden} smaller fields are in the downloadable report.` : `${data.count} fields in all.`;
    return true;
  }

  function limits(report) {
    const list = document.getElementById("limits");
    list.replaceChildren();
    const share = Necro.uninterpreted(report.heldout_totals || report.train_totals);
    if (share !== null) list.append(el("li", "", `${share.toFixed(1)}% of the held-out bytes were read as raw data, so the schema says nothing about what they contain.`));
    const g6 = report.stages.find(stage => stage.id === "G6");
    if (g6 && g6.status === "pass") list.append(el("li", "", `Perturbation moved regions using these fields, found in the data: ${g6.detail[0].replace("pointer fields: ", "")}. Anything never moved was not tested this way.`));
    if (!report.coverage) list.append(el("li", "bad", "This judgement was recorded before the coverage cap and the format-aware perturbation rules were added. Under the current checks it may differ; the recorded verdict is shown unchanged."));
    for (const item of report.limitations) list.append(el("li", "", item));
    return true;
  }

  function showFinal(final) {
    const report = final.report;
    show("checks", true);
    ledger.showAll(Necro.byId(report.stages));
    Necro.stamp(document.getElementById("stamp"), report.verdict);
    document.getElementById("meaning").textContent = Necro.meaning(report);
    show("fields-section", fields(report));
    show("bytes-section", Necro.bars(document.getElementById("bars"), report));
    document.getElementById("files").replaceChildren(Necro.fileTable(report));
    const rawNote = Necro.rawFields(document.getElementById("raw"), report);
    document.getElementById("raw-note").textContent = rawNote || "";
    show("raw-section", Boolean(rawNote));
    show("limits-section", limits(report));
    document.getElementById("schema").textContent = final.schema;
    show("schema-section", Boolean(final.schema));
    // The first time a judgement is shown, its parts come in in reading order.
    const key = `${current && current.session.name}:${final.attempt}:${report.verdict}`;
    if (key !== showFinal.shown) {
      showFinal.shown = key;
      Necro.arrive(document.getElementById("meaning"), 450);
      ["fields-section", "bytes-section", "raw-section", "limits-section", "schema-section"]
        .map(id => document.getElementById(id)).filter(node => !node.hidden)
        .forEach((node, index) => Necro.arrive(node, 600 + 120 * index));
    }
  }

  function render(data) {
    current = data;
    const s = data.session;
    const summary = document.getElementById("summary");
    const rehearsal = document.getElementById("rehearsal");
    rehearsal.textContent = s.origin && s.origin.rehearsal ? `Rehearsal session: ${s.origin.rehearsal}.` : "";
    show("judge-row", false);
    if (data.job && !data.job.done) {
      summary.textContent = `Judging attempt ${data.last_attempt ?? ""} on ${s.heldout} held-out files…`;
      show("checks", true);
      ledger.showAll(data.job.stages);
      return;
    }
    if (data.job && data.job.error) say(status, `Judging stopped: ${data.job.error}`, true);
    if (data.final) {
      const g5 = data.final.report.stages.find(stage => stage.id === "G5");
      const opened = g5 && (g5.status === "pass" || g5.status === "fail");
      summary.textContent = opened
        ? `Session ${s.name}: attempt ${data.final.attempt} of ${s.max_attempts}, judged on ${s.heldout} held-out files it never saw.`
        : `Session ${s.name}: attempt ${data.final.attempt} of ${s.max_attempts} failed on the training files, so the ${s.heldout} held-out files were never opened.`;
      showFinal(data.final);
      return;
    }
    if (!data.last_attempt) {
      summary.replaceChildren(document.createTextNode(`Session ${s.name}: nothing has been submitted yet. `));
      const link = el("a", "", data.judge ? "Choose one of the recorded agent runs (kiro-rlq-1 to 4)" : "Start the agent");
      link.href = data.judge ? "/samples" : "/agent";
      summary.append(link, document.createTextNode("."));
      return;
    }
    summary.textContent = `Session ${s.name}: attempt ${data.last_attempt} is the latest. So far it has only been checked on the ${s.train} training files.`;
    show("judge-row", true);
  }

  async function load() {
    try {
      const data = await api("/api/final");
      render(data);
      return data;
    } catch (error) {
      say(status, error.message, true);
      return null;
    }
  }

  async function follow() {
    while (true) {
      await new Promise(resolve => setTimeout(resolve, 600));
      const data = await load();
      if (!data || !data.job || data.job.done) return;
    }
  }

  judge.addEventListener("click", async () => {
    Necro.busy(judge, true);
    say(status, "");
    ledger.reset();
    try {
      render(await api("/api/final", {}));
      await follow();
    } catch (error) {
      say(status, error.message, true);
    } finally {
      Necro.busy(judge, false);
    }
  });

  // Say what was saved, next to the button, for a moment.
  function saved(button, name) {
    const note = document.getElementById("download-note");
    note.textContent = `Saved ${name}`;
    Necro.arrive(note);
    clearTimeout(saved.timer);
    saved.timer = setTimeout(() => { note.textContent = ""; }, 4000);
  }

  document.getElementById("download-schema").addEventListener("click", event => {
    if (current && current.final) {
      const name = `${current.session.name}-attempt-${current.final.attempt}.ksy`;
      Necro.download(name, current.final.schema, "text/plain");
      saved(event.currentTarget, name);
    }
  });
  document.getElementById("download-report").addEventListener("click", event => {
    if (current && current.final) {
      const payload = { session: current.session, attempt: current.final.attempt, report: current.final.report };
      const name = `${current.session.name}-report.json`;
      Necro.download(name, JSON.stringify(payload, null, 1), "application/json");
      saved(event.currentTarget, name);
    }
  });

  Necro.key(document.getElementById("key"));
  load().then(data => {
    if (data && data.job && !data.job.done) follow();
  });
})();
