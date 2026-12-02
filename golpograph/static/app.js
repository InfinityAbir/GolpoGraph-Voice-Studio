    const STORAGE_URL = "golpograph_endpoint_url";
    const STORAGE_KEY = "golpograph_api_key";
    const STORAGE_THEME = "golpograph_theme";
    const STORAGE_DRAFT = "golpograph_draft";
    const FACEBOOK_URL = "https://www.facebook.com/GolpoGraph26";

    // Carry over settings saved by earlier builds of the studio.
    for (const [oldKey, newKey] of [["maya2_endpoint_url", STORAGE_URL], ["maya2_api_key", STORAGE_KEY], ["maya2_theme", STORAGE_THEME]]) {
      const legacy = localStorage.getItem(oldKey);
      if (legacy !== null && localStorage.getItem(newKey) === null) localStorage.setItem(newKey, legacy);
      localStorage.removeItem(oldKey);
    }

    const connPill = document.getElementById("conn-pill");
    const connText = document.getElementById("conn-text");
    const settingsDialog = document.getElementById("settings-dialog");
    const cloneDialog = document.getElementById("clone-dialog");
    const endpointInput = document.getElementById("endpoint-url");
    const apiKeyInput = document.getElementById("api-key-input");
    const settingsAlert = document.getElementById("settings-alert");
    const cloneAlert = document.getElementById("clone-alert");
    const mainAlert = document.getElementById("main-alert");

    const scriptInput = document.getElementById("script-input");
    const charStats = document.getElementById("char-stats");
    const mobileCharMini = document.getElementById("mobile-char-mini");
    const mobileSummaryText = document.getElementById("mobile-summary-text");
    const voiceSelect = document.getElementById("voice-select");
    const langSelect = document.getElementById("lang-select");
    const presetSelect = document.getElementById("preset-select");
    const tempRange = document.getElementById("temp-range");
    const toppRange = document.getElementById("topp-range");
    const repRange = document.getElementById("rep-range");
    const pauseRange = document.getElementById("pause-range");
    const seedInput = document.getElementById("seed-input");
    const normalizeCheck = document.getElementById("normalize-check");
    const maxCharsInput = document.getElementById("max-chars-input");

    const generateBtn = document.getElementById("generate-btn");
    const mobileGenerateBtn = document.getElementById("mobile-generate-btn");
    const progressBox = document.getElementById("progress-box");
    const genProgress = document.getElementById("gen-progress");
    const genStatus = document.getElementById("gen-status");
    const mobileProgressBox = document.getElementById("mobile-progress-box");
    const mobileGenProgress = document.getElementById("mobile-gen-progress");
    const mobileGenStatus = document.getElementById("mobile-gen-status");

    const playerBox = document.getElementById("player-box");
    const audioPlayer = document.getElementById("audio-player");
    const downloadLink = document.getElementById("download-link");
    const resultTitle = document.getElementById("result-title");
    const resultMeta = document.getElementById("result-meta");
    const historyWrap = document.getElementById("history-wrap");
    const historyList = document.getElementById("history-list");
    const takesBadge = document.getElementById("takes-badge");
    const takesEmpty = document.getElementById("takes-empty");

    let activeUrl = localStorage.getItem(STORAGE_URL) || "";
    let activeKey = localStorage.getItem(STORAGE_KEY) || "";
    let takesCount = 0;

    // ---------------------------------------------------------------------
    // Theme Toggle (Light / Dark)
    // ---------------------------------------------------------------------
    const themeBtn = document.getElementById("theme-toggle-btn");
    const sunIcon = document.getElementById("theme-icon-sun");
    const moonIcon = document.getElementById("theme-icon-moon");

    function getEffectiveTheme() {
      const saved = localStorage.getItem(STORAGE_THEME);
      if (saved === "light" || saved === "dark") return saved;
      return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    }

    function applyTheme(theme) {
      document.documentElement.setAttribute("data-theme", theme);
      sunIcon.classList.toggle("hidden", theme === "light");
      moonIcon.classList.toggle("hidden", theme === "dark");
    }

    applyTheme(getEffectiveTheme());
    themeBtn.addEventListener("click", () => {
      const next = getEffectiveTheme() === "dark" ? "light" : "dark";
      localStorage.setItem(STORAGE_THEME, next);
      applyTheme(next);
    });

    // ---------------------------------------------------------------------
    // Mobile Tab Switcher
    // ---------------------------------------------------------------------
    const tabBtns = document.querySelectorAll(".tab-btn[data-tab]");
    function setMobileTab(tab) {
      document.body.dataset.mobileTab = tab;
      for (const b of tabBtns) {
        b.setAttribute("aria-selected", b.dataset.tab === tab ? "true" : "false");
      }
    }
    for (const b of tabBtns) {
      b.addEventListener("click", () => setMobileTab(b.dataset.tab));
    }
    document.getElementById("mobile-voice-pill").addEventListener("click", () => setMobileTab("voice"));

    const DEFAULT_VOICES = [
      { id: "Anirban", gender: "Male" },
      { id: "Ahana", gender: "Female" },
      { id: "Malini", gender: "Female" },
      { id: "Vaidehi", gender: "Female" },
      { id: "Charvi", gender: "Female" },
      { id: "Jahnavi", gender: "Female" },
      { id: "Nakul", gender: "Male" },
      { id: "Vasant", gender: "Male" },
      { id: "Siddhant", gender: "Male" },
      { id: "Satvik", gender: "Male" },
      { id: "Abhay", gender: "Male" },
      { id: "Nivedita", gender: "Female" },
      { id: "Ishwari", gender: "Female" },
      { id: "Ritvik", gender: "Male" },
      { id: "Vrinda", gender: "Female" },
      { id: "Sreekar", gender: "Male" },
      { id: "Kayal", gender: "Female" },
      { id: "Shaunak", gender: "Male" },
      { id: "Akshat", gender: "Male" },
      { id: "Tanushree", gender: "Female" },
    ];

    const voicePickerWrap = document.getElementById("voice-picker-wrap");
    const voiceTrigger = document.getElementById("voice-trigger");
    const voiceTriggerName = document.getElementById("voice-trigger-name");
    const voiceTriggerGender = document.getElementById("voice-trigger-gender");
    const voiceTriggerPreview = document.getElementById("voice-trigger-preview");
    const voicePopover = document.getElementById("voice-popover");
    const voiceListEl = document.getElementById("voice-list");
    const voicePreviewNote = document.getElementById("voice-preview-note");

    const ICON_PLAY = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.14v14l11-7-11-7Z"/></svg>`;
    const ICON_STOP = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>`;
    const ICON_SPIN = `<span class="btn-spinner" style="border-color: color-mix(in srgb, var(--accent) 28%, transparent); border-top-color: var(--accent);" aria-hidden="true"></span>`;

    let voiceItems = [...DEFAULT_VOICES];
    const previewAudio = new Audio();
    const previewBlobCache = new Map();
    let previewState = { voice: null, status: "idle" }; // idle | loading | playing
    let previewAbort = null;

    function formatGender(rawGender, mode) {
      const g = (rawGender || "").trim().toLowerCase();
      if (g === "female" || g === "f") return { label: "Female", key: "female" };
      if (g === "male" || g === "m") return { label: "Male", key: "male" };
      if (["icl_spk", "icl", "spk"].includes((mode || "").toLowerCase())) return { label: "Cloned", key: "cloned" };
      return { label: "Custom", key: "cloned" };
    }

    function syncMobileSummary() {
      const v = voiceSelect.value || "Anirban";
      const l = langSelect.value || "bn";
      mobileSummaryText.textContent = `${v} · ${l}`;
    }

    function setSelectedVoice(voiceId) {
      const found = voiceItems.find((v) => v.id === voiceId) || voiceItems[0];
      if (!found) return;
      voiceSelect.value = found.id;
      const g = formatGender(found.gender, found.mode);
      voiceTriggerName.textContent = found.id;
      voiceTriggerGender.textContent = g.label;
      voiceTriggerGender.dataset.gender = g.key;
      syncMobileSummary();
      renderVoiceList();
      syncAllPlayButtons();
    }

    function syncAllPlayButtons() {
      const applyBtn = (btn, vid) => {
        if (!btn) return;
        const active = previewState.voice === vid;
        btn.classList.toggle("is-playing", active && previewState.status === "playing");
        if (active && previewState.status === "loading") {
          btn.innerHTML = ICON_SPIN;
          btn.setAttribute("aria-label", `Loading preview for ${vid}`);
        } else if (active && previewState.status === "playing") {
          btn.innerHTML = ICON_STOP;
          btn.setAttribute("aria-label", `Stop preview for ${vid}`);
        } else {
          btn.innerHTML = ICON_PLAY;
          btn.setAttribute("aria-label", `Preview voice ${vid}`);
        }
      };
      applyBtn(voiceTriggerPreview, voiceSelect.value);
      for (const btn of voiceListEl.querySelectorAll(".voice-play-btn[data-voice]")) {
        applyBtn(btn, btn.dataset.voice);
      }
    }

    function stopPreviewAudio() {
      if (previewAbort) {
        previewAbort.abort();
        previewAbort = null;
      }
      previewAudio.pause();
      previewAudio.currentTime = 0;
      previewState = { voice: null, status: "idle" };
      syncAllPlayButtons();
    }

    function showPreviewNote(msg) {
      if (!msg) {
        voicePreviewNote.classList.add("hidden");
        voicePreviewNote.textContent = "";
      } else {
        voicePreviewNote.textContent = msg;
        voicePreviewNote.classList.remove("hidden");
      }
    }

    async function togglePreviewVoice(voiceId, fromPopover = true) {
      showPreviewNote("");
      if (previewState.voice === voiceId && previewState.status !== "idle") {
        stopPreviewAudio();
        return;
      }
      if (!activeUrl) {
        if (fromPopover) {
          showPreviewNote("Connect to a server in Settings first to preview voices.");
        } else {
          showAlert(mainAlert, "Connect to a server first (Settings / Connect) to preview voices.");
          settingsDialog.showModal();
        }
        return;
      }

      stopPreviewAudio();
      const lang = (langSelect.value || "bn").toLowerCase();
      const langKey = lang === "auto" ? "bn" : lang;
      const cacheKey = `${activeUrl}|${voiceId}|${langKey}`;

      previewState = { voice: voiceId, status: "loading" };
      syncAllPlayButtons();

      try {
        let blobUrl = previewBlobCache.get(cacheKey);
        if (!blobUrl) {
          previewAbort = new AbortController();
          const res = await fetch("/api/preview-voice", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              url: activeUrl,
              api_key: activeKey,
              voice: voiceId,
              lang: langKey,
            }),
            signal: previewAbort.signal,
          });
          if (!res.ok) {
            const errData = await res.json().catch(() => ({}));
            throw new Error(errData.error || `Preview failed (HTTP ${res.status})`);
          }
          const blob = await res.blob();
          blobUrl = URL.createObjectURL(blob);
          previewBlobCache.set(cacheKey, blobUrl);
        }

        if (previewState.voice !== voiceId) return;
        previewAudio.src = blobUrl;
        previewState = { voice: voiceId, status: "playing" };
        syncAllPlayButtons();
        await previewAudio.play();
      } catch (err) {
        if (err.name === "AbortError") return;
        previewState = { voice: null, status: "idle" };
        syncAllPlayButtons();
        if (fromPopover) showPreviewNote(err.message);
        else showAlert(mainAlert, err.message);
      }
    }

    previewAudio.addEventListener("ended", () => {
      previewState = { voice: null, status: "idle" };
      syncAllPlayButtons();
    });
    previewAudio.addEventListener("error", () => {
      previewState = { voice: null, status: "idle" };
      syncAllPlayButtons();
    });

    function renderVoiceList() {
      voiceListEl.innerHTML = "";
      const selected = voiceSelect.value;
      for (const v of voiceItems) {
        const g = formatGender(v.gender, v.mode);
        const row = document.createElement("div");
        row.className = "voice-row";
        row.dataset.selected = v.id === selected ? "true" : "false";

        const selectBtn = document.createElement("button");
        selectBtn.type = "button";
        selectBtn.className = "voice-select-item";

        const left = document.createElement("span");
        left.className = "voice-row-left";
        const nameSpan = document.createElement("span");
        nameSpan.className = "voice-name";
        nameSpan.textContent = v.id;
        const genderSpan = document.createElement("span");
        genderSpan.className = "gender-pill";
        genderSpan.dataset.gender = g.key;
        genderSpan.textContent = g.label;
        left.append(nameSpan, genderSpan);

        selectBtn.appendChild(left);
        if (v.id === selected) {
          const chk = document.createElement("span");
          chk.className = "voice-check";
          chk.setAttribute("aria-hidden", "true");
          chk.textContent = "✓";
          selectBtn.appendChild(chk);
        }

        selectBtn.addEventListener("click", () => {
          setSelectedVoice(v.id);
          closeVoicePopover();
          voiceTrigger.focus();
        });

        const playBtn = document.createElement("button");
        playBtn.type = "button";
        playBtn.className = "voice-play-btn";
        playBtn.dataset.voice = v.id;
        playBtn.title = `Preview ${v.id}`;
        playBtn.addEventListener("click", (e) => {
          e.stopPropagation();
          togglePreviewVoice(v.id, true);
        });

        row.append(selectBtn, playBtn);
        voiceListEl.appendChild(row);
      }
      syncAllPlayButtons();
    }

    const supportsPopover = Object.hasOwn(HTMLElement.prototype, "popover");
    if (!supportsPopover) {
      voicePopover.removeAttribute("popover");
    }

    function isVoicePopoverOpen() {
      return supportsPopover
        ? voicePopover.matches(":popover-open")
        : voicePopover.classList.contains("is-open");
    }

    function positionVoicePopover() {
      const rect = voicePickerWrap.getBoundingClientRect();
      const w = Math.min(rect.width, window.innerWidth - 16);
      const left = Math.min(Math.max(8, rect.left), window.innerWidth - w - 8);
      voicePopover.style.left = `${left}px`;
      voicePopover.style.width = `${w}px`;

      const bottomReserve = window.innerWidth < 900 ? 108 : 12;
      const spaceBelow = window.innerHeight - rect.bottom - bottomReserve;
      const spaceAbove = rect.top - 12;
      if (spaceBelow < 200 && spaceAbove > spaceBelow) {
        voicePopover.style.top = "auto";
        voicePopover.style.bottom = `${window.innerHeight - rect.top + 6}px`;
        voicePopover.style.maxHeight = `${Math.max(160, Math.min(310, spaceAbove - 8))}px`;
      } else {
        voicePopover.style.bottom = "auto";
        voicePopover.style.top = `${rect.bottom + 6}px`;
        voicePopover.style.maxHeight = `${Math.max(160, Math.min(310, spaceBelow - 4))}px`;
      }
    }

    function openVoicePopover() {
      showPreviewNote("");
      positionVoicePopover();
      if (supportsPopover) {
        voicePopover.showPopover();
      } else {
        voicePopover.classList.add("is-open");
      }
      voiceTrigger.setAttribute("aria-expanded", "true");
      const activeRow = voiceListEl.querySelector('.voice-row[data-selected="true"]');
      activeRow?.scrollIntoView({ block: "nearest" });
    }

    function closeVoicePopover() {
      if (!isVoicePopoverOpen()) return;
      if (supportsPopover) {
        voicePopover.hidePopover();
      } else {
        voicePopover.classList.remove("is-open");
      }
      voiceTrigger.setAttribute("aria-expanded", "false");
    }

    voiceTrigger.addEventListener("click", (e) => {
      e.stopPropagation();
      if (isVoicePopoverOpen()) closeVoicePopover();
      else openVoicePopover();
    });

    voiceTriggerPreview.addEventListener("click", () => {
      togglePreviewVoice(voiceSelect.value, false);
    });

    if (supportsPopover) {
      voicePopover.addEventListener("toggle", (e) => {
        const open = e.newState === "open";
        voiceTrigger.setAttribute("aria-expanded", open ? "true" : "false");
        if (open) positionVoicePopover();
      });
    } else {
      document.addEventListener("click", (e) => {
        if (isVoicePopoverOpen() && !voicePopover.contains(e.target) && !voiceTrigger.contains(e.target)) {
          closeVoicePopover();
        }
      });
      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && isVoicePopoverOpen()) closeVoicePopover();
      });
    }

    window.addEventListener("resize", () => {
      if (isVoicePopoverOpen()) positionVoicePopover();
    });

    langSelect.addEventListener("change", syncMobileSummary);
    setSelectedVoice(voiceSelect.value || "Anirban");

    // ---------------------------------------------------------------------
    // Top-Layer Dialog Animation + Light-Dismiss Fallback
    // ---------------------------------------------------------------------
    let supportsDisplayTransition;
    function canTransitionDisplay() {
      if (supportsDisplayTransition !== undefined) return supportsDisplayTransition;
      if (!window.CSS?.supports?.("transition-behavior", "allow-discrete") || !document.body) {
        return false;
      }
      const probe = document.createElement("div");
      probe.style.cssText = "transition: display 1s allow-discrete !important; display: block;";
      document.body.appendChild(probe);
      getComputedStyle(probe).display;
      probe.style.display = "none";
      supportsDisplayTransition = getComputedStyle(probe).display === "block";
      probe.remove();
      return supportsDisplayTransition;
    }

    function supportsTopLayerExit() {
      return window.CSS?.supports?.("overlay", "auto") && canTransitionDisplay();
    }

    async function closeTopLayer(dlg) {
      if (!dlg.open) return;
      if (!supportsTopLayerExit()) {
        dlg.setAttribute("data-closing", "");
        const animations = dlg.getAnimations({ subtree: true });
        if (animations.length > 0) {
          await Promise.race([
            Promise.allSettled(animations.map((a) => a.finished)),
            new Promise((r) => setTimeout(r, 400)),
          ]);
        }
        if (!dlg.hasAttribute("data-closing")) return;
        dlg.removeAttribute("data-closing");
      }
      dlg.close();
    }

    if (!("closedBy" in HTMLDialogElement.prototype)) {
      const outside = (e, d) => {
        const r = d.getBoundingClientRect();
        return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
      };
      for (const dlg of document.querySelectorAll('dialog[closedby="any"]')) {
        let pressedOutside = false;
        dlg.addEventListener("pointerdown", (e) => { pressedOutside = outside(e, dlg); });
        dlg.addEventListener("pointerup", (e) => { if (pressedOutside && outside(e, dlg)) closeTopLayer(dlg); });
      }
    }

    for (const dlg of [settingsDialog, cloneDialog]) {
      dlg.addEventListener("cancel", (event) => {
        event.preventDefault();
        closeTopLayer(dlg);
      });
      dlg.addEventListener("close", () => {
        dlg.removeAttribute("data-closing");
        dlg.returnValue = "";
      });
    }

    // ---------------------------------------------------------------------
    // Progressive Enhancement Select Dropdown Fallback
    // ---------------------------------------------------------------------
    const supportsBaseSelect = CSS.supports("appearance", "base-select");
    const fallbackSyncMap = new Map();

    function initSelectEnhancement(selectEl) {
      if (supportsBaseSelect) return;
      selectEl.classList.add("hidden");
      const wrap = selectEl.parentElement;
      const trigger = document.createElement("button");
      trigger.type = "button";
      trigger.className = "fallback-select-trigger";
      trigger.setAttribute("aria-haspopup", "listbox");
      trigger.setAttribute("aria-expanded", "false");

      const labelSpan = document.createElement("span");
      labelSpan.className = "fallback-select-label";
      const chev = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      chev.setAttribute("viewBox", "0 0 24 24");
      chev.setAttribute("width", "16");
      chev.setAttribute("height", "16");
      chev.setAttribute("fill", "none");
      chev.setAttribute("stroke", "currentColor");
      chev.setAttribute("stroke-width", "2.2");
      chev.setAttribute("aria-hidden", "true");
      chev.classList.add("chev");
      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("d", "m6 9 6 6 6-6");
      chev.appendChild(path);

      trigger.append(labelSpan, chev);
      wrap.appendChild(trigger);

      let popup = null;
      let cleanupListeners = null;

      const syncLabel = () => {
        const opt = selectEl.options[selectEl.selectedIndex];
        labelSpan.textContent = opt ? opt.textContent : "";
      };
      syncLabel();
      fallbackSyncMap.set(selectEl, syncLabel);
      selectEl.addEventListener("change", syncLabel);

      const closePopup = () => {
        if (popup) {
          popup.remove();
          popup = null;
        }
        if (cleanupListeners) {
          cleanupListeners();
          cleanupListeners = null;
        }
        trigger.setAttribute("aria-expanded", "false");
      };

      trigger.addEventListener("click", (e) => {
        e.stopPropagation();
        if (popup) {
          closePopup();
          return;
        }
        document.querySelectorAll(".fallback-listbox").forEach((el) => el.remove());
        popup = document.createElement("div");
        popup.className = "fallback-listbox";
        popup.setAttribute("role", "listbox");

        const rect = trigger.getBoundingClientRect();
        const maxW = Math.min(rect.width, window.innerWidth - 16);
        const left = Math.min(Math.max(8, rect.left), window.innerWidth - maxW - 8);
        popup.style.left = `${left}px`;
        popup.style.width = `${maxW}px`;

        const spaceBelow = window.innerHeight - rect.bottom - 12;
        if (spaceBelow < 200 && rect.top > 220) {
          popup.style.bottom = `${window.innerHeight - rect.top + 6}px`;
        } else {
          popup.style.top = `${rect.bottom + 6}px`;
        }

        const items = [];
        for (let i = 0; i < selectEl.options.length; i++) {
          const opt = selectEl.options[i];
          const item = document.createElement("button");
          item.type = "button";
          item.className = "fallback-option";
          item.setAttribute("role", "option");
          item.setAttribute("aria-selected", opt.selected ? "true" : "false");

          const txt = document.createElement("span");
          txt.textContent = opt.textContent;
          item.appendChild(txt);

          if (opt.selected) {
            const chk = document.createElement("span");
            chk.className = "opt-check";
            chk.textContent = "✓";
            item.appendChild(chk);
          }

          item.addEventListener("click", () => {
            selectEl.value = opt.value;
            selectEl.dispatchEvent(new Event("change", { bubbles: true }));
            closePopup();
            trigger.focus();
          });
          popup.appendChild(item);
          items.push(item);
        }

        document.body.appendChild(popup);
        trigger.setAttribute("aria-expanded", "true");
        const selectedIdx = Math.max(0, selectEl.selectedIndex);
        items[selectedIdx]?.scrollIntoView({ block: "nearest" });

        const onDocClick = (ev) => {
          if (popup && !popup.contains(ev.target) && ev.target !== trigger) closePopup();
        };
        const onKeyDown = (ev) => {
          if (ev.key === "Escape") {
            ev.stopPropagation();
            closePopup();
            trigger.focus();
          } else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
            ev.preventDefault();
            const cur = items.indexOf(document.activeElement);
            const next = ev.key === "ArrowDown"
              ? items[(cur + 1) % items.length]
              : items[(cur - 1 + items.length) % items.length];
            next?.focus();
          }
        };
        setTimeout(() => {
          document.addEventListener("click", onDocClick);
          document.addEventListener("keydown", onKeyDown);
        }, 0);
        cleanupListeners = () => {
          document.removeEventListener("click", onDocClick);
          document.removeEventListener("keydown", onKeyDown);
        };
      });
    }

    for (const sel of document.querySelectorAll("select.custom-select")) {
      initSelectEnhancement(sel);
    }

    // ---------------------------------------------------------------------
    // Alerts & Editor Actions
    // ---------------------------------------------------------------------
    function showAlert(el, msg, kind = "err") {
      el.textContent = msg;
      el.className = `alert ${kind}`;
    }

    function hideAlert(el) {
      el.className = "alert hidden";
      el.textContent = "";
    }

    function updateStats() {
      const text = scriptInput.value.trim();
      const maxChars = Math.max(300, Number(maxCharsInput.value) || 1200);
      const chunks = text ? Math.max(1, Math.ceil(text.length / maxChars)) : 0;
      const isMobile = window.innerWidth < 900;
      charStats.textContent = isMobile
        ? `${text.length} ch · ~${chunks}`
        : `${text.length} chars · ~${chunks} chunk(s)`;
      mobileCharMini.textContent = `${text.length} chars · ~${chunks} ch`;
    }

    scriptInput.addEventListener("input", updateStats);
    maxCharsInput.addEventListener("input", updateStats);
    window.addEventListener("resize", updateStats);

    // Drafts survive reloads: the script is saved locally as you type.
    scriptInput.value = localStorage.getItem(STORAGE_DRAFT) || "";
    let draftTimer = null;
    scriptInput.addEventListener("input", () => {
      clearTimeout(draftTimer);
      draftTimer = setTimeout(() => {
        try { localStorage.setItem(STORAGE_DRAFT, scriptInput.value); } catch { /* storage full or blocked */ }
      }, 400);
    });
    updateStats();

    const scriptFileInput = document.getElementById("script-file-input");
    const editorPanel = document.querySelector(".editor-panel");
    const loadedFilePill = document.getElementById("loaded-file-pill");
    const loadedFileLabel = document.getElementById("loaded-file-label");
    const TEXT_FILE_EXT_RE = /\.(txt|md|srt|vtt|csv|log|text)$/i;
    const MAX_TEXT_FILE_BYTES = 5 * 1024 * 1024;

    function clearLoadedFileBadge() {
      loadedFilePill.classList.add("hidden");
      loadedFileLabel.textContent = "";
    }

    async function loadScriptTextFile(file) {
      if (!file) return;
      hideAlert(mainAlert);
      const isTextMime = Boolean(file.type && file.type.startsWith("text/"));
      if (!isTextMime && !TEXT_FILE_EXT_RE.test(file.name || "")) {
        showAlert(mainAlert, "অনুগ্রহ করে একটি টেক্সট ফাইল (.txt, .md, .srt, .vtt, .csv) আপলোড করুন।");
        return;
      }
      if (file.size > MAX_TEXT_FILE_BYTES) {
        showAlert(mainAlert, "টেক্সট ফাইলটি অনেক বড় (সর্বোচ্চ 5 MB সমর্থিত)।");
        return;
      }
      try {
        const rawText = await file.text();
        const cleaned = rawText.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").trim();
        if (!cleaned) {
          showAlert(mainAlert, `"${file.name}" ফাইলটি খালি।`);
          return;
        }
        scriptInput.value = cleaned;
        updateStats();
        loadedFileLabel.textContent = `Loaded: ${file.name} (${cleaned.length.toLocaleString()} chars)`;
        loadedFilePill.classList.remove("hidden");
        scriptInput.focus();
      } catch (err) {
        showAlert(mainAlert, `ফাইল পড়তে সমস্যা হয়েছে: ${err?.message || err}`);
      }
    }

    scriptFileInput.addEventListener("change", async () => {
      const file = scriptFileInput.files?.[0];
      scriptFileInput.value = "";
      await loadScriptTextFile(file);
    });

    if (editorPanel) {
      let dragDepth = 0;
      const hasFiles = (e) => Array.from(e.dataTransfer?.types || []).includes("Files");
      editorPanel.addEventListener("dragenter", (e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        dragDepth += 1;
        editorPanel.classList.add("is-file-dragover");
      });
      editorPanel.addEventListener("dragover", (e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
        editorPanel.classList.add("is-file-dragover");
      });
      editorPanel.addEventListener("dragleave", (e) => {
        if (!hasFiles(e)) return;
        dragDepth = Math.max(0, dragDepth - 1);
        if (dragDepth === 0) editorPanel.classList.remove("is-file-dragover");
      });
      editorPanel.addEventListener("drop", async (e) => {
        if (!hasFiles(e)) return;
        e.preventDefault();
        dragDepth = 0;
        editorPanel.classList.remove("is-file-dragover");
        const file = e.dataTransfer?.files?.[0];
        await loadScriptTextFile(file);
      });
    }

    document.getElementById("sample-btn").addEventListener("click", () => {
      scriptInput.value = "[excited] হ্যালো বন্ধুরা! আজকের ভিডিওতে আমরা AI এবং টেকনোলজি নিয়ে দারুণ কিছু শিখবো।\n\nপুরো বিষয়টি সহজভাবে বোঝার জন্য শেষ পর্যন্ত সাথেই থাকুন।";
      clearLoadedFileBadge();
      updateStats();
      scriptInput.focus();
    });

    document.getElementById("copy-btn").addEventListener("click", async () => {
      if (!scriptInput.value) return;
      try {
        await navigator.clipboard.writeText(scriptInput.value);
        const lbl = document.getElementById("copy-label");
        lbl.textContent = "Copied!";
        setTimeout(() => { lbl.textContent = "Copy"; }, 1200);
      } catch {}
    });

    document.getElementById("clear-btn").addEventListener("click", () => {
      scriptInput.value = "";
      clearLoadedFileBadge();
      updateStats();
      scriptInput.focus();
    });

    document.getElementById("reset-seed-btn").addEventListener("click", () => {
      seedInput.value = "";
      seedInput.focus();
    });

    // Emotion tag chips
    for (const chip of document.querySelectorAll(".chip[data-tag]")) {
      chip.addEventListener("click", () => {
        const tag = chip.dataset.tag + " ";
        const start = scriptInput.selectionStart ?? scriptInput.value.length;
        const end = scriptInput.selectionEnd ?? scriptInput.value.length;
        const before = scriptInput.value.slice(0, start);
        const after = scriptInput.value.slice(end);
        const spacer = before && !before.endsWith(" ") && !before.endsWith("\n") ? " " : "";
        scriptInput.value = before + spacer + tag + after;
        const pos = (before + spacer + tag).length;
        scriptInput.focus();
        scriptInput.setSelectionRange(pos, pos);
        updateStats();

        chip.classList.add("flash");
        setTimeout(() => chip.classList.remove("flash"), 260);
      });
    }

    // ---------------------------------------------------------------------
    // Sliders & Presets (with --control-value / --attr-min / --attr-max sync)
    // ---------------------------------------------------------------------
    function syncSliderFill(slider) {
      slider.style.setProperty("--attr-min", slider.min || 0);
      slider.style.setProperty("--attr-max", slider.max || 100);
      slider.style.setProperty("--control-value", slider.value);
    }

    function syncSliderLabels() {
      document.getElementById("temp-val").textContent = Number(tempRange.value).toFixed(2);
      document.getElementById("topp-val").textContent = Number(toppRange.value).toFixed(2);
      document.getElementById("rep-val").textContent = Number(repRange.value).toFixed(2);
      document.getElementById("pause-val").textContent = `${pauseRange.value} ms`;
      for (const r of [tempRange, toppRange, repRange, pauseRange]) {
        syncSliderFill(r);
      }
    }

    for (const r of [tempRange, toppRange, repRange, pauseRange]) {
      r.addEventListener("input", () => {
        if (r !== pauseRange) {
          presetSelect.value = "custom";
          fallbackSyncMap.get(presetSelect)?.();
        }
        syncSliderLabels();
      });
    }

    presetSelect.addEventListener("change", () => {
      const p = presetSelect.value;
      if (p === "balanced") { tempRange.value = 0.90; toppRange.value = 1.00; repRange.value = 0.80; }
      else if (p === "clone") { tempRange.value = 0.65; toppRange.value = 0.88; repRange.value = 0.90; }
      else if (p === "expressive") { tempRange.value = 1.05; toppRange.value = 0.95; repRange.value = 0.75; }
      else if (p === "calm") { tempRange.value = 0.70; toppRange.value = 0.90; repRange.value = 0.85; }
      syncSliderLabels();
    });

    // ---------------------------------------------------------------------
    // Voices & Server Connection
    // ---------------------------------------------------------------------
    function populateVoices(voices) {
      if (!Array.isArray(voices) || voices.length === 0) return;
      const prev = voiceSelect.value;
      const cleaned = [];
      for (const v of voices) {
        if (!v || v.id === "plain") continue;
        const meta = v.meta || {};
        cleaned.push({
          id: v.id,
          gender: meta.gender || "",
          mode: v.mode || "",
        });
      }
      if (cleaned.length === 0) return;
      voiceItems = cleaned;
      const nextId = cleaned.some((v) => v.id === prev) ? prev : cleaned[0].id;
      setSelectedVoice(nextId);
    }

    let connStatusState = { state: "idle", mode: "unconnected", count: 0 };

    function renderConnStatus() {
      const compact = window.innerWidth < 440;
      const { state, mode, count } = connStatusState;
      connPill.dataset.state = state;
      if (mode === "connecting") {
        connText.textContent = compact ? "Sync..." : "Connecting...";
      } else if (mode === "connected") {
        connText.textContent = compact ? `Ready (${count})` : `Connected (${count})`;
      } else if (mode === "stale") {
        connText.textContent = compact ? "Lost" : "Connection lost";
      } else if (mode === "error") {
        connText.textContent = compact ? "Offline" : "Disconnected";
      } else {
        connText.textContent = compact ? "Offline" : "Not connected";
      }
    }

    function setConnStatus(state, mode, count = 0) {
      connStatusState = { state, mode, count };
      renderConnStatus();
      if (typeof syncEmptyState === "function") syncEmptyState();
    }

    window.addEventListener("resize", renderConnStatus);
    renderConnStatus();

    // First-run guidance: until a server is connected, the empty state explains the setup.
    const emptyTitle = document.getElementById("empty-title");
    const emptyText = document.getElementById("empty-text");
    const setupSteps = document.getElementById("setup-steps");
    const emptyConnectBtn = document.getElementById("empty-connect-btn");
    function syncEmptyState() {
      const needsSetup = !activeUrl || connStatusState.mode === "error";
      setupSteps.classList.toggle("hidden", !needsSetup);
      emptyConnectBtn.classList.toggle("hidden", !needsSetup);
      emptyTitle.textContent = needsSetup ? "Connect a voice server to begin" : "No generated audio yet";
      emptyText.textContent = needsSetup
        ? "GolpoGraph Voice Studio runs its voice model on a free GPU. One-time setup, about 5 minutes."
        : "Write a script and tap Generate Audio to hear your story spoken aloud.";
    }

    async function connectToServer(url, key, silent = false) {
      if (!url) return false;
      setConnStatus("idle", "connecting");
      if (!silent) hideAlert(settingsAlert);

      try {
        const res = await fetch("/api/connect", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url, api_key: key }),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) {
          throw new Error(data.error || "Connection failed");
        }
        activeUrl = data.base_url || url;
        activeKey = key;
        localStorage.setItem(STORAGE_URL, activeUrl);
        localStorage.setItem(STORAGE_KEY, activeKey);

        populateVoices(data.voices);
        setConnStatus("ok", "connected", data.voices?.length || 0);
        if (!silent) {
          showAlert(settingsAlert, `Connected! ${data.voices?.length || 0} voices ready.`, "ok");
          setTimeout(() => closeTopLayer(settingsDialog), 550);
        }
        return true;
      } catch (err) {
        setConnStatus("err", "error");
        if (!silent) showAlert(settingsAlert, err.message, "err");
        return false;
      }
    }

    function openSettings() {
      endpointInput.value = activeUrl;
      apiKeyInput.value = activeKey;
      hideAlert(settingsAlert);
      if (!settingsDialog.open) settingsDialog.showModal();
    }
    document.getElementById("open-settings-btn").addEventListener("click", openSettings);
    emptyConnectBtn.addEventListener("click", openSettings);
    connPill.setAttribute("role", "button");
    connPill.setAttribute("tabindex", "0");
    connPill.setAttribute("title", "Open connection settings");
    connPill.classList.add("conn-pill-btn");
    connPill.addEventListener("click", openSettings);
    connPill.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openSettings(); }
    });

    // Optional offline demo engine (python -m golpograph --demo) and app info.
    fetch("/api/info").then((r) => r.json()).then((info) => {
      const ver = document.getElementById("app-version");
      if (ver && info.version) ver.textContent = `v${info.version}`;
      if (info.demo_url) {
        const demoBtn = document.getElementById("use-demo-btn");
        demoBtn.classList.remove("hidden");
        demoBtn.addEventListener("click", () => {
          endpointInput.value = info.demo_url;
          apiKeyInput.value = "";
          document.getElementById("connect-btn").click();
        });
      }
    }).catch(() => {});

    // Heartbeat: tunnels and Kaggle sessions expire, so notice quietly and say so.
    setInterval(async () => {
      if (!activeUrl || currentJobId || connStatusState.mode === "connecting" || document.hidden) return;
      try {
        const res = await fetch("/api/ping", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ url: activeUrl, api_key: activeKey }),
        });
        const data = await res.json();
        if (data.ok && connStatusState.mode === "stale") setConnStatus("ok", "connected", voiceItems.length);
        else if (!data.ok && connStatusState.mode === "connected") setConnStatus("warn", "stale");
      } catch { /* the studio server itself is unreachable; leave the state as is */ }
    }, 45000);
    document.getElementById("close-settings-btn").addEventListener("click", () => closeTopLayer(settingsDialog));
    document.getElementById("close-settings-x").addEventListener("click", () => closeTopLayer(settingsDialog));

    document.getElementById("toggle-key-vis").addEventListener("click", (e) => {
      const isPwd = apiKeyInput.type === "password";
      apiKeyInput.type = isPwd ? "text" : "password";
      e.currentTarget.textContent = isPwd ? "Hide" : "Show";
    });

    document.getElementById("connect-btn").addEventListener("click", async () => {
      const btn = document.getElementById("connect-btn");
      btn.disabled = true;
      await connectToServer(endpointInput.value.trim(), apiKeyInput.value.trim(), false);
      btn.disabled = false;
    });

    // ---------------------------------------------------------------------
    // Clone Voice Modal & Audio Dropzone Preview
    // ---------------------------------------------------------------------
    const cloneFileInput = document.getElementById("clone-file");
    const cloneDropzone = document.getElementById("clone-dropzone");
    const cloneFileName = document.getElementById("clone-file-name");
    const cloneFileMeta = document.getElementById("clone-file-meta");
    const clonePreviewAudio = document.getElementById("clone-preview-audio");
    const clonePlayerBar = document.getElementById("clone-player-bar");
    const clonePlayBtn = document.getElementById("clone-play-btn");
    const clonePlayerTime = document.getElementById("clone-player-time");
    const clonePlayerSeek = document.getElementById("clone-player-seek");
    const cloneModeSelect = document.getElementById("clone-mode");
    const cloneTextArea = document.getElementById("clone-text");
    let clonePreviewUrl = null;

    document.getElementById("clone-dialog")?.addEventListener("close", () => {
      clonePreviewAudio.pause();
    });

    function syncCloneTranscriptRequirement() {
      const spkOnly = cloneModeSelect?.value === "spk";
      if (cloneTextArea) {
        cloneTextArea.placeholder = spkOnly
          ? "Spk মোডে ট্রান্সক্রিপ্ট বাধ্যতামূলক নয় (চাইলে খালি রাখতে পারেন)..."
          : "অডিও ক্লিপে ঠিক যা বলা হয়েছে তা হুবহু লিখুন (সেরা অ্যাকিউরেসির জন্য আবশ্যক)...";
      }
    }
    cloneModeSelect?.addEventListener("change", syncCloneTranscriptRequirement);
    syncCloneTranscriptRequirement();

    function uint8ToBase64(bytes) {
      let binary = "";
      const step = 0x8000;
      for (let i = 0; i < bytes.length; i += step) {
        binary += String.fromCharCode(...bytes.subarray(i, i + step));
      }
      return btoa(binary);
    }

    async function prepareReferenceWavBytes(file) {
      const rawBuf = await file.arrayBuffer();
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) {
        return { bytes: new Uint8Array(rawBuf), converted: false, duration: null };
      }
      const ctx = new AudioCtx();
      try {
        const decoded = await ctx.decodeAudioData(rawBuf.slice(0));
        const targetRate = 24000;
        const duration = decoded.duration;
        const targetLen = Math.max(1, Math.round(duration * targetRate));
        const offline = new OfflineAudioContext(1, targetLen, targetRate);
        const src = offline.createBufferSource();
        const monoBuf = offline.createBuffer(1, decoded.length, decoded.sampleRate);
        const outCh = monoBuf.getChannelData(0);
        const chCount = decoded.numberOfChannels;
        for (let c = 0; c < chCount; c++) {
          const chData = decoded.getChannelData(c);
          for (let i = 0; i < decoded.length; i++) {
            outCh[i] += chData[i] / chCount;
          }
        }
        src.buffer = monoBuf;
        src.connect(offline.destination);
        src.start(0);
        const rendered = await offline.startRendering();
        const samples = rendered.getChannelData(0);

        let peak = 0;
        for (let i = 0; i < samples.length; i++) {
          const a = Math.abs(samples[i]);
          if (a > peak) peak = a;
        }
        const gain = peak > 0.01 && (peak < 0.35 || peak > 0.96) ? 0.89 / peak : 1.0;

        const wavSize = 44 + samples.length * 2;
        const wavBuf = new ArrayBuffer(wavSize);
        const view = new DataView(wavBuf);
        const writeStr = (off, s) => { for (let i = 0; i < s.length; i++) view.setUint8(off + i, s.charCodeAt(i)); };
        writeStr(0, "RIFF");
        view.setUint32(4, wavSize - 8, true);
        writeStr(8, "WAVE");
        writeStr(12, "fmt ");
        view.setUint32(16, 16, true);
        view.setUint16(20, 1, true);
        view.setUint16(22, 1, true);
        view.setUint32(24, targetRate, true);
        view.setUint32(28, targetRate * 2, true);
        view.setUint16(32, 2, true);
        view.setUint16(34, 16, true);
        writeStr(36, "data");
        view.setUint32(40, samples.length * 2, true);

        let offset = 44;
        for (let i = 0; i < samples.length; i++, offset += 2) {
          const clamped = Math.max(-1, Math.min(1, samples[i] * gain));
          view.setInt16(offset, clamped < 0 ? clamped * 0x8000 : clamped * 0x7FFF, true);
        }
        return { bytes: new Uint8Array(wavBuf), converted: true, duration };
      } catch {
        return { bytes: new Uint8Array(rawBuf), converted: false, duration: null };
      } finally {
        ctx.close().catch(() => {});
      }
    }

    function updateCloneFilePreview(file) {
      clonePreviewAudio.pause();
      if (clonePreviewUrl) {
        URL.revokeObjectURL(clonePreviewUrl);
        clonePreviewUrl = null;
      }
      if (!file) {
        cloneFileName.textContent = "Tap or drop audio here (WAV, FLAC, MP3, M4A)";
        cloneFileMeta.textContent = "Auto-converted to 24 kHz mono · Best: 4–8s clean single voice";
        clonePlayerBar?.classList.add("hidden");
        clonePreviewAudio.removeAttribute("src");
        clonePreviewAudio.load();
        if (clonePlayerSeek) {
          clonePlayerSeek.value = "0";
          syncSliderFill(clonePlayerSeek);
        }
        if (clonePlayerTime) clonePlayerTime.textContent = "0:00 / 0:00";
        return;
      }
      const kb = (file.size / 1024).toFixed(1);
      cloneFileName.textContent = file.name;
      cloneFileMeta.textContent = `${kb} KB · Ready (will convert to 24 kHz mono WAV)`;
      clonePreviewUrl = URL.createObjectURL(file);
      clonePreviewAudio.src = clonePreviewUrl;
      clonePlayerBar?.classList.remove("hidden");
      const updateDurNote = () => {
        const d = clonePreviewAudio.duration;
        if (!Number.isFinite(d) || d <= 0) return;
        const durText = `${d.toFixed(1)}s`;
        if (d < 2.5) {
          cloneFileMeta.textContent = `${durText} · Too short! Best results need 3–10s`;
        } else if (d > 12) {
          cloneFileMeta.textContent = `${durText} · Clip is >10s (trimming to 4–8s gives cleaner clone)`;
        } else {
          cloneFileMeta.textContent = `${durText} · ${kb} KB · Ideal length (24 kHz mono ready)`;
        }
      };
      clonePreviewAudio.addEventListener("loadedmetadata", updateDurNote, { once: true });
    }

    cloneFileInput.addEventListener("change", () => updateCloneFilePreview(cloneFileInput.files[0]));
    cloneDropzone.addEventListener("dragover", (e) => {
      e.preventDefault();
      cloneDropzone.classList.add("is-dragover");
    });
    cloneDropzone.addEventListener("dragleave", () => cloneDropzone.classList.remove("is-dragover"));
    cloneDropzone.addEventListener("drop", (e) => {
      e.preventDefault();
      cloneDropzone.classList.remove("is-dragover");
      if (e.dataTransfer?.files?.length) {
        cloneFileInput.files = e.dataTransfer.files;
        updateCloneFilePreview(cloneFileInput.files[0]);
      }
    });

    document.getElementById("open-clone-btn").addEventListener("click", () => {
      hideAlert(cloneAlert);
      cloneDialog.showModal();
    });
    document.getElementById("close-clone-btn").addEventListener("click", () => closeTopLayer(cloneDialog));
    document.getElementById("close-clone-x").addEventListener("click", () => closeTopLayer(cloneDialog));

    document.getElementById("submit-clone-btn").addEventListener("click", async () => {
      hideAlert(cloneAlert);
      if (!activeUrl) {
        showAlert(cloneAlert, "Connect to a server in Settings first.");
        return;
      }
      const rawVid = document.getElementById("clone-id").value.trim();
      const vid = rawVid.replace(/\s+/g, "_");
      const file = cloneFileInput.files[0];
      const refText = cloneTextArea.value.trim();
      const lang = document.getElementById("clone-lang").value;
      const mode = cloneModeSelect?.value || "icl_spk";
      if (!vid || !file || (mode !== "spk" && !refText)) {
        showAlert(
          cloneAlert,
          mode === "spk"
            ? "Voice name and reference audio file are required."
            : "Voice name, reference audio file, and exact transcript are required."
        );
        return;
      }
      const btn = document.getElementById("submit-clone-btn");
      btn.disabled = true;
      btn.textContent = "Processing & Uploading...";
      try {
        const prepared = await prepareReferenceWavBytes(file);
        if (prepared.duration !== null && prepared.duration < 1.2) {
          throw new Error("Reference audio is too short (< 1.2s). Please use a 3–10 second clear speech clip.");
        }
        const b64 = uint8ToBase64(prepared.bytes);

        const res = await fetch("/api/clone-voice", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            url: activeUrl,
            api_key: activeKey,
            voice_id: vid,
            ref_audio_b64: b64,
            ref_text: refText,
            lang,
            mode,
            replace: true,
          }),
        });
        const data = await res.json();
        if (!res.ok || !data.ok) throw new Error(data.error || "Voice cloning failed");
        const finalVid = data.voice_id || vid;
        for (const key of Array.from(previewBlobCache.keys())) {
          if (key.startsWith(`${activeUrl}|${finalVid}|`)) {
            URL.revokeObjectURL(previewBlobCache.get(key));
            previewBlobCache.delete(key);
          }
        }
        await connectToServer(activeUrl, activeKey, true);
        setSelectedVoice(finalVid);
        if (presetSelect.value === "balanced") {
          presetSelect.value = "clone";
          presetSelect.dispatchEvent(new Event("change"));
          fallbackSyncMap.get(presetSelect)?.();
        }
        showAlert(
          cloneAlert,
          `Voice "${finalVid}" registered (${prepared.converted ? "24 kHz mono WAV" : "raw audio"}) & High-Fidelity tuning applied!`,
          "ok"
        );
        setTimeout(() => closeTopLayer(cloneDialog), 750);
      } catch (err) {
        showAlert(cloneAlert, err.message);
      } finally {
        btn.disabled = false;
        btn.textContent = "Register Voice";
      }
    });

    // ---------------------------------------------------------------------
    // Custom Studio Audio Players, Live PCM Streamer & Takes History
    // ---------------------------------------------------------------------
    const stopGenerateBtn = document.getElementById("stop-generate-btn");
    const mobileStopBtn = document.getElementById("mobile-stop-btn");
    const desktopTakesCount = document.getElementById("desktop-takes-count");
    const toggleTakesBtn = document.getElementById("toggle-takes-btn");
    const playerLivePill = document.getElementById("player-live-pill");
    const playerLiveText = document.getElementById("player-live-text");
    const downloadLabel = document.getElementById("download-label");
    const mainPlayerPlayBtn = document.getElementById("player-play-btn");
    const mainPlayerTime = document.getElementById("player-time");
    const mainPlayerSeek = document.getElementById("player-seek");
    const mainPlayerSpeedBtn = document.getElementById("player-speed-btn");
    const mainPlayerMuteBtn = document.getElementById("player-mute-btn");

    const PLAY_ICON_SVG = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M8 5.5v13l10.5-6.5L8 5.5z"/></svg>`;
    const PAUSE_ICON_SVG = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M7 5.5h3.5v13H7zm6.5 0H17v13h-3.5z"/></svg>`;
    const VOL_ICON_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/></svg>`;
    const MUTE_ICON_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><line x1="22" y1="9" x2="16" y2="15"/><line x1="16" y1="9" x2="22" y2="15"/></svg>`;

    function formatAudioTime(seconds) {
      if (!Number.isFinite(seconds) || seconds < 0) return "0:00";
      const totalSec = Math.floor(seconds);
      const mins = Math.floor(totalSec / 60);
      const secs = totalSec % 60;
      return `${mins}:${String(secs).padStart(2, "0")}`;
    }

    function setDownloadEnabled(enabled, href = "", filename = "") {
      if (!downloadLink) return;
      if (!enabled) {
        downloadLink.removeAttribute("href");
        downloadLink.removeAttribute("download");
        downloadLink.setAttribute("aria-disabled", "true");
        downloadLink.setAttribute("tabindex", "0");
        downloadLink.classList.add("is-disabled");
        if (downloadLabel) downloadLabel.textContent = "Preparing WAV...";
      } else {
        downloadLink.href = href;
        downloadLink.download = filename;
        downloadLink.removeAttribute("aria-disabled");
        downloadLink.removeAttribute("tabindex");
        downloadLink.classList.remove("is-disabled");
        if (downloadLabel) downloadLabel.textContent = "Download WAV";
      }
    }

    downloadLink?.addEventListener("click", (e) => {
      if (downloadLink.getAttribute("aria-disabled") === "true") {
        e.preventDefault();
      }
    });

    function wireCustomAudioPlayer({ audioEl, playBtn, timeEl, seekEl, speedBtn, muteBtn, containerEl, onBeforePlay, liveBridge }) {
      if (!audioEl || !playBtn || !timeEl || !seekEl) return null;
      const speeds = [1, 1.25, 1.5, 2, 0.85];
      let speedIdx = 0;
      let isSeeking = false;

      seekEl.min = "0";
      seekEl.max = "1000";
      seekEl.step = "1";

      function syncPlayButton() {
        if (liveBridge?.isActive()) return;
        const playing = !audioEl.paused && !audioEl.ended;
        playBtn.innerHTML = playing ? PAUSE_ICON_SVG : PLAY_ICON_SVG;
        playBtn.setAttribute("aria-label", playing ? "Pause audio" : "Play audio");
        containerEl?.classList.toggle("is-playing", playing);
      }

      function syncMuteButton() {
        if (!muteBtn) return;
        const muted = audioEl.muted || audioEl.volume === 0;
        muteBtn.innerHTML = muted ? MUTE_ICON_SVG : VOL_ICON_SVG;
        muteBtn.setAttribute("aria-label", muted ? "Unmute audio" : "Mute audio");
      }

      function syncProgress(previewSec) {
        if (liveBridge?.isActive() && !isSeeking) return;
        const dur = Number.isFinite(audioEl.duration) && audioEl.duration > 0 ? audioEl.duration : 0;
        const cur = typeof previewSec === "number" ? previewSec : Math.min(dur || 0, audioEl.currentTime || 0);
        timeEl.textContent = `${formatAudioTime(cur)} / ${formatAudioTime(dur)}`;
        if (typeof previewSec !== "number") {
          const val = dur > 0 ? Math.round((cur / dur) * 1000) : 0;
          seekEl.value = String(val);
        }
        syncSliderFill(seekEl);
      }

      playBtn.addEventListener("click", () => {
        if (liveBridge?.isActive()) {
          liveBridge.togglePause();
          return;
        }
        if (!audioEl.currentSrc && !audioEl.src) return;
        if (audioEl.paused || audioEl.ended) {
          onBeforePlay?.();
          audioEl.play().catch(() => {});
        } else {
          audioEl.pause();
        }
      });

      seekEl.addEventListener("pointerdown", () => { isSeeking = true; });
      seekEl.addEventListener("input", () => {
        if (liveBridge?.isActive()) {
          liveBridge.onSeekFraction(Number(seekEl.value) / 1000);
          return;
        }
        const dur = Number.isFinite(audioEl.duration) && audioEl.duration > 0 ? audioEl.duration : 0;
        const target = dur * (Number(seekEl.value) / 1000);
        syncProgress(target);
        if (dur > 0) audioEl.currentTime = target;
      });
      seekEl.addEventListener("change", () => { isSeeking = false; syncProgress(); });
      seekEl.addEventListener("pointerup", () => { isSeeking = false; });

      speedBtn?.addEventListener("click", () => {
        speedIdx = (speedIdx + 1) % speeds.length;
        const rate = speeds[speedIdx];
        audioEl.playbackRate = rate;
        speedBtn.textContent = `${rate === 1 ? "1.0" : rate}×`;
        speedBtn.setAttribute("aria-label", `Playback speed ${rate}x`);
        liveBridge?.setRate(rate);
      });

      muteBtn?.addEventListener("click", () => {
        audioEl.muted = !audioEl.muted;
        syncMuteButton();
        liveBridge?.setMuted(audioEl.muted);
      });

      audioEl.addEventListener("loadstart", () => {
        if (liveBridge?.isActive()) return;
        seekEl.value = "0";
        syncSliderFill(seekEl);
        timeEl.textContent = "0:00 / 0:00";
        syncPlayButton();
      });
      audioEl.addEventListener("loadedmetadata", () => {
        audioEl.playbackRate = speeds[speedIdx];
        if (!liveBridge?.isActive()) syncProgress();
      });
      audioEl.addEventListener("durationchange", () => {
        if (!liveBridge?.isActive()) syncProgress();
      });
      audioEl.addEventListener("timeupdate", () => {
        if (!isSeeking && !liveBridge?.isActive()) syncProgress();
      });
      audioEl.addEventListener("play", syncPlayButton);
      audioEl.addEventListener("pause", syncPlayButton);
      audioEl.addEventListener("ended", () => {
        if (liveBridge?.isActive()) return;
        syncPlayButton();
        syncProgress();
      });
      audioEl.addEventListener("volumechange", syncMuteButton);

      syncPlayButton();
      syncMuteButton();
      syncProgress();
      return {
        getRate: () => speeds[speedIdx],
        isMuted: () => Boolean(audioEl.muted),
        syncPlayButton,
        syncProgress,
      };
    }

    let activeLiveStreamer = null;
    let finalJobForLive = null;

    function updateLiveBadge(state) {
      if (!playerLivePill || !playerLiveText) return;
      if (!state) {
        playerLivePill.classList.add("hidden");
        playerLivePill.classList.remove("is-paused");
        return;
      }
      playerLivePill.classList.remove("hidden");
      const paused = state === "paused";
      playerLivePill.classList.toggle("is-paused", paused);
      playerLiveText.textContent = paused ? "Live Paused" : "Live";
    }

    function createLivePcmStreamer({ sampleRate = 24000, initialRate = 1, initialMuted = false, onFinishedDraining }) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (!AudioCtx) return null;

      let ctx;
      try {
        ctx = new AudioCtx({ sampleRate });
      } catch {
        ctx = new AudioCtx();
      }
      ctx.resume().catch(() => {});

      const gain = ctx.createGain();
      gain.gain.value = initialMuted ? 0 : 1;
      gain.connect(ctx.destination);

      const pendingQueue = [];
      const activeNodes = [];
      let pendingSamplesTotal = 0;
      let receivedSamples = 0;
      let completedSamples = 0;
      let nextPlayTime = 0;
      let hasStartedPlayback = false;
      let isPaused = false;
      let playbackRate = initialRate || 1;
      let streamEnded = false;
      let stopped = false;
      let drainedNotified = false;
      const abortCtrl = new AbortController();

      function syncLiveUI() {
        if (stopped) return;
        const playingNow = !isPaused;
        mainPlayerPlayBtn.innerHTML = playingNow ? PAUSE_ICON_SVG : PLAY_ICON_SVG;
        mainPlayerPlayBtn.setAttribute("aria-label", playingNow ? "Pause live audio" : "Resume live audio");
        playerBox.classList.toggle("is-playing", playingNow && hasStartedPlayback);
        updateLiveBadge(playingNow ? "live" : "paused");

        let curSamples = completedSamples;
        if (activeNodes.length > 0) {
          const head = activeNodes[0];
          const elapsedInHead = Math.max(0, (ctx.currentTime - head.startTime) * sampleRate * head.rate);
          curSamples += Math.min(head.samples, elapsedInHead);
        }
        curSamples = Math.min(receivedSamples, curSamples);
        const curSec = curSamples / sampleRate;
        const recSec = receivedSamples / sampleRate;
        const totalLabel = finalJobForLive ? formatAudioTime(recSec) : `${formatAudioTime(recSec)}+`;
        mainPlayerTime.textContent = `${formatAudioTime(curSec)} / ${totalLabel}`;
        if (!finalJobForLive) {
          const pct = recSec > 0 ? Math.min(1000, Math.round((curSec / recSec) * 1000)) : 0;
          mainPlayerSeek.value = String(pct);
          syncSliderFill(mainPlayerSeek);
        }
      }

      const uiTimer = setInterval(() => {
        if (!stopped) {
          pumpScheduler();
          syncLiveUI();
        }
      }, 150);

      function checkDrained() {
        if (!drainedNotified && streamEnded && pendingSamplesTotal === 0 && activeNodes.length === 0 && !stopped) {
          drainedNotified = true;
          onFinishedDraining?.();
        }
      }

      function popBatchSamples(minSamples) {
        if (pendingQueue.length === 0) return null;
        if (pendingQueue.length === 1 || pendingQueue[0].length >= minSamples) {
          const first = pendingQueue.shift();
          pendingSamplesTotal -= first.length;
          return first;
        }
        let batchLen = 0;
        let count = 0;
        while (count < pendingQueue.length && (batchLen < minSamples || streamEnded)) {
          batchLen += pendingQueue[count].length;
          count += 1;
          if (!streamEnded && batchLen >= minSamples * 2) break;
        }
        const merged = new Float32Array(batchLen);
        let offset = 0;
        for (let i = 0; i < count; i++) {
          const chunk = pendingQueue.shift();
          merged.set(chunk, offset);
          offset += chunk.length;
        }
        pendingSamplesTotal -= batchLen;
        return merged;
      }

      function pumpScheduler() {
        if (stopped || isPaused || ctx.state === "closed") return;
        const minPrebuffer = Math.round(sampleRate * 0.55);
        if (!hasStartedPlayback) {
          if (pendingSamplesTotal < minPrebuffer && !(streamEnded && pendingSamplesTotal > 0)) {
            return;
          }
          hasStartedPlayback = true;
          nextPlayTime = ctx.currentTime + 0.04;
        }

        while (pendingSamplesTotal > 0 && (nextPlayTime - ctx.currentTime) < 2.2) {
          const samples = popBatchSamples(Math.round(sampleRate * 0.25));
          if (!samples || samples.length === 0) break;
          const buf = ctx.createBuffer(1, samples.length, sampleRate);
          buf.copyToChannel(samples, 0);
          const node = ctx.createBufferSource();
          node.buffer = buf;
          node.playbackRate.value = playbackRate;
          node.connect(gain);

          const startTime = Math.max(ctx.currentTime + 0.02, nextPlayTime);
          const entry = { node, samples: samples.length, startTime, rate: playbackRate };
          activeNodes.push(entry);
          node.onended = () => {
            const idx = activeNodes.indexOf(entry);
            if (idx !== -1) activeNodes.splice(idx, 1);
            completedSamples += entry.samples;
            if (!stopped) {
              pumpScheduler();
              syncLiveUI();
              checkDrained();
            }
          };
          node.start(startTime);
          nextPlayTime = startTime + (samples.length / sampleRate) / playbackRate;
        }
        checkDrained();
      }

      async function startStream(jobId) {
        syncLiveUI();
        let carryByte = null;
        try {
          const res = await fetch(`/api/jobs/${jobId}/stream`, { signal: abortCtrl.signal });
          if (!res.ok || !res.body) {
            streamEnded = true;
            pumpScheduler();
            return;
          }
          const reader = res.body.getReader();
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            if (!value || value.length === 0 || stopped) continue;

            let bytes = value;
            if (carryByte !== null) {
              const joined = new Uint8Array(value.length + 1);
              joined[0] = carryByte;
              joined.set(value, 1);
              bytes = joined;
              carryByte = null;
            }
            const usableBytes = bytes.length & ~1;
            if (bytes.length > usableBytes) {
              carryByte = bytes[usableBytes];
            }
            if (usableBytes <= 0) continue;

            const sampleCount = usableBytes >> 1;
            const view = new DataView(bytes.buffer, bytes.byteOffset, usableBytes);
            const floats = new Float32Array(sampleCount);
            for (let i = 0; i < sampleCount; i++) {
              floats[i] = view.getInt16(i * 2, true) / 32768;
            }
            pendingQueue.push(floats);
            pendingSamplesTotal += sampleCount;
            receivedSamples += sampleCount;
            pumpScheduler();
            syncLiveUI();
          }
        } catch (err) {
          if (err?.name !== "AbortError") {
            console.warn("Live PCM stream ended early:", err);
          }
        } finally {
          streamEnded = true;
          pumpScheduler();
          syncLiveUI();
          checkDrained();
        }
      }

      function pause() {
        if (stopped || isPaused) return;
        isPaused = true;
        ctx.suspend().catch(() => {});
        syncLiveUI();
      }

      function resume() {
        if (stopped || !isPaused) return;
        isPaused = false;
        ctx.resume().then(() => {
          if (!stopped) {
            pumpScheduler();
            syncLiveUI();
          }
        }).catch(() => {});
        syncLiveUI();
      }

      function stop() {
        if (stopped) return;
        stopped = true;
        clearInterval(uiTimer);
        abortCtrl.abort();
        for (const entry of activeNodes) {
          try {
            entry.node.onended = null;
            entry.node.stop();
          } catch {}
        }
        activeNodes.length = 0;
        pendingQueue.length = 0;
        pendingSamplesTotal = 0;
        if (ctx.state !== "closed") {
          ctx.close().catch(() => {});
        }
        playerBox.classList.remove("is-playing");
        updateLiveBadge(null);
      }

      return {
        startStream,
        pause,
        resume,
        togglePause: () => (isPaused ? resume() : pause()),
        stop,
        isActive: () => !stopped,
        isPaused: () => isPaused,
        isDrained: () => drainedNotified,
        setMuted: (muted) => { gain.gain.value = muted ? 0 : 1; },
        setRate: (rate) => { playbackRate = rate || 1; },
      };
    }

    function stopActiveLiveStreamer() {
      if (activeLiveStreamer) {
        activeLiveStreamer.stop();
        activeLiveStreamer = null;
      }
      finalJobForLive = null;
      if (mainPlayerSeek) mainPlayerSeek.disabled = false;
      updateLiveBadge(null);
    }

    function completeLivePlaybackHandoff(job, autoplayFromSec = null) {
      const wasPaused = activeLiveStreamer?.isPaused?.() ?? false;
      stopActiveLiveStreamer();
      setDownloadEnabled(true, job.download_url, job.filename);
      resultTitle.textContent = job.filename;
      resultMeta.textContent = `${job.duration_s}s audio · in ${job.elapsed_s}s`;
      mainPlayerCtrl?.syncPlayButton();
      mainPlayerCtrl?.syncProgress();

      if (typeof autoplayFromSec === "number") {
        const jumpTo = () => {
          const dur = Number.isFinite(audioPlayer.duration) && audioPlayer.duration > 0 ? audioPlayer.duration : job.duration_s;
          audioPlayer.currentTime = Math.min(dur || 0, Math.max(0, autoplayFromSec));
          if (!wasPaused) audioPlayer.play().catch(() => {});
        };
        if (audioPlayer.readyState >= 1) jumpTo();
        else audioPlayer.addEventListener("loadedmetadata", jumpTo, { once: true });
      }
    }

    const mainPlayerCtrl = wireCustomAudioPlayer({
      audioEl: audioPlayer,
      playBtn: mainPlayerPlayBtn,
      timeEl: mainPlayerTime,
      seekEl: mainPlayerSeek,
      speedBtn: mainPlayerSpeedBtn,
      muteBtn: mainPlayerMuteBtn,
      containerEl: playerBox,
      onBeforePlay: () => {
        clonePreviewAudio?.pause();
        stopPreviewAudio();
      },
      liveBridge: {
        isActive: () => Boolean(activeLiveStreamer?.isActive()),
        togglePause: () => activeLiveStreamer?.togglePause(),
        setRate: (r) => activeLiveStreamer?.setRate(r),
        setMuted: (m) => activeLiveStreamer?.setMuted(m),
        onSeekFraction: (frac) => {
          if (!finalJobForLive) return;
          const dur = Number(finalJobForLive.duration_s) || audioPlayer.duration || 0;
          completeLivePlaybackHandoff(finalJobForLive, dur * frac);
        },
      },
    });

    wireCustomAudioPlayer({
      audioEl: clonePreviewAudio,
      playBtn: clonePlayBtn,
      timeEl: clonePlayerTime,
      seekEl: clonePlayerSeek,
      containerEl: clonePlayerBar,
      onBeforePlay: () => {
        audioPlayer.pause();
        activeLiveStreamer?.pause();
      },
    });

    toggleTakesBtn?.addEventListener("click", () => {
      const collapsed = historyWrap.classList.toggle("is-collapsed");
      toggleTakesBtn.setAttribute("aria-expanded", String(!collapsed));
      toggleTakesBtn.textContent = collapsed ? "Show" : "Hide";
    });

    const takeRows = new Map();

    function updateTakesCount() {
      takesCount = takeRows.size;
      takesBadge.textContent = String(takesCount);
      if (desktopTakesCount) desktopTakesCount.textContent = String(takesCount);
      historyWrap.classList.toggle("hidden", takesCount === 0);
      if (takesCount > 0) takesEmpty.classList.remove("is-empty");
    }

    function takeMeta(item) {
      const bits = [`${item.duration_s ?? "?"}s audio`];
      if (item.voice) bits.push(item.voice);
      if (item.elapsed_s != null) bits.push(`in ${item.elapsed_s}s`);
      return bits.join(" · ");
    }

    function addHistoryItem(item, { prepend = true } = {}) {
      if (takeRows.has(item.filename)) return;

      const row = document.createElement("div");
      row.className = "history-item";

      const info = document.createElement("div");
      info.className = "history-meta";
      const nameEl = document.createElement("div");
      nameEl.className = "history-name";
      nameEl.textContent = item.filename;
      const metaEl = document.createElement("div");
      metaEl.className = "muted tabular";
      metaEl.textContent = takeMeta(item);
      info.append(nameEl, metaEl);
      if (item.text_preview) {
        const textEl = document.createElement("div");
        textEl.className = "history-text";
        textEl.textContent = item.text_preview;
        info.append(textEl);
      }

      const controls = document.createElement("div");
      controls.className = "history-actions";

      const playBtn = document.createElement("button");
      playBtn.type = "button";
      playBtn.className = "btn";
      playBtn.textContent = "Play";
      playBtn.addEventListener("click", () => {
        stopActiveLiveStreamer();
        audioPlayer.src = item.audio_url;
        setDownloadEnabled(true, item.download_url, item.filename);
        resultTitle.textContent = item.filename;
        resultMeta.textContent = takeMeta(item);
        playerBox.classList.remove("hidden");
        for (const r of takeRows.values()) r.dataset.current = "false";
        row.dataset.current = "true";
        clonePreviewAudio?.pause();
        stopPreviewAudio();
        audioPlayer.play().catch(() => {});
      });

      const dl = document.createElement("a");
      dl.className = "btn-link primary";
      dl.href = item.download_url;
      dl.download = item.filename;
      dl.textContent = "Download";

      // Two-step delete: first click arms it, second click within 3 s confirms.
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn";
      delBtn.textContent = "Delete";
      delBtn.setAttribute("aria-label", `Delete ${item.filename}`);
      let armTimer = null;
      delBtn.addEventListener("click", async () => {
        if (!delBtn.classList.contains("danger")) {
          delBtn.classList.add("danger");
          delBtn.textContent = "Sure?";
          armTimer = setTimeout(() => {
            delBtn.classList.remove("danger");
            delBtn.textContent = "Delete";
          }, 3000);
          return;
        }
        clearTimeout(armTimer);
        delBtn.disabled = true;
        try {
          const res = await fetch(`/api/takes/${encodeURIComponent(item.filename)}`, { method: "DELETE" });
          if (!res.ok && res.status !== 404) throw new Error((await res.json().catch(() => ({}))).error || `HTTP ${res.status}`);
          row.remove();
          takeRows.delete(item.filename);
          updateTakesCount();
          if (!takeRows.size && !currentJobId) {
            playerBox.classList.add("hidden");
            takesEmpty.classList.add("is-empty");
          }
        } catch (err) {
          delBtn.disabled = false;
          delBtn.classList.remove("danger");
          delBtn.textContent = "Delete";
          showAlert(mainAlert, `Could not delete: ${err.message}`);
        }
      });

      controls.append(playBtn, dl, delBtn);
      row.append(info, controls);
      if (prepend) historyList.prepend(row);
      else historyList.append(row);
      takeRows.set(item.filename, row);
      updateTakesCount();
    }

    async function loadSavedTakes() {
      try {
        const res = await fetch("/api/takes");
        if (!res.ok) return;
        const data = await res.json();
        for (const take of data.takes || []) addHistoryItem(take, { prepend: false });
      } catch { /* the list is a convenience; the studio still works without it */ }
    }

    function setProgressUI(visible, pct, statusText) {
      for (const box of [progressBox, mobileProgressBox]) {
        box.classList.toggle("hidden", !visible);
      }
      genProgress.value = pct;
      mobileGenProgress.value = pct;
      genStatus.textContent = statusText;
      mobileGenStatus.textContent = statusText;
    }

    let currentJobId = null;
    let cancelRequested = false;
    let pollSleepController = null;

    function setGeneratingState(isRunning) {
      for (const btn of [generateBtn, mobileGenerateBtn]) {
        btn.disabled = isRunning;
        btn.innerHTML = isRunning
          ? `<span class="btn-spinner" aria-hidden="true"></span><span>Synthesizing...</span>`
          : `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 10v3"/><path d="M6 6v11"/><path d="M10 3v18"/><path d="M14 8v7"/><path d="M18 5v13"/><path d="M22 10v3"/></svg><span>Generate Audio</span>`;
      }
      for (const stopBtn of [stopGenerateBtn, mobileStopBtn]) {
        if (!stopBtn) continue;
        stopBtn.classList.toggle("hidden", !isRunning);
        stopBtn.disabled = false;
        const label = stopBtn.querySelector("span");
        if (label) label.textContent = "Stop";
      }
    }

    async function requestCancelGeneration() {
      cancelRequested = true;
      stopActiveLiveStreamer();
      for (const stopBtn of [stopGenerateBtn, mobileStopBtn]) {
        if (!stopBtn) continue;
        stopBtn.disabled = true;
        const label = stopBtn.querySelector("span");
        if (label) label.textContent = "Stopping...";
      }
      setProgressUI(true, genProgress.value || 0, "Stopping generation...");
      if (currentJobId) {
        try {
          await fetch(`/api/jobs/${currentJobId}/cancel`, { method: "POST" });
        } catch {
          // Polling loop will still surface status changes
        }
      }
      pollSleepController?.abort();
    }

    stopGenerateBtn?.addEventListener("click", requestCancelGeneration);
    mobileStopBtn?.addEventListener("click", requestCancelGeneration);

    async function runGenerate() {
      hideAlert(mainAlert);
      if (!activeUrl) {
        showAlert(mainAlert, "Connect to a server first: open Settings / Connect and paste your server URL and access token.");
        settingsDialog.showModal();
        return;
      }
      const text = scriptInput.value.trim();
      if (!text) {
        showAlert(mainAlert, "Please enter a script to synthesize.");
        if (window.innerWidth < 900) setMobileTab("script");
        scriptInput.focus();
        return;
      }

      cancelRequested = false;
      currentJobId = null;
      stopActiveLiveStreamer();
      audioPlayer.pause();
      clonePreviewAudio?.pause();
      stopPreviewAudio();

      // Create Web Audio context synchronously inside user click so live playback is never blocked.
      activeLiveStreamer = createLivePcmStreamer({
        sampleRate: 24000,
        initialRate: mainPlayerCtrl?.getRate?.() || 1,
        initialMuted: mainPlayerCtrl?.isMuted?.() || false,
        onFinishedDraining: () => {
          if (finalJobForLive) {
            completeLivePlaybackHandoff(finalJobForLive, null);
          } else {
            pollSleepController?.abort();
          }
        },
      });

      takesEmpty.classList.remove("is-empty");
      playerBox.classList.remove("hidden");
      resultTitle.textContent = "Live Audio Stream";
      resultMeta.textContent = "Generating & playing live in real time · Click Pause anytime";
      setDownloadEnabled(false);
      if (mainPlayerSeek) {
        mainPlayerSeek.value = "0";
        mainPlayerSeek.disabled = true;
        syncSliderFill(mainPlayerSeek);
      }
      if (window.innerWidth < 900) setMobileTab("takes");

      setGeneratingState(true);
      setProgressUI(true, 0, "Starting live audio stream...");

      const seedVal = seedInput.value.trim();
      const payload = {
        url: activeUrl,
        api_key: activeKey,
        text,
        voice: voiceSelect.value,
        lang: langSelect.value,
        temperature: Number(tempRange.value),
        top_p: Number(toppRange.value),
        repetition_penalty: Number(repRange.value),
        pause_ms: Number(pauseRange.value),
        max_chars: Number(maxCharsInput.value) || 1200,
        normalize: normalizeCheck.checked,
        seed: seedVal === "" ? null : Number(seedVal),
      };

      try {
        const res = await fetch("/api/generate", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const startData = await res.json();
        if (!res.ok) throw new Error(startData.error || "Failed to start job");

        currentJobId = startData.job_id;
        if (cancelRequested) {
          await fetch(`/api/jobs/${currentJobId}/cancel`, { method: "POST" }).catch(() => {});
        } else {
          activeLiveStreamer?.startStream(currentJobId);
        }

        while (true) {
          pollSleepController = new AbortController();
          await new Promise((resolve) => {
            const tid = setTimeout(resolve, cancelRequested ? 300 : 700);
            pollSleepController.signal.addEventListener("abort", () => {
              clearTimeout(tid);
              resolve();
            }, { once: true });
          });

          const jr = await fetch(`/api/jobs/${currentJobId}`);
          if (!jr.ok) {
            throw new Error(jr.status === 404
              ? "The studio server restarted and lost this job. Please generate again."
              : `Studio server error (HTTP ${jr.status}).`);
          }
          const job = await jr.json();
          const total = Math.max(1, job.total_chunks || 1);
          const done = job.done_chunks || 0;
          const pct = Math.round((done / total) * 100);

          if (job.status === "cancelled") {
            stopActiveLiveStreamer();
            setDownloadEnabled(false);
            resultTitle.textContent = "Generation Stopped";
            resultMeta.textContent = `Stopped (${done}/${total} chunks completed)`;
            if (!takesCount) {
              playerBox.classList.add("hidden");
              takesEmpty.classList.add("is-empty");
            }
            setProgressUI(true, pct, `Stopped (${done}/${total} chunks completed)`);
            break;
          }
          if (job.status === "done") {
            setProgressUI(true, 100, `Done in ${job.elapsed_s}s`);
            takesEmpty.classList.remove("is-empty");
            playerBox.classList.remove("hidden");
            audioPlayer.src = job.audio_url;
            setDownloadEnabled(true, job.download_url, job.filename);
            resultTitle.textContent = job.filename;
            addHistoryItem({ ...job, voice: job.voice || voiceSelect.value, text_preview: text.replace(/\s+/g, " ").slice(0, 160) });

            if (activeLiveStreamer?.isActive() && !activeLiveStreamer.isDrained()) {
              finalJobForLive = job;
              if (mainPlayerSeek) mainPlayerSeek.disabled = false;
              resultMeta.textContent = `${job.duration_s}s WAV ready to download · Playing live tail...`;
            } else {
              completeLivePlaybackHandoff(job, null);
            }
            break;
          }
          if (job.status === "error") {
            throw new Error(job.error || "Generation failed");
          }

          setProgressUI(
            true,
            pct,
            cancelRequested
              ? `Stopping after chunk ${Math.min(done + 1, total)} of ${total}...`
              : `Streaming live · Chunk ${Math.min(done + 1, total)} of ${total}...`
          );
        }
      } catch (err) {
        stopActiveLiveStreamer();
        setDownloadEnabled(false);
        showAlert(mainAlert, err.message);
        setProgressUI(false, 0, "");
        if (!takesCount) {
          playerBox.classList.add("hidden");
          takesEmpty.classList.add("is-empty");
        }
      } finally {
        currentJobId = null;
        pollSleepController = null;
        setGeneratingState(false);
      }
    }

    generateBtn.addEventListener("click", runGenerate);
    mobileGenerateBtn.addEventListener("click", runGenerate);

    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !document.querySelector("dialog[open]")) {
        e.preventDefault();
        if (!generateBtn.disabled) runGenerate();
      }
    });

    window.addEventListener("beforeunload", (e) => {
      if (currentJobId) {
        e.preventDefault();
        e.returnValue = "";
      }
    });

    for (const a of document.querySelectorAll("[data-facebook-link]")) a.href = FACEBOOK_URL;

    syncSliderLabels();
    updateStats();
    syncEmptyState();
    loadSavedTakes();
    if (activeUrl) {
      connectToServer(activeUrl, activeKey, true);
    }
