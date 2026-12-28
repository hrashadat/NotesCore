import os
from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFDirectoryLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_google_genai import GoogleGenerativeAIEmbeddings
from langchain_community.vectorstores import Chroma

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

    print(f"{len(chunks)} metin parçası oluşturuldu. ChromaDB'ye yazılıyor...")
    embeddings = GoogleGenerativeAIEmbeddings(model="models/gemini-embedding-001")

    Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        persist_directory=CHROMA_DIR
    )

    print(f"Tamamlandı! Veritabanı '{CHROMA_DIR}' klasörüne kaydedildi.")

if __name__ == "__main__":
    main()