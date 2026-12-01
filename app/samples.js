"use strict";
(() => {
  const { api, el, size, say } = Necro;
  const status = document.getElementById("status");
  const input = document.getElementById("files");
  const drop = document.getElementById("drop");
  const hold = document.getElementById("hold");
  const seed = document.getElementById("seed");
  const upload = document.getElementById("upload");
  let chosen = [];

  function originText(session) {
    const origin = session.origin || {};
    if (origin.rehearsal) return `a rehearsal (${origin.rehearsal})`;
    if (origin.example) return `the invented test format ${origin.example}`;
    if (origin.upload) return `${origin.upload} files you chose, split with seed ${session.seed}`;
    return "a folder of sample files";
  }

  function table(caption, note, rows, sealed) {
    const box = el("div");
    box.append(el("h3", "", caption), el("p", "note", note));
    const wrap = el("div", "scroll");
    const t = el("table");
    const head = el("tr");
    ["File", "Size", sealed ? "Contents" : "First 16 bytes"].forEach((text, i) => {
      const th = el("th", i === 1 ? "num" : "", text);
      head.append(th);
    });
    const thead = el("thead");
    thead.append(head);
    const body = el("tbody");
    for (const [index, row] of rows.entries()) {
      const tr = el("tr", sealed ? "sealed" : "");
      tr.style.setProperty("--r", Math.min(index, 14));
      tr.append(el("td", "mono", row.name), el("td", "num", size(row.size)),
        el("td", "hex", sealed ? "sealed until judging" : row.head));
      body.append(tr);
    }
    t.append(thead, body);
    wrap.append(t);
    box.append(wrap);
    return box;
  }

  let shownSession;

  function showCurrent(state) {
    const box = document.getElementById("current");
    const name = state.session ? state.session.name : null;
    const changed = shownSession !== undefined && shownSession !== name;
    const first = shownSession === undefined;
    shownSession = name;
    box.replaceChildren();
    if (first || changed) Necro.arrive(box);
    if (!state.session) {
      box.append(el("p", "quiet", "No samples yet. Start from your own files or an invented test format below."));
      return;
    }
    const s = state.session;
    box.append(el("p", "",
      `${s.name}: ${state.train.length} training files and ${state.heldout.length} held out, from ${originText(s)}.`));
    const split = el("div", "split");
    split.append(
      table("Training files", "A schema's author, person or agent, may read these.", state.train, false),
      table("Held-out files", "Opened only to judge a schema, after it passes the training checks.", state.heldout, true));
    box.append(split);
    const next = el("p");
    const link = el("a", "", "Run the checks on a schema");
    link.href = "/verify";
    next.append(link, document.createTextNode(" →"));
    box.append(next);
  }

  function showExamples(state) {
    const box = document.getElementById("examples");
    box.querySelectorAll("label").forEach(node => node.remove());
    state.examples.forEach((example, index) => {
      const label = el("label");
      const radio = el("input");
      radio.type = "radio";
      radio.name = "example";
      radio.value = example.id;
      radio.checked = index === 0;
      label.append(radio, el("span", "", example.title), el("small", "", example.note));
      box.append(label);
    });
  }

  function showSessions(state) {
    const list = document.getElementById("sessions");
    list.replaceChildren();
    const current = state.session ? state.session.name : null;
    const others = (state.sessions || []).filter(item => item.name !== current);
    if (!others.length) {
      list.append(el("li", "quiet small", "None."));
      return;
    }
    for (const item of others) {
      const li = el("li");
      const button = el("button");
      button.type = "button";
      const state2 = item.finished ? "judged" : `${item.attempts} attempts`;
      button.append(el("span", "v", item.created.slice(0, 16).replace("T", " ")),
        el("span", "", `${item.name}: ${item.train} training, ${item.heldout} held out, ${state2}`));
      button.addEventListener("click", async () => {
        try {
          button.classList.add("busy");
          const next = await api("/api/sessions/current", { name: item.name });
          showCurrent(next);
          showSessions(next);
          say(status, `Session ${item.name} is in use again.`);
          document.getElementById("current-title").scrollIntoView({ behavior: "smooth" });
        } catch (error) {
          say(status, error.message, true);
        }
      });
      li.append(button);
      list.append(li);
    }
  }

  async function load() {
    try {
      const state = await api("/api/state");
      showCurrent(state);
      showSessions(state);
      showExamples(state);
    } catch (error) {
      say(status, error.message, true);
    }
  }

  function choose(files) {
    chosen = Array.from(files);
    const total = chosen.reduce((sum, file) => sum + file.size, 0);
    const note = document.getElementById("chosen");
    if (!chosen.length) {
      note.textContent = "";
      upload.disabled = true;
      return;
    }
    note.textContent = `${chosen.length} files chosen, ${size(total)} in all.`;
    const suggested = Math.max(3, Math.round(chosen.length * 0.3));
    hold.max = Math.max(3, chosen.length - 2);
    hold.value = Math.min(suggested, chosen.length - 2);
    upload.disabled = chosen.length < 5;
    if (chosen.length < 5) say(status, "Choose at least five files: two to learn from and three to test with.", true);
    else say(status, "");
  }

  function asBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onerror = () => reject(new Error(`${file.name} could not be read.`));
      reader.onload = () => {
        const bytes = new Uint8Array(reader.result);
        let text = "";
        for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
        resolve(btoa(text));
      };
      reader.readAsArrayBuffer(file);
    });
  }

  async function start(body, button) {
    Necro.busy(button, true);
    say(status, "Starting the session…");
    try {
      const state = await api("/api/sessions", body);
      showCurrent(state);
      showSessions(state);
      say(status, `Session ${state.session.name} started.`);
      document.getElementById("current-title").scrollIntoView({ behavior: "smooth" });
    } catch (error) {
      say(status, error.message, true);
    } finally {
      Necro.busy(button, false);
      button.disabled = button === upload ? chosen.length < 5 : false;
    }
  }

  input.addEventListener("change", () => choose(input.files));
  ["dragenter", "dragover"].forEach(type => drop.addEventListener(type, event => {
    event.preventDefault();
    drop.classList.add("over");
  }));
  ["dragleave", "drop"].forEach(type => drop.addEventListener(type, () => drop.classList.remove("over")));
  drop.addEventListener("drop", event => {
    event.preventDefault();
    choose(event.dataTransfer.files);
  });

  upload.addEventListener("click", async () => {
    let files;
    try {
      files = await Promise.all(chosen.map(async file => ({ name: file.name, data: await asBase64(file) })));
    } catch (error) {
      say(status, error.message, true);
      return;
    }
    start({ files, hold: Number(hold.value), seed: Number(seed.value) }, upload);
  });

  document.getElementById("use-example").addEventListener("click", event => {
    const picked = document.querySelector('input[name="example"]:checked');
    if (picked) start({ example: picked.value }, event.currentTarget);
  });

  load();
})();
