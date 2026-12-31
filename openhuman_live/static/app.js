(() => {
  const el = (id) => document.getElementById(id);

  const connDot = el("connDot");
  const instanceSelect = el("instanceSelect");
  const entityInput = el("entityInput");
  const switchEntityBtn = el("switchEntityBtn");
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
  const channelMeta = el("channelMeta");
  const suspensionBanner = el("suspensionBanner");
  const metabolicGrid = el("metabolicGrid");
  const stancePills = el("stancePills");
  const surfaceLabel = el("surfaceLabel");
  const milieuMetrics = el("milieuMetrics");
  const affectSummary = el("affectSummary");
  const affectMetrics = el("affectMetrics");
  const drivePills = el("drivePills");
  const relationHeader = el("relationHeader");
  const relationMetrics = el("relationMetrics");
  const knownEntityChips = el("knownEntityChips");
  const commitmentCount = el("commitmentCount");
  const interestPills = el("interestPills");
  const commitmentList = el("commitmentList");
  const habitatMeta = el("habitatMeta");
  const digitalFocusInput = el("digitalFocusInput");
  const digitalFocusBtn = el("digitalFocusBtn");
  const pulseBtn = el("pulseBtn");
  const sleepBtn = el("sleepBtn");
  const pulseNote = el("pulseNote");
  const memCounts = el("memCounts");
  const memList = el("memList");
  const auditCount = el("auditCount");
  const auditList = el("auditList");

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

  function makePill(text, variant = "") {
    const span = document.createElement("span");
    span.className = variant ? `pill ${variant}` : "pill";
    span.textContent = text;
    return span;
  }

  function renderMetricBars(container, specs) {
    container.innerHTML = "";
    for (const item of specs) {
      const val = typeof item.value === "number" ? item.value : 0;
      const pct = Math.max(0, Math.min(100, ((val - item.min) / (item.max - item.min)) * 100));
      const row = document.createElement("div");
      row.className = "metric";

      const head = document.createElement("div");
      head.className = "metric-head";
      const lbl = document.createElement("span");
      lbl.textContent = item.label;
      const num = document.createElement("span");
      num.textContent = val.toFixed(2);
      head.appendChild(lbl);
      head.appendChild(num);

      const bg = document.createElement("div");
      bg.className = "bar-bg";
      const fill = document.createElement("div");
      fill.className = "bar-fill";
      fill.style.width = `${pct.toFixed(1)}%`;
      fill.style.background = item.color;
      bg.appendChild(fill);

      row.appendChild(head);
      row.appendChild(bg);
      container.appendChild(row);
    }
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

  function switchEntityLive(targetId) {
    const clean = (targetId || "").trim();
    if (!clean) return;
    entityInput.value = clean;
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: "switch_entity", entity_id: clean }));
    }
  }

  function renderMindState(data) {
    if (!data) return;

    // 1. Identity, Dual Clock, Metabolic Quotas & D1 Suspension
    const clock = data.clock || {};
    orb.textContent = data.name || "清和";
    clockLabel.textContent = `主时 ${clock.lived_hours ?? 0}h (${clock.lived_ticks ?? 0}t) · 墙钟 ${clock.wall_hours_elapsed ?? 0}h`;
    personaMeta.textContent = `${data.name || "主体"} · ${data.lineage_id || data.instance_id || ""} · 第 ${data.turn_count ?? 0} 轮`;

    const channels = (data.connected_channels || []).join(", ");
    const affordances = (data.affordances || []).length ? data.affordances.join(", ") : "无外挂肢体";
    channelMeta.textContent = `D5 感知通道: [${channels}] · 肢体: ${affordances}`;

    const gapH = clock.reconnect_suspension_gap_hours || clock.last_suspension_gap_hours || 0;
    if (gapH > 0) {
      suspensionBanner.textContent = `D1 休眠断层已检测：离线墙钟 ${gapH.toFixed(2)}h（主时与体液已冻结，context_sync 衰减）`;
      suspensionBanner.classList.add("visible");
    } else {
      suspensionBanner.classList.remove("visible");
    }

    const met = data.metabolic || {};
    const u = met.usage || {};
    const lim = met.limits || {};
    metabolicGrid.innerHTML = "";
    const quotaSpecs = [
      ["LLM 配额", `${u.llm_last_1h ?? 0}/${lim.llm_1h ?? "-"}h · ${u.llm_last_24h ?? 0}/${lim.llm_24h ?? "-"}d`],
      ["外部请求", `${u.external_last_1h ?? 0}/${lim.external_1h ?? "-"}h · ${u.external_last_24h ?? 0}/${lim.external_24h ?? "-"}d`],
      ["主动联络", `${u.contacts_last_24h ?? 0} / ${lim.contacts_24h ?? "-"} (24h)`],
    ];
    for (const [label, val] of quotaSpecs) {
      const box = document.createElement("div");
      box.className = "quota-box";
      const l = document.createElement("span");
      l.className = "q-label";
      l.textContent = label;
      const v = document.createElement("span");
      v.className = "q-val";
      v.textContent = val;
      box.appendChild(l);
      box.appendChild(v);
      metabolicGrid.appendChild(box);
    }

    if (data.entity_id && document.activeElement !== entityInput) {
      entityInput.value = data.entity_id;
    }

    if (data.digital_context && data.digital_context.active_focus && document.activeElement !== digitalFocusInput) {
      digitalFocusInput.value = data.digital_context.active_focus;
    }

    // Posture, Disclosure, Appraisal & Immune Pills
    stancePills.innerHTML = "";
    const immune = data.immune || {};
    if (immune.l0_verified === false) {
      stancePills.appendChild(makePill("L0 校验异常", "stop"));
    }
    if (immune.anti_repetition_turns_remaining > 0) {
      stancePills.appendChild(makePill(`反重复冷却 ${immune.anti_repetition_turns_remaining}t`, "warn"));
    }
    if (data.last_trace) {
      const t = data.last_trace;
      stancePills.appendChild(
        makePill(`姿态: ${t.stance}`, t.stance === "autonomy_boundary" ? "stop" : t.stance === "quiet_reflect" ? "warn" : "")
      );
      stancePills.appendChild(makePill(`表露: ${t.disclosure_tier} (${t.disclosure_score})`, "ok"));
      stancePills.appendChild(makePill(`投入: ${t.engagement}`));
      stancePills.appendChild(makePill(`模式: ${t.reasoning_mode}`));
      if (t.reappraisal_triggered) {
        stancePills.appendChild(makePill("L1 认知重评", "warn"));
      }
      if (t.immune_blocked) {
        stancePills.appendChild(makePill("免疫拦截", "stop"));
      }
      if (t.resurfaced_count > 0) {
        stancePills.appendChild(makePill(`冷记忆复苏 +${t.resurfaced_count}`, "ok"));
      }
      if (t.reconsolidated_count > 0) {
        stancePills.appendChild(makePill(`再巩固 ${t.reconsolidated_count}`, "ok"));
      }
      if (t.memory_shift && t.memory_shift.defense_bias > 0.05) {
        stancePills.appendChild(makePill(`记忆防备 +${t.memory_shift.defense_bias}`, "stop"));
      }
      if (t.immune_interventions && t.immune_interventions.length) {
        stancePills.appendChild(makePill(`免疫: ${t.immune_interventions.join(",")}`, "warn"));
      }
    } else {
      stancePills.appendChild(makePill("等待首轮对话", ""));
    }

    // 2. Layer 3 Milieu (5D)
    surfaceLabel.textContent = `${data.surface || "voice"} · seq#${clock.event_seq ?? 0}`;
    const mil = data.milieu || {};
    renderMetricBars(milieuMetrics, [
      { label: "认知能量 (cognitive_energy)", value: mil.cognitive_energy, min: 0, max: 1, color: "#4cd4a0" },
      { label: "唤醒基调 (arousal_tone)", value: mil.arousal_tone, min: 0, max: 1, color: "#f6a96c" },
      { label: "探索增益 (epistemic_gain)", value: mil.epistemic_gain_sensitivity, min: 0, max: 1, color: "#6aa6ff" },
      { label: "压力负荷 (stress_load)", value: mil.stress_load, min: 0, max: 1, color: "#ff6b7a" },
      { label: "记忆负荷 (memory_pressure)", value: mil.memory_pressure, min: 0, max: 1, color: "#a58bff" },
    ]);

    // 3. Layer 4 Core Affect (3D) + Drives
    const aff = data.affect || {};
    affectSummary.textContent = `val ${(aff.valence ?? 0).toFixed(2)} · reac ${(aff.reactance ?? 0).toFixed(2)}`;
    renderMetricBars(affectMetrics, [
      { label: "效价 (valence, -1~+1)", value: aff.valence, min: -1, max: 1, color: "#6aa6ff" },
      { label: "唤醒 (arousal)", value: aff.arousal, min: 0, max: 1, color: "#f6a96c" },
      { label: "心理抗拒 (reactance)", value: aff.reactance, min: 0, max: 1, color: "#ff6b7a" },
    ]);

    drivePills.innerHTML = "";
    const drv = data.drives || {};
    drivePills.appendChild(makePill(`未表达素材 ${(drv.unexpressed_material ?? 0).toFixed(2)}`));
    drivePills.appendChild(makePill(`可分享显著度 ${(drv.shareable_salience ?? 0).toFixed(2)}`));
    drivePills.appendChild(makePill(`探索冷却 ${(drv.explore_cool ?? 0).toFixed(2)}`));
    drivePills.appendChild(makePill(`创作冷却 ${(drv.create_cool ?? 0).toFixed(2)}`));

    // 4. Current entity_id 5D Relational Graph & Disclosure Tier
    const rel = data.relation || {};
    const tier = rel.disclosure_tier || "surface";
    const dScore = typeof rel.disclosure_score === "number" ? rel.disclosure_score.toFixed(2) : "0.00";
    relationHeader.textContent = `${rel.entity_id || data.entity_id} · ${tier} (${dScore}) · ${rel.interaction_count ?? 0}轮`;
    renderMetricBars(relationMetrics, [
      { label: "熟悉度 (familiarity)", value: rel.familiarity, min: 0, max: 1, color: "#6aa6ff" },
      { label: "信任度 (trust)", value: rel.trust, min: 0, max: 1, color: "#4cd4a0" },
      { label: "共振度 (resonance, -1~+1)", value: rel.resonance, min: -1, max: 1, color: "#a58bff" },
      { label: "关系张力 (tension)", value: rel.tension, min: 0, max: 1, color: "#ff6b7a" },
      { label: "语境同步 (context_sync)", value: rel.context_sync, min: 0, max: 1, color: "#f6a96c" },
    ]);

    knownEntityChips.innerHTML = "";
    if ((rel.unanswered_contacts ?? 0) > 0) {
      knownEntityChips.appendChild(makePill(`未回主动联络: ${rel.unanswered_contacts}`, "warn"));
    }
    const known = data.known_entities || [];
    for (const eid of known) {
      const chip = makePill(
        eid === data.entity_id ? `● ${eid}` : eid,
        eid === data.entity_id ? "ok chip-btn" : "chip-btn"
      );
      chip.title = `点击切换到联络人 ${eid}`;
      chip.addEventListener("click", () => switchEntityLive(eid));
      knownEntityChips.appendChild(chip);
    }

    // 5. Emergent Interests & Scarce Commitments
    const interests = data.interests || {};
    const nodes = interests.nodes || [];
    interestPills.innerHTML = "";
    if (!nodes.length) {
      interestPills.appendChild(makePill("白纸期 · 尚无涌现兴趣"));
    } else {
      for (const n of nodes) {
        const variant = n.status === "active" ? "ok" : "";
        interestPills.appendChild(makePill(`${n.topic} (${n.affinity.toFixed(2)} · x${n.exposure_count})`, variant));
      }
    }

    const comm = data.commitments || {};
    const activeComms = comm.active || [];
    commitmentCount.textContent = `承诺 ${activeComms.length} / ${comm.max_commitments ?? 3}`;
    commitmentList.innerHTML = "";
    if (!activeComms.length) {
      const empty = document.createElement("div");
      empty.className = "list-item";
      empty.style.color = "var(--muted)";
      empty.textContent = "暂无活跃长期承诺；推进心跳或持续探索后将自然涌现。";
      commitmentList.appendChild(empty);
    } else {
      for (const c of activeComms) {
        const item = document.createElement("div");
        item.className = "list-item";
        item.textContent = `[${c.kind}] ${c.topic} · 已投入 ${c.invested_steps} 步 · 惯性 +${c.inertia_bonus.toFixed(2)} · 优先级 ${c.priority.toFixed(2)}`;
        commitmentList.appendChild(item);
      }
    }

    const hab = data.habitat || {};
    if (hab.enabled) {
      const recent = (hab.recent_notes || []).join(", ");
      habitatMeta.textContent = `私有笔记沙箱已挂载（${hab.note_count ?? 0} 篇）${recent ? `：${recent}` : ""}`;
    } else {
      habitatMeta.textContent = "私有笔记沙箱未挂载（配置 LIVE_HABITAT_ROOT 或 --habitat-dir 启用）";
    }

    // 6. Last Pulse Info
    if (data.last_pulse && !pulseNote.textContent) {
      const p = data.last_pulse;
      pulseNote.textContent = `[${p.action.toUpperCase()}] ${p.reason}`;
    }

    // 7. Memories (Active L2 / Archived L2 / L1 Semantic)
    const mem = data.memories || {};
    memCounts.textContent = `活跃 ${mem.active_episodic_count ?? 0} · 冷归档 ${mem.archived_episodic_count ?? 0} · L1 ${mem.semantic_count ?? 0}`;
    memList.innerHTML = "";
    const rows = [];
    for (const m of (mem.recent_semantic || []).slice().reverse()) {
      const evo = m.supersedes_id ? " [观点迭代]" : "";
      rows.push({ text: `[L1 叙事${evo}] ${m.content}`, cls: "list-item" });
    }
    for (const m of (mem.recent_episodic || []).slice().reverse()) {
      const eidTag = m.entity_id ? ` @${m.entity_id}` : "";
      const recons = m.reconsolidation_count > 0 ? ` · 再巩固x${m.reconsolidation_count}` : "";
      rows.push({
        text: `[活跃 L2${eidTag} · sting=${m.emotional_sting.toFixed(2)}${recons}] ${m.content}`,
        cls: "list-item",
      });
    }
    for (const m of (mem.recent_archived || []).slice().reverse()) {
      rows.push({
        text: `[冷归档 @${m.archived_at_hour}h] ${m.content}`,
        cls: "list-item archived",
      });
    }
    if (!rows.length) {
      const empty = document.createElement("div");
      empty.className = "list-item";
      empty.style.color = "var(--muted)";
      empty.textContent = "尚无记录：真实互动后写入 L2 经历，睡眠整理后冷归档并提炼第一人称 L1 叙事。";
      memList.appendChild(empty);
    } else {
      for (const r of rows.slice(0, 8)) {
        const div = document.createElement("div");
        div.className = r.cls;
        div.textContent = r.text;
        memList.appendChild(div);
      }
    }

    // 8. Recent Audit Logs
    const audits = data.recent_audits || [];
    auditCount.textContent = `${audits.length} 条`;
    auditList.innerHTML = "";
    if (!audits.length) {
      const empty = document.createElement("div");
      empty.className = "list-item audit";
      empty.textContent = "暂无审计事件。";
      auditList.appendChild(empty);
    } else {
      for (const a of audits) {
        const div = document.createElement("div");
        div.className = "list-item audit";
        const eidPart = a.entity_id ? ` @${a.entity_id}` : "";
        div.textContent = `#${a.event_seq} [${a.lived_hours}h][${a.category}${eidPart}] ${a.summary}`;
        auditList.appendChild(div);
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
    switchEntityBtn.disabled = !isLive;
    digitalFocusInput.disabled = !isLive;
    digitalFocusBtn.disabled = !isLive;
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
    setStatus("已断开实时语音连接（V0.4 双时钟、关系图谱与记忆已持久化到本地 SQLite）", "idle");
  }

  async function connect() {
    try {
      setStatus("正在请求麦克风权限并建立实时通道...", "idle");
      await startAudioCapture();
    } catch (err) {
      setStatus(`无法打开麦克风：${err.message || err}`, "idle", true);
      return;
    }

    if (!playCtx) {
      playCtx = new (window.AudioContext || window.webkitAudioContext)({ sampleRate: 24000 });
    }
    if (playCtx.state === "suspended") {
      await playCtx.resume();
    }

    const params = new URLSearchParams({
      instance: instanceSelect.value,
      entity_id: (entityInput.value || "").trim() || "contact_earth",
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
      } else if (msg.type === "suspension_event") {
        const gap = Number(msg.gap_hours || 0).toFixed(2);
        appendMessage("sys", `[D1 休眠断层] 距上次离线已经过真实墙钟 ${gap} 小时，主时与体液已冻结、context_sync 已自然衰减。`);
      } else if (msg.type === "entity_switched") {
        appendMessage("sys", `[联络人切换] 已切换到 entity_id=${msg.entity_id}（独立关系图谱与记忆隔离生效）`);
        setStatus(`已切换至联络人 [${msg.entity_id}] · 随时说话`, "");
      } else if (msg.type === "pulse_event") {
        const parts = [`[心跳 -> ${String(msg.action || "").toUpperCase()}] ${msg.reason || ""}`];
        if (msg.ambivalence) parts.push(`张力: ${msg.ambivalence}`);
        if (msg.affordance_summary) parts.push(`肢体: ${msg.affordance_summary}`);
        if (msg.metabolic_capped) parts.push("已触达代谢上限");
        const note = parts.join(" | ");
        pulseNote.textContent = note;
        appendMessage("sys", note);
      } else if (msg.type === "sleep_event") {
        const rep = msg.report || {};
        const archived = (rep.archived_episodic_ids || []).length;
        const promoted = (rep.promoted_semantic_ids || []).length;
        const plast = rep.slow_plasticity && rep.slow_plasticity.applied ? "气质微调已生效" : "气质保持锚定";
        const note = `${rep.reflection_note || "离线睡眠整理完成"}（冷归档 ${archived} / L1 +${promoted} / ${plast}）`;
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

  switchEntityBtn.addEventListener("click", () => {
    switchEntityLive(entityInput.value);
  });

  entityInput.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && connected) {
      switchEntityLive(entityInput.value);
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

  digitalFocusBtn.addEventListener("click", () => {
    const val = digitalFocusInput.value.trim();
    if (!val || !ws || ws.readyState !== WebSocket.OPEN) return;
    ws.send(JSON.stringify({ type: "digital_context", active_focus: val }));
    appendMessage("sys", `已更新数字世界焦点：${val}`);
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
    instanceSelect.value = metaInfo.default_instance || "embryo_calm";

    if (metaInfo.default_entity_id) {
      entityInput.value = metaInfo.default_entity_id;
    }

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
