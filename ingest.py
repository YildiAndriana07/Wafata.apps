"""Skrip pengelolaan korpus (F7): memecah, membuat embedding, dan menyimpan fatwa beserta metadata.

File korpus asli (data/fatwa_corpus.json) TIDAK pernah diubah oleh skrip ini.
Fatwa baru selalu ditambahkan ke data/fatwa_tambahan.json.

Contoh:
    # 1) Cek isi korpus (id duplikat, field kosong, dsb.)
    python ingest.py cek

    # 2) Tambah fatwa dari file teks. Baris yang diawali "## " menjadi nama bagian,
    #    paragraf panjang otomatis dipecah menjadi potongan +-800 karakter.
    python ingest.py tambah --file fatwa_baru.txt --nomor "Fatwa DSN-MUI No. 116/DSN-MUI/IX/2017" \
        --tahun 2017 --tema muamalah --judul "Uang Elektronik Syariah" \
        --sumber-url "https://dsnmui.or.id/..."

    # 3) Buat / perbarui embedding semantik (butuh GEMINI_API_KEY di .env).
    #    Hanya fatwa baru/berubah yang di-embed, jadi hemat kuota.
    python ingest.py embed
"""
import argparse
import json
import re
import sys
from pathlib import Path

import app

TAMBAHAN_PATH = app.DATA_DIR / "fatwa_tambahan.json"
# Korpus awal kelompok: tidak terverifikasi (lihat docs/LAPORAN_TUGAS_4-7_KORPUS.md), tidak dipakai secara default
LEGACY_CORPUS = "fatwa_corpus.json"
REQUIRED = ["id", "nomor", "tahun", "tema", "judul", "bagian", "teks"]
MAX_CHUNK = 800


def load_json(path: Path):
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def split_sections(raw: str):
    """Pisahkan teks menjadi (bagian, paragraf) berdasarkan baris '## Nama Bagian'."""
    sections = []
    current = "Isi"
    buf = []
    for line in raw.splitlines():
        if line.startswith("## "):
            if buf:
                sections.append((current, "\n".join(buf)))
            current, buf = line[3:].strip(), []
        else:
            buf.append(line)
    if buf:
        sections.append((current, "\n".join(buf)))
    return [(b, t.strip()) for b, t in sections if t.strip()]


def chunk_text(text: str, max_len: int = MAX_CHUNK):
    """Pecah per paragraf; paragraf yang terlalu panjang dipecah per kalimat."""
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks = []
    for p in paragraphs:
        if len(p) <= max_len:
            chunks.append(p)
            continue
        current = ""
        for sentence in re.split(r"(?<=[.;:])\s+", p):
            if current and len(current) + len(sentence) + 1 > max_len:
                chunks.append(current)
                current = sentence
            else:
                current = f"{current} {sentence}".strip()
        if current:
            chunks.append(current)
    return chunks


def next_id(existing_ids):
    n = 1
    while f"add-{n:03d}" in existing_ids:
        n += 1
    return f"add-{n:03d}"


def cmd_cek(_args):
    ok = True
    ids = {}
    for name in app.CORPUS_FILES:
        path = app.DATA_DIR / name
        items = load_json(path)
        print(f"{name}: {len(items)} entri")
        for item in items:
            missing = [k for k in REQUIRED if not str(item.get(k, "")).strip()]
            if missing:
                ok = False
                print(f"  [!] {item.get('id', '?')}: field kosong {missing}")
            if item.get("id") in ids:
                ok = False
                print(f"  [!] id duplikat {item['id']} (juga ada di {ids[item['id']]})")
            ids[item.get("id")] = name
            if name != LEGACY_CORPUS and not item.get("sumber_url"):
                ok = False
                print(f"  [!] {item.get('id')}: belum ada sumber_url (wajib untuk fatwa yang dipakai aplikasi)")
    # Setiap id di golden set harus ada di korpus aktif, supaya evaluasi tidak diam-diam salah
    golden_path = app.DATA_DIR / "golden_set.json"
    if golden_path.exists():
        golden = json.loads(golden_path.read_text(encoding="utf-8"))["items"]
        unknown = sorted({e for it in golden for e in it["expected"] if e not in ids})
        if unknown:
            ok = False
            print(f"  [!] golden_set.json merujuk id yang tidak ada di korpus aktif: {unknown}")
    print("Total:", len(ids), "entri.", "Semua valid." if ok else "Ada masalah, lihat di atas.")
    return 0 if ok else 1


def cmd_tambah(args):
    raw = Path(args.file).read_text(encoding="utf-8")
    sections = split_sections(raw)
    if not sections:
        print("File kosong.")
        return 1

    existing_ids = set()
    for name in app.CORPUS_FILES:
        existing_ids |= {it["id"] for it in load_json(app.DATA_DIR / name)}
    tambahan = load_json(TAMBAHAN_PATH)

    added = []
    for bagian, text in sections:
        for chunk in chunk_text(text):
            new_id = next_id(existing_ids)
            existing_ids.add(new_id)
            item = {
                "id": new_id,
                "nomor": args.nomor,
                "tahun": args.tahun,
                "tema": args.tema,
                "judul": args.judul,
                "bagian": bagian if args.bagian is None else args.bagian,
                "teks": chunk,
                "sumber_url": args.sumber_url,
                "sumber_nama": args.sumber_nama,
            }
            tambahan.append(item)
            added.append(item)

    if args.dry_run:
        for it in added:
            print(f"{it['id']} | {it['bagian']} | {it['teks'][:80]}...")
        print(f"(dry-run) {len(added)} potongan TIDAK disimpan.")
        return 0

    app.write_json_atomic(TAMBAHAN_PATH, tambahan)
    print(f"{len(added)} potongan ditambahkan ke {TAMBAHAN_PATH.name}.")
    print("Jalankan `python ingest.py embed` (kalau ada API key) supaya ikut pencarian semantik.")
    return 0


def cmd_embed(args):
    if not app.gemini_enabled():
        print("GEMINI_API_KEY belum diisi di .env. Mode TF-IDF tidak butuh embedding.")
        return 1
    # Muat korpus tanpa memuat log/cache, lalu buat indeks secara eksplisit
    items, seen = [], set()
    for name in app.CORPUS_FILES:
        for item in load_json(app.DATA_DIR / name):
            if item["id"] not in seen:
                seen.add(item["id"])
                items.append(item)
    app.corpus = items
    n = app.build_semantic_index(force=args.force)
    print(f"Embedding selesai ({app.EMBEDDING_MODEL}, dim {app.EMBEDDING_DIM}). "
          f"{n} fatwa di-embed baru, total {len(items)}. Disimpan di {app.EMBEDDINGS_PATH.name}.")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Kelola korpus Wasilah Fatwa")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("cek", help="Validasi semua file korpus")

    p = sub.add_parser("tambah", help="Tambah fatwa dari file teks ke fatwa_tambahan.json")
    p.add_argument("--file", required=True, help="File .txt berisi teks fatwa (UTF-8)")
    p.add_argument("--nomor", required=True)
    p.add_argument("--tahun", required=True, type=int)
    p.add_argument("--tema", required=True, help="mis. ibadah / muamalah")
    p.add_argument("--judul", required=True)
    p.add_argument("--bagian", default=None, help="Paksa satu nama bagian (abaikan '## ')")
    p.add_argument("--sumber-url", default=None)
    p.add_argument("--sumber-nama", default=None)
    p.add_argument("--dry-run", action="store_true", help="Tampilkan hasil pemecahan tanpa menyimpan")

    e = sub.add_parser("embed", help="Buat/perbarui embedding semantik (butuh API key)")
    e.add_argument("--force", action="store_true", help="Embed ulang semua fatwa")

    args = parser.parse_args()
    return {"cek": cmd_cek, "tambah": cmd_tambah, "embed": cmd_embed}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
