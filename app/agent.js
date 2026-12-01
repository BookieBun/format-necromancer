"use strict";
(() => {
  const { api, el, say } = Necro;
  const status = document.getElementById("status");
  const TRAINING_CHECKS = ["G1", "G2", "G3", "G4", "G5", "G6"];
  const NAMES = { G1: "compile", G2: "parse", G3: "round trip", G4: "byte accounting", G5: "held-out files", G6: "perturbation" };
  let signature = "";

  function headline(report) {
    if (!report) return ["No report was kept", "UNTESTABLE"];
    const stages = Object.fromEntries(report.stages.map(stage => [stage.id, stage]));
    const failed = report.stages.find(stage => stage.status === "fail" || stage.status === "error");
    if (failed) return [`Rejected at check ${failed.id.slice(1)}, ${NAMES[failed.id]}`, "REJECT"];
    if (["G1", "G2", "G3", "G4", "G6"].every(id => stages[id].status === "pass")) return ["All training checks passed", "ACCEPT"];
    return ["Not every training check could run", "UNTESTABLE"];
  }

  function squares(report) {
    const row = el("span", "squares");
    for (const id of TRAINING_CHECKS) {
      const stage = report && report.stages.find(item => item.id === id);
      const statusName = id === "G5" ? "held" : stage ? stage.status : "not_run";
      const box = el("span", statusName, id.slice(1));
      box.title = id === "G5" ? "Check 5: held-out files are not used while the agent works"
        : `Check ${id.slice(1)}, ${NAMES[id]}: ${(stage ? stage.status : "not run").replace("_", " ")}`;
      row.append(box);
    }
    return row;
  }

  function describe(entry) {
    const a = entry.arguments || {};
    const span = (offset, length) => `bytes ${offset}–${offset + length - 1}`;
    switch (entry.tool) {
      case "list_samples": return "Listed the training files";
      case "compare_bytes": return `Compared ${span(a.offset || 0, Math.min(a.length || 32, 64))} across every training file`;
      case "view_bytes": return `Read ${a.name || "a file"}, ${span(a.offset || 0, Math.min(a.length || 256, 512))}`;
      case "submit_schema": return "Submitted a schema";
      default: return `Called ${entry.tool}`;
    }
  }

  function attemptCard(attempt, limit) {
    const li = el("li", "attempt");
    const [words, verdict] = headline(attempt.report);
    const head = el("div", "attempt-head");
    head.append(el("h3", "", `Attempt ${attempt.n} of ${limit}`), el("span", `verdict-word ${verdict}`, words),
      el("span", "time mono", attempt.time));
    li.append(head, squares(attempt.report));
    const failed = attempt.report && attempt.report.stages.find(stage => stage.status === "fail" || stage.status === "error");
    if (failed && failed.detail.length) {
      const reason = el("p", "reason mono");
      reason.textContent = failed.detail[0];
      li.append(reason);
      if (failed.detail.length + (failed.more || 0) > 1) {
        li.append(el("p", "small quiet", `and ${failed.detail.length - 1 + (failed.more || 0)} more like it`));
      }
    }
    if (!attempt.first) {
      const fold = el("details");
      fold.append(el("summary", "", `Changed from attempt ${attempt.n - 1}: ${attempt.added} lines added, ${attempt.removed} removed`));
      const pre = el("pre", "diff");
      for (const line of attempt.diff) {
        const kind = line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : line.startsWith("@@") ? "hunk" : "";
        pre.append(el("span", kind, `${line}\n`));
      }
      fold.append(pre);
      li.append(fold);
    }
    const schema = el("details");
    schema.append(el("summary", "", "The schema"), el("pre", "schema", attempt.schema));
    li.append(schema);
    return li;
  }

  function render(data) {
    const s = data.session;
    const calls = data.log.length;
    let phase = "waiting for the agent";
    if (s.finished) phase = "finished and judged";
    else if (calls || data.attempts.length) phase = "in progress";
    const rehearsal = s.origin && s.origin.rehearsal ? ` Rehearsal: ${s.origin.rehearsal}.` : "";
    document.getElementById("summary").textContent =
      `Session ${s.name}: ${s.attempts} of ${s.max_attempts} attempts used, ${calls} tool calls, ${phase}.${rehearsal}`;
    document.getElementById("start").hidden = Boolean(calls || data.attempts.length || s.finished);

    const next = document.getElementById("next");
    next.replaceChildren();
    const last = data.attempts[data.attempts.length - 1];
    if (s.finished || (last && headline(last.report)[1] === "ACCEPT") || s.attempts >= s.max_attempts) {
      const link = el("a", "", s.finished ? "See the result" : "Judge the last attempt on the held-out files");
      link.href = "/results";
      next.append(link, document.createTextNode(" →"));
    }

    const list = document.getElementById("timeline");
    const before = list.querySelectorAll(":scope > li:not(.quiet)").length;
    list.replaceChildren();
    const attempts = data.attempts.slice();
    for (const entry of data.log) {
      if (entry.tool === "submit_schema" && entry.ok && attempts.length) {
        list.append(attemptCard(attempts.shift(), s.max_attempts));
        continue;
      }
      const li = el("li", entry.ok ? "call" : "call refused");
      li.append(el("span", "time mono", entry.time), el("span", "", describe(entry)));
      if (!entry.ok) li.append(el("span", "small", ` refused: ${entry.result.split("\n")[0]}`));
      list.append(li);
    }
    for (const attempt of attempts) list.append(attemptCard(attempt, s.max_attempts));
    // Only what is new eases in; a long record that is already there stays still.
    [...list.children].slice(before).slice(0, 12).forEach((li, index) => Necro.arrive(li, 40 * index));
    if (!list.childElementCount) list.append(el("li", "quiet", "Nothing yet."));
  }

  async function refresh() {
    try {
      const data = await api("/api/agent");
      const now = JSON.stringify([data.session.name, data.session.finished, data.log.length, data.attempts.length]);
      if (now !== signature) {
        signature = now;
        render(data);
      }
      say(status, "");
      return data.session.finished;
    } catch (error) {
      say(status, error.message, true);
      return false;
    }
  }

  async function loop() {
    const finished = await refresh();
    if (!finished) setTimeout(loop, document.hidden ? 10000 : 3000);
  }

  loop();
})();
