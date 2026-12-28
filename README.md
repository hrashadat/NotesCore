# NotesCore

<div align="center">
  <img src="assets/Gemini_Generated_Image_5ad636a6feba2aaa.jpeg" alt="NotesCore Logo" width="220">
  <br>
  <img src="assets/mascot.png" alt="NotesCore Mascot" width="220">
</div>

**PDF sənədlərində axtarış et, istinadlı cavab al.**

NotesCore PDF sənədlərində sualına uyğun hissələri tapır və cavabını həmin mətnə əsasən verir. Cavabla birlikdə mənbə faylı və səhifə də göstərilir. Sənəddə cavab yoxdursa, sistem bunu açıq deyir — özündən məlumat uydurmur.

[Canlı demo](https://notescore.onrender.com) · [API sənədləri](https://notescore.onrender.com/docs)

> **Demo qeydi:** Render-dəki demo işləməsi üçün Supabase bağlantısı (`DATABASE_URL`) və indekslənmiş PDF-lər lazımdır. UI və API açıq olsa da, PDF yüklənməyənədək cavab üçün material yoxdur.

## Necə işləyir?

```text
PDF sənədləri → mətn parçaları → Gemini embeddings → Supabase PostgreSQL/pgvector
Sual → uyğun parçaların axtarışı → yalnız həmin mətnə əsaslanan cavab və mənbələr
```

Supabase bağlantısı (`DATABASE_URL`) qurulanda indeks uzaq PostgreSQL/pgvector bazasında saxlanır. Lokal istifadə zamanı `DATABASE_URL` boş buraxıla bilər; bu halda ChromaDB `CHROMA_DIR` qovluğunda işləyir. Layihədə Azərbaycan dilində terminal köməkçisi, FastAPI backend-i və brauzerdə işləyən yüngül chat interfeysi var. Axtarışı bütün indekslənmiş sənədlər üzrə aparmaq və ya konkret PDF seçmək mümkündür.

## Öz kompüterində işə sal

Python 3.10 və ya daha yenisi lazımdır. PowerShell-də:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

`.env` faylında `GOOGLE_API_KEY` açarını daxil et. Supabase istifadə etmək üçün `DATABASE_URL`-ə Supabase **Session pooler** PostgreSQL bağlantı sətirini yaz; paroldakı xüsusi simvollar URL-encoded olmalıdır. Bu dəyişən boş qaldıqda lokal ChromaDB istifadə olunur. Öz PDF-lərini `data/pdfs/` qovluğuna yerləşdir və indeksi yarat:

```powershell
python -m src.ingest
```

İndeks Supabase-də (və ya lokal ChromaDB-də) yaradıldıqdan sonra terminal köməkçisini başlat:

```powershell
python -m src.ask
```

Terminalda `menbeler`, `filtr: calculus`, `filtr: alman` və `filtr: hamisi` əmrlərindən istifadə edə bilərsən.

## Web chat və API

Backend-i başlat:

```powershell
uvicorn api:app --reload
```

Chat: <http://127.0.0.1:8000/> · API sənədləri: <http://127.0.0.1:8000/docs>

- `GET /health` servisin işlədiyini və seçilmiş vektor bazasına qoşulmağın mümkün olub-olmadığını bildirir (`chroma_exists` sahəsi köhnə API uyğunluğu üçün saxlanılıb).
- `GET /sources` indeksdəki PDF adlarını və səhifələrini qaytarır.
- `POST /ask` sualı və istəyə görə fayl filtrini qəbul edir: `{"question":"Sualım","filter":"calculus"}`. Cavab mənbə və səhifə ilə qaytarılır.

Web chat mənbə seçimi, cavab istinadları və tapılmış hissələrin siyahısını göstərir. `PDF əlavə et` düyməsi ilə PDF-ni yükləyib indeksə əlavə etmək olar; bunun üçün `GOOGLE_API_KEY` və güclü `UPLOAD_TOKEN` lazımdır. Tokeni forma daxil et, onu sayta və repoya yazma. Fayl maksimum 20 MB ola bilər. İndeksləmə zamanı PDF mətn parçaları Gemini API-yə göndərilir.

### Telefonda PWA kimi istifadə

Saytı telefonda HTTPS ünvanı ilə açıb brauzerin menyusundan **Əsas ekrana əlavə et** və ya **Tətbiqi quraşdır** seç. Əsas ekranda NotesCore loqosu görünəcək; tətbiq ayrıca pəncərədə açılacaq.

## Qiymətləndirmə

Nümunə sualları seçilmiş vektor bazası və Gemini ilə yoxla:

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

Render-də servis boş qaldıqda dayana bilər. Supabase bağlantısı ilə indeks deploy/restart zamanı Render diskinə bağlı qalmır; Supabase-in pulsuz planında kvota və istifadəyə görə fasilə məhdudiyyətləri ola bilər. Qurulum:

1. Supabase-də pulsuz layihə yarat və **Connect → Session pooler** bölməsindən PostgreSQL connection string-i götür.
2. Render dashboard-da `DATABASE_URL`, `GOOGLE_API_KEY` və güclü, təsadüfi `UPLOAD_TOKEN` dəyərlərini Environment variables kimi əlavə et. Connection string-i və açarları söhbətə və ya repoya yazma.
3. Deploy **Live** olduqdan sonra saytın `PDF əlavə et` bölməsindən sənədləri yüklə. Tətbiq pgvector cədvəlini ilk qoşulmada özü hazırlayır; PDF mətn parçaları Supabase-də qalır.

Supabase layihəsini silmək, kvotanı aşmaq və ya pulsuz planın siyasəti dəyişmək saxlanmaya təsir edə bilər. Lokal PDF-lər və ChromaDB GitHub-a yüklənmir.

## Təhlükəsizlik

`GOOGLE_API_KEY`, `UPLOAD_TOKEN` və `DATABASE_URL`-i `.env`-də və ya hostinq provayderinin secret bölməsində saxla. `.env`, `data/pdfs/` və `chroma_db/` `.gitignore` ilə Git-dən kənarda saxlanılır; onları repoya əlavə etmə. `/upload` tokenlə qorunur ki, ictimai istifadəçilər sənin Gemini açarınla PDF indeksləyə bilməsin.
