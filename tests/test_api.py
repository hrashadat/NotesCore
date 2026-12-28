import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import api


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(api.app)

    def test_health_reports_vector_store_availability(self):
        with patch.object(api, "vector_store_available", return_value=True):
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
        self.assertIn('href="/assets/notescore-logo.png"', response.text)
        self.assertIn('href="/assets/manifest.webmanifest"', response.text)
        self.assertIn(
            'href="/assets/notescore-icon-180.png"',
            response.text,
        )
        self.assertIn('src="/assets/notescore-logo.png"', response.text)
        self.assertNotIn('class="empty-mascot"', response.text)
        self.assertIn("Baza tapılmadı", response.text)
        self.assertIn("PDF yoxdur", response.text)
        self.assertIn('id="sourcePicker"', response.text)
        self.assertIn('id="uploadButton"', response.text)
        self.assertIn('id="uploadDialog"', response.text)
        self.assertIn('<option value="">Hamısı</option>', response.text)
        self.assertNotIn('id="sourcesSidebar"', response.text)
        self.assertNotIn('class="composer-mark"', response.text)
        self.assertIn("Tapılan hissələr", response.text)

    def test_assets_serve_mascot_and_logo_images(self):
        assets = (
            ("mascot.png", "image/png", b"\x89PNG\r\n\x1a\n"),
            ("notescore-logo.png", "image/png", b"\x89PNG\r\n\x1a\n"),
            ("notescore-icon-180.png", "image/png", b"\x89PNG\r\n\x1a\n"),
            ("notescore-icon-192.png", "image/png", b"\x89PNG\r\n\x1a\n"),
            ("notescore-icon-512.png", "image/png", b"\x89PNG\r\n\x1a\n"),
            (
                "Gemini_Generated_Image_5ad636a6feba2aaa.jpeg",
                "image/jpeg",
                b"\xff\xd8\xff",
            ),
        )
        for filename, content_type, signature in assets:
            with self.subTest(filename=filename):
                response = self.client.get(f"/assets/{filename}")

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["content-type"], content_type)
                self.assertTrue(response.content.startswith(signature))

    def test_pwa_manifest_declares_installable_app_icons(self):
        response = self.client.get("/assets/manifest.webmanifest")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["content-type"],
            "application/manifest+json",
        )
        self.assertEqual(
            response.json(),
            {
                "name": "NotesCore",
                "short_name": "NotesCore",
                "description": "PDF sənədlərində axtarış et, istinadlı cavab al.",
                "start_url": "/",
                "scope": "/",
                "display": "standalone",
                "background_color": "#111315",
                "theme_color": "#111315",
                "icons": [
                    {
                        "src": "/assets/notescore-icon-192.png",
                        "sizes": "192x192",
                        "type": "image/png",
                        "purpose": "any",
                    },
                    {
                        "src": "/assets/notescore-icon-512.png",
                        "sizes": "512x512",
                        "type": "image/png",
                        "purpose": "any",
                    },
                ],
            },
        )

    def test_pwa_icon_dimensions_match_manifest(self):
        for size in (180, 192, 512):
            with self.subTest(size=size):
                response = self.client.get(f"/assets/notescore-icon-{size}.png")

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    struct.unpack(">II", response.content[16:24]),
                    (size, size),
                )

    def test_local_preview_origin_allows_upload_header(self):
        response = self.client.options(
            "/upload",
            headers={
                "Origin": "http://localhost:5500",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type,x-upload-token",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["access-control-allow-origin"],
            "http://localhost:5500",
        )
        self.assertIn(
            "x-upload-token",
            response.headers["access-control-allow-headers"].lower(),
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
        store = SimpleNamespace(get=lambda include: collection.get(include=include))
        with patch.object(api, "create_vector_store", return_value=store):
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
        with (
            patch.object(api, "uses_remote_database", return_value=False),
            patch.object(api.os.path, "isdir", return_value=False),
        ):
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

    def test_upload_requires_configuration(self):
        with patch.object(api, "UPLOAD_TOKEN", ""):
            response = self.client.post(
                "/upload",
                files={"file": ("notes.pdf", b"%PDF-1.4", "application/pdf")},
            )

        self.assertEqual(response.status_code, 503)

    def test_upload_rejects_invalid_token(self):
        with patch.object(api, "UPLOAD_TOKEN", "expected-token"):
            response = self.client.post(
                "/upload",
                files={"file": ("notes.pdf", b"%PDF-1.4", "application/pdf")},
                headers={"X-Upload-Token": "wrong-token"},
            )

        self.assertEqual(response.status_code, 401)

    def test_upload_rejects_oversized_request_before_parsing(self):
        with patch.object(api, "UPLOAD_TOKEN", "expected-token"):
            response = self.client.post(
                "/upload",
                content=b"",
                headers={
                    "X-Upload-Token": "expected-token",
                    "Content-Length": str(api.MAX_UPLOAD_REQUEST_BYTES + 1),
                },
            )

        self.assertEqual(response.status_code, 413)

    def test_upload_rejects_non_pdf_content(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            with (
                patch.object(api, "UPLOAD_TOKEN", "expected-token"),
                patch.dict(api.os.environ, {"GOOGLE_API_KEY": "test-key"}),
                patch.object(api, "PDF_DIR", temp_dir),
            ):
                response = self.client.post(
                    "/upload",
                    files={"file": ("notes.pdf", b"not a PDF", "application/pdf")},
                    headers={"X-Upload-Token": "expected-token"},
                )

        self.assertEqual(response.status_code, 415)

    def test_upload_indexes_pdf_and_reports_pages(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pdf_directory = Path(temp_dir) / "pdfs"
            chroma_directory = Path(temp_dir) / "chroma"
            chunks = [
                SimpleNamespace(
                    metadata={"source": str(pdf_directory / "notes.pdf"), "page": 0},
                    page_content="A useful passage.",
                ),
                SimpleNamespace(
                    metadata={"source": str(pdf_directory / "notes.pdf"), "page": 2},
                    page_content="Another passage.",
                ),
            ]
            vector_store = SimpleNamespace(
                add_documents=Mock(return_value=["chunk-1", "chunk-2"]),
                delete=Mock(),
                get=Mock(return_value={"metadatas": []}),
            )
            with (
                patch.object(api, "UPLOAD_TOKEN", "expected-token"),
                patch.dict(api.os.environ, {"GOOGLE_API_KEY": "test-key"}),
                patch.object(api, "uses_remote_database", return_value=False),
                patch.object(api, "PDF_DIR", str(pdf_directory)),
                patch.object(api, "CHROMA_DIR", str(chroma_directory)),
                patch.object(api, "load_pdf_chunks", return_value=chunks),
                patch.object(api, "GoogleGenerativeAIEmbeddings"),
                patch.object(api, "create_vector_store", return_value=vector_store),
            ):
                response = self.client.post(
                    "/upload",
                    files={"file": ("notes.pdf", b"%PDF-1.4 test", "application/pdf")},
                    headers={"X-Upload-Token": "expected-token"},
                )

            self.assertEqual(response.status_code, 201)
            self.assertEqual(
                response.json(),
                {"filename": "notes.pdf", "pages": [1, 3], "chunks": 2},
            )
            self.assertTrue((pdf_directory / "notes.pdf").is_file())
            vector_store.add_documents.assert_called_once()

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
            patch.object(api, "GoogleGenerativeAIEmbeddings"),
            patch.object(api, "create_vector_store", return_value=vector_store),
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
