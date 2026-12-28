import os
import unittest
from unittest.mock import patch

from src.vector_store import (
    SupabaseVectorStore,
    create_vector_store,
    vector_store_available,
)


class FakeCursor:
    def __init__(self, row=None, rows=None):
        self.row = row
        self.rows = rows or []

    def fetchone(self):
        return self.row

    def fetchall(self):
        return self.rows

    def executemany(self, statement, parameters):
        self.statement = statement
        self.parameters = list(parameters)


class FakeConnection:
    def __init__(self):
        self.executed = []
        self.search_rows = [("extensions",)]
        self.result_rows = [
            ("A grounded passage.", {"source": "notes.pdf", "page": 0})
        ]

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, statement, parameters=None):
        self.executed.append((statement, parameters))
        if isinstance(statement, str) and "FROM pg_extension" in statement:
            return FakeCursor(row=self.search_rows.pop(0))
        if parameters and len(parameters) == 3:
            return FakeCursor(rows=self.result_rows)
        return FakeCursor()

    def cursor(self):
        return FakeCursor()


class FakeEmbeddings:
    def embed_query(self, query):
        return [0.25, 0.75]


class VectorStoreTests(unittest.TestCase):
    def test_database_url_selects_supabase_store(self):
        with patch.dict(os.environ, {"DATABASE_URL": "postgresql://test/db"}):
            store = create_vector_store(embedding_function=FakeEmbeddings())

        self.assertIsInstance(store, SupabaseVectorStore)

    def test_local_chroma_remains_available_without_database_url(self):
        with patch("src.vector_store.Chroma") as chroma:
            with patch.dict(os.environ, {"DATABASE_URL": ""}):
                with patch("src.vector_store.os.path.isdir", return_value=True):
                    store = create_vector_store(persist_directory="local-index")

        chroma.assert_called_once_with(
            persist_directory="local-index",
            embedding_function=None,
            collection_name="langchain",
        )
        self.assertIs(store, chroma.return_value)

    def test_remote_health_means_database_connects_even_when_empty(self):
        connection = FakeConnection()
        with (
            patch.dict(os.environ, {"DATABASE_URL": "postgresql://test/db"}),
            patch("src.vector_store.psycopg.connect", return_value=connection),
        ):
            self.assertTrue(vector_store_available())

    def test_supabase_search_returns_langchain_documents(self):
        connection = FakeConnection()
        store = SupabaseVectorStore(
            "postgresql://test/db",
            FakeEmbeddings(),
            "langchain",
        )
        with patch("src.vector_store.psycopg.connect", return_value=connection):
            results = store.similarity_search("Question", k=2)

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].page_content, "A grounded passage.")
        self.assertEqual(
            results[0].metadata,
            {"source": "notes.pdf", "page": 0},
        )
        self.assertEqual(
            connection.executed[-1][1],
            ("langchain", "[0.25,0.75]", 2),
        )


if __name__ == "__main__":
    unittest.main()
