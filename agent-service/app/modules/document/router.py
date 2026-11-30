from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession
from decimal import Decimal
from fastapi import Query
from app.core.config import APP_ROOT
from app.infra.database import get_session
from app.modules.document.models import KnowledgeDoc
from app.modules.document.schemas import DocumentResponse
from app.modules.document.service import DocumentService

router = APIRouter(prefix="/api/v1/documents", tags=["documents"])

KB_DIR = (APP_ROOT / "data" / "raw" / "kb").resolve()
ASSETS_DIR = (APP_ROOT / "data" / "assets").resolve()
IMAGE_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".bmp": "image/bmp",
    ".webp": "image/webp",
}

async def get_document_service(
    session: AsyncSession = Depends(get_session),) -> DocumentService:
    # 依赖注入：每个请求自动拿到一个数据库会话，再包成 Service 交给路由函数
    return DocumentService(session)

@router.get("", response_model=list[DocumentResponse])
async def list_documents(
    doc_type: str | None = None,
    service: DocumentService = Depends(get_document_service),
) -> list[KnowledgeDoc]:
    # # 1.获取Service
    # service = DocumentService(session)
    # # 2.查询并返回文档列表
    return await service.list_documents(doc_type)

@router.get("/candidates", response_model=list[DocumentResponse])
async def list_candidates(
    doc_types: list[str] = Query(min_length=1),  # 必填查询参数：?doc_types=a&doc_types=b，至少 1 个
    version_min: str | None = None,  # 可选：最低版本
    limit_per_type: int = 5,  # 每种类型最多返回几条
    service: DocumentService = Depends(get_document_service),
) -> list[KnowledgeDoc]:
    # 路由层把参数原样交给 Service，返回候选文档列表
     return await service.list_candidates(
         doc_types=doc_types,
         version_min=version_min,
         limit_per_type=limit_per_type,
    )


@router.get("/{doc_id}/file")
async def open_document(
    doc_id: int,
    service: DocumentService = Depends(get_document_service),
) -> FileResponse:
    document = await service.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")

    file_path = (KB_DIR / document.doc_name).resolve()
    if not file_path.is_relative_to(KB_DIR) or not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档文件不存在")

    return FileResponse(
        file_path,
        filename=document.doc_name,
        content_disposition_type="inline",
    )


@router.get("/{doc_id}/assets/{asset_name}")
async def get_document_asset(
    doc_id: int,
    asset_name: str,
    service: DocumentService = Depends(get_document_service),
) -> FileResponse:
    document = await service.get_document(doc_id)
    if document is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="文档不存在")

    if "/" in asset_name or "\\" in asset_name or asset_name in (".", ".."):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法资源名")

    doc_dir = (ASSETS_DIR / str(doc_id)).resolve()
    file_path = (doc_dir / asset_name).resolve()
    if not file_path.is_relative_to(doc_dir) or not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="图片不存在")

    media_type = IMAGE_MEDIA_TYPES.get(file_path.suffix.lower())
    if media_type is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="不支持的图片格式")

    return FileResponse(
        file_path,
        media_type=media_type,
        headers={"Cache-Control": "no-cache"},
    )
