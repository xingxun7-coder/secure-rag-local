<div align="center">

# 🛡️ secure-rag

**100% 离线 · 坐标级溯源 · 审计脱敏的私有化合规 RAG**

把敏感文档丢进本地，问什么都能答——且每句回答都能追到 **文件名 / 第 X 页 / 坐标 (x, y)**，查不到就拒答，绝不编造。

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-blue.svg)](https://www.python.org/)
[![Ollama](https://img.shields.io/badge/Ollama-required-green.svg)](https://ollama.com/)
[![100% Offline](https://img.shields.io/badge/100%25-Offline-success.svg)](#)
[![Stars](https://img.shields.io/github/stars/xingxun7-coder/secure-rag-private-rag-kernel?style=social)](https://github.com/xingxun7-coder/secure-rag-private-rag-kernel/stargazers)

[English](README_EN.md) · 简体中文

</div>

---

## ✨ 这是什么

`secure-rag` 是一个**单文件、全本地、可审计**的 RAG（检索增强生成）问答内核，专为「文档不能上网、回答必须可溯源、行为必须可留痕」的场景设计——政企内部资料、科研档案、金融研报、法律卷宗、医疗病历……装上 Ollama 就能跑，**一个字符都不出你的机器**。

它不是又一个 LangChain 壳子。三个真正不同的地方：

| | 普通离线 RAG | secure-rag |
|---|---|---|
| 溯源精度 | 「来自某文档」 | **到页、到坐标 `(x, y)`** |
| 审计日志 | 明文存问题 | **仅存 MD5 哈希**，脱敏留痕 |
| 查不到时 | 模型自由发挥（幻觉） | **强制兜底拒答**，禁止编造 |

---

## 🎬 效果演示

> 录制 `docs/demo.gif` 后替换此处。先用下面的真实终端输出感受效果（基于内置 `data/sample.pdf`）：

```text
🛡️  secure-rag · 离线私有化合规 RAG（v1.1.0）| 全本地离线
======================================================================
📝 数据目录 ：/data
🗃️  向量库   ：/chroma_db
🤖 对话模型 ：qwen2-fast
🧬 嵌入模型 ：bge-m3
🔗 Ollama   ：http://127.0.0.1:11434
======================================================================
🎉 RAG 系统就绪！开始提问吧。

👤 你：11000 米水深试验是何时完成的？应变峰值是多少？
🤖 答：2024 年 3 月，项目组完成 Ti-6Al-4V 钛合金球形壳体在 11000 米水深
模拟条件下的耐压试验，实测应变峰值为 0.42%，未发生屈曲。
【来源：sample.pdf 第1页 坐标(x:56,y:168)】

📎 溯源信息：
   ✅ 文件：sample.pdf | 页码：1 | 坐标：(x:56,y:168)
⏱️  耗时：2.14 秒

👤 你：首选壳体材料是什么？为什么？
🤖 答：首选壳体材料是 Ti-6Al-4V 钛合金。原因：其密度更低（4.43 g/cm3），
同时屈服强度（825 MPa）足以满足 11000 米全海深工况，综合性能优于高强钢。
【来源：sample.pdf 第2页 坐标(x:56,y:84)】

👤 你：月球基地选址在哪？
🤖 答：未收录相关信息（知识库无匹配文档，禁止编造）   ← 无依据时强制拒答，杜绝幻觉
```

也有浏览器界面（`python webui.py`）：回答下方直接列出每条溯源的文件 / 页码 / 坐标。

---

## 🧠 核心特性

- 🔒 **100% 离线** —— Ollama 本地跑 `bge-m3` + `qwen2-fast`，文档、问题、回答全程不出网。
- 🎯 **坐标级溯源** —— 用 pypdf 按需提取文本坐标，回答标注到 `文件 第X页 (x:y)`，可定位到原文位置。
- 🛡️ **防幻觉强约束** —— Prompt 硬约束 + 兜底规则：参考资料为空或无依据时，**必须**回复「未收录相关信息，禁止编造」。
- 📝 **审计全脱敏** —— 每次查询落盘审计日志，但只存问题 MD5 哈希前 8 位 + 召回数 + 溯源，**不存原文**，满足合规留痕。
- 📄 **智能 PDF 解析** —— 优先 `UnstructuredPDFLoader`（同 AnythingLLM，按段落/标题/表格解析），失败降级 `PyPDFLoader`。
- 🌐 **中英双语** —— 嵌入用 `bge-m3`（中英双语），Prompt 要求英文资料用中文作答，术语保留原文。
- 🧩 **单文件内核** —— 核心逻辑 ~600 行，易读、易改、易二开，适合做私有化底座。
- ⚡ **建库提速** —— 坐标按需提取（仅检索到时才算），建库只做切片 + 嵌入；绕过 ollama Python 客户端 bug，直连 HTTP API。

---

## 🆚 与同类对比

| 特性 | secure-rag | Dify | FastGPT | AnythingLLM |
|---|:---:|:---:|:---:|:---:|
| 形态 | 单文件内核 | 应用平台 | 应用平台 | 桌面/服务 |
| 100% 离线 | ✅ 原生 | ⚠️ 需配置 | ⚠️ 需配置 | ✅ |
| 溯源精度 | ✅ 到坐标 (x,y) | 文档级 | 文档级 | 文档级 |
| 审计脱敏 | ✅ 仅哈希 | 明文日志 | 明文日志 | 无 |
| 无依据拒答 | ✅ 强制兜底 | 靠提示词 | 靠提示词 | 靠提示词 |
| 代码量 | ~600 行易改 | 大型工程 | 大型工程 | 大型工程 |

> secure-rag 不替代平台型产品，而是**轻量合规内核**：要快速搭一个可溯源、可审计、能二开的本地问答，它是最低成本起点。对比信息欢迎 PR 修正。

---

## 🚀 30 秒上手

**前置**：安装 [Ollama](https://ollama.com/)，拉两个模型：

```bash
ollama pull bge-m3        # 中英双语嵌入
ollama pull qwen2-fast    # 加速版对话模型
```

**安装依赖**（建议虚拟环境）：

```bash
pip install -r requirements.txt
```

**开跑**（已内置 `data/sample.pdf`，无需准备数据）：

```bash
# 命令行问答
python agent_system.py

# 或浏览器界面（需额外装 gradio）
pip install -r requirements-webui.txt
python webui.py          # 自动打开 http://127.0.0.1:7860
```

**换成自己的文档**：把 PDF 丢进 `data/` 目录（`data/*.pdf` 已被 `.gitignore` 忽略，你的文档不会被上传），首次提问自动重建向量库。

---

## 🏗️ 工作原理

```
用户提问
   │
   ▼
[合规审计] ── 仅记问题 MD5 哈希，不存原文
   │
   ▼
[向量检索] bge-m3 嵌入 → Chroma 召回 Top-K 片段
   │
   ▼
[坐标溯源] pypdf 按需提取每段文本的 (x, y) 坐标
   │
   ▼
[防幻觉生成] qwen2-fast + 强约束 Prompt（无依据则拒答）
   │
   ▼
回答 + 【来源：文件名 第X页 坐标(x:y)】
```

---

## ⚙️ 配置

均可通过环境变量覆盖，方便容器化部署：

| 变量 | 默认 | 说明 |
|---|---|---|
| `OLLAMA_HOST` | `127.0.0.1` | Ollama 服务地址 |
| `OLLAMA_PORT` | `11434` | Ollama 服务端口 |
| `WEBUI_HOST` | `127.0.0.1` | 网页 demo 监听地址 |
| `WEBUI_PORT` | `7860` | 网页 demo 端口 |

代码内常量（`agent_system.py` 顶部）：`EMBEDDING_MODEL`、`LLM_MODEL`、`CHUNK_SIZE`、`CHUNK_OVERLAP`、`RETRIEVE_TOP_K`、`HISTORY_ROUND`、`DEBUG_MODE`。把 `DEBUG_MODE = True` 可打印召回原文 + 坐标，方便调试。

---

## 📁 项目结构

```
secure-rag/
├── agent_system.py         # RAG 内核（单文件，~600 行）
├── webui.py                # Gradio 网页 demo（可选）
├── requirements.txt        # 核心依赖
├── requirements-webui.txt  # 网页 demo 依赖（gradio）
├── data/
│   └── sample.pdf          # 合成示例 PDF（开箱即跑，可删）
├── scripts/
│   └── make_sample.py      # 示例 PDF 生成脚本
├── LICENSE                 # MIT
└── README.md
```

---

## 🗺️ Roadmap

- [x] 离线 RAG 内核 + 坐标溯源 + 审计脱敏
- [x] Gradio 网页 demo
- [x] 中英双语 README
- [ ] webui 流式输出
- [ ] 多格式支持（Word / Markdown / Excel）
- [ ] Docker 一键部署
- [ ] 多知识库隔离 + 权限管控
- [ ] 溯源点击跳转 PDF 高亮位置

---

## 💬 定制与私有化部署

`secure-rag` 是轻量内核，特别适合做**政企 / 科研 / 金融 / 法律 / 医疗**场景的私有化合规问答底座。如果你需要：

- 多知识库隔离、细粒度权限管控
- Docker / 内网一键部署
- Word / Excel / 扫描件 OCR 等更多格式
- 与现有 OA / 知识库 / 审批系统集成
- 溯源点击跳转、PDF 高亮定位
- 国产化适配（信创、麒麟、鲲鹏）

欢迎联系交流 👉 **邮箱 `xingxun7@gmail.com`** 或提 [Issue](https://github.com/xingxun7-coder/secure-rag-private-rag-kernel/issues)。

---

## 🤝 贡献

欢迎提 Issue / PR。特别是：更多文档格式 loader、溯源跳转、性能优化、对比表修正。

---

## 📄 License

[MIT](LICENSE) — 随便用，但请保留版权声明。涉及敏感场景部署时，合规责任由部署方自负。

---

<div align="center">

如果对你有帮助，点个 ⭐ 让更多人看到～

[![Star](https://img.shields.io/github/stars/xingxun7-coder/secure-rag-private-rag-kernel?style=social)](https://github.com/xingxun7-coder/secure-rag-private-rag-kernel/stargazers)

</div>
