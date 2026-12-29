"use strict";
// Optional AI helper. It uses the visitor's own key, sent only to the service
// they pick. The checker's numbers go with every question, so the AI explains
// them instead of inventing its own.
(function () {
  const panel = document.getElementById("chat");
  const SETTINGS = "powerpreflight-ai";
  const KEY = "powerpreflight-ai-key";

  const PROVIDERS = {
    gemini: { name: "Google Gemini", base: "https://generativelanguage.googleapis.com/v1beta" },
    anthropic: { name: "Anthropic Claude", base: "https://api.anthropic.com/v1" },
    openai: { name: "OpenAI, or any compatible service", base: "https://api.openai.com/v1" },
  };

  const history = [];
  let built = false;
  let busy = false;
  const ui = {};

  const read = (store, key) => { try { return window[store].getItem(key); } catch (e) { return null; } };
  const write = (store, key, value) => {
    try {
      if (value) window[store].setItem(key, value);
      else window[store].removeItem(key);
    } catch (e) { /* no storage */ }
  };

  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "class") node.className = value;
      else node.setAttribute(key, value);
    }
    node.append(...children);
    return node;
  }

  function instructions() {
    const { design, answer, parts } = window.PPApp.context();
    const lines = [
      "You help people plan and build small robots, especially their power supply.",
      "The PowerPreflight checker has already calculated the design below. Use its numbers. " +
        "If you state anything it did not calculate or the part list does not contain, say it is your own estimate and should be checked against a datasheet.",
      "Keep answers short and practical. Mention safety when it matters (lithium cells, fuses, stall current).",
      "If you propose a changed or new design, give the whole design once in a ```toml code block in the same format " +
        "as the current one; the app will offer to load it and check it. Use only part names from the list, or give every figure yourself.",
      "Other settings: wire_awg (even numbers 10 to 30) or wire_mm2, with wire_length_m, on the battery, rails and loads; " +
        "diode on any of them; capacitor_v on the battery and rails; on loads switch (a transistor), control_v, flyback, resistor_ohm and resistor_w. " +
        "For an LED use an led- part with resistor_ohm and give no currents.",
      "",
      "Current design (JSON):",
      JSON.stringify(design),
    ];
    if (answer && answer.ok) lines.push("", "Checker report:", answer.markdown);
    else if (answer) lines.push("", `The checker cannot run yet: ${answer.error}`);
    if (parts) {
      for (const [category, entries] of Object.entries(parts)) {
        lines.push("", `Built-in ${category} parts: ${Object.keys(entries).join(", ")}`);
      }
    }
    return lines.join("\n");
  }

  async function ask(url, options) {
    const reply = await fetch(url, options);
    const data = await reply.json().catch(() => ({}));
    if (!reply.ok) {
      const detail = (data.error && data.error.message) || reply.statusText;
      throw new Error(`The service answered ${reply.status}: ${detail}`);
    }
    return data;
  }

  const base = () => (ui.provider.value === "openai" && ui.base.value.trim().replace(/\/+$/, "")) || PROVIDERS[ui.provider.value].base;

  function headers() {
    const key = ui.key.value.trim();
    const out = { "Content-Type": "application/json" };
    if (ui.provider.value === "gemini") out["x-goog-api-key"] = key;
    else if (ui.provider.value === "anthropic") {
      out["x-api-key"] = key;
      out["anthropic-version"] = "2023-06-01";
      out["anthropic-dangerous-direct-browser-access"] = "true";
    } else if (key) out.Authorization = `Bearer ${key}`;
    return out;
  }

  // Model names change often, so ask the service which ones this key can use.
  async function models() {
    const provider = ui.provider.value;
    if (provider === "gemini") {
      const data = await ask(`${base()}/models?pageSize=200`, { headers: headers() });
      return (data.models || [])
        .filter((m) => (m.supportedGenerationMethods || []).includes("generateContent"))
        .map((m) => m.name.replace(/^models\//, ""));
    }
    const data = await ask(`${base()}/models${provider === "anthropic" ? "?limit=100" : ""}`, { headers: headers() });
    return (data.data || []).map((m) => m.id);
  }

  async function complete(messages) {
    const provider = ui.provider.value;
    const model = ui.model.value;
    const system = instructions();
    const post = (path, body) => ask(`${base()}${path}`, { method: "POST", headers: headers(), body: JSON.stringify(body) });
    if (provider === "gemini") {
      const data = await post(`/models/${model}:generateContent`, {
        systemInstruction: { parts: [{ text: system }] },
        contents: messages.map((m) => ({ role: m.role === "user" ? "user" : "model", parts: [{ text: m.content }] })),
      });
      const parts = data.candidates?.[0]?.content?.parts || [];
      return parts.map((p) => p.text || "").join("");
    }
    if (provider === "anthropic") {
      const data = await post("/messages", { model, max_tokens: 2000, system, messages });
      return (data.content || []).map((c) => c.text || "").join("");
    }
    const data = await post("/chat/completions", { model, messages: [{ role: "system", content: system }, ...messages] });
    return data.choices?.[0]?.message?.content || "";
  }

  function show(kind, text) {
    const message = el("div", { class: `message ${kind}` }, text);
    const design = kind === "ai" && text.match(/```toml\s*\n([\s\S]*?)```/);
    if (design) {
      const button = el("button", { type: "button" }, "Load this design and check it");
      button.addEventListener("click", async () => {
        if (await window.PPApp.open(design[1])) panel.hidden = true;
        else button.textContent = "That design did not load. See the message at the top of the page.";
      });
      message.append(el("div", {}, button));
    }
    ui.log.append(message);
    message.scrollIntoView({ block: "nearest" });
    return message;
  }

  async function loadModels() {
    ui.model.replaceChildren(el("option", { value: "" }, "Loading models"));
    try {
      const names = await models();
      if (!names.length) throw new Error("The service listed no models for this key.");
      ui.model.replaceChildren(...names.map((n) => el("option", { value: n }, n)));
      const saved = JSON.parse(read("localStorage", SETTINGS) || "{}").model;
      if (names.includes(saved)) ui.model.value = saved;
      return true;
    } catch (error) {
      ui.model.replaceChildren(el("option", { value: "" }, "No models yet"));
      show("error", error.message);
      return false;
    }
  }

  function remember() {
    write("localStorage", SETTINGS, JSON.stringify({
      provider: ui.provider.value, base: ui.base.value, model: ui.model.value, keep: ui.keep.checked,
    }));
    write("localStorage", KEY, ui.keep.checked ? ui.key.value : "");
    write("sessionStorage", KEY, ui.key.value);
  }

  async function send() {
    const question = ui.box.value.trim();
    if (!question || busy) return;
    if (!ui.key.value.trim() && !ui.base.value.trim()) {
      show("error", "Add your key first, or use “Copy for another AI” below.");
      return;
    }
    busy = true;
    ui.send.disabled = true;
    try {
      if (!ui.model.value && !(await loadModels())) return;
      remember();
      show("you", question);
      history.push({ role: "user", content: question });
      ui.box.value = "";
      const waiting = show("ai", "Thinking");
      try {
        const answer = (await complete(history)) || "The service sent back an empty answer.";
        waiting.remove();
        show("ai", answer);
        history.push({ role: "assistant", content: answer });
      } catch (error) {
        waiting.remove();
        history.pop();
        ui.box.value = question;
        show("error", error.message);
      }
    } finally {
      busy = false;
      ui.send.disabled = false;
    }
  }

  async function copy() {
    const text = `${instructions()}\n\nMy question: ${ui.box.value.trim() || "Is this power setup safe, and what should I improve?"}`;
    try {
      await navigator.clipboard.writeText(text);
      show("ai", "Copied. Paste it into any AI chat you already use.");
    } catch (e) {
      ui.box.value = text;
      show("error", "Could not copy automatically. Select the text in the box and copy it.");
    }
  }

  function build() {
    built = true;
    const settings = JSON.parse(read("localStorage", SETTINGS) || "{}");
    const labelled = (text, control) => el("label", {}, el("span", {}, text), control);

    ui.provider = el("select", {}, ...Object.entries(PROVIDERS).map(([k, p]) => el("option", { value: k }, p.name)));
    ui.provider.value = settings.provider || "gemini";
    ui.key = el("input", { type: "password", autocomplete: "off", spellcheck: "false" });
    ui.key.value = read("sessionStorage", KEY) || read("localStorage", KEY) || "";
    ui.keep = el("input", { type: "checkbox" });
    ui.keep.checked = Boolean(settings.keep);
    ui.base = el("input", { type: "url", placeholder: PROVIDERS.openai.base });
    ui.base.value = settings.base || "";
    ui.model = el("select", {}, el("option", { value: "" }, "Listed after you add a key"));
    ui.log = el("div", { class: "log", "aria-live": "polite" });
    ui.box = el("textarea", { rows: "3", placeholder: "For example: what should I change to run 4 servos?", "aria-label": "Your question" });
    ui.send = el("button", { type: "button", class: "primary", onclick: send }, "Send");

    const baseRow = labelled("Service address (for Ollama: http://localhost:11434/v1)", ui.base);
    const showBase = () => { baseRow.hidden = ui.provider.value !== "openai"; };
    showBase();
    ui.provider.addEventListener("change", () => {
      showBase();
      ui.key.value = "";
      ui.base.value = "";
      history.length = 0;
      ui.model.replaceChildren(el("option", { value: "" }, "Listed after you add a key"));
    });
    ui.key.addEventListener("change", loadModels);
    ui.keep.addEventListener("change", remember);
    ui.model.addEventListener("change", remember);
    ui.box.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); send(); }
    });

    panel.append(
      el("div", { class: "row" }, el("h2", {}, "AI helper"),
        el("button", { type: "button", class: "link", onclick: () => { panel.hidden = true; } }, "Close")),
      el("p", { class: "hint" }, "Uses your own AI key. Your question, design and report go straight to the service you choose, and nowhere else."),
      labelled("Service", ui.provider),
      baseRow,
      labelled("Your API key", ui.key),
      el("label", { class: "check" }, ui.keep, el("span", {}, "Remember the key on this computer")),
      labelled("Model", ui.model),
      ui.log,
      ui.box,
      el("div", { class: "tools" }, ui.send,
        el("button", { type: "button", onclick: copy }, "Copy for another AI")));
    if (ui.key.value) loadModels();
  }

  document.getElementById("ask").addEventListener("click", () => {
    if (!built) build();
    panel.hidden = !panel.hidden;
    if (!panel.hidden) ui.box.focus();
  });
})();
