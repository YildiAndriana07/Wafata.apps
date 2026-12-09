import os
import json
import math
import re
import hashlib
import time
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

from fastapi import FastAPI, HTTPException, Request, Depends, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from dotenv import load_dotenv
import numpy as np

load_dotenv()

# ---------- Konfigurasi ----------
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
REVIEWER_USER = os.getenv("REVIEWER_USER", "reviewer")
REVIEWER_PASS = os.getenv("REVIEWER_PASS", "wasilah2024")
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.55"))
TOP_K = int(os.getenv("TOP_K", "4"))

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
CORPUS_PATH = DATA_DIR / "fatwa_corpus.json"
LOGS_PATH = DATA_DIR / "logs.json"

# Pastikan folder data ada saat aplikasi mulai
DATA_DIR.mkdir(exist_ok=True)

# ---------- In-memory storage ----------
corpus: List[Dict[str, Any]] = []
corpus_embeddings: Optional[np.ndarray] = None
review_queue: List[Dict[str, Any]] = []
activity_logs: List[Dict[str, Any]] = []

VOCAB: Dict[str, int] = {}
IDF: Optional[np.ndarray] = None

# ---------- Embedding (TF-IDF sederhana) ----------
def tokenize(text: str) -> List[str]:
    text = text.lower()
    tokens = re.findall(r"[a-z0-9]+", text)
    stopwords = {
        "yang", "dan", "di", "ke", "dari", "untuk", "pada", "adalah", "itu",
        "ini", "dengan", "atau", "juga", "akan", "dalam", "oleh", "karena",
        "tidak", "bisa", "bagi", "para", "oleh", "sebagai", "agar", "sudah",
        "ada", "saat", "setelah", "sebuah", "suatu", "hal", "secara", "namun",
        "a", "an", "the", "of", "to", "in", "is", "are", "was", "were",
        "dan", "atau", "agar", "tetapi", "serta"
    }
    return [t for t in tokens if t not in stopwords and len(t) > 1]

def build_vocabulary(texts: List[str]) -> Dict[str, int]:
    vocab = {}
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
        tf = c / total
        vec[idx] = tf * idf[idx]
    norm = np.linalg.norm(vec)
    if norm > 0:
        vec = vec / norm
    return vec

def compute_idf(docs_tokens: List[List[str]], vocab: Dict[str, int]) -> np.ndarray:
    n = len(docs_tokens)
    idf = np.ones(len(vocab))
    for tok, idx in vocab.items():
        df = sum(1 for toks in docs_tokens if tok in toks)
        idf[idx] = math.log((1 + n) / (1 + df)) + 1
    return idf

def build_embeddings():
    global VOCAB, IDF, corpus_embeddings
    texts = []
    for item in corpus:
        combined = f"{item.get('judul','')} {item.get('bagian','')} {item.get('teks','')}"
        texts.append(combined)

    VOCAB = build_vocabulary(texts)
    docs_tokens = [tokenize(t) for t in texts]
    IDF = compute_idf(docs_tokens, VOCAB)
    corpus_embeddings = np.stack([tfidf_vector(t, VOCAB, IDF) for t in texts])

def load_corpus():
    global corpus
    if not CORPUS_PATH.exists():
        raise RuntimeError(f"Corpus tidak ditemukan: {CORPUS_PATH}")
    with open(CORPUS_PATH, "r", encoding="utf-8") as f:
        corpus = json.load(f)
    build_embeddings()
    load_logs()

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
    # Pastikan folder data ada
    DATA_DIR.mkdir(exist_ok=True)
    with open(LOGS_PATH, "w", encoding="utf-8") as f:
        json.dump({
            "logs": activity_logs,
            "review_queue": review_queue,
        }, f, ensure_ascii=False, indent=2)

# ---------- Retrieval ----------
def retrieve(question: str, k: int = TOP_K) -> List[Dict[str, Any]]:
    assert IDF is not None and corpus_embeddings is not None
    q_vec = tfidf_vector(question, VOCAB, IDF)
    if np.linalg.norm(q_vec) == 0:
        return []
    sims = corpus_embeddings @ q_vec
    idx_sorted = np.argsort(sims)[::-1][:k]
    results = []
    for idx in idx_sorted:
        results.append({
            "score": float(sims[idx]),
            "item": corpus[int(idx)]
        })
    return results

# ---------- Gemini Generation (Terbaru) ----------
def call_gemini(question: str, contexts: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Mengembalikan dict dengan keys: answer, used_ids, raw"""
    if not GEMINI_API_KEY or GEMINI_API_KEY == "your_api_key_here":
        return fallback_extractive(contexts)

    try:
        from google import genai
        client = genai.Client(api_key=GEMINI_API_KEY)

        context_text = "\n\n".join([
            f"[{i+1}] {c['item']['nomor']} ({c['item']['judul']})\n{c['item']['teks']}"
            for i, c in enumerate(contexts)
        ])

        prompt = f"""Anda adalah asisten Wasilah Fatwa. Tugas Anda HANYA merangkum dan menyusun jawaban berdasarkan konteks fatwa MUI di bawah ini.

ATURAN KETAT:
1. Jawab HANYA berdasarkan konteks yang diberikan.
2. Jangan menambahkan hukum, dalil, atau fatwa yang tidak ada di konteks.
3. Sertakan sitasi dalam format [1], [2], dst. sesuai nomor konteks.
4. Jika konteks tidak cukup menjawab, katakan: "Rujukan tidak ditemukan dalam korpus."
5. Gunakan bahasa Indonesia yang jelas dan ringkas.
6. Jangan menyimpulkan hukum baru, cukup rangkum yang ada di konteks.

KONTEKS:
{context_text}

PERTANYAAN PENGGUNA:
{question}

JAWABAN (dengan sitasi [n]):"""

        response = client.models.generate_content(
            model="gemini-2.0-flash",
            contents=prompt,
            config={
                'temperature': 0.1,
                'max_output_tokens': 800,
            }
        )
        answer = response.text or ""
        used_ids = extract_used_ids(answer, contexts)
        return {"answer": answer, "used_ids": used_ids, "raw": answer}
    except Exception as e:
        import traceback
        traceback.print_exc()
        print(f"[Gemini error] {e}")
        return fallback_extractive(contexts)

def extract_used_ids(answer: str, contexts: List[Dict[str, Any]]) -> List[str]:
    used = []
    for m in re.finditer(r"\[(\d+)\]", answer):
        idx = int(m.group(1)) - 1
        if 0 <= idx < len(contexts):
            cid = contexts[idx]["item"]["id"]
            if cid not in used:
                used.append(cid)
    return used

def fallback_extractive(contexts: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not contexts:
        return {"answer": "Rujukan tidak ditemukan dalam korpus.", "used_ids": [], "raw": ""}
    lines = ["Berdasarkan rujukan fatwa MUI berikut:"]
    used_ids = []
    for i, c in enumerate(contexts):
        item = c["item"]
        lines.append(f"\n[{i+1}] {item['nomor']} ({item['judul']}):")
        lines.append(f"\"{item['teks']}\"")
        used_ids.append(item["id"])
    return {"answer": "\n".join(lines), "used_ids": used_ids, "raw": ""}

# ---------- Verifikasi kutipan (F5) ----------
def verify_citations(answer: str, contexts: List[Dict[str, Any]]) -> Dict[str, Any]:
    quotes = re.findall(r"[\"“”]([^\"“”]{15,})[\"“”]", answer)
    all_texts = [c["item"]["teks"] for c in contexts]

    results = []
    all_passed = True
    for q in quotes:
        q_norm = re.sub(r"\s+", " ", q.strip().lower())
        matched = False
        for t in all_texts:
            t_norm = re.sub(r"\s+", " ", t.lower())
            if q_norm in t_norm or t_norm in q_norm:
                matched = True
                break
        if not matched:
            all_passed = False
        results.append({"quote": q[:120] + ("..." if len(q) > 120 else ""), "matched": matched})

    cited_indices = [int(m.group(1)) for m in re.finditer(r"\[(\d+)\]", answer)]
    for idx in cited_indices:
        if idx < 1 or idx > len(contexts):
            all_passed = False

    return {
        "passed": all_passed,
        "quotes_checked": len(quotes),
        "details": results
    }

# ---------- App Setup ----------
app = FastAPI(title="Wasilah Fatwa")
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
security = HTTPBasic()

@app.on_event("startup")
def startup():
    load_corpus()

def require_reviewer(credentials: HTTPBasicCredentials = Depends(security)):
    if credentials.username != REVIEWER_USER or credentials.password != REVIEWER_PASS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Kredensial reviewer salah",
            headers={"WWW-Authenticate": "Basic"},
        )
    return credentials.username

@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/about", response_class=HTMLResponse)
async def about(request: Request):
    return templates.TemplateResponse("about.html", {"request": request})

@app.get("/api/fatwa")
async def api_fatwa_list():
    return [{
        "id": f["id"], "nomor": f["nomor"], "tahun": f["tahun"],
        "judul": f["judul"], "tema": f["tema"], "bagian": f["bagian"]
    } for f in corpus]

@app.post("/api/ask")
async def ask(payload: Dict[str, Any]):
    question = (payload.get("question") or "").strip()
    if not question:
        raise HTTPException(400, "Pertanyaan tidak boleh kosong")

    t0 = time.time()
    retrieved = retrieve(question, TOP_K)
    top_score = retrieved[0]["score"] if retrieved else 0.0

    # F3: Abstain
    if top_score < SIMILARITY_THRESHOLD or not retrieved:
        result = {
            "status": "abstain",
            "answer": "Rujukan tidak ditemukan.",
            "question": question,
            "top_score": top_score,
            "threshold": SIMILARITY_THRESHOLD,
            "sources": [],
            "verified": None,
            "needs_review": False,
            "elapsed_ms": int((time.time() - t0) * 1000),
        }
        log_activity(result)
        return result

    gen = call_gemini(question, retrieved)
    answer = gen["answer"]
    used_ids = gen["used_ids"]

    verification = verify_citations(answer, retrieved)
    confidence = top_score
    needs_review = (not verification["passed"]) or (confidence < (SIMILARITY_THRESHOLD + 0.15))

    sources = [{
        "id": c["item"]["id"],
        "nomor": c["item"]["nomor"],
        "tahun": c["item"]["tahun"],
        "judul": c["item"]["judul"],
        "bagian": c["item"]["bagian"],
        "kutipan": c["item"]["teks"],
        "score": round(c["score"], 4),
        "used": c["item"]["id"] in used_ids,
    } for c in retrieved]

    result = {
        "status": "ok" if not needs_review else "review",
        "answer": answer,
        "question": question,
        "top_score": top_score,
        "threshold": SIMILARITY_THRESHOLD,
        "sources": sources,
        "verified": verification,
        "needs_review": needs_review,
        "elapsed_ms": int((time.time() - t0) * 1000),
    }

    log_activity(result)
    if needs_review:
        enqueue_review(result)

    return result

def log_activity(result: Dict[str, Any]):
    activity_logs.append({
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "question": result["question"],
        "status": result["status"],
        "top_score": result.get("top_score"),
        "answer": result["answer"][:500],
        "sources": [s["id"] for s in result.get("sources", [])],
    })
    if len(activity_logs) > 500:
        activity_logs.pop(0)
    save_logs()

def enqueue_review(result: Dict[str, Any]):
    item = {
        "id": hashlib.md5((result["question"] + str(time.time())).encode()).hexdigest()[:12],
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "question": result["question"],
        "answer": result["answer"],
        "sources": result["sources"],
        "verified": result["verified"],
        "status": "pending",
        "notes": "",
    }
    review_queue.append(item)
    save_logs()

# ---------- Reviewer endpoints ----------
@app.get("/review", response_class=HTMLResponse)
async def review_page(request: Request, user: str = Depends(require_reviewer)):
    return templates.TemplateResponse("review.html", {"request": request, "user": user})

@app.get("/api/review/queue")
async def get_queue(user: str = Depends(require_reviewer)):
    return review_queue

@app.post("/api/review/{item_id}")
async def review_action(
    item_id: str,
    payload: Dict[str, Any],
    user: str = Depends(require_reviewer),
):
    action = payload.get("action")
    notes = payload.get("notes", "")
    for item in review_queue:
        if item["id"] == item_id:
            if action == "approve":
                item["status"] = "approved"
            elif action == "reject":
                item["status"] = "rejected"
            elif action == "note":
                item["status"] = "noted"
            item["notes"] = notes
            item["reviewed_by"] = user
            item["reviewed_at"] = datetime.utcnow().isoformat() + "Z"
            save_logs()
            return {"ok": True, "item": item}
    raise HTTPException(404, "Item tidak ditemukan")

@app.get("/api/logs")
async def get_logs(user: str = Depends(require_reviewer)):
    return activity_logs[-100:]

@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "corpus_size": len(corpus),
        "gemini_enabled": bool(GEMINI_API_KEY and GEMINI_API_KEY != "your_api_key_here"),
        "review_queue": len(review_queue),
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=False)