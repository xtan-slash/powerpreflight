"use strict";
// The quadcopter screen. The sums are in drone.py; this only asks and shows.
(function () {
  const $ = (id) => document.getElementById(id);
  const FIELDS = ["auw_g", "other_a", "esc_a", "cells", "capacity_mah", "c_rating",
    "connector", "motor", "table", "table_cells", "motor_max_a"];
  const STORE = "powerpreflight-drone";

  // The weight calculator: field, name, how many, and whether a quad needs it.
  const WEIGHTS = [
    ["w_frame", "frame", 1, true], ["w_motor", "motor", 4, true], ["w_prop", "propeller", 4, true],
    ["w_esc", "ESCs", 1, true], ["w_fc", "flight controller", 1, true], ["w_batt", "battery", 1, true],
    ["w_cam", "camera", 1, false], ["w_other", "other", 1, false],
  ];
  FIELDS.push(...WEIGHTS.map(([id]) => id));

  let parts = null;
  let answer = null;
  let timer = null;
  let asked = 0;

  function el(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function status(text) {
    $("status").textContent = text;
    $("status").hidden = !text;
  }

  // Lines such as "450 3.6" or "450, 3.6"; anything else is sent on as it is,
  // so the checker says what is wrong with it.
  function rows(text) {
    return text.split("\n").map((line) => line.trim()).filter(Boolean)
      .map((line) => line.split(/[\s,;]+/).map(Number));
  }

  function design() {
    const number = (id) => ($(id).value === "" ? null : Number($(id).value));
    return {
      auw_g: number("auw_g"), other_a: number("other_a") || 0, esc_a: number("esc_a"),
      cells: number("cells"), capacity_mah: number("capacity_mah"), c_rating: number("c_rating"),
      connector: $("connector").value, motor: $("motor").value, table: rows($("table").value),
      table_cells: number("table_cells"), motor_max_a: number("motor_max_a"),
    };
  }

  // Fills the all-up weight only once every needed part has a weight, so a
  // half-finished sum can never make the drone look lighter than it is.
  function weigh(fillIn) {
    const motor = parts && parts.motors[$("motor").value];
    $("w_motor").placeholder = motor && motor.weight_g ? `${motor.weight_g}` : "";
    const note = $("weigh-note");
    note.textContent = "The total goes into all-up weight once the first six boxes are filled. "
      + "Enter 0 for a part that is built into another.";
    if (WEIGHTS.every(([id]) => $(id).value === "")) return;
    let total = 0;
    const blank = [];
    for (const [id, name, count, needed] of WEIGHTS) {
      let grams = $(id).value === "" ? null : Number($(id).value);
      if (grams === null && id === "w_motor" && motor) grams = motor.weight_g || null;
      if (grams === null) {
        if (needed) blank.push(name);
      } else {
        total += grams * count;
      }
    }
    total = Math.round(total);
    if (blank.length) {
      note.textContent = `So far ${total} g. All-up weight changes once you also fill: ${blank.join(", ")}.`;
      return;
    }
    note.textContent = `Total: ${total} g.`;
    if (fillIn) $("auw_g").value = total;
  }

  function motorNote() {
    const motor = parts && parts.motors[$("motor").value];
    $("custom").hidden = Boolean(motor);
    $("motor-note").textContent = "";
    if (!motor) return;
    const link = el("a", motor.source_kind);
    link.href = motor.source;
    link.target = "_blank";
    link.rel = "noreferrer noopener";
    $("motor-note").append(
      `Tested with ${motor.prop} at ${motor.volts} V: up to ${motor.table.at(-1)[0]} g and `
      + `${motor.table.at(-1)[1]} A per motor. Figures from the `, link, ".");
  }

  function stat(list, label, value) {
    const box = el("div");
    box.append(el("dt", label), el("dd", value));
    list.append(box);
  }

  function show() {
    const out = $("result");
    out.replaceChildren();
    if (!answer) return;
    if (!answer.ok) {
      out.append(el("p", "Fill in your quadcopter, or choose an example.", "verdict"),
        el("p", `Next: ${answer.error}.`, "hint"));
      return;
    }
    const count = (severity) => answer.findings.filter((f) => f.severity === severity).length;
    const bad = count("error");
    const warn = count("warning");
    const verdict = bad ? `${bad} problem${bad > 1 ? "s" : ""} to fix before flying`
      : warn ? `${warn} thing${warn > 1 ? "s" : ""} to check before flying`
        : "No problems found";
    out.append(el("p", verdict, `verdict ${bad ? "bad" : warn ? "warn" : "ok"}`));

    const list = el("ul", undefined, "findings");
    for (const f of answer.findings) {
      const item = el("li", undefined, f.severity === "error" ? "bad" : "");
      const title = { error: "Problem", warning: "Check", note: "Note" }[f.severity];
      item.append(el("strong", `${title}: `), f.message);
      if (f.fix) item.append(el("p", f.fix, "hint"));
      list.append(item);
    }
    out.append(list);

    const numbers = el("dl", undefined, "numbers");
    stat(numbers, "Thrust to weight", `${answer.ratio.toFixed(1)} to 1`);
    stat(numbers, "Hover time", answer.minutes === null ? "Cannot hover" : `${answer.minutes.toFixed(1)} min`);
    stat(numbers, "Current at hover", answer.hover_a === null ? "-" : `${answer.hover_a.toFixed(1)} A`);
    stat(numbers, "Current at full throttle", `${answer.full_a.toFixed(1)} A`);
    stat(numbers, "Battery is rated for", `${answer.battery_a.toFixed(0)} A`);
    stat(numbers, "Most weight for 2 to 1", `${answer.weight_for_2_to_1_g.toFixed(0)} g`);
    out.append(numbers, el("p",
      "Hover time keeps 20% of the battery in reserve. Wind, moving and an old battery make real "
      + "flights shorter. Bench figures differ from flight, so test with care.", "hint"));
  }

  async function check() {
    const mine = ++asked;
    try {
      const reply = await window.PPEngine.call("drone", design());
      if (mine !== asked) return; // a newer question is on its way
      answer = reply;
      status("");
    } catch (error) {
      status(`Could not check: ${error.message}. Reload the page to try again.`);
      return;
    }
    show();
  }

  function changed(field) {
    motorNote();
    weigh(Boolean(field) && (field === "motor" || field.startsWith("w_")));
    try {
      localStorage.setItem(STORE, JSON.stringify(Object.fromEntries(FIELDS.map((id) => [id, $(id).value]))));
    } catch (e) { /* private windows may refuse; nothing else depends on it */ }
    clearTimeout(timer);
    timer = setTimeout(check, 250);
  }

  function fill(values) {
    for (const id of FIELDS) {
      if (values[id] !== undefined) $(id).value = values[id];
    }
    changed();
  }

  async function start() {
    status("Starting the checker…");
    try {
      parts = await window.PPEngine.call("drone_parts");
    } catch (error) {
      status(`Could not start: ${error.message}. Reload the page to try again.`);
      return;
    }
    for (const [key, motor] of Object.entries(parts.motors)) {
      $("motor").add(new Option(`${motor.name}, ${motor.inch} inch prop, ${motor.cells}S`, key));
    }
    for (const [key, plug] of Object.entries(parts.connectors)) {
      $("connector").add(new Option(plug.name, key));
    }
    for (const [key, example] of Object.entries(parts.examples)) {
      $("example").add(new Option(example.label, key));
    }
    let saved = {};
    try {
      saved = JSON.parse(localStorage.getItem(STORE)) || {};
    } catch (e) { /* start empty */ }
    fill(saved);
  }

  $("drone").addEventListener("submit", (event) => event.preventDefault());
  $("drone").addEventListener("input", (event) => {
    if (event.target.id !== "example") changed(event.target.id);
  });
  $("example").addEventListener("change", () => {
    const example = parts && parts.examples[$("example").value];
    if (!example) return;
    const blank = Object.fromEntries(WEIGHTS.map(([id]) => [id, ""]));
    if (example) fill({ ...blank, table: "", table_cells: "", motor_max_a: "", ...example });
  });

  window.PPDrone = {
    summary() {
      const found = answer && answer.ok
        ? answer.findings.map((f) => `- ${f.code}: ${f.message}`).join("\n") || "No problems found."
        : (answer && answer.error) || "(no result)";
      return `**Drone entered**\n\`\`\`json\n${JSON.stringify(design())}\n\`\`\`\n\n**What the checker showed**\n${found}`;
    },
  };

  start();
})();
