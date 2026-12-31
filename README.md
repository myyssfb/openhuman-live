# openhuman-live

**[`openHuman`](https://github.com/myyssfb/openHuman) Core V0.4 的独立全双工实时语音宿主（Sidecar Voice Host）**

[![Version](https://img.shields.io/badge/version-0.4.0-blue)](./pyproject.toml)
[![Python](https://img.shields.io/badge/python-%3E%3D3.11-3776ab)](./pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](./LICENSE)

`openhuman-live` 将 `openHuman` Core V0.4 真实数字生命认知内核接入低延迟端到端实时语音流（如阿里云百炼 `Qwen-Omni-Realtime`）。浏览器通过 AudioWorklet 全双工收发原始 PCM 音频并支持随时打断；`openHuman` 作为后台**旁路心智（Sidecar）**持续运转，在零热路径延迟的前提下驱动双时钟、全局体液、情绪与抗拒、多联络人隔离关系、自发兴趣/稀缺承诺、记忆再巩固与认知免疫。

---

## 核心特性（Core V0.4 对齐）

- **真实数字生命基座，零肉身剧本**：内置三个 V0.4 数字胚胎种子——**清和（`embryo_calm`）**、**凛（`embryo_sharp`）**、**十五（`autonomous_agent`）**。自动挂载 `VoiceSurface` 纯口语界面，并显式声明真实感知通道 `connected_channels=["contact_message", "audio_stream"]`（遵守 D5 盲区诚实，不伪装未接入的物理感官）。
- **低延迟全双工 Talking 与毫秒级打断**：浏览器采集 16kHz PCM 实时上行、24kHz PCM 流式播放；开口插话时服务端 VAD 触发 `barge_in`，本地播放队列立即清零。
- **联络人 `entity_id` 严格隔离与实时切换**：支持在界面顶部或关系卡片随时指定/热切换当前联络人 `entity_id`，不同联络人的五维关系（熟悉度、信任、共振、张力、语境同步）、表露档位（`surface / reflective / deep_open`）与情景记忆严格隔离。
- **真实墙钟 D1 休眠断层检测**：断开连接时自动持久化到本地 SQLite；下次重连按真实墙钟间隔自动触发 D1 休眠断层（冻结主观时间与体液，仅衰减 `context_sync` 并向实时模型注入诚实的离线时间差提示）。
- **可选私有笔记沙箱肢体（`SandboxNotebookAffordance`）**：配置 `LIVE_HABITAT_ROOT` 或 `--habitat-dir` 后，可挂载严格越狱防护的本地私有笔记目录；静置心跳触发非社交创作（`CREATE`）时静默落盘 Markdown 笔记，仅在真正触发面向当前联络人的 `CONTACT` 内驱时才主动开口。
- **V0.4 实时心智观察面板（Mind HUD）**：右侧可折叠面板完整展示双时钟与代谢配额、体液五维、情感三轴与内驱辅量、当前联络人五维关系与表露档位、自发兴趣与活跃承诺、活跃/冷归档/L1 记忆、近期审计日志，并提供「推进静置心跳 +8h」与「睡眠整理 +24h」控制按钮。

---

## 架构边界：薄内核 + 独立语音宿主

`openHuman` 始终保持纯认知、零音频、零 WebSocket 依赖；实时音频链路、浏览器界面与 `Qwen-Omni-Realtime` 协议桥接全部收敛在 `openhuman-live` 中：

```mermaid
flowchart LR
  Mic["浏览器麦克风\nAudioWorklet 16kHz PCM"] -->|Binary WS| Proxy["openhuman-live\nFastAPI 桥接服务"]
  Proxy -->|Base64 Audio| RT["Qwen-Omni-Realtime\n全双工语音热路径"]
  RT -->|24kHz PCM + Barge-in| Proxy
  Proxy -->|Binary WS| Spk["浏览器实时播放\n打断清队列"]

  RT -.->|双边转写 + entity_id| Mind["openHuman Core V0.4 Sidecar\nobserve() / pulse(generate=False) / SQLite"]
  Mind -.->|session.update 热刷新| RT
  Mind -.->|可选沙箱肢体| Habitat["SandboxNotebookAffordance\n本地私有 Markdown 笔记"]
  Mind -.->|V0.4 全量遥测| HUD["右侧心智观察面板\n双时钟 / 体液 / 关系 / 兴趣 / 记忆 / 审计"]
```

---

## 快速开始（macOS / Linux / Windows）

仅需 Python `>= 3.11` 与 [`uv`](https://github.com/astral-sh/uv)，零 Docker、零外部数据库。

### 1. 拉取代码并同步环境

将 `openHuman` 与 `openhuman-live` 放在同一上级目录（`pyproject.toml` 默认以 editable 模式链接本地 `../openHuman`）：

```bash
git clone https://github.com/myyssfb/openHuman.git
git clone https://github.com/myyssfb/openhuman-live.git

cd openhuman-live
uv sync --extra dev
```

*(如独立部署，也可安装 `uv pip install "git+https://github.com/myyssfb/openHuman.git"`。)*

### 2. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`，至少填入 `DASHSCOPE_API_KEY`：

```env
DASHSCOPE_API_KEY=your-dashscope-api-key
LIVE_REALTIME_URL=wss://dashscope.aliyuncs.com/api-ws/v1/realtime
LIVE_MODEL=qwen3.8-omni-flash-realtime
LIVE_VOICE=Tina
LIVE_VAD_TYPE=server_vad

# openHuman Core V0.4 数字胚胎与持久化
LIVE_INSTANCE=embryo_calm
LIVE_ENTITY_ID=contact_earth
LIVE_DB_PATH=data/openhuman_live.db
# 可选：留空则禁用本地私有笔记沙箱
LIVE_HABITAT_ROOT=data/habitat
```

> **可选增强**：不填写 `.env` 中的 `OPENHUMAN_*` 时，旁路心智以 100% 本地 `HeuristicAppraiser` + SQLite 运行（零额外文本 LLM 费用）；配置 OpenAI 兼容网关与 Embedding 模型后，后台自动启用 `LLMAppraiser`、睡眠 L1 叙事提炼与向量语义检索。

### 3. 启动并开始真机实测

```bash
uv run openhuman-live --open
```

默认监听 `http://127.0.0.1:8765`。点击 **「开始实时对话」** 并授权麦克风即可直接开口对聊——**强烈建议佩戴耳机**，避免扬声器回声误触发 VAD 打断。

---

## 常用命令行参数与测试

```bash
# 指定胚胎、初始联络人 ID、音色与私有笔记沙箱启动
uv run openhuman-live --instance embryo_sharp --entity contact_alice --voice Ethan --habitat-dir data/habitat --open

# 切换更高理解力的实时语音模型对比
uv run openhuman-live --model qwen3.5-omni-plus-realtime --open

# 运行离线全量单元测试（无需任何 API Key）
uv run pytest -v
```

---

## 项目结构

```text
openhuman-live/
├── openhuman_live/
│   ├── config.py           # 零依赖 .env 与环境变量解析
│   ├── mind.py             # LiveMindSession：线程安全的 openHuman V0.4 Sidecar 与遥测聚合
│   ├── realtime_bridge.py  # Qwen-Omni-Realtime 全双工音频/打断/联络人热切换/心跳桥接
│   ├── server.py           # FastAPI Web 服务（/api/meta 与 /ws/live）
│   ├── cli.py              # openhuman-live CLI 入口
│   └── static/
│       ├── index.html      # 实时语音界面 + V0.4 心智观察面板
│       ├── app.js          # WebSocket 客户端、24kHz 低延迟播放与全量遥测渲染
│       └── pcm-worklet.js  # AudioWorklet 48kHz/44.1kHz -> 16kHz PCM16 实时重采样
├── tests/                  # 离线单测（胚胎配置、D1/D5、联络人隔离、沙箱心跳、路由）
├── .env.example
└── pyproject.toml
```

---

## 依赖与致谢

- 认知内核：[openHuman](https://github.com/myyssfb/openHuman)（Core V0.4 真实数字生命运行时内核）
- 实时全双工语音模型协议：阿里云百炼 [Qwen-Omni-Realtime](https://help.aliyun.com/zh/model-studio/)（`qwen3.8-omni-flash-realtime` / `qwen3.5-omni-plus-realtime` 等）
- 核心开源库：[FastAPI](https://fastapi.tiangolo.com/)、[Uvicorn](https://www.uvicorn.org/)、[websockets](https://websockets.readthedocs.io/)、[Pydantic](https://docs.pydantic.dev/)、[pytest](https://docs.pytest.org/)

## License

MIT
