import logging
import os
from pathlib import Path
from typing import Optional

import chromadb
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from langchain_community.vectorstores import Chroma
from langchain_google_genai import (
    ChatGoogleGenerativeAI,
    GoogleGenerativeAIEmbeddings,
)
from pydantic import BaseModel

load_dotenv()

CHROMA_DIR = os.getenv("CHROMA_DIR", "./chroma_db")
EMBEDDING_MODEL = "models/gemini-embedding-001"
LLM_MODEL = "models/gemini-3.5-flash-lite"
COLLECTION_NAME = "langchain"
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
app = FastAPI(title="NotesCore API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)


class AskRequest(BaseModel):
    question: str
    filter: Optional[str] = None


class SourceInfo(BaseModel):
    filename: str
    pages: list[int]


def _require_chroma_dir() -> None:
    if not os.path.isdir(CHROMA_DIR):
        raise FileNotFoundError(CHROMA_DIR)


def _page_number(metadata: dict) -> int:
    try:
        return int(metadata.get("page", 0)) + 1
    except (TypeError, ValueError):
        return 1


def _source_filename(metadata: dict) -> str:
    return Path(metadata.get("source") or "bilinmir").name or "bilinmir"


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
    _require_chroma_dir()
    source_filter = (
        source_filter.strip().lower()
        if source_filter and source_filter.strip()
        else None
    )
    embeddings = GoogleGenerativeAIEmbeddings(model=EMBEDDING_MODEL)
    db = Chroma(
        persist_directory=CHROMA_DIR,
        embedding_function=embeddings,
    )
    raw_docs = db.similarity_search(question, k=8)

    if source_filter:
        docs = [
            doc
            for doc in raw_docs
            if source_filter in os.path.basename(doc.metadata.get("source", "")).lower()
        ][:3]
    else:
        picked = []
        seen_sources = set()
        for doc in raw_docs:
            source = os.path.basename(doc.metadata.get("source", ""))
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

    prompt = f"""Sən dərs qeydləri üzrə köməkçisən.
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
        "chroma_exists": os.path.isdir(CHROMA_DIR),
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
        _require_chroma_dir()
        client = chromadb.PersistentClient(path=CHROMA_DIR)
        collection = client.get_collection(name=COLLECTION_NAME)
        data = collection.get(include=["metadatas"])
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
            detail="ChromaDB is unavailable. Run the ingestion script first.",
        )
    except Exception as exc:
        logger.exception("Could not read source metadata from ChromaDB")
        raise HTTPException(
            status_code=503,
            detail="ChromaDB source metadata is unavailable.",
        ) from exc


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
            detail="ChromaDB is unavailable. Run the ingestion script first.",
        )
    except Exception as exc:
        logger.exception("Question retrieval or generation failed")
        raise HTTPException(
            status_code=502,
            detail="Question processing failed. Check the Gemini configuration and try again.",
        ) from exc
