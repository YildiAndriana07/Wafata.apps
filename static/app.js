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
    if (!res.ok) {
      const err = await res.text();
      throw new Error(err);
    }
    const data = await res.json();
    render(data);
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

  verificationEl.innerHTML = '';
  if (data.verified) {
    const ok = data.verified.passed;
    verificationEl.innerHTML = `
      <div class="verify-line ${ok ? 'ok' : 'fail'}">
        ${ok ? '✅' : '⚠️'} Verifikasi kutipan: ${ok ? 'lolos' : 'gagal'} 
        (${data.verified.quotes_checked} kutipan diperiksa)
      </div>
    `;
  }

  sourcesEl.innerHTML = '';
  if (!data.sources || data.sources.length === 0) {
    sourcesEl.innerHTML = '<p class="muted">Tidak ada sumber relevan.</p>';
  } else {
    data.sources.forEach((s, i) => {
      const div = document.createElement('div');
      div.className = 'source-card' + (s.used ? ' used' : '');
      div.innerHTML = `
        <div class="source-head">
          <span class="src-num">[${i+1}]</span>
          <div>
            <strong>${s.nomor}</strong>
            <div class="muted" style="font-size: 13px;">${s.judul} &middot; ${s.tahun}</div>
          </div>
          <span class="score" title="Skor kemiripan">${(s.score*100).toFixed(1)}%</span>
        </div>
        <div class="src-bagian">Bagian: ${s.bagian}</div>
        <blockquote>"${s.kutipan}"</blockquote>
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
    feedbackEl.querySelectorAll('button[data-fb]').forEach(b => {
      b.onclick = () => { 
        fbMsg.textContent = 'Terima kasih atas penilaian Anda.'; 
        feedbackEl.querySelectorAll('button[data-fb]').forEach(btn => {
            btn.disabled = true;
            btn.style.opacity = '0.5';
        });
      };
    });
  }

  const meta = document.createElement('div');
  meta.className = 'answer-meta muted';
  meta.innerHTML = `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"></circle><polyline points="12 16 16 12 12 8"></polyline><line x1="8" y1="12" x2="16" y2="12"></line></svg> Akurasi: <b>${(data.top_score*100).toFixed(1)}%</b> &middot; Waktu proses: ${data.elapsed_ms} ms`;
  answerText.appendChild(meta);
}