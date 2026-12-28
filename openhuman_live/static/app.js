(() => {
  const el = (id) => document.getElementById(id);

  const connDot = el("connDot");
  const instanceSelect = el("instanceSelect");
  const modelSelect = el("modelSelect");
  const voiceSelect = el("voiceSelect");
  const vadSelect = el("vadSelect");
  const toggleMindBtn = el("toggleMindBtn");
  const mindDrawer = el("mindDrawer");

  const orb = el("orb");
  const orbRing = el("orbRing");
  const statusText = el("statusText");
  const connectBtn = el("connectBtn");
  const muteBtn = el("muteBtn");
  const interruptBtn = el("interruptBtn");
  const transcriptBox = el("transcriptBox");
  const textInput = el("textInput");
  const sendTextBtn = el("sendTextBtn");

  const clockLabel = el("clockLabel");
  const personaMeta = el("personaMeta");
  const stancePills = el("stancePills");
  const surfaceLabel = el("surfaceLabel");
  const stateMetrics = el("stateMetrics");
  const ambientInput = el("ambientInput");
  const ambientBtn = el("ambientBtn");
  const pulseBtn = el("pulseBtn");
  const sleepBtn = el("sleepBtn");
  const pulseNote = el("pulseNote");
  const memCounts = el("memCounts");
  const memList = el("memList");

  let ws = null;
  let captureCtx = null;
  let mediaStream = null;
  let workletNode = null;
  let playCtx = null;
  let nextPlayTime = 0;
  let activeSources = new Set();
  let muted = false;
  let connected = false;
  let metaInfo = null;
  let streamingAssistantEl = null;

  function setStatus(text, stateClass = "idle", isError = false) {
    statusText.textContent = text;
    statusText.classList.toggle("error", isError);
    orb.classList.remove("idle", "listening", "speaking");
    if (stateClass === "listening" || stateClass === "speaking" || stateClass === "idle") {
      orb.classList.add(stateClass);
    }
    connDot.classList.remove("live", "error");
    if (isError) connDot.classList.add("error");
    else if (connected) connDot.classList.add("live");
  }

  function appendMessage(role, text) {
    const div = document.createElement("div");
    div.className = `msg ${role}`;
    div.textContent = text;
    transcriptBox.appendChild(div);
    transcriptBox.scrollTop = transcriptBox.scrollHeight;
    return div;
  }

  function pulseOrb(rms) {
    const clamped = Math.min(1, rms * 6.5);
    const scale = 1 + clamped * 0.16;
    const ringScale = 1 + clamped * 0.28;
    orb.style.transform = `scale(${scale.toFixed(3)})`;
    orbRing.style.transform = `scale(${ringScale.toFixed(3)})`;
  }

  function flushPlayback() {
    for (const src of activeSources) {
      try {
        src.stop();
        src.disconnect();
      } catch (_) {}
    }
    activeSources.clear();
    nextPlayTime = 0;
  }

  function playPcm24k(arrayBuffer) {
    if (!playCtx) {
      playCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 24000 });
    }
    if (playCtx.state === "suspended") {
      playCtx.resume();
    }
    const int16 = new Int16Array(arrayBuffer);
    if (int16.length === 0) return;

    const float32 = new Float32Array(int16.length);
    let sumSq = 0;
    for (let i = 0; i < int16.length; i++) {
      const s = int16[i] / 32768;
      float32[i] = s;
      sumSq += s * s;
    }
    const rms = Math.sqrt(sumSq / int16.length);
    orb.classList.remove("idle", "listening");
    orb.classList.add("speaking");
    pulseOrb(rms);

    const buffer = playCtx.createBuffer(1, float32.length, 24000);
    buffer.getChannelData(0).set(float32);

    const src = playCtx.createBufferSource();
    src.buffer = buffer;
    src.connect(playCtx.destination);

    const now = playCtx.currentTime;
    if (nextPlayTime < now + 0.015) {
      nextPlayTime = now + 0.025;
    }
    src.start(nextPlayTime);
    nextPlayTime += buffer.duration;

    activeSources.add(src);
    src.onended = () => {
      activeSources.delete(src);
      if (activeSources.size === 0 && connected) {
        orb.classList.remove("speaking");
        orb.style.transform = "scale(1)";
        orbRing.style.transform = "scale(1)";
      }
    };
  }

  function renderMindState(data) {
    if (!data) return;
    orb.textContent = data.name || "AI";
    clockLabel.textContent = `${data.clock_hour}h · ${data.turn_count} 轮`;
    personaMeta.textContent = `${data.name}（${data.role}）`;
    surfaceLabel.textContent = `${data.surface} · [${(data.plugins || []).join(", ")}]`;

    if (data.ambient && data.ambient.current_activity && document.activeElement !== ambientInput) {
      ambientInput.value = data.ambient.current_activity;
    }

    stancePills.innerHTML = "";
    if (data.last_trace) {
      const t = data.last_trace;
      const items = [
        { label: `姿态: ${t.stance}`, stop: t.stance === "stop_here" },
        { label: `投入: ${t.engagement}` },
        { label: `事件: ${t.event_type} (${t.intensity})` },
      ];
      if (t.interest_matched && t.interest_matched.length) {
        items.push({ label: `兴趣命中: ${t.interest_matched.join("/")}` });
      }
      if (t.memory_shift && t.memory_shift.defense_bias > 0.05) {
        items.push({ label: `记忆防备 +${t.memory_shift.defense_bias}`, stop: true });
      }
      for (const item of items) {
        const span = document.createElement("span");
        span.className = item.stop ? "pill stop" : "pill";
        span.textContent = item.label;
        stancePills.appendChild(span);
      }
    } else {
      const span = document.createElement("span");
      span.className = "pill";
      span.textContent = "等待第一轮对话";
      stancePills.appendChild(span);
    }

    // Render state plugin bars
    stateMetrics.innerHTML = "";
    const stateObj = data.state || {};
    const metricLabels = {
      valence: ["心情正负", -1, 1, "#6aa6ff"],
      arousal: ["情绪唤醒", 0, 1, "#f6a96c"],
      defensiveness: ["防备度", 0, 1, "#ff6b7a"],
      trust: ["信任度", 0, 1, "#4cd4a0"],
      intimacy: ["亲近度", 0, 1, "#9b8cff"],
      tension: ["关系张力", 0, 1, "#ff6b7a"],
      energy: ["精力值", 0, 1, "#4cd4a0"],
      social_urge: ["社交冲动", 0, 1, "#6aa6ff"],
      curiosity: ["好奇心", 0, 1, "#f6a96c"],
      boundary_pressure: ["边界压力", 0, 1, "#ff6b7a"],
      focus_load: ["专注负荷", 0, 1, "#f6a96c"],
    };

    for (const [, dims] of Object.entries(stateObj)) {
      if (!dims || typeof dims !== "object") continue;
      for (const [k, rawVal] of Object.entries(dims)) {
        if (typeof rawVal !== "number") continue;
        const spec = metricLabels[k];
        if (!spec) continue;
        const [label, minV, maxV, color] = spec;
        const pct = Math.max(0, Math.min(100, ((rawVal - minV) / (maxV - minV)) * 100));
        const row = document.createElement("div");
        row.className = "metric";
        row.innerHTML = `
          <div class="metric-head"><span>${label}</span><span>${rawVal.toFixed(2)}</span></div>
          <div class="bar-bg"><div class="bar-fill" style="width:${pct.toFixed(1)}%;background:${color};"></div></div>
        `;
        stateMetrics.appendChild(row);
      }
    }

    // Memories
    const mem = data.memories || {};
    memCounts.textContent = `近期 ${mem.episodic_count || 0} / 长期 ${mem.semantic_count || 0}`;
    memList.innerHTML = "";
    const combined = [
      ...(mem.recent_semantic || []).map((t) => `[长期] ${t}`),
      ...(mem.recent_episodic || []).slice().reverse().map((t) => `[近期] ${t}`),
    ];
    if (!combined.length) {
      memList.innerHTML = `<div class="mem-item" style="color:var(--muted);">聊几轮后会自动记录近期经历，睡眠整理后沉淀为长期印象。</div>`;
    } else {
      for (const text of combined.slice(0, 6)) {
        const item = document.createElement("div");
        item.className = "mem-item";
        item.textContent = text;
        memList.appendChild(item);
      }
    }
  }

  async function startAudioCapture() {
    mediaStream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
        channelCount: 1,
      },
    });
    captureCtx = new (window.AudioContext || window.webkitAudioContext)();
    await captureCtx.audioWorklet.addModule("/static/pcm-worklet.js");

    const source = captureCtx.createMediaStreamSource(mediaStream);
    workletNode = new AudioWorkletNode(captureCtx, "pcm16-downsampler");
    workletNode.port.onmessage = (event) => {
      const { pcm, rms } = event.data;
      if (!muted && activeSources.size === 0 && connected) {
        if (rms > 0.015) {
          orb.classList.add("listening");
          pulseOrb(rms);
        } else {
          orb.classList.remove("listening");
          orb.style.transform = "scale(1)";
          orbRing.style.transform = "scale(1)";
        }
      }
      if (ws && ws.readyState === WebSocket.OPEN && !muted) {
        ws.send(pcm);
      }
    };

    source.connect(workletNode);
    // Keep processor graph alive without routing mic back to speaker
    const silentGain = captureCtx.createGain();
    silentGain.gain.value = 0;
    workletNode.connect(silentGain);
    silentGain.connect(captureCtx.destination);
  }

  function stopAudioCapture() {
    if (workletNode) {
      workletNode.disconnect();
      workletNode = null;
    }
    if (captureCtx) {
      captureCtx.close().catch(() => {});
      captureCtx = null;
    }
    if (mediaStream) {
      mediaStream.getTracks().forEach((t) => t.stop());
      mediaStream = null;
    }
  }

  function setControlsEnabled(isLive) {
    connected = isLive;
    connectBtn.textContent = isLive ? "结束对话" : "开始实时对话";
    connectBtn.className = isLive ? "danger" : "primary";
    muteBtn.disabled = !isLive;
    interruptBtn.disabled = !isLive;
    textInput.disabled = !isLive;
    sendTextBtn.disabled = !isLive;
    ambientInput.disabled = !isLive;
    ambientBtn.disabled = !isLive;
    pulseBtn.disabled = !isLive;
    sleepBtn.disabled = !isLive;
    instanceSelect.disabled = isLive;
    modelSelect.disabled = isLive;
    voiceSelect.disabled = isLive;
    vadSelect.disabled = isLive;
  }

  async function disconnect() {
    flushPlayback();
    stopAudioCapture();
    if (ws) {
      try { ws.close(); } catch (_) {}
      ws = null;
    }
    muted = false;
    muteBtn.textContent = "静音麦克风";
    streamingAssistantEl = null;
    setControlsEnabled(false);
    setStatus("已断开实时语音对话（状态与记忆已保存到本地 SQLite）", "idle");
  }

  async function connect() {
    try {
      setStatus("正在请求麦克风权限并建立实时通道...", "idle");
      await startAudioCapture();
    } catch (err) {
      setStatus(`无法打开麦克风：${err.message || err}`, "idle", true);
      return;
    }

    // Unlock playback AudioContext during user click gesture
    if (!playCtx) {
      playCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 24000 });
    }
    if (playCtx.state === "suspended") {
      await playCtx.resume();
    }

    const params = new URLSearchParams({
      instance: instanceSelect.value,
      model: modelSelect.value,
      voice: voiceSelect.value,
      vad: vadSelect.value,
    });
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${location.host}/ws/live?${params.toString()}`);
    ws.binaryType = "arraybuffer";

    ws.onopen = () => {
      setControlsEnabled(true);
      connDot.classList.add("live");
    };

    ws.onmessage = (event) => {
      if (event.data instanceof ArrayBuffer) {
        playPcm24k(event.data);
        return;
      }
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch (_) {
        return;
      }

      if (msg.type === "status") {
        const cls = msg.state === "listening" ? "listening" : msg.state === "speaking" ? "speaking" : "";
        setStatus(msg.detail || msg.state, cls, false);
      } else if (msg.type === "barge_in") {
        flushPlayback();
        streamingAssistantEl = null;
        setStatus("已打断，正在听你说...", "listening");
      } else if (msg.type === "transcript") {
        if (msg.role === "user") {
          streamingAssistantEl = null;
          appendMessage("user", msg.text);
        } else if (msg.role === "assistant") {
          if (!streamingAssistantEl) {
            streamingAssistantEl = appendMessage("assistant", msg.text);
          } else {
            streamingAssistantEl.textContent = msg.text;
            transcriptBox.scrollTop = transcriptBox.scrollHeight;
          }
          if (msg.final) {
            streamingAssistantEl = null;
          }
        }
      } else if (msg.type === "mind_state") {
        renderMindState(msg.data);
      } else if (msg.type === "pulse_event") {
        const note = `[心跳 -> ${msg.action.toUpperCase()}] ${msg.reason}`;
        pulseNote.textContent = note;
        appendMessage("sys", note);
      } else if (msg.type === "sleep_event") {
        const note = msg.report && msg.report.reflection_note ? msg.report.reflection_note : "睡眠记忆整理完成";
        pulseNote.textContent = note;
        appendMessage("sys", note);
      } else if (msg.type === "error") {
        setStatus(msg.message || "发生错误", "idle", true);
        appendMessage("sys", `⚠ ${msg.message}`);
      }
    };

    ws.onclose = () => {
      if (connected) {
        disconnect();
      }
    };
  }

  connectBtn.addEventListener("click", () => {
    if (connected) disconnect();
    else connect();
  });

  muteBtn.addEventListener("click", () => {
    muted = !muted;
    muteBtn.textContent = muted ? "取消静音" : "静音麦克风";
    if (workletNode) {
      workletNode.port.postMessage({ muted });
    }
  });

  interruptBtn.addEventListener("click", () => {
    flushPlayback();
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "interrupt" }));
    }
  });

  function sendText() {
    const txt = textInput.value.trim();
    if (!txt || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "text_input", text: txt }));
    textInput.value = "";
  }

  sendTextBtn.addEventListener("click", sendText);
  textInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter") sendText();
  });

  ambientBtn.addEventListener("click", () => {
    const val = ambientInput.value.trim();
    if (!val || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "ambient", current_activity: val }));
    appendMessage("sys", `已更新当前情境：${val}`);
  });

  pulseBtn.addEventListener("click", () => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "pulse", elapsed_hours: 8.0 }));
  });

  sleepBtn.addEventListener("click", () => {
    if (!ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "sleep", elapsed_hours: 24.0 }));
  });

  toggleMindBtn.addEventListener("click", () => {
    const hidden = mindDrawer.classList.toggle("hidden");
    toggleMindBtn.textContent = hidden ? "显示心智面板" : "隐藏心智面板";
  });

  instanceSelect.addEventListener("change", () => {
    if (!metaInfo) return;
    const found = (metaInfo.instances || []).find((x) => x.id === instanceSelect.value);
    if (found) {
      orb.textContent = found.label.split(" ")[0];
      if (found.default_voice) {
        voiceSelect.value = found.default_voice;
      }
    }
  });

  async function init() {
    const res = await fetch("/api/meta");
    metaInfo = await res.json();

    for (const inst of metaInfo.instances || []) {
      const opt = document.createElement("option");
      opt.value = inst.id;
      opt.textContent = inst.label;
      instanceSelect.appendChild(opt);
    }
    instanceSelect.value = metaInfo.default_instance || "warm_companion";

    for (const m of metaInfo.models || []) {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m;
      modelSelect.appendChild(opt);
    }
    if (metaInfo.default_model && !(metaInfo.models || []).includes(metaInfo.default_model)) {
      const opt = document.createElement("option");
      opt.value = metaInfo.default_model;
      opt.textContent = metaInfo.default_model;
      modelSelect.appendChild(opt);
    }
    modelSelect.value = metaInfo.default_model || "qwen3.8-omni-flash-realtime";

    for (const v of metaInfo.voices || []) {
      const opt = document.createElement("option");
      opt.value = v.id;
      opt.textContent = v.label;
      voiceSelect.appendChild(opt);
    }
    voiceSelect.value = metaInfo.default_voice || "Tina";
    vadSelect.value = metaInfo.default_vad || "server_vad";

    const currentInst = (metaInfo.instances || []).find((x) => x.id === instanceSelect.value);
    if (currentInst) {
      orb.textContent = currentInst.label.split(" ")[0];
    }

    if (!metaInfo.has_api_key) {
      setStatus("检测到未配置 DASHSCOPE_API_KEY：请先复制 .env.example 为 .env 并填入百炼 API Key", "idle", true);
    }
  }

  init().catch((err) => {
    setStatus(`初始化失败：${err.message || err}`, "idle", true);
  });
})();
