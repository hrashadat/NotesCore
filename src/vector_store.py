import logging
import os
import uuid
from contextlib import contextmanager
from typing import Optional

import psycopg
from langchain_community.vectorstores import Chroma
from langchain_core.documents import Document
from psycopg import sql
from psycopg.types.json import Jsonb

logger = logging.getLogger(__name__)

COLLECTION_NAME = "langchain"


class VectorStoreUnavailable(RuntimeError):
    pass


class SupabaseVectorStore:
    def __init__(self, database_url: str, embedding_function, collection_name: str):
        self.database_url = database_url
        self.embedding_function = embedding_function
        self.collection_name = collection_name

    @contextmanager
    def _connection(self):
        try:
            with psycopg.connect(self.database_url, connect_timeout=10) as connection:
                yield connection
        except psycopg.Error as exc:
            raise VectorStoreUnavailable(
                "Supabase PostgreSQL is unavailable."
            ) from exc

    @staticmethod
    def _prepare(connection) -> str:
        extension = connection.execute(
            """
            SELECT namespace.nspname
            FROM pg_extension AS installed
            JOIN pg_namespace AS namespace
              ON namespace.oid = installed.extnamespace
            WHERE installed.extname = 'vector'
            """
        ).fetchone()
        if extension is None:
            connection.execute("CREATE SCHEMA IF NOT EXISTS extensions")
            connection.execute(
                "CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions"
            )
            extension = connection.execute(
                """
                SELECT namespace.nspname
                FROM pg_extension AS installed
                JOIN pg_namespace AS namespace
                  ON namespace.oid = installed.extnamespace
                WHERE installed.extname = 'vector'
                """
            ).fetchone()
        if extension is None or extension[0] not in {"public", "extensions"}:
            raise RuntimeError("Enable the Supabase pgvector extension first.")

        vector_schema = extension[0]
        connection.execute(
            sql.SQL("SET search_path TO public, {}").format(
                sql.Identifier(vector_schema)
            )
        )
        connection.execute(
            sql.SQL(
                """
                CREATE TABLE IF NOT EXISTS public.notescore_documents (
                    collection_name TEXT NOT NULL,
                    id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                    embedding {}.vector NOT NULL,
                    PRIMARY KEY (collection_name, id)
                )
                """
            ).format(sql.Identifier(vector_schema))
        )
        connection.execute(
            """
            CREATE INDEX IF NOT EXISTS notescore_documents_collection_idx
            ON public.notescore_documents (collection_name)
            """
        )
        return vector_schema

    def initialize(self) -> None:
        with self._connection() as connection:
            self._prepare(connection)

    @staticmethod
    def _vector_literal(values) -> str:
        if not values:
            raise ValueError("An embedding vector cannot be empty.")
        return "[" + ",".join(repr(float(value)) for value in values) + "]"

    def add_documents(self, documents, ids: Optional[list[str]] = None) -> list[str]:
        documents = list(documents)
        if not documents:
            return []
        if self.embedding_function is None:
            raise ValueError("An embedding function is required to index documents.")

        document_ids = ids or [str(uuid.uuid4()) for _ in documents]
        if len(document_ids) != len(documents):
            raise ValueError("The number of document IDs must match the documents.")

        embeddings = self.embedding_function.embed_documents(
            [document.page_content for document in documents]
        )
        if len(embeddings) != len(documents):
            raise ValueError("The embedding service returned an unexpected result.")

        with self._connection() as connection:
            vector_schema = self._prepare(connection)
            statement = sql.SQL(
                """
                INSERT INTO public.notescore_documents
                    (collection_name, id, content, metadata, embedding)
                VALUES (%s, %s, %s, %s, %s::{}.vector)
                ON CONFLICT (collection_name, id) DO UPDATE SET
                    content = EXCLUDED.content,
                    metadata = EXCLUDED.metadata,
                    embedding = EXCLUDED.embedding
                """
            ).format(sql.Identifier(vector_schema))
            with connection.cursor() as cursor:
                cursor.executemany(
                    statement,
                    [
                        (
                            self.collection_name,
                            document_id,
                            document.page_content,
                            Jsonb(dict(document.metadata)),
                            self._vector_literal(embedding),
                        )
                        for document_id, document, embedding in zip(
                            document_ids, documents, embeddings
                        )
                    ],
                )
        return document_ids

    def similarity_search(self, query: str, k: int = 4) -> list[Document]:
        if self.embedding_function is None:
            raise ValueError("An embedding function is required for similarity search.")
        query_embedding = self._vector_literal(
            self.embedding_function.embed_query(query)
        )
        with self._connection() as connection:
            vector_schema = self._prepare(connection)
            statement = sql.SQL(
                """
                SELECT content, metadata
                FROM public.notescore_documents
                WHERE collection_name = %s
                ORDER BY embedding <=> %s::{}.vector
                LIMIT %s
                """
            ).format(sql.Identifier(vector_schema))
            rows = connection.execute(
                statement,
                (self.collection_name, query_embedding, k),
            ).fetchall()
        return [
            Document(page_content=content, metadata=metadata or {})
            for content, metadata in rows
        ]

    def get(self, include: Optional[list[str]] = None) -> dict:
        if include is not None and "metadatas" not in include:
            return {"metadatas": None}
        with self._connection() as connection:
            self._prepare(connection)
            rows = connection.execute(
                """
                SELECT metadata
                FROM public.notescore_documents
                WHERE collection_name = %s
                ORDER BY id
                """,
                (self.collection_name,),
            ).fetchall()
        return {"metadatas": [row[0] for row in rows]}

    def delete(self, ids: list[str]) -> None:
        if not ids:
            return
        with self._connection() as connection:
            self._prepare(connection)
            connection.execute(
                """
                DELETE FROM public.notescore_documents
                WHERE collection_name = %s AND id = ANY(%s)
                """,
                (self.collection_name, ids),
            )


def uses_remote_database() -> bool:
    return bool(os.getenv("DATABASE_URL", "").strip())


def create_vector_store(
    embedding_function=None,
    persist_directory: Optional[str] = None,
    collection_name: str = COLLECTION_NAME,
):
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        return SupabaseVectorStore(
            database_url=database_url,
            embedding_function=embedding_function,
            collection_name=collection_name,
        )

    directory = persist_directory or os.getenv("CHROMA_DIR", "./chroma_db")
    if not os.path.isdir(directory):
        raise FileNotFoundError(directory)
    return Chroma(
        persist_directory=directory,
        embedding_function=embedding_function,
        collection_name=collection_name,
    )


def vector_store_available(persist_directory: Optional[str] = None) -> bool:
    if not uses_remote_database():
        directory = persist_directory or os.getenv("CHROMA_DIR", "./chroma_db")
        return os.path.isdir(directory)

    database_url = os.getenv("DATABASE_URL", "").strip()
    store = SupabaseVectorStore(database_url, None, COLLECTION_NAME)
    try:
        store.initialize()
    except Exception:
        logger.exception("Could not initialize the Supabase vector store")
        return False
    return True
