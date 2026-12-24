# Loom 工作台 · Loom Workbench

> 把「对话、多角色团队、知识库、工具」收进一张工作台的智能体应用。
> 一个后端 + 一个前端，本地即可运行；桌面端（Windows / macOS）、安卓、鸿蒙都有对应客户端。

界面语言：**简体中文**（含智能体名字、团队角色、字段名全中文）。

![对话界面](shots/01-chat.png)

---

## 下载安装包（不用编译）

👉 **[Releases · v1.0.0](https://github.com/justningjx/loom-workbench/releases/tag/v1.0.0)**

| 文件 | 平台 | 说明 |
| --- | --- | --- |
| `Loom-Workbench-1.0.0-Setup-x64.exe` | Windows 10/11 x64 | 双击安装 |
| `Loom-Workbench-1.0.0-Portable-x64.exe` | Windows 10/11 x64 | 免安装便携版 |
| `Loom-Workbench-1.0.0-mac-arm64.dmg` | macOS（M 系列） | 未签名：右键 →「打开」 |
| `Loom-Workbench-1.0.0-mac-x64.dmg` | macOS（Intel） | 同上 |
| `Loom-Workbench-1.0.0-linux-x86_64.AppImage` | Linux x86_64 | `chmod +x` 后运行 |
| `Loom-Workbench-1.0.0-android-debug.apk` | 安卓 7.0+ | 直接安装（debug 签名） |
| `loom-harmony-source.zip` | 鸿蒙 | DevEco Studio 打开 → 签名构建 `.hap`（见 `harmony/README.md`） |

桌面端安装包 100 MB 左右是正常的：里面打包了 Python 运行时 + FastAPI + 检索/工具引擎，装完不用再装环境。
手机端是客户端形态，先在电脑或服务器跑起后端（`./run.sh`），再在 App 里填地址，例如 `http://192.168.1.10:8123`。

## 一、它融合了哪些开源项目的长处

| 来源项目 | 它擅长什么 | 在 Loom 里的落点 |
| --- | --- | --- |
| [omnigent](https://github.com/omnigent-ai/omnigent) | 元框架：多 harness 会话、策略与审批、跨端续接 | 会话即工作台；工具风险分级 + 审批卡片；同一会话在电脑/手机/鸿蒙上继续 |
| [crewAI](https://github.com/crewAIInc/crewAI) | 角色 / 任务 / 流程的协作语义 | 「团队编排」：角色卡（目标、背景、工具）+ 任务流水线，顺序接力交付 |
| [anything-llm](https://github.com/Mintplex-Labs/anything-llm) | 文档工作区 + 开箱即用的知识库体验 | 「知识库」：空间 → 上传 → 切块 → 检索测试，回答带 `[n]` 出处 |
| [browser-use](https://github.com/browser-use/browser-use) | 让模型操作网页 | 「网页阅读 / 联网搜索」工具，工具调用过程可视化 |
| [Composio](https://github.com/ComposioHQ) | 第三方工具统一接入与鉴权 | 「工具中心」：开关、风险等级、审批开关，MCP / HTTP 工具可扩展 |
| [orca](https://gitcode.com/GitHub_Trending/orca48/orca) | 多智能体协作编排的产品化形态 | 团队视图 + 运行控制台，按角色实时输出 |

**取舍**：编排只做「顺序流水线」，知识库只做「BM25 + 本地索引」，工具只做「少而精 + 强审批」。
目的不是功能最全，而是**一张每天愿意打开的工作台**。

---

## 二、30 秒跑起来

### 方式 A：本机直接跑（需要 Python 3.10+）

```bash
cd loom
./run.sh                 # 默认 http://127.0.0.1:8123
# 或指定端口
PORT=9000 ./run.sh
```

Windows：

```powershell
cd loom
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 0.0.0.0 --port 8123
```

打开 <http://127.0.0.1:8123>，**首次进入就是演示模式**：不填密钥也能完整体验对话、团队、知识库、工具审批。

### 方式 B：Docker

```bash
cd loom/server
docker compose up -d --build     # 数据落在 ../data
```

### 方式 C：桌面安装包

见「四、四个平台怎么打包」。

---

## 三、接入真实模型

进入 **设置 → 模型连接**：选预设（或填自定义 OpenAI 兼容网关）→ 填接口地址、模型名、密钥 → **关闭「演示模式」** → 保存 → 测试连接。

| 服务商 | 接口地址 | 模型示例 |
| --- | --- | --- |
| 火山方舟 · 豆包 | `https://ark.cn-beijing.volces.com/api/v3` | `doubao-seed-1-6-250615` |
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` |
| Moonshot Kimi | `https://api.moonshot.cn/v1` | `kimi-k2-0905-preview` |
| 阿里云百炼 | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4.1-mini` |
| 本地 Ollama | `http://localhost:11434/v1` | `qwen3:8b` |

密钥只写入本机 `data/config.json`，不会上传；也可用环境变量 `LOOM_API_KEY` / `LOOM_BASE_URL` / `LOOM_MODEL` 覆盖。

---

## 四、四个平台怎么打包

| 平台 | 产物 | 怎么做 | 状态 |
| --- | --- | --- | --- |
| Windows | `.exe` 安装包 + 便携版 | GitHub Actions 自动构建，或本机 `cd desktop && npm i && npm run dist:win` | 工程就绪，需在 Windows 上执行一次构建 |
| macOS | `.dmg`（Intel + Apple Silicon） | `npm run dist:mac`（需 macOS） | 工程就绪 |
| 安卓 | `.apk` | `cd android && gradle assembleDebug`，或推送后由 CI 产出 | 工程就绪，可自行签名 |
| 鸿蒙 | `.hap` | 用 DevEco Studio 打开 `harmony/`，一键自动签名后 Build | 源码就绪，签名必须由你的华为账号完成 |
| 任意浏览器 | PWA | 直接访问服务地址 → 浏览器「添加到主屏幕」 | 已支持（含离线壳） |

### 桌面端原理

Electron 壳 + PyInstaller 打好的 Python 后端：

```
desktop/
├─ main.js            主进程：找空闲端口 → 拉起后端 → 健康检查 → 开窗
├─ backend_entry.py   后端启动入口（打包后的 --port 参数）
├─ build_backend.py   把 app.py + core + web + seed 打成单文件可执行
└─ package.json       electron-builder：nsis / dmg / AppImage
```

```bash
cd desktop
python build_backend.py      # 生成 backend-dist/loom-backend(.exe)
npm install
npm run dist                 # 当前系统对应的安装包 → desktop/dist/
```

macOS 未签名时首次打开需右键 →「打开」；正式分发需要 Apple Developer 证书与公证。

### 安卓客户端

`android/` 是一个原生 WebView 壳（Kotlin，无第三方依赖）：首次启动填后端地址（如 `http://192.168.1.10:8123`），
支持文件上传、返回键回退、切换服务器。构建：

```bash
cd android
gradle assembleDebug
# → app/build/outputs/apk/debug/app-debug.apk
```

> 手机与后端需在同一网络。要在公网使用，请把后端部署到服务器并套 HTTPS。

### 鸿蒙客户端

`harmony/` 是 ArkTS 工程，用 `Web` 组件加载同一套界面。步骤见 [harmony/README.md](harmony/README.md)：
DevEco Studio 打开 → 自动签名 → Build Hap。HarmonyOS 4.x 及以下也可以直接装安卓 APK。

---

## 五、功能地图

**对话**
- 流式输出、Markdown 渲染、代码块高亮
- 工具调用过程可视化（参数、结果、耗时、成功/失败）
- 检索到的资料以 `[n]` 上标 + 来源卡片呈现，点开看原文段落
- 高风险工具先弹审批卡：允许一次 / 总是允许 / 拒绝

**团队（多智能体）**
- 角色卡：名字、角色、目标、背景、可用工具
- 任务流水线：顺序接力，前序产出作为后序输入
- 运行控制台：按角色实时流式输出，结果自动落回会话

**知识库**
- 多空间；PDF / Word / Markdown / TXT / HTML 上传（≤25MB/个）
- 本地切块 + BM25 检索，零外部依赖、完全离线
- 检索测试面板：直接看会命中哪些段落

**工具中心**
- 7 个内置工具：知识库检索、联网搜索、网页阅读、计算器、写入笔记、代码执行、HTTP 请求
- 风险分级（低/中/高）、逐个开关、是否强制审批
- 全局审批策略：仅高风险 / 每次调用 / 全部放行

**其他**
- 会话搜索、置顶、删除；上下文抽屉（本次检索、可用工具、会话信息）
- 浅色 / 深色主题；窄屏自适应（手机浏览器可直接用）
- 全部数据在 `data/`：`loom.db`（会话/索引元数据）+ `uploads/`（原文件）

---

## 六、代码结构

```
loom/
├─ app.py                  FastAPI 入口：REST + SSE
├─ core/
│  ├─ config.py            配置（data/config.json，支持环境变量）
│  ├─ store.py             SQLite：会话/消息/智能体/团队/知识库/审批
│  ├─ llm.py               OpenAI 兼容流式客户端 + 演示引擎
│  ├─ tools.py             工具注册表、风险分级、SSRF 防护
│  ├─ rag.py               切块 + 纯 Python BM25
│  ├─ orchestrator.py      单智能体工具循环 + 团队流水线 + 审批等待
│  └─ seed.py              首次启动灌入示例文档
├─ web/                    原生 ES Module 前端（无构建步骤）
├─ seed/                   示例知识库（团队手册 / 产品 FAQ / 竞品速览）
├─ desktop/                Electron + PyInstaller
├─ android/                安卓 WebView 客户端
├─ harmony/                鸿蒙 ArkTS 客户端
├─ server/                 Docker 部署
└─ .github/workflows/      CI：三平台桌面包 + APK
```

技术取舍：**不用 Node 构建前端**，一个 Python 进程 + 静态文件即可跑；后端只依赖 FastAPI / httpx / pypdf / python-docx。

---

## 七、数据与隐私

- 会话、文档、索引默认全部在本机 `data/`，换机器整目录拷走即可。
- 只有调用真实模型时，才会把「系统提示 + 相关对话 + 检索片段」发给你配置的模型服务。
- 演示模式不发任何网络请求。
- 代码执行、HTTP 请求这两个高风险工具默认关闭；开启后仍会逐次审批，且做了内网地址拦截。

---

## 八、常见问题

**Q：没有 API Key 能玩吗？**
能。默认演示模式，会真实执行知识库检索与计算器，网络类工具给占位结果并明确标注。

**Q：为什么团队只能顺序执行？**
顺序流水线覆盖了调研、写作、评审这类 80% 场景，且结果可解释。分层（hierarchical）与并行在路线图里。

**Q：知识库为什么不用向量库？**
小团队几百篇文档，BM25 足够且零依赖。文档量大时再换 embedding，接口已留好（`rag.search`）。

**Q：手机上打不开？**
确认手机与电脑同一网络、电脑防火墙放行端口；用电脑的局域网 IP（`ipconfig` / `ifconfig`）而不是 `127.0.0.1`。

**Q：Windows 上打包失败？**
先 `python desktop/build_backend.py` 单独验证后端可执行文件能否生成，再 `npm run dist:win`。

---

## 九、路线图

- [ ] 团队并行 / 分层编排，角色间互相评审
- [ ] 向量检索与重排（可选开关）
- [ ] MCP 标准工具接入（stdio / http）
- [ ] 会话分享与多人协作
- [ ] 鸿蒙正式签名包与 CI 产物

## 十、许可

MIT。欢迎在你的仓库里继续改：`git remote add origin https://github.com/justningjx/<repo>.git`。