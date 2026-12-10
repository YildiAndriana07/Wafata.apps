import os
import json
import math
import re
import hashlib
import secrets
import threading
import time
from collections import OrderedDict, defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import List, Dict, Any, Literal, Optional

from fastapi import FastAPI, HTTPException, Request, Depends, status
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from pydantic import BaseModel, Field
from dotenv import load_dotenv
import numpy as np

load_dotenv()

# ---------- Konfigurasi ----------
# Semua bisa diubah lewat file .env (lihat .env.example)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
# Model paling hemat yang masih didukung resmi (cek: https://aistudio.google.com/docs/deprecations)
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
EMBEDDING_DIM = int(os.getenv("EMBEDDING_DIM", "768"))
GEMINI_MAX_OUTPUT_TOKENS = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "600"))
GEMINI_TEMPERATURE = float(os.getenv("GEMINI_TEMPERATURE", "0.1"))

REVIEWER_USER = os.getenv("REVIEWER_USER", "reviewer")
# Password lama yang pernah tertulis di repo publik: dianggap bocor, jadi ditolak.
DEFAULT_REVIEWER_PASS = "wasilah2024"
REVIEWER_PASS = os.getenv("REVIEWER_PASS", "").strip()
MIN_REVIEWER_PASS_LEN = 10

# Ambang abstain dibedakan per mode, karena skala skornya berbeda.
# TF-IDF (tanpa API key): skor relevan umumnya 0.3-0.7.
# Semantik (embedding Gemini): kalibrasi ulang dengan `python eval.py`.
TFIDF_THRESHOLD = float(os.getenv("TFIDF_THRESHOLD", "0.35"))
SEMANTIC_THRESHOLD = float(os.getenv("SEMANTIC_THRESHOLD", "0.60"))
# Jawaban dengan skor < ambang + margin ditandai "Perlu Tinjauan".
REVIEW_MARGIN = float(os.getenv("REVIEW_MARGIN", "0.10"))
TOP_K = int(os.getenv("TOP_K", "4"))
RATE_LIMIT_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MIN", "20"))
MAX_REVIEW_QUEUE = int(os.getenv("MAX_REVIEW_QUEUE", "1000"))
# Aktifkan hanya kalau aplikasi berjalan di belakang reverse proxy (Render, Railway, Nginx),
# supaya rate limit memakai IP asli pengguna dari header X-Forwarded-For, bukan IP proxy.
TRUST_PROXY = os.getenv("TRUST_PROXY", "false").strip().lower() in {"1", "true", "yes", "ya"}

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
# File korpus dimuat berurutan dari folder data/.
# Default hanya fatwa_tambahan.json (fatwa resmi yang punya sumber_url dan status verifikasi).
# fatwa_corpus.json (korpus awal) TIDAK dipakai: 12 entrinya tidak cocok dengan dokumen resmi MUI
# dan dua di antaranya bertentangan dengan fatwa asli. Lihat docs/LAPORAN_TUGAS_4-7_KORPUS.md.
CORPUS_FILES = [f.strip() for f in os.getenv(
    "CORPUS_FILES", "fatwa_tambahan.json").split(",") if f.strip()]
# File yang ditulis saat aplikasi berjalan (log, cache, embedding). Saat deploy, arahkan ke disk
# persisten, misalnya STATE_DIR=/var/data, supaya tidak hilang setiap kali server di-restart.
STATE_DIR = Path(os.getenv("STATE_DIR", str(DATA_DIR)))
LOGS_PATH = STATE_DIR / "logs.json"
EMBEDDINGS_PATH = STATE_DIR / "embeddings.npz"
ANSWER_CACHE_PATH = STATE_DIR / "cache_jawaban.json"

DATA_DIR.mkdir(exist_ok=True)
STATE_DIR.mkdir(parents=True, exist_ok=True)

NOT_FOUND_TEXT = "Rujukan tidak ditemukan dalam korpus."

# ---------- In-memory storage ----------
corpus: List[Dict[str, Any]] = []
corpus_embeddings: Optional[np.ndarray] = None   # TF-IDF
semantic_embeddings: Optional[np.ndarray] = None  # Gemini embedding
review_queue: List[Dict[str, Any]] = []
activity_logs: List[Dict[str, Any]] = []
answer_cache: Dict[str, Dict[str, Any]] = {}
query_embedding_cache: "OrderedDict[str, np.ndarray]" = OrderedDict()

VOCAB: Dict[str, int] = {}
IDF: Optional[np.ndarray] = None

# RLock: fungsi yang sudah memegang kunci boleh memanggil save_logs() tanpa deadlock.
# Semua perubahan pada activity_logs, review_queue, dan answer_cache WAJIB di dalam kunci ini,
# karena endpoint `def` dijalankan FastAPI di beberapa thread sekaligus.
_store_lock = threading.RLock()
_gemini_client = None


def gemini_enabled() -> bool:
    return bool(GEMINI_API_KEY) and GEMINI_API_KEY != "your_api_key_here"


def get_client():
    """Client Gemini dibuat sekali saja, bukan per request."""
    global _gemini_client
    if _gemini_client is None:
        from google import genai
        _gemini_client = genai.Client(api_key=GEMINI_API_KEY)
    return _gemini_client


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def write_json_atomic(path: Path, data: Any):
    """Tulis ke file sementara lalu ganti, supaya file tidak korup kalau proses mati di tengah jalan."""
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


# ---------- Embedding (TF-IDF sederhana, mode tanpa API key) ----------
STOPWORDS = {
    "yang", "dan", "di", "ke", "dari", "untuk", "pada", "adalah", "itu",
    "ini", "dengan", "atau", "juga", "akan", "dalam", "oleh", "karena",
    "tidak", "bisa", "bagi", "para", "sebagai", "agar", "sudah",
    "ada", "saat", "setelah", "sebuah", "suatu", "hal", "secara", "namun",
    "tetapi", "serta",
    "a", "an", "the", "of", "to", "in", "is", "are", "was", "were",
    # Kata tanya & kata umum di pertanyaan: muncul di hampir semua pertanyaan,
    # jadi justru menurunkan skor pertanyaan yang relevan bila ikut dihitung.
    "apa", "apakah", "bagaimana", "gimana", "bolehkah", "boleh", "berapa", "siapa",
    "mengapa", "kenapa", "hukum", "hukumnya", "menurut", "islam", "saya", "kalau",
    "kah", "dong", "ya", "gak", "nggak", "enggak", "tidak", "atau", "mana", "the",
}


# Sinonim & ejaan populer -> istilah yang dipakai di teks fatwa. Kata asli tetap dipertahankan,
# sinonim hanya DITAMBAHKAN. Sengaja dibuat umum (bahasa sehari-hari), bukan disetel per soal uji.
SYNONYMS: Dict[str, List[str]] = {
    "sholat": ["shalat"], "salat": ["shalat"], "solat": ["shalat"],
    "jumatan": ["jumat"], "jumaatan": ["jumat"],
    "kripto": ["cryptocurrency"], "crypto": ["cryptocurrency"], "bitcoin": ["cryptocurrency"],
    "pinjol": ["pembiayaan", "teknologi", "informasi"],
    "paylater": ["pembiayaan", "teknologi", "informasi"],
    "fintech": ["pembiayaan", "teknologi", "informasi"],
    "suap": ["risywah"], "sogok": ["risywah"], "nyogok": ["risywah"],
    "medsos": ["media", "sosial"], "hoax": ["hoaks"],
    "vaksin": ["imunisasi"], "vaksinasi": ["imunisasi"],
    "miras": ["minuman", "khamr", "alkohol"], "mabuk": ["khamr"],
    "siri": ["bawah", "tangan"],
    "daring": ["online", "virtual"],
    "narkoba": ["narkotika"],
    "adopsi": ["angkat"],
}

STEMMING = os.getenv("STEMMING", "true").strip().lower() not in {"0", "false", "no", "tidak"}
_stemmer = None


def _get_stemmer():
    """Stemmer bahasa Indonesia (Sastrawi): 'berzakat', 'zakatnya' -> 'zakat'.
    Kalau paket belum terpasang, pencarian tetap jalan tanpa stemming."""
    global _stemmer, STEMMING
    if _stemmer is None and STEMMING:
        try:
            from Sastrawi.Stemmer.StemmerFactory import StemmerFactory
            _stemmer = StemmerFactory().create_stemmer()
        except ImportError:
            print("[Wasilah] PySastrawi belum terpasang, stemming dimatikan (pip install -r requirements.txt).")
            STEMMING = False
    return _stemmer


@lru_cache(maxsize=50000)
def stem_word(word: str) -> str:
    stemmer = _get_stemmer()
    if stemmer is None or word.isdigit():
        return word
    return stemmer.stem(word) or word


def tokenize(text: str) -> List[str]:
    # Hapus apostrof di dalam kata supaya "jum'at" == "jumat" dan "syar'i" == "syari"
    text = re.sub(r"[’'`‘]", "", text.lower())
    out: List[str] = []
    for tok in re.findall(r"[a-z0-9]+", text):
        if tok in STOPWORDS or len(tok) <= 1:
            continue
        for t in [tok] + SYNONYMS.get(tok, []):
            s = stem_word(t)
            if s not in STOPWORDS and len(s) > 1:
                out.append(s)
    return out


def build_vocabulary(texts: List[str]) -> Dict[str, int]:
    vocab: Dict[str, int] = {}
    for t in texts:
        for tok in tokenize(t):
            if tok not in vocab:
                vocab[tok] = len(vocab)
    return vocab


def tfidf_vector(text: str, vocab: Dict[str, int], idf: np.ndarray) -> np.ndarray:
    tokens = tokenize(text)
    vec = np.zeros(len(vocab))
    if not tokens:
        return vec
    counts: Dict[str, int] = {}
    for tok in tokens:
        if tok in vocab:
            counts[tok] = counts.get(tok, 0) + 1
    total = sum(counts.values())
    for tok, c in counts.items():
        idx = vocab[tok]
        vec[idx] = (c / total) * idf[idx]
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec = vec / norm
    return vec


def compute_idf(docs_tokens: List[List[str]], vocab: Dict[str, int]) -> np.ndarray:
    n = len(docs_tokens)
    doc_sets = [set(toks) for toks in docs_tokens]
    idf = np.ones(len(vocab))
    for tok, idx in vocab.items():
        df = sum(1 for toks in doc_sets if tok in toks)
        idf[idx] = math.log((1 + n) / (1 + df)) + 1
    return idf


def doc_text(item: Dict[str, Any]) -> str:
    return f"{item.get('judul', '')} {item.get('bagian', '')} {item.get('teks', '')}"


def build_tfidf():
    global VOCAB, IDF, corpus_embeddings
    texts = [doc_text(item) for item in corpus]
    VOCAB = build_vocabulary(texts)
    IDF = compute_idf([tokenize(t) for t in texts], VOCAB)
    corpus_embeddings = np.stack([tfidf_vector(t, VOCAB, IDF) for t in texts])


# ---------- Embedding semantik (Gemini) ----------
def item_hash(item: Dict[str, Any]) -> str:
    return hashlib.sha256(doc_text(item).encode("utf-8")).hexdigest()[:16]


def _normalize_rows(m: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return m / norms


def embed_texts(texts: List[str], task_type: str) -> np.ndarray:
    """Embedding banyak teks sekaligus (gemini-embedding-001 menerima list dalam satu request)."""
    from google.genai import types
    client = get_client()
    vectors = []
    batch = 100
    for i in range(0, len(texts), batch):
        res = client.models.embed_content(
            model=EMBEDDING_MODEL,
            contents=texts[i:i + batch],
            config=types.EmbedContentConfig(task_type=task_type, output_dimensionality=EMBEDDING_DIM),
        )
        vectors.extend(e.values for e in res.embeddings)
    # Dimensi < 3072 wajib dinormalisasi ulang (lihat dokumentasi Gemini Embedding)
    return _normalize_rows(np.array(vectors, dtype=np.float32))


def build_semantic_index(force: bool = False) -> int:
    """Buat/perbarui data/embeddings.npz. Hanya fatwa yang baru/berubah yang di-embed ulang (hemat kuota).
    Mengembalikan jumlah fatwa yang di-embed."""
    old: Dict[str, np.ndarray] = {}
    if EMBEDDINGS_PATH.exists() and not force:
        z = np.load(EMBEDDINGS_PATH, allow_pickle=False)
        if str(z["model"]) == EMBEDDING_MODEL and int(z["dim"]) == EMBEDDING_DIM:
            for key, vec in zip(z["keys"], z["vectors"]):
                old[str(key)] = vec

    keys = [f"{item['id']}:{item_hash(item)}" for item in corpus]
    missing = [i for i, k in enumerate(keys) if k not in old]
    if missing:
        new_vecs = embed_texts(
            [f"{corpus[i].get('judul', '')} - {corpus[i].get('bagian', '')}\n{corpus[i].get('teks', '')}" for i in missing],
            "RETRIEVAL_DOCUMENT",
        )
        for i, vec in zip(missing, new_vecs):
            old[keys[i]] = vec
    vectors = np.stack([old[k] for k in keys])
    np.savez(EMBEDDINGS_PATH, keys=np.array(keys), vectors=vectors,
             model=np.array(EMBEDDING_MODEL), dim=np.array(EMBEDDING_DIM))
    return len(missing)


def load_semantic_index():
    """Muat embedding semantik. Kalau ada API key tapi indeks belum ada/usang, dibuat otomatis."""
    global semantic_embeddings
    semantic_embeddings = None
    if not gemini_enabled():
        return
    try:
        build_semantic_index()
        z = np.load(EMBEDDINGS_PATH, allow_pickle=False)
        semantic_embeddings = z["vectors"].astype(np.float32)
        print(f"[Wasilah] Mode semantik aktif ({EMBEDDING_MODEL}, {len(corpus)} fatwa).")
    except Exception as e:  # jaringan/kuota/key salah -> tetap jalan dengan TF-IDF
        print(f"[Wasilah] Embedding Gemini gagal, memakai TF-IDF. Detail: {e}")
        semantic_embeddings = None


def retrieval_mode() -> str:
    return "semantik" if semantic_embeddings is not None else "tfidf"


def active_threshold() -> float:
    return SEMANTIC_THRESHOLD if retrieval_mode() == "semantik" else TFIDF_THRESHOLD


# ---------- Muat data ----------
def load_corpus():
    global corpus
    items: List[Dict[str, Any]] = []
    seen = set()
    for name in CORPUS_FILES:
        path = DATA_DIR / name
        if not path.exists():
            if name == CORPUS_FILES[0]:
                raise RuntimeError(f"Corpus tidak ditemukan: {path}")
            continue
        with open(path, "r", encoding="utf-8") as f:
            for item in json.load(f):
                if item["id"] in seen:
                    print(f"[Wasilah] Peringatan: id duplikat {item['id']} di {name}, dilewati.")
                    continue
                seen.add(item["id"])
                item.setdefault("sumber_file", name)
                items.append(item)
    corpus = items
    build_tfidf()
    load_logs()
    load_answer_cache()
    load_semantic_index()


def load_logs():
    global activity_logs, review_queue
    if LOGS_PATH.exists():
        try:
            with open(LOGS_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
                activity_logs = data.get("logs", [])
                review_queue = data.get("review_queue", [])
        except json.JSONDecodeError:
            # Jika file log rusak/kosong, abaikan dan mulai baru
            activity_logs = []
            review_queue = []


def save_logs():
    with _store_lock:
        write_json_atomic(LOGS_PATH, {"logs": activity_logs, "review_queue": review_queue})


def reviewer_enabled() -> bool:
    """Halaman reviewer hanya aktif kalau REVIEWER_PASS diisi sendiri dan cukup panjang.
    Password lama 'wasilah2024' pernah tertulis di repo publik, jadi ditolak."""
    return len(REVIEWER_PASS) >= MIN_REVIEWER_PASS_LEN and REVIEWER_PASS != DEFAULT_REVIEWER_PASS


def load_answer_cache():
    global answer_cache
    if ANSWER_CACHE_PATH.exists():
        try:
            with open(ANSWER_CACHE_PATH, "r", encoding="utf-8") as f:
                answer_cache = json.load(f)
        except json.JSONDecodeError:
            answer_cache = {}


def save_answer_cache():
    with _store_lock:  # pemanggil boleh sudah memegang kunci (RLock)
        # Batasi ukuran cache
        while len(answer_cache) > 1000:
            answer_cache.pop(next(iter(answer_cache)))
        write_json_atomic(ANSWER_CACHE_PATH, answer_cache)


# ---------- Retrieval ----------
def normalize_question(q: str) -> str:
    return re.sub(r"\s+", " ", q.strip().lower())


def query_vector_semantic(question: str) -> np.ndarray:
    key = normalize_question(question)
    if key in query_embedding_cache:
        query_embedding_cache.move_to_end(key)
        return query_embedding_cache[key]
    vec = embed_texts([question], "RETRIEVAL_QUERY")[0]
    query_embedding_cache[key] = vec
    if len(query_embedding_cache) > 500:
        query_embedding_cache.popitem(last=False)
    return vec


def retrieve(question: str, k: int = TOP_K, mode: Optional[str] = None) -> List[Dict[str, Any]]:
    mode = mode or retrieval_mode()
    if mode == "semantik" and semantic_embeddings is not None:
        try:
            sims = semantic_embeddings @ query_vector_semantic(question)
        except Exception as e:
            print(f"[Wasilah] Embedding pertanyaan gagal, memakai TF-IDF. Detail: {e}")
            return retrieve(question, k, mode="tfidf")
    else:
        assert IDF is not None and corpus_embeddings is not None
        q_vec = tfidf_vector(question, VOCAB, IDF)
        if np.linalg.norm(q_vec) == 0:
            return []
        sims = corpus_embeddings @ q_vec
    idx_sorted = np.argsort(sims)[::-1][:k]
    return [{"score": float(sims[i]), "item": corpus[int(i)]} for i in idx_sorted]


# ---------- Gemini Generation ----------
PROMPT_TEMPLATE = """Anda adalah asisten Wasilah Fatwa. Tugas Anda HANYA merangkum rujukan fatwa MUI pada KONTEKS di bawah. Anda bukan mufti.

ATURAN KETAT:
1. Jawab HANYA berdasarkan konteks. Jangan menambah hukum, dalil, atau fatwa lain.
2. Setiap pernyataan hukum WAJIB disertai kutipan langsung yang disalin PERSIS dari konteks, ditulis dalam tanda kutip lalu nomor sumbernya, contoh: "teks yang disalin persis" [1].
3. Gunakan hanya nomor sumber yang ada: {valid_refs}.
4. Abaikan konteks yang tidak berhubungan dengan pertanyaan.
5. Jika konteks tidak menjawab pertanyaan, jawab persis: "{not_found}"
6. Bahasa Indonesia yang jelas, maksimal 2 paragraf singkat. Jangan menyimpulkan hukum baru.

KONTEKS:
{context}

PERTANYAAN PENGGUNA:
{question}

JAWABAN:"""


def build_prompt(question: str, contexts: List[Dict[str, Any]]) -> str:
    context_text = "\n\n".join(
        f"[{i + 1}] {c['item']['nomor']} ({c['item']['judul']}, bagian: {c['item']['bagian']})\n{c['item']['teks']}"
        for i, c in enumerate(contexts)
    )
    return PROMPT_TEMPLATE.format(
        valid_refs=", ".join(f"[{i + 1}]" for i in range(len(contexts))),
        not_found=NOT_FOUND_TEXT, context=context_text, question=question,
    )


def generate_text(prompt: str) -> str:
    response = get_client().models.generate_content(
        model=GEMINI_MODEL,
        contents=prompt,
        config={"temperature": GEMINI_TEMPERATURE, "max_output_tokens": GEMINI_MAX_OUTPUT_TOKENS},
    )
    return (response.text or "").strip()


def call_gemini(question: str, contexts: List[Dict[str, Any]], threshold: float) -> Dict[str, Any]:
    """Mengembalikan dict: answer, used_ids, mode ('gemini' / 'fallback'), cached, error."""
    if not gemini_enabled():
        return fallback_extractive(contexts, threshold, error=None)

    cache_key = hashlib.sha256(
        f"{GEMINI_MODEL}|{normalize_question(question)}|{','.join(c['item']['id'] + item_hash(c['item']) for c in contexts)}".encode()
    ).hexdigest()
    cached = answer_cache.get(cache_key)
    if cached is not None:
        return {"answer": cached["answer"], "used_ids": extract_used_ids(cached["answer"], contexts),
                "mode": "gemini", "cached": True, "error": None}

    try:
        answer = generate_text(build_prompt(question, contexts))
        if not answer:
            raise RuntimeError("Gemini mengembalikan jawaban kosong")
        with _store_lock:
            answer_cache[cache_key] = {"answer": answer, "model": GEMINI_MODEL, "timestamp": now_iso()}
            save_answer_cache()
        return {"answer": answer, "used_ids": extract_used_ids(answer, contexts),
                "mode": "gemini", "cached": False, "error": None}
    except Exception as e:
        print(f"[Gemini error] {e}")
        return fallback_extractive(contexts, threshold, error=str(e)[:200])


def extract_used_ids(answer: str, contexts: List[Dict[str, Any]]) -> List[str]:
    used = []
    for m in re.finditer(r"\[(\d+)\]", answer):
        idx = int(m.group(1)) - 1
        if 0 <= idx < len(contexts):
            cid = contexts[idx]["item"]["id"]
            if cid not in used:
                used.append(cid)
    return used


def fallback_extractive(contexts: List[Dict[str, Any]], threshold: float, error: Optional[str]) -> Dict[str, Any]:
    """Mode tanpa AI: hanya kutipan yang skornya lolos ambang, disalin verbatim."""
    relevant = [(i, c) for i, c in enumerate(contexts) if c["score"] >= threshold]
    if not relevant:
        return {"answer": NOT_FOUND_TEXT, "used_ids": [], "mode": "fallback", "cached": False, "error": error}
    lines = ["Mode tanpa AI — berikut kutipan langsung rujukan yang paling relevan:"]
    used_ids = []
    for i, c in relevant:
        item = c["item"]
        lines.append(f"\n[{i + 1}] {item['nomor']} ({item['judul']}):")
        teks = re.sub(r"[“”\"]", "'", item["teks"])  # kutip ganda di dalam teks tidak boleh memotong kutipan
        lines.append(f"\"{teks}\" [{i + 1}]")
        used_ids.append(item["id"])
    return {"answer": "\n".join(lines), "used_ids": used_ids, "mode": "fallback", "cached": False, "error": error}


# ---------- Verifikasi kutipan (F5) ----------
def normalize_for_match(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[‘’`´]", "'", text)
    # Tanda kutip ganda di DALAM teks fatwa disamakan dengan kutip tunggal, karena kutip ganda
    # dipakai sebagai pembatas kutipan di jawaban (lihat fallback_extractive).
    text = re.sub(r"[“”\"]", "'", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .,;:")


# Nomor [n] hanya dianggap milik kutipan kalau berada di BARIS YANG SAMA ([ \t]*, bukan \s*).
# Kalau tidak, label "[2] ..." di baris berikutnya keliru dibaca sebagai sitasi kutipan sebelumnya.
QUOTE_RE = re.compile(r"[\"“]([^\"“”]{15,}?)[\"”][ \t]*(?:\[(\d+)\])?")


def verify_citations(answer: str, contexts: List[Dict[str, Any]], mode: str = "gemini") -> Dict[str, Any]:
    """Dicek oleh kode, bukan oleh AI:
    - setiap kutipan "..." harus persis ada di teks sumber yang dirujuk [n] (atau di salah satu sumber jika tanpa [n]);
    - setiap nomor [n] harus ada di daftar sumber;
    - jawaban AI wajib punya minimal satu kutipan langsung dan satu sitasi.
    """
    texts = [normalize_for_match(c["item"]["teks"]) for c in contexts]
    details = []
    problems = []

    for m in QUOTE_RE.finditer(answer):
        quote, ref = m.group(1), m.group(2)
        q_norm = normalize_for_match(quote)
        if ref is not None:
            idx = int(ref) - 1
            matched = 0 <= idx < len(texts) and q_norm in texts[idx]
            target = f"[{ref}]"
        else:
            matched = any(q_norm in t for t in texts)
            target = "sumber mana pun"
        details.append({
            "quote": quote[:120] + ("..." if len(quote) > 120 else ""),
            "target": target,
            "matched": matched,
        })
        if not matched:
            problems.append(f"Kutipan tidak ditemukan persis di {target}")

    cited = [int(m.group(1)) for m in re.finditer(r"\[(\d+)\]", answer)]
    bad_refs = sorted({n for n in cited if n < 1 or n > len(contexts)})
    if bad_refs:
        problems.append(f"Nomor sumber tidak valid: {bad_refs}")

    is_not_found = normalize_for_match(answer) == normalize_for_match(NOT_FOUND_TEXT)
    if mode == "gemini" and not is_not_found:
        if not details:
            problems.append("Jawaban AI tidak memuat kutipan langsung yang bisa diperiksa")
        if not cited:
            problems.append("Jawaban AI tidak memuat sitasi [n]")

    return {
        "passed": not problems,
        "quotes_checked": len(details),
        "details": details,
        "problems": problems,
    }


# ---------- Rate limit sederhana (per IP) ----------
_rate_hits: Dict[str, deque] = defaultdict(deque)
_rate_lock = threading.Lock()


def client_ip(request: Request) -> str:
    if TRUST_PROXY:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            # Format: "ip_pengguna, proxy1, proxy2" -> ambil yang paling kiri
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def check_rate_limit(request: Request):
    if RATE_LIMIT_PER_MIN <= 0:
        return
    ip = client_ip(request)
    now = time.time()
    with _rate_lock:
        hits = _rate_hits[ip]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= RATE_LIMIT_PER_MIN:
            raise HTTPException(429, "Terlalu banyak pertanyaan. Coba lagi dalam 1 menit.")
        hits.append(now)
        # Bersihkan IP yang sudah tidak aktif supaya memori tidak terus bertambah
        if len(_rate_hits) > 10000:
            for key in [k for k, v in _rate_hits.items() if not v or now - v[-1] > 60]:
                del _rate_hits[key]


# ---------- App Setup ----------
@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("SIMILARITY_THRESHOLD"):
        print("[Wasilah] Catatan: SIMILARITY_THRESHOLD sudah tidak dipakai. "
              "Gunakan TFIDF_THRESHOLD dan SEMANTIC_THRESHOLD (lihat .env.example).")
    if not reviewer_enabled():
        print(f"[Wasilah] Halaman /review NONAKTIF: isi REVIEWER_PASS di .env (minimal {MIN_REVIEWER_PASS_LEN} karakter, "
              f"bukan '{DEFAULT_REVIEWER_PASS}').")
    if "fatwa_corpus.json" in CORPUS_FILES:
        print("[Wasilah] PERINGATAN: fatwa_corpus.json dimuat, padahal 12 entrinya tidak cocok dengan dokumen resmi MUI. "
              "Lihat docs/LAPORAN_TUGAS_4-7_KORPUS.md.")
    load_corpus()
    print(f"[Wasilah] {len(corpus)} fatwa dimuat. Mode retrieval: {retrieval_mode()}. "
          f"Gemini: {'aktif (' + GEMINI_MODEL + ')' if gemini_enabled() else 'nonaktif (mode tanpa AI)'}.")
    yield


app = FastAPI(title="Wasilah Fatwa", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
security = HTTPBasic()


def require_reviewer(credentials: HTTPBasicCredentials = Depends(security)):
    if not reviewer_enabled():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Halaman reviewer nonaktif. Admin harus mengisi REVIEWER_PASS di .env "
                   f"(minimal {MIN_REVIEWER_PASS_LEN} karakter).",
        )
    user_ok = secrets.compare_digest(credentials.username.encode(), REVIEWER_USER.encode())
    pass_ok = secrets.compare_digest(credentials.password.encode(), REVIEWER_PASS.encode())
    if not (user_ok and pass_ok):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kredensial reviewer salah",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/about", response_class=HTMLResponse)
async def about(request: Request):
    return templates.TemplateResponse(request, "about.html")


@app.get("/sw.js", include_in_schema=False)
async def service_worker():
    # Disajikan dari root supaya service worker bisa mengontrol seluruh halaman (scope "/")
    return FileResponse(BASE_DIR / "static" / "sw.js", media_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@app.get("/api/fatwa")
async def api_fatwa_list():
    return [{
        "id": f["id"], "nomor": f["nomor"], "tahun": f["tahun"],
        "judul": f["judul"], "tema": f["tema"], "bagian": f["bagian"],
        "sumber_url": f.get("sumber_url"),
    } for f in corpus]


class AskRequest(BaseModel):
    question: str = Field(..., max_length=500)


class FeedbackRequest(BaseModel):
    log_id: str = Field(..., max_length=40)
    helpful: bool


def source_card(c: Dict[str, Any], used_ids: List[str]) -> Dict[str, Any]:
    item = c["item"]
    return {
        "id": item["id"],
        "nomor": item["nomor"],
        "tahun": item["tahun"],
        "judul": item["judul"],
        "bagian": item["bagian"],
        "kutipan": item["teks"],
        "sumber_url": item.get("sumber_url"),
        "score": round(c["score"], 4),
        "used": item["id"] in used_ids,
    }


# Endpoint sengaja `def` (bukan `async def`): panggilan Gemini bersifat blocking,
# jadi FastAPI menjalankannya di thread terpisah dan server tidak membeku untuk pengguna lain.
@app.post("/api/ask")
def ask(payload: AskRequest, request: Request):
    question = payload.question.strip()
    if not question:
        raise HTTPException(400, "Pertanyaan tidak boleh kosong")
    check_rate_limit(request)

    t0 = time.time()
    mode = retrieval_mode()
    threshold = active_threshold()
    retrieved = retrieve(question, TOP_K)
    top_score = retrieved[0]["score"] if retrieved else 0.0

    base = {
        "question": question,
        "top_score": top_score,
        "threshold": threshold,
        "retrieval_mode": mode,
    }

    # F3: Abstain
    if not retrieved or top_score < threshold:
        result = {**base, "status": "abstain", "answer": "Rujukan tidak ditemukan.",
                  "sources": [], "verified": None, "needs_review": False,
                  "generation_mode": None, "elapsed_ms": int((time.time() - t0) * 1000)}
        result["log_id"] = log_activity(result)
        return result

    gen = call_gemini(question, retrieved, threshold)
    answer = gen["answer"]
    used_ids = gen["used_ids"]

    # Gemini sendiri menyatakan konteks tidak cukup -> perlakukan sebagai abstain
    if normalize_for_match(answer) == normalize_for_match(NOT_FOUND_TEXT):
        result = {**base, "status": "abstain", "answer": "Rujukan tidak ditemukan.",
                  "sources": [], "verified": None, "needs_review": False,
                  "generation_mode": gen["mode"], "elapsed_ms": int((time.time() - t0) * 1000)}
        result["log_id"] = log_activity(result)
        return result

    verification = verify_citations(answer, retrieved, mode=gen["mode"])
    needs_review = (not verification["passed"]) or (top_score < threshold + REVIEW_MARGIN)

    result = {
        **base,
        "status": "review" if needs_review else "ok",
        "answer": answer,
        "sources": [source_card(c, used_ids) for c in retrieved],
        "verified": verification,
        "needs_review": needs_review,
        "generation_mode": gen["mode"],
        "model": GEMINI_MODEL if gen["mode"] == "gemini" else None,
        "cached": gen["cached"],
        "gemini_error": bool(gen["error"]),
        "elapsed_ms": int((time.time() - t0) * 1000),
    }
    result["log_id"] = log_activity(result)
    if needs_review:
        enqueue_review(result)
    return result


def log_activity(result: Dict[str, Any]) -> str:
    log_id = secrets.token_hex(6)
    entry = {
        "id": log_id,
        "timestamp": now_iso(),
        "question": result["question"],
        "status": result["status"],
        "top_score": result.get("top_score"),
        "retrieval_mode": result.get("retrieval_mode"),
        "generation_mode": result.get("generation_mode"),
        "answer": result["answer"][:500],
        "sources": [s["id"] for s in result.get("sources", [])],
    }
    with _store_lock:
        activity_logs.append(entry)
        while len(activity_logs) > 500:
            activity_logs.pop(0)
        save_logs()
    return log_id


def enqueue_review(result: Dict[str, Any]):
    item = {
        "id": secrets.token_hex(6),
        "timestamp": now_iso(),
        "question": result["question"],
        "answer": result["answer"],
        "sources": result["sources"],
        "verified": result["verified"],
        "generation_mode": result.get("generation_mode"),
        "status": "pending",
        "notes": "",
    }
    with _store_lock:
        review_queue.append(item)
        # Batasi antrean: buang item yang sudah ditinjau paling lama dulu
        while len(review_queue) > MAX_REVIEW_QUEUE:
            done = next((i for i, it in enumerate(review_queue) if it["status"] != "pending"), 0)
            review_queue.pop(done)
        save_logs()


# ---------- Umpan balik (F9) ----------
@app.post("/api/feedback")
def feedback(payload: FeedbackRequest, request: Request):
    check_rate_limit(request)
    with _store_lock:
        for entry in reversed(activity_logs):
            if entry.get("id") == payload.log_id:
                entry["feedback"] = "membantu" if payload.helpful else "tidak_membantu"
                entry["feedback_at"] = now_iso()
                save_logs()
                return {"ok": True}
    raise HTTPException(404, "Log tidak ditemukan")


# ---------- Reviewer endpoints ----------
@app.get("/review", response_class=HTMLResponse)
async def review_page(request: Request, user: str = Depends(require_reviewer)):
    return templates.TemplateResponse(request, "review.html", {"user": user})


@app.get("/api/review/queue")
def get_queue(user: str = Depends(require_reviewer)):
    with _store_lock:
        return list(review_queue)


class ReviewActionRequest(BaseModel):
    action: Literal["approve", "reject", "note"]
    notes: str = Field("", max_length=2000)


REVIEW_STATUS = {"approve": "approved", "reject": "rejected", "note": "noted"}


@app.post("/api/review/{item_id}")
def review_action(item_id: str, payload: ReviewActionRequest, user: str = Depends(require_reviewer)):
    with _store_lock:
        for item in review_queue:
            if item["id"] == item_id:
                item["status"] = REVIEW_STATUS[payload.action]
                item["notes"] = payload.notes
                item["reviewed_by"] = user
                item["reviewed_at"] = now_iso()
                save_logs()
                return {"ok": True, "item": item}
    raise HTTPException(404, "Item tidak ditemukan")


@app.get("/api/logs")
def get_logs(user: str = Depends(require_reviewer)):
    with _store_lock:
        return activity_logs[-100:]


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "corpus_size": len(corpus),
        "gemini_enabled": gemini_enabled(),
        "generation_model": GEMINI_MODEL if gemini_enabled() else None,
        "retrieval_mode": retrieval_mode(),
        "embedding_model": EMBEDDING_MODEL if semantic_embeddings is not None else None,
        "threshold": active_threshold(),
        "review_queue": len(review_queue),
        "reviewer_enabled": reviewer_enabled(),
        "corpus_files": CORPUS_FILES,
        "stemming": STEMMING,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)
