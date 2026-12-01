(() => {
  "use strict";

  const BRIDGE_BASE = "http://127.0.0.1:8765";
  const STORAGE_KEYS = {
    notes: "jarvis_notes_v1",
    todos: "jarvis_todos_v1",
    logs: "jarvis_logs_v1",
    weatherCity: "jarvis_city_v1",
  };

  const WEBSITE_SHORTCUTS = {
    youtube: "https://www.youtube.com",
    gmail: "https://mail.google.com",
    github: "https://github.com",
    whatsapp: "https://web.whatsapp.com",
    "whatsapp web": "https://web.whatsapp.com",
    instagram: "https://www.instagram.com",
    linkedin: "https://www.linkedin.com",
    maps: "https://maps.google.com",
    google: "https://www.google.com",
    wikipedia: "https://en.wikipedia.org",
    reddit: "https://www.reddit.com",
    chatgpt: "https://chatgpt.com",
    netflix: "https://www.netflix.com",
    spotify: "https://open.spotify.com",
  };

  const JOKES = [
    "Why do programmers prefer dark mode? Because light attracts bugs.",
    "I told my laptop a joke about UDP, but I am not sure if it got it.",
    "Why did the SQL query break up with the table? There was no relationship.",
    "Hardware is the part of a computer you can kick; software is the part you can only yell at.",
  ];

  const NUMBER_WORDS = {
    zero: 0, one: 1, two: 2, three: 3, four: 4, five: 5, six: 6, seven: 7,
    eight: 8, nine: 9, ten: 10, eleven: 11, twelve: 12, thirteen: 13,
    fourteen: 14, fifteen: 15, sixteen: 16, seventeen: 17, eighteen: 18,
    nineteen: 19, twenty: 20, thirty: 30, forty: 40, fifty: 50, sixty: 60,
    seventy: 70, eighty: 80, ninety: 90, hundred: 100,
  };

  const state = {
    hudState: "standby", // standby | listening | thinking | speaking | muted
    bridgeOnline: false,
    bridgeVoiceActive: false,
    lastBridgeTurnSeq: 0,
    ttsEnabled: true,
    convoMode: true,
    wakeMode: false,
    muted: false,
    lastVoiceSession: false,
    isSpeaking: false,
    lastReply: "",
    pendingConfirm: null,
    activeTab: "notes",
    history: [],
    historyIdx: -1,
    timers: [],
    notes: loadJson(STORAGE_KEYS.notes, []),
    todos: loadJson(STORAGE_KEYS.todos, []),
    logs: loadJson(STORAGE_KEYS.logs, []),
    audioLevel: 0,
    speechPulse: 0,
  };

  // DOM helpers
  const $ = (id) => document.getElementById(id);
  const el = {
    body: document.body,
    bridgePill: $("bridgePill"),
    bridgeDot: $("bridgeDot"),
    bridgeLabel: $("bridgeLabel"),
    bridgeHint: $("bridgeHint"),
    networkDot: $("networkDot"),
    networkLabel: $("networkLabel"),
    hudClock: $("hudClock"),
    hudDate: $("hudDate"),
    ttsToggleBtn: $("ttsToggleBtn"),
    convoToggleBtn: $("convoToggleBtn"),
    wakeToggleBtn: $("wakeToggleBtn"),
    muteBtn: $("muteBtn"),
    bridgeHelpBtn: $("bridgeHelpBtn"),
    reconnectBridgeBtn: $("reconnectBridgeBtn"),
    sysSourceTag: $("sysSourceTag"),
    metricCpu: $("metricCpu"),
    metricRam: $("metricRam"),
    metricBattery: $("metricBattery"),
    metricPlatform: $("metricPlatform"),
    stateBadge: $("stateBadge"),
    confidenceReadout: $("confidenceReadout"),
    reactorBtn: $("reactorBtn"),
    reactorCanvas: $("reactorCanvas"),
    reactorLabel: $("reactorLabel"),
    heardText: $("heardText"),
    replyText: $("replyText"),
    actionLinkBar: $("actionLinkBar"),
    confirmBar: $("confirmBar"),
    confirmMsg: $("confirmMsg"),
    confirmYesBtn: $("confirmYesBtn"),
    confirmNoBtn: $("confirmNoBtn"),
    commandForm: $("commandForm"),
    commandInput: $("commandInput"),
    micBtn: $("micBtn"),
    timerList: $("timerList"),
    timerCount: $("timerCount"),
    tabNotesBtn: $("tabNotesBtn"),
    tabTodosBtn: $("tabTodosBtn"),
    clearTabBtn: $("clearTabBtn"),
    quickItemForm: $("quickItemForm"),
    quickItemInput: $("quickItemInput"),
    notesList: $("notesList"),
    todosList: $("todosList"),
    logFeed: $("logFeed"),
    clearLogBtn: $("clearLogBtn"),
    bridgeModal: $("bridgeModal"),
    closeModalBtn: $("closeModalBtn"),
    modalScanBtn: $("modalScanBtn"),
  };

  function loadJson(key, fallback) {
    try {
      const raw = localStorage.getItem(key);
      return raw ? JSON.parse(raw) : fallback;
    } catch {
      return fallback;
    }
  }

  function saveJson(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
    } catch {
      // Ignore storage quota errors in private browsing.
    }
  }

  function setHudState(nextState, labelOverride = null) {
    state.hudState = nextState;
    el.body.dataset.state = nextState;
    const labels = {
      standby: state.wakeMode ? 'WAKE LISTENING ("JARVIS")' : "STANDBY // READY",
      listening: "LISTENING // SPEAK NOW",
      thinking: "PROCESSING INTENT...",
      speaking: "SPEAKING REPLY...",
      muted: "PRIVACY MUTED // MIC OFF",
    };
    el.stateBadge.textContent = labelOverride || labels[nextState] || "STANDBY";
    const reactorLabels = {
      standby: state.wakeMode ? "WAKE ACTIVE" : "TAP TO SPEAK",
      listening: "LISTENING...",
      thinking: "THINKING...",
      speaking: "JARVIS",
      muted: "MIC MUTED",
    };
    el.reactorLabel.textContent = reactorLabels[nextState] || "TAP TO SPEAK";
  }

  // CLOCK & NETWORK TELEMETRY
  function updateClock() {
    const now = new Date();
    el.hudClock.textContent = now.toLocaleTimeString([], { hour12: false });
    el.hudDate.textContent = now.toLocaleDateString([], {
      weekday: "short",
      month: "short",
      day: "numeric",
    });
  }

  function updateNetworkTelemetry() {
    const online = navigator.onLine;
    el.networkDot.className = `status-dot ${online ? "online" : "offline"}`;
    el.networkLabel.textContent = online ? "NET ONLINE" : "OFFLINE";
  }

  async function refreshBrowserTelemetry() {
    if (state.bridgeOnline) return;
    el.sysSourceTag.textContent = "WEB API";
    el.metricCpu.textContent = navigator.hardwareConcurrency
      ? `${navigator.hardwareConcurrency} THREADS`
      : "N/A";
    el.metricRam.textContent = navigator.deviceMemory
      ? `${navigator.deviceMemory} GB`
      : "SANDBOXED";
    el.metricPlatform.textContent = (navigator.platform || "WINDOWS").toUpperCase();

    if (navigator.getBattery) {
      try {
        const bat = await navigator.getBattery();
        const pct = Math.round(bat.level * 100);
        el.metricBattery.textContent = `${pct}% ${bat.charging ? "CHG" : "BAT"}`;
      } catch {
        el.metricBattery.textContent = "UNAVAILABLE";
      }
    } else {
      el.metricBattery.textContent = "UNAVAILABLE";
    }
  }

  // WINDOWS LOCAL BRIDGE CONNECTION (OPTIONAL)
  async function checkBridge() {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 1400);
    try {
      const res = await fetch(`${BRIDGE_BASE}/api/status`, {
        signal: controller.signal,
      });
      if (!res.ok) throw new Error("Bridge status failed");
      const data = await res.json();
      state.bridgeOnline = true;
      state.bridgeVoiceActive = Boolean(data.voice_active);
      el.bridgeDot.className = "status-dot online";
      el.bridgeLabel.textContent = state.bridgeVoiceActive
        ? "WINDOWS BRIDGE + MIC LIVE"
        : "WINDOWS BRIDGE LIVE";
      el.bridgeHint.textContent = state.bridgeVoiceActive
        ? 'Offline Vosk wake word "Jarvis" & mic bridge active.'
        : data.model_ready
          ? `Connected to Python backend (${data.mode || "ready"}).`
          : 'Bridge online. Run "python main.py --setup-model" for offline mic.';

      if (data.telemetry) {
        el.sysSourceTag.textContent = "WINDOWS OS";
        el.metricCpu.textContent = data.telemetry.cpu || el.metricCpu.textContent;
        el.metricRam.textContent = data.telemetry.ram || el.metricRam.textContent;
        el.metricBattery.textContent = data.telemetry.battery || el.metricBattery.textContent;
        el.metricPlatform.textContent = data.telemetry.os || "WINDOWS";
      }

      if (data.last_turn && data.last_turn.seq > state.lastBridgeTurnSeq) {
        if (state.lastBridgeTurnSeq > 0 && data.last_turn.heard) {
          el.heardText.textContent = data.last_turn.heard;
          const links = data.last_turn.url ? [{ label: "Open Link", url: data.last_turn.url }] : [];
          showReply(
            data.last_turn.reply,
            data.last_turn.intent || "voice",
            data.last_turn.confidence ?? 0.9,
            "Windows Voice",
            links
          );
          appendLog(
            data.last_turn.heard,
            data.last_turn.intent || "voice",
            data.last_turn.confidence ?? 0.9,
            data.last_turn.reply,
            "Windows Voice"
          );
        }
        state.lastBridgeTurnSeq = data.last_turn.seq;
      }
      return true;
    } catch {
      state.bridgeOnline = false;
      state.bridgeVoiceActive = false;
      el.bridgeDot.className = "status-dot";
      el.bridgeLabel.textContent = "BROWSER MODE";
      el.bridgeHint.textContent = "Local Python bridge offline (Browser Mode active).";
      refreshBrowserTelemetry();
      return false;
    } finally {
      clearTimeout(timer);
    }
  }

  // TEXT-TO-SPEECH & CHIMES
  let audioCtx = null;
  function getAudioContext() {
    if (!audioCtx) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (Ctx) audioCtx = new Ctx();
    }
    if (audioCtx && audioCtx.state === "suspended") {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  function playChime(freq = 880, duration = 0.14) {
    try {
      const ctx = getAudioContext();
      if (!ctx) return;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, ctx.currentTime);
      osc.frequency.exponentialRampToValueAtTime(freq * 1.25, ctx.currentTime + duration);
      gain.gain.setValueAtTime(0.08, ctx.currentTime);
      gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + duration);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + duration);
    } catch {
      // Ignore Web Audio blocks before first user gesture.
    }
  }

  function stopSpeaking() {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    state.isSpeaking = false;
    state.speechPulse = 0;
    if (!state.muted && state.hudState === "speaking") {
      setHudState("standby");
    }
  }

  function scheduleConvoFollowUp() {
    if (state.muted || !state.lastVoiceSession) return;
    if (state.convoMode && !state.wakeMode) {
      setTimeout(() => {
        if (!state.muted && !state.isSpeaking && state.convoMode && state.hudState === "standby") {
          startListening(false);
        }
      }, 280);
    } else if (state.wakeMode && !state.muted) {
      startListening(true);
    }
  }

  function speak(text, allowFollowUp = false) {
    state.lastReply = text;
    if (!state.ttsEnabled || !("speechSynthesis" in window)) {
      if (allowFollowUp) scheduleConvoFollowUp();
      return;
    }
    try {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.rate = 1.03;
      utter.pitch = 0.95;
      utter.onstart = () => {
        state.isSpeaking = true;
        state.speechPulse = 1;
        if (!state.muted) setHudState("speaking");
      };
      utter.onend = () => {
        state.isSpeaking = false;
        state.speechPulse = 0;
        if (!state.muted && state.hudState === "speaking") {
          setHudState("standby");
        }
        if (allowFollowUp) scheduleConvoFollowUp();
      };
      utter.onerror = () => {
        state.isSpeaking = false;
        state.speechPulse = 0;
        if (!state.muted) setHudState("standby");
      };
      window.speechSynthesis.speak(utter);
    } catch {
      state.isSpeaking = false;
      state.speechPulse = 0;
    }
  }

  // SAFE MATH PARSER (NO eval)
  function replaceSpokenNumbers(input) {
    let text = input.toLowerCase();
    text = text
      .replace(/\bmultiplied by\b|\btimes\b|\bx\b/g, "*")
      .replace(/\bdivided by\b|\bover\b/g, "/")
      .replace(/\bplus\b|\badd\b/g, "+")
      .replace(/\bminus\b|\bsubtract\b/g, "-")
      .replace(/\bto the power of\b|\bpower\b/g, "^")
      .replace(/\bmodulo\b|\bmod\b/g, "%");

    return text.replace(/\b[a-z]+\b/g, (word) =>
      Object.prototype.hasOwnProperty.call(NUMBER_WORDS, word)
        ? String(NUMBER_WORDS[word])
        : word
    );
  }

  function evaluateSafeMath(exprRaw) {
    let expr = replaceSpokenNumbers(exprRaw)
      .replace(/what is|calculate|compute|solve|equals|\?/gi, "")
      .trim();
    const sqrtMatch = expr.match(/square root of\s*(-?\d+(?:\.\d+)?)/i);
    if (sqrtMatch) {
      const val = Number(sqrtMatch[1]);
      return val >= 0 ? Math.sqrt(val) : null;
    }
    if (!/^[0-9+\-*/%^().\s]+$/.test(expr) || !/\d/.test(expr)) {
      return null;
    }
    const tokens = expr.match(/\d+(?:\.\d+)?|[+\-*/%^()]/g);
    if (!tokens) return null;

    let pos = 0;
    function peek() {
      return tokens[pos];
    }
    function consume() {
      return tokens[pos++];
    }
    function parseExpression() {
      let left = parseTerm();
      while (peek() === "+" || peek() === "-") {
        const op = consume();
        const right = parseTerm();
        left = op === "+" ? left + right : left - right;
      }
      return left;
    }
    function parseTerm() {
      let left = parsePower();
      while (peek() === "*" || peek() === "/" || peek() === "%") {
        const op = consume();
        const right = parsePower();
        if (op === "*") left *= right;
        else if (op === "/") {
          if (right === 0) throw new Error("Division by zero");
          left /= right;
        } else {
          left %= right;
        }
      }
      return left;
    }
    function parsePower() {
      let base = parseUnary();
      if (peek() === "^") {
        consume();
        base = Math.pow(base, parsePower());
      }
      return base;
    }
    function parseUnary() {
      if (peek() === "-") {
        consume();
        return -parseUnary();
      }
      if (peek() === "+") {
        consume();
        return parseUnary();
      }
      return parsePrimary();
    }
    function parsePrimary() {
      const tok = peek();
      if (tok === "(") {
        consume();
        const val = parseExpression();
        if (consume() !== ")") throw new Error("Mismatched parentheses");
        return val;
      }
      if (tok && /^\d+(?:\.\d+)?$/.test(tok)) {
        consume();
        return Number(tok);
      }
      throw new Error("Invalid expression");
    }

    const result = parseExpression();
    if (pos !== tokens.length || !Number.isFinite(result)) return null;
    return Math.round(result * 1_000_000) / 1_000_000;
  }

  // UNIT CONVERSION
  function convertUnits(text) {
    const m = text.match(
      /(\d+(?:\.\d+)?)\s*(km|kilometers?|miles?|mi|kg|kilograms?|lbs?|pounds?|c|celsius|f|fahrenheit|hours?|hrs?|minutes?|mins?|gb|mb)\s+(?:to|in|into)\s+(km|kilometers?|miles?|mi|kg|kilograms?|lbs?|pounds?|c|celsius|f|fahrenheit|hours?|hrs?|minutes?|mins?|gb|mb)\b/i
    );
    if (!m) return null;
    const val = Number(m[1]);
    const from = m[2].toLowerCase();
    const to = m[3].toLowerCase();

    const norm = (u) => {
      if (u.startsWith("km") || u.startsWith("kilometer")) return "km";
      if (u === "mi" || u.startsWith("mile")) return "miles";
      if (u.startsWith("kg") || u.startsWith("kilogram")) return "kg";
      if (u.startsWith("lb") || u.startsWith("pound")) return "lbs";
      if (u === "c" || u.startsWith("celsius")) return "C";
      if (u === "f" || u.startsWith("fahrenheit")) return "F";
      if (u.startsWith("h")) return "hours";
      if (u.startsWith("m") && u !== "mb") return "minutes";
      return u.toUpperCase();
    };
    const f = norm(from);
    const t = norm(to);

    const rules = {
      "km->miles": val * 0.621371,
      "miles->km": val / 0.621371,
      "kg->lbs": val * 2.20462,
      "lbs->kg": val / 2.20462,
      "C->F": (val * 9) / 5 + 32,
      "F->C": ((val - 32) * 5) / 9,
      "hours->minutes": val * 60,
      "minutes->hours": val / 60,
      "GB->MB": val * 1024,
      "MB->GB": val / 1024,
    };
    const key = `${f}->${t}`;
    if (!Object.prototype.hasOwnProperty.call(rules, key)) return null;
    const out = Math.round(rules[key] * 100) / 100;
    return `${val} ${f} equals ${out} ${t}.`;
  }

  // TIMERS, NOTES, TODOS, LOGS
  function parseDurationSeconds(text) {
    const m = text.match(/(\d+(?:\.\d+)?)\s*(seconds?|secs?|s|minutes?|mins?|m|hours?|hrs?|h)\b/i);
    if (!m) return null;
    const n = Number(m[1]);
    const unit = m[2].toLowerCase();
    if (unit.startsWith("h")) return Math.round(n * 3600);
    if (unit.startsWith("m")) return Math.round(n * 60);
    return Math.round(n);
  }

  function addTimer(seconds, label) {
    const id = Date.now() + Math.random();
    const timer = {
      id,
      label: label || "Timer",
      totalSeconds: seconds,
      endsAt: Date.now() + seconds * 1000,
    };
    state.timers.push(timer);
    renderTimers();
  }

  function formatCountdown(sec) {
    const s = Math.max(0, Math.ceil(sec));
    const hrs = Math.floor(s / 3600);
    const mins = Math.floor((s % 3600) / 60);
    const rem = s % 60;
    if (hrs > 0) {
      return `${String(hrs).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
    }
    return `${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
  }

  function tickTimers() {
    if (!state.timers.length) return;
    const now = Date.now();
    const remaining = [];
    for (const timer of state.timers) {
      const left = (timer.endsAt - now) / 1000;
      if (left <= 0) {
        playChime(1046, 0.35);
        setTimeout(() => playChime(1318, 0.35), 180);
        const msg = `${timer.label} complete!`;
        showReply(msg, "timer_alert", 1.0, "Browser");
        speak(msg);
      } else {
        remaining.push(timer);
      }
    }
    state.timers = remaining;
    renderTimers();
  }

  function renderTimers() {
    el.timerCount.textContent = `${state.timers.length} ACTIVE`;
    if (!state.timers.length) {
      el.timerList.innerHTML =
        '<div class="empty-state">No active timers. Try "start focus 25 minutes".</div>';
      return;
    }
    const now = Date.now();
    el.timerList.innerHTML = "";
    for (const timer of state.timers) {
      const left = Math.max(0, (timer.endsAt - now) / 1000);
      const row = document.createElement("div");
      row.className = "timer-item";

      const title = document.createElement("span");
      title.textContent = timer.label;

      const right = document.createElement("div");
      right.style.display = "flex";
      right.style.alignItems = "center";
      right.style.gap = "8px";

      const clock = document.createElement("span");
      clock.className = "timer-time";
      clock.textContent = formatCountdown(left);

      const cancelBtn = document.createElement("button");
      cancelBtn.className = "mini-btn";
      cancelBtn.type = "button";
      cancelBtn.textContent = "X";
      cancelBtn.addEventListener("click", () => {
        state.timers = state.timers.filter((t) => t.id !== timer.id);
        renderTimers();
      });

      right.append(clock, cancelBtn);
      row.append(title, right);
      el.timerList.appendChild(row);
    }
  }

  function renderNotesAndTodos() {
    el.notesList.innerHTML = "";
    if (!state.notes.length) {
      el.notesList.innerHTML = '<div class="empty-state">No notes saved yet.</div>';
    } else {
      for (const note of state.notes) {
        const row = document.createElement("div");
        row.className = "list-item";
        const txt = document.createElement("span");
        txt.textContent = note.text;
        const del = document.createElement("button");
        del.className = "mini-btn";
        del.type = "button";
        del.textContent = "X";
        del.addEventListener("click", () => {
          state.notes = state.notes.filter((n) => n.id !== note.id);
          saveJson(STORAGE_KEYS.notes, state.notes);
          renderNotesAndTodos();
        });
        row.append(txt, del);
        el.notesList.appendChild(row);
      }
    }

    el.todosList.innerHTML = "";
    if (!state.todos.length) {
      el.todosList.innerHTML = '<div class="empty-state">No to-do items yet.</div>';
    } else {
      state.todos.forEach((todo, index) => {
        const row = document.createElement("div");
        row.className = `list-item${todo.done ? " done" : ""}`;
        const txt = document.createElement("span");
        txt.textContent = `${index + 1}. ${todo.text}`;
        txt.style.cursor = "pointer";
        txt.addEventListener("click", () => {
          todo.done = !todo.done;
          saveJson(STORAGE_KEYS.todos, state.todos);
          renderNotesAndTodos();
        });
        const del = document.createElement("button");
        del.className = "mini-btn";
        del.type = "button";
        del.textContent = "X";
        del.addEventListener("click", () => {
          state.todos = state.todos.filter((t) => t.id !== todo.id);
          saveJson(STORAGE_KEYS.todos, state.todos);
          renderNotesAndTodos();
        });
        row.append(txt, del);
        el.todosList.appendChild(row);
      });
    }
  }

  function renderLogs() {
    el.logFeed.innerHTML = "";
    if (!state.logs.length) {
      el.logFeed.innerHTML = '<div class="empty-state">Awaiting first command...</div>';
      return;
    }
    for (const entry of state.logs.slice(0, 25)) {
      const box = document.createElement("div");
      box.className = "log-entry";

      const meta = document.createElement("div");
      meta.className = "log-meta";
      const leftSpan = document.createElement("span");
      leftSpan.textContent = `${entry.time} // ${entry.engine}`;
      const rightSpan = document.createElement("span");
      rightSpan.textContent = `${entry.intent} (${Math.round(entry.confidence * 100)}%)`;
      meta.append(leftSpan, rightSpan);

      const heard = document.createElement("div");
      heard.className = "log-heard";
      heard.textContent = `> ${entry.heard}`;

      const result = document.createElement("div");
      result.className = "log-result";
      result.textContent = entry.reply;

      box.append(meta, heard, result);
      el.logFeed.appendChild(box);
    }
  }

  function appendLog(heard, intent, confidence, reply, engine) {
    state.logs.unshift({
      time: new Date().toLocaleTimeString([], { hour12: false }),
      heard,
      intent,
      confidence,
      reply,
      engine,
    });
    state.logs = state.logs.slice(0, 40);
    saveJson(STORAGE_KEYS.logs, state.logs);
    renderLogs();
  }

  function showReply(reply, intent, confidence, engine, links = []) {
    el.replyText.textContent = reply;
    el.confidenceReadout.textContent = `INTENT: ${intent.toUpperCase()} | CONF: ${Math.round(
      confidence * 100
    )}%`;

    el.actionLinkBar.innerHTML = "";
    if (links.length) {
      for (const link of links) {
        const a = document.createElement("a");
        a.href = link.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = link.label;
        el.actionLinkBar.appendChild(a);
      }
      el.actionLinkBar.hidden = false;
    } else {
      el.actionLinkBar.hidden = true;
    }
  }

  function setConfirmation(pending) {
    state.pendingConfirm = pending;
    if (pending) {
      el.confirmMsg.textContent = pending.prompt;
      el.confirmBar.hidden = false;
    } else {
      el.confirmBar.hidden = true;
    }
  }

  // NATURAL COMMAND CLEANING
  function stripNaturalFiller(raw) {
    let text = raw.trim().replace(/[?!.]+$/, "").trim();
    for (let i = 0; i < 4; i++) {
      const next = text
        .replace(/^(hey\s+jarvis|ok\s+jarvis|okay\s+jarvis|jarvis|can\s+you|could\s+you|would\s+you|please|kindly)[,\s:]*/i, "")
        .replace(/[\s,]*(please|for\s+me|right\s+now|now)$/i, "")
        .replace(/[?!.]+$/, "")
        .trim();
      if (next === text) break;
      text = next;
    }
    return text;
  }

  function openExternalUrl(url, label) {
    const opened = window.open(url, "_blank", "noopener,noreferrer");
    const links = [{ label: `Open ${label}`, url }];
    if (!opened) {
      return {
        reply: `Pop-up blocked by browser — click "Open ${label}" below.`,
        links,
      };
    }
    return { reply: `Opening ${label}.`, links };
  }

  // ONLINE FREE APIS (WIKIPEDIA + OPEN-METEO)
  async function fetchWikipediaSummary(topic) {
    const clean = topic.trim().replace(/\s+/g, "_");
    const url = `https://en.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(clean)}`;
    const res = await fetch(url);
    if (!res.ok) throw new Error("Not found");
    const data = await res.json();
    if (!data.extract) throw new Error("Empty summary");
    const sentences = data.extract.split(/(?<=[.!?])\s+/).slice(0, 2).join(" ");
    return {
      reply: sentences,
      links: data.content_urls?.desktop?.page
        ? [{ label: `Read on Wikipedia`, url: data.content_urls.desktop.page }]
        : [],
    };
  }

  async function fetchWeather(cityQuery) {
    const city = (cityQuery || loadJson(STORAGE_KEYS.weatherCity, "New Delhi")).trim();
    saveJson(STORAGE_KEYS.weatherCity, city);
    const geoRes = await fetch(
      `https://geocoding-api.open-meteo.com/v1/search?name=${encodeURIComponent(city)}&count=1&language=en&format=json`
    );
    const geo = await geoRes.json();
    const place = geo.results && geo.results[0];
    if (!place) return `Could not find weather coordinates for "${city}".`;

    const wRes = await fetch(
      `https://api.open-meteo.com/v1/forecast?latitude=${place.latitude}&longitude=${place.longitude}&current=temperature_2m,relative_humidity_2m,wind_speed_10m`
    );
    const w = await wRes.json();
    const cur = w.current;
    if (!cur) return `Weather data unavailable for ${place.name}.`;
    return `${place.name}: ${cur.temperature_2m}°C, humidity ${cur.relative_humidity_2m}%, wind ${cur.wind_speed_10m} km/h.`;
  }

  // BROWSER-SIDE BRAIN (WHEN WINDOWS BRIDGE IS OFFLINE OR FOR WEB/INFO)
  async function executeBrowserCommand(cleaned) {
    const lower = cleaned.toLowerCase();

    // Small talk & meta
    if (/^(hi|hello|hey|good morning|good afternoon|good evening)\b/.test(lower)) {
      return { intent: "greeting", confidence: 0.98, reply: "Hello. Jarvis systems are online and ready." };
    }
    if (/how are you/.test(lower)) {
      return { intent: "smalltalk", confidence: 0.96, reply: "All subsystems nominal. Ready for your command." };
    }
    if (/thank(s| you)/.test(lower)) {
      return { intent: "smalltalk", confidence: 0.96, reply: "You are welcome." };
    }
    if (/^(help|what can you do)/.test(lower)) {
      return {
        intent: "help",
        confidence: 0.98,
        reply:
          "Try: open YouTube, search Python on YouTube, who is Alan Turing, weather in London, what is 25 times 14, start focus 25 minutes, take a note, or add todo.",
      };
    }
    if (/^repeat( that)?$/.test(lower)) {
      return {
        intent: "repeat",
        confidence: 0.96,
        reply: state.lastReply || "Nothing spoken yet.",
      };
    }
    if (/^(stop talking|quiet|silence)$/.test(lower)) {
      stopSpeaking();
      return { intent: "stop_tts", confidence: 0.98, reply: "Speech stopped.", silent: true };
    }
    if (/^(mute yourself|mute mic|privacy mute)$/.test(lower)) {
      setMuted(true);
      return { intent: "privacy_mute", confidence: 0.98, reply: "Microphone muted." };
    }
    if (/^clear log$/.test(lower)) {
      state.logs = [];
      saveJson(STORAGE_KEYS.logs, []);
      renderLogs();
      return { intent: "clear_log", confidence: 0.99, reply: "Execution log cleared." };
    }

    // Time & date
    if (/\b(what time|what's the time|tell me the time|current time|time is it)\b/.test(lower) || lower === "time") {
      return {
        intent: "time",
        confidence: 0.97,
        reply: `It is ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}.`,
      };
    }
    if (/\b(what('s| is) the date|tell me the date|today'?s date|what day)\b/.test(lower) || lower === "date") {
      return {
        intent: "date",
        confidence: 0.97,
        reply: `Today is ${new Date().toLocaleDateString([], {
          weekday: "long",
          year: "numeric",
          month: "long",
          day: "numeric",
        })}.`,
      };
    }

    // Jokes
    if (/\bjoke\b/.test(lower)) {
      const joke = JOKES[Math.floor(Math.random() * JOKES.length)];
      return { intent: "joke", confidence: 0.95, reply: joke };
    }

    // Timers / Focus / Reminders
    if (/focus|pomodoro/.test(lower)) {
      const secs = parseDurationSeconds(lower) || 25 * 60;
      addTimer(secs, "Focus Session");
      return {
        intent: "focus_mode",
        confidence: 0.95,
        reply: `Focus session started for ${formatCountdown(secs)}.`,
      };
    }
    const remindMatch = cleaned.match(/remind me in (.+?) to (.+)/i);
    if (remindMatch) {
      const secs = parseDurationSeconds(remindMatch[1]);
      if (secs) {
        addTimer(secs, `Reminder: ${remindMatch[2].trim()}`);
        return {
          intent: "reminder",
          confidence: 0.94,
          reply: `Reminder set in ${formatCountdown(secs)} to ${remindMatch[2].trim()}.`,
        };
      }
    }
    if (/\btimer\b/.test(lower)) {
      const secs = parseDurationSeconds(lower);
      if (secs) {
        addTimer(secs, "Timer");
        return {
          intent: "timer",
          confidence: 0.95,
          reply: `Timer started for ${formatCountdown(secs)}.`,
        };
      }
    }

    // Notes & To-Dos
    const noteMatch = cleaned.match(/^(?:take a note|note|remember)\s+(.+)/i);
    if (noteMatch) {
      const text = noteMatch[1].trim();
      state.notes.unshift({ id: Date.now(), text });
      saveJson(STORAGE_KEYS.notes, state.notes);
      renderNotesAndTodos();
      return { intent: "add_note", confidence: 0.95, reply: `Note saved: "${text}".` };
    }
    if (/read (?:my )?notes|list notes|show notes/.test(lower)) {
      if (!state.notes.length) {
        return { intent: "list_notes", confidence: 0.95, reply: "You have no saved notes." };
      }
      return {
        intent: "list_notes",
        confidence: 0.95,
        reply: `You have ${state.notes.length} note(s). Latest: "${state.notes[0].text}".`,
      };
    }
    const todoMatch = cleaned.match(/^(?:add to-?do|to-?do|add task)\s+(.+)/i);
    if (todoMatch) {
      const text = todoMatch[1].trim();
      state.todos.push({ id: Date.now(), text, done: false });
      saveJson(STORAGE_KEYS.todos, state.todos);
      renderNotesAndTodos();
      return { intent: "add_todo", confidence: 0.95, reply: `Added to-do: "${text}".` };
    }
    if (/list to-?dos|read to-?dos|show to-?dos/.test(lower)) {
      if (!state.todos.length) {
        return { intent: "list_todos", confidence: 0.95, reply: "Your to-do list is empty." };
      }
      return {
        intent: "list_todos",
        confidence: 0.95,
        reply: `To-dos (${state.todos.length}): ${state.todos.map((t, i) => `${i + 1}. ${t.text}`).join("; ")}.`,
      };
    }

    // YouTube search / Play
    const ytMatch =
      cleaned.match(/^(?:search|find)\s+(.+?)\s+on youtube$/i) ||
      cleaned.match(/^play\s+(.+?)(?:\s+on youtube)?$/i);
    if (ytMatch) {
      const query = ytMatch[1].trim();
      const url = `https://www.youtube.com/results?search_query=${encodeURIComponent(query)}`;
      const res = openExternalUrl(url, `YouTube: ${query}`);
      return { intent: "youtube_search", confidence: 0.93, ...res };
    }

    // Google search
    const searchMatch = cleaned.match(/^(?:search|google|look up)\s+(.+)/i);
    if (searchMatch) {
      const query = searchMatch[1].trim();
      const url = `https://www.google.com/search?q=${encodeURIComponent(query)}`;
      const res = openExternalUrl(url, `Google: ${query}`);
      return { intent: "web_search", confidence: 0.92, ...res };
    }

    // Open website / shortcut
    const openMatch = cleaned.match(/^(?:open|launch|pull up|go to|start)\s+(.+)/i);
    if (openMatch) {
      const target = openMatch[1].trim().toLowerCase();
      if (Object.prototype.hasOwnProperty.call(WEBSITE_SHORTCUTS, target)) {
        const res = openExternalUrl(WEBSITE_SHORTCUTS[target], target);
        return { intent: "open_website", confidence: 0.96, ...res };
      }
      if (/^[a-z0-9.-]+\.[a-z]{2,}$/i.test(target)) {
        const res = openExternalUrl(`https://${target}`, target);
        return { intent: "open_website", confidence: 0.92, ...res };
      }
      return {
        intent: "windows_app_needed",
        confidence: 0.72,
        reply: `"${openMatch[1].trim()}" looks like a desktop app or custom path. Run "python main.py --ui" on Windows to launch desktop apps.`,
      };
    }

    // Unit conversion
    const conv = convertUnits(cleaned);
    if (conv) {
      return { intent: "unit_convert", confidence: 0.93, reply: conv };
    }

    // Math calculation
    const mathOut = evaluateSafeMath(cleaned);
    if (mathOut !== null) {
      return { intent: "calculate", confidence: 0.94, reply: `The answer is ${mathOut}.` };
    }

    // Weather
    const weatherMatch = cleaned.match(/weather(?:\s+(?:in|for|at)\s+(.+))?/i);
    if (weatherMatch) {
      if (!navigator.onLine) {
        return { intent: "weather", confidence: 0.85, reply: "Weather requires an internet connection." };
      }
      const reply = await fetchWeather(weatherMatch[1]);
      return { intent: "weather", confidence: 0.91, reply };
    }

    // Wikipedia summary
    const wikiMatch = cleaned.match(/^(?:who is|what is|tell me about)\s+(.+)/i);
    if (wikiMatch) {
      const topic = wikiMatch[1].trim();
      if (/^(my system|my laptop|my pc)$/i.test(topic)) {
        return {
          intent: "system_info",
          confidence: 0.92,
          reply: `Browser telemetry shows ${navigator.hardwareConcurrency || "unknown"} CPU threads on ${navigator.platform || "this device"}. Connect the Windows Bridge for full RAM, disk, and Wi-Fi stats.`,
        };
      }
      if (!navigator.onLine) {
        return { intent: "wikipedia", confidence: 0.8, reply: "Wikipedia lookup needs internet." };
      }
      try {
        const wiki = await fetchWikipediaSummary(topic);
        return { intent: "wikipedia", confidence: 0.88, ...wiki };
      } catch {
        return { intent: "wikipedia", confidence: 0.6, reply: `No Wikipedia summary found for "${topic}".` };
      }
    }

    // Windows-only commands explained honestly in browser mode
    if (/(volume|brightness|battery|screenshot|shutdown|restart|lock|sleep|notepad|calculator)/.test(lower)) {
      return {
        intent: "bridge_required",
        confidence: 0.75,
        reply:
          "Windows OS controls require the local Jarvis Python bridge. Run `.\\.venv\\Scripts\\python.exe main.py --ui` on your laptop and click SCAN.",
      };
    }

    return {
      intent: "unknown",
      confidence: 0.25,
      reply: `I don't know "${cleaned}" in Browser Mode yet. Try "help" or connect the Windows Bridge.`,
    };
  }

  // MAIN COMMAND PIPELINE
  async function handleCommand(rawText, fromVoice = false) {
    const raw = rawText.trim();
    if (!raw) return;

    state.lastVoiceSession = fromVoice;
    state.history.unshift(raw);
    state.history = state.history.slice(0, 30);
    state.historyIdx = -1;

    el.heardText.textContent = raw;
    setHudState("thinking");
    playChime(620, 0.08);

    const cleaned = stripNaturalFiller(raw);
    if (!cleaned) {
      const msg = "Yes? Tell me what you want to do.";
      showReply(msg, "wake_only", 1.0, state.bridgeOnline ? "Bridge" : "Browser");
      speak(msg, fromVoice);
      if (!state.muted && !state.isSpeaking) setHudState("standby");
      return;
    }

    if (fromVoice && /^(bye|goodbye|that'?s all|stop listening|end conversation)$/i.test(cleaned)) {
      state.lastVoiceSession = false;
      const msg = "Standing by.";
      showReply(msg, "sleep", 1.0, "HUD");
      speak(msg, false);
      if (!state.muted && !state.isSpeaking) setHudState("standby");
      return;
    }

    // Handle active confirmation inside UI/voice/text
    if (state.pendingConfirm) {
      const lower = cleaned.toLowerCase();
      if (/^(yes|confirm|yeah|sure|do it|ok)$/.test(lower)) {
        const pending = state.pendingConfirm;
        setConfirmation(null);
        await sendToBridge(pending.command, true, fromVoice);
        return;
      }
      if (/^(no|cancel|never mind|stop)$/.test(lower)) {
        setConfirmation(null);
        showReply("Cancelled.", "cancelled", 1.0, "Bridge");
        speak("Cancelled.", fromVoice);
        if (!state.isSpeaking) setHudState("standby");
        return;
      }
    }

    // Try local Windows Bridge first if connected
    if (state.bridgeOnline) {
      const handled = await sendToBridge(cleaned, false, fromVoice);
      if (handled) return;
    }

    const res = await executeBrowserCommand(cleaned);
    showReply(res.reply, res.intent, res.confidence, "Browser", res.links || []);
    appendLog(cleaned, res.intent, res.confidence, res.reply, "Browser");
    const allowFollowUp =
      fromVoice && !res.silent && !["stop_tts", "privacy_mute"].includes(res.intent);
    if (!res.silent) speak(res.reply, allowFollowUp);
    if (state.hudState === "thinking" && !state.isSpeaking) {
      setHudState(state.muted ? "muted" : "standby");
    }
  }

  async function sendToBridge(text, confirmed, fromVoice = false) {
    try {
      const res = await fetch(`${BRIDGE_BASE}/api/command`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, confirmed }),
      });
      if (!res.ok) throw new Error("Bridge error");
      const data = await res.json();

      if (data.needs_confirmation) {
        setConfirmation({
          command: text,
          prompt: data.reply || "Are you sure? Say yes or no.",
        });
      } else {
        setConfirmation(null);
      }

      if (data.seq) state.lastBridgeTurnSeq = data.seq;
      const links = data.url ? [{ label: "Open Link", url: data.url }] : [];
      showReply(data.reply, data.intent || "windows_action", data.confidence ?? 0.9, "Windows", links);
      appendLog(text, data.intent || "windows_action", data.confidence ?? 0.9, data.reply, "Windows");
      if (!data.spoken_already) {
        speak(data.reply, fromVoice && !["exit", "sleep", "mute_mic"].includes(data.intent));
      } else if (fromVoice && !["exit", "sleep", "mute_mic"].includes(data.intent)) {
        scheduleConvoFollowUp();
      }
      if (state.hudState === "thinking" && !state.isSpeaking) setHudState(state.muted ? "muted" : "standby");
      checkBridge();
      return true;
    } catch {
      state.bridgeOnline = false;
      checkBridge();
      return false;
    }
  }

  // VOICE INPUT (OFFLINE WINDOWS BRIDGE MIC + BROWSER SPEECH API)
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;

  async function setMuted(muted) {
    state.muted = muted;
    el.muteBtn.classList.toggle("active", muted);
    el.muteBtn.textContent = muted ? "UNMUTE MIC" : "MUTE MIC";
    if (muted) {
      state.wakeMode = false;
      state.lastVoiceSession = false;
      el.wakeToggleBtn.classList.remove("active");
      el.wakeToggleBtn.textContent = "WAKE: OFF";
      if (recognition) {
        try {
          recognition.abort();
        } catch {}
      }
      stopSpeaking();
      setHudState("muted");
    } else {
      setHudState("standby");
    }

    if (state.bridgeOnline) {
      try {
        await fetch(`${BRIDGE_BASE}/api/mute`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ muted }),
        });
      } catch {}
    }
  }

  async function listenViaBridge() {
    if (state.muted) return;
    stopSpeaking();
    setHudState("listening", "LISTENING // WINDOWS MIC");
    el.heardText.textContent = "Listening on Windows microphone...";
    state.lastVoiceSession = true;

    try {
      const res = await fetch(`${BRIDGE_BASE}/api/listen`, { method: "POST" });
      if (!res.ok) throw new Error("Bridge listen failed");
      const data = await res.json();
      if (data.seq) state.lastBridgeTurnSeq = data.seq;

      if (data.heard) {
        el.heardText.textContent = data.heard;
      }
      const links = data.url ? [{ label: "Open Link", url: data.url }] : [];
      showReply(
        data.reply || "I did not catch anything.",
        data.intent || "voice",
        data.confidence ?? 0.0,
        "Windows Mic",
        links
      );
      if (data.heard) {
        appendLog(data.heard, data.intent || "voice", data.confidence ?? 0.85, data.reply, "Windows Mic");
      }

      const stopAfter = ["no_speech", "timeout", "muted", "exit", "sleep", "voice_unavailable"].includes(
        data.intent
      );
      if (!data.spoken_already && data.reply) {
        speak(data.reply, !stopAfter && state.convoMode);
      } else if (!stopAfter && state.convoMode && !state.muted) {
        setHudState("standby");
        scheduleConvoFollowUp();
      } else {
        setHudState(state.muted ? "muted" : "standby");
      }
      checkBridge();
    } catch {
      setHudState("standby");
      showReply("Could not reach local Windows mic bridge.", "bridge_error", 0.0, "HUD");
    }
  }

  async function startListening(continuousWake = false) {
    if (state.muted) {
      showReply("Privacy mute is active. Click UNMUTE MIC first.", "muted", 1.0, "HUD");
      return;
    }

    // Prefer local offline Windows mic whenever the Python voice bridge is live.
    if (!continuousWake && state.bridgeVoiceActive) {
      await listenViaBridge();
      return;
    }

    if (!SpeechRec) {
      if (state.bridgeOnline) {
        await listenViaBridge();
        return;
      }
      showReply(
        "This browser lacks Web Speech API. Type below or run `.\\.venv\\Scripts\\python.exe main.py --ui` for offline Windows mic support.",
        "speech_unsupported",
        1.0,
        "HUD"
      );
      el.commandInput.focus();
      return;
    }

    stopSpeaking();

    if (recognition) {
      try {
        recognition.abort();
      } catch {}
    }

    recognition = new SpeechRec();
    recognition.lang = "en-US";
    recognition.interimResults = true;
    recognition.continuous = continuousWake;
    let gotFinal = false;

    recognition.onstart = () => {
      setHudState(continuousWake ? "standby" : "listening");
      if (!continuousWake) playChime(880, 0.09);
    };

    recognition.onresult = (event) => {
      if (state.isSpeaking) return;
      let interim = "";
      let finalText = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const transcript = event.results[i][0].transcript;
        if (event.results[i].isFinal) finalText += transcript;
        else interim += transcript;
      }

      if (interim) {
        el.heardText.textContent = interim.trim();
      }

      if (finalText.trim()) {
        gotFinal = true;
        const text = finalText.trim();
        if (continuousWake) {
          if (/\bjarvis\b/i.test(text)) {
            const after = stripNaturalFiller(text);
            if (after) handleCommand(text, true);
            else {
              playChime(960, 0.11);
              speak("Yes?", true);
            }
          }
        } else {
          handleCommand(text, true);
        }
      }
    };

    recognition.onerror = async (event) => {
      const err = event.error || "unknown";
      if (err === "not-allowed" || err === "service-not-allowed") {
        if (state.bridgeVoiceActive) {
          await listenViaBridge();
          return;
        }
        showReply(
          "Browser microphone blocked or speech service unavailable. Allow mic access or run `python main.py --ui` for offline Vosk.",
          "mic_denied",
          0.0,
          "HUD"
        );
        if (err === "not-allowed") setMuted(true);
        else setHudState("standby");
        return;
      }

      if (err === "network" || err === "audio-capture") {
        if (state.bridgeVoiceActive) {
          await listenViaBridge();
          return;
        }
        showReply(
          err === "network"
            ? "Browser Speech API failed (network error). Run `python main.py --ui` for 100% offline Vosk voice control."
            : "No microphone audio captured. Check Windows default recording device or run `python main.py --check-mic`.",
          `mic_${err}`,
          0.0,
          "HUD"
        );
        setHudState("standby");
        return;
      }

      if (err === "no-speech" && !continuousWake) {
        state.lastVoiceSession = false;
        showReply("No speech heard. Tap the core orb and speak clearly.", "no_speech", 0.0, "HUD");
        setHudState("standby");
      } else if (!continuousWake) {
        setHudState("standby");
      }
    };

    recognition.onend = () => {
      if (state.wakeMode && !state.muted && !state.isSpeaking) {
        setTimeout(() => {
          if (state.wakeMode && !state.muted && !state.isSpeaking) {
            try {
              recognition.start();
            } catch {}
          }
        }, 250);
      } else if (!gotFinal && state.hudState === "listening") {
        setHudState("standby");
      }
    };

    try {
      recognition.start();
    } catch {
      setHudState("standby");
    }
  }

  // FUTURISTIC CANVAS ARC REACTOR VISUALIZER
  function startCanvasLoop() {
    const canvas = el.reactorCanvas;
    const ctx = canvas.getContext("2d");
    let angle = 0;

    function frame() {
      const w = canvas.width;
      const h = canvas.height;
      const cx = w / 2;
      const cy = h / 2;
      ctx.clearRect(0, 0, w, h);

      if (state.hudState === "listening") {
        state.audioLevel = 0.25 + Math.abs(Math.sin(angle * 6)) * 0.42;
      } else if (state.hudState === "speaking") {
        state.audioLevel = 0.28 + Math.abs(Math.sin(angle * 7)) * 0.35;
      } else if (state.hudState === "thinking") {
        state.audioLevel = 0.22;
      } else {
        state.audioLevel *= 0.9;
      }

      const palette = {
        standby: "#00f0ff",
        listening: "#10b981",
        thinking: "#f59e0b",
        speaking: "#38bdf8",
        muted: "#ef4444",
      };
      const primary = palette[state.hudState] || "#00f0ff";
      const boost = state.audioLevel * 22;

      // Outer segmented arcs
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(angle * 0.55);
      ctx.strokeStyle = primary;
      ctx.lineWidth = 2.5;
      for (let i = 0; i < 6; i++) {
        const a0 = (i * Math.PI) / 3 + 0.14;
        const a1 = ((i + 1) * Math.PI) / 3 - 0.14;
        ctx.globalAlpha = 0.55;
        ctx.beginPath();
        ctx.arc(0, 0, 172 + boost * 0.3, a0, a1);
        ctx.stroke();
      }
      ctx.restore();

      // Counter-rotating dashed ring
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate(-angle * 0.9);
      ctx.strokeStyle = primary;
      ctx.globalAlpha = 0.42;
      ctx.lineWidth = 2;
      ctx.setLineDash([8, 12]);
      ctx.beginPath();
      ctx.arc(0, 0, 144 + boost * 0.2, 0, Math.PI * 2);
      ctx.stroke();
      ctx.restore();

      // 48-bar audio spectrum halo
      ctx.save();
      ctx.translate(cx, cy);
      const bars = 48;
      for (let i = 0; i < bars; i++) {
        const theta = (i / bars) * Math.PI * 2 + angle * 0.2;
        const binVal = state.audioLevel * (0.45 + 0.55 * Math.abs(Math.sin(angle * 4 + i * 0.6)));
        const barLen = 8 + binVal * 34;
        const r0 = 104;
        const r1 = r0 + barLen;
        ctx.strokeStyle = primary;
        ctx.globalAlpha = 0.35 + binVal * 0.65;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(Math.cos(theta) * r0, Math.sin(theta) * r0);
        ctx.lineTo(Math.cos(theta) * r1, Math.sin(theta) * r1);
        ctx.stroke();
      }
      ctx.restore();

      // Inner glowing core
      const grad = ctx.createRadialGradient(cx, cy, 12, cx, cy, 94 + boost * 0.5);
      grad.addColorStop(0, "rgba(255,255,255,0.22)");
      grad.addColorStop(0.5, state.muted ? "rgba(239,68,68,0.22)" : "rgba(0,240,255,0.20)");
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(cx, cy, 96 + boost * 0.5, 0, Math.PI * 2);
      ctx.fill();

      ctx.strokeStyle = primary;
      ctx.globalAlpha = 0.9;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.arc(cx, cy, 74 + boost * 0.25, 0, Math.PI * 2);
      ctx.stroke();

      angle += state.hudState === "thinking" ? 0.045 : 0.018;
      requestAnimationFrame(frame);
    }

    requestAnimationFrame(frame);
  }

  // EVENT LISTENERS
  el.commandForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = el.commandInput.value;
    el.commandInput.value = "";
    handleCommand(val);
  });

  el.commandInput.addEventListener("keydown", (e) => {
    if (e.key === "ArrowUp" && state.history.length) {
      e.preventDefault();
      state.historyIdx = Math.min(state.history.length - 1, state.historyIdx + 1);
      el.commandInput.value = state.history[state.historyIdx];
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      state.historyIdx = Math.max(-1, state.historyIdx - 1);
      el.commandInput.value = state.historyIdx >= 0 ? state.history[state.historyIdx] : "";
    }
  });

  document.querySelectorAll(".chip-btn").forEach((btn) => {
    btn.addEventListener("click", () => handleCommand(btn.dataset.cmd || ""));
  });

  el.reactorBtn.addEventListener("click", () => {
    if (state.hudState === "listening") {
      if (recognition) recognition.stop();
      setHudState("standby");
    } else {
      startListening(false);
    }
  });

  el.micBtn.addEventListener("click", () => startListening(false));

  el.ttsToggleBtn.addEventListener("click", () => {
    state.ttsEnabled = !state.ttsEnabled;
    el.ttsToggleBtn.classList.toggle("active", state.ttsEnabled);
    el.ttsToggleBtn.textContent = state.ttsEnabled ? "VOICE: ON" : "VOICE: OFF";
    if (!state.ttsEnabled) stopSpeaking();
  });

  el.convoToggleBtn.addEventListener("click", () => {
    state.convoMode = !state.convoMode;
    el.convoToggleBtn.classList.toggle("active", state.convoMode);
    el.convoToggleBtn.textContent = state.convoMode ? "CONVO: ON" : "CONVO: OFF";
  });

  el.wakeToggleBtn.addEventListener("click", () => {
    if (state.muted) setMuted(false);
    state.wakeMode = !state.wakeMode;
    el.wakeToggleBtn.classList.toggle("active", state.wakeMode);
    el.wakeToggleBtn.textContent = state.wakeMode ? "WAKE: ON" : "WAKE: OFF";
    if (state.wakeMode) {
      startListening(true);
    } else if (recognition) {
      try {
        recognition.abort();
      } catch {}
      setHudState("standby");
    }
  });

  el.muteBtn.addEventListener("click", () => setMuted(!state.muted));

  el.confirmYesBtn.addEventListener("click", () => handleCommand("yes"));
  el.confirmNoBtn.addEventListener("click", () => handleCommand("no"));

  el.tabNotesBtn.addEventListener("click", () => {
    state.activeTab = "notes";
    el.tabNotesBtn.classList.add("active");
    el.tabTodosBtn.classList.remove("active");
    el.notesList.hidden = false;
    el.todosList.hidden = true;
    el.quickItemInput.placeholder = "Add note...";
  });

  el.tabTodosBtn.addEventListener("click", () => {
    state.activeTab = "todos";
    el.tabTodosBtn.classList.add("active");
    el.tabNotesBtn.classList.remove("active");
    el.notesList.hidden = true;
    el.todosList.hidden = false;
    el.quickItemInput.placeholder = "Add to-do item...";
  });

  el.quickItemForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const val = el.quickItemInput.value.trim();
    if (!val) return;
    el.quickItemInput.value = "";
    if (state.activeTab === "notes") {
      state.notes.unshift({ id: Date.now(), text: val });
      saveJson(STORAGE_KEYS.notes, state.notes);
    } else {
      state.todos.push({ id: Date.now(), text: val, done: false });
      saveJson(STORAGE_KEYS.todos, state.todos);
    }
    renderNotesAndTodos();
  });

  el.clearTabBtn.addEventListener("click", () => {
    if (state.activeTab === "notes") {
      state.notes = [];
      saveJson(STORAGE_KEYS.notes, []);
    } else {
      state.todos = [];
      saveJson(STORAGE_KEYS.todos, []);
    }
    renderNotesAndTodos();
  });

  el.clearLogBtn.addEventListener("click", () => {
    state.logs = [];
    saveJson(STORAGE_KEYS.logs, []);
    renderLogs();
  });

  el.bridgeHelpBtn.addEventListener("click", () => {
    el.bridgeModal.hidden = false;
  });
  el.closeModalBtn.addEventListener("click", () => {
    el.bridgeModal.hidden = true;
  });
  el.bridgeModal.addEventListener("click", (e) => {
    if (e.target === el.bridgeModal) el.bridgeModal.hidden = true;
  });

  el.reconnectBridgeBtn.addEventListener("click", checkBridge);
  el.modalScanBtn.addEventListener("click", async () => {
    const ok = await checkBridge();
    if (ok) el.bridgeModal.hidden = true;
  });

  window.addEventListener("online", updateNetworkTelemetry);
  window.addEventListener("offline", updateNetworkTelemetry);

  // INIT
  updateClock();
  updateNetworkTelemetry();
  refreshBrowserTelemetry();
  renderTimers();
  renderNotesAndTodos();
  renderLogs();
  checkBridge();
  startCanvasLoop();

  setInterval(updateClock, 1000);
  setInterval(tickTimers, 500);
  setInterval(checkBridge, 2500);
})();
