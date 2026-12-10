"""Pengaturan tes: env diisi SEBELUM app di-import, supaya tes tidak memakai .env pribadi
(tanpa API key = tidak ada panggilan Gemini) dan tidak menulis ke data/logs.json asli."""
import os
import sys
import tempfile
from pathlib import Path

STATE = tempfile.mkdtemp(prefix="wasilah-test-")
os.environ.update({
    "GEMINI_API_KEY": "",
    "STATE_DIR": STATE,
    "REVIEWER_USER": "reviewer",
    "REVIEWER_PASS": "rahasia-tes-123",
    "RATE_LIMIT_PER_MIN": "0",
    "CORPUS_FILES": "fatwa_tambahan.json",
    "TRUST_PROXY": "false",
})
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app as app_module  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app_module.app) as c:  # menjalankan lifespan -> load_corpus()
        yield c


@pytest.fixture
def auth():
    return ("reviewer", "rahasia-tes-123")
