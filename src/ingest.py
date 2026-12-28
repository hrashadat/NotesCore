import os
from pathlib import Path
from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFDirectoryLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_google_genai import GoogleGenerativeAIEmbeddings

if __package__:
    from .vector_store import create_vector_store, uses_remote_database
else:
    from vector_store import create_vector_store, uses_remote_database

load_dotenv()

PDF_DIR = os.getenv("PDF_DIR", "./data/pdfs")
CHROMA_DIR = os.getenv("CHROMA_DIR", "./chroma_db")

def main():
    if not os.path.isdir(PDF_DIR):
        print(f"Hata: '{PDF_DIR}' klasörü bulunamadı.")
        return

    print("PDF'ler okunuyor...")
    loader = PyPDFDirectoryLoader(PDF_DIR)
    documents = loader.load()

    if not documents:
        print(f"'{PDF_DIR}' klasöründe PDF bulunamadı. En az 1 ders PDF'i ekle.")
        return

    print(f"{len(documents)} sayfa okundu. Parçalara bölünüyor...")
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200
    )
    chunks = text_splitter.split_documents(documents)

    print(f"{len(chunks)} metin parçası oluşturuldu. Vektör bazasına yazılıyor...")
    embeddings = GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001")

    if not uses_remote_database():
        Path(CHROMA_DIR).mkdir(parents=True, exist_ok=True)
    vector_store = create_vector_store(
        embedding_function=embeddings,
        persist_directory=CHROMA_DIR,
    )
    vector_store.add_documents(chunks)

    backend = "Supabase PostgreSQL/pgvector" if uses_remote_database() else CHROMA_DIR
    print(f"Tamamlandı! İndeks saxlandı: {backend}")

if __name__ == "__main__":
    main()