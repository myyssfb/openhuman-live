# openhuman-live

**把 [`openHuman`](https://github.com/myyssfb/openHuman) 变成随时可以开口对聊、随时能插话打断的实时语音伙伴**

[![Version](https://img.shields.io/badge/version-0.1.0-blue)](./pyproject.toml)
[![Python](https://img.shields.io/badge/python-%3E%3D3.11-3776ab)](./pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](./LICENSE)

`openhuman-live` 是 `openHuman` 内驱认知内核的独立**全双工实时语音宿主**。

它不是“按住说话 → 等转文字 → 等大模型回 → 再等语音合成”的传统对讲机流程，而是直接接通端到端实时语音流（如阿里云百炼 `Qwen-Omni-Realtime`），让你戴上耳机就能像跟熟人语音聊天一样自然开口、随时插话打断；同时 `openHuman` 作为后台**旁路心智（Sidecar）**持续运转，让它的情绪、防备度、信任感、精力和长期记忆随着每一次对话真实演化。

---

## 你能直接感受到的体验

- **真正的实时 Talking 与随时打断**：浏览器直接以 16kHz PCM 实时上行语音、24kHz PCM 流式播放回复；你一开口插话，服务端 VAD 立即触发 `barge_in`，本地播放队列毫秒级清零，立刻接你的新话头。
- **会记仇、会升温、不会一睁眼失忆**：每轮对话的双边转写会异步喂给后台的 `openHuman` 内核（不挡在语音热路径前），实时更新情绪、关系张力、边界压力和 SQLite 长期记忆，并把最新心态通过 `session.update` 热刷新回正在通话的模型。
- **静音或静置后，它会自己想开口**：支持调用 `openHuman` 的内驱心跳（`pulse(generate=False)`）——当社交冲动或好奇心攒过阈值，它会直接用同一个声音主动找你搭话，而不是永远被动等你先说。
- **同一套壳，随时切换不同人格**：内置切换 `openHuman` 的三个示例主体——**阿苏（熟人朋友）**、**老林（研发同事）**、**十五（内驱探索体）**，自动挂载 `VoiceSurface` 实时口语媒介并保留各自的个人生活底色。
- **可折叠的实时心智观察面板**：右侧随时展开查看当前姿态（`just_talk / casual / solve_together / stop_here`）、情绪/防备/信任/精力进度条、近期与长期记忆，也可以随手修改当前现实情境（Ambient）或手动触发一次心跳/睡眠整理。

---

## 为什么拆成独立项目？（架构边界）

`openHuman` 的定位是**领域无关、媒介无关的纯认知内核**，不应该混入麦克风采集、音频重采样、浏览器前端或某一家厂商的实时 WebSocket 协议。因此两者彻底解耦：

- **`openHuman`（纯心智内核）**：零音频、零 WebSocket 依赖，只暴露通用的 Sidecar 接口（`observe()`、`render_system_context()`、`pulse(generate=False)`）与纯文本 `VoiceSurface` 插件。
- **`openhuman-live`（本项目，实时语音宿主）**：专心做好低延迟全双工音频链路、打断控制、实时网页界面和 `Qwen-Omni-Realtime` 协议桥接。

```mermaid
flowchart LR
  Mic["浏览器麦克风\nAudioWorklet 16kHz PCM"] -->|Binary WS| Proxy["openhuman-live\nFastAPI 桥接服务"]
  Proxy -->|Base64 Audio| RT["Qwen-Omni-Realtime\n全双工语音热路径"]
  RT -->|24kHz PCM + Barge-in| Proxy
  Proxy -->|Binary WS| Spk["浏览器实时播放\n打断毫秒级清队列"]

  RT -.->|双边语音转写| Mind["openHuman Sidecar\nobserve() / pulse() / SQLite"]
  Mind -.->|session.update 热更新心态与记忆| RT
  Mind -.->|实时遥测| HUD["右侧心智面板\n情绪 / 关系 / 记忆"]
```

---

## 快速开始（macOS / Linux / Windows）

仅需 Python `>= 3.11` 与 [`uv`](https://github.com/astral-sh/uv)，零 Docker、零外部数据库。

### 1. 拉取代码并安装依赖

推荐把 `openHuman` 和 `openhuman-live` 放在同一上级目录下（默认以可编辑模式联动开发）：

```bash
git clone https://github.com/myyssfb/openHuman.git
git clone https://github.com/myyssfb/openhuman-live.git

cd openhuman-live
uv sync --extra dev
```

*(如果只想单独拉取 `openhuman-live`，也可以在创建环境后执行 `uv pip install "git+https://github.com/myyssfb/openHuman.git"`。)*

### 2. 配置百炼 Realtime Key

```bash
cp .env.example .env
```

编辑 `.env`，至少填写 `DASHSCOPE_API_KEY`（默认连阿里云百炼实时语音接口，也可以替换为你的专属工作空间 `wss://` 域名）：

```env
DASHSCOPE_API_KEY=your-dashscope-api-key
LIVE_REALTIME_URL=wss://dashscope.aliyuncs.com/api-ws/v1/realtime
LIVE_MODEL=qwen3.8-omni-flash-realtime
LIVE_VOICE=Tina
LIVE_VAD_TYPE=server_vad

LIVE_INSTANCE=warm_companion
LIVE_DB_PATH=data/openhuman_live.db
```

> **可选增强**：如果不填 `.env` 里的 `OPENHUMAN_*`，`openHuman` 旁路心智会以 100% 本地启发式分类 + SQLite 词法记忆运行（零额外 API 费用与延迟）；填入 OpenAI 兼容网关与 Embedding 模型后，后台会自动启用 LLM 事件分类、离线睡眠记忆提炼和向量语义检索。

### 3. 启动并开始实时对聊

```bash
uv run openhuman-live --open
```

默认打开 `http://127.0.0.1:8765`（支持 `--port`、`--instance`、`--model`、`--voice`、`--db` 参数）。点击 **「开始实时对话」** 并允许麦克风权限即可开口说话——**强烈建议佩戴耳机**，避免外放回声误触发打断。

---

## 常用命令行参数与测试

```bash
# 指定人格与音色启动
uv run openhuman-live --instance workplace_twin --voice Ethan --open

# 指定更强理解力的实时模型对比
uv run openhuman-live --model qwen3.5-omni-plus-realtime --open

# 运行本地单元测试（无需 API Key）
uv run pytest -v
```

---

## 项目结构

```text
openhuman-live/
├── openhuman_live/
│   ├── config.py           # 零依赖 .env 与环境变量读取
│   ├── mind.py             # LiveMindSession：线程安全的 openHuman 旁路封装与遥测
│   ├── realtime_bridge.py  # Qwen-Omni-Realtime 双向音频/转写/打断/心跳桥接
│   ├── server.py           # FastAPI Web 服务与 /ws/live 端点
│   ├── cli.py              # openhuman-live 启动入口
│   └── static/
│       ├── index.html      # 实时对话主界面 + 可折叠心智观察面板
│       ├── app.js          # WebSocket 客户端 + 24kHz 低延迟播放与打断清队列
│       └── pcm-worklet.js  # AudioWorklet 48kHz/44.1kHz -> 16kHz PCM16 实时重采样
├── tests/                  # 离线单测（心智旁路、协议载荷、WebSocket 容错）
├── .env.example
└── pyproject.toml
```

---

## 依赖与致谢

- 认知内核：[openHuman](https://github.com/myyssfb/openHuman)（内驱状态总线、记忆心态偏移、自主心跳与 `VoiceSurface` 插件）
- 实时全双工语音模型协议：阿里云百炼 [Qwen-Omni-Realtime](https://help.aliyun.com/zh/model-studio/)（`qwen3.8-omni-flash-realtime` / `qwen3.5-omni-plus-realtime` 等）
- 核心开源库：[FastAPI](https://fastapi.tiangolo.com/)、[Uvicorn](https://www.uvicorn.org/)、[websockets](https://websockets.readthedocs.io/)、[Pydantic](https://docs.pydantic.dev/)、[pytest](https://docs.pytest.org/)

## License

MIT
