"use strict";
/* GolpoGraph Voice Studio: front end.
   Structure: helpers > state > connection > voices > stories & scenes > desk > generation (+ live audio) > dock > library > dialogs > boot. */
(() => {
  const $ = (id) => document.getElementById(id);
  const K = {
    url: "golpograph_endpoint_url", key: "golpograph_api_key", theme: "golpograph_theme",
    draft: "golpograph_draft", project: "golpograph_active_project", delivery: "golpograph_delivery",
  };

  // Carry over settings saved by earlier builds.
  for (const [oldKey, newKey] of [["maya2_endpoint_url", K.url], ["maya2_api_key", K.key], ["maya2_theme", K.theme]]) {
    const legacy = localStorage.getItem(oldKey);
    if (legacy !== null && localStorage.getItem(newKey) === null) localStorage.setItem(newKey, legacy);
    localStorage.removeItem(oldKey);
  }

  /* ------------------------------------------------------------------ helpers */
  const ICON = {
    play: '<svg viewBox="0 0 24 24"><path d="M8 5.5v13l10.5-6.5z"/></svg>',
    stop: '<svg viewBox="0 0 24 24"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>',
    up: '<svg viewBox="0 0 24 24"><path d="m6 15 6-6 6 6"/></svg>',
    down: '<svg viewBox="0 0 24 24"><path d="m6 9 6 6 6-6"/></svg>',
    copy: '<svg viewBox="0 0 24 24"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h8"/></svg>',
    trash: '<svg viewBox="0 0 24 24"><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/></svg>',
    x: '<svg viewBox="0 0 24 24"><path d="M18 6 6 18M6 6l12 12"/></svg>',
  };

  function h(tag, props, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v == null || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k === "html") el.innerHTML = v; // only ever called with the constant ICON strings
      else if (k === "dataset") Object.assign(el.dataset, v);
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else if (k in el && !k.includes("-")) { try { el[k] = v; } catch { el.setAttribute(k, v); } }
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) {
      if (kid == null || kid === false) continue;
      el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
    }
    return el;
  }

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const clamp = (n, lo, hi) => Math.max(lo, Math.min(hi, n));
  const fmtTime = (s) => {
    s = Math.max(0, Math.floor(Number.isFinite(s) ? s : 0));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  };
  const enc = encodeURIComponent;

  async function api(path, { method = "GET", body, signal } = {}) {
    const res = await fetch(path, {
      method, signal,
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = null;
    try { data = await res.json(); } catch { /* not JSON */ }
    if (!res.ok || (data && data.ok === false)) throw new Error((data && data.error) || `Request failed (HTTP ${res.status})`);
    return data;
  }

  function toast(message, kind = "info", ms = 4200) {
    const el = h("div", { class: "toast", dataset: { kind }, text: message });
    $("toasts").append(el);
    setTimeout(() => el.remove(), ms);
  }

  function showAlert(el, message, kind = "err") {
    el.textContent = message;
    el.className = `alert ${kind}`;
  }
  const hideAlert = (el) => { el.className = "alert hidden"; el.textContent = ""; };

  /* ------------------------------------------------------------------ state */
  const PRESETS = {
    balanced: { temp: 0.9, topp: 1.0, rep: 0.8 },
    calm: { temp: 0.7, topp: 0.9, rep: 0.85 },
    expressive: { temp: 1.05, topp: 0.95, rep: 0.75 },
    clone: { temp: 0.65, topp: 0.88, rep: 0.9 },
  };
  const DEFAULT_VOICES = [
    ["Anirban", "male"], ["Ahana", "female"], ["Malini", "female"], ["Vaidehi", "female"], ["Charvi", "female"],
    ["Jahnavi", "female"], ["Nakul", "male"], ["Vasant", "male"], ["Siddhant", "male"], ["Satvik", "male"],
    ["Abhay", "male"], ["Nivedita", "female"], ["Ishwari", "female"], ["Ritvik", "male"], ["Vrinda", "female"],
    ["Sreekar", "male"], ["Kayal", "female"], ["Shaunak", "male"], ["Akshat", "male"], ["Tanushree", "female"],
  ].map(([id, gender]) => ({ id, gender, mode: "" }));

  const S = {
    url: localStorage.getItem(K.url) || "",
    key: localStorage.getItem(K.key) || "",
    connMode: "idle", voiceCount: 0,
    info: { mp3: false, demo_url: null },
    voices: DEFAULT_VOICES,
    project: null, sceneId: null, projects: [],
    takes: [], current: null, pendingTake: null,
    busy: false, cancel: false, jobId: null, workingSceneId: null,
    streamer: null, rate: 1, muted: false,
    delivery: { preset: "balanced", temp: 0.9, topp: 1, rep: 0.8, pause: 250, maxChars: 1200, seed: "", normalize: true, dict: true, autoMood: true, sadMood: false },
  };

  try { Object.assign(S.delivery, JSON.parse(localStorage.getItem(K.delivery) || "{}")); } catch { /* ignore */ }
  const saveDelivery = () => { try { localStorage.setItem(K.delivery, JSON.stringify(S.delivery)); } catch { /* storage full */ } };

  const scene = () => S.project?.scenes.find((s) => s.id === S.sceneId) || null;
  const effVoice = (sc) => sc?.voice || S.project?.voice || "Anirban";
  function sceneHash(sc) {
    const str = `${sc.text.trim()}|${effVoice(sc)}|${S.project?.lang || ""}`;
    let x = 5381;
    for (const ch of str) x = ((x << 5) + x + ch.codePointAt(0)) >>> 0;
    return x.toString(36);
  }
  const MAX_PART_S = 165; // the GolpoGraph video pipeline: never over 2:45 per part
  const takeByName = (name) => S.takes.find((t) => t.filename === name) || null;
  function sceneState(sc) {
    if (S.workingSceneId === sc.id) return "working";
    if (!sc.take || !takeByName(sc.take)) return "empty";
    return sc.take_text === sceneHash(sc) ? "ready" : "stale";
  }
  const STATE_LABEL = { empty: "No audio yet", ready: "Audio ready", stale: "Changed since last audio", working: "Generating…" };

  /* ------------------------------------------------------------------ theme + panes + menus */
  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    $("icon-sun").toggleAttribute("hidden", theme === "light");
    $("icon-moon").toggleAttribute("hidden", theme === "dark");
  }
  applyTheme(document.documentElement.getAttribute("data-theme") || "light");
  $("theme-btn").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    localStorage.setItem(K.theme, next);
    applyTheme(next);
  });

  function setPane(pane) {
    document.body.dataset.pane = pane;
    for (const b of document.querySelectorAll(".bottom-nav button")) b.toggleAttribute("aria-current", b.dataset.pane === pane);
  }
  for (const b of document.querySelectorAll(".bottom-nav button")) b.addEventListener("click", () => setPane(b.dataset.pane));

  function setRailTab(tab) {
    for (const name of ["scenes", "library"]) {
      $(`tab-${name}`).hidden = name !== tab;
      $(`tab-btn-${name}`).setAttribute("aria-selected", String(name === tab));
    }
  }
  $("tab-btn-scenes").addEventListener("click", () => setRailTab("scenes"));
  $("tab-btn-library").addEventListener("click", () => setRailTab("library"));

  // Dialogs: close buttons and click on the backdrop.
  for (const dlg of document.querySelectorAll("dialog")) {
    for (const b of dlg.querySelectorAll("[data-close]")) b.addEventListener("click", () => dlg.close());
    dlg.addEventListener("click", (e) => {
      if (e.target !== dlg) return;
      const r = dlg.getBoundingClientRect();
      if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) dlg.close();
    });
  }

  /* Themed replacement for the browser's confirm()/prompt(): resolves true/false, or the typed text / null when `input` is set. */
  const askDlg = $("ask-dialog");
  function ask({ title, body = "", ok = "OK", cancel = "Cancel", danger = false, input = null }) {
    return new Promise((resolve) => {
      const field = $("ask-input");
      $("ask-title").textContent = title;
      $("ask-body").textContent = body;
      $("ask-body").hidden = !body;
      $("ask-ok").textContent = ok;
      $("ask-ok").classList.toggle("danger", danger);
      $("ask-ok").classList.toggle("primary", !danger);
      $("ask-cancel").textContent = cancel;
      field.hidden = !input;
      if (input) { field.value = input.value || ""; field.placeholder = input.placeholder || ""; }
      let result = input ? null : false;
      const onSubmit = (e) => { e.preventDefault(); result = input ? field.value : true; askDlg.close(); };
      const onCancel = () => askDlg.close();
      const onClose = () => {
        $("ask-form").removeEventListener("submit", onSubmit);
        $("ask-cancel").removeEventListener("click", onCancel);
        resolve(result);
      };
      $("ask-form").addEventListener("submit", onSubmit);
      $("ask-cancel").addEventListener("click", onCancel);
      askDlg.addEventListener("close", onClose, { once: true });
      askDlg.showModal();
      if (input) { field.focus(); field.select(); } else if (danger) $("ask-cancel").focus(); else $("ask-ok").focus();
    });
  }

  const storyMenu = $("story-menu");
  function closeMenu() { storyMenu.hidden = true; $("story-btn").setAttribute("aria-expanded", "false"); }
  $("story-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    if (!storyMenu.hidden) return closeMenu();
    renderStoryMenu();
    storyMenu.hidden = false;
    $("story-btn").setAttribute("aria-expanded", "true");
  });
  document.addEventListener("click", (e) => { if (!storyMenu.contains(e.target)) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });

  const moreMenu = $("more-menu");
  function closeMore() { moreMenu.hidden = true; $("more-btn").setAttribute("aria-expanded", "false"); }
  $("more-btn").addEventListener("click", (e) => {
    e.stopPropagation();
    if (!moreMenu.hidden) return closeMore();
    moreMenu.hidden = false;
    $("more-btn").setAttribute("aria-expanded", "true");
  });
  moreMenu.addEventListener("click", (e) => { if (e.target.closest("button")) closeMore(); });
  document.addEventListener("click", (e) => { if (!$("more-wrap").contains(e.target)) closeMore(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMore(); });

  /* ------------------------------------------------------------------ connection */
  const connPill = $("conn-pill");
  function setConn(state, mode, count = 0) {
    S.connMode = mode;
    connPill.dataset.state = state;
    if (mode === "connected") S.voiceCount = count;
    $("conn-text").textContent = {
      busy: "Connecting…", connected: `Connected · ${S.voiceCount} voices`, stale: "Connection lost", error: "Not connected", idle: "Not connected",
    }[mode] || "Not connected";
    syncSetupCard();
  }
  function syncSetupCard() {
    const needs = !S.url || S.connMode === "error";
    $("setup-card").hidden = !needs;
  }

  async function connect(url, key, silent) {
    if (!url) return false;
    setConn("busy", "busy");
    try {
      const data = await api("/api/connect", { method: "POST", body: { url, api_key: key } });
      S.url = data.base_url || url;
      S.key = key;
      localStorage.setItem(K.url, S.url);
      localStorage.setItem(K.key, S.key);
      setVoices(data.voices);
      setConn("ok", "connected", data.voices?.length || S.voices.length);
      if (!silent) {
        showAlert($("settings-alert"), `Connected. ${S.voices.length} voices are ready.`, "ok");
        setTimeout(() => $("settings-dialog").close(), 700);
      }
      return true;
    } catch (err) {
      setConn("err", "error");
      if (!silent) showAlert($("settings-alert"), err.message);
      return false;
    }
  }

  function openSettings() {
    $("endpoint-url").value = S.url;
    $("api-key-input").value = S.key;
    hideAlert($("settings-alert"));
    if (!$("settings-dialog").open) $("settings-dialog").showModal();
  }
  $("setup-connect-btn").addEventListener("click", openSettings);
  connPill.addEventListener("click", openSettings);
  $("key-vis-btn").addEventListener("click", (e) => {
    const input = $("api-key-input");
    input.type = input.type === "password" ? "text" : "password";
    e.currentTarget.textContent = input.type === "password" ? "Show" : "Hide";
  });
  $("connect-btn").addEventListener("click", async () => {
    $("connect-btn").disabled = true;
    await connect($("endpoint-url").value.trim(), $("api-key-input").value.trim(), false);
    $("connect-btn").disabled = false;
  });
  function useDemo() {
    $("endpoint-url").value = S.info.demo_url;
    $("api-key-input").value = "";
    if (!$("settings-dialog").open) $("settings-dialog").showModal();
    $("connect-btn").click();
  }
  $("demo-btn").addEventListener("click", useDemo);
  $("setup-demo-btn").addEventListener("click", useDemo);

  // Tunnels and notebook sessions expire; notice quietly and say so.
  setInterval(async () => {
    if (!S.url || S.busy || S.connMode === "busy" || document.hidden) return;
    try {
      const data = await api("/api/ping", { method: "POST", body: { url: S.url, api_key: S.key } }).catch(() => ({ ok: false }));
      if (data.ok && S.connMode === "stale") setConn("ok", "connected", S.voiceCount);
      else if (!data.ok && S.connMode === "connected") setConn("warn", "stale");
    } catch { /* studio itself unreachable */ }
  }, 45000);

  /* ------------------------------------------------------------------ voices */
  const previewAudio = new Audio();
  const previewCache = new Map();
  let previewing = { voice: null, state: "idle" };

  function genderKey(v) {
    const g = (v.gender || "").toLowerCase();
    if (g === "female" || g === "f") return "female";
    if (g === "male" || g === "m") return "male";
    return "cloned";
  }

  function setVoices(list) {
    if (!Array.isArray(list)) return;
    const cleaned = list.filter((v) => v && v.id && v.id !== "plain").map((v) => ({ id: v.id, gender: v.meta?.gender || "", mode: v.mode || "" }));
    if (!cleaned.length) return;
    S.voices = cleaned;
    renderVoices();
  }

  /* Recently used voices: the last few the story voice was set to or a render used, newest first. */
  const RECENT_KEY = "golpograph_recent_voices";
  const RECENT_MAX = 4;
  function storedRecent() {
    let list = [];
    try { const raw = JSON.parse(localStorage.getItem(RECENT_KEY) || "[]"); if (Array.isArray(raw)) list = raw.filter((x) => typeof x === "string"); } catch { /* start fresh */ }
    if (list.length) return list;
    // nothing remembered yet: fall back to the story voice and the voices of the newest takes
    const seen = [S.project?.voice, ...S.takes.map((t) => t.voice)].filter(Boolean);
    return [...new Set(seen)].slice(0, RECENT_MAX);
  }
  function noteRecent(id) {
    if (!id) return;
    localStorage.setItem(RECENT_KEY, JSON.stringify([id, ...storedRecent().filter((x) => x !== id)].slice(0, RECENT_MAX)));
  }

  function renderVoices() {
    const grid = $("voice-grid");
    const current = S.project?.voice || "Anirban";
    const recent = storedRecent().map((id) => S.voices.find((v) => v.id === id)).filter(Boolean);
    const recentIds = new Set(recent.map((v) => v.id));
    $("voice-recent").hidden = recent.length === 0;
    $("voice-recent-grid").replaceChildren(...recent.map((v) => voiceCard(v, current)));
    grid.replaceChildren(...S.voices.filter((v) => !recentIds.has(v.id)).map((v) => voiceCard(v, current)));
    // scene voice override
    const sel = $("scene-voice");
    const sc = scene();
    sel.replaceChildren(h("option", { value: "", text: `Story voice (${current})` }), ...S.voices.map((v) => h("option", { value: v.id, text: v.id })));
    sel.value = sc?.voice || "";
  }

  function voiceCard(v, current) {
      const g = genderKey(v);
      const busy = previewing.voice === v.id && previewing.state !== "idle";
      return h("div", {
        class: "voice", role: "radio", tabIndex: 0, "aria-checked": String(v.id === current), dataset: { voice: v.id },
        onclick: () => chooseVoice(v.id),
        onkeydown: (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); chooseVoice(v.id); } },
      },
        h("span", { class: "avatar", dataset: { g }, text: v.id[0].toUpperCase() }),
        h("span", { class: "voice-name" }, v.id, h("span", { class: "voice-g", text: g === "cloned" ? "Cloned" : g === "female" ? "Female" : "Male" })),
        h("button", {
          type: "button", class: `voice-play${busy ? " busy" : ""}`, "aria-label": `Preview ${v.id}`, title: `Preview ${v.id}`,
          html: busy && previewing.state === "playing" ? ICON.stop : ICON.play,
          onclick: (e) => { e.stopPropagation(); togglePreview(v.id); },
        }));
  }

  function chooseVoice(id) {
    if (!S.project) return;
    S.project.voice = id;
    noteRecent(id);
    scheduleSave();
    renderVoices();
    renderScenes();
    syncDesk();
  }

  async function togglePreview(voice) {
    const note = $("voice-note");
    note.hidden = true;
    if (previewing.voice === voice && previewing.state !== "idle") { stopPreview(); return; }
    if (!S.url) { note.textContent = "Connect to a voice server first to hear previews."; note.hidden = false; return; }
    stopPreview();
    const lang = (S.project?.lang && S.project.lang !== "auto") ? S.project.lang : "bn";
    const cacheKey = `${S.url}|${voice}|${lang}`;
    previewing = { voice, state: "loading" };
    renderVoices();
    try {
      let src = previewCache.get(cacheKey);
      if (!src) {
        const res = await fetch("/api/preview-voice", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: S.url, api_key: S.key, voice, lang }),
        });
        if (!res.ok) throw new Error((await res.json().catch(() => ({}))).error || `Preview failed (HTTP ${res.status})`);
        src = URL.createObjectURL(await res.blob());
        previewCache.set(cacheKey, src);
      }
      if (previewing.voice !== voice) return;
      previewAudio.src = src;
      previewing = { voice, state: "playing" };
      renderVoices();
      await previewAudio.play();
    } catch (err) {
      previewing = { voice: null, state: "idle" };
      renderVoices();
      note.textContent = err.message;
      note.hidden = false;
    }
  }
  function stopPreview() {
    previewAudio.pause();
    previewing = { voice: null, state: "idle" };
    renderVoices();
  }
  previewAudio.addEventListener("ended", stopPreview);

  $("scene-voice").addEventListener("change", (e) => {
    const sc = scene();
    if (!sc) return;
    sc.voice = e.target.value;
    scheduleSave();
    renderScenes();
    syncDesk();
  });
  $("lang-select").addEventListener("change", (e) => {
    if (!S.project) return;
    S.project.lang = e.target.value;
    scheduleSave();
    renderScenes();
    syncDesk();
  });

  /* ------------------------------------------------------------------ delivery settings */
  function syncDeliveryUI() {
    const d = S.delivery;
    $("temp-range").value = d.temp; $("topp-range").value = d.topp; $("rep-range").value = d.rep;
    $("pause-range").value = d.pause; $("max-chars").value = d.maxChars; $("seed-input").value = d.seed;
    $("normalize-check").checked = d.normalize; $("dict-check").checked = d.dict; $("automood-check").checked = d.autoMood !== false; $("sadmood-check").checked = !!d.sadMood;
    $("temp-val").textContent = Number(d.temp).toFixed(2);
    $("topp-val").textContent = Number(d.topp).toFixed(2);
    $("rep-val").textContent = Number(d.rep).toFixed(2);
    $("pause-val").textContent = `${d.pause} ms`;
    for (const b of $("preset-seg").querySelectorAll("button")) b.setAttribute("aria-checked", String(b.dataset.preset === d.preset));
  }
  for (const b of $("preset-seg").querySelectorAll("button")) {
    b.addEventListener("click", () => {
      Object.assign(S.delivery, PRESETS[b.dataset.preset], { preset: b.dataset.preset });
      saveDelivery(); syncDeliveryUI();
    });
  }
  for (const [id, key, custom] of [["temp-range", "temp", true], ["topp-range", "topp", true], ["rep-range", "rep", true], ["pause-range", "pause", false]]) {
    $(id).addEventListener("input", (e) => {
      S.delivery[key] = Number(e.target.value);
      if (custom) S.delivery.preset = "custom";
      saveDelivery(); syncDeliveryUI();
    });
  }
  $("max-chars").addEventListener("input", (e) => { S.delivery.maxChars = clamp(Number(e.target.value) || 1200, 300, 4000); saveDelivery(); updateStats(); });
  $("seed-input").addEventListener("input", (e) => { S.delivery.seed = e.target.value.trim(); saveDelivery(); });
  $("normalize-check").addEventListener("change", (e) => { S.delivery.normalize = e.target.checked; saveDelivery(); });
  $("dict-check").addEventListener("change", (e) => { S.delivery.dict = e.target.checked; saveDelivery(); });
  $("automood-check").addEventListener("change", (e) => { S.delivery.autoMood = e.target.checked; saveDelivery(); });
  $("sadmood-check").addEventListener("change", (e) => { S.delivery.sadMood = e.target.checked; saveDelivery(); });

  /* ------------------------------------------------------------------ stories (projects) */
  let saveTimer = null;
  let saving = false;
  let dirty = false;

  function scheduleSave() {
    dirty = true;
    clearTimeout(saveTimer);
    saveTimer = setTimeout(saveNow, 700);
  }
  async function saveNow() {
    clearTimeout(saveTimer);
    if (!S.project || !dirty) return;
    if (saving) { saveTimer = setTimeout(saveNow, 300); return; }
    saving = true;
    dirty = false;
    const p = S.project;
    try {
      await api(`/api/projects/${p.id}`, { method: "POST", body: { name: p.name, voice: p.voice, lang: p.lang, folder: p.folder || "", scenes: p.scenes } });
    } catch (err) {
      dirty = true;
      toast(`Could not save your story: ${err.message}`, "err");
    } finally { saving = false; }
  }
  window.addEventListener("pagehide", () => {
    if (dirty && S.project) {
      const p = S.project;
      fetch(`/api/projects/${p.id}`, { method: "POST", keepalive: true, headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: p.name, voice: p.voice, lang: p.lang, folder: p.folder || "", scenes: p.scenes }) });
    }
  });

  function newSceneObj(title, text = "") {
    return { id: Math.random().toString(36).slice(2, 10), title, text, voice: "", lang: "", take: null, take_text: "" };
  }

  async function refreshProjects() {
    S.projects = (await api("/api/projects")).projects;
  }

  async function openProject(id) {
    await saveNow();
    S.project = await api(`/api/projects/${id}`);
    localStorage.setItem(K.project, id);
    S.sceneId = S.project.scenes[0]?.id || null;
    $("story-name").textContent = S.project.name;
    $("lang-select").value = S.project.lang || "bn";
    S.folderLoaded = null;
    renderVoices(); renderScenes(); syncDesk(); syncFolderUI();
  }

  async function createProject(name) {
    const doc = await api("/api/projects", { method: "POST", body: { name, voice: "Anirban", lang: "bn" } });
    await refreshProjects();
    await openProject(doc.id);
  }

  async function bootProjects() {
    await refreshProjects();
    let id = localStorage.getItem(K.project);
    if (!S.projects.some((p) => p.id === id)) id = S.projects[0]?.id;
    if (!id) {
      const doc = await api("/api/projects", { method: "POST", body: { name: "My first story", voice: "Anirban", lang: "bn" } });
      // bring over a script drafted in an earlier version of the studio
      const draft = localStorage.getItem(K.draft);
      if (draft && draft.trim()) {
        doc.scenes[0].text = draft;
        await api(`/api/projects/${doc.id}`, { method: "POST", body: { name: doc.name, voice: doc.voice, lang: doc.lang, scenes: doc.scenes } });
      }
      localStorage.removeItem(K.draft);
      await refreshProjects();
      id = doc.id;
    }
    await openProject(id);
  }

  function renderStoryMenu() {
    const items = S.projects.map((p) => h("button", {
      type: "button", role: "menuitem", "aria-current": String(p.id === S.project?.id),
      onclick: async () => { closeMenu(); if (!S.busy) await openProject(p.id); },
    }, h("span", { text: p.name || "Untitled story" }), h("span", { class: "menu-meta", text: `${p.recorded}/${p.scenes} scenes voiced` })));
    storyMenu.replaceChildren(
      ...items, h("hr"),
      h("button", { type: "button", role: "menuitem", onclick: async () => {
        closeMenu();
        const name = await ask({ title: "New story", body: "Give it a name. You can change it later.", ok: "Create", input: { value: "Untitled story" } });
        if (name !== null) await createProject(name.trim() || "Untitled story");
      } }, "+ New story"),
      h("button", { type: "button", role: "menuitem", onclick: async () => {
        closeMenu();
        const name = await ask({ title: "Rename story", ok: "Rename", input: { value: S.project.name } });
        if (name === null || !name.trim()) return;
        S.project.name = name.trim();
        $("story-name").textContent = S.project.name;
        await saveNow(); dirty = true; await saveNow(); await refreshProjects();
      } }, "Rename this story…"),
      h("button", { type: "button", class: "menu-danger", role: "menuitem", onclick: async () => {
        closeMenu();
        if (!(await ask({ title: `Delete "${S.project.name}"?`, body: "Its audio files stay in the Takes list; only the scene list is removed.", ok: "Delete story", danger: true }))) return;
        await api(`/api/projects/${S.project.id}`, { method: "DELETE" });
        S.project = null; localStorage.removeItem(K.project);
        await bootProjects();
      } }, "Delete this story…"),
    );
  }

  /* ------------------------------------------------------------------ scenes */
  let renderQueued = false;
  function queueRenderScenes() {
    if (renderQueued) return;
    renderQueued = true;
    requestAnimationFrame(() => { renderQueued = false; renderScenes(); });
  }

  function renderScenes() {
    const list = $("scene-list");
    const p = S.project;
    if (!p) { list.replaceChildren(); return; }
    $("scene-count").textContent = String(p.scenes.length);
    list.replaceChildren(...p.scenes.map((sc, i) => {
      const st = sceneState(sc);
      const take = takeByName(sc.take);
      const armed = armedDelete === sc.id;
      return h("li", {
        class: "scene", tabIndex: 0, dataset: { state: st, id: sc.id }, "aria-current": String(sc.id === S.sceneId),
        onclick: () => selectScene(sc.id),
        onkeydown: (e) => { if (e.target === e.currentTarget && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); selectScene(sc.id); } },
      },
        h("span", { class: "scene-badge", text: st === "ready" ? "✓" : String(i + 1), title: STATE_LABEL[st] }),
        h("div", { class: "scene-main" },
          h("div", { class: "scene-name", text: sc.title || `Scene ${i + 1}` }),
          h("div", { class: "scene-snippet", lang: "bn", text: sc.text.trim().slice(0, 90) || "Empty scene" }),
          take ? h("div", { class: `scene-dur${take.duration_s > MAX_PART_S ? " over" : ""}`, title: take.duration_s > MAX_PART_S ? "Your video pipeline wants each part at 2:45 or less" : "", text: `${fmtTime(take.duration_s)}${take.duration_s > MAX_PART_S ? " (over 2:45)" : ""} · ${STATE_LABEL[st]}` }) : (st === "empty" ? null : h("div", { class: "scene-dur", text: STATE_LABEL[st] }))),
        h("div", { class: "scene-tools" },
          h("button", { type: "button", class: "mini", title: "Move up", "aria-label": "Move scene up", disabled: i === 0, html: ICON.up, onclick: (e) => { e.stopPropagation(); moveScene(sc.id, -1); } }),
          h("button", { type: "button", class: "mini", title: "Move down", "aria-label": "Move scene down", disabled: i === p.scenes.length - 1, html: ICON.down, onclick: (e) => { e.stopPropagation(); moveScene(sc.id, 1); } }),
          h("button", { type: "button", class: "mini", title: "Duplicate", "aria-label": "Duplicate scene", html: ICON.copy, onclick: (e) => { e.stopPropagation(); duplicateScene(sc.id); } }),
          armed
            ? h("button", { type: "button", class: "mini danger-armed", text: "Delete?", onclick: (e) => { e.stopPropagation(); deleteScene(sc.id); } })
            : h("button", { type: "button", class: "mini", title: "Delete scene", "aria-label": "Delete scene", html: ICON.trash, onclick: (e) => { e.stopPropagation(); armDelete(sc.id); } })));
    }));
    const needing = p.scenes.filter((s) => s.text.trim() && sceneState(s) !== "ready").length;
    S.needing = needing;
    syncButtons();
  }

  /* Buttons only offer what would actually change something. */
  const SAVED_KEY = (id) => `golpograph_saved_${id}`;
  function savedMap() {
    try { return JSON.parse(localStorage.getItem(SAVED_KEY(S.project.id)) || "{}"); } catch { return {}; }
  }
  function sceneHasAudio(sc) { return !!(sc.take && takeByName(sc.take)); }
  function syncButtons() {
    const p = S.project;
    if (!p) return;
    const needing = S.needing || 0;
    const sc = scene();
    const st = sc ? sceneState(sc) : "empty";

    // Generate scene: stays available (every take sounds a little different), but says so when nothing changed.
    $("gen-label").textContent = st === "ready" ? "Regenerate" : "Generate scene";
    $("gen-btn").disabled = !sc || !sc.text.trim();
    $("gen-btn").title = st === "ready" ? "Audio is up to date. Regenerate for a fresh take of the same text." : "";
    $("gen-btn").classList.toggle("primary", st !== "ready");

    // Generate all: only when some scene has no audio or changed.
    $("gen-all-label").textContent = needing ? `Generate all (${needing})` : "Generate all";
    $("gen-all-btn").disabled = S.busy || needing === 0;
    $("gen-all-btn").title = needing ? "Generate every scene that has no audio yet or has changed" : "Every scene already has up-to-date audio";

    // Load scripts: needs a folder, and nothing to do right after loading it (until the path changes or you come back to this tab).
    const folder = ($("folder-input").value || "").trim();
    const loaded = !!folder && S.folderLoaded === folder;
    $("folder-load-btn").disabled = !folder || loaded;
    $("folder-load-btn").title = !folder ? "Enter the video folder path first" : loaded ? "Already loaded. Change the path, or come back to this tab after editing the files, to load again." : "";

    // Save voices: needs audio that has not been saved to this folder yet.
    const saved = savedMap();
    const withAudio = p.scenes.filter(sceneHasAudio);
    const unsaved = withAudio.filter((x) => saved[x.id] !== `${folder}|${x.take}`);
    $("folder-save-btn").disabled = !folder || withAudio.length === 0 || unsaved.length === 0;
    $("folder-save-btn").title = !folder ? "Enter the video folder path first"
      : withAudio.length === 0 ? "Generate some audio first"
      : unsaved.length === 0 ? "Everything is already saved to this folder" : "";
  }
  window.addEventListener("focus", () => { if (S.folderLoaded) { S.folderLoaded = null; syncButtons(); } });

  let armedDelete = null;
  function armDelete(id) {
    armedDelete = id;
    renderScenes();
    setTimeout(() => { if (armedDelete === id) { armedDelete = null; renderScenes(); } }, 3000);
  }

  function selectScene(id) {
    S.sceneId = id;
    if (typeof setUndo === "function") setUndo(null);
    armedDelete = null;
    renderScenes(); syncDesk(); renderVoices();
    if (innerWidth <= 960 && !S.busy) setPane("write");
  }

  function addScene(afterId) {
    const p = S.project;
    const idx = afterId ? p.scenes.findIndex((s) => s.id === afterId) + 1 : p.scenes.length;
    const sc = newSceneObj(`Scene ${p.scenes.length + 1}`);
    p.scenes.splice(idx, 0, sc);
    scheduleSave();
    selectScene(sc.id);
    $("script-input").focus();
  }
  function duplicateScene(id) {
    const p = S.project;
    const i = p.scenes.findIndex((s) => s.id === id);
    const src = p.scenes[i];
    const copy = newSceneObj(`${src.title || "Scene"} copy`, src.text);
    copy.voice = src.voice;
    p.scenes.splice(i + 1, 0, copy);
    scheduleSave(); selectScene(copy.id);
  }
  function moveScene(id, dir) {
    const p = S.project;
    const i = p.scenes.findIndex((s) => s.id === id);
    const j = i + dir;
    if (j < 0 || j >= p.scenes.length) return;
    [p.scenes[i], p.scenes[j]] = [p.scenes[j], p.scenes[i]];
    scheduleSave(); renderScenes();
  }
  function deleteScene(id) {
    const p = S.project;
    armedDelete = null;
    if (p.scenes.length === 1) {
      Object.assign(p.scenes[0], { text: "", title: "Scene 1", take: null, take_text: "", voice: "" });
    } else {
      const i = p.scenes.findIndex((s) => s.id === id);
      p.scenes.splice(i, 1);
      if (S.sceneId === id) S.sceneId = p.scenes[Math.max(0, i - 1)].id;
    }
    scheduleSave(); renderScenes(); syncDesk();
  }
  $("add-scene-btn").addEventListener("click", () => addScene(S.sceneId));

  /* ------------------------------------------------------------------ writing desk */
  const input = $("script-input");

  function updateStats() {
    const text = input.value.trim();
    const chunks = text ? Math.max(1, Math.ceil(text.length / S.delivery.maxChars)) : 0;
    $("stats").textContent = `${text.length.toLocaleString()} chars · ~${chunks} chunk${chunks === 1 ? "" : "s"}`;
  }

  function syncDesk() {
    const sc = scene();
    const p = S.project;
    if (!sc || !p) return;
    $("scene-no").textContent = String(p.scenes.indexOf(sc) + 1);
    if (document.activeElement !== $("scene-title")) $("scene-title").value = sc.title;
    if (document.activeElement !== input) input.value = sc.text;
    $("scene-voice").value = sc.voice || "";
    const st = sceneState(sc);
    const pill = $("scene-state");
    pill.dataset.state = st;
    pill.textContent = STATE_LABEL[st];
    updateStats();
    syncDeliveryUI();
    syncButtons();
  }

  input.addEventListener("input", () => {
    const sc = scene();
    if (!sc) return;
    sc.text = input.value;
    scheduleSave(); updateStats(); queueRenderScenes();
    const st = sceneState(sc);
    $("scene-state").dataset.state = st;
    $("scene-state").textContent = STATE_LABEL[st];
  });
  $("scene-title").addEventListener("input", (e) => {
    const sc = scene();
    if (!sc) return;
    sc.title = e.target.value;
    scheduleSave(); queueRenderScenes();
  });

  for (const b of $("tag-bar").querySelectorAll("button[data-tag]")) {
    b.addEventListener("click", () => {
      const tag = `${b.dataset.tag} `;
      const start = input.selectionStart ?? input.value.length;
      const end = input.selectionEnd ?? input.value.length;
      const before = input.value.slice(0, start);
      const spacer = before && !/[\s]$/.test(before) ? " " : "";
      input.value = before + spacer + tag + input.value.slice(end);
      const pos = (before + spacer + tag).length;
      input.focus();
      input.setSelectionRange(pos, pos);
      input.dispatchEvent(new Event("input"));
    });
  }

  const SAMPLE = "[excited] হ্যালো বন্ধুরা! গল্পগ্রাফে তোমাদের স্বাগতম।\n\nআজকের গল্পটা ছোট, কিন্তু মনে থাকবে অনেকদিন। একটা ছোট্ট গ্রাম, একটা পুরোনো বটগাছ, আর একটা মেয়ের সাহসের গল্প।\n\n[whispers] এখন চুপ করে শোনো... কারণ গল্পটা শুরু হচ্ছে।";
  $("sample-btn").addEventListener("click", () => {
    input.value = input.value.trim() ? `${input.value.trimEnd()}\n\n${SAMPLE}` : SAMPLE;
    input.dispatchEvent(new Event("input"));
    input.focus();
  });
  $("clear-btn").addEventListener("click", () => { input.value = ""; input.dispatchEvent(new Event("input")); input.focus(); });
  $("copy-btn").addEventListener("click", async () => {
    if (!input.value) return;
    try { await navigator.clipboard.writeText(input.value); toast("Copied to clipboard", "ok", 1500); } catch { toast("Could not copy: select the text and press Ctrl+C.", "err"); }
  });

  $("split-btn").addEventListener("click", () => {
    const sc = scene();
    const parts = input.value.split(/^[ \t]*-{3,}[ \t]*$/m).map((t) => t.trim()).filter(Boolean);
    if (parts.length < 2) { toast("Put a line with only --- between scenes, then press Split again.", "info", 5200); return; }
    const p = S.project;
    const at = p.scenes.indexOf(sc);
    sc.text = parts[0];
    sc.take = null; sc.take_text = "";
    const extra = parts.slice(1).map((t, i) => newSceneObj(`Scene ${at + i + 2}`, t));
    p.scenes.splice(at + 1, 0, ...extra);
    scheduleSave(); renderScenes(); syncDesk();
    toast(`Split into ${parts.length} scenes`, "ok");
  });

  /* ---- auto-mood: offline rule-based tags ([sad], [excited], [whispers], [laughs], [sighs]) ---- */
  let moodUndo = null;
  const MOOD_NAMES = { sad: "sad", excited: "excited", whispers: "whisper", laughs: "laugh", sighs: "sigh" };

  async function suggestMoods(text, force = false) {
    try { return await api("/api/auto-mood", { method: "POST", body: { text, force, include_sad: !!S.delivery.sadMood } }); }
    catch (err) { toast(`Auto-mood is unavailable: ${err.message}`, "err"); return { text, added: 0, counts: {}, skipped: "error" }; }
  }
  const moodSummary = (res) => Object.entries(res.counts).map(([k, v]) => `${v} ${MOOD_NAMES[k] || k}`).join(", ");

  function setUndo(before) {
    moodUndo = before == null ? null : { sceneId: S.sceneId, before };
    $("undo-mood-btn").classList.toggle("hidden", moodUndo == null);
  }

  $("mood-btn").addEventListener("click", async () => {
    const before = input.value;
    if (!before.trim()) { toast("Write or upload a script first.", "info"); return; }
    const res = await suggestMoods(before);
    if (res.skipped === "already_tagged") { toast("This scene already has mood tags, so I left it as you wrote it.", "info", 5200); return; }
    if (!res.added) { if (res.skipped !== "error") toast("No clear emotional moments found. Use the Mood buttons to add tags by hand.", "info", 5200); return; }
    input.value = res.text;
    input.dispatchEvent(new Event("input"));
    setUndo(before);
    toast(`Added ${res.added} mood tag${res.added === 1 ? "" : "s"} (${moodSummary(res)}). Listen, and press Undo moods if you prefer.`, "ok", 6500);
  });
  $("undo-mood-btn").addEventListener("click", () => {
    if (!moodUndo || moodUndo.sceneId !== S.sceneId) return;
    input.value = moodUndo.before;
    input.dispatchEvent(new Event("input"));
    setUndo(null);
  });

  // Pasting a long plain script adds moods too (a short paste is left exactly as typed).
  input.addEventListener("paste", async (e) => {
    const pasted = e.clipboardData?.getData("text") || "";
    if (!S.delivery.autoMood || pasted.length < 200) return;
    e.preventDefault();
    const before = input.value;
    const start = input.selectionStart ?? before.length;
    const end = input.selectionEnd ?? before.length;
    const res = await suggestMoods(pasted);
    const insert = res.text;
    input.value = before.slice(0, start) + insert + before.slice(end);
    const pos = start + insert.length;
    input.setSelectionRange(pos, pos);
    input.dispatchEvent(new Event("input"));
    if (res.added) { setUndo(before); toast(`Pasted, and added ${res.added} mood tag${res.added === 1 ? "" : "s"} (${moodSummary(res)}).`, "ok", 6000); }
  });

  const natural = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
  async function readTextFile(file) {
    if (!/\.(txt|md|srt|vtt|csv|log|text)$/i.test(file.name) && !(file.type || "").startsWith("text/")) { toast(`${file.name}: please choose a text file (.txt, .md, .srt, .vtt, .csv).`, "err"); return null; }
    if (file.size > 5 * 1024 * 1024) { toast(`${file.name} is larger than 5 MB.`, "err"); return null; }
    const text = (await file.text()).replace(/^﻿/, "").replace(/\r\n?/g, "\n").trim();
    if (!text) { toast(`${file.name} is empty.`, "err"); return null; }
    return text;
  }

  async function loadTextFiles(fileList) {
    const files = [...(fileList || [])].sort((a, b) => natural.compare(a.name, b.name));
    if (!files.length) return;
    if (files.length === 1) {
      const text = await readTextFile(files[0]);
      if (text == null) return;
      const before = input.value;
      let out = text, note = "";
      if (S.delivery.autoMood) {
        const res = await suggestMoods(text);
        out = res.text;
        if (res.added) note = `, with ${res.added} mood tag${res.added === 1 ? "" : "s"} (${moodSummary(res)})`;
        else if (res.skipped === "already_tagged") note = " (it already has mood tags)";
      }
      input.value = out;
      input.dispatchEvent(new Event("input"));
      setUndo(note.includes("mood tag") ? before : null);
      toast(`Loaded ${files[0].name} (${text.length.toLocaleString()} characters)${note}.${moodUndo ? " Undo moods is available." : ""}`, "ok", 6500);
      return;
    }
    // Several files: one scene per file (voice.txt, voice2.txt, voice3.txt -> Part 1, 2, 3).
    const p = S.project;
    let added = 0, moods = 0, insertAt = p.scenes.indexOf(scene()) + 1;
    for (const file of files) {
      let text = await readTextFile(file);
      if (text == null) continue;
      if (S.delivery.autoMood) { const res = await suggestMoods(text); text = res.text; moods += res.added || 0; }
      const m = file.name.match(/^(?:voice|scripts?)(\d*)\.txt$/i);
      const title = m ? `Part ${m[1] || 1}` : file.name.replace(/\.[^.]+$/, "");
      const cur = scene();
      if (added === 0 && cur && !cur.text.trim()) {
        Object.assign(cur, { text, title, take: null, take_text: "" });
        insertAt = p.scenes.indexOf(cur) + 1;
      } else {
        const sc = newSceneObj(title, text);
        p.scenes.splice(insertAt++, 0, sc);
        if (added === 0) S.sceneId = sc.id;
      }
      added++;
    }
    if (!added) return;
    scheduleSave(); renderScenes(); syncDesk();
    toast(`Loaded ${added} file${added === 1 ? "" : "s"} as scenes${moods ? `, with ${moods} mood tags` : ""}.`, "ok", 6000);
  }
  $("upload-btn").addEventListener("click", () => $("file-input").click());
  $("file-input").addEventListener("change", async (e) => { const files = [...(e.target.files || [])]; e.target.value = ""; await loadTextFiles(files); });
  {
    const wrap = $("editor-wrap");
    const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
    let depth = 0;
    wrap.addEventListener("dragenter", (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth++; wrap.classList.add("dragover"); });
    wrap.addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
    wrap.addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) wrap.classList.remove("dragover"); });
    wrap.addEventListener("drop", async (e) => { if (!hasFiles(e)) return; e.preventDefault(); depth = 0; wrap.classList.remove("dragover"); await loadTextFiles(e.dataTransfer.files); });
  }

  /* ------------------------------------------------------------------ live audio (Web Audio) */
  function createStreamer({ rate, muted, onDrained }) {
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    let ctx;
    try { ctx = new Ctx({ sampleRate: 24000 }); } catch { ctx = new Ctx(); }
    ctx.resume().catch(() => {});
    const SR = 24000;
    const gain = ctx.createGain();
    gain.gain.value = muted ? 0 : 1;
    gain.connect(ctx.destination);

    const queue = [];
    const nodes = [];
    const abort = new AbortController();
    let queued = 0, received = 0, completed = 0, nextTime = 0;
    let started = false, paused = false, ended = false, stopped = false, drained = false, playRate = rate || 1;

    function checkDrained() {
      if (!drained && ended && !stopped && queued === 0 && nodes.length === 0) { drained = true; onDrained?.(); }
    }

    function takeBatch(minSamples) {
      if (!queue.length) return null;
      if (queue.length === 1 || queue[0].length >= minSamples) { const f = queue.shift(); queued -= f.length; return f; }
      let n = 0, count = 0;
      while (count < queue.length && (n < minSamples || ended)) { n += queue[count].length; count++; if (!ended && n >= minSamples * 2) break; }
      const merged = new Float32Array(n);
      let off = 0;
      for (let i = 0; i < count; i++) { const c = queue.shift(); merged.set(c, off); off += c.length; }
      queued -= n;
      return merged;
    }

    function pump() {
      if (stopped || paused || ctx.state === "closed") return;
      if (!started) {
        if (queued < SR * 0.55 && !(ended && queued > 0)) return;
        started = true;
        nextTime = ctx.currentTime + 0.04;
      }
      while (queued > 0 && nextTime - ctx.currentTime < 2.2) {
        const samples = takeBatch(Math.round(SR * 0.25));
        if (!samples || !samples.length) break;
        const buf = ctx.createBuffer(1, samples.length, SR);
        buf.copyToChannel(samples, 0);
        const node = ctx.createBufferSource();
        node.buffer = buf;
        node.playbackRate.value = playRate;
        node.connect(gain);
        const startAt = Math.max(ctx.currentTime + 0.02, nextTime);
        const entry = { node, samples: samples.length, startAt, rate: playRate };
        nodes.push(entry);
        node.onended = () => {
          const i = nodes.indexOf(entry);
          if (i !== -1) nodes.splice(i, 1);
          completed += entry.samples;
          if (!stopped) { pump(); checkDrained(); }
        };
        node.start(startAt);
        nextTime = startAt + samples.length / SR / playRate;
      }
      checkDrained();
    }
    const timer = setInterval(() => { if (!stopped) pump(); }, 150);

    return {
      /** Append one job's PCM stream to the queue (can be called once per scene). */
      async feed(jobId) {
        let carry = null;
        try {
          const res = await fetch(`/api/jobs/${jobId}/stream`, { signal: abort.signal });
          if (!res.ok || !res.body) return;
          const reader = res.body.getReader();
          for (;;) {
            const { done, value } = await reader.read();
            if (done) break;
            if (!value || !value.length || stopped) continue;
            let bytes = value;
            if (carry !== null) { bytes = new Uint8Array(value.length + 1); bytes[0] = carry; bytes.set(value, 1); carry = null; }
            const usable = bytes.length & ~1;
            if (bytes.length > usable) carry = bytes[usable];
            if (usable <= 0) continue;
            const n = usable >> 1;
            const view = new DataView(bytes.buffer, bytes.byteOffset, usable);
            const floats = new Float32Array(n);
            for (let i = 0; i < n; i++) floats[i] = view.getInt16(i * 2, true) / 32768;
            queue.push(floats);
            queued += n; received += n;
            pump();
          }
        } catch (err) {
          if (err?.name !== "AbortError") console.warn("Live stream ended early:", err);
        }
      },
      end() { ended = true; pump(); checkDrained(); },
      pause() { if (stopped || paused) return; paused = true; ctx.suspend().catch(() => {}); },
      resume() { if (stopped || !paused) return; paused = false; ctx.resume().then(pump).catch(() => {}); },
      toggle() { paused ? this.resume() : this.pause(); },
      isPaused: () => paused,
      isActive: () => !stopped,
      setRate(r) { playRate = r || 1; },
      setMuted(m) { gain.gain.value = m ? 0 : 1; },
      stats() {
        let cur = completed;
        const head = nodes[0];
        if (head) cur += Math.min(head.samples, Math.max(0, (ctx.currentTime - head.startAt) * SR * head.rate));
        return { cur: Math.min(received, cur) / SR, rec: received / SR, paused, ended };
      },
      stop() {
        if (stopped) return;
        stopped = true;
        clearInterval(timer);
        abort.abort();
        for (const e of nodes) { try { e.node.onended = null; e.node.stop(); } catch { /* already stopped */ } }
        nodes.length = 0; queue.length = 0; queued = 0;
        if (ctx.state !== "closed") ctx.close().catch(() => {});
      },
    };
  }

  function stopStreamer() {
    if (S.streamer) { S.streamer.stop(); S.streamer = null; }
    syncDock();
  }

  /* ------------------------------------------------------------------ generation */
  function setProgress(pct, text) {
    $("progress").hidden = pct == null;
    if (pct == null) return;
    $("progress-fill").style.width = `${clamp(pct, 0, 100)}%`;
    $("progress-text").textContent = text;
  }

  function setBusy(busy) {
    S.busy = busy;
    $("gen-btn").hidden = busy;
    $("gen-all-btn").hidden = busy;
    $("stop-btn").hidden = !busy;
    $("scene-title").disabled = busy;
    renderScenes();
    renderVoices();
  }

  function buildPayload(sc) {
    const d = S.delivery;
    return {
      url: S.url, api_key: S.key, text: sc.text.trim(), title: sc.title,
      voice: (noteRecent(effVoice(sc)), effVoice(sc)), lang: S.project.lang || "bn",
      temperature: d.temp, top_p: d.topp, repetition_penalty: d.rep,
      pause_ms: d.pause, max_chars: d.maxChars, normalize: d.normalize, use_dictionary: d.dict,
      seed: d.seed === "" ? null : Number(d.seed),
    };
  }

  async function runJob(sc, onProgress) {
    const start = await api("/api/generate", { method: "POST", body: buildPayload(sc) });
    S.jobId = start.job_id;
    if (S.cancel) await api(`/api/jobs/${S.jobId}/cancel`, { method: "POST" }).catch(() => {});
    const feed = S.streamer && !S.cancel ? S.streamer.feed(S.jobId) : Promise.resolve();
    for (;;) {
      await sleep(S.cancel ? 250 : 600);
      let job;
      try { job = await api(`/api/jobs/${S.jobId}`); }
      catch (err) { throw new Error(`Lost contact with the studio (${err.message}). Is it still running?`); }
      onProgress(job);
      if (job.status === "done") { await Promise.race([feed, sleep(2500)]); return job; }
      if (job.status === "cancelled") { const e = new Error("cancelled"); e.cancelled = true; throw e; }
      if (job.status === "error") throw new Error(job.error || "Generation failed");
    }
  }

  async function generate(list) {
    if (S.busy) return;
    if (!S.url) { toast("Connect to a voice server first.", "info"); openSettings(); return; }
    list = list.filter((sc) => sc.text.trim());
    if (!list.length) { toast("Write something in the scene first.", "info"); input.focus(); return; }

    // The audio context must be created inside the click so the browser lets it play.
    S.cancel = false;
    stopStreamer(); audio.pause(); stopPreview();
    S.runCount = list.length;
    S.streamer = createStreamer({
      rate: S.rate, muted: S.muted,
      onDrained: () => { S.streamer = null; S.runCount = 0; if (S.pendingTake) loadTake(S.pendingTake); else syncDock(); },
    });
    S.pendingTake = null;
    setBusy(true);
    setProgress(0, "Starting…");
    if (innerWidth <= 960) setPane("write");

    let done = 0;
    try {
      for (let i = 0; i < list.length; i++) {
        const sc = list[i];
        S.workingSceneId = sc.id;
        if (list.length > 1) selectScene(sc.id); else syncDesk();
        renderScenes();
        const job = await runJob(sc, (j) => {
          const frac = (j.done_chunks || 0) / Math.max(1, j.total_chunks || 1);
          const label = list.length > 1 ? `Scene ${i + 1} of ${list.length} · ` : "";
          setProgress(((i + frac) / list.length) * 100, S.cancel ? "Stopping…" : `${label}chunk ${Math.min((j.done_chunks || 0) + 1, j.total_chunks || 1)} of ${j.total_chunks || 1}`);
        });
        sc.take = job.filename;
        sc.take_text = sceneHash(sc);
        S.pendingTake = { filename: job.filename, audio_url: job.audio_url, download_url: job.download_url, duration_s: job.duration_s,
          voice: job.voice, title: sc.title, kind: "take", has_subtitles: true, text_preview: sc.text.trim().slice(0, 160) };
        S.workingSceneId = null;
        done++;
        await refreshTakes();
        scheduleSave();
        syncDesk();
      }
      setProgress(100, "Done");
      toast(list.length > 1 ? `${done} scenes are ready. Open Export to combine them into one story.` : "Scene ready.", "ok");
    } catch (err) {
      if (err.cancelled) { stopStreamer(); toast("Stopped.", "info", 2200); }
      else { stopStreamer(); toast(err.message, "err", 8000); }
    } finally {
      S.workingSceneId = null;
      S.jobId = null;
      if (S.streamer) S.streamer.end();
      if (!S.streamer && S.pendingTake) loadTake(S.pendingTake);
      setBusy(false);
      syncDesk();
      setTimeout(() => { if (!S.busy) setProgress(null); }, 2500);
    }
  }

  async function stopGeneration() {
    S.cancel = true;
    $("progress-text").textContent = "Stopping…";
    if (S.jobId) await api(`/api/jobs/${S.jobId}/cancel`, { method: "POST" }).catch(() => {});
  }

  $("gen-btn").addEventListener("click", () => { const sc = scene(); if (sc) generate([sc]); });
  $("gen-all-btn").addEventListener("click", () => {
    const todo = S.project.scenes.filter((s) => s.text.trim() && sceneState(s) !== "ready");
    if (!todo.length) { toast("Every scene already has up-to-date audio.", "info"); return; }
    generate(todo);
  });
  $("stop-btn").addEventListener("click", stopGeneration);
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !document.querySelector("dialog[open]") && !S.busy) {
      e.preventDefault();
      $("gen-btn").click();
    }
  });
  window.addEventListener("beforeunload", (e) => { if (S.busy) { e.preventDefault(); e.returnValue = ""; } });

  /* ------------------------------------------------------------------ dock player */
  const audio = $("audio");
  const SPEEDS = [1, 1.25, 1.5, 2, 0.85];

  function setPlaying(playing) {
    $("icon-play").toggleAttribute("hidden", playing);
    $("icon-pause").toggleAttribute("hidden", !playing);
    $("play-btn").setAttribute("aria-label", playing ? "Pause" : "Play");
  }

  function syncDock() {
    const live = !!S.streamer;
    $("live-badge").hidden = !live;
    $("seek").disabled = live || !S.current;
    $("play-btn").disabled = !live && !S.current;
    if (live) {
      const st = S.streamer.stats();
      const multi = (S.runCount || 0) > 1;
      $("dock-title").textContent = multi ? `All ${S.runCount} parts, one after another` : (scene()?.title || "Live");
      $("dock-meta").textContent = multi ? "Live preview of the whole run. The time is the running total, not one part." : "Playing while it renders. Pause any time.";
      $("time").textContent = `${fmtTime(st.cur)} / ${fmtTime(st.rec)}${st.ended ? "" : "+"}`;
      $("seek").value = st.rec > 0 ? String(Math.round((st.cur / st.rec) * 1000)) : "0";
      setPlaying(!st.paused);
      return;
    }
    if (!S.current) {
      $("dock-title").textContent = "Nothing playing";
      $("dock-meta").textContent = "Generate a scene or pick a take to listen.";
      $("time").textContent = "0:00 / 0:00";
      setPlaying(false);
      return;
    }
    const t = S.current;
    $("dock-title").textContent = t.title || t.filename;
    const bits = [t.kind === "story" ? "Whole story" : (t.voice || ""), t.duration_s ? fmtTime(t.duration_s) : ""].filter(Boolean);
    $("dock-meta").textContent = bits.join(" · ");
    const dur = audio.duration || t.duration_s || 0;
    $("time").textContent = `${fmtTime(audio.currentTime)} / ${fmtTime(dur)}`;
    $("seek").value = dur ? String(Math.round((audio.currentTime / dur) * 1000)) : "0";
    setPlaying(!audio.paused);
  }
  setInterval(() => { if (S.streamer) syncDock(); }, 200);
  for (const ev of ["timeupdate", "play", "pause", "ended", "loadedmetadata"]) audio.addEventListener(ev, () => { if (!S.streamer) syncDock(); });

  function loadTake(take, { autoplay = false } = {}) {
    if (S.streamer && !autoplay) { /* a live run owns the dock until it drains */ }
    stopStreamer();
    S.current = take;
    audio.src = take.audio_url;
    audio.playbackRate = S.rate;
    audio.muted = S.muted;
    renderTakes();
    syncDock();
    if (autoplay) audio.play().catch(() => {});
  }

  $("play-btn").addEventListener("click", () => {
    if (S.streamer) { S.streamer.toggle(); syncDock(); return; }
    if (!S.current) return;
    if (audio.paused) audio.play().catch(() => {}); else audio.pause();
  });
  $("seek").addEventListener("input", (e) => {
    const dur = audio.duration || S.current?.duration_s || 0;
    if (dur) audio.currentTime = (Number(e.target.value) / 1000) * dur;
  });
  $("speed-btn").addEventListener("click", () => {
    S.rate = SPEEDS[(SPEEDS.indexOf(S.rate) + 1) % SPEEDS.length];
    audio.playbackRate = S.rate;
    S.streamer?.setRate(S.rate);
    $("speed-btn").textContent = `${S.rate}×`;
  });
  $("mute-btn").addEventListener("click", () => {
    S.muted = !S.muted;
    audio.muted = S.muted;
    S.streamer?.setMuted(S.muted);
    $("icon-vol").toggleAttribute("hidden", S.muted);
    $("icon-mute").toggleAttribute("hidden", !S.muted);
  });

  /* ------------------------------------------------------------------ takes library */
  async function refreshTakes() {
    try { S.takes = (await api("/api/takes")).takes; } catch { /* keep the old list */ }
    renderTakes();
    renderScenes();
    renderVoices();
  }

  let armedTake = null;
  function renderTakes() {
    $("take-count").textContent = String(S.takes.length);
    $("take-empty").hidden = S.takes.length > 0;
    $("take-list").replaceChildren(...S.takes.map((t) => {
      const name = t.filename;
      const link = (label, href, download = true) => h("a", { href, ...(download ? { download: "" } : {}), text: label });
      return h("li", { class: "take", "aria-current": String(S.current?.filename === name) },
        h("div", { class: "take-top" },
          h("span", { class: "take-title", text: t.title || t.voice || name, title: name }),
          t.kind === "story" ? h("span", { class: "kind", text: "Story" }) : null,
          h("span", { class: "scene-dur", text: fmtTime(t.duration_s) })),
        h("div", { class: "take-sub", lang: "bn", text: t.text_preview || name }),
        h("div", { class: "take-actions" },
          h("button", { type: "button", text: "Play", onclick: () => loadTake(t, { autoplay: true }) }),
          link("WAV", t.download_url),
          S.info.mp3 ? link("MP3", `${t.audio_url}?format=mp3&download=1`) : null,
          t.has_subtitles ? link("SRT", `/api/subtitles/${enc(name)}?format=srt`) : null,
          armedTake === name
            ? h("button", { type: "button", class: "del", text: "Really delete?", onclick: () => deleteTake(name) })
            : h("button", { type: "button", class: "del", text: "Delete", onclick: () => { armedTake = name; renderTakes(); setTimeout(() => { if (armedTake === name) { armedTake = null; renderTakes(); } }, 3000); } })));
    }));
  }

  async function deleteTake(name) {
    armedTake = null;
    try {
      await api(`/api/takes/${enc(name)}`, { method: "DELETE" });
      if (S.current?.filename === name) { audio.pause(); audio.removeAttribute("src"); S.current = null; }
      await refreshTakes(); syncDock(); syncDesk();
    } catch (err) { toast(err.message, "err"); }
  }

  /* ------------------------------------------------------------------ export dialog */
  function renderExport() {
    const body = $("export-body");
    const t = S.current;
    const file = (label, sub, href, enabled, why) => enabled
      ? h("a", { href, download: "" }, h("span", { text: label }), h("small", { text: sub }))
      : h("span", { class: "off", title: why }, h("span", { text: label }), h("small", { text: why }));

    const thisTake = h("section", { class: "exp-sec" },
      h("h3", { text: t ? "This audio" : "Nothing selected yet" }),
      t ? h("div", { class: "exp-file", text: `${t.title ? `${t.title} · ` : ""}${t.filename || ""}` }) : h("div", { class: "exp-file", text: "Generate a scene or play a take, then come back here." }),
      t ? h("div", { class: "exp-grid" },
        file("WAV", "lossless master", t.download_url, true),
        file("MP3", "mono · 44.1 kHz · 128 kbps", `${t.audio_url}?format=mp3&download=1`, S.info.mp3, "needs ffmpeg (free)"),
        file("SRT", "subtitles", `/api/subtitles/${enc(t.filename)}?format=srt`, !!t.has_subtitles, "no timing data"),
        file("VTT", "web subtitles", `/api/subtitles/${enc(t.filename)}?format=vtt`, !!t.has_subtitles, "no timing data")) : null);

    const p = S.project;
    const withText = p.scenes.filter((s) => s.text.trim());
    const missing = withText.filter((s) => sceneState(s) === "empty");
    const stale = withText.filter((s) => sceneState(s) === "stale");
    const gap = h("input", { id: "story-gap", type: "number", min: "0", max: "5000", step: "100", value: "700" });
    const btn = h("button", { type: "button", class: "btn primary", text: `Combine ${withText.length} scene${withText.length === 1 ? "" : "s"} into one story`,
      disabled: !withText.length || missing.length > 0, onclick: () => combineStory(btn, gap) });
    const story = h("section", { class: "exp-sec" },
      h("h3", { text: `Whole story: ${p.name}` }),
      h("div", { class: "exp-file", text: "Joins every scene in order into a single WAV with matching subtitles, ready for your editor." }),
      missing.length ? h("p", { class: "alert err", text: `Scenes ${missing.map((s) => p.scenes.indexOf(s) + 1).join(", ")} have no audio yet. Use “Generate all” first.` }) : null,
      stale.length ? h("p", { class: "alert", style: "background:var(--saffron-soft);color:var(--saffron)", text: `Scenes ${stale.map((s) => p.scenes.indexOf(s) + 1).join(", ")} were edited after their audio was made. The old audio will be used.` }) : null,
      h("label", { class: "field" }, "Silence between scenes (ms)", gap),
      btn);
    body.replaceChildren(thisTake, story);
  }

  async function combineStory(btn, gapInput) {
    btn.disabled = true;
    const old = btn.textContent;
    btn.textContent = "Joining…";
    try {
      const res = await api(`/api/projects/${S.project.id}/export`, { method: "POST", body: { gap_ms: Number(gapInput.value) || 0 } });
      await refreshTakes();
      loadTake(res.take);
      toast("Story exported. It is also in your Takes list.", "ok");
      renderExport();
    } catch (err) {
      toast(err.message, "err", 7000);
      btn.disabled = false;
      btn.textContent = old;
    }
  }
  $("export-btn").addEventListener("click", () => { renderExport(); $("export-dialog").showModal(); });

  /* ------------------------------------------------------------------ pronunciation dialog */
  function dictRow(from = "", to = "") {
    const row = h("div", { class: "dict-row" },
      h("input", { type: "text", value: from, placeholder: "AI", "aria-label": "Written as", maxLength: 80 }),
      h("input", { type: "text", value: to, placeholder: "এ আই", "aria-label": "Spoken as", lang: "bn", maxLength: 80 }),
      h("button", { type: "button", class: "tbtn icon", "aria-label": "Remove", html: ICON.x, onclick: () => row.remove() }));
    return row;
  }
  $("dict-btn").addEventListener("click", async () => {
    hideAlert($("dict-alert"));
    try {
      const { entries } = await api("/api/pronunciations");
      $("dict-rows").replaceChildren(...(entries.length ? entries : [{ from: "", to: "" }]).map((e) => dictRow(e.from, e.to)));
    } catch (err) { toast(err.message, "err"); return; }
    $("dict-dialog").showModal();
  });
  $("dict-add").addEventListener("click", () => { const r = dictRow(); $("dict-rows").append(r); r.querySelector("input").focus(); });
  $("dict-save").addEventListener("click", async () => {
    const entries = [...$("dict-rows").querySelectorAll(".dict-row")].map((r) => {
      const [a, b] = r.querySelectorAll("input");
      return { from: a.value.trim(), to: b.value.trim() };
    }).filter((e) => e.from && e.to);
    try {
      const res = await api("/api/pronunciations", { method: "POST", body: { entries } });
      toast(`Saved ${res.entries.length} word${res.entries.length === 1 ? "" : "s"}. New audio will use them.`, "ok");
      $("dict-dialog").close();
    } catch (err) { showAlert($("dict-alert"), err.message); }
  });

  /* ------------------------------------------------------------------ clone dialog */
  const cloneFile = $("clone-file");
  let cloneUrl = null;
  function describeClone(file) {
    if (cloneUrl) { URL.revokeObjectURL(cloneUrl); cloneUrl = null; }
    const player = $("clone-audio");
    if (!file) {
      $("clone-file-name").textContent = "Choose or drop an audio file";
      $("clone-file-meta").textContent = "Converted to 24 kHz mono automatically. Best: 4–8 s, one voice, no music.";
      player.hidden = true; player.removeAttribute("src");
      return;
    }
    $("clone-file-name").textContent = file.name;
    $("clone-file-meta").textContent = `${(file.size / 1024).toFixed(1)} KB · will be converted to 24 kHz mono WAV`;
    cloneUrl = URL.createObjectURL(file);
    player.src = cloneUrl;
    player.hidden = false;
  }
  cloneFile.addEventListener("change", () => describeClone(cloneFile.files[0]));
  {
    const zone = $("clone-drop");
    zone.addEventListener("dragover", (e) => { e.preventDefault(); zone.classList.add("dragover"); });
    zone.addEventListener("dragleave", () => zone.classList.remove("dragover"));
    zone.addEventListener("drop", (e) => {
      e.preventDefault(); zone.classList.remove("dragover");
      if (e.dataTransfer?.files?.length) { cloneFile.files = e.dataTransfer.files; describeClone(cloneFile.files[0]); }
    });
  }
  $("clone-mode").addEventListener("change", () => {
    $("clone-text").placeholder = $("clone-mode").value === "spk" ? "Optional in embedding-only mode" : "অডিওতে ঠিক যা বলা হয়েছে হুবহু লিখুন…";
  });
  $("clone-btn").addEventListener("click", () => {
    if (!S.url) { toast("Connect to a voice server first.", "info"); openSettings(); return; }
    hideAlert($("clone-alert"));
    $("clone-dialog").showModal();
  });
  $("clone-dialog").addEventListener("close", () => $("clone-audio").pause());

  function toBase64(bytes) {
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
    return btoa(bin);
  }

  /** Decode any audio file and re-encode it as 24 kHz mono 16-bit WAV (what the model expects). */
  async function prepareReference(file) {
    const raw = await file.arrayBuffer();
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return { bytes: new Uint8Array(raw), duration: null };
    const ctx = new Ctx();
    try {
      const decoded = await ctx.decodeAudioData(raw.slice(0));
      const rate = 24000;
      const offline = new OfflineAudioContext(1, Math.max(1, Math.round(decoded.duration * rate)), rate);
      const mono = offline.createBuffer(1, decoded.length, decoded.sampleRate);
      const out = mono.getChannelData(0);
      for (let c = 0; c < decoded.numberOfChannels; c++) {
        const ch = decoded.getChannelData(c);
        for (let i = 0; i < decoded.length; i++) out[i] += ch[i] / decoded.numberOfChannels;
      }
      const src = offline.createBufferSource();
      src.buffer = mono;
      src.connect(offline.destination);
      src.start(0);
      const samples = (await offline.startRendering()).getChannelData(0);
      let peak = 0;
      for (let i = 0; i < samples.length; i++) peak = Math.max(peak, Math.abs(samples[i]));
      const g = peak > 0.01 && (peak < 0.35 || peak > 0.96) ? 0.89 / peak : 1;
      const size = 44 + samples.length * 2;
      const buf = new ArrayBuffer(size);
      const v = new DataView(buf);
      const str = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
      str(0, "RIFF"); v.setUint32(4, size - 8, true); str(8, "WAVE"); str(12, "fmt ");
      v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
      v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
      str(36, "data"); v.setUint32(40, samples.length * 2, true);
      for (let i = 0, o = 44; i < samples.length; i++, o += 2) {
        const s = clamp(samples[i] * g, -1, 1);
        v.setInt16(o, s < 0 ? s * 0x8000 : s * 0x7fff, true);
      }
      return { bytes: new Uint8Array(buf), duration: decoded.duration };
    } catch {
      return { bytes: new Uint8Array(raw), duration: null };
    } finally { ctx.close().catch(() => {}); }
  }

  $("clone-submit").addEventListener("click", async () => {
    const alertEl = $("clone-alert");
    hideAlert(alertEl);
    const id = $("clone-id").value.trim().replace(/\s+/g, "_");
    const file = cloneFile.files[0];
    const text = $("clone-text").value.trim();
    const mode = $("clone-mode").value;
    if (!id || !file || (mode !== "spk" && !text)) {
      showAlert(alertEl, mode === "spk" ? "Voice name and an audio file are required." : "Voice name, audio file and the exact transcript are required.");
      return;
    }
    const btn = $("clone-submit");
    btn.disabled = true;
    btn.textContent = "Uploading…";
    try {
      const prepared = await prepareReference(file);
      if (prepared.duration !== null && prepared.duration < 1.2) throw new Error("That clip is too short. Use 3–10 seconds of clear speech.");
      const data = await api("/api/clone-voice", { method: "POST", body: {
        url: S.url, api_key: S.key, voice_id: id, ref_audio_b64: toBase64(prepared.bytes), ref_text: text,
        lang: $("clone-lang").value, mode, replace: true } });
      const finalId = data.voice_id || id;
      for (const [key, src] of previewCache) if (key.startsWith(`${S.url}|${finalId}|`)) { URL.revokeObjectURL(src); previewCache.delete(key); }
      await connect(S.url, S.key, true);
      chooseVoice(finalId);
      if (S.delivery.preset === "balanced") $("preset-seg").querySelector('[data-preset="clone"]').click();
      showAlert(alertEl, `Voice “${finalId}” is ready and selected as the story voice.`, "ok");
      setTimeout(() => $("clone-dialog").close(), 900);
    } catch (err) { showAlert(alertEl, err.message); }
    finally { btn.disabled = false; btn.textContent = "Register voice"; }
  });

  /* ------------------------------------------------------------------ video folder (voice.txt <-> voice.mp3) */
  const folderLabel = (f) => (f ? f.replace(/[\\/]+$/, "").split(/[\\/]/).pop() : "not linked");
  function syncFolderUI() {
    const f = S.project?.folder || "";
    if (document.activeElement !== $("folder-input")) $("folder-input").value = f;
    $("folder-path").open = !f;
    $("folder-short").textContent = folderLabel(f);
    syncButtons();
  }
  $("folder-input").addEventListener("input", (e) => {
    if (!S.project) return;
    S.project.folder = e.target.value.trim();
    $("folder-short").textContent = folderLabel(S.project.folder);
    S.folderLoaded = null;
    scheduleSave(); syncButtons();
  });

  $("folder-load-btn").addEventListener("click", async () => {
    const folder = $("folder-input").value.trim();
    try {
      const res = await api("/api/folder/scan", { method: "POST", body: { folder } });
      const hasWork = S.project.scenes.some((sc) => sc.text.trim());
      if (hasWork && !(await ask({ title: "Replace the scenes?", body: `This story's scenes will be replaced by the ${res.parts.length} part${res.parts.length === 1 ? "" : "s"} found in the folder. Audio you already made stays in the Takes list.`, ok: "Replace scenes" }))) return;
      let moods = 0;
      const scenes = [];
      for (const part of res.parts) {
        let text = part.text;
        if (S.delivery.autoMood) { const m = await suggestMoods(text); text = m.text; moods += m.added || 0; }
        scenes.push(newSceneObj(`Part ${part.part}`, text));
      }
      S.project.scenes = scenes;
      S.project.folder = res.folder;
      S.sceneId = scenes[0].id;
      S.folderLoaded = $("folder-input").value.trim();
      $("folder-path").open = false;
      let renamed = false;
      // a story still called by its default name takes the folder's name
      if (/^(my first story|untitled story)$/i.test((S.project.name || "").trim())) {
        const nice = folderLabel(res.folder).replace(/[_-]+/g, " ").trim();
        if (nice) { S.project.name = nice; $("story-name").textContent = nice; renamed = true; }
      }
      scheduleSave(); renderScenes(); syncDesk(); syncFolderUI();
      if (renamed) saveNow().then(refreshProjects);
      toast(`Loaded ${scenes.length} part${scenes.length === 1 ? "" : "s"} from the folder${moods ? `, with ${moods} mood tags added` : ""}.`, "ok", 6000);
    } catch (err) { toast(err.message, "err", 7000); }
  });

  async function saveToFolder(overwrite) {
    return api(`/api/projects/${S.project.id}/save-folder`, { method: "POST", body: { folder: $("folder-input").value.trim(), overwrite } });
  }
  $("folder-save-btn").addEventListener("click", async () => {
    try {
      await saveNow();
      let res = await saveToFolder(false);
      const kept = res.files.filter((f) => f.mp3_status === "kept_existing").map((f) => f.mp3);
      if (kept.length && await ask({ title: "Replace existing files?", body: `${kept.join(", ")} already exist${kept.length === 1 ? "s" : ""} in that folder. Replace ${kept.length === 1 ? "it" : "them"} with the new audio?`, ok: "Replace", danger: true })) {
        res = await saveToFolder(true);
      }
      const written = res.files.filter((f) => f.mp3_status === "written").map((f) => f.mp3);
      const still = res.files.filter((f) => f.mp3_status === "kept_existing").map((f) => f.mp3);
      if (!still.length) {
        const folder = $("folder-input").value.trim();
        const map = savedMap();
        for (const x of S.project.scenes) if (sceneHasAudio(x)) map[x.id] = `${folder}|${x.take}`;
        localStorage.setItem(SAVED_KEY(S.project.id), JSON.stringify(map));
        syncButtons();
      }
      const parts = [];
      if (written.length) parts.push(`Saved ${written.join(", ")}`);
      if (still.length) parts.push(`kept existing ${still.join(", ")}`);
      if (res.missing?.length) parts.push(`no audio yet for part ${res.missing.join(", ")}`);
      const longParts = S.project.scenes.filter((x) => { const t = x.take && takeByName(x.take); return t && t.duration_s > MAX_PART_S; }).map((x) => x.title);
      if (longParts.length) parts.push(`over 2:45: ${longParts.join(", ")}`);
      toast(`${parts.join(" · ")}.`, written.length ? "ok" : "info", 8000);
    } catch (err) { toast(err.message, "err", 8000); }
  });

  /* ------------------------------------------------------------------ updates */
  const upd = { info: null, applied: false };
  function showUpdateBar() {
    const i = upd.info;
    const bar = $("update-bar");
    if (!i || i.disabled) { bar.hidden = true; return; }
    const dismissed = sessionStorage.getItem("golpograph_update_dismissed") === String(i.latest);
    if (upd.applied || i.applied) {
      bar.hidden = false;
      $("update-text").textContent = i.can_restart ? "Update installed. Restart the studio to start using it." : "Update installed. Close the studio window and start it again to use it.";
      $("update-now-btn").hidden = true;
      $("update-restart-btn").hidden = !i.can_restart;
      $("update-dismiss-btn").hidden = true;
      return;
    }
    if (i.available && !dismissed) {
      bar.hidden = false;
      $("update-text").textContent = `A new version of GolpoGraph Voice Studio is available (v${i.latest}; you have v${i.current}).`;
      $("update-now-btn").hidden = false;
      $("update-restart-btn").hidden = true;
      $("update-dismiss-btn").hidden = false;
    } else bar.hidden = true;
  }
  async function pollUpdate() {
    try { upd.info = await api("/api/update"); } catch { return; }
    showUpdateBar();
  }
  $("update-dismiss-btn").addEventListener("click", () => { sessionStorage.setItem("golpograph_update_dismissed", String(upd.info?.latest)); showUpdateBar(); });
  $("update-now-btn").addEventListener("click", async () => {
    if (S.busy && !(await ask({ title: "Audio is still generating", body: "Updating is safe, but only restart the studio once the audio is finished.", ok: "Update anyway" }))) return;
    const btn = $("update-now-btn");
    btn.disabled = true; btn.textContent = "Updating…";
    try {
      await api("/api/update/apply", { method: "POST", body: {} });
      upd.applied = true;
      toast("Update installed.", "ok");
    } catch (err) { toast(err.message, "err", 9000); }
    btn.disabled = false; btn.textContent = "Update now";
    showUpdateBar();
  });
  $("update-restart-btn").addEventListener("click", async () => {
    if (S.busy) { toast("Wait for the current generation to finish, then restart.", "info"); return; }
    await saveNow();
    $("update-text").textContent = "Restarting…";
    try { await api("/api/restart", { method: "POST", body: {} }); } catch (err) { toast(err.message, "err"); return; }
    for (let i = 0; i < 40; i++) {
      await sleep(1000);
      try { await api("/api/info"); location.reload(); return; } catch { /* still restarting */ }
    }
    $("update-text").textContent = "The studio did not come back. Start it again from the shortcut or with: python -m golpograph";
  });
  setInterval(pollUpdate, 30 * 60 * 1000);

  /* ------------------------------------------------------------------ boot */
  async function boot() {
    syncDeliveryUI();
    renderVoices();
    setConn("idle", "idle");
    try {
      const info = await api("/api/info");
      S.info = info;
      if (info.version) $("app-version").textContent = `v${info.version}`;
      if (info.demo_url) { $("demo-btn").classList.remove("hidden"); $("setup-demo-btn").classList.remove("hidden"); }
    } catch { /* offline studio server: the rest will report it */ }
    await refreshTakes();
    try { await bootProjects(); } catch (err) { toast(`Could not open your stories: ${err.message}`, "err", 9000); }
    if (S.url) connect(S.url, S.key, true);
    syncSetupCard();
    syncDock();
    pollUpdate();
    setTimeout(pollUpdate, 20000); // the first background check finishes a few seconds after start
  }
  /* ------------------------------------------------------------------ themed dropdowns
     The browser's own <select> list ignores the app's theme, so each select is mirrored by a button + list
     that does. The real <select> stays in the page (hidden) as the single source of truth. */
  function enhanceSelect(select) {
    if (!select || select.dataset.dd) return;
    select.dataset.dd = "1";
    const wrap = h("div", { class: "dd" });
    const btn = h("button", { type: "button", class: "dd-btn", "aria-haspopup": "listbox", "aria-expanded": "false" });
    const label = h("span", { class: "dd-label" });
    btn.append(label);
    const list = h("div", { class: "dd-list", role: "listbox", tabindex: "-1", hidden: true });
    select.parentNode.insertBefore(wrap, select);
    wrap.append(btn, list, select);
    select.classList.add("visually-hidden");
    select.tabIndex = -1;
    select.setAttribute("aria-hidden", "true");
    if (select.getAttribute("aria-label")) btn.setAttribute("aria-label", select.getAttribute("aria-label"));
    if (select.id) btn.id = `${select.id}-dd`;
    let active = -1;
    let typed = "", typedAt = 0;

    const options = () => [...select.options];
    function syncLabel() {
      const o = select.options[select.selectedIndex];
      label.textContent = o ? o.textContent : "";
      btn.disabled = select.disabled;
    }
    function build() {
      list.textContent = "";
      options().forEach((o, i) => {
        list.append(h("div", { class: "dd-opt", role: "option", "data-i": String(i), "aria-selected": String(i === select.selectedIndex), text: o.textContent }));
      });
      syncLabel();
    }
    function setActive(i, scroll = true) {
      const items = [...list.children];
      if (!items.length) return;
      active = Math.max(0, Math.min(items.length - 1, i));
      items.forEach((el, k) => el.classList.toggle("is-active", k === active));
      if (scroll) items[active].scrollIntoView({ block: "nearest" });
    }
    function place() {
      const r = btn.getBoundingClientRect();
      const below = window.innerHeight - r.bottom - 12;
      const above = r.top - 12;
      const up = below < 180 && above > below;
      list.style.minWidth = `${Math.max(r.width, 160)}px`;
      list.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - Math.max(r.width, 160) - 8))}px`;
      list.style.maxHeight = `${Math.max(120, Math.min(320, up ? above : below))}px`;
      if (up) { list.style.top = ""; list.style.bottom = `${window.innerHeight - r.top + 4}px`; }
      else { list.style.bottom = ""; list.style.top = `${r.bottom + 4}px`; }
    }
    function open() {
      if (btn.disabled || !list.hidden) return;
      build();
      list.hidden = false;
      btn.setAttribute("aria-expanded", "true");
      place();
      setActive(select.selectedIndex);
      document.addEventListener("pointerdown", outside, true);
      window.addEventListener("resize", close);
      document.addEventListener("scroll", onScroll, true);
    }
    function close(focusBtn = false) {
      if (list.hidden) return;
      list.hidden = true;
      btn.setAttribute("aria-expanded", "false");
      document.removeEventListener("pointerdown", outside, true);
      window.removeEventListener("resize", close);
      document.removeEventListener("scroll", onScroll, true);
      if (focusBtn === true) btn.focus();
    }
    function outside(e) { if (!wrap.contains(e.target)) close(); }
    function onScroll(e) { if (!list.contains(e.target)) close(); }
    function choose(i) {
      const changed = select.selectedIndex !== i;
      select.selectedIndex = i;
      syncLabel();
      close(true);
      if (changed) select.dispatchEvent(new Event("change", { bubbles: true }));
    }

    btn.addEventListener("click", () => (list.hidden ? open() : close(true)));
    list.addEventListener("pointermove", (e) => { const o = e.target.closest(".dd-opt"); if (o) setActive(Number(o.dataset.i), false); });
    list.addEventListener("click", (e) => { const o = e.target.closest(".dd-opt"); if (o) choose(Number(o.dataset.i)); });
    btn.addEventListener("keydown", (e) => {
      const isOpen = !list.hidden;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        if (!isOpen) open(); else setActive(active + (e.key === "ArrowDown" ? 1 : -1));
      } else if (e.key === "Home" || e.key === "End") {
        if (isOpen) { e.preventDefault(); setActive(e.key === "Home" ? 0 : list.children.length - 1); }
      } else if (e.key === "Enter" || e.key === " ") {
        if (isOpen) { e.preventDefault(); choose(active); } else if (e.key === " ") { e.preventDefault(); open(); }
      } else if (e.key === "Escape" || e.key === "Tab") {
        if (isOpen) { if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); } close(e.key === "Escape"); }
      } else if (e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
        const now = Date.now();
        typed = now - typedAt > 700 ? e.key.toLowerCase() : typed + e.key.toLowerCase();
        typedAt = now;
        const i = options().findIndex((o) => o.textContent.trim().toLowerCase().startsWith(typed));
        if (i >= 0) { if (isOpen) setActive(i); else { select.selectedIndex = i; syncLabel(); select.dispatchEvent(new Event("change", { bubbles: true })); } }
      }
    });

    // Keep the mirror in sync when code changes the select (options rebuilt, value set, enabled/disabled).
    new MutationObserver(() => { syncLabel(); if (!list.hidden) build(); }).observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ["disabled"] });
    const desc = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
    Object.defineProperty(select, "value", { configurable: true, get() { return desc.get.call(this); }, set(v) { desc.set.call(this, v); syncLabel(); } });
    select.addEventListener("change", syncLabel);
    build();
  }
  ["scene-voice", "lang-select", "clone-lang", "clone-mode"].forEach((id) => enhanceSelect($(id)));


  boot();
})();
