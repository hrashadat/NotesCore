import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import api


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)

    def test_health_reports_chroma_directory(self):
        with patch.object(api.os.path, "isdir", return_value=True):
            response = self.client.get("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"status": "ok", "chroma_exists": True},
        )

    def test_health_supports_head_for_monitors(self):
        response = self.client.head("/health")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")

    def test_root_serves_the_chat_ui(self):
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn("NotesCore", response.text)
        self.assertIn('id="sourcePicker"', response.text)
        self.assertIn('<option value="">Hamısı</option>', response.text)
        self.assertNotIn('id="sourcesSidebar"', response.text)
        self.assertNotIn('class="composer-mark"', response.text)
        self.assertIn("Tapılan hissələr", response.text)

    def test_local_preview_origin_is_allowed_by_cors(self):
        response = self.client.options(
            "/ask",
            headers={
                "Origin": "http://localhost:5500",
                "Access-Control-Request-Method": "POST",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["access-control-allow-origin"],
            "http://localhost:5500",
        )

    def test_sources_returns_sorted_unique_page_numbers(self):
        collection = SimpleNamespace(
            get=lambda include: {
                "metadatas": [
                    {"source": r"C:\notes\Calculus.pdf", "page": 1},
                    {"source": r"C:\notes\Calculus.pdf", "page": 0},
                    {"source": r"C:\notes\Calculus.pdf", "page": 1},
                ]
            }
        )
        client = SimpleNamespace(
            get_collection=lambda name: collection,
        )
        with (
            patch.object(api.os.path, "isdir", return_value=True),
            patch.object(api.chromadb, "PersistentClient", return_value=client),
        ):
            response = self.client.get("/sources")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            [{"filename": "Calculus.pdf", "pages": [1, 2]}],
        )

    def test_ask_rejects_empty_question(self):
        response = self.client.post("/ask", json={"question": "  "})

        self.assertEqual(response.status_code, 422)

    def test_ask_maps_missing_database_to_service_unavailable(self):
        with patch.object(api.os.path, "isdir", return_value=False):
            response = self.client.post("/ask", json={"question": "Sual?"})

        self.assertEqual(response.status_code, 503)

    def test_ask_maps_generation_failure_to_bad_gateway(self):
        with patch.object(
            api,
            "answer_question",
            side_effect=RuntimeError("provider failure"),
        ):
            with self.assertLogs("api", level="ERROR"):
                response = self.client.post("/ask", json={"question": "Sual?"})

        self.assertEqual(response.status_code, 502)
        self.assertNotIn("provider failure", response.text)

    def test_balanced_retrieval_selects_distinct_sources_first(self):
        docs = [
            SimpleNamespace(
                metadata={"source": f"file-{index}.pdf", "page": 0},
                page_content=f"Context {index}",
            )
            for index in range(8)
        ]
        docs[1].metadata["source"] = "file-0.pdf"
        vector_store = SimpleNamespace(
            similarity_search=lambda question, k: docs[:k]
        )
        llm = SimpleNamespace(
            invoke=Mock(return_value=SimpleNamespace(content="Grounded answer"))
        )

        with (
            patch.object(api, "_require_chroma_dir"),
            patch.object(api, "GoogleGenerativeAIEmbeddings"),
            patch.object(api, "Chroma", return_value=vector_store),
            patch.object(api, "ChatGoogleGenerativeAI", return_value=llm),
        ):
            result = api.answer_question("Question")

        self.assertEqual(
            result["sources"],
            [
                "file-0.pdf (səhifə 1)",
                "file-2.pdf (səhifə 1)",
                "file-3.pdf (səhifə 1)",
                "file-4.pdf (səhifə 1)",
                "file-5.pdf (səhifə 1)",
            ],
        )
        self.assertEqual(llm.invoke.call_args.args[0].count("Context "), 6)
        self.assertIn("[file-0.pdf - səh. 1]", llm.invoke.call_args.args[0])
        self.assertIn("[file-2.pdf - səh. 1]", llm.invoke.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
