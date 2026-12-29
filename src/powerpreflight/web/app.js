"use strict";
(function () {
  const $ = (id) => document.getElementById(id);
  const DRAFT = "powerpreflight-design";
  const REGULATED = ["buck", "boost", "buck-boost", "linear"];
  const TOTALS = "__totals";

  let lib = null; // the parts library
  let design = blank();
  let last = null; // latest answer from the checker
  let group = "all";
  let search = "";
  let timer = 0;
  let sequence = 0;

  function blank() {
    return {
      robot: { name: "My robot" },
      battery: { cell: "generic-18650", series: 3, parallel: 1, cell_capacity_mah: 2000 },
      rails: [],
      loads: [],
    };
  }

  const EXAMPLES = {
    "Robot arm": {
      robot: { name: "Robot arm" },
      battery: { cell: "generic-18650", series: 3, parallel: 2, cell_capacity_mah: 2400, bms_a: 20 },
      rails: [{ part: "xl4016", name: "servo 5V", output_voltage: 5 }],
      loads: [
        { part: "arduino-uno-vin", rail: "battery" },
        { part: "mg995", rail: "servo 5V", quantity: 3, duty: 0.4 },
        { part: "sg90", rail: "servo 5V", quantity: 2, duty: 0.3 },
      ],
    },
    "Small rover": {
      robot: { name: "Small rover", target_runtime_min: 45 },
      battery: { cell: "samsung-25r", series: 3, parallel: 1, bms_a: 15 },
      rails: [
        { part: "lm2596", name: "logic 5V", output_voltage: 5 },
        { part: "xl4015", name: "motor 7V", output_voltage: 7 },
        { part: "l298n", name: "motor driver", source: "motor 7V" },
      ],
      loads: [
        { part: "esp32-devkit", rail: "logic 5V" },
        { part: "tt-motor", rail: "motor driver", quantity: 2, duty: 0.7 },
      ],
    },
    "A robot with mistakes": {
      robot: { name: "Robot with mistakes" },
      battery: { cell: "generic-18650", series: 2, parallel: 1, cell_capacity_mah: 2000 },
      rails: [{ part: "lm2596", name: "5V for everything", output_voltage: 5 }],
      loads: [
        { part: "arduino-uno", rail: "5V for everything" },
        { part: "mg996r", rail: "5V for everything", quantity: 4 },
      ],
    },
  };

  // Small DOM helper. Text always goes in as text, never as HTML.
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    for (const [key, value] of Object.entries(attrs)) {
      if (value === undefined || value === null || value === false) continue;
      if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
      else if (key === "class") node.className = value;
      else if (key === "value") node.value = value;
      else node.setAttribute(key, value === true ? "" : value);
    }
    node.append(...children.filter((c) => c !== null && c !== undefined && c !== false));
    return node;
  }

  const svg = (tag, attrs = {}, ...children) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    node.append(...children);
    return node;
  };

  const normalise = (name) => String(name).toLowerCase().replace(/_/g, " ").trim().split(/\s+/).join("-");
  const entry = (category, name) => (name ? (lib[category] || {})[normalise(name)] : undefined);
  const supplyEntry = (rail) => entry("regulator", rail.part) || entry("driver", rail.part);
  const railType = (rail) => rail.type || (supplyEntry(rail) || {}).type || "buck";
  const railName = (rail) => rail.name || rail.part || "supply";
  const loadName = (load) => load.name || load.part || "part";

  function unique(name) {
    const taken = new Set([...design.rails.map(railName), ...design.loads.map(loadName), "battery"]);
    if (!taken.has(name)) return name;
    let n = 2;
    while (taken.has(`${name} ${n}`)) n += 1;
    return `${name} ${n}`;
  }

  // ---- Form fields ----

  function field(label, id, obj, key, options = {}) {
    const { text = false, placeholder, scale = 1, after } = options;
    const stored = obj[key];
    const shown = stored === undefined ? "" : text ? stored : +(stored * scale).toFixed(6);
    const input = el("input", {
      id,
      type: text ? "text" : "number",
      step: text ? null : "any",
      min: text ? null : "0",
      inputmode: text ? null : "decimal",
      value: shown,
      placeholder,
    });
    input.addEventListener(text ? "change" : "input", () => {
      const raw = input.value.trim();
      if (raw === "") delete obj[key];
      else obj[key] = text ? raw : Number(raw) / scale;
      if (after) after(stored);
      changed();
    });
    return el("label", { for: id }, el("span", {}, label), input);
  }

  function select(label, id, value, options, onchange) {
    const box = el("select", { id });
    for (const [key, text, items] of options) {
      if (items) {
        box.append(el("optgroup", { label: text }, ...items.map(([k, t]) => el("option", { value: k }, t))));
      } else {
        box.append(el("option", { value: key }, text));
      }
    }
    box.value = value;
    box.addEventListener("change", () => onchange(box.value));
    return el("label", { for: id }, el("span", {}, label), box);
  }

  function tick(label, id, obj, key) {
    const input = el("input", { id, type: "checkbox" });
    input.checked = Boolean(obj[key]);
    input.addEventListener("change", () => {
      if (input.checked) obj[key] = true;
      else delete obj[key];
      changed();
    });
    return el("label", { for: id, class: "tick" }, input, el("span", {}, label));
  }

  // ---- Wires, diodes, capacitors and transistors ----

  const WIRED = ["wire_awg", "wire_mm2", "wire_length_m", "diode", "capacitor_v"];
  const AWG = [30, 28, 26, 24, 22, 20, 18, 16, 14, 12, 10].map((n) => [String(n), `AWG ${n}`]);
  const library = (category) => Object.entries(lib[category] || {}).map(([k, p]) => [k, p.description]);

  function choose(label, id, obj, key, options) {
    const value = obj[key] === undefined ? "" : key === "wire_awg" ? String(obj[key]) : normalise(obj[key]);
    return select(label, `${id}-${key}`, value, [["", "None"], ...options], (chosen) => {
      if (chosen === "") delete obj[key];
      else obj[key] = key === "wire_awg" ? Number(chosen) : chosen;
      if (key === "switch" && chosen === "") delete obj.control_v;
      structural();
    });
  }

  // `supply` is true for the battery and regulators, false for a part that uses power.
  function wiring(obj, id, supply) {
    const fields = el("div", { class: "fields" },
      choose("Wire thickness", id, obj, "wire_awg", AWG),
      field("Or wire area (mm²)", `${id}-mm2`, obj, "wire_mm2"),
      field("Wire length, one way (m)", `${id}-length`, obj, "wire_length_m"),
      choose("Diode in series", id, obj, "diode", library("diode")));
    if (supply) {
      fields.append(field("Capacitor rated for (V)", `${id}-capacitor`, obj, "capacitor_v"));
    } else {
      fields.append(choose("Switched by", id, obj, "switch", library("transistor")));
      if (obj.switch) {
        fields.append(
          field("Control pin (V)", `${id}-control`, obj, "control_v", { placeholder: 5 }),
          tick("Has a flyback diode", `${id}-flyback`, obj, "flyback"));
      }
    }
    const used = [...WIRED, "switch"].some((key) => obj[key] !== undefined);
    return el("details", { open: used || null },
      el("summary", {}, supply ? "Wires, diode and capacitor" : "Wires, diode and transistor"), fields);
  }

  // Redraw the form, keeping the keyboard where it was.
  function redraw() {
    setTimeout(() => {
      const id = document.activeElement && document.activeElement.id;
      renderBattery();
      renderSupplies();
      renderLoads();
      if (id && $(id)) $(id).focus({ preventScroll: true });
    }, 0);
  }

  const structural = () => { redraw(); changed(); };

  // ---- Battery ----

  function chooseBattery(key) {
    const old = design.battery;
    if (key === TOTALS) {
      design.battery = {
        name: "battery pack", nominal_voltage: 7.4, min_voltage: 6.6,
        max_voltage: 8.4, capacity_mah: 2200, max_discharge_a: 20,
      };
    } else {
      design.battery = { cell: key, series: old.series || 3, parallel: old.parallel || 1 };
      if (old.bms_a) design.battery.bms_a = old.bms_a;
      if (!lib.cell[key].capacity_mah) design.battery.cell_capacity_mah = 2000;
    }
    for (const setting of WIRED) if (old[setting] !== undefined) design.battery[setting] = old[setting];
    structural();
  }

  function renderBattery() {
    const battery = design.battery;
    const cell = entry("cell", battery.cell);
    const choices = Object.entries(lib.cell).map(([key, c]) => [key, c.description]);
    choices.push([TOTALS, "A battery pack: I will type its figures"]);

    const fields = el("div", { class: "fields" });
    if (battery.cell !== undefined) {
      fields.append(
        field("Cells in series", "b-series", battery, "series"),
        field("Rows in parallel", "b-parallel", battery, "parallel"),
        field("Capacity per cell (mAh)", "b-capacity", battery, "cell_capacity_mah",
          { placeholder: cell && cell.capacity_mah }),
        field("BMS or fuse limit (A)", "b-bms", battery, "bms_a", { placeholder: "none" }),
        field("Max amps per cell", "b-amps", battery, "cell_max_a",
          { placeholder: (cell && cell.max_discharge_a) || "1C" }),
        field("Or its C rating", "b-c", battery, "c_rating", { placeholder: "optional" }),
      );
    } else {
      fields.append(
        field("Normal voltage (V)", "b-nom", battery, "nominal_voltage"),
        field("Lowest voltage (V)", "b-min", battery, "min_voltage"),
        field("Full voltage (V)", "b-max", battery, "max_voltage"),
        field("Capacity (mAh)", "b-mah", battery, "capacity_mah"),
        field("Max current (A)", "b-current", battery, "max_discharge_a"),
      );
    }

    $("battery").replaceChildren(
      el("h2", { id: "h-battery" }, "Robot and battery"),
      el("div", { class: "fields" },
        field("Robot name", "r-name", design.robot, "name", { text: true }),
        field("Wanted run time (minutes)", "r-target", design.robot, "target_runtime_min",
          { placeholder: "optional" })),
      select("Battery or cell", "b-cell", battery.cell === undefined ? TOTALS : normalise(battery.cell),
        choices, chooseBattery),
      fields,
      el("p", { class: "hint", id: "pack" }, packText()),
      wiring(battery, "b", true));
  }

  function packText() {
    if (!last || !last.ok) return "";
    const b = last.robot.battery;
    return `Pack: ${b.nominal_voltage} V (${b.min_voltage} to ${b.max_voltage} V), ` +
      `${b.capacity_mah} mAh, up to ${b.max_discharge_a} A`;
  }

  // ---- Supplies and motor drivers ----

  function addSupply(choice) {
    if (!choice) return;
    const [how, what] = choice.split(":");
    let rail;
    if (how === "part") {
      const found = entry("regulator", what) || entry("driver", what);
      rail = { part: what, name: unique(what) };
      if (found.type !== "driver" && !found.output_voltage) rail.output_voltage = 5;
    } else if (what === "driver") {
      rail = { name: unique("motor driver"), type: "driver", channels: 2, channel_a: 1, channel_peak_a: 2, drop_v: 1 };
    } else if (what === "direct") {
      rail = { name: unique("switched line"), type: "direct" };
    } else {
      rail = { name: unique(`${what} supply`), type: what, output_voltage: 5, max_current_a: 2 };
    }
    design.rails.push(rail);
    structural();
  }

  function rename(rail, old) {
    const before = old || rail.part || "supply";
    if (!rail.name) rail.name = before;
    for (const other of design.rails) if (other.source === before) other.source = rail.name;
    for (const load of design.loads) if (load.rail === before) load.rail = rail.name;
    redraw();
  }

  function removeSupply(index) {
    const [gone] = design.rails.splice(index, 1);
    const fallback = gone.source || "battery";
    for (const rail of design.rails) if (rail.source === railName(gone)) rail.source = fallback;
    for (const load of design.loads) if (load.rail === railName(gone)) load.rail = fallback;
    structural();
  }

  const sources = (except) => [
    ["battery", "Battery"],
    ...design.rails.filter((r) => r !== except).map((r) => [railName(r), railName(r)]),
  ];

  function renderSupplies() {
    const cards = design.rails.map((rail, i) => {
      const found = supplyEntry(rail) || {};
      const type = railType(rail);
      const id = `s${i}`;
      const main = el("div", { class: "fields" },
        field("Name", `${id}-name`, rail, "name", { text: true, after: (old) => rename(rail, old) }),
        select("Powered from", `${id}-source`, rail.source || "battery", sources(rail),
          (value) => { rail.source = value; structural(); }));
      if (REGULATED.includes(type)) {
        main.append(field("Output (V)", `${id}-out`, rail, "output_voltage", { placeholder: found.output_voltage }));
      }
      const details = el("div", { class: "fields" });
      const extra = (label, key) => details.append(field(label, `${id}-${key}`, rail, key, { placeholder: found[key] }));
      if (type === "driver") {
        extra("Channels", "channels");
        extra("Amps per channel", "channel_a");
        extra("Peak amps per channel", "channel_peak_a");
        extra("Voltage lost (V)", "drop_v");
      } else if (type !== "direct") {
        extra("Max current (A)", "max_current_a");
        extra("Short burst current (A)", "peak_current_a");
        if (type !== "linear") extra("Efficiency (0 to 1)", "efficiency");
        if (type === "buck" || type === "linear") extra("Dropout (V)", "dropout_v");
        if (type === "linear") extra("Heat limit (W)", "max_dissipation_w");
      }
      if (type !== "direct") {
        extra("Lowest input (V)", "min_input_v");
        extra("Highest input (V)", "max_input_v");
      }
      const custom = !rail.part;
      return el("article", {},
        el("div", { class: "row" },
          el("strong", {}, found.description || `Your own ${type === "direct" ? "switch or wire" : type}`),
          el("button", { type: "button", class: "link", onclick: () => removeSupply(i), "aria-label": `Remove ${railName(rail)}` }, "Remove")),
        main,
        type === "direct" ? null : el("details", { open: custom || null }, el("summary", {}, "Ratings"), details),
        wiring(rail, id, true));
    });

    const options = (category) => Object.entries(lib[category] || {}).map(([k, p]) => [`part:${k}`, p.description]);
    $("supplies").replaceChildren(
      el("h2", { id: "h-supplies" }, "Voltage regulators and motor drivers"),
      ...cards,
      select("Add one", "add-supply", "", [
        ["", "Choose a regulator or driver"],
        [null, "Regulators", options("regulator")],
        [null, "Motor drivers", options("driver")],
        [null, "Your own", [
          ["own:buck", "Step-down (buck)"], ["own:boost", "Step-up (boost)"],
          ["own:buck-boost", "Step-up/down (buck-boost)"], ["own:linear", "Linear regulator"],
          ["own:driver", "Motor driver"], ["own:direct", "Switch, fuse or plain wire"]]],
      ], addSupply));
  }

  // ---- Parts that use power ----

  const groupOf = (part) => part.group || "other";

  function defaultSupply(kind, which) {
    const driver = design.rails.find((r) => railType(r) === "driver");
    const regulator = design.rails.find((r) => REGULATED.includes(railType(r)));
    if (kind === "motor" && which !== "board" && driver) return railName(driver);
    return regulator ? railName(regulator) : "battery";
  }

  function addPart(key) {
    const part = lib.load[key];
    const same = design.loads.find((l) => l.part === key);
    if (same) same.quantity = (same.quantity || 1) + 1;
    else design.loads.push({ part: key, rail: defaultSupply(part.kind, part.group), quantity: 1 });
    structural();
  }

  function addOwn() {
    design.loads.push({ name: unique("my part"), kind: "other", rail: defaultSupply("other"), quantity: 1, typical_a: 0.1, peak_a: 0.2 });
    structural();
  }

  function addResistor() {
    design.loads.push({ name: unique("resistor"), kind: "other", rail: defaultSupply("other"), quantity: 1, resistor_ohm: 1000 });
    structural();
  }

  function matches() {
    const words = search.toLowerCase().split(/\s+/).filter(Boolean);
    return Object.entries(lib.load).filter(([key, part]) => {
      if (group !== "all" && groupOf(part) !== group) return false;
      const text = `${key} ${part.description} ${groupOf(part)}`.toLowerCase();
      return words.every((word) => text.includes(word));
    });
  }

  function renderPicker() {
    const found = matches();
    const rows = found.slice(0, 60).map(([key, part]) =>
      el("li", {},
        el("button", { type: "button", id: `add-${key}`, onclick: () => addPart(key) },
          el("span", {}, part.description),
          el("small", {}, part.vf ? `${part.vf} V forward, up to ${part.max_a * 1000} mA` : `${part.typical_a} A, up to ${part.peak_a} A`))));
    if (!rows.length) rows.push(el("li", { class: "hint" }, "No part matches. Use “Add your own part” below."));
    if (found.length > 60) rows.push(el("li", { class: "hint" }, `${found.length - 60} more: type to narrow the list.`));
    $("picker").replaceChildren(...rows);
  }

  function renderChips() {
    const groups = ["all", ...new Set(Object.values(lib.load).map(groupOf))];
    $("chips").replaceChildren(...groups.map((name) =>
      el("button", {
        type: "button", id: `g-${name}`, "aria-pressed": String(name === group),
        onclick: () => { group = name; renderChips(); renderPicker(); },
      }, name === "all" ? "All" : name)));
  }

  function renderLoads() {
    const added = design.loads.map((load, i) => {
      const found = entry("load", load.part) || {};
      const id = `l${i}`;
      const details = el("div", { class: "fields" });
      const extra = (label, key) => details.append(field(label, `${id}-${key}`, load, key, { placeholder: found[key] }));
      const led = load.vf !== undefined || found.vf !== undefined;
      const resistive = led || load.resistor_ohm !== undefined;
      if (resistive) {
        details.append(field("Resistor rating (W)", `${id}-watts`, load, "resistor_w", { placeholder: 0.25 }));
        if (led) {
          extra("LED forward voltage (V)", "vf");
          extra("LED max current (A)", "max_a");
        }
      } else {
        extra("Normal current (A)", "typical_a");
        extra("Peak or stall current (A)", "peak_a");
        extra("Resting current (A)", "idle_a");
        extra("Lowest voltage (V)", "min_voltage");
        extra("Highest voltage (V)", "max_voltage");
      }
      if (!load.part) {
        details.prepend(
          field("Name", `${id}-name`, load, "name", { text: true }),
          select("Kind", `${id}-kind`, load.kind || "other",
            [["logic", "Controller or logic"], ["motor", "Motor"], ["servo", "Servo"], ["other", "Other"]],
            (value) => { load.kind = value; structural(); }));
      }
      return el("article", {},
        el("div", { class: "row" },
          el("strong", {}, found.description || loadName(load)),
          el("button", { type: "button", class: "link", "aria-label": `Remove ${loadName(load)}`, onclick: () => { design.loads.splice(i, 1); structural(); } }, "Remove")),
        el("div", { class: "fields three" },
          field("How many", `${id}-qty`, load, "quantity", { placeholder: 1 }),
          select("Powered from", `${id}-rail`, load.rail || "battery", sources(),
            (value) => { load.rail = value; structural(); }),
          field("Busy % of the time", `${id}-duty`, load, "duty", { scale: 100, placeholder: 100 }),
          resistive ? field(led ? "Series resistor (ohm)" : "Resistance (ohm)", `${id}-ohm`, load, "resistor_ohm") : null),
        el("details", { open: (!load.part && !resistive) || null },
          el("summary", {}, resistive ? "Resistor and LED figures" : "Current and voltage"), details),
        wiring(load, id, false));
    });

    const box = el("input", { id: "search", type: "search", placeholder: "Search parts, for example servo or ESP32", value: search, "aria-label": "Search parts" });
    box.addEventListener("input", () => { search = box.value; renderPicker(); });

    $("loads").replaceChildren(
      el("h2", { id: "h-loads" }, "Boards, motors and sensors"),
      ...added,
      el("h3", {}, "Add a part"),
      box,
      el("div", { id: "chips", class: "chips" }),
      el("ul", { id: "picker", class: "picker" }),
      el("button", { type: "button", id: "own", onclick: addOwn }, "Add your own part"),
      el("button", { type: "button", id: "resistor", onclick: addResistor }, "Add a resistor"));
    renderChips();
    renderPicker();
  }

  // ---- Results ----

  const amps = (value) => `${value.toFixed(2)} A`;
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

  function verdict(report) {
    if (report.errors) return ["bad", `${plural(report.errors, "problem")} to fix before wiring`];
    if (report.warnings) return ["warn", `Should work, with ${plural(report.warnings, "thing")} to check`];
    return ["ok", "No problems found"];
  }

  // Wiring diagram: wire thickness follows peak current, colour follows findings.
  function diagram(robot, report) {
    const worst = {};
    for (const f of report.findings) if (worst[f.subject] !== "error") worst[f.subject] = f.severity;
    const state = (name) => ({ error: "bad", warning: "warn" })[worst[name]] || "ok";
    const results = Object.fromEntries(report.rails.map((r) => [r.name, r]));
    const W = 156, H = 42, GAP = 44, ROW = 52;
    let row = 0;
    let depth = 0;

    function node(name, title, sub, peak, isLoad, level) {
      depth = Math.max(depth, level);
      const children = isLoad ? [] : [
        ...robot.rails.filter((r) => r.source === name).map((r) =>
          node(r.name, r.name, `${results[r.name].voltage.nominal.toFixed(1)} V, ${amps(results[r.name].current.peak)} peak`,
            results[r.name].current.peak, false, level + 1)),
        ...robot.loads.filter((l) => l.rail === name).map((l) =>
          node(l.name, l.quantity > 1 ? `${l.quantity} × ${l.name}` : l.name, `${amps(l.peak_a * l.quantity)} peak`,
            l.peak_a * l.quantity, true, level + 1)),
      ];
      const y = children.length ? (children[0].y + children[children.length - 1].y) / 2 : row++ * ROW;
      return { name, title, sub, peak, level, y, children, state: state(isLoad || name !== "battery" ? name : robot.battery.name) };
    }

    const root = node("battery", "Battery", `${robot.battery.nominal_voltage} V, ${amps(report.battery_current.peak)} peak`,
      report.battery_current.peak, false, 0);
    const wires = [], boxes = [];
    (function draw(n) {
      const x = n.level * (W + GAP);
      for (const child of n.children) {
        const cx = child.level * (W + GAP);
        const mid = x + W + GAP / 2;
        wires.push(svg("path", {
          d: `M${x + W} ${n.y + H / 2}H${mid}V${child.y + H / 2}H${cx}`,
          class: `wire ${child.state}`,
          "stroke-width": Math.min(1.5 + child.peak * 0.7, 9),
        }));
        draw(child);
      }
      const short = (text, max) => (text.length > max ? `${text.slice(0, max - 1)}…` : text);
      boxes.push(svg("g", { class: `node ${n.state}`, transform: `translate(${x} ${n.y})` },
        svg("title", {}, `${n.title}: ${n.sub}`),
        svg("rect", { width: W, height: H, rx: 4 }),
        svg("text", { x: 9, y: 17, class: "title" }, short(n.title, 21)),
        svg("text", { x: 9, y: 33 }, short(n.sub, 26))));
    })(root);

    const width = (depth + 1) * (W + GAP) - GAP + 2;
    const height = row * ROW - (ROW - H) + 2;
    const picture = svg("svg", {
      viewBox: `-1 -1 ${width} ${height}`, width, height, role: "img",
      "aria-label": "Wiring diagram from the battery to every part",
    }, ...wires, ...boxes);
    return el("div", { class: "diagram" }, picture);
  }

  function sourcesUsed() {
    const used = new Map();
    const note = (category, name) => {
      const found = entry(category, name);
      if (found) used.set(normalise(name), found);
    };
    note("cell", design.battery.cell);
    for (const rail of design.rails) { note("regulator", rail.part); note("driver", rail.part); }
    for (const load of design.loads) {
      note("load", load.part);
      note("transistor", load.switch);
    }
    for (const item of [design.battery, ...design.rails, ...design.loads]) note("diode", item.diode);
    return [...used].map(([name, part]) =>
      el("li", {}, el("strong", {}, name), `: ${part.note} `,
        /^https?:\/\//.test(part.reference || "")
          ? el("a", { href: part.reference, target: "_blank", rel: "noreferrer noopener" }, "Source")
          : null));
  }

  function renderResult() {
    const out = $("result");
    const jump = $("jump");
    if (!last) return;
    if (!last.ok) {
      const empty = !design.loads.length;
      out.replaceChildren(
        el("h2", { class: "verdict" }, empty ? "Add the parts your robot uses" : "Something needs filling in"),
        el("p", {}, empty ? "Pick your battery, then add regulators, boards and motors. Results appear here as you go. You can also load an example from the top of the page." : last.error));
      jump.hidden = true;
      return;
    }
    const { report, robot } = last;
    const [state, text] = verdict(report);
    const limit = robot.battery.max_discharge_a;
    const share = Math.min(report.battery_current.peak / limit, 1);
    const fill = el("span", { class: state === "ok" ? "" : share > 1 - 1e-9 ? "bad" : share > 0.8 ? "warn" : "" });
    fill.style.width = `${share * 100}%`;
    const runtime = report.runtime_min === null ? "not known" : `${Math.round(report.runtime_min)} minutes`;

    out.replaceChildren(
      el("h2", { class: `verdict ${state}` }, text),
      el("ul", { class: "findings" }, ...report.findings.map((f) =>
        el("li", { class: f.severity === "error" ? "bad" : "warn" },
          el("p", {}, el("strong", {}, `${f.severity === "error" ? "Problem" : "Check"} at ${f.subject}. `), f.message),
          el("p", { class: "fix" }, `Fix: ${f.suggestion}`),
          el("small", {}, f.code)))),
      el("dl", { class: "numbers" },
        el("div", {}, el("dt", {}, "Estimated run time"), el("dd", {}, runtime)),
        el("div", {}, el("dt", {}, "Average battery current"), el("dd", {}, amps(report.battery_current.average))),
        el("div", {}, el("dt", {}, "Everything stalling at once"), el("dd", {}, amps(report.battery_current.peak)))),
      el("div", { class: "meter", role: "img", "aria-label": `Peak current is ${amps(report.battery_current.peak)} of ${limit} A allowed` }, fill),
      el("p", { class: "hint" }, `Peak current against the battery limit of ${limit} A`),
      el("h3", {}, "Wiring"),
      diagram(robot, report),
      el("p", { class: "hint" }, "Thicker wires carry more current at peak."),
      el("details", {}, el("summary", {}, "Where the part figures come from"), el("ul", { class: "sources" }, ...sourcesUsed())),
      el("p", { class: "hint" }, "These are estimates from typical figures. Measure your own parts before trusting a tight margin, and fuse your battery."));
    jump.hidden = false;
    jump.className = state;
    jump.textContent = `${text}. Show results`;
  }

  // ---- Checking, saving, opening ----

  function changed() {
    try { localStorage.setItem(DRAFT, JSON.stringify(design)); } catch (e) { /* no storage */ }
    clearTimeout(timer);
    timer = setTimeout(check, 200);
  }

  async function check() {
    const mine = ++sequence;
    try {
      const answer = await window.PPEngine.call("check", design);
      if (mine !== sequence) return; // a newer change is on its way
      last = answer;
    } catch (error) {
      last = { ok: false, error: `The checker did not answer: ${error.message}` };
    }
    renderResult();
    if ($("pack")) $("pack").textContent = packText();
  }

  function say(text) {
    $("status").textContent = text || "";
    $("status").hidden = !text;
  }

  function download(name, text) {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    el("a", { href: url, download: name }).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  const fileName = () => normalise(design.robot.name || "robot").replace(/[^a-z0-9-]/g, "") || "robot";

  async function openText(text) {
    const answer = await window.PPEngine.call("open", { text });
    if (!answer.ok) { say(`Could not open it: ${answer.error}`); return false; }
    load(answer.design);
    say("");
    return true;
  }

  function load(next) {
    design = { robot: {}, rails: [], loads: [], ...structuredClone(next) };
    redraw();
    changed();
  }

  function decode(buffer) {
    const bytes = new Uint8Array(buffer);
    const encoding = bytes[0] === 0xff && bytes[1] === 0xfe ? "utf-16le"
      : bytes[0] === 0xfe && bytes[1] === 0xff ? "utf-16be" : "utf-8";
    return new TextDecoder(encoding).decode(buffer);
  }

  function wire() {
    $("example").append(el("option", { value: "" }, "Load an example"),
      ...Object.keys(EXAMPLES).map((name) => el("option", { value: name }, name)));
    $("example").addEventListener("change", () => {
      if ($("example").value) load(EXAMPLES[$("example").value]);
      $("example").value = "";
    });
    $("open").addEventListener("click", () => $("file").click());
    $("file").addEventListener("change", async () => {
      const file = $("file").files[0];
      if (file) await openText(decode(await file.arrayBuffer()));
      $("file").value = "";
    });
    $("save").addEventListener("click", async () => {
      const answer = await window.PPEngine.call("save", design);
      if (answer.ok) download(`${fileName()}.toml`, answer.text);
    });
    $("report").addEventListener("click", () => {
      if (last && last.ok) download(`${fileName()}-report.md`, last.markdown);
      else say("There is no report yet: finish the design first.");
    });
    $("reset").addEventListener("click", () => {
      if (!design.loads.length || confirm("Clear this design and start over?")) load(blank());
    });
  }

  async function start() {
    say(window.PPEngine.mode === "web" ? "Loading the checker. The first visit takes a few seconds." : "");
    try {
      const answer = await window.PPEngine.call("library");
      lib = answer.parts;
    } catch (error) {
      say(`Could not start: ${error.message}. Reload the page to try again.`);
      return;
    }
    say("");
    try {
      const saved = JSON.parse(localStorage.getItem(DRAFT));
      if (saved && saved.battery && Array.isArray(saved.loads)) design = saved;
    } catch (e) { /* no draft */ }
    wire();
    redraw();
    check();
  }

  window.PPApp = {
    context: () => ({ design, answer: last, parts: lib }),
    open: openText,
  };
  start();
})();
