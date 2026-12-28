import os
import warnings
from dotenv import load_dotenv
from langchain_google_genai import GoogleGenerativeAIEmbeddings, ChatGoogleGenerativeAI

if __package__:
    from .vector_store import create_vector_store, uses_remote_database
else:
    from vector_store import create_vector_store, uses_remote_database

warnings.filterwarnings("ignore", category=DeprecationWarning)
load_dotenv()

CHROMA_DIR = os.getenv("CHROMA_DIR", "./chroma_db")


def extract_text(content):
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


def main():
    if not uses_remote_database() and not os.path.isdir(CHROMA_DIR):
        print(f"Xəta: '{CHROMA_DIR}' bazası tapılmadı. Əvvəl 'python src\\ingest.py' işlət.")
        return

    embeddings = GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001")
    db = create_vector_store(
        embedding_function=embeddings,
        persist_directory=CHROMA_DIR,
    )
    llm = ChatGoogleGenerativeAI(model="models/gemini-3.5-flash-lite")

    source_filter = None

    print("RAG Notes Assistant hazırdır!")
    print("Komandalar: 'filtr: calculus' | 'filtr: alman' | 'filtr: hamisi' | 'menbeler' | 'exit'\n")

    while True:
        label = source_filter if source_filter else "hamısı"
        question = input(f"[{label}] Sualın: ").strip()
        if not question:
            continue

        lower = question.lower()
        if lower in ("exit", "quit", "q"):
            break

        if lower.startswith("filtr:"):
            val = question.split(":", 1)[1].strip().lower()
            if val in ("hamisi", "hamısı", "all", "reset", ""):
                source_filter = None
                print("Filtr sıfırlandı -> bütün PDF-lərdə axtarılacaq.\n")
            else:
                source_filter = val
                print(f"Filtr aktivdir -> fayl adında '{source_filter}' olan PDF-lər.\n")
            continue

        # 1-ci kod burada: bazadakı bütün PDF-ləri birbaşa göstərir
        if lower in ("menbeler", "mənbələr", "sources"):
            data = db.get(include=["metadatas"])
            by_file = {}
            for meta in data.get("metadatas", []):
                fname = os.path.basename(meta.get("source", "bilinmir"))
                page = meta.get("page", 0) + 1
                by_file.setdefault(fname, set()).add(page)

            print("\nBazadakı bütün mənbələr:")
            for fname in sorted(by_file):
                pages = ", ".join(str(p) for p in sorted(by_file[fname]))
                print(f"- {fname} (səhifələr: {pages})")
            print("-" * 50)
            continue

        raw_docs = db.similarity_search(question, k=8)

        # 2-ci kod burada: filtr varsa süzür, yoxdursa fayllardan balanslı seçir
        if source_filter:
            docs = [
                d for d in raw_docs
                if source_filter in os.path.basename(d.metadata.get("source", "")).lower()
            ][:3]
        else:
            picked = []
            seen_sources = set()
            for d in raw_docs:
                src = os.path.basename(d.metadata.get("source", ""))
                if src not in seen_sources:
                    picked.append(d)
                    seen_sources.add(src)
                if len(picked) == 4:
                    break
            for d in raw_docs:
                if d not in picked and len(picked) < 6:
                    picked.append(d)
            docs = picked

        if not docs:
            print(f"\nCavab: '{source_filter}' filtrinə uyğun qeydlərdə məlumat tapılmadı.\n")
            print("-" * 50)
            continue

        context_parts = []
        sources = set()

        for doc in docs:
            source = os.path.basename(doc.metadata.get("source", "bilinmir"))
            page = doc.metadata.get("page", 0) + 1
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

        response = llm.invoke(prompt)
        answer_text = extract_text(response.content)

        print("\nCavab:")
        print(answer_text)
        print("\nMənbələr:", ", ".join(sorted(sources)))
        print("-" * 50)


if __name__ == "__main__":
    main()