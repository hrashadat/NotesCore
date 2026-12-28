from pathlib import Path
from typing import Optional, Union

from langchain_core.documents import Document
from langchain_community.document_loaders import PyPDFLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter


def split_documents(documents: list[Document]) -> list[Document]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
    )
    return splitter.split_documents(documents)


def load_pdf_chunks(
    pdf_path: Union[str, Path],
    source_path: Optional[Union[str, Path]] = None,
) -> list[Document]:
    documents = PyPDFLoader(str(pdf_path)).load()
    if source_path is not None:
        for document in documents:
            document.metadata["source"] = str(source_path)
    return split_documents(documents)
