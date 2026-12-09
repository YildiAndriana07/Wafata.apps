const form = document.getElementById('ask-form');
const questionEl = document.getElementById('question');
const submitBtn = document.getElementById('submit-btn');
const btnText = document.getElementById('btn-text');
const btnIcon = document.getElementById('btn-icon');
const loading = document.getElementById('loading');
const answerSection = document.getElementById('answer-section');
const answerText = document.getElementById('answer-text');
const statusBadge = document.getElementById('status-badge');
const sourcesEl = document.getElementById('sources');
const verificationEl = document.getElementById('verification');
const feedbackEl = document.getElementById('feedback');
const fbMsg = document.getElementById('fb-msg');

// Semua teks dari server/pengguna di-escape sebelum masuk innerHTML (mencegah XSS)
function esc(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function safeUrl(url) {
  return /^https?:\/\//i.test(url || '') ? url : null;
}

function setLoading(isLoading) {
  if (isLoading) {
    btnText.textContent = 'Menganalisis...';
    btnIcon.style.display = 'none';
    submitBtn.disabled = true;
    loading.classList.remove('hidden');
  } else {
    btnText.textContent = 'Cari Rujukan';
    btnIcon.style.display = 'inline-block';
    submitBtn.disabled = false;
    loading.classList.add('hidden');
  }
}

async function readError(res) {
  try {
    const data = await res.json();
    if (typeof data.detail === 'string') return data.detail;
    if (Array.isArray(data.detail)) return 'Pertanyaan maksimal 500 karakter.';
  } catch (_) { /* bukan JSON */ }
  return `Server error (${res.status})`;
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const question = questionEl.value.trim();
  if (!question) return;

  setLoading(true);
  answerSection.classList.add('hidden');

  try {
    const res = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question })
    });
    if (!res.ok) throw new Error(await readError(res));
    render(await res.json());
  } catch (err) {
    alert('Terjadi kesalahan: ' + err.message);
  } finally {
    setLoading(false);
  }
});

function render(data) {
  answerSection.classList.remove('hidden');

  statusBadge.className = 'badge';
  if (data.status === 'abstain') {
    statusBadge.textContent = 'Rujukan Tidak Ditemukan';
    statusBadge.classList.add('abstain');
  } else if (data.status === 'review') {
    statusBadge.textContent = '⚠️ Perlu Tinjauan';
    statusBadge.classList.add('review');
  } else {
    statusBadge.textContent = '✅ Terverifikasi';
    statusBadge.classList.add('ok');
  }

  answerText.textContent = data.answer;

  // Keterangan mode: AI atau tanpa AI (supaya tidak diam-diam jatuh ke cadangan)
  if (data.generation_mode === 'fallback') {
    const note = document.createElement('div');
    note.className = 'mode-note';
    note.textContent = data.gemini_error
      ? 'Gemini sedang tidak bisa dihubungi, jadi yang ditampilkan adalah kutipan langsung tanpa rangkuman AI.'
      : 'Mode tanpa AI: API key Gemini belum diisi, jadi yang ditampilkan adalah kutipan langsung.';
    answerText.prepend(note);
  }

  verificationEl.innerHTML = '';
  if (data.verified) {
    const ok = data.verified.passed;
    const problems = (data.verified.problems || []).map(p => `<li>${esc(p)}</li>`).join('');
    verificationEl.innerHTML = `
      <div class="verify-line ${ok ? 'ok' : 'fail'}">
        ${ok ? '✅' : '⚠️'} Verifikasi kutipan oleh kode: ${ok ? 'lolos' : 'gagal'}
        (${Number(data.verified.quotes_checked) || 0} kutipan diperiksa)
        ${problems ? `<ul class="verify-problems">${problems}</ul>` : ''}
      </div>
    `;
  }

  sourcesEl.innerHTML = '';
  if (!data.sources || data.sources.length === 0) {
    sourcesEl.innerHTML = '<p class="muted">Tidak ada sumber relevan.</p>';
  } else {
    data.sources.forEach((s, i) => {
      const url = safeUrl(s.sumber_url);
      const div = document.createElement('div');
      div.className = 'source-card' + (s.used ? ' used' : '');
      div.innerHTML = `
        <div class="source-head">
          <span class="src-num">[${i + 1}]</span>
          <div>
            <strong>${esc(s.nomor)}</strong>
            <div class="muted" style="font-size: 13px;">${esc(s.judul)} &middot; ${esc(s.tahun)}</div>
          </div>
          <span class="score" title="Skor kemiripan pertanyaan dengan teks ini (bukan tingkat kebenaran)">${(Number(s.score) * 100).toFixed(1)}%</span>
        </div>
        <div class="src-bagian">Bagian: ${esc(s.bagian)}</div>
        <blockquote>"${esc(s.kutipan)}"</blockquote>
        ${url ? `<div class="src-link"><a href="${esc(url)}" target="_blank" rel="noopener noreferrer">Lihat dokumen sumber ↗</a></div>` : ''}
        ${s.used ? '<div class="used-tag">✓ Dikutip dalam jawaban</div>' : ''}
      `;
      sourcesEl.appendChild(div);
    });
  }

  if (data.status === 'abstain') {
    feedbackEl.classList.add('hidden');
  } else {
    feedbackEl.classList.remove('hidden');
    fbMsg.textContent = '';
    const buttons = feedbackEl.querySelectorAll('button[data-fb]');
    buttons.forEach(b => {
      b.disabled = false;
      b.style.opacity = '1';
      b.onclick = async () => {
        buttons.forEach(btn => { btn.disabled = true; btn.style.opacity = '0.5'; });
        try {
          const res = await fetch('/api/feedback', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ log_id: data.log_id, helpful: b.dataset.fb === 'yes' })
          });
          fbMsg.textContent = res.ok ? 'Terima kasih atas penilaian Anda.' : 'Penilaian gagal disimpan.';
        } catch (_) {
          fbMsg.textContent = 'Penilaian gagal disimpan.';
        }
      };
    });
  }

  const modeLabel = data.retrieval_mode === 'semantik' ? 'pencarian semantik' : 'pencarian kata kunci (TF-IDF)';
  const meta = document.createElement('div');
  meta.className = 'answer-meta muted';
  meta.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polyline points="12 16 16 12 12 8"></polyline><line x1="8" y1="12" x2="16" y2="12"></line></svg> Skor kemiripan tertinggi: <b>${(Number(data.top_score) * 100).toFixed(1)}%</b> (ambang ${(Number(data.threshold) * 100).toFixed(0)}%) &middot; ${modeLabel}${data.cached ? ' &middot; dari cache' : ''} &middot; ${Number(data.elapsed_ms) || 0} ms`;
  answerText.appendChild(meta);
}

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker.register('/sw.js').catch(err => console.log('Service Worker gagal didaftarkan', err));
  });
}
