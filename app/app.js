"use strict";
// Shared helpers for the local app pages.
const Necro = (() => {
  const token = document.querySelector('meta[name="necro-token"]').content;

  async function api(path, body) {
    const options = body === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Necro-Token": token },
      body: JSON.stringify(body),
    };
    let response;
    try {
      response = await fetch(path, options);
    } catch {
      throw new Error("The app is not responding. Is it still running in the terminal?");
    }
    let data;
    try {
      data = await response.json();
    } catch {
      throw new Error(`The app answered ${response.status} without details.`);
    }
    if (!response.ok) throw new Error(data.error || `The request failed (${response.status}).`);
    return data;
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function size(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
  }

  function say(node, text, isError) {
    node.textContent = text || "";
    node.classList.toggle("error", Boolean(isError));
  }

  // A button that started work stays disabled and shows a small spinner until it is done.
  function busy(button, on) {
    button.disabled = on;
    button.classList.toggle("busy", on);
    if (on) button.setAttribute("aria-busy", "true");
    else button.removeAttribute("aria-busy");
  }

  // Restart a CSS animation class on an element.
  function replay(node, name) {
    node.classList.remove(name);
    void node.offsetWidth;
    node.classList.add(name);
  }

  // Ease a block into view once, when it is first shown with new content.
  function arrive(node, delay = 0) {
    node.style.setProperty("--arrive-delay", `${delay}ms`);
    replay(node, "arrive");
  }

  return { api, el, size, say, busy, replay, arrive };
})();

// The judges' version hides everything that brings in new files or schemas.
(async () => {
  try {
    const state = await Necro.api("/api/state");
    if (!state.judge) return;
    document.body.classList.add("judge-mode");
    const banner = Necro.el("p", "judge-banner");
    banner.append(Necro.el("b", "", "Judges’ version."), document.createTextNode(
      " You can run the schemas that ship with the project and read the recorded agent runs. " +
      "Uploading files, pasting schemas and judging new work are switched off here; run the app locally for those."));
    const main = document.querySelector("main");
    if (main) main.prepend(banner);
  } catch { /* the page reports its own errors */ }
})();
