import re
import shutil
from pathlib import Path
from typing import Any
from uuid import uuid4

from langchain.chat_models import init_chat_model
from langchain_core.documents import Document
from langchain_milvus import Milvus
from langchain_text_splitters import (
    MarkdownHeaderTextSplitter,
    RecursiveCharacterTextSplitter,
)

from app.core.config import APP_ROOT, settings
from app.core.observability import trace_config
from app.infra.database import AsyncSessionFactory
from app.modules.document.models import KnowledgeDoc
from app.rag.models import ParentChunk
from app.rag.repository import ParentChunkRepository
from app.core.logging import get_logger
logger = get_logger(__name__)


ASSETS_ROOT = Path(APP_ROOT / "data" / "assets").resolve()
ALLOWED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
_IMAGE_LINK_RE = re.compile(r"!\[([^\]]*)\]\((?:\./)?images/([^)\s]+)(\s+\"[^\"]*\")?\)")


MARKDOWN_OPTIMIZATION_PROMPT = """
下面这份 Markdown 文档是从运维文档 PDF 解析得来，由于 PDF 中的各个小节是以表格形式存在，所以解析时出现错乱。你分析内容，帮我转为格式正确的 Markdown，特别是标题编号要正确。
- 标题等级要从 1 级标题开始，逐层增加，目录和文档名不计入标题等级。
- 输出结果中不要包含正文开始之前的部分。
- 输出结果只包含 Markdown 正文，不要解释或代码围栏。
- 必须逐字保留 Markdown 图片引用（形如 ![说明](地址)），不得删除或改写图片链接。
- 不要修改运维文档。
""".strip()


class RAGPipeline:

    def __init__(self, vector_store: Milvus) -> None:
        self._vector_store = vector_store

        # 1.初始化文档解析工具（PDF 时才延迟加载 MinerU）
        self._mineru = None

        self._model = init_chat_model(
            settings.llm.chat_model,
            api_key=settings.llm.api_key,
            extra_body={"thinking": {"type": "disabled"}},
            max_tokens=10000,
        )

        # 2.初始化文档切分工具
        self._markdown_splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=[
                ("#", "h1"),
                ("##", "h2"),
                ("###", "h3"),
                ("####", "h4"),
            ],
            strip_headers=True,
        )
        self._child_splitter = RecursiveCharacterTextSplitter(
            chunk_size=500,
            chunk_overlap=50,
            separators=["\n\n", "\n", "。", "；", ";", "，", ","],
            keep_separator="end",
        )
        logger.info("RAG Pipeline 初始化完成✅️")

    async def ingest(self, document: KnowledgeDoc) -> None:
        # 1.解析并优化运维文档（含图片抽取与链接重写）
        config = trace_config(
            trace_name="rag.ingest.markdown",
            tags=["rag", "ingest"],
            metadata={"doc_id": document.id, "doc_name": document.doc_name},
        )
        markdown = self._parse_and_optimize(document, config)

        # 2.切分父块和子块
        parent_chunks, child_chunks = self._chunk(markdown, document)

        # 3.子块存入Milvus
        self._save_child_chunks(document.id, child_chunks)

        # 4.父块存入PostgreSQL
        await self._save_parent_chunks(document.id, parent_chunks)

    def _parse_and_optimize(
        self,
        document: KnowledgeDoc,
        config: dict[str, Any] | None = None,
    ) -> str:
        file_path = Path(APP_ROOT / "data" / "raw" / "kb" / document.doc_name)
        if not file_path.exists():
            raise FileNotFoundError(f"知识库文件不存在：{file_path}")

        # Markdown 资料直接读取，不需要 MinerU
        if file_path.suffix.lower() == ".md":
            return file_path.read_text(encoding="utf-8-sig")

        if not settings.rag.mineru_token:
            raise RuntimeError("解析 PDF 需要配置 MINERU_TOKEN；也可直接放置 .md 文档。")

        if self._mineru is None:
            from mineru import MinerU

            self._mineru = MinerU(settings.rag.mineru_token)

        result = self._mineru.extract(str(file_path))
        raw_markdown = result.markdown or ""
        if not raw_markdown.strip():
            raise RuntimeError(f"MinerU 未返回 Markdown 内容：{document.doc_name}")

        image_names = self._save_images(document.id, result.images)
        rewritten = self._rewrite_image_links(raw_markdown, document.id, image_names)
        optimized = self._optimize_markdown(rewritten, config)

        # LLM 优化标题时可能顺手删掉图片行；丢图则回退到 MinerU 原始内容
        if self._count_image_refs(optimized) < self._count_image_refs(rewritten):
            logger.warning(
                f"Markdown 优化后图片引用丢失，回退原始内容：doc_id={document.id}"
            )
            return rewritten
        return optimized

    def _optimize_markdown(
        self,
        markdown: str,
        config: dict[str, Any] | None = None,
    ) -> str:
        response = self._model.invoke(
            [
                {"role": "system", "content": MARKDOWN_OPTIMIZATION_PROMPT},
                {"role": "user", "content": markdown},
            ],
            config=config,
        )
        return response.content

    def _save_images(self, doc_id: int, images: list) -> dict[str, str]:
        """保存 MinerU 抽取的图片，返回原始文件名到安全文件名的映射。"""
        target_dir = ASSETS_ROOT / str(doc_id)
        if target_dir.exists():
            shutil.rmtree(target_dir)
        if not images:
            return {}

        target_dir.mkdir(parents=True, exist_ok=True)
        name_map: dict[str, str] = {}
        used: set[str] = set()

        for index, image in enumerate(images, start=1):
            original = Path(getattr(image, "name", "") or f"img_{index}.png").name
            suffix = Path(original).suffix.lower()
            if suffix not in ALLOWED_IMAGE_SUFFIXES:
                logger.warning(f"跳过不支持的图片格式：{original}")
                continue
            stem = re.sub(r"[^A-Za-z0-9_-]+", "_", Path(original).stem).strip("_")
            stem = stem or f"img_{index}"
            name = f"{stem}{suffix}"
            counter = 2
            while name in used:
                name = f"{stem}_{counter}{suffix}"
                counter += 1
            used.add(name)
            try:
                (target_dir / name).write_bytes(image.data)
            except Exception:
                logger.exception(f"保存图片失败：doc_id={doc_id}, image={original}")
                continue
            name_map[original] = name

        if not name_map:
            shutil.rmtree(target_dir, ignore_errors=True)
        return name_map

    def _rewrite_image_links(
        self,
        markdown: str,
        doc_id: int,
        image_names: dict[str, str],
    ) -> str:
        def replace(match: re.Match[str]) -> str:
            original = match.group(2)
            name = image_names.get(original) or image_names.get(Path(original).name)
            if not name:
                return match.group(0)
            title = match.group(3) or ""
            return (
                f"![{match.group(1)}]"
                f"(/api/v1/documents/{doc_id}/assets/{name}{title})"
            )

        return _IMAGE_LINK_RE.sub(replace, markdown)

    @staticmethod
    def _count_image_refs(markdown: str) -> int:
        return len(re.findall(r"!\[[^\]]*\]\([^)]+\)", markdown))

    def _chunk(
        self,
        markdown: str,
        document: KnowledgeDoc,
    ) -> tuple[list[ParentChunk], list[Document]]:
        # 1.按照Markdown标题切分父块
        sections = self._markdown_splitter.split_text(markdown)
        parent_chunks: list[ParentChunk] = []
        child_chunks: list[Document] = []

        # 2.遍历父块，继续切分子块
        for section in sections:
            section_path = list(section.metadata.values())
            parent = ParentChunk(
                id=uuid4(),
                doc_id=document.id,
                doc_name=document.doc_name,
                section_path=section_path,
                content=section.page_content,
            )
            parent_chunks.append(parent)

            # 子块通过parent_id关联父块
            section.metadata = {
                "doc_id": document.id,
                "parent_id": str(parent.id),
            }
            children = self._child_splitter.split_documents([section])

            # 把章节路径拼接到子块正文中，补充语义上下文
            section_header = "\n".join(section_path) + "\n"
            for child in children:
                child.page_content = section_header + child.page_content
            child_chunks.extend(children)

        return parent_chunks, child_chunks

    def _save_child_chunks(
        self,
        doc_id: int,
        child_chunks: list[Document],
    ) -> None:
        # Collection存在时，先删除该文档的旧子块
        if self._vector_store.client.has_collection(
            self._vector_store.collection_name
        ):
            self._vector_store.delete(expr=f"doc_id == {doc_id}")
        # 再新增子块
        self._vector_store.add_documents(child_chunks)

    async def _save_parent_chunks(
        self,
        doc_id: int,
        parent_chunks: list[ParentChunk],
    ) -> None:
        async with AsyncSessionFactory() as session:
            async with session.begin():
                repository = ParentChunkRepository(session)
                # 删除旧父块
                await repository.delete_by_document(doc_id)
                # 添加新父块
                repository.add_all(parent_chunks)

    def close(self):
        """关闭 mineru 连接（仅 PDF 解析时创建过才需要关闭）"""

        if self._mineru is not None:
            self._mineru.close()