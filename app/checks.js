"use strict";
// The six checks and the pieces of a report, shared by Verification and Results.
Object.assign(Necro, (() => {
  const { el, size, replay } = Necro;

  const CHECKS = [
    ["G1", "Compile", "The schema builds a parser that can also write."],
    ["G2", "Parse", "Every training file parses within time and memory limits."],
    ["G3", "Round trip", "Writing the parsed data back gives identical bytes."],
    ["G4", "Byte accounting", "Nothing is swallowed to the end of the file, and no data is left undescribed."],
    ["G5", "Held-out files", "The same holds on files the schema's author never saw."],
    ["G6", "Perturbation", "Offsets are found in the data, regions are moved, and every parsed value must stay the same."],
  ];
  const WORDS = { waiting: "waiting", running: "running", pass: "passed", fail: "failed", not_run: "not run", error: "error" };
  const CLASSES = [
    ["magic", "fixed signature"], ["typed", "typed value"], ["fixed", "small raw field"],
    ["bounded", "raw, length known"], ["unbounded", "no boundary: fails"], ["undeclared", "not described"],
  ];
  const MEANING = {
    ACCEPT: "Every check passed. The schema is consistent with these samples and with the layout changes tried. That does not make it correct.",
    REJECT: "At least one check failed. The reasons are listed under it.",
    UNTESTABLE: "Nothing failed, but at least one check could not be run, so the schema is not accepted.",
    ERROR: "The checks themselves failed. This says nothing about the schema.",
  };
  const FIRST = 5;
  const SETTLED = new Set(["pass", "fail", "error", "not_run"]);


  function ledger(list) {
    const rows = {};
    for (const [id, name, what] of CHECKS) {
      const li = el("li", "check");
      const body = el("div");
      body.append(el("h3", "", name), el("p", "what", what));
      const mark = el("span", "mark");
      const detail = el("ul", "detail");
      const bar = el("span", "bar");
      li.append(el("span", "n", id.slice(1)), body, mark, detail, bar);
      list.append(li);
      rows[id] = { li, mark, detail, bar };
    }

    // Checks that settle in the same update are shown one after another, in order.
    let batch = 0;
    let batchTimer = null;

    function show(id, stage) {
      const row = rows[id];
      const before = row.li.dataset.status;
      row.li.dataset.status = stage.status;
      if (before !== stage.status && SETTLED.has(stage.status)) {
        row.li.style.setProperty("--settle-delay", `${batch * 90}ms`);
        batch += 1;
        clearTimeout(batchTimer);
        batchTimer = setTimeout(() => { batch = 0; }, 0);
        replay(row.li, "settled");
      } else if (!SETTLED.has(stage.status)) {
        row.li.classList.remove("settled");
      }
      let word = WORDS[stage.status] || stage.status;
      if (stage.status === "running" && stage.total) {
        word = `${stage.done} of ${stage.total}`;
        row.bar.classList.remove("busy");
        row.bar.style.width = `${(100 * stage.done) / stage.total}%`;
      } else {
        // Running with no count to show: a sweeping bar says work is under way, nothing more.
        row.bar.classList.toggle("busy", stage.status === "running");
        row.bar.style.width = stage.status === "running" ? "" : "0";
      }
      row.mark.textContent = word;
      const lines = stage.detail || [];
      row.detail.replaceChildren(...lines.slice(0, FIRST).map(line => el("li", "", line)));
      const rest = lines.length - FIRST + (stage.more || 0);
      if (rest > 0) {
        const li = el("li");
        const fold = el("details");
        fold.append(el("summary", "", `${rest} more like these`));
        const list2 = el("ul", "detail");
        list2.append(...lines.slice(FIRST).map(line => el("li", "", line)));
        if (stage.more) list2.append(el("li", "", `… and ${stage.more} not shown here; see report.json in the session folder`));
        fold.append(list2);
        li.append(fold);
        row.detail.append(li);
      }
    }

    function reset() {
      for (const [id] of CHECKS) show(id, { status: "waiting", detail: [] });
      const node = list.closest("section");
      const old = node && node.querySelector(".stamp");
      if (old) delete old.dataset.verdict;
    }

    function showAll(stages) {
      for (const [id] of CHECKS) if (stages[id]) show(id, stages[id]);
    }

    reset();
    return { show, reset, showAll };
  }

  function byId(stages) {
    return Array.isArray(stages) ? Object.fromEntries(stages.map(stage => [stage.id, stage])) : stages;
  }

  function uninterpreted(totals) {
    if (!totals || !totals.bytes) return null;
    const raw = (totals.counts.bounded || 0) + (totals.counts.fixed || 0);
    return (100 * raw) / totals.bytes;
  }

  function meaning(report) {
    let text = MEANING[report.verdict] || "";
    const share = uninterpreted(report.heldout_totals || report.train_totals);
    if (report.verdict === "ACCEPT" && share !== null) text += ` ${share.toFixed(1)}% of held-out bytes were left as raw data.`;
    const cap = report.coverage_cap;
    if (cap) {
      const where = cap.set === "heldout" ? "held-out" : "training";
      text = `Every check passed, but in ${cap.files_affected} of ${cap.total_files} ${where} files a single raw read ` +
        `(${plain(cap.field)}) covers more than half the file. Most of the data is left unexplained, so the schema is not accepted.`;
    }
    return text;
  }

  // Kaitai's generated names for instances and raw buffers, shown as the schema names them.
  const plain = name => String(name).replace(/\.(?:_raw__m_|_raw_|_m_)/, ".");

  // Raw data, field by field: zeros are padding, anything else is content the schema does not explain.
  function rawFields(body, report) {
    body.replaceChildren();
    const coverage = report.coverage || {};
    const chosen = coverage.heldout || coverage.train;
    if (!chosen || !chosen.raw_fields || !chosen.raw_fields.length) return null;
    for (const row of chosen.raw_fields.slice(0, 20)) {
      const tr = el("tr");
      const padding = row.zero_share >= 0.99;
      tr.append(el("td", "mono", plain(row.field)), el("td", "num", size(row.total_bytes)),
        el("td", "num", `${(100 * row.file_share).toFixed(1)}%`), el("td", "num", `${(100 * row.zero_share).toFixed(0)}%`),
        el("td", "num", row.entropy_bpb.toFixed(2)), el("td", "", padding ? "padding (all zero)" : "content left unexplained"));
      body.append(tr);
    }
    const files = chosen.files || [];
    const large = files.filter(item => item.max_raw_share > 0.5).length;
    const which = coverage.heldout ? "held-out" : "training";
    return `${which[0].toUpperCase()}${which.slice(1)} files. In ${large} of ${files.length} of them a single raw read covers more than half the file.`;
  }

  function stack(label, totals) {
    const box = el("div");
    box.append(el("div", "label", `${label}: ${size(totals.bytes)}`));
    const bar = el("div", "stack");
    bar.setAttribute("role", "img");
    const parts = [];
    for (const [name, words] of CLASSES) {
      const count = totals.counts[name] || 0;
      if (!count) continue;
      const share = (100 * count) / totals.bytes;
      const span = el("span", `c-${name}`);
      span.style.width = "0";
      // Grow to the measured share once the bar is on the page.
      setTimeout(() => { span.style.width = `${share}%`; }, 40);
      span.title = `${words}: ${share.toFixed(1)}%`;
      bar.append(span);
      parts.push(`${words} ${share.toFixed(1)}%`);
    }
    bar.setAttribute("aria-label", parts.join(", "));
    box.append(bar, el("div", "small quiet", parts.join(" · ")));
    return box;
  }

  function bars(node, report) {
    node.replaceChildren();
    if (report.train_totals && report.train_totals.bytes) node.append(stack("Training files", report.train_totals));
    if (report.heldout_totals && report.heldout_totals.bytes) node.append(stack("Held-out files", report.heldout_totals));
    return node.childElementCount > 0;
  }

  function key(node) {
    for (const [name, words] of CLASSES) {
      const li = el("li");
      li.append(el("span", `c-${name}`), document.createTextNode(words));
      node.append(li);
    }
  }

  function fileTable(report) {
    const t = el("table");
    const head = el("tr");
    ["Set", "File", "Parsed", "Round trip", "Typed", "Raw, length known", "Problem"].forEach(h => head.append(el("th", "", h)));
    const thead = el("thead");
    thead.append(head);
    const body = el("tbody");
    for (const [group, label] of [["train", "training"], ["heldout", "held out"]]) {
      for (const file of report.files[group] || []) {
        const tr = el("tr");
        const counts = file.bytes || {};
        const share = name => (file.size ? `${((100 * (counts[name] || 0)) / file.size).toFixed(0)}%` : "");
        const problem = !file.parse.ok ? file.parse.error : !file.roundtrip.ok ? file.roundtrip.error : "";
        tr.append(
          el("td", "", label), el("td", "mono", file.name),
          el("td", file.parse.ok ? "ok" : "bad", file.parse.ok ? "yes" : "no"),
          el("td", file.roundtrip.ok ? "ok" : "bad", file.roundtrip.ok ? "exact" : "no"),
          el("td", "num", share("typed")), el("td", "num", share("bounded")),
          el("td", "small", problem || ""));
        body.append(tr);
      }
    }
    t.append(thead, body);
    return t;
  }

  function stamp(node, verdict) {
    const fresh = node.hidden || node.dataset.verdict !== verdict;
    node.textContent = verdict;
    node.className = `stamp ${verdict}`;
    node.dataset.verdict = verdict;
    node.hidden = false;
    if (fresh) replay(node, "stamp-in");
  }

  function download(name, text, type) {
    const link = el("a");
    link.href = URL.createObjectURL(new Blob([text], { type }));
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  return { CHECKS, CLASSES, ledger, byId, meaning, uninterpreted, bars, key, fileTable, stamp, download, rawFields };
})());
