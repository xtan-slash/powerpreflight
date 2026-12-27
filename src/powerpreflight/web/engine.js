"use strict";
// The screen asks questions; Python answers them. In the offline app the Python
// runs in the local server, on the website it runs inside the browser (Pyodide).
(function () {
  const config = window.PP_CONFIG || { mode: "local" };
  let python = null;

  async function local(action, payload) {
    const reply = await fetch(`/api/${action}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!reply.ok) throw new Error(`the app answered with error ${reply.status}`);
    return reply.json();
  }

  function script(src) {
    return new Promise((done, fail) => {
      const tag = document.createElement("script");
      tag.src = src;
      tag.onload = done;
      tag.onerror = () => fail(new Error(`could not load ${src}`));
      document.head.append(tag);
    });
  }

  async function start() {
    await script(`${config.pyodide}pyodide.js`);
    const py = await window.loadPyodide({ indexURL: config.pyodide });
    const archive = await fetch("powerpreflight.zip");
    if (!archive.ok) throw new Error("could not load the checker");
    py.unpackArchive(await archive.arrayBuffer(), "zip", { extractDir: "/pp" });
    py.runPython("import sys; sys.path.insert(0, '/pp')");
    return py.pyimport("powerpreflight.api");
  }

  async function web(action, payload) {
    if (!python) python = start().catch((error) => { python = null; throw error; });
    const api = await python;
    return JSON.parse(api.handle_json(action, JSON.stringify(payload)));
  }

  window.PPEngine = {
    mode: config.mode,
    call: (action, payload = {}) => (config.mode === "web" ? web : local)(action, payload),
  };
})();
