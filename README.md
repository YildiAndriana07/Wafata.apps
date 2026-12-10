#  Wasilah Fatwa

**Wasilah Fatwa** adalah aplikasi web cerdas (Progressive Web App) yang dirancang untuk membantu umat Islam menemukan rujukan fatwa MUI (Majelis Ulama Indonesia) secara cepat, akurat, dan transparan. 

Aplikasi ini menggunakan teknologi **Retrieval-Augmented Generation (RAG)** untuk mencari kutipan asli dari dokumen fatwa dan merangkumnya menggunakan AI. Sistem ini diposisikan sebagai *wasilah* (alat bantu pencarian), **bukan** sebagai mufti atau pemberi fatwa baru.

## Fitur Utama

- Pencarian Semantik: Mencari rujukan fatwa berdasarkan kemiripan makna, bukan sekadar kecocokan kata kunci.
- Kartu Sumber (Verbatim): Menampilkan nomor fatwa, tahun, bagian, dan kutipan asli langsung dari database.
- Anti-Halusinasi (Abstain): Jika pertanyaan di luar konteks korpus atau skor kemiripan rendah, sistem akan menolak menjawab ("Rujukan tidak ditemukan").
- Verifikasi Kutipan: Kode (bukan AI) memverifikasi setiap kutipan di jawaban dengan teks asli di korpus.
- Antrean Reviewer: Jawaban dengan *confidence* rendah otomatis masuk ke antrean untuk ditinjau oleh manusia (dosen/pakar).
- PWA Ready: Dapat diinstal di HP (Android/iOS) atau Desktop (Windows/Mac) layaknya aplikasi native.

## Tech Stack

| Lapisan | Teknologi | Keterangan |
|---|---|---|
| Backend | Python 3.12, FastAPI 0.115, Uvicorn | Semua logika ada di `app.py` |
| Frontend | HTML + CSS + Vanilla JavaScript, template Jinja2 | `templates/` (3 halaman) dan `static/app.js` |
| LLM | Google Gemini (`google-genai`), model `gemini-3.5-flash-lite` | Model termurah yang masuk free tier |
| Embedding | `gemini-embedding-001`, 768 dimensi | Disimpan di `data/embeddings.npz` |
| Retrieval cadangan | TF-IDF + cosine similarity (NumPy) | Dipakai kalau API key kosong atau Gemini error |
| Penyimpanan | File JSON | Korpus, log, dan cache. Tanpa database |
| Auth reviewer | HTTP Basic Auth | Akun dari `.env` |
| PWA | `manifest.json` + service worker (`static/sw.js`) | Bisa di-install di HP dan desktop |

### Struktur folder

```
app.py                     ← backend: API, retrieval, Gemini, verifikasi kutipan
ingest.py                  ← kelola korpus: cek, tambah fatwa, buat embedding
eval.py                    ← evaluasi pakai golden set (+ gerbang kualitas CI, --apply ambang ke .env)
data/
  fatwa_tambahan.json      ← korpus yang DIPAKAI: fatwa resmi (59 potongan dari 24 fatwa, ada sumber_url + status verifikasi)
  fatwa_corpus.json        ← korpus awal kelompok, TIDAK dipakai (12 entri tidak cocok dengan dokumen resmi MUI)
  sumber_txt/              ← teks sumber fatwa yang di-ingest (untuk dicek/ingest ulang)
  golden_set.json          ← 70 pertanyaan uji
  logs.json                ← (dibuat otomatis, tidak di-commit) log pertanyaan + status review
  embeddings.npz           ← (dibuat otomatis, tidak di-commit)
  cache_jawaban.json       ← (dibuat otomatis, tidak di-commit)
templates/                 ← index.html, about.html, review.html
static/                    ← app.js, style.css, sw.js, manifest.json, ikon
tests/                     ← tes otomatis (pytest)
.github/workflows/ci.yml   ← CI: cek korpus, tes, dan gerbang kualitas di setiap push/PR
Dockerfile, render.yaml    ← deploy (lihat bagian Deploy)
```

### Endpoint

| Method | Path | Fungsi |
|---|---|---|
| GET | `/`, `/about` | Halaman utama dan tentang |
| POST | `/api/ask` | Kirim pertanyaan, balikan jawaban + sumber + hasil verifikasi |
| POST | `/api/feedback` | Simpan 👍/👎 untuk satu jawaban |
| GET | `/api/fatwa` | Daftar seluruh korpus |
| GET | `/api/health` | Status: model aktif, mode pencarian, ambang |
| GET | `/review` | Halaman reviewer (login) |
| GET | `/api/review/queue`, `/api/logs` | Antrean review dan log (login) |
| POST | `/api/review/{id}` | Setujui / tolak / koreksi jawaban (login) |

## Flow Sistem

```mermaid
flowchart TD
    A[Pengguna mengetik pertanyaan] --> B[POST /api/ask<br/>validasi + rate limit]
    B --> C{Ada API key<br/>& embedding?}
    C -- Ya --> D[Embedding pertanyaan<br/>gemini-embedding-001]
    C -- Tidak --> E[Vektor TF-IDF]
    D --> F[Cosine similarity ke semua potongan fatwa<br/>ambil TOP_K = 4]
    E --> F
    F --> G{Skor tertinggi<br/>≥ ambang?}
    G -- Tidak --> H[Abstain:<br/>'Rujukan tidak ditemukan dalam korpus.'<br/>tanpa panggil Gemini]
    G -- Ya --> J{Ada API key?}
    J -- Ya --> I{Jawaban sudah<br/>ada di cache?}
    I -- Ya --> L
    I -- Tidak --> K[Gemini merangkum<br/>wajib kutip persis + nomor n]
    J -- Tidak --> K2[Mode tanpa AI:<br/>kutipan langsung rujukan teratas]
    K -- Gemini error / kuota habis --> K2
    K --> L[Verifikasi kutipan oleh kode<br/>kutipan harus ada di teks fatwa n]
    K2 --> L
    L --> M{Lolos verifikasi<br/>& skor jauh di atas ambang?}
    M -- Ya --> N[Tampilkan jawaban + kartu sumber<br/>badge Terverifikasi]
    M -- Tidak --> O[Tampilkan + masuk antrean reviewer]
    H --> P[Simpan ke logs.json]
    N --> P
    O --> P
    P --> Q[Reviewer menyetujui / menolak di /review]
```

Ringkasnya:
1. Pertanyaan dicocokkan ke semua potongan fatwa. Pakai embedding kalau ada API key, pakai TF-IDF kalau tidak.
2. Kalau skor tertinggi di bawah ambang, sistem menolak menjawab. Ini prinsip *wasilah*: lebih baik diam daripada mengarang.
3. Kalau lolos, Gemini merangkum hanya dari potongan yang ditemukan, dan wajib menyertakan kutipan persis.
4. Kode (bukan AI) mengecek setiap kutipan benar-benar ada di teks fatwa yang dirujuk.
5. Jawaban yang meragukan masuk antrean untuk diperiksa manusia.

## Cara Menjalankan Secara Lokal

Ikuti langkah-langkah berikut untuk menjalankan proyek ini di komputer kamu:

### 1. Kloning repositori dan pasang dependensi
```bash
git clone https://github.com/YildiAndriana07/Wafata.apps.git
cd Wafata.apps
python -m venv venv
# Windows:
.\venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate
pip install -r requirements.txt
```

### 2. Isi API key Gemini
```bash
# Windows:
copy .env.example .env
# Mac/Linux:
cp .env.example .env
```
Buka `.env`, ganti `GEMINI_API_KEY=your_api_key_here` dengan key gratis dari https://aistudio.google.com/apikey.
Isi juga `REVIEWER_PASS` (minimal 10 karakter). Selama kosong, halaman `/review` **nonaktif**. Password lama `wasilah2024` sengaja ditolak karena pernah tertulis di repo publik. Contoh membuat password acak:
```bash
python -c "import secrets; print(secrets.token_urlsafe(16))"
```

Tanpa API key aplikasi tetap jalan dalam **mode tanpa AI**: pencarian memakai TF-IDF dan jawabannya berupa kutipan langsung dari fatwa.

### 3. (Sekali saja, kalau ada API key) buat embedding semantik
```bash
python ingest.py embed
```
Kalau langkah ini dilewati, embedding dibuat otomatis saat server pertama kali jalan.

### 4. Jalankan
```bash
uvicorn app:app --reload --port 8000
```
Buka http://localhost:8000. Halaman reviewer ada di http://localhost:8000/review.

## Mode kerja

| Kondisi | Pencarian | Jawaban |
|---|---|---|
| Ada API key | Semantik (Gemini Embedding) | Ringkasan Gemini, wajib mengutip persis + nomor [n], diverifikasi kode |
| Tanpa key / Gemini error / kuota habis | TF-IDF | Kutipan langsung rujukan teratas (tanpa AI) |
| Skor di bawah ambang | - | "Rujukan tidak ditemukan dalam korpus." |

Hemat kuota free tier: jawaban untuk pertanyaan yang sama disimpan di `data/cache_jawaban.json`, embedding hanya dibuat untuk fatwa baru/berubah, dan pertanyaan yang ditolak tidak memanggil Gemini sama sekali.

## Menambah fatwa (F7)

Korpus asli `data/fatwa_corpus.json` tidak diubah. Fatwa baru masuk ke `data/fatwa_tambahan.json`.

```bash
python ingest.py cek                       # validasi semua file korpus
python ingest.py tambah --file fatwa.txt --nomor "Fatwa MUI No. 1 Tahun 2004" \
    --tahun 2004 --tema muamalah --judul "Bunga (Interest/Fa'idah)" \
    --sumber-url "https://..." --dry-run    # hapus --dry-run untuk menyimpan
python ingest.py embed                     # perbarui embedding (butuh API key)
```
Di file teks, baris `## Nama Bagian` menandai bagian (Menimbang, Memutuskan, dst.). Paragraf panjang dipecah sekitar 800 karakter.

## Evaluasi (PRD bagian 11)

Golden set ada di `data/golden_set.json` (70 pertanyaan: 60 dalam korpus, 10 di luar korpus).

```bash
python eval.py                         # retrieval + abstain, tanpa memakai kuota generasi
python eval.py --generate --limit 10   # + uji jawaban Gemini vs baseline tanpa RAG (memakai kuota)
```
Hasilnya ditulis ke `eval_report.md`, termasuk saran nilai `SEMANTIC_THRESHOLD`.

## Tes otomatis & CI

```bash
pip install -r requirements-dev.txt
python ingest.py cek                                  # korpus valid, setiap fatwa punya sumber_url, id golden set ada
pytest -q                                             # 20 tes: API, verifikasi kutipan, reviewer, rate limit, akses bersamaan
python eval.py --min-hitk 0.95 --min-abstain 0.9      # gerbang kualitas retrieval (exit 1 kalau turun)
```
Ketiganya otomatis dijalankan GitHub Actions (`.github/workflows/ci.yml`) di setiap push dan pull request, tanpa API key. PR yang merusak korpus atau menurunkan kualitas pencarian akan ditandai merah.

## Deploy

Aplikasi menyimpan log, antrean reviewer, cache, dan embedding di file. Jadi hosting **harus punya disk persisten**, dan aplikasi harus berjalan dengan **1 worker**.

**Render (paling mudah):** repo ini sudah punya `render.yaml`.
1. Di dashboard Render: *New → Blueprint →* pilih repo ini.
2. Isi `GEMINI_API_KEY` dan `REVIEWER_PASS` di halaman environment.
3. Disk 1 GB otomatis dipasang di `/var/data`. Disk butuh paket berbayar; di paket gratis aplikasi tetap jalan, tapi log dan antrean reviewer hilang setiap kali server restart.

**Railway / VPS / hosting lain yang mendukung Docker:**
```bash
docker build -t wasilah-fatwa .
docker run -p 8000:8000 -v wasilah-data:/var/data \
  -e GEMINI_API_KEY=... -e REVIEWER_PASS=... wasilah-fatwa
```

| Variabel | Fungsi saat deploy |
|---|---|
| `STATE_DIR` | Folder untuk logs.json, cache, embedding. Default `data/`; di Docker `/var/data` |
| `TRUST_PROXY` | `true` kalau di belakang proxy (Render/Railway/Nginx) supaya rate limit memakai IP asli pengguna |
| `GEMINI_API_KEY`, `REVIEWER_PASS` | Rahasia: isi di dashboard hosting, **jangan** di-commit |

Jangan upload file `.env`. Setelah deploy, cek `https://<alamat>/api/health`: `reviewer_enabled` harus `true` dan `corpus_files` harus `["fatwa_tambahan.json"]`.

## Kondisi Terkini (update 10 Desember 2026)

### Penyempurnaan 10 Desember 2026
- **Korpus lama dinonaktifkan.** Default `CORPUS_FILES` sekarang hanya `fatwa_tambahan.json`. Sebelumnya aplikasi bisa menjawab "zakat fitrah dengan uang tidak sah" dari fatwa No. 11/2008 yang tidak pernah ada, padahal fatwa asli 65/2022 membolehkannya. Kalau `fatwa_corpus.json` dimuat lagi, server menampilkan peringatan.
- **`data/logs.json` tidak lagi di-commit.** File itu berisi pertanyaan pengguna sungguhan.
- **Halaman reviewer aman secara default.** `/review` nonaktif sampai `REVIEWER_PASS` diisi minimal 10 karakter.
- **Bug verifikasi kutipan di mode tanpa AI diperbaiki.** Kutipan [1] keliru dipasangkan dengan label [2] di baris berikutnya, sehingga setiap jawaban dengan lebih dari satu sumber dianggap "gagal verifikasi" dan masuk antrean reviewer. Kutipan yang memuat tanda kutip (add-004, add-040) juga terpotong.
- **Aman untuk banyak pengguna sekaligus.** Semua perubahan log, antrean, dan cache memakai kunci (lock), sehingga file JSON tidak rusak walaupun ada banyak permintaan bersamaan. Ada tes khusus untuk ini.
- **Pencarian TF-IDF lebih paham bahasa Indonesia:**
  - Stemming Sastrawi ("zakatnya" dianggap "zakat").
  - Apostrof diabaikan ("jum'at" dianggap "jumat").
  - Sinonim sehari-hari, misalnya kripto → cryptocurrency, pinjol/paylater → pembiayaan berbasis teknologi, suap → risywah, vaksin → imunisasi, medsos → media sosial, nikah siri → bawah tangan.
- **Validasi lebih ketat.** Aksi reviewer divalidasi dengan Pydantic. Versi `google-genai` dikunci. Rate limit membaca IP asli di belakang proxy (`TRUST_PROXY`).
- **Alat bantu baru.** `eval.py --apply` menulis ambang terbaik ke `.env`. `ingest.py cek` kini memastikan setiap fatwa punya `sumber_url` dan setiap id di golden set benar-benar ada.
- **Verifikasi korpus (tugas 5) dituntaskan:**
  - add-014 (kripto): angka 1 disamakan dengan teks resmi mui.or.id.
  - add-011 s.d. 013 (DSN 117/2018): cocok kata per kata dengan kutipan di dua jurnal independen. PDF resmi DSN masih belum bisa diakses, jadi statusnya "terverifikasi sekunder".
- **Golden set disesuaikan dengan korpus baru:** 52 pertanyaan dalam korpus dan 18 di luar korpus.
  - Pertanyaan yang dulu hanya punya rujukan palsu (tarawih, qunut, asuransi syariah, dsb.) sekarang harus ditolak sistem.
  - Paylater, air suci mensucikan, dan warisan anak angkat dipetakan ke fatwa resmi.

### Hasil uji terbaru (mode TF-IDF, korpus resmi saja)

| Metrik | Tanpa stemming | Dengan stemming + sinonim |
|---|---|---|
| Fatwa benar di peringkat 1 (hit@1) | 44/52 (85%) | 43/52 (83%) |
| Fatwa benar di 4 teratas (hit@4) | 52/52 (100%) | 52/52 (100%) |
| Pertanyaan valid yang dijawab benar | 37/52 (71%) | 38/52 (73%) |
| Pertanyaan valid yang salah ditolak | 9/52 | 6/52 |
| Pertanyaan di luar korpus yang ditolak | 17/18 | 17/18 |
| Akurasi keseluruhan | 77% | 79% |

Satu pertanyaan di luar korpus yang lolos adalah "batas wasiat anak angkat". Pertanyaan itu terjawab dengan fatwa adopsi 1984 yang memang mirip, tapi tidak membahas wasiat. Batas ini wajar untuk TF-IDF; pencarian semantik diharapkan lebih baik (tugas 2).

### Update 9 Desember 2026

### Sudah dikerjakan
- **Model Gemini diganti.** `gemini-2.0-flash` sudah dimatikan Google per 1 Juni 2026, jadi sebelumnya AI tidak pernah jalan. Sekarang default `gemini-3.5-flash-lite` (paling hemat untuk API key gratis).
- **Pencarian semantik.** Memakai Gemini Embedding, dengan cadangan TF-IDF otomatis kalau API key kosong, error, atau kuota habis.
- **Ambang skor dikalibrasi ulang.** Sebelumnya 10 dari 12 pertanyaan valid malah ditolak. Ambang sekarang dipisah per mode (`TFIDF_THRESHOLD`, `SEMANTIC_THRESHOLD`).
- **Verifikasi kutipan.** Jawaban AI wajib mengutip persis plus nomor `[n]`, lalu kode mengecek kutipan itu benar-benar ada di fatwa yang dirujuk. Yang gagal masuk antrean reviewer.
- **Hemat kuota.**
  - Jawaban untuk pertanyaan yang sama diambil dari cache.
  - Pertanyaan yang ditolak tidak memanggil Gemini.
  - Embedding hanya dibuat untuk fatwa baru atau yang berubah.
- **Keamanan.**
  - Celah XSS di halaman reviewer ditutup.
  - Validasi input (kosong ditolak, maksimal 500 karakter).
  - Rate limit 20 pertanyaan per menit per IP.
  - Penulisan file JSON aman dari akses bersamaan.
- **Fitur PRD.**
  - Banner "Wasilah, bukan mufti" (F4).
  - Tombol feedback 👍/👎.
  - Link ke dokumen sumber.
  - PWA berfungsi (ikon dan service worker diperbaiki).
  - Skrip `ingest.py` (F7) dan `eval.py` (bagian 11).
- **Korpus ditambah tanpa mengubah data lama.** 14 potongan baru di `data/fatwa_tambahan.json`:
  - Fatwa MUI No. 1/2004 (Bunga)
  - Fatwa MUI No. 3/2003 (Zakat Penghasilan)
  - Fatwa MUI No. 14/2020 (Ibadah saat COVID-19)
  - Fatwa DSN-MUI No. 117/2018 (Fintech Syariah)
  - Ijtima' Ulama VII 2021 (Kripto)

  Masing-masing ada `sumber_url`-nya. `data/fatwa_corpus.json` dan `data/logs.json` tidak diubah.

### Hasil uji 9 Desember (mode TF-IDF, korpus lama + tambahan; sudah tidak berlaku)

| Metrik | Nilai |
|---|---|
| Fatwa benar di peringkat 1 (hit@1) | 29/32 (91%) |
| Fatwa benar di 4 teratas (hit@4) | 32/32 (100%) |
| Pertanyaan valid yang dijawab benar | 22/32 (69%) |
| Pertanyaan di luar korpus yang ditolak | 8/8 (100%) |

Pengujian lain yang sudah lolos:
- Input kosong ditolak dengan kode 400, input terlalu panjang dengan 422.
- Rate limit membalas 429.
- API key salah tidak membuat aplikasi crash; aplikasi otomatis pindah ke mode tanpa AI.
- Uji XSS di halaman `/review`.

**Belum dites:** jawaban Gemini dan pencarian semantik, karena butuh API key.

### Catatan penting
- **12 entri di `data/fatwa_corpus.json` sudah dicek (tugas 4): tidak ada yang cocok dengan dokumen resmi MUI**, dua di antaranya bertentangan dengan fatwa asli. Sejak 10 Desember file ini **tidak dipakai lagi** (`CORPUS_FILES=fatwa_tambahan.json`). File tetap disimpan sebagai arsip. Detail di `docs/LAPORAN_TUGAS_4-7_KORPUS.md`.
- **Ambang TF-IDF sengaja dibiarkan 0.35.** `eval.py` menyarankan 0.32 dengan akurasi sama, tapi pertanyaan "judi online" punya skor 0.313, terlalu mepet. Prinsipnya lebih baik menolak daripada salah jawab.
- **Halaman `/review` nonaktif sampai `REVIEWER_PASS` diisi** (minimal 10 karakter; `wasilah2024` ditolak).

## Langkah Pengerjaan Lanjutan (Pembagian Tugas)

Isi kolom PIC dengan nama anggota yang mengerjakan, lalu centang kalau sudah selesai.

| # | Tugas | Detail | PIC |
|---|---|---|---|
| 1 | Aktifkan Gemini | Buat API key gratis, isi `.env`, jalankan `python ingest.py embed`, cek jawaban AI muncul di web | |
| 2 | Kalibrasi ambang semantik | Jalankan `python eval.py`, ambil saran `SEMANTIC_THRESHOLD` dari `eval_report.md`, set di `.env`, jalankan ulang | |
| 3 | Uji RAG vs tanpa RAG | `python eval.py --generate --limit 10`, masukkan angkanya ke laporan (bukti anti-halusinasi) | |
| 4 | Verifikasi korpus lama | Cocokkan 12 entri `fatwa_corpus.json` dengan PDF resmi MUI. Data yang salah diganti setelah disepakati kelompok | fakkk ✅ 12/12 tidak cocok, korpus lama dinonaktifkan |
| 5 | Verifikasi korpus tambahan | Cek ulang teks di `fatwa_tambahan.json` (sebagian hasil OCR) dengan sumber di `sumber_url` | fakkk ✅ (add-014 diperbaiki sesuai mui.or.id; add-011 s.d. 013 terverifikasi lewat 2 jurnal, PDF resmi DSN belum bisa diakses) |
| 6 | Perluas korpus | Tambah fatwa lain lewat `python ingest.py tambah ...`, misalnya merokok, vaksin, musik, judi online. Saat ini semuanya masih ditolak karena belum ada di korpus | fakkk ✅ +19 fatwa (add-015 s.d. 059) |
| 7 | Review golden set | Periksa dan tambah pertanyaan di `data/golden_set.json`, termasuk pertanyaan untuk fatwa baru dari tugas 6 | fakkk ✅ 70 pertanyaan |
| 8 | Uji reviewer | Isi `REVIEWER_PASS`, login `/review`, coba setujui/tolak antrean di browser (alur API sudah dites otomatis) | |
| 9 | Uji PWA di HP | Install dari browser HP (Android/iOS), cek tampilan mobile dan mode offline | |
| 10 | Deploy | Pakai `render.yaml` atau `Dockerfile` (lihat bagian Deploy), isi `GEMINI_API_KEY` & `REVIEWER_PASS` di dashboard | |
| 11 | Laporan & presentasi | Tulis metodologi, hasil evaluasi (tugas 2–3), dan prinsip *wasilah* untuk mata kuliah ICT dan Islam | |

Saran urutan: 1 → 2 → 3 bisa dikerjakan satu orang. 4, 5, 6, 7 bisa paralel. 10 dikerjakan terakhir setelah korpus final.
