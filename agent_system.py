# -*- coding: utf-8 -*-
"""
secure-rag · 离线私有化合规 RAG 智能问答系统（v1.1.0）

✅ 全离线运行 | ✅ 路径动态化
✅ 无 PPT 冗余代码 | ✅ 防幻觉强约束 + 兜底规则
✅ 调试模式打印召回原文 + 坐标
✅ 审计日志全链路脱敏
✅ 查询时按需提取 PDF 坐标（建库提速）
✅ 绕过 ollama Python 客户端 bug（直接 HTTP API 调用）
✅ UnstructuredPDFLoader（同 AnythingLLM），解决 PDF 解析不全

离线部署前置要求：
1. Python >= 3.9
2. 离线依赖：pip install --no-index --find-links=./wheels langchain-community langchain-text-splitters langchain-chroma pypdf requests unstructured[local-inference] langchain-core langchain-ollama
3. 拉取模型：ollama pull bge-m3 && ollama pull qwen2-fast
4. Ollama 服务会自动检测 / 启动
"""

# ==================== 标准库导入 ====================
import os
import sys
import time
import re
import hashlib
import glob
from pathlib import Path
from typing import List, Dict, Any

# ==================== 基础环境配置 ====================

# 1. Windows 中文编码适配
if sys.platform == "win32":
    os.system("chcp 65001 >nul")
    os.environ["PYTHONIOENCODING"] = "utf-8"
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 2. 强制禁用所有代理（内网 / 离线环境刚需）
os.environ["http_proxy"] = ""
os.environ["https_proxy"] = ""
os.environ["HTTP_PROXY"] = ""
os.environ["HTTPS_PROXY"] = ""
os.environ["no_proxy"] = "*"
os.environ["NO_PROXY"] = "*"

# 3. 调试开关（上传 GitHub 后默认关闭，本地开发可改为 True）
DEBUG_MODE = False

# ==================== 全局常量配置 ====================
# 使用脚本所在目录作为基础路径，彻底告别硬编码绝对路径
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CHROMA_PATH = BASE_DIR / "chroma_db"

# Ollama 服务配置（可通过环境变量覆盖，方便 Docker 部署）
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "127.0.0.1")
OLLAMA_PORT = int(os.getenv("OLLAMA_PORT", "11434"))
OLLAMA_URL = f"http://{OLLAMA_HOST}:{OLLAMA_PORT}"

# 模型配置（全文唯一来源，杜绝模型名混乱）
EMBEDDING_MODEL = "bge-m3"      # 中英双语嵌入，解决英文科研文档识别
LLM_MODEL = "qwen2-fast"        # 加速版模型，速度优先 + 防幻觉约束

# 功能配置
AUDIT_LOG = "audit.log"
CHUNK_SIZE = 800                 # 针对科研文档适当加大切片
CHUNK_OVERLAP = 150
RETRIEVE_TOP_K = 6               # 多召回几条，提高命中率
HISTORY_ROUND = 3
EMBED_BATCH_SIZE = 50

# ==================== 直接 HTTP API 调用（绕过 ollama 客户端 bug） ====================

class DirectOllamaEmbeddings:
    """
    直接通过 HTTP API 调用 Ollama 嵌入接口，
    绕过 ollama Python 客户端的端口 / 连接 bug。
    """
    def __init__(self, model: str = EMBEDDING_MODEL, base_url: str = OLLAMA_URL):
        self.model = model
        self.base_url = base_url
        import requests
        self._session = requests.Session()

    def embed_documents(self, texts: List[str]) -> List[List[float]]:
        """批量嵌入文档，失败时逐条降级重试。"""
        all_embeddings: List[List[float]] = []
        for i in range(0, len(texts), EMBED_BATCH_SIZE):
            batch = texts[i:i + EMBED_BATCH_SIZE]
            try:
                r = self._session.post(
                    f"{self.base_url}/api/embed",
                    json={"model": self.model, "input": batch},
                    timeout=120,
                )
                if r.status_code == 200:
                    all_embeddings.extend(r.json()["embeddings"])
                else:
                    # 批量失败 → 逐条重试
                    for t in batch:
                        try:
                            r2 = self._session.post(
                                f"{self.base_url}/api/embed",
                                json={"model": self.model, "input": [t]},
                                timeout=30,
                            )
                            all_embeddings.extend(
                                r2.json()["embeddings"]
                                if r2.status_code == 200
                                else [[0.0] * 1024]
                            )
                        except Exception:
                            all_embeddings.append([0.0] * 1024)
            except Exception:
                for _ in batch:
                    all_embeddings.append([0.0] * 1024)
        return all_embeddings

    def embed_query(self, text: str) -> List[float]:
        """单条查询嵌入。"""
        try:
            r = self._session.post(
                f"{self.base_url}/api/embed",
                json={"model": self.model, "input": [text]},
                timeout=30,
            )
            return r.json()["embeddings"][0] if r.status_code == 200 else [0.0] * 1024
        except Exception:
            return [0.0] * 1024

    @property
    def embedding_dim(self) -> int:
        """BGE-M3 输出维度为 1024。"""
        return 1024


# ==================== 智能 PDF 加载器 ====================

def get_smart_pdf_loader(pdf_path: str):
    """
    智能选择 PDF 加载器：
    1. 优先 UnstructuredPDFLoader（同 AnythingLLM，解析精度最高）
    2. 失败后降级为 PyPDFLoader（稳定性高）
    """
    try:
        from langchain_community.document_loaders import UnstructuredPDFLoader
        print(f"   🧠 使用 UnstructuredPDFLoader 解析: {os.path.basename(pdf_path)}")
        return UnstructuredPDFLoader(
            pdf_path,
            mode="elements",           # 按元素（段落 / 标题 / 表格）解析
            strategy="fast",           # 内网环境 fast 足够
            infer_table_structure=True, # 保留表格结构
        )
    except Exception as e:
        print(f"   ⚠️ Unstructured 加载失败 ({e})，降级为 PyPDFLoader: {os.path.basename(pdf_path)}")
        from langchain_community.document_loaders import PyPDFLoader
        return PyPDFLoader(pdf_path)


# ==================== 独立工具函数 ====================

def check_dependencies() -> None:
    """检查关键依赖是否已安装，缺失则提示离线安装命令并退出。"""
    missing_deps: List[str] = []

    try:
        from langchain_community.document_loaders import PyPDFLoader
    except ImportError:
        missing_deps.append("langchain-community")

    try:
        from langchain_chroma import Chroma  # noqa: F401
    except ImportError:
        missing_deps.append("langchain-chroma")

    try:
        import pypdf  # noqa: F401
    except ImportError:
        missing_deps.append("pypdf")

    try:
        import requests  # noqa: F401
    except ImportError:
        missing_deps.append("requests")

    try:
        from langchain_core.prompts import ChatPromptTemplate  # noqa: F401
    except ImportError:
        missing_deps.append("langchain-core")

    try:
        from langchain_ollama import ChatOllama  # noqa: F401
    except ImportError:
        missing_deps.append("langchain-ollama")

    if missing_deps:
        print("=" * 60)
        print("❌ 缺少离线依赖，请在联网电脑执行：")
        print(f"   pip download -d ./wheels {' '.join(missing_deps)}")
        print("离线安装：")
        print(f"   pip install --no-index --find-links=./wheels {' '.join(missing_deps)}")
        print("=" * 60)
        sys.exit(1)


def log_audit(
    question: str,
    doc_count: int,
    is_fallback: bool = False,
    sources_info: str = "",
) -> None:
    """
    审计日志：记录所有查询行为，满足私有化部署的合规留痕要求。
    日志内容全脱敏（仅存 MD5 哈希，不存原文）。
    """
    try:
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        q_hash = hashlib.md5(question.encode("utf-8", errors="replace")).hexdigest()[:8]
        tag = "【兜底】" if is_fallback else "【命中】"
        log_line = (
            f"[{timestamp}] {tag} 问题哈希:{q_hash} | "
            f"检索文档数:{doc_count} | {sources_info}\n"
        )
        with open(AUDIT_LOG, "a", encoding="utf-8") as f:
            f.write(log_line)
    except Exception:
        pass  # 日志失败不影响主流程


def check_ollama_connection(max_retries: int = 3) -> bool:
    """检测 Ollama 服务是否可达。"""
    import requests
    for _ in range(max_retries):
        try:
            if requests.get(f"{OLLAMA_URL}/api/tags", timeout=3).status_code == 200:
                return True
        except Exception:
            time.sleep(1)
    return False


def start_ollama_if_needed() -> bool:
    """
    若 Ollama 未运行则尝试后台启动；
    返回 True 表示服务可用。
    """
    if check_ollama_connection():
        print(f"✅ [检测] Ollama 已在运行 (端口 {OLLAMA_PORT})")
        return True

    print("⚠️ [自动启动] 尝试后台启动 Ollama ...")
    import subprocess
    try:
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
        subprocess.Popen(
            ["ollama", "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=flags,
        )
        for _ in range(15):
            time.sleep(2)
            if check_ollama_connection():
                print("✅ [自动启动成功] Ollama 已就绪")
                return True
    except Exception as e:
        print(f"❌ 自动启动失败: {e}")

    print("=" * 60)
    print("请手动启动 Ollama：新开窗口执行  ollama serve")
    print("=" * 60)
    return False


def ensure_dirs() -> None:
    """确保数据和向量库目录存在。"""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CHROMA_PATH.mkdir(parents=True, exist_ok=True)


def extract_coords_from_pdf(pdf_path: str, page_num: int, chunk_text: str) -> str:
    """
    按需提取坐标（仅在检索到时才调用，节省建库开销）。
    返回格式：(x:123,y:456)
    """
    try:
        import pypdf
        reader = pypdf.PdfReader(pdf_path)
        if page_num >= len(reader.pages):
            return "(x:0,y:0)"

        page = reader.pages[page_num]
        texts_with_coords: List[tuple] = []

        def visitor_body(text, cm, tm, font_dict, font_size):
            if text and text.strip():
                texts_with_coords.append((text.strip(), tm[4], tm[5]))

        page.extract_text(visitor_text=visitor_body)

        if not texts_with_coords:
            return "(x:0,y:0)"

        # 用 chunk 前 20 字符做锚点匹配
        anchor = chunk_text.strip()[:20].replace("\n", "")
        for text, x, y in texts_with_coords:
            if anchor and anchor in text:
                return f"(x:{int(x)},y:{int(y)})"
        return "(x:0,y:0)"
    except Exception:
        return "(x:0,y:0)"


# ==================== 核心 RAG 代理类 ====================

class SecureRAGAgent:
    """
    离线私有化合规 RAG 问答代理（secure-rag）。

    职责链：
        用户输入 → 合规审计 → 向量检索 → 坐标溯源 → LLM 生成 → 审计落盘
    """

    def __init__(self):
        check_dependencies()
        ensure_dirs()
        if not start_ollama_if_needed():
            sys.exit(1)

        self.embeddings_func = DirectOllamaEmbeddings()
        self.vector_store = self._init_vector_store()
        self.retriever = self.vector_store.as_retriever(
            search_kwargs={"k": RETRIEVE_TOP_K}
        )
        self.rag_chain = self._build_rag_chain()
        self.history: List[Dict[str, str]] = []

    # ---------- 向量库管理 ----------

    def _init_vector_store(self):
        """已有向量库则加载，否则构建。"""
        from langchain_chroma import Chroma

        if CHROMA_PATH.exists() and any(CHROMA_PATH.iterdir()):
            print(f"   📂 加载已有向量库：{CHROMA_PATH}")
            return Chroma(
                persist_directory=str(CHROMA_PATH),
                embedding_function=self.embeddings_func,
                collection_name="secure_kb",
            )

        print("   🔨 未检测到向量库，开始构建 ...")
        return self._build_new_vector_store()

    def _build_new_vector_store(self):
        """扫描 DATA_DIR 下所有 PDF → 解析 → 切片 → 向量化 → 持久化。"""
        from langchain_chroma import Chroma
        from langchain_text_splitters import RecursiveCharacterTextSplitter

        pdf_files = glob.glob(os.path.join(str(DATA_DIR), "*.pdf"))
        if not pdf_files:
            print(f"❌ 错误：{DATA_DIR} 目录下未找到任何 PDF 文件！")
            print("   请将科研 PDF 放入 data/ 目录后重试。")
            sys.exit(1)

        all_docs = []
        for pdf_path in pdf_files:
            loader = get_smart_pdf_loader(pdf_path)
            docs = loader.load()
            for doc in docs:
                doc.metadata["source"] = pdf_path
                doc.metadata["page"] = doc.metadata.get("page_number", 0)
            all_docs.extend(docs)
            print(f"   📄 加载 {os.path.basename(pdf_path)}：{len(docs)} 个原始元素")

        text_splitter = RecursiveCharacterTextSplitter(
            chunk_size=CHUNK_SIZE,
            chunk_overlap=CHUNK_OVERLAP,
            separators=["\n\n", "\n", "。", "！", "？", "；"],
        )
        splits = text_splitter.split_documents(all_docs)
        print(f"   ✂️ 切割为 {len(splits)} 个知识单元")

        print("   🧬 生成向量嵌入（这可能需要几分钟）...")
        texts = [doc.page_content for doc in splits]
        metadatas = [doc.metadata for doc in splits]
        all_embeddings = self.embeddings_func.embed_documents(texts)

        vector_store = Chroma(
            persist_directory=str(CHROMA_PATH),
            embedding_function=self.embeddings_func,
            collection_name="secure_kb",
        )
        vector_store.add_texts(
            texts=texts,
            metadatas=metadatas,
            embeddings=all_embeddings,
        )
        print(f"✅ 向量库构建完成！存储路径：{CHROMA_PATH}")
        return vector_store

    # ---------- Prompt 与链路 ----------

    def _build_rag_chain(self):
        """构建 RAG 链：retriever → 格式化 → Prompt → LLM → 流式输出。"""
        from langchain_core.prompts import ChatPromptTemplate
        from langchain_core.runnables import RunnablePassthrough
        from langchain_core.output_parsers import StrOutputParser
        from langchain_ollama import ChatOllama

        # Prompt 模板（已移除动态变量，避免 LangChain 校验报错）
        prompt = ChatPromptTemplate.from_template(
            f"""
你是合规知识库问答专家，严格遵守以下规则：
1.【核心约束】仅根据【参考资料】回答，严禁编造任何数据、日期、数值、结论、文件名。
2.【强制兜底】若参考资料为空或未找到明确依据，必须回复「未收录相关信息，禁止编造」。
3.【溯源要求】回答末尾必须标注来源，格式：【来源：文件名 第X页 坐标(x:y)】。
4.【中英文处理】参考资料可能为英文，你必须理解英文内容并用中文回答。英文术语保持原文，其余翻译为中文。
5.【优先级】参考资料优先级高于固有知识，冲突时以参考资料为准。
6.【禁止行为】禁止推测、禁止假设、禁止"可能是"、禁止"大概"，只能陈述事实或回复"未收录"。
7.【结构要求】先给出结论，再展开说明。

【历史对话】：
{{history}}

【参考资料】（共{RETRIEVE_TOP_K}条，按相关性排序）：
{{context}}

【当前问题】：
{{question}}

【回答】：
"""
        )

        llm = ChatOllama(
            model=LLM_MODEL,
            base_url=OLLAMA_URL,
            temperature=0.1,
            num_ctx=4096,
            num_batch=512,
        )

        return (
            {
                "context": self.retriever | self._format_docs_with_coords,
                "history": lambda _: "\n".join(
                    [f"问：{h['q']}\n答：{h['a']}" for h in self.history[-HISTORY_ROUND:]]
                ),
                "question": RunnablePassthrough(),
            }
            | prompt
            | llm
            | StrOutputParser()
        )

    # ---------- 文档格式化（带坐标溯源） ----------

    def _format_docs_with_coords(self, docs: list) -> str:
        """将检索到的文档格式化为带坐标溯源的字符串。"""
        formatted_parts: List[str] = []
        for i, doc in enumerate(docs, 1):
            source = doc.metadata.get("source", "未知文件")
            page = doc.metadata.get("page", 0)
            coords = extract_coords_from_pdf(source, int(page), doc.page_content)
            content = doc.page_content.strip()
            formatted_parts.append(
                f"[{i}] 来源：{os.path.basename(source)} 第{page}页 坐标{coords}\n"
                f"内容：{content}"
            )
        return "\n\n".join(formatted_parts)

    # ---------- 对外接口 ----------

    def ask(self, question: str) -> str:
        """问答主入口：检索 → 生成 → 审计 → 历史记录。"""
        if not question.strip():
            return ""

        docs = self.retriever.invoke(question)

        # 调试模式：打印召回原文
        if DEBUG_MODE and docs:
            print("\n🔍 [调试信息] 召回的参考资料：")
            for i, doc in enumerate(docs, 1):
                source = doc.metadata.get("source", "未知文件")
                page = doc.metadata.get("page", "未知页码")
                coords = extract_coords_from_pdf(source, int(page), doc.page_content)
                content = doc.page_content.strip().replace("\n", " ")[:500]
                print(f"   第{i}条（{os.path.basename(source)} 第{page}页 {coords}）：{content}...")

        # 无召回 → 兜底
        if not docs:
            fallback_msg = "未收录相关信息（知识库无匹配文档，禁止编造）"
            print(f"\n🤖 答：{fallback_msg}")
            log_audit(question, 0, is_fallback=True, sources_info="无匹配文档")
            return fallback_msg

        # 流式生成
        full_answer = ""
        print("\n🤖 答：", end="", flush=True)
        for chunk in self.rag_chain.stream(question):
            print(chunk, end="", flush=True)
            full_answer += chunk
            time.sleep(0.005)

        # 溯源信息提取与展示
        sources = re.findall(
            r'【来源：(.*?) 第(\d+)页 坐标\(x:(\d+),y:(\d+)\)】',
            full_answer,
        )
        if sources:
            print("\n\n📎 溯源信息：")
            for src, page, x, y in sources:
                print(f"   ✅ 文件：{src} | 页码：{page} | 坐标：(x:{x},y:{y})")

        # 审计落盘
        log_audit(
            question,
            len(docs),
            is_fallback=False,
            sources_info="; ".join([f"{s}p{p}@{x},{y}" for s, p, x, y in sources]),
        )

        # 历史记录（限制轮次）
        self.history.append({"q": question, "a": full_answer})
        if len(self.history) > HISTORY_ROUND:
            self.history.pop(0)

        return full_answer

    # ---------- 非交互式查询（供 webui / API 调用） ----------

    def query(self, question: str):
        """非交互式查询，供 webui / API 调用，不打印交互输出。
        返回 (answer, sources)：
            answer  : str，模型生成的回答
            sources : [{"file","page","x","y"}, ...]，从回答中解析出的溯源信息
        """
        if not question.strip():
            return "", []

        docs = self.retriever.invoke(question)

        if not docs:
            fallback_msg = "未收录相关信息（知识库无匹配文档，禁止编造）"
            log_audit(question, 0, is_fallback=True, sources_info="无匹配文档")
            return fallback_msg, []

        answer = self.rag_chain.invoke(question)

        sources = re.findall(
            r'【来源：(.*?) 第(\d+)页 坐标\(x:(\d+),y:(\d+)\)】',
            answer,
        )
        src_list = [
            {"file": s, "page": p, "x": x, "y": y} for s, p, x, y in sources
        ]

        log_audit(
            question,
            len(docs),
            is_fallback=False,
            sources_info="; ".join([f"{s}p{p}@{x},{y}" for s, p, x, y in sources]),
        )

        self.history.append({"q": question, "a": answer})
        if len(self.history) > HISTORY_ROUND:
            self.history.pop(0)

        return answer, src_list


# ==================== 交互入口 ====================

def print_banner() -> None:
    """打印启动横幅。"""
    bar = "=" * 70
    print(bar)
    print("🛡️  secure-rag · 离线私有化合规 RAG（v1.1.0）| 全本地离线")
    print(bar)
    print(f"📝 数据目录 ：{DATA_DIR}")
    print(f"🗃️  向量库   ：{CHROMA_PATH}")
    print(f"🤖 对话模型 ：{LLM_MODEL}")
    print(f"🧬 嵌入模型 ：{EMBEDDING_MODEL}")
    print(f"🔗 Ollama   ：{OLLAMA_URL}")
    print(bar)
    print("💡 使用方式：直接输入问题即可，输入 quit / exit / 退出 结束")
    print(bar + "\n")


def main() -> None:
    print_banner()

    try:
        agent = SecureRAGAgent()
    except SystemExit:
        # start_ollama_if_needed / check_dependencies 已打印错误信息
        return

    print("🎉 RAG 系统就绪！开始提问吧。\n")

    try:
        while True:
            try:
                q = input("👤 你：").strip()
            except EOFError:
                break

            if not q:
                continue
            if q.lower() in ("quit", "exit", "退出"):
                break

            start_time = time.time()
            agent.ask(q)
            elapsed = time.time() - start_time
            print(f"\n⏱️  耗时：{elapsed:.2f} 秒\n")

    except KeyboardInterrupt:
        print("\n👋 检测到中断信号")
    except Exception as e:
        print(f"\n❌ 系统错误：{e}")
    finally:
        print("✅ 系统已安全退出")


if __name__ == "__main__":
    main()
