# NotesCore

NotesCore — grounded answers from your study notes.

Naming options considered: `QeydMind`, `DərsRAG`, and `NotesCore`; **NotesCore** is the concise, ASCII-safe product name used here.

## How it works

PDFs in `data/pdfs/` are split into text chunks, embedded with Gemini, and persisted in ChromaDB. The CLI and API retrieve relevant chunks, balance unfiltered results across files, and ask Gemini to answer only from the retrieved context. Answers include source filenames and page numbers.

## Setup

Use Python 3.10 or newer. From the repository root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set `GOOGLE_API_KEY` in `.env`. Add your own study PDFs to `data/pdfs/`, then build the local index:

```powershell
python src\ingest.py
```

Ingestion and question answering use `models/gemini-embedding-001` and `models/gemini-3.5-flash-lite`. `CHROMA_DIR` defaults to `./chroma_db`; `PDF_DIR` defaults to `./data/pdfs`.

## Use

Start the Azerbaijani CLI:

```powershell
python src\ask.py
```

Available commands include `menbeler`, `filtr: calculus`, `filtr: alman`, `filtr: hamisi`, and `exit`.

Start the FastAPI service and open its interactive docs at `http://127.0.0.1:8000/docs`:

```powershell
uvicorn api:app --reload
```

Open `http://127.0.0.1:8000/` for the NotesCore web chat. Its compact PDF dropdown loads from `GET /sources`; the interface also shows API/Chroma status and citations returned by `POST /ask`. CORS allows the local API and common `localhost:5500` preview origins by default; override the comma-separated `CORS_ORIGINS` value in `.env` when serving the UI from another origin.

- `GET /health` reports service status and whether `CHROMA_DIR` exists.
- `GET /sources` lists unique filenames with sorted 1-based page numbers.
- `POST /ask` accepts `{"question":"...","filter":"calculus"}`; `filter` is optional and matches a filename substring. The response is `{"answer":"...","sources":["filename (səhifə N)"]}`.

Run the Gemini-backed evaluation set against ChromaDB directly, or against a running API:

```powershell
python eval.py
python eval.py --api-url http://127.0.0.1:8000
```

The evaluation cases are based on the German and Calculus notes currently represented in the local sample index. Source matching and expected-answer/refusal checks are lexical heuristics, not a substitute for human review; the script requires a configured Gemini API key.

## Render demo

The root `render.yaml` defines a free web service in Frankfurt with `/health` as its service health check. Create it from the Render Dashboard by connecting this repository as a Blueprint and deploying the `notescore` service.

This free demo intentionally deploys without the local ChromaDB index or PDFs; both are excluded from Git. Render Free has an ephemeral filesystem and spins down after 15 minutes without traffic, so `/health` can return HTTP 200 while `chroma_exists` is `false`, and `/sources` and `/ask` will not have the study corpus. Do not commit the local index to make it deploy. For a live RAG corpus, use persistent or external storage and add `GOOGLE_API_KEY` as a secret in the Render dashboard.

For uptime checks, create an HTTP(s) monitor in UptimeRobot for `https://<your-service>.onrender.com/health` with a 5-minute interval. These checks keep the free service active and consume its shared monthly free-instance hours.

## GitHub repository rename

If you rename the GitHub repository, use **Settings → General → Repository name**. The local folder currently has no Git metadata or configured remote. After a repository exists at the new URL, verify it before updating any local clone:

```powershell
git remote -v
git remote set-url origin https://github.com/<owner>/NotesCore.git
```

The command above is an instruction for a future, Git-initialized clone; it has not been run here. Do not change the existing remote URL until the new repository is created or you confirm the URL.

## Security

Keep `.env` and `GOOGLE_API_KEY` private. Do not commit raw PDFs, `data/pdfs/`, or the generated `chroma_db/`; these paths are excluded by `.gitignore`.
