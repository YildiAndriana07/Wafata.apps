# 🕌 Wasilah Fatwa

**Wasilah Fatwa** adalah aplikasi web cerdas (Progressive Web App) yang dirancang untuk membantu umat Islam menemukan rujukan fatwa MUI (Majelis Ulama Indonesia) secara cepat, akurat, dan transparan. 

Aplikasi ini menggunakan teknologi **Retrieval-Augmented Generation (RAG)** untuk mencari kutipan asli dari dokumen fatwa dan merangkumnya menggunakan AI. Sistem ini diposisikan sebagai *wasilah* (alat bantu pencarian), **bukan** sebagai mufti atau pemberi fatwa baru.

## ✨ Fitur Utama

- **🔍 Pencarian Semantik:** Mencari rujukan fatwa berdasarkan kemiripan makna, bukan sekadar kecocokan kata kunci.
- **📚 Kartu Sumber (Verbatim):** Menampilkan nomor fatwa, tahun, bagian, dan kutipan asli langsung dari database.
- **🛡️ Anti-Halusinasi (Abstain):** Jika pertanyaan di luar konteks korpus atau skor kemiripan rendah, sistem akan menolak menjawab ("Rujukan tidak ditemukan").
- **✅ Verifikasi Kutipan:** Kode (bukan AI) memverifikasi setiap kutipan di jawaban dengan teks asli di korpus.
- **👨‍⚖️ Antrean Reviewer:** Jawaban dengan *confidence* rendah otomatis masuk ke antrean untuk ditinjau oleh manusia (dosen/pakar).
- **📱 PWA Ready:** Dapat diinstal di HP (Android/iOS) atau Desktop (Windows/Mac) layaknya aplikasi native.

## 🛠️ Teknologi yang Digunakan

- **Backend:** Python (FastAPI)
- **Frontend:** HTML, CSS, Vanilla JavaScript
- **AI Engine:** Google Gemini API (`google-genai`)
- **Retrieval:** TF-IDF & Cosine Similarity (In-Memory Vector Store)
- **Penyimpanan:** File JSON (Tanpa Database SQL)

## 🚀 Cara Menjalankan Secara Lokal

Ikuti langkah-langkah berikut untuk menjalankan proyek ini di komputer kamu:

### 1. Kloning Repositori
```bash
git clone https://github.com/YildiAndriana07/Wafata.apps.git
cd Wafata.apps
python -m venv venv
# Windows:
.\venv\Scripts\activate
# Mac/Linux:
source venv/bin/activate
pip install -r requirements.txt

### Jalankan : uvicorn app:app --reload --port 8000
