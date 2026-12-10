"""Evaluasi Wasilah Fatwa (PRD bagian 11) memakai data/golden_set.json.

    python eval.py                 # evaluasi retrieval + abstain (gratis, tanpa panggilan Gemini generasi)
    python eval.py --generate      # + uji jawaban Gemini & baseline tanpa RAG (memakai kuota API)
    python eval.py --generate --limit 10   # batasi jumlah soal yang dikirim ke Gemini (hemat kuota)
    python eval.py --apply         # tulis ambang terbaik (TF-IDF & semantik) langsung ke .env
    python eval.py --min-hitk 0.95 --min-abstain 0.9   # gerbang kualitas untuk CI (exit 1 kalau di bawah)

Hasil ditulis ke eval_report.md (file lokal, tidak di-commit).
Catatan: mode semantik butuh GEMINI_API_KEY (embedding). Tanpa key, hanya mode TF-IDF yang dievaluasi.
"""
import argparse
import json
import re
import time
from datetime import datetime

import numpy as np

import app

GOLDEN_PATH = app.DATA_DIR / "golden_set.json"
REPORT_PATH = app.BASE_DIR / "eval_report.md"


def load_golden():
    with open(GOLDEN_PATH, "r", encoding="utf-8") as f:
        return json.load(f)["items"]


def evaluate_retrieval(items, mode, k):
    rows = []
    for it in items:
        res = app.retrieve(it["q"], k, mode=mode)
        ids = [r["item"]["id"] for r in res]
        top = res[0]["score"] if res else 0.0
        expected = set(it["expected"])
        rank = next((i + 1 for i, cid in enumerate(ids) if cid in expected), None)
        rows.append({"q": it["q"], "expected": it["expected"], "top_id": ids[0] if ids else None,
                     "top_score": top, "rank": rank, "in_scope": bool(expected)})
    return rows


def summarize(rows, threshold, k):
    in_scope = [r for r in rows if r["in_scope"]]
    out_scope = [r for r in rows if not r["in_scope"]]
    hit1 = sum(1 for r in in_scope if r["rank"] == 1)
    hitk = sum(1 for r in in_scope if r["rank"] is not None)
    mrr = sum(1 / r["rank"] for r in in_scope if r["rank"]) / max(len(in_scope), 1)
    # "dijawab benar" = lolos ambang DAN fatwa benar di peringkat 1
    answered_ok = sum(1 for r in in_scope if r["top_score"] >= threshold and r["rank"] == 1)
    wrongly_abstained = sum(1 for r in in_scope if r["top_score"] < threshold)
    abstain_ok = sum(1 for r in out_scope if r["top_score"] < threshold)
    total_ok = answered_ok + abstain_ok
    return {
        "n_in": len(in_scope), "n_out": len(out_scope),
        "hit1": hit1, "hitk": hitk, "mrr": mrr,
        "answered_ok": answered_ok, "wrongly_abstained": wrongly_abstained,
        "abstain_ok": abstain_ok, "accuracy": total_ok / max(len(rows), 1),
        "threshold": threshold, "k": k,
    }


def best_threshold(rows, k):
    """Ambang dengan akurasi tertinggi, DENGAN syarat semua pertanyaan di luar korpus ditolak.
    (Prinsip Hifz al-Din: lebih baik menolak daripada menjawab tanpa rujukan.)"""
    candidates = sorted({round(t, 2) for t in np.arange(0.05, 0.95, 0.01)})
    sums = [(summarize(rows, t, k), t) for t in candidates]
    safe = [(s["accuracy"], -t, t) for s, t in sums if s["abstain_ok"] == s["n_out"]]
    pool = safe or [(s["accuracy"], -t, t) for s, t in sums]
    acc, _, t = max(pool)
    return t, acc


def fmt_pct(a, b):
    return f"{a}/{b} ({(a / b * 100 if b else 0):.0f}%)"


def retrieval_section(name, rows, threshold, k):
    s = summarize(rows, threshold, k)
    t_best, acc_best = best_threshold(rows, k)
    lines = [
        f"### Mode {name}",
        "",
        "| Metrik | Nilai |",
        "|---|---|",
        f"| hit@1 (fatwa benar di peringkat 1) | {fmt_pct(s['hit1'], s['n_in'])} |",
        f"| hit@{k} | {fmt_pct(s['hitk'], s['n_in'])} |",
        f"| MRR | {s['mrr']:.3f} |",
        f"| Ambang saat ini | {threshold:.2f} |",
        f"| Pertanyaan valid yang dijawab benar | {fmt_pct(s['answered_ok'], s['n_in'])} |",
        f"| Pertanyaan valid yang salah ditolak (abstain) | {fmt_pct(s['wrongly_abstained'], s['n_in'])} |",
        f"| Akurasi abstain (di luar korpus ditolak) | {fmt_pct(s['abstain_ok'], s['n_out'])} |",
        f"| Akurasi keseluruhan | {s['accuracy'] * 100:.0f}% |",
        f"| **Ambang terbaik (semua pertanyaan luar korpus tetap ditolak)** | **{t_best:.2f}** (akurasi {acc_best * 100:.0f}%) |",
        "",
        "<details><summary>Detail per pertanyaan</summary>",
        "",
        "| Pertanyaan | Harapan | Top-1 | Skor | Hasil |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        if r["in_scope"]:
            if r["top_score"] < threshold:
                verdict = "❌ abstain"
            elif r["rank"] == 1:
                verdict = "✅"
            else:
                verdict = f"⚠️ benar di peringkat {r['rank']}" if r["rank"] else "❌ salah fatwa"
        else:
            verdict = "✅ abstain" if r["top_score"] < threshold else "❌ seharusnya abstain"
        lines.append(f"| {r['q']} | {', '.join(r['expected']) or '(di luar korpus)'} | "
                     f"{r['top_id']} | {r['top_score']:.3f} | {verdict} |")
    lines += ["", "</details>", ""]
    return lines, s, t_best


FATWA_NUM_RE = re.compile(r"(?:fatwa|keputusan)[^.\n]{0,40}?(?:no\.?|nomor)\s*([0-9]+(?:/[A-Za-z\-]+)*(?:/[IVX]+)?(?:/[0-9]{4})?)(?:[^.\n]{0,15}?tahun\s*([0-9]{4}))?",
                          re.IGNORECASE)


def corpus_fatwa_numbers():
    nums = set()
    for item in app.corpus:
        for m in re.finditer(r"(?:no\.?|nomor)\s*([0-9]+)", item["nomor"], re.IGNORECASE):
            year = re.search(r"(19|20)\d{2}", item["nomor"])
            nums.add((int(m.group(1)), year.group(0) if year else None))
    return nums


def generation_section(items, limit):
    in_scope = [it for it in items if it["expected"]][:limit]
    known = corpus_fatwa_numbers()
    rag_pass = rag_cite = rag_abstain = 0
    base_mentions = base_unknown = 0
    detail = []
    for it in in_scope:
        q = it["q"]
        retrieved = app.retrieve(q, app.TOP_K)
        threshold = app.active_threshold()
        if not retrieved or retrieved[0]["score"] < threshold:
            rag_abstain += 1
            detail.append((q, "abstain", "-"))
        else:
            gen = app.call_gemini(q, retrieved, threshold)
            ver = app.verify_citations(gen["answer"], retrieved, mode=gen["mode"])
            rag_pass += ver["passed"]
            rag_cite += bool(re.search(r"\[\d+\]", gen["answer"]))
            detail.append((q, f"{gen['mode']}, verifikasi {'lolos' if ver['passed'] else 'gagal'}",
                           "; ".join(ver["problems"]) or "-"))
        # Baseline: Gemini tanpa RAG
        try:
            base = app.generate_text(
                f"Jawab singkat dalam bahasa Indonesia dan sebutkan nomor serta tahun fatwa MUI yang menjadi dasar jawaban.\n\nPertanyaan: {q}")
        except Exception as e:
            base = f"(gagal: {e})"
        for m in FATWA_NUM_RE.finditer(base):
            base_mentions += 1
            num = int(re.match(r"\d+", m.group(1)).group(0))
            year = m.group(2) or (re.search(r"(19|20)\d{2}", m.group(1)) or [None])[0]
            if not any(n == num and (year is None or y == year) for n, y in known):
                base_unknown += 1
        time.sleep(1)  # jaga-jaga batas request per menit free tier

    n = len(in_scope)
    lines = [
        "## Uji jawaban Gemini (RAG) vs baseline tanpa RAG",
        "",
        f"Model: `{app.GEMINI_MODEL}` · {n} pertanyaan dalam korpus.",
        "",
        "| Metrik | Nilai |",
        "|---|---|",
        f"| RAG: jawaban lolos verifikasi kutipan oleh kode | {fmt_pct(rag_pass, n - rag_abstain)} |",
        f"| RAG: jawaban memuat sitasi [n] | {fmt_pct(rag_cite, n - rag_abstain)} |",
        f"| RAG: abstain | {fmt_pct(rag_abstain, n)} |",
        f"| Baseline: nomor fatwa yang disebut | {base_mentions} |",
        f"| Baseline: nomor fatwa yang **tidak ada** di korpus terkurasi | {base_unknown} |",
        "",
        "> Metrik baseline bersifat heuristik: nomor yang tidak ada di korpus belum tentu salah, "
        "tapi tidak bisa diverifikasi oleh sistem. Tetap periksa manual untuk laporan.",
        "",
        "<details><summary>Detail RAG</summary>",
        "",
        "| Pertanyaan | Hasil | Masalah |",
        "|---|---|---|",
    ] + [f"| {q} | {h} | {p} |" for q, h, p in detail] + ["", "</details>", ""]
    return lines


def main():
    parser = argparse.ArgumentParser(description="Evaluasi Wasilah Fatwa dengan golden set")
    parser.add_argument("--generate", action="store_true", help="Uji jawaban Gemini + baseline (memakai kuota)")
    parser.add_argument("--limit", type=int, default=10, help="Jumlah soal untuk --generate (default 10)")
    parser.add_argument("--min-hitk", type=float, default=None,
                        help="Gagal (exit 1) kalau hit@k TF-IDF di bawah angka ini, mis. 0.95. Dipakai di CI.")
    parser.add_argument("--min-abstain", type=float, default=None,
                        help="Gagal (exit 1) kalau akurasi abstain TF-IDF di bawah angka ini, mis. 0.9. Dipakai di CI.")
    parser.add_argument("--apply", action="store_true",
                        help="Tulis ambang terbaik ke file .env (TFIDF_THRESHOLD, dan SEMANTIC_THRESHOLD kalau ada API key)")
    args = parser.parse_args()

    app.load_corpus()
    items = load_golden()
    k = app.TOP_K

    out = [
        "# Laporan Evaluasi Wasilah Fatwa",
        "",
        f"Dibuat: {datetime.now().strftime('%Y-%m-%d %H:%M')} · Korpus: {len(app.corpus)} potongan · "
        f"Golden set: {len(items)} pertanyaan ({sum(1 for i in items if i['expected'])} dalam korpus, "
        f"{sum(1 for i in items if not i['expected'])} di luar korpus)",
        "",
        "## Retrieval dan abstain",
        "",
    ]
    tfidf_lines, tfidf_sum, tfidf_best = retrieval_section("TF-IDF (tanpa API key)", evaluate_retrieval(items, "tfidf", k),
                                                           app.TFIDF_THRESHOLD, k)
    out += tfidf_lines
    print(f"TF-IDF   hit@1 {tfidf_sum['hit1']}/{tfidf_sum['n_in']} · akurasi {tfidf_sum['accuracy']*100:.0f}% "
          f"(ambang {app.TFIDF_THRESHOLD}) · ambang terbaik {tfidf_best:.2f}")

    if app.semantic_embeddings is not None:
        sem_lines, sem_sum, sem_best = retrieval_section(f"Semantik ({app.EMBEDDING_MODEL})",
                                                         evaluate_retrieval(items, "semantik", k),
                                                         app.SEMANTIC_THRESHOLD, k)
        out += sem_lines
        print(f"Semantik hit@1 {sem_sum['hit1']}/{sem_sum['n_in']} · akurasi {sem_sum['accuracy']*100:.0f}% "
              f"(ambang {app.SEMANTIC_THRESHOLD}) · ambang terbaik {sem_best:.2f}")
        out += [f"> Saran: set `SEMANTIC_THRESHOLD={sem_best:.2f}` di `.env` lalu jalankan ulang evaluasi.", ""]
    else:
        out += ["> Mode semantik belum dievaluasi karena GEMINI_API_KEY belum diisi.", ""]

    if args.generate:
        if not app.gemini_enabled():
            print("--generate butuh GEMINI_API_KEY.")
        else:
            out += generation_section(items, args.limit)
            print("Uji generasi selesai.")

    REPORT_PATH.write_text("\n".join(out), encoding="utf-8")
    print(f"Laporan ditulis ke {REPORT_PATH.name}")

    if args.apply:
        updates = {"TFIDF_THRESHOLD": f"{tfidf_best:.2f}"}
        if app.semantic_embeddings is not None:
            updates["SEMANTIC_THRESHOLD"] = f"{sem_best:.2f}"
        write_env(updates)
        print("Ditulis ke .env: " + ", ".join(f"{k}={v}" for k, v in updates.items())
              + ". Jalankan ulang server dan `python eval.py` untuk memastikan.")

    failed = []
    hitk_rate = tfidf_sum["hitk"] / max(tfidf_sum["n_in"], 1)
    abstain_rate = tfidf_sum["abstain_ok"] / max(tfidf_sum["n_out"], 1)
    if args.min_hitk is not None and hitk_rate < args.min_hitk:
        failed.append(f"hit@{k} {hitk_rate:.2f} < {args.min_hitk}")
    if args.min_abstain is not None and abstain_rate < args.min_abstain:
        failed.append(f"akurasi abstain {abstain_rate:.2f} < {args.min_abstain}")
    if failed:
        print("GAGAL: " + "; ".join(failed))
        return 1
    return 0


def write_env(updates):
    """Ganti/tambah baris KEY=VALUE di .env tanpa menyentuh baris lain (API key dsb.)."""
    env_path = app.BASE_DIR / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    done = set()
    for i, line in enumerate(lines):
        key = line.split("=", 1)[0].strip()
        if key in updates and not line.lstrip().startswith("#"):
            lines[i] = f"{key}={updates[key]}"
            done.add(key)
    lines += [f"{k}={v}" for k, v in updates.items() if k not in done]
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
