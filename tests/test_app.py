import json
import threading

import pytest

import app as app_module


# ---------- Korpus & golden set ----------
def test_korpus_default_tidak_memuat_korpus_lama(client):
    ids = {item["id"] for item in app_module.corpus}
    assert ids, "korpus kosong"
    assert not any(i.startswith("mui-") for i in ids), "korpus lama (tidak terverifikasi) ikut dimuat"
    assert app_module.CORPUS_FILES == ["fatwa_tambahan.json"]


def test_setiap_fatwa_punya_sumber_dan_field_wajib(client):
    for item in app_module.corpus:
        for key in ("id", "nomor", "tahun", "tema", "judul", "bagian", "teks", "sumber_url"):
            assert str(item.get(key, "")).strip(), f"{item.get('id')} tidak punya {key}"


def test_golden_set_hanya_merujuk_id_yang_ada(client):
    golden = json.loads((app_module.DATA_DIR / "golden_set.json").read_text(encoding="utf-8"))["items"]
    ids = {item["id"] for item in app_module.corpus}
    unknown = {e for it in golden for e in it["expected"] if e not in ids}
    assert not unknown, f"golden set merujuk id yang tidak ada: {sorted(unknown)}"


def test_mode_tanpa_ai_selalu_lolos_verifikasi_kutipan(client):
    """Kutipan verbatim dari korpus harus selalu lolos verifikasi, termasuk teks yang
    mengandung tanda kutip dan jawaban dengan banyak sumber."""
    items = app_module.corpus
    for start in range(0, len(items), 4):
        contexts = [{"score": 1.0, "item": it} for it in items[start:start + 4]]
        gen = app_module.fallback_extractive(contexts, threshold=0.0, error=None)
        ver = app_module.verify_citations(gen["answer"], contexts, mode="fallback")
        assert ver["passed"], (start, ver["problems"])
        assert ver["quotes_checked"] == len(contexts)


def test_verifikasi_menolak_kutipan_karangan():
    ctx = [{"score": 1.0, "item": {"id": "x", "teks": "Bunga bank hukumnya haram."}}]
    ver = app_module.verify_citations('"Bunga bank hukumnya halal sepenuhnya." [1]', ctx, mode="gemini")
    assert not ver["passed"]


# ---------- Tokenizer ----------
def test_tokenizer_menyamakan_apostrof_sinonim_dan_imbuhan():
    assert "jumat" in app_module.tokenize("Shalat Jum'at")
    assert "cryptocurrency" in app_module.tokenize("hukum kripto")
    if app_module.STEMMING:
        assert "zakat" in app_module.tokenize("zakatnya")


# ---------- /api/ask ----------
def test_pertanyaan_kosong_ditolak(client):
    assert client.post("/api/ask", json={"question": "   "}).status_code == 400


def test_pertanyaan_terlalu_panjang_ditolak(client):
    assert client.post("/api/ask", json={"question": "a" * 501}).status_code == 422


def test_pertanyaan_relevan_dijawab_dengan_kutipan_terverifikasi(client):
    res = client.post("/api/ask", json={"question": "Bolehkah zakat fitrah dibayar dengan uang?"}).json()
    assert res["status"] in {"ok", "review"}
    assert res["generation_mode"] == "fallback"  # tanpa API key
    assert any(s["id"].startswith("add-01") for s in res["sources"])
    assert res["verified"]["passed"]


def test_pertanyaan_di_luar_korpus_ditolak(client):
    res = client.post("/api/ask", json={"question": "Siapa juara piala dunia sepak bola tahun 2022?"}).json()
    assert res["status"] == "abstain"
    assert res["sources"] == []


def test_feedback(client):
    log_id = client.post("/api/ask", json={"question": "Apa hukum bunga bank?"}).json()["log_id"]
    assert client.post("/api/feedback", json={"log_id": log_id, "helpful": True}).json() == {"ok": True}
    assert client.post("/api/feedback", json={"log_id": "tidakada", "helpful": True}).status_code == 404


def test_log_tidak_rusak_saat_banyak_permintaan_bersamaan(client):
    errors = []

    def worker(i):
        try:
            r = client.post("/api/ask", json={"question": f"Apa hukum korupsi dan suap {i}?"})
            assert r.status_code == 200
        except Exception as e:  # pragma: no cover
            errors.append(e)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    data = json.loads(app_module.LOGS_PATH.read_text(encoding="utf-8"))  # harus JSON valid
    assert len({e["id"] for e in data["logs"]}) == len(data["logs"])


# ---------- Rate limit & proxy ----------
def test_rate_limit(client, monkeypatch):
    monkeypatch.setattr(app_module, "RATE_LIMIT_PER_MIN", 2)
    app_module._rate_hits.clear()
    codes = [client.post("/api/ask", json={"question": "hukum riba"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    app_module._rate_hits.clear()


def test_ip_dari_proxy_hanya_dipakai_kalau_diaktifkan(monkeypatch):
    class Req:
        headers = {"x-forwarded-for": "1.2.3.4, 10.0.0.1"}

        class client:
            host = "10.0.0.1"

    monkeypatch.setattr(app_module, "TRUST_PROXY", False)
    assert app_module.client_ip(Req) == "10.0.0.1"
    monkeypatch.setattr(app_module, "TRUST_PROXY", True)
    assert app_module.client_ip(Req) == "1.2.3.4"


# ---------- Reviewer ----------
def test_reviewer_butuh_login(client):
    assert client.get("/api/review/queue").status_code == 401
    assert client.get("/api/review/queue", auth=("reviewer", "salah-password")).status_code == 401


@pytest.mark.parametrize("password", ["", "wasilah2024", "pendek"])
def test_reviewer_nonaktif_kalau_password_lemah(client, monkeypatch, password):
    monkeypatch.setattr(app_module, "REVIEWER_PASS", password)
    assert client.get("/api/review/queue", auth=("reviewer", password)).status_code == 503


def test_alur_review(client, auth):
    # Pertanyaan yang hampir pasti masuk antrean (skor tipis di atas ambang)
    app_module.enqueue_review({"question": "uji", "answer": "uji", "sources": [], "verified": None})
    queue = client.get("/api/review/queue", auth=auth).json()
    item_id = queue[-1]["id"]
    bad = client.post(f"/api/review/{item_id}", json={"action": "hapus"}, auth=auth)
    assert bad.status_code == 422
    ok = client.post(f"/api/review/{item_id}", json={"action": "approve", "notes": "sesuai"}, auth=auth).json()
    assert ok["item"]["status"] == "approved" and ok["item"]["reviewed_by"] == "reviewer"
    assert client.post("/api/review/tidakada", json={"action": "note"}, auth=auth).status_code == 404


def test_health(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["reviewer_enabled"] and h["corpus_size"] == len(app_module.corpus)
