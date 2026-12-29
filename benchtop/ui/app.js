/* Benchtop hub. Plain JS, no build step: edit and reload. Each tool is one object in TOOLS below. */
(function () {
  "use strict";

  const TOKEN = document.querySelector('meta[name="benchtop-token"]').content;
  const I = window.ICONS, ART = window.ART;
  const $ = (sel, el = document) => el.querySelector(sel);
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const REPO = "https://github.com/cinegach/benchtop";

  async function api(path, body) {
    const res = await fetch("/api/" + path, {
      method: body === undefined ? "GET" : "POST",
      headers: { "X-Benchtop-Token": TOKEN, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
    return data;
  }
  const fileUrl = (p) => `/file?t=${encodeURIComponent(TOKEN)}&p=${encodeURIComponent(p)}`;

  // ------------------------------------------------------------------ state
  const NODE_COLORS = { Navy: "#3a5a9e", Blue: "#3d8bff", Orange: "#ff9a3c", Teal: "#2fb5a8", Purple: "#a970ff" };
  const state = {
    tool: localStorage.getItem("benchtop.tool") || "silence",
    status: null,
    meta: null,
    job: null,
    silence: { p: { preset: "natural", auto: true, threshold: -38, minSilence: 0.5, padding: 0.12, minKeep: 0.3, fillers: false, fillerWords: "um, uh, umm, uhh, er, erm, ah, hmm", output: "timeline" }, file: "", result: null, action: null },
    vfx: { p: { source: "markers", markerColor: "Red", clipColor: "Orange", track: 2, handles: 8, prefix: "SH", startNumber: 10, step: 10, digits: 3, plates: "none", outputDir: "" }, file: "", result: null, action: null },
    deliver: { p: { masterMode: "file", masterFile: "", presets: ["web_1080", "vertical", "square", "wav"], reframe: "blur", title: "", version: 1, pattern: "{title}_{deliverable}_{size}_v{version}", loudness: false, outputDir: "" }, result: null, action: null },
    doctor: { p: { searchFolders: null, allowOtherFormats: false }, file: "", result: null, action: null, picks: {}, skip: {} },
    color: { p: { working: "davinci", strength: 1, match: true, watch: true, outputDir: "" }, file: "", result: null, applied: null, action: null, cams: {}, pick: 0 },
  };
  try {
    const saved = JSON.parse(localStorage.getItem("benchtop.params") || "{}");
    for (const k of ["silence", "vfx", "deliver", "doctor", "color"]) if (saved[k]) Object.assign(state[k].p, saved[k]);
  } catch (e) { /* first run */ }
  const persist = () => {
    try {
      localStorage.setItem("benchtop.params", JSON.stringify({ silence: state.silence.p, vfx: state.vfx.p, deliver: state.deliver.p, doctor: state.doctor.p, color: state.color.p }));
      localStorage.setItem("benchtop.tool", state.tool);
    } catch (e) { /* storage can be unavailable */ }
  };
  const live = () => state.status && (state.status.mode === "studio" || state.status.mode === "demo");

  // ------------------------------------------------------------------ helpers
  const fmtTime = (s) => {
    s = Math.max(0, Number(s) || 0);
    const m = Math.floor(s / 60), r = s - m * 60;
    return m ? `${m}:${r.toFixed(0).padStart(2, "0")}` : `${r.toFixed(1)}s`;
  };
  const fmtBytes = (b) => (b > 1e9 ? (b / 1e9).toFixed(2) + " GB" : b > 1e6 ? (b / 1e6).toFixed(1) + " MB" : Math.max(1, Math.round(b / 1e3)) + " KB");
  const base = (p) => String(p || "").split(/[\\/]/).pop();
  const seg = (bind, value, options) =>
    `<div class="seg">${options.map(([v, l]) => `<button data-action="set" data-bind="${bind}" data-value="${esc(v)}" class="${String(v) === String(value) ? "on" : ""}">${esc(l)}</button>`).join("")}</div>`;
  const toggle = (bind, on, disabled) => `<button class="toggle ${on ? "on" : ""}" data-action="flip" data-bind="${bind}" ${disabled ? "disabled" : ""} aria-pressed="${on}"></button>`;
  const slider = (bind, value, min, max, step, label, unit, disabled) => {
    const pct = ((value - min) / (max - min)) * 100;
    return `<div class="stack"><div class="row"><label>${label}</label><span class="val" data-val="${bind}">${Number(value).toFixed(step < 0.1 ? 2 : step < 1 ? 1 : 0)}${unit}</span></div>
      <input type="range" min="${min}" max="${max}" step="${step}" value="${value}" data-bind="${bind}" data-unit="${unit}" data-step="${step}" style="--p:${pct}%" ${disabled ? "disabled" : ""}></div>`;
  };
  const stat = (k, v, cls = "", unit = "") => `<div class="stat ${cls}"><div class="k">${k}</div><div class="v"><span data-roll="${esc(v)}">${esc(v)}</span>${unit ? `<small>${esc(unit)}</small>` : ""}</div></div>`;
  const shortPath = (p) => { const parts = String(p).split(/[\\/]/).filter(Boolean); return parts.length > 3 ? "…/" + parts.slice(-3).join("/") : p; };
  const doneCard = (title, path, next, isFolder) => `<div class="done"><span class="ico">${I.check}</span><div class="grow"><b>${esc(title)}</b>${path ? `<span class="path" title="${esc(path)}">${esc(shortPath(path))}</span>` : ""}${next ? `<div class="hint" style="margin-top:4px">${esc(next)}</div>` : ""}</div>
      ${path ? `<button class="btn" data-action="reveal" data-path="${esc(path)}"><span class="ico">${I.reveal}</span>${isFolder ? "Open folder" : "Show file"}</button>` : ""}</div>`;
  const empty = (tool, line) => `<div class="card"><div class="empty"><div><div class="art">${ART[tool]}</div><b>${esc(line)}</b></div></div></div>`;

  function sourceCard(tool, kind = "timeline") {
    const st = state.status || {};
    if (live()) {
      const label = kind === "pool" ? "Media pool" : "Timeline";
      const value = kind === "pool" ? st.project || "Current project" : st.timeline || "Open a timeline in Resolve";
      return `<div class="source live"><span class="tile">${kind === "pool" ? I.pool : I.timeline}</span><div class="what"><div class="k">${label}</div><div class="v">${esc(value)}</div></div></div>`;
    }
    const file = state[tool].file;
    return `<div class="source" data-action="pick-timeline" data-tool="${tool}"><span class="tile">${I.file}</span><div class="what"><div class="k">${file ? "Timeline file" : "Choose timeline"}</div>
        <div class="v ${file ? "" : "dim"}">${file ? esc(base(file)) : ".fcpxml or .otio"}</div></div></div>
      ${file ? "" : `<div class="steps"><div class="step"><span class="n">01</span><b>Export</b>File › Export › Timeline › FCPXML</div>
        <div class="step"><span class="n">02</span><b>Choose it</b>Benchtop reads it here</div><div class="step"><span class="n">03</span><b>Import</b>File › Import › Timeline</div></div>`}`;
  }

  function connectionBanner() {
    const st = state.status;
    if (!st || st.mode !== "free") return "";
    if (st.hint === "external-scripting") {
      return `<div class="banner info"><span class="ico">${I.info}</span><div class="grow"><b>Resolve is open, but Benchtop can't reach it.</b>
        <div class="hint">Studio: Preferences › System › General › External scripting using › Local. Free works with timeline files below.</div></div>
        <button class="btn" data-action="refresh"><span class="ico">${I.refresh}</span>Retry</button></div>`;
    }
    return "";
  }

  // ------------------------------------------------------------------ tools
  const TOOLS = {
    silence: {
      title: "Silence Cutter",
      view() {
        const S = state.silence, p = S.p, st = state.status || {};
        const presets = (state.meta && state.meta.tools.silence.presets) || {};
        const eng = st.fillerEngine || {};
        const engReady = eng.available && eng.modelReady;
        const left = `
          ${sourceCard("silence")}
          <div class="card" style="margin-top:10px"><h3>Pace</h3>
            ${seg("silence.preset", p.preset, [["tight", "Tight"], ["natural", "Natural"], ["gentle", "Gentle"], ["custom", "Custom"]])}
            <div class="field" style="margin-top:8px;border-top:0"><label>Auto threshold</label>${toggle("silence.auto", p.auto)}</div>
            ${slider("silence.threshold", p.threshold, -60, -20, 1, "Threshold", " dB", p.auto)}
            ${slider("silence.minSilence", p.minSilence, 0.2, 2, 0.05, "Shortest pause", "s")}
            ${slider("silence.padding", p.padding, 0, 0.4, 0.01, "Breathing room", "s")}
            ${slider("silence.minKeep", p.minKeep, 0.1, 1, 0.05, "Shortest keep", "s")}
          </div>
          <div class="card"><h3>Fillers</h3>
            <div class="field"><label>Cut um and uh</label>${toggle("silence.fillers", p.fillers && engReady, !engReady)}</div>
            ${engReady ? (p.fillers ? `<div class="stack"><input class="input mono" data-bind="silence.fillerWords" value="${esc(p.fillerWords)}"></div>` : "")
              : eng.available ? `<div class="stack"><button class="btn" data-action="install-fillers"><span class="ico">${I.download}</span>Get filler engine · ${eng.sizeMB || 145} MB</button></div>`
              : `<div class="stack hint">Not in this build. From source: pip install "benchtop-resolve[fillers]"</div>`}
          </div>
          ${live() ? `<div class="card"><h3>Result</h3>${seg("silence.output", p.output, [["timeline", "New timeline"], ["markers", "Markers only"]])}</div>` : ""}
          <div class="actions pin">
            <button class="btn" data-action="run" data-tool="silence" data-run="analyze"><span class="ico">${I.scan}</span>Analyze</button>
            <button class="btn primary" data-action="run" data-tool="silence" data-run="apply"><span class="ico">${I.cut}</span>${p.output === "markers" && live() ? "Mark cuts" : "Cut"}</button>
          </div>`;
        const r = S.result;
        let right;
        if (!r) right = empty("silence", "Analyze to see every cut before you commit");
        else {
          const done = S.action === "apply" && r.wrote
            ? doneCard(r.kind === "timeline" ? `Created ${r.wrote}` : r.kind === "markers" ? `Added ${r.wrote}` : "Timeline ready to import", r.kind === "file" ? r.wrote : "", r.next || "", false) : "";
          right = `${done}
            <div class="stats">
              ${r.removed >= 60 ? stat("Removed", fmtTime(r.removed), "accent") : stat("Removed", Number(r.removed).toFixed(1), "accent", "s")}
              ${stat("Shorter", r.percent, "", "%")}
              ${stat("Cuts", r.cutCount)}
              ${r.fillersUsed ? stat("Fillers", r.fillerCount) : stat("Threshold", r.threshold != null ? r.threshold : "auto", "", r.threshold != null ? "dB" : "")}
            </div>
            <div class="card" style="margin-top:10px"><h3>${esc(r.timeline || "Timeline")} · ${fmtTime(r.original)} → ${fmtTime(r.kept)}</h3>
              <div class="wave"><canvas id="wave"></canvas></div>
              <div class="legend"><span><i style="background:var(--accent)"></i>Kept</span><span><i style="background:var(--cut)"></i>Silence</span>${r.fillersUsed ? `<span><i style="background:var(--filler)"></i>Filler</span>` : ""}</div>
            </div>`;
        }
        return `<div class="layout"><div>${left}</div><div>${right}</div></div>`;
      },
      params() {
        const p = state.silence.p;
        const out = {
          preset: p.preset, threshold: p.auto ? "auto" : p.threshold, minSilence: p.minSilence, padding: p.padding, minKeep: p.minKeep,
          fillers: p.fillers, fillerWords: String(p.fillerWords).split(",").map((w) => w.trim()).filter(Boolean), output: p.output,
        };
        if (!live()) out.timelineFile = state.silence.file;
        return out;
      },
      after() { drawWave(); },
    },

    vfx: {
      title: "Shot Puller",
      view() {
        const S = state.vfx, p = S.p, r = S.result;
        const colors = (r && r.markerColors) || {};
        const palette = [["Red", "#ff4d5e"], ["Blue", "#3d8bff"], ["Green", "#34c759"], ["Yellow", "#ffd23f"], ["Purple", "#a970ff"], ["Cyan", "#29d3ff"], ["Pink", "#ff6fb5"], ["Orange", "#ff9a3c"]];
        const clipPalette = [["Orange", "#ff9a3c"], ["Apricot", "#ffb27a"], ["Yellow", "#ffd23f"], ["Lime", "#b6e34a"], ["Olive", "#8a9a3a"], ["Green", "#34c759"], ["Teal", "#2fb5a8"], ["Navy", "#2b4b8a"], ["Blue", "#3d8bff"], ["Purple", "#a970ff"], ["Violet", "#8c6cff"], ["Pink", "#ff6fb5"], ["Tan", "#c9a27a"], ["Beige", "#d9c7a7"], ["Brown", "#8b5a3c"], ["Chocolate", "#6b3e26"]];
        const codes = [0, 1, 2].map((i) => `${p.prefix}${String(Number(p.startNumber) + i * Number(p.step)).padStart(Number(p.digits), "0")}`);
        let pickBy = "";
        if (p.source === "markers") {
          pickBy = `<div class="chips" style="margin-top:12px">${[["any", "#8a93a3"], ...palette].map(([c, hex]) =>
            `<button class="chip ${p.markerColor === c ? "on" : ""}" data-action="set" data-bind="vfx.markerColor" data-value="${c}"><span class="sw" style="background:${hex}"></span>${c === "any" ? "Any" : c}${colors[c] ? `<span class="n">${colors[c]}</span>` : ""}</button>`).join("")}</div>`;
        } else if (p.source === "clipColor") {
          pickBy = `<div class="chips" style="margin-top:12px">${clipPalette.map(([c, hex]) =>
            `<button class="chip ${p.clipColor === c ? "on" : ""}" data-action="set" data-bind="vfx.clipColor" data-value="${c}"><span class="sw" style="background:${hex}"></span>${c}</button>`).join("")}</div>`;
        } else {
          pickBy = `<div style="margin-top:12px">${seg("vfx.track", p.track, [[1, "V1"], [2, "V2"], [3, "V3"], [4, "V4"], [5, "V5"]])}</div>`;
        }
        const left = `
          ${sourceCard("vfx")}
          <div class="card" style="margin-top:10px"><h3>Shots from</h3>
            ${seg("vfx.source", p.source, [["markers", "Markers"], ["clipColor", "Clip color"], ["track", "Track"]])}${pickBy}
          </div>
          <div class="card"><h3>Handles</h3>${seg("vfx.handles", p.handles, [[0, "0"], [4, "4"], [8, "8"], [12, "12"], [16, "16"], [24, "24"]])}</div>
          <div class="card"><h3>Shot codes</h3>
            <div class="inline"><label class="labeled"><span>Prefix</span><input class="input mono small" style="width:90px" data-bind="vfx.prefix" value="${esc(p.prefix)}"></label>
              <label class="labeled"><span>Start</span><input class="input mono small" data-bind="vfx.startNumber" data-type="int" value="${esc(p.startNumber)}"></label>
              <label class="labeled"><span>Step</span><input class="input mono small" data-bind="vfx.step" data-type="int" value="${esc(p.step)}"></label>
              <label class="labeled"><span>Digits</span><input class="input mono small" data-bind="vfx.digits" data-type="int" value="${esc(p.digits)}"></label></div>
            <div class="chips" style="margin-top:10px" id="codePreview">${codes.map((c) => `<span class="chip mono" style="cursor:default">${esc(c)}</span>`).join("")}<span class="chip" style="cursor:default">…</span></div>
          </div>
          <div class="card"><h3>Plates</h3>${seg("vfx.plates", p.plates, [["none", "None"], ["prores4444", "ProRes 4444"], ["exr", "EXR"]])}</div>
          <div class="card"><h3>Save to</h3>${folderRow("vfx.outputDir", p.outputDir, "Desktop")}</div>
          <div class="actions pin">
            <button class="btn" data-action="run" data-tool="vfx" data-run="analyze"><span class="ico">${I.scan}</span>Find shots</button>
            <button class="btn primary" data-action="run" data-tool="vfx" data-run="apply"><span class="ico">${I.vfx}</span>Make pull</button>
          </div>`;
        let right;
        if (!r) right = empty("vfx", "Find shots to preview the pull");
        else {
          const cut = r.shots.reduce((a, s) => a + s.frames, 0), withH = r.shots.reduce((a, s) => a + s.frames_h, 0);
          const done = S.action === "apply" && r.wrote ? doneCard(`Pull ready · ${r.count} shots`, r.wrote, r.skipped && r.skipped.length ? `Render in Resolve: ${r.skipped.join(", ")}` : "", true) : "";
          const thumbs = r.shots.some((s) => s.thumb);
          const body = !r.shots.length ? `<div class="empty" style="min-height:160px"><div><b>No shots match</b><span class="hint">Try another color, or Any</span></div></div>`
            : thumbs ? `<div class="shots">${r.shots.map((s) => `<div class="shot"><div class="img" style="background-image:url('${s.thumb ? fileUrl(s.thumb) : ""}')"><span>${esc(s.shot)}</span></div>
                <div class="meta"><div class="t">${esc(s.note || s.clip)}</div><div class="mono dim">${esc(s.src_tc_in)} · ${s.frames}f</div></div></div>`).join("")}</div>`
            : `<div class="scroll"><table class="table"><thead><tr><th>Shot</th><th>Clip</th><th>Source in</th><th>Source out</th><th>Record</th><th>Frames</th><th>Note</th></tr></thead><tbody>
                ${r.shots.map((s) => `<tr><td class="code">${esc(s.shot)}</td><td>${esc(s.clip)}</td><td class="mono">${esc(s.src_tc_in)}</td><td class="mono">${esc(s.src_tc_out)}</td>
                  <td class="mono dim">${esc(s.rec_tc_in)}</td><td class="mono">${s.frames}<span class="dim"> +${s.frames_h - s.frames}</span></td><td class="dim">${esc(s.note)}</td></tr>`).join("")}</tbody></table></div>`;
          right = `${done}<div class="stats">${stat("Shots", r.count, "accent")}${stat("Cut frames", cut)}${stat("With handles", withH)}${stat("Plates", r.plates || 0)}</div>
            <div class="card ${thumbs ? "" : "flush"}" style="margin-top:10px">${body}</div>`;
        }
        return `<div class="layout"><div>${left}</div><div>${right}</div></div>`;
      },
      params() {
        const p = state.vfx.p;
        const out = Object.assign({}, p);
        if (!live()) out.timelineFile = state.vfx.file;
        return out;
      },
    },

    deliver: {
      title: "Deliverables",
      view() {
        const S = state.deliver, p = S.p, r = S.result;
        const presets = (state.meta && state.meta.tools.deliver.presets) || [];
        const groups = [...new Set(presets.map((x) => x.group))];
        const shape = (x) => {
          if (x.kind === "wav" || x.kind === "mp3") return I.audio;
          if (x.kind === "still") return I.image;
          const k = 44 / Math.max(x.w, x.h);
          return `<i style="width:${Math.round(x.w * k)}px;height:${Math.round(x.h * k)}px"></i>`;
        };
        const tiles = groups.map((g) => `<div class="group-label">${esc(g)}</div><div class="formats">${presets.filter((x) => x.group === g).map((x) =>
          `<button class="fmt ${p.presets.includes(x.id) ? "on" : ""}" data-action="fmt" data-id="${x.id}"><div class="shape">${shape(x)}</div>
            <div><div class="l">${esc(x.label)}</div><div class="s">${x.w ? `${x.w}×${x.h}` : x.kind === "still" ? "JPG" : x.kind.toUpperCase()}</div></div></button>`).join("")}</div>`).join("");
        const masterRow = live()
          ? `${seg("deliver.masterMode", p.masterMode, [["render", "Render timeline"], ["file", "Use a file"]])}
             ${p.masterMode === "file" ? `<div style="margin-top:12px">${fileRow("deliver.masterFile", p.masterFile, "Choose master", ["mov", "mp4", "mxf", "m4v"])}</div>` : `<div class="hint" style="margin-top:10px">ProRes 422 HQ from ${esc((state.status || {}).timeline || "the current timeline")}</div>`}`
          : fileRow("deliver.masterFile", p.masterFile, "Choose master", ["mov", "mp4", "mxf", "m4v"]);
        const sample = { title: (p.title || "Title").replace(/[^\w\-]+/g, "_"), deliverable: "Vertical", size: "1080x1920", version: p.version, date: new Date().toISOString().slice(0, 10) };
        let preview;
        try { preview = p.pattern.replace(/\{(\w+)\}/g, (m, k) => (k in sample ? sample[k] : m)) + ".mp4"; } catch (e) { preview = ""; }
        const left = `
          <div class="card"><h3>Master</h3>${masterRow}</div>
          <div class="card"><h3>Social reframe</h3>${seg("deliver.reframe", p.reframe, [["blur", "Blur fill"], ["crop", "Crop"], ["fit", "Fit"]])}</div>
          <div class="card"><h3>Naming</h3>
            <div class="inline"><input class="input" data-bind="deliver.title" placeholder="Title (from file name)" value="${esc(p.title)}">
              <input class="input mono small" data-bind="deliver.version" data-type="int" value="${esc(p.version)}" title="Version"></div>
            <div class="stack" style="border:0;padding-bottom:0"><input class="input mono" data-bind="deliver.pattern" value="${esc(p.pattern)}">
              <div class="preview-name" id="namePreview">${esc(preview)}</div></div>
          </div>
          <div class="card"><div class="field" style="padding:0"><label>Social loudness −14 LUFS</label>${toggle("deliver.loudness", p.loudness)}</div></div>
          <div class="card"><h3>Save to</h3>${folderRow("deliver.outputDir", p.outputDir, "Next to the master")}</div>
          <div class="actions pin">
            <button class="btn" data-action="run" data-tool="deliver" data-run="analyze"><span class="ico">${I.scan}</span>Check</button>
            <button class="btn primary" data-action="run" data-tool="deliver" data-run="apply"><span class="ico">${I.deliver}</span>Make ${p.presets.length}</button>
          </div>`;
        let res = "";
        if (r && S.action === "apply" && r.made) {
          res = `${doneCard(`${r.made.length} deliverables made`, r.wrote, "", true)}
            <div class="card"><h3>Files</h3><div class="made">${r.made.map((m) => `<div class="r"><span class="ico" style="color:var(--ok)">${I.check}</span><div class="grow"><div>${esc(m.label)}</div><span class="path">${esc(m.name)}</span></div><span class="mono dim">${fmtBytes(m.size)}</span></div>`).join("")}</div></div>`;
        } else if (r && r.plan) {
          res = `<div class="card"><h3>${r.master ? esc(base(r.master)) + " · " + esc(r.masterSize || "") + " · " + fmtTime(r.duration) : "Plan"}</h3><div class="made">
            ${r.plan.map((m) => `<div class="r"><span class="ico" style="color:${m.skip ? "var(--warn)" : "var(--accent-hi)"}">${m.skip ? I.alert : I.check}</span><div class="grow"><div>${esc(m.label)}</div><span class="path">${esc(m.skip || m.name)}</span></div></div>`).join("")}</div></div>`;
        }
        const right = `${res ? `<div style="margin-bottom:10px">${res}</div>` : ""}<div class="card"><h3>Formats</h3>${tiles}</div>`;
        return `<div class="layout"><div>${left}</div><div>${right}</div></div>`;
      },
      params() {
        const p = state.deliver.p;
        const out = { presets: p.presets, reframe: p.reframe, title: p.title, version: p.version, pattern: p.pattern, loudness: p.loudness, outputDir: p.outputDir };
        if (live() && p.masterMode === "render") out.renderMaster = true;
        else out.masterFile = p.masterFile;
        return out;
      },
    },

    doctor: {
      title: "Media Doctor",
      view() {
        const S = state.doctor, p = S.p, r = S.result;
        const folders = p.searchFolders || ((state.meta && state.meta.tools.doctor.searchFolders) || []);
        const left = `
          ${sourceCard("doctor", "pool")}
          <div class="card" style="margin-top:10px"><h3>Search in</h3>
            <div class="folders">${folders.map((f, i) => `<div class="folder"><span class="ico dim">${I.folder}</span><span class="p path" title="${esc(f)}">${esc(f)}</span><button class="x" data-action="rm-folder" data-i="${i}">${I.close.replace("<svg", '<svg width="14" height="14"')}</button></div>`).join("") || `<div class="hint">Your drives and Movies folder</div>`}</div>
            <button class="ghost small" style="margin-top:8px" data-action="add-folder"><span class="ico">${I.plus}</span>Add folder</button>
            <div class="field" style="margin-top:8px"><label>Match other formats</label>${toggle("doctor.allowOtherFormats", p.allowOtherFormats)}</div>
          </div>
          <div class="actions pin">
            <button class="btn" data-action="run" data-tool="doctor" data-run="scan"><span class="ico">${I.scan}</span>Scan</button>
            <button class="btn primary" data-action="run" data-tool="doctor" data-run="apply" ${r && r.rows && r.rows.some((x) => x.status !== "missing") ? "" : "disabled"}><span class="ico">${I.link}</span>Relink</button>
          </div>`;
        let right;
        if (!r) right = empty("doctor", "Scan to find offline media");
        else if (S.action === "apply") {
          right = r.kind === "file" ? doneCard(`Relinked ${r.relinked} files`, r.wrote, r.next, false)
            : doneCard(r.relinked ? `Relinked ${r.relinked} clip${r.relinked === 1 ? "" : "s"} in the media pool` : (r.message || "Nothing to relink"), "", r.failed && r.failed.length ? `Couldn't relink ${r.failed.length}` : "", false);
        } else if (!r.offline) {
          right = `<div class="done"><span class="ico">${I.check}</span><div class="grow"><b>All ${r.total} files are online</b><span class="hint">${esc(r.scope)}</span></div></div>`;
        } else {
          const drives = (r.drives || []).map((d) => `<div class="banner"><span class="ico">${I.drive}</span><div class="grow"><b>${esc(d)}</b> isn't connected. Plug it in and scan again.</div></div>`).join("");
          const rows = r.rows.map((row, i) => {
            const on = row.status !== "missing" && !S.skip[row.path];
            const chosen = S.picks[row.path] || row.found;
            const target = row.status === "ambiguous"
              ? `<select class="input mono" data-action="pick-cand" data-path="${esc(row.path)}">${row.candidates.map((c) => `<option ${c === chosen ? "selected" : ""} value="${esc(c)}">${esc(c)}</option>`).join("")}</select>`
              : row.found ? `<span class="path new" title="${esc(row.found)}">${esc(row.found)}</span>` : `<span class="dim">Not found</span>`;
            return `<tr><td>${row.status === "missing" ? "" : `<span class="check ${on ? "on" : ""}" data-action="skip" data-path="${esc(row.path)}"></span>`}</td>
              <td><div>${esc(row.name)}</div><span class="path" title="${esc(row.path)}">${esc(row.path)}</span></td>
              <td><span class="status ${row.status}">${row.status === "ambiguous" ? "pick one" : row.status}</span></td><td>${target}</td></tr>`;
          }).join("");
          const exportBtn = r.counts.missing ? `<div style="margin-top:8px"><button class="ghost small" data-action="export-missing">Export missing CSV</button></div>` : "";
          right = `${drives}<div class="stats">${stat("Offline", r.offline, "accent")}${stat("Found", r.counts.found)}${stat("Pick one", r.counts.ambiguous)}${stat("Missing", r.counts.missing)}</div>${exportBtn}
            <div class="card flush" style="margin-top:10px"><div class="scroll"><table class="table fixed"><colgroup><col style="width:46px"><col><col style="width:118px"><col style="width:40%"></colgroup><thead><tr><th></th><th>File</th><th>Status</th><th>New location</th></tr></thead><tbody>${rows}</tbody></table></div></div>
            ${r.partial ? `<div class="hint" style="margin-top:8px">Search stopped early on a big drive. Add the exact folder for a full search.</div>` : ""}`;
        }
        return `<div class="layout"><div>${left}</div><div>${right}</div></div>`;
      },
      params(action) {
        const S = state.doctor, p = S.p;
        const out = { allowOtherFormats: p.allowOtherFormats };
        if (p.searchFolders) out.searchFolders = p.searchFolders;
        if (!live()) out.timelineFile = S.file;
        if (action === "apply" && S.result && S.result.rows) {
          const mapping = {};
          for (const row of S.result.rows) {
            if (row.status === "missing" || S.skip[row.path]) continue;
            mapping[row.path] = S.picks[row.path] || row.found;
          }
          out.mapping = mapping;
        }
        return out;
      },
    },

    color: {
      title: "Auto Color",
      view() {
        const S = state.color, p = S.p, r = S.result, a = S.applied;
        const cams = (state.meta && state.meta.tools.color && state.meta.tools.color.cameras) || [];
        const left = `
          ${sourceCard("color")}
          <div class="card" style="margin-top:10px"><h3>Working space</h3>${seg("color.working", p.working, [["davinci", "DWG / Intermediate"], ["acescct", "ACEScct"]])}</div>
          <div class="card"><h3>Correction</h3>
            ${slider("color.strength", p.strength, 0.5, 1, 0.05, "Strength", "")}
            <div class="field"><label>Match shots in a scene</label>${toggle("color.match", p.match)}</div>
            ${live() ? `<div class="field"><label>Build on the Color page</label>${toggle("color.watch", p.watch !== false)}</div>` : ""}
          </div>
          ${live() ? "" : `<div class="card"><h3>Save to</h3>${folderRow("color.outputDir", p.outputDir, "Next to the timeline file")}</div>`}
          <div class="actions pin">
            <button class="btn" data-action="run" data-tool="color" data-run="analyze"><span class="ico">${I.scan}</span>Analyze</button>
            <button class="btn primary" data-action="run" data-tool="color" data-run="apply" ${r && r.graded ? "" : "disabled"}><span class="ico">${I.color}</span>${live() ? "Grade" : "Export LUTs"}</button>
          </div>`;
        if (!r) return `<div class="layout"><div>${left}</div><div>${empty("color", "Analyze to see each shot's base grade before it touches Resolve")}</div></div>`;
        const graded = r.shots.filter((sh) => sh.tree);
        const sel = graded[Math.min(S.pick || 0, Math.max(0, graded.length - 1))];
        const tree = sel && sel.tree;
        let strip = "";
        if (tree) {
          const tabs = graded.length > 1 ? `<div class="treetabs">${graded.map((sh, i) => `<button class="tt ${sh === sel ? "on" : ""}" data-action="tree-pick" data-i="${i}">${String(r.shots.indexOf(sh) + 1).padStart(2, "0")}</button>`).join("")}</div>` : "";
          const groups = [];
          tree.nodes.forEach((n) => {
            const last = groups[groups.length - 1];
            if (n.group && last && last.group === n.group) last.nodes.push(n);
            else groups.push({ group: n.group, nodes: [n] });
          });
          const nodeEl = (n) => `<div class="node ${n.on ? "on" : ""}" style="--nc:${NODE_COLORS[n.color] || "transparent"}" title="${esc(n.role)}"><span class="n">${String(n.n).padStart(2, "0")}</span><span class="lb">${esc(n.label)}</span><span class="v">${esc(n.say || "")}</span></div>`;
          strip = `<div class="tree">${groups.map((g) => g.group ? `<div class="split ${g.group}"><span class="gl">${g.group === "parallel" ? "Parallel" : "Layer"}</span>${g.nodes.map(nodeEl).join("")}</div>` : nodeEl(g.nodes[0])).join("")}</div>
            ${tree.installed ? "" : `<div class="hint" style="margin-top:8px">The ${esc(tree.chosen)} tree isn't installed in Resolve yet, so Studio puts one LUT on node 01 for now.</div>`}`;
          strip = `<div class="treehead"><span>${esc(tree.name)} tree${tree.chosen !== tree.name ? ` <span class="dim">(${esc(tree.chosen)} chosen)</span>` : ""}</span>${tabs}</div>` + strip;
        }
        let done = "";
        if (a && S.action === "apply") {
          done = a.version
            ? doneCard(`Graded ${a.applied} shot${a.applied === 1 ? "" : "s"} on version “${a.version}”`, a.wrote, a.labeled ? `${a.labeled} on labeled nodes` : "Switch versions in the Color page to compare with your original", true)
            : doneCard(`LUTs and report for ${a.applied} shots`, a.wrote, "Open “How to apply.txt” in that folder", true);
          done += (a.warnings || []).map((w) => `<div class="banner info"><span class="ico">${I.info}</span><div class="grow">${esc(w)}</div></div>`).join("");
        }
        const chip = (st) => `<span class="qc ${st}">${st === "ok" ? "Pass" : st === "warn" ? "Check" : "Fix"}</span>`;
        const sign = (x, d = 2) => (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(Number(x)).toFixed(d);
        const short = (l) => String(l || "").split(" / ")[0];
        const cards = r.shots.map((sh, i) => {
          const g = sh.grade, q = sh.qc, pv = sh.previews || {};
          const tag = `<span class="key">Shot ${String(i + 1).padStart(2, "0")}${sh.scene ? ` · Scene ${sh.scene}` : ""}</span>`;
          const flags = q ? q.checks.filter((c) => c.level !== "ok").map((c) => `<div class="flag ${c.level}"><span class="dot"></span>${esc(c.check)}<span class="dim">${esc(c.note)}</span></div>`).join("") : "";
          const pick = `<select class="input small cam" data-action="cam" data-key="${esc(sh.key)}" title="${esc(sh.cameraLabel || "")}"><option value="">${sh.camera ? esc(short(sh.cameraLabel)) : "Pick camera"}</option>
              ${cams.map((c) => `<option value="${esc(c.id)}" ${S.cams[sh.key] === c.id ? "selected" : ""}>${esc(c.label)}</option>`).join("")}</select>`;
          const img = pv.after ? `<div class="ba" style="--x:50%"><img class="after" src="${fileUrl(pv.after)}" alt="Graded"><img class="before" src="${fileUrl(pv.log || pv.before)}" alt="Log"><i class="wipe"></i><span class="side l">Log</span><span class="side r">Graded</span>${tag}${chip(q.status)}</div>`
            : `<div class="ba empty-ba">${tag}<div class="hint">${esc(sh.error || "Not graded")}</div></div>`;
          const wb = g ? g.wb : [0, 0, 0];
          const nums = g ? `<div class="gnums">
              <div><label>Exposure</label><b>${sign(g.exposure)}</b></div>
              <div><label>Balance</label><b class="rgb"><span style="--c:#ff6b6b">${sign(wb[0])}</span><span style="--c:#5be38a">${sign(wb[1])}</span><span style="--c:#5fb4ff">${sign(wb[2])}</span></b></div>
              <div><label>Contrast</label><b>${Number(g.contrast).toFixed(2)}</b></div></div>` : "";
          return `<div class="shot cshot">${img}<div class="meta"><div class="row1"><div class="t" title="${esc(sh.name)}">${esc(sh.name)}</div>${pick}</div>${nums}${flags}</div></div>`;
        }).join("");
        const right = `${done}<div class="stats">${stat("Graded", r.graded, "accent")}${stat("Scenes", r.scenes)}${stat("Pass", r.status.ok)}${stat("Check", r.status.warn + r.status.fail)}</div>
          <div class="card" style="margin-top:10px"><h3>Nodes · ${esc(r.working)}</h3>${strip}</div>
          <div class="shots cgrid" style="margin-top:10px">${cards}</div>`;
        return `<div class="layout"><div>${left}</div><div>${right}</div></div>`;
      },
      params() {
        const S = state.color, p = S.p;
        const out = { working: p.working, strength: p.strength, match: p.match, watch: p.watch !== false, cameras: S.cams, outputDir: p.outputDir };
        if (!live()) out.timelineFile = S.file;
        return out;
      },
    },
  };

  function fileRow(bind, value, label, types) {
    return `<div class="source" style="padding:10px 12px" data-action="pick-file" data-bind="${bind}" data-types="${(types || []).join(",")}">
      <span class="tile" style="width:32px;height:32px">${I.file}</span><div class="what"><div class="v ${value ? "" : "dim"}">${value ? esc(base(value)) : esc(label)}</div></div></div>`;
  }
  function folderRow(bind, value, placeholder) {
    return `<div class="source" style="padding:10px 12px" data-action="pick-folder" data-bind="${bind}">
      <span class="tile" style="width:32px;height:32px">${I.folder}</span><div class="what"><div class="v ${value ? "" : "dim"}">${value ? esc(value) : esc(placeholder)}</div></div>
      ${value ? `<button class="x" data-action="clear" data-bind="${bind}" style="margin-left:auto">${I.close.replace("<svg", '<svg width="14" height="14"')}</button>` : ""}</div>`;
  }

  // ------------------------------------------------------------------ render
  function renderNav() {
    const order = ["silence", "vfx", "deliver", "doctor", "color"];
    $("#nav").innerHTML = order.map((k, i) => `<button class="tool-btn ${state.tool === k ? "on" : ""}" data-action="tool" data-tool="${k}" title="${TOOLS[k].title} · ${i + 1}" aria-current="${state.tool === k ? "page" : "false"}">
      <span class="tile">${I[k]}</span><span class="label">${TOOLS[k].title}</span></button>`).join("");
  }
  function renderTop() {
    const st = state.status;
    const ls = $("#linkState");
    if (!st) { $("#linkText").textContent = "Connecting"; return; }
    ls.className = "link-state " + (st.mode === "free" ? "file" : "live");
    $("#linkText").textContent = st.mode === "studio" ? "Live · Studio" : st.mode === "demo" ? "Demo project" : "File mode";
    const chip = `<span class="mode-chip ${st.mode}">${st.mode === "studio" ? "Studio" : st.mode === "demo" ? "Demo" : "Free"}</span>`;
    const cr = $("#crumbs");
    if (!cr) return;
    cr.innerHTML = live()
      ? `${chip}<b>${esc(st.project || "No project")}</b><span class="sep">/</span><b>${esc(st.timeline || "No timeline")}</b>${st.fps ? `<span class="mono faint">${esc(st.fps)} fps</span>` : ""}`
      : `${chip}<span>${st.resolveRunning ? "Resolve is open" : st.resolveInstalled ? "Resolve isn't open" : "Working with timeline files"}</span>`;
  }
  function render() {
    renderNav();
    const t = TOOLS[state.tool];
    $("#view").innerHTML = `<div class="view-in">${connectionBanner()}<div class="view-head"><h1 class="tool-title"><span class="tile">${I[state.tool]}</span>${t.title}</h1><div class="crumbs" id="crumbs"></div></div>${t.view()}</div>`;
    renderTop();
    roll();
    if (t.after) t.after();
  }
  function roll() {
    document.querySelectorAll("[data-roll]").forEach((el) => {
      const raw = el.getAttribute("data-roll");
      const m = raw.match(/^(-?[\d.]+)(.*)$/);
      if (!m || raw.includes(":")) return;
      const target = parseFloat(m[1]), suffix = m[2], dec = (m[1].split(".")[1] || "").length;
      const t0 = performance.now(), dur = 650;
      const tick = (now) => {
        const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
        el.textContent = (target * e).toFixed(dec) + suffix;
        if (k < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    });
  }

  function drawWave() {
    const r = state.silence.result, c = $("#wave");
    if (!r || !c) return;
    const dpr = window.devicePixelRatio || 1, w = c.clientWidth, h = c.clientHeight;
    c.width = w * dpr; c.height = h * dpr;
    const g = c.getContext("2d");
    g.scale(dpr, dpr);
    const env = r.envelope || [], total = r.timelineSeconds || r.original || 1, mid = h / 2;
    const xOf = (s) => (s / total) * w;
    const cuts = r.cuts || [];
    // cut regions
    for (const cut of cuts) {
      const x0 = xOf(cut.start), x1 = xOf(cut.end);
      g.fillStyle = cut.kind === "filler" ? "rgba(255,181,71,.13)" : "rgba(255,92,122,.11)";
      g.fillRect(x0, 0, Math.max(1, x1 - x0), h);
      g.fillStyle = cut.kind === "filler" ? "rgba(255,181,71,.55)" : "rgba(255,92,122,.5)";
      g.fillRect(x0, 0, 1, h); g.fillRect(Math.max(x0, x1 - 1), 0, 1, h);
    }
    // smoothed, mirrored envelope
    const n = env.length;
    if (!n) return;
    const sm = env.map((_, i) => {
      let a = 0, k = 0;
      for (let j = Math.max(0, i - 1); j <= Math.min(n - 1, i + 1); j++) { a += env[j]; k++; }
      return Math.min(1, Math.pow(a / k, 0.55));
    });
    const pts = sm.map((v, i) => [(i / (n - 1)) * w, v * h * 0.44]);
    const shape = () => {
      g.beginPath();
      g.moveTo(0, mid);
      for (const [x, v] of pts) g.lineTo(x, mid - v);
      for (let i = pts.length - 1; i >= 0; i--) g.lineTo(pts[i][0], mid + pts[i][1]);
      g.closePath();
    };
    const grad = g.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, "#5fd2ff"); grad.addColorStop(0.5, "#00aeef"); grad.addColorStop(1, "#5fd2ff");
    g.save(); shape(); g.clip();
    g.fillStyle = grad; g.fillRect(0, 0, w, h);
    for (const cut of cuts) {
      g.fillStyle = cut.kind === "filler" ? "#ffb547" : "#ff5c7a";
      g.fillRect(xOf(cut.start), 0, Math.max(1, xOf(cut.end) - xOf(cut.start)), h);
    }
    g.restore();
    g.fillStyle = "rgba(255,255,255,.08)";
    g.fillRect(0, mid, w, 1);
  }

  // ------------------------------------------------------------------ jobs
  async function runTool(tool, action) {
    if (state.job) return;
    let params;
    try { params = TOOLS[tool].params(action); } catch (e) { return toast(e.message); }
    if (!live() && tool !== "deliver" && !params.timelineFile) return toast("Choose the timeline file you exported from Resolve first.");
    if (tool === "deliver" && !params.masterFile && !params.renderMaster && !(state.status && state.status.mode === "demo")) return toast("Choose your master file first.");
    try {
      const job = await api(`tools/${tool}/${action}`, params);
      state.job = { id: job.id, tool, action };
      showJob(TOOLS[tool].title, job);
      pollJob();
    } catch (e) { toast(e.message); }
  }
  async function pollJob() {
    if (!state.job) return;
    let j;
    try { j = await api(`jobs/${state.job.id}`); } catch (e) { state.job = null; hideJob(); return toast(e.message); }
    showJob(TOOLS[state.job.tool] ? TOOLS[state.job.tool].title : "Working", j);
    if (j.state === "running") return setTimeout(pollJob, 350);
    const { tool, action } = state.job;
    state.job = null;
    setTimeout(hideJob, j.state === "done" ? 450 : 0);
    if (j.state === "done") {
      if (TOOLS[tool]) {
        if (tool === "color" && action === "apply") state.color.applied = j.result;
        else { state[tool].result = j.result; if (tool === "color") state.color.applied = null; }
        state[tool].action = action;
        if (tool === "doctor" && action === "scan") { state.doctor.picks = {}; state.doctor.skip = {}; }
        if (state.tool === tool) render();
      } else {
        refreshStatus(true);
        toast("Filler engine ready", true);
      }
    } else if (j.state === "error") toast(j.error || "Something went wrong");
  }
  function showJob(title, j) {
    const el = $("#job");
    el.hidden = false;
    $("#jobTitle").textContent = title;
    $("#jobMsg").textContent = j.message || "";
    $("#jobBar").style.width = Math.round((j.progress || 0) * 100) + "%";
  }
  function hideJob() { $("#job").hidden = true; $("#jobBar").style.width = "0%"; }

  let toastTimer;
  function toast(msg, ok) {
    const el = $("#toast");
    el.textContent = msg;
    el.className = "toast" + (ok ? " ok" : "");
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => (el.hidden = true), ok ? 2600 : 6000);
  }

  // ------------------------------------------------------------------ settings
  async function openSettings() {
    const st = state.status || {};
    let menu = { installed: false };
    try { menu = await api("menu"); } catch (e) { /* ignore */ }
    const eng = st.fillerEngine || {};
    $("#drawer").innerHTML = `<h2>Settings<button class="x" data-action="close-settings">${I.close.replace("<svg", '<svg width="18" height="18"')}</button></h2>
      <div class="card"><h3>Resolve</h3>
        <div class="field"><label>Benchtop in Workspace › Scripts</label>${toggle("menu", menu.installed)}</div>
        <div class="kv"><span>Mode</span><span>${esc(st.mode || "")}</span></div>
        ${st.product ? `<div class="kv"><span>Connected</span><span>${esc(st.product)}</span></div>` : ""}
      </div>
      <div class="card"><h3>Engines</h3>
        <div class="kv"><span>ffmpeg</span><span style="color:${st.ffmpeg ? "var(--ok)" : "var(--cut)"}">${st.ffmpeg ? "Ready" : "Missing"}</span></div>
        <div class="kv"><span>Filler engine</span><span style="color:${eng.modelReady ? "var(--ok)" : "var(--dim)"}">${eng.modelReady ? "Ready" : eng.available ? "Not downloaded" : "Not in this build"}</span></div>
        ${eng.available && !eng.modelReady ? `<button class="btn" style="width:100%;margin-top:8px" data-action="install-fillers"><span class="ico">${I.download}</span>Get filler engine · ${eng.sizeMB || 145} MB</button>` : ""}
      </div>
      <div class="card"><h3>About</h3>
        <div class="kv"><span>Version</span><span class="mono">${esc(st.version || "")}</span></div>
        <div class="kv"><span>License</span><span>MIT</span></div>
        <div class="actions" style="margin-top:10px"><button class="btn" data-action="open" data-url="${REPO}"><span class="ico">${I.link}</span>GitHub</button>
          <button class="btn" data-action="open" data-url="${REPO}/issues/new/choose"><span class="ico">${I.alert}</span>Report a bug</button></div>
      </div>`;
    $("#scrim").hidden = false;
    requestAnimationFrame(() => $("#drawer").classList.add("open"));
  }
  function closeSettings() { $("#drawer").classList.remove("open"); setTimeout(() => ($("#scrim").hidden = true), 250); }

  // ------------------------------------------------------------------ events
  const getBind = (bind) => { const [tool, key] = bind.split("."); return state[tool].p[key]; };
  const setBind = (bind, value) => {
    const [tool, key] = bind.split(".");
    const p = state[tool].p;
    if (typeof p[key] === "number" && value !== "") value = Number(value);
    p[key] = value;
    if (tool === "silence" && key === "preset" && value !== "custom") {
      const pre = state.meta && state.meta.tools.silence.presets[value];
      if (pre) Object.assign(p, pre);
    } else if (tool === "silence" && ["minSilence", "padding", "minKeep"].includes(key)) p.preset = "custom";
    persist();
  };

  document.addEventListener("click", async (ev) => {
    const el = ev.target.closest("[data-action]");
    if (!el || el.disabled) return;
    const a = el.dataset.action;
    if (a === "tool") { state.tool = el.dataset.tool; persist(); render(); }
    else if (a === "set") { setBind(el.dataset.bind, el.dataset.value); render(); }
    else if (a === "flip") {
      if (el.dataset.bind === "menu") {
        const on = !el.classList.contains("on");
        try { await api("menu", { install: on }); el.classList.toggle("on", on); } catch (e) { toast(e.message); }
        return;
      }
      setBind(el.dataset.bind, !getBind(el.dataset.bind)); render();
    }
    else if (a === "run") runTool(el.dataset.tool, el.dataset.run);
    else if (a === "tree-pick") { state.color.pick = Number(el.dataset.i) || 0; render(); }
    else if (a === "cancel-job") { if (state.job) api(`jobs/${state.job.id}/cancel`, {}).catch(() => {}); }
    else if (a === "refresh") { await refreshStatus(true, true); }
    else if (a === "settings") openSettings();
    else if (a === "close-settings") closeSettings();
    else if (a === "reveal") api("reveal", { path: el.dataset.path }).catch((e) => toast(e.message));
    else if (a === "open") api("open", { url: el.dataset.url }).catch(() => window.open(el.dataset.url, "_blank"));
    else if (a === "install-fillers") {
      closeSettings();
      try { const job = await api("engines/fillers/install", {}); state.job = { id: job.id, tool: "fillers", action: "install" }; showJob("Filler engine", job); pollJob(); } catch (e) { toast(e.message); }
    }
    else if (a === "pick-timeline") {
      const tool = el.dataset.tool;
      const { path } = await api("pick", { kind: "file", title: "Choose the timeline you exported from Resolve", types: ["fcpxml", "otio", "xml"] }).catch((e) => (toast(e.message), {}));
      if (path) { for (const k of ["silence", "vfx", "doctor", "color"]) state[k].file = path; state[tool].result = null; render(); }
    }
    else if (a === "pick-file") {
      const types = (el.dataset.types || "").split(",").filter(Boolean);
      const { path } = await api("pick", { kind: "file", title: "Choose a file", types }).catch((e) => (toast(e.message), {}));
      if (path) { setBind(el.dataset.bind, path); render(); }
    }
    else if (a === "pick-folder") {
      if (ev.target.closest(".x")) return;
      const { path } = await api("pick", { kind: "folder", title: "Choose a folder" }).catch((e) => (toast(e.message), {}));
      if (path) { setBind(el.dataset.bind, path); render(); }
    }
    else if (a === "clear") { ev.stopPropagation(); setBind(el.dataset.bind, ""); render(); }
    else if (a === "fmt") {
      const p = state.deliver.p, id = el.dataset.id;
      p.presets = p.presets.includes(id) ? p.presets.filter((x) => x !== id) : [...p.presets, id];
      persist(); render();
    }
    else if (a === "add-folder") {
      const { path } = await api("pick", { kind: "folder", title: "Search this folder for missing media" }).catch((e) => (toast(e.message), {}));
      if (path) {
        const p = state.doctor.p;
        const cur = p.searchFolders || ((state.meta && state.meta.tools.doctor.searchFolders) || []);
        if (!cur.includes(path)) p.searchFolders = [path, ...cur];
        persist(); render();
      }
    }
    else if (a === "rm-folder") {
      const p = state.doctor.p;
      const cur = [...(p.searchFolders || ((state.meta && state.meta.tools.doctor.searchFolders) || []))];
      cur.splice(Number(el.dataset.i), 1);
      p.searchFolders = cur; persist(); render();
    }
    else if (a === "skip") { const S = state.doctor; S.skip[el.dataset.path] = !S.skip[el.dataset.path]; render(); }
    else if (a === "export-missing") {
      const r = state.doctor.result;
      if (!r || !r.rows) return;
      const cell = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
      const lines = [["name", "path", "drive"], ...r.rows.filter((x) => x.status === "missing").map((x) => [x.name, x.path, x.drive || ""])];
      const csv = lines.map((row) => row.map(cell).join(",")).join("\n") + "\n";
      const url = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
      // download missing rows as CSV
      const link = document.createElement("a");
      link.href = url; link.download = "missing-media.csv"; link.click();
      URL.revokeObjectURL(url);
    }
  });

  document.addEventListener("change", (ev) => {
    const el = ev.target.closest('[data-action="pick-cand"]');
    if (el) state.doctor.picks[el.dataset.path] = el.value;
    const cam = ev.target.closest('[data-action="cam"]');
    if (cam) {
      if (cam.value) state.color.cams[cam.dataset.key] = cam.value; else delete state.color.cams[cam.dataset.key];
      toast("Analyze again to use that camera", true);
    }
  });

  document.addEventListener("input", (ev) => {
    const el = ev.target;
    const bind = el.dataset && el.dataset.bind;
    if (!bind || el.dataset.action) return;
    let v = el.value;
    if (el.type === "range") {
      v = Number(v);
      const step = Number(el.dataset.step);
      const lab = document.querySelector(`[data-val="${bind}"]`);
      if (lab) lab.textContent = v.toFixed(step < 0.1 ? 2 : step < 1 ? 1 : 0) + el.dataset.unit;
      el.style.setProperty("--p", ((v - el.min) / (el.max - el.min)) * 100 + "%");
      const before = state.silence.p.preset;
      setBind(bind, v);
      if (bind.startsWith("silence.") && before !== state.silence.p.preset) {
        document.querySelectorAll('[data-bind="silence.preset"]').forEach((b) => b.classList.toggle("on", b.dataset.value === "custom"));
      }
      return;
    }
    if (el.dataset.type === "int") v = v === "" ? "" : parseInt(v, 10) || 0;
    setBind(bind, v);
    if (bind.startsWith("vfx.")) {
      const p = state.vfx.p, prev = $("#codePreview");
      if (prev) prev.innerHTML = [0, 1, 2].map((i) => `<span class="chip mono" style="cursor:default">${esc(p.prefix)}${String(Number(p.startNumber) + i * Number(p.step)).padStart(Number(p.digits) || 1, "0")}</span>`).join("") + `<span class="chip" style="cursor:default">…</span>`;
    }
    if (bind.startsWith("deliver.")) {
      const p = state.deliver.p, prevEl = $("#namePreview");
      const sample = { title: (p.title || "Title").replace(/[^\w\-]+/g, "_"), deliverable: "Vertical", size: "1080x1920", version: p.version, date: new Date().toISOString().slice(0, 10) };
      if (prevEl) prevEl.textContent = p.pattern.replace(/\{(\w+)\}/g, (m, k) => (k in sample ? sample[k] : m)) + ".mp4";
    }
  });

  document.addEventListener("keydown", (ev) => {
    if (ev.target.matches("input, select, textarea")) return;
    const n = Number(ev.key);
    if (n >= 1 && n <= 5) { state.tool = ["silence", "vfx", "deliver", "doctor", "color"][n - 1]; persist(); render(); }
    if (ev.key === "Escape") closeSettings();
  });
  $("#scrim").addEventListener("click", closeSettings);
  window.addEventListener("resize", () => { if (state.tool === "silence") drawWave(); });

  // ------------------------------------------------------------------ status loop
  let lastKey = "";
  async function refreshStatus(force, announce) {
    try {
      const st = await api(force ? "connect" : "status", force ? {} : undefined);
      const key = [st.mode, st.project, st.timeline, st.hint, (st.fillerEngine || {}).modelReady].join("|");
      state.status = st;
      if (key !== lastKey || force) { lastKey = key; render(); } else renderTop();
      if (announce) toast(st.mode === "studio" ? `Connected to ${st.product}` : st.mode === "demo" ? "Demo project" : "Working with timeline files", true);
    } catch (e) { /* server restarting */ }
  }

  $("#mark").innerHTML = I.mark;
  $("#wordmark").innerHTML = I.wordmark;
  document.addEventListener("pointermove", (e) => {
    const ba = e.target.closest && e.target.closest(".cshot .ba");
    if (!ba) return;
    const b = ba.getBoundingClientRect();
    ba.style.setProperty("--x", Math.max(0, Math.min(100, ((e.clientX - b.left) / b.width) * 100)).toFixed(1) + "%");
  });
  $("#gearIco").innerHTML = I.gear;
  $("#refreshIco").innerHTML = I.refresh;
  renderNav();
  (async () => {
    try { state.meta = await api("meta"); } catch (e) { state.meta = { tools: { silence: { presets: {} }, deliver: { presets: [] }, doctor: { searchFolders: [] } } }; }
    await refreshStatus(false);
    render();
  })();
  setInterval(() => refreshStatus(false), 4000);
  setInterval(() => api("ping", {}).catch(() => {}), 10000);
})();
