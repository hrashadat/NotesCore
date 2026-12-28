# NotesCore

**Dərs qeydlərinlə danışmağın sadə yolu.**

NotesCore PDF qeydlərində sualına uyğun hissələri tapır və cavabını həmin mətnə əsasən verir. Cavabla birlikdə mənbə faylı və səhifə də göstərilir. Qeydlərdə cavab yoxdursa, sistem bunu açıq deyir — özündən məlumat uydurmur.

[Canlı demo](https://notescore.onrender.com) · [API sənədləri](https://notescore.onrender.com/docs)

> **Demo qeydi:** Render-dəki pulsuz demo hazırda indekslənmiş qeydlər olmadan işləyir. UI və API açılır, amma `chroma_exists` `false` olduğuna görə `/sources` və `/ask` dərs materialı təqdim etmir.

## Necə işləyir?

```text
PDF qeydləri → mətn parçaları → Gemini embeddings → ChromaDB
Sual → uyğun parçaların axtarışı → yalnız həmin mətnə əsaslanan cavab və mənbələr
```

Layihədə Azərbaycan dilində terminal köməkçisi, FastAPI backend-i və brauzerdə işləyən yüngül chat interfeysi var. Axtarışı bütün qeydlər üzrə aparmaq və ya konkret PDF seçmək mümkündür.

## Öz kompüterində işə sal

Python 3.10 və ya daha yenisi lazımdır. PowerShell-də:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env` faylında `GOOGLE_API_KEY` açarını daxil et. Öz PDF-lərini `data/pdfs/` qovluğuna yerləşdir və ChromaDB indeksini yarat:

```powershell
python src\ingest.py
```

İndeks yaradıldıqdan sonra terminal köməkçisini başlat:

```powershell
python src\ask.py
```

Terminalda `menbeler`, `filtr: calculus`, `filtr: alman` və `filtr: hamisi` əmrlərindən istifadə edə bilərsən.

## Web chat və API

Backend-i başlat:

```powershell
uvicorn api:app --reload
```

Chat: <http://127.0.0.1:8000/> · API sənədləri: <http://127.0.0.1:8000/docs>

- `GET /health` servisin işlədiyini və ChromaDB qovluğunun olub-olmadığını bildirir.
- `GET /sources` indeksdəki PDF adlarını və səhifələrini qaytarır.
- `POST /ask` sualı və istəyə görə fayl filtrini qəbul edir: `{"question":"Sualım","filter":"calculus"}`. Cavab mənbə və səhifə ilə qaytarılır.

Web chat mənbə seçimi, cavab istinadları və tapılmış hissələrin siyahısını göstərir. Yerli başqa origin-dən açırsansa, CORS ünvanlarını `.env`-dəki `CORS_ORIGINS` ilə tənzimlə.

## Qiymətləndirmə

Nümunə sualları ChromaDB və Gemini ilə yoxla:

```powershell
python eval.py
```

İşləyən API-yə qarşı yoxlamaq üçün:

```powershell
python eval.py --api-url http://127.0.0.1:8000
```

Qiymətləndirmə dəsti layihədəki Alman dili və Calculus qeydlərinə əsaslanır. Nəticələr mənbə uyğunluğu və cavabın gözlənən əsas sözləri əhatə etməsini yoxlayır; bu, insan yoxlamasını əvəz etmir.

## Render və uptime

Canlı servis: **[notescore.onrender.com](https://notescore.onrender.com)**. Render Blueprint konfiqurasiyası repodakı `render.yaml` faylındadır. UptimeRobot hər 5 dəqiqədən bir `/health` endpoint-ini yoxlayır.

Demo Render-in pulsuz planındadır: boş qaldıqda servis dayana bilər, fayl sistemi isə yenidən başladılma və deploy zamanı saxlanmır. İndekslənmiş qeydlərlə işlətmək üçün davamlı disk və ya xarici storage qurmaq, sonra `GOOGLE_API_KEY`-i Render dashboard-da secret kimi əlavə etmək lazımdır. Lokal PDF-lər və ChromaDB GitHub-a yüklənmir.

## Təhlükəsizlik

`GOOGLE_API_KEY`-i `.env`-də və ya hostinq provayderinin secret bölməsində saxla. `.env`, `data/pdfs/` və `chroma_db/` `.gitignore` ilə Git-dən kənarda saxlanılır; onları repoya əlavə etmə.
