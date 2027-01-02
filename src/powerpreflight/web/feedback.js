"use strict";
// Feedback. The site has no server to post to, so a report opens as a new
// GitHub issue that the visitor reads and submits, or gets copied to send on.
(function () {
  const $ = (id) => document.getElementById(id);
  const ISSUES = "https://github.com/xtan-slash/powerpreflight/issues/new";
  const LONGEST = 7000; // GitHub refuses very long links

  let toml = "";
  let version = "";
  let lastError = "";

  window.addEventListener("error", (event) => { lastError = event.message; });
  window.addEventListener("unhandledrejection", (event) => {
    lastError = String((event.reason && event.reason.message) || event.reason);
  });

  function shown() {
    const answer = window.PPApp && window.PPApp.context().answer;
    if (!answer) return "";
    if (!answer.ok) return answer.error;
    return answer.report.findings.map((f) => `- ${f.code} at ${f.subject}: ${f.message}`).join("\n")
      || "No problems found.";
  }

  function report(withDesign) {
    const parts = [
      `**What happened?**\n${$("fb-what").value.trim()}`,
      `**What did you expect?**\n${$("fb-expected").value.trim() || "(not said)"}`,
    ];
    if (withDesign) {
      if (shown()) parts.push(`**What the checker showed**\n${shown()}`);
      if (toml) parts.push(`**Design file**\n\`\`\`toml\n${toml.trim()}\n\`\`\``);
    }
    if (withDesign && window.PPDrone) parts.push(window.PPDrone.summary());
    const where = window.PPEngine.mode === "web" ? "website" : "offline app";
    const message = [$("status").hidden ? "" : $("status").textContent, lastError].filter(Boolean).join(" / ");
    parts.push(`**Where**\nPowerPreflight ${version || "(version unknown)"}, ${where}\n${navigator.userAgent}`
      + (message ? `\nMessage: ${message}` : ""));
    return parts.join("\n\n");
  }

  function link(body) {
    const first = $("fb-what").value.trim().split("\n")[0].slice(0, 60);
    const title = `[${$("fb-kind").value}] ${first}`;
    return `${ISSUES}?${new URLSearchParams({ title, body })}`;
  }

  // Kept up to date as the visitor types, so the button is a plain link that
  // no pop-up blocker stops.
  function update() {
    const send = $("fb-send");
    if (!$("fb-what").value.trim()) {
      send.removeAttribute("href");
      send.setAttribute("aria-disabled", "true");
      $("fb-note").textContent = "Write what happened first.";
      return;
    }
    send.removeAttribute("aria-disabled");
    let url = link(report($("fb-design").checked));
    let note = "";
    if (url.length > LONGEST) {
      url = link("The report is too long for a link. Press “Copy report” and paste it here.");
      note = "This report is too long for a link: press Copy report, then paste it on GitHub.";
    }
    send.href = url;
    $("fb-note").textContent = note;
  }

  async function gather() {
    const wait = (promise) => Promise.race([
      promise, new Promise((done) => setTimeout(done, 4000, null)),
    ]).catch(() => null);
    const about = await wait(window.PPEngine.call("library"));
    if (about) version = about.version;
    const context = window.PPApp && window.PPApp.context();
    const saved = context && context.design.loads.length
      ? await wait(window.PPEngine.call("save", context.design)) : null;
    toml = saved && saved.ok ? saved.text : "";
    update();
  }

  $("feedback-open").addEventListener("click", () => {
    toml = "";
    $("feedback").showModal();
    update();
    gather();
  });
  $("fb-close").addEventListener("click", () => $("feedback").close());
  for (const id of ["fb-kind", "fb-what", "fb-expected", "fb-design"]) {
    $(id).addEventListener("input", update);
  }
  // The form opens by itself (a plain link); copying is a convenience on top.
  $("fb-form").addEventListener("click", () => {
    if (!$("fb-what").value.trim()) return;
    navigator.clipboard.writeText(report($("fb-design").checked))
      .then(() => { $("fb-note").textContent = "Report copied: paste it into the form."; })
      .catch(() => { $("fb-note").textContent = "Could not copy. Type it into the form instead."; });
  });
  $("fb-copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(report($("fb-design").checked));
      $("fb-note").textContent = "Copied.";
    } catch (e) {
      $("fb-note").textContent = "Your browser would not copy it. Open it on GitHub instead.";
    }
  });
})();
