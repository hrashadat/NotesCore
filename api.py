import hmac
import logging
import os
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, File, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from langchain_google_genai import (
    ChatGoogleGenerativeAI,
    GoogleGenerativeAIEmbeddings,
)
from pydantic import BaseModel
from src.pdf_ingestion import load_pdf_chunks
from src.vector_store import (
    VectorStoreUnavailable,
    create_vector_store,
    uses_remote_database,
    vector_store_available,
)

load_dotenv()

CHROMA_DIR = os.getenv("CHROMA_DIR", "./chroma_db")
PDF_DIR = os.getenv("PDF_DIR", "./data/pdfs")
EMBEDDING_MODEL = "models/gemini-embedding-001"
LLM_MODEL = "models/gemini-3.5-flash-lite"
UPLOAD_TOKEN = os.getenv("UPLOAD_TOKEN", "")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_UPLOAD_REQUEST_BYTES = MAX_UPLOAD_BYTES + 128 * 1024
ASSETS_DIR = Path(__file__).resolve().parent / "assets"
WEB_INDEX = Path(__file__).resolve().parent / "web" / "index.html"
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:8000,http://127.0.0.1:8000,"
        "http://localhost:5500,http://127.0.0.1:5500",
    ).split(",")
    if origin.strip()
]

logger = logging.getLogger(__name__)
upload_lock = threading.Lock()
app = FastAPI(title="NotesCore API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Upload-Token"],
)


class UploadRequestTooLarge(Exception):
    pass


class UploadSizeLimitMiddleware:
    def __init__(self, downstream_app):
        self.downstream_app = downstream_app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or scope["path"] != "/upload"
            or scope["method"] != "POST"
        ):
            await self.downstream_app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        token = headers.get(b"x-upload-token", b"").decode("latin-1")
        if not UPLOAD_TOKEN:
            response = JSONResponse(
                {"detail": "PDF upload is not configured. Set UPLOAD_TOKEN first."},
                status_code=503,
            )
            await response(scope, receive, send)
            return
        if not token or not hmac.compare_digest(token, UPLOAD_TOKEN):
            response = JSONResponse(
                {"detail": "Invalid upload token."},
                status_code=401,
            )
            await response(scope, receive, send)
            return

        content_length = headers.get(b"content-length")
        if content_length:
            try:
                too_large = int(content_length) > MAX_UPLOAD_REQUEST_BYTES
            except ValueError:
                too_large = False
            if too_large:
                response = JSONResponse(
                    {"detail": "PDF files must be 20 MB or smaller."},
                    status_code=413,
                )
                await response(scope, receive, send)
                return

        received_bytes = 0

        async def limited_receive():
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > MAX_UPLOAD_REQUEST_BYTES:
                    raise UploadRequestTooLarge
            return message

        try:
            await self.downstream_app(scope, limited_receive, send)
        except UploadRequestTooLarge:
            response = JSONResponse(
                {"detail": "PDF files must be 20 MB or smaller."},
                status_code=413,
            )
            await response(scope, receive, send)


app.add_middleware(UploadSizeLimitMiddleware)
if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")


class AskRequest(BaseModel):
    question: str
    filter: Optional[str] = None


class SourceInfo(BaseModel):
    filename: str
    pages: list[int]


class PDFUploadResponse(BaseModel):
    filename: str
    pages: list[int]
    chunks: int


def _page_number(metadata: dict) -> int:
    try:
        return int(metadata.get("page", 0)) + 1
    except (TypeError, ValueError):
        return 1


def _source_filename(metadata: dict) -> str:
    source = str(metadata.get("source") or "bilinmir").replace("\\", "/")
    return Path(source).name or "bilinmir"


def _extract_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(item.get("text", ""))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts).strip()
    return str(content)


def answer_question(question: str, source_filter: Optional[str] = None) -> dict:
    if not uses_remote_database() and not os.path.isdir(CHROMA_DIR):
        raise FileNotFoundError(CHROMA_DIR)
    source_filter = (
        source_filter.strip().lower()
        if source_filter and source_filter.strip()
        else None
    )
    embeddings = GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)
    db = create_vector_store(
        embedding_function=embeddings,
        persist_directory=CHROMA_DIR,
    )
    raw_docs = db.similarity_search(question, k=8)

    if source_filter:
        docs = [
            doc
            for doc in raw_docs
            if source_filter in _source_filename(doc.metadata).lower()
        ][:3]
    else:
        picked = []
        seen_sources = set()
        for doc in raw_docs:
            source = _source_filename(doc.metadata)
            if source not in seen_sources:
                picked.append(doc)
                seen_sources.add(source)
            if len(picked) == 4:
                break
        for doc in raw_docs:
            if doc not in picked and len(picked) < 6:
                picked.append(doc)
        docs = picked

    if not docs:
        return {
            "answer": (
                f"'{source_filter}' filtrinə uyğun qeydlərdə məlumat tapılmadı."
                if source_filter
                else "Kontekstdə bu suala cavab verən məlumat yoxdur."
            ),
            "sources": [],
        }

    context_parts = []
    sources = set()
    for doc in docs:
        source = _source_filename(doc.metadata)
        page = _page_number(doc.metadata)
        sources.add(f"{source} (səhifə {page})")
        context_parts.append(f"[{source} - səh. {page}]\n{doc.page_content}")
    context = "\n\n---\n\n".join(context_parts)

    prompt = f"""Sənədlər üzrə köməkçi kimi cavab ver.
Yalnız aşağıdakı KONTEKST-ə əsaslanaraq suala Azərbaycan dilində aydın və qısa cavab ver.
Əgər cavab kontekstdə yoxdursa, bunu açıq şəkildə de və özündən heç nə uydurma.

KONTEKST:
{context}

SUAL: {question}
CAVAB:"""

    llm = ChatGoogleGenerativeAI(model=LLM_MODEL)
    response = llm.invoke(prompt)
    return {
        "answer": _extract_text(response.content),
        "sources": sorted(sources),
    }


@app.get("/health")
@app.head("/health", include_in_schema=False)
def health() -> dict:
    return {
        "status": "ok",
        "chroma_exists": vector_store_available(CHROMA_DIR),
    }


@app.get("/", include_in_schema=False)
@app.get("/ui", include_in_schema=False)
def serve_ui() -> FileResponse:
    if not WEB_INDEX.is_file():
        raise HTTPException(status_code=500, detail="Web UI file is unavailable.")
    return FileResponse(WEB_INDEX, media_type="text/html")


@app.get("/sources", response_model=list[SourceInfo])
def sources() -> list[SourceInfo]:
    try:
        store = create_vector_store(persist_directory=CHROMA_DIR)
        data = store.get(include=["metadatas"])
        pages_by_file = {}
        for metadata in data.get("metadatas") or []:
            filename = _source_filename(metadata or {})
            pages_by_file.setdefault(filename, set()).add(
                _page_number(metadata or {})
            )
        return [
            SourceInfo(filename=filename, pages=sorted(pages))
            for filename, pages in sorted(pages_by_file.items())
        ]
    except FileNotFoundError:
        raise HTTPException(
            status_code=503,
            detail="Vector database is unavailable. Configure DATABASE_URL or ingest local PDFs.",
        )
    except Exception as exc:
        logger.exception("Could not read vector-store source metadata")
        raise HTTPException(
            status_code=503,
            detail="Vector-store source metadata is unavailable.",
        ) from exc


@app.post("/upload", response_model=PDFUploadResponse, status_code=201)
def upload_pdf(
    file: UploadFile = File(...),
    upload_token: Optional[str] = Header(default=None, alias="X-Upload-Token"),
) -> PDFUploadResponse:
    if not UPLOAD_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="PDF upload is not configured. Set UPLOAD_TOKEN first.",
        )
    if not upload_token or not hmac.compare_digest(upload_token, UPLOAD_TOKEN):
        raise HTTPException(status_code=401, detail="Invalid upload token.")
    if not os.getenv("GOOGLE_API_KEY"):
        raise HTTPException(
            status_code=503,
            detail="PDF indexing is not configured. Set GOOGLE_API_KEY first.",
        )

    original_name = (
        (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    )
    if (
        not original_name
        or original_name in {".", ".."}
        or any(ord(char) < 32 or char in '<>:"|?*' for char in original_name)
    ):
        raise HTTPException(status_code=422, detail="A valid PDF filename is required.")
    if not original_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Only PDF files are supported.")

    pdf_directory = Path(PDF_DIR)
    target_path = pdf_directory / original_name
    temp_path = None
    try:
        pdf_directory.mkdir(parents=True, exist_ok=True)
        if target_path.exists():
            raise HTTPException(
                status_code=409,
                detail="A PDF with this filename is already indexed.",
            )

        header_bytes = b""
        size = 0
        with tempfile.NamedTemporaryFile(
            mode="wb",
            prefix=".upload-",
            suffix=".pdf",
            dir=pdf_directory,
            delete=False,
        ) as temp_file:
            temp_path = temp_file.name
            while True:
                block = file.file.read(64 * 1024)
                if not block:
                    break
                size += len(block)
                if size > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="PDF files must be 20 MB or smaller.",
                    )
                if len(header_bytes) < 1024:
                    header_bytes += block[: 1024 - len(header_bytes)]
                temp_file.write(block)

        if b"%PDF-" not in header_bytes:
            raise HTTPException(
                status_code=415,
                detail="The uploaded file is not a valid PDF.",
            )

        try:
            chunks = load_pdf_chunks(temp_path, source_path=target_path)
        except Exception as exc:
            logger.exception("Could not extract text from uploaded PDF")
            raise HTTPException(
                status_code=422,
                detail="The PDF could not be read or contains no extractable text.",
            ) from exc
        if not chunks or not any(
            getattr(chunk, "page_content", "").strip() for chunk in chunks
        ):
            raise HTTPException(
                status_code=422,
                detail="The PDF contains no extractable text.",
            )

        if not uses_remote_database():
            Path(CHROMA_DIR).mkdir(parents=True, exist_ok=True)
        embeddings = GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)
        vector_store = create_vector_store(
            embedding_function=embeddings,
            persist_directory=CHROMA_DIR,
        )
        chunk_ids = [str(uuid.uuid4()) for _ in chunks]

        with upload_lock:
            existing_metadata = vector_store.get(include=["metadatas"]).get(
                "metadatas"
            ) or []
            if target_path.exists() or any(
                _source_filename(metadata or {}).casefold()
                == original_name.casefold()
                for metadata in existing_metadata
            ):
                raise HTTPException(
                    status_code=409,
                    detail="A PDF with this filename is already indexed.",
                )
            try:
                vector_store.add_documents(chunks, ids=chunk_ids)
                os.replace(temp_path, target_path)
                temp_path = None
            except Exception:
                try:
                    vector_store.delete(ids=chunk_ids)
                except Exception:
                    logger.exception("Could not roll back partially indexed PDF chunks")
                raise

        pages = sorted(
            {
                _page_number(getattr(chunk, "metadata", {}) or {})
                for chunk in chunks
            }
        )
        return PDFUploadResponse(
            filename=original_name,
            pages=pages,
            chunks=len(chunks),
        )
    except HTTPException:
        raise
    except VectorStoreUnavailable as exc:
        logger.exception("Supabase vector store is unavailable")
        raise HTTPException(
            status_code=503,
            detail="Vector database is unavailable. Check DATABASE_URL.",
        ) from exc
    except Exception as exc:
        logger.exception("PDF indexing failed")
        raise HTTPException(
            status_code=502,
            detail="PDF indexing failed. Check the Gemini configuration and try again.",
        ) from exc
    finally:
        if temp_path:
            try:
                Path(temp_path).unlink()
            except FileNotFoundError:
                pass


@app.post("/ask")
def ask(request: AskRequest) -> dict:
    question = request.question.strip()
    if not question:
        raise HTTPException(status_code=422, detail="Question must not be empty.")
    try:
        return answer_question(question, request.filter)
    except FileNotFoundError:
        raise HTTPException(
            status_code=503,
            detail="Vector database is unavailable. Configure DATABASE_URL or ingest local PDFs.",
        )
    except VectorStoreUnavailable as exc:
        logger.exception("Vector database is unavailable")
        raise HTTPException(
            status_code=503,
            detail="Vector database is unavailable. Check DATABASE_URL.",
        ) from exc
    except Exception as exc:
        logger.exception("Question retrieval or generation failed")
        raise HTTPException(
            status_code=502,
            detail="Question processing failed. Check the Gemini configuration and try again.",
        ) from exc
