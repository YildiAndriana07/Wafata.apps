# Laporan Tugas 4–7: Verifikasi dan Perluasan Korpus

PIC: fakkk · Tanggal: 10 Desember 2026 · Branch: `korpus-fakkk`

Ringkasan:

- **Tugas 4.** Ke-12 entri di `fatwa_corpus.json` **tidak ditemukan** di dokumen resmi MUI. Nomornya tidak cocok, dan teksnya tidak muncul di sumber mana pun. Dua di antaranya malah bertentangan dengan fatwa asli. Data **belum dihapus** karena menunggu keputusan kelompok (usulan ada di bagian 1.3).
- **Tugas 5.** 10 dari 14 entri tambahan cocok dengan PDF resmi. Satu entri hanya cocok sebagian (kripto), dan 3 entri (fintech DSN-MUI) belum bisa dicek karena situs sumbernya memblokir akses otomatis.
- **Tugas 6.** Ada **19 fatwa resmi baru (45 potongan, `add-015` s.d. `add-059`)**, semuanya diambil dari PDF di mui.or.id dan dicek otomatis kata per kata. Korpus sekarang berisi 71 potongan.
- **Tugas 7.** Golden set bertambah dari 40 menjadi **70 pertanyaan** (60 dalam korpus, 10 di luar korpus).

---

## 1. Tugas 4: Verifikasi korpus lama (`data/fatwa_corpus.json`)

### 1.1 Cara cek

1. Seluruh daftar fatwa di mui.or.id (`/info-fatwa`, 18 halaman, 343 judul) diambil, lalu PDF fatwa yang relevan diunduh.
2. Teks setiap entri dibandingkan dengan semua dokumen resmi yang diunduh (26 PDF dan halaman MUI) memakai potongan 4 kata. Teks yang benar-benar dikutip dari fatwa biasanya cocok 90–100%.
3. Nomor fatwa yang diklaim dicocokkan dengan rujukan nomor yang tertulis di dokumen MUI lain.

### 1.2 Hasil

| id | Klaim di korpus | Temuan | Kemiripan teks dengan sumber resmi |
|---|---|---|---|
| mui-001 | No. 04/2003, Shalat Jumat bagi Musafir | **Nomor salah.** Fatwa MUI No. 4/2003 adalah *Standarisasi Fatwa Halal* (dirujuk di PDF Fatwa No. 10/2018). Fatwa asli tentang topik ini: **No. 47/2017** (udzur Jumat) dan **Keputusan 10 Feb 1976** (Jumat di kapal), sudah ditambahkan sebagai `add-033`–`add-037` | 6% |
| mui-002 | No. 05/2003, Bunga dan Riba | **Nomor salah.** Fatwa bunga yang asli adalah **No. 1/2004** (sudah ada di `add-001`–`add-003`) | 4% |
| mui-003 | No. 11/2008, Zakat Fitrah dengan Uang | **Isinya bertentangan dengan fatwa asli.** Entri ini menyebut bayar dengan uang "tidak sah" dan takarannya 2,5 kg. Fatwa asli **No. 65/2022** menetapkan zakat fitrah *dapat dibayarkan dengan uang yang diamanahkan kepada panitia untuk dibelikan makanan pokok* dan kadarnya *2,7 kg atau 3,5 liter*. Fatwa asli ada di `add-015`–`add-018` | 8% |
| mui-004 | No. 21/2011, Jual Beli Online | Tidak ada fatwa dengan judul ini di daftar fatwa MUI | 0% |
| mui-005 | No. 30/2013, Tarawih | **Nomor salah.** Fatwa MUI No. 30/2013 adalah *Obat dan Pengobatan* (dirujuk di PDF Fatwa No. 4/2016) | 0% |
| mui-006 | No. 15/2010, Asuransi Syariah | Tidak ada di daftar fatwa MUI. Topik ini diatur oleh **DSN-MUI** (bukan Komisi Fatwa MUI), jadi perlu dicari di dsnmui.or.id | 0% |
| mui-007 | No. 02/2004, Qunut Subuh | Tidak ada di daftar fatwa MUI | 0% |
| mui-008 | No. 40/2015, Paylater | Tidak ada di daftar fatwa MUI. Istilah "paylater" pun belum umum di tahun 2015 | 0% |
| mui-009 | No. 08/2005, Puasa Ibu Hamil | Tidak ada di daftar fatwa MUI | 0% |
| mui-010 | No. 33/2017, Investasi Kripto | **Nomor salah.** Hukum kripto ditetapkan di **Ijtima' Ulama VII tahun 2021** (`add-014`). Isinya juga tidak lengkap: ketentuan bahwa kripto sebagai aset yang punya *underlying* sah diperjualbelikan tidak disebut | 6% |
| mui-011 | No. 01/2000, Thaharah dengan Air | **Isinya bertentangan dengan fatwa asli.** Entri ini menyebut air musta'mal tidak boleh dipakai bersuci kembali. Fatwa asli **No. 02/2010** menetapkan air bekas pakai yang diproses sesuai ketentuan fikih *suci mensucikan*. Fatwa asli ada di `add-019`–`add-022` | 3% |
| mui-012 | No. 17/2009, Warisan Anak Angkat | Tidak ada di daftar fatwa MUI. Fatwa terkait yang asli adalah **Adopsi (Rakernas MUI 1984)** (`add-058`), tetapi fatwa itu tidak mengatur batas wasiat | 0% |

**Kesimpulan:** ke-12 entri hampir pasti **data contoh atau buatan**, bukan kutipan fatwa. Ini bertentangan dengan prinsip utama proyek (PRD bagian 3 dan F2: kutipan harus asli dan bisa dilacak). Kalau tetap dipakai, aplikasi bisa menampilkan "kutipan fatwa" yang tidak pernah ada. Itu persis halusinasi yang ingin dicegah aplikasi ini.

### 1.3 Usulan (perlu persetujuan kelompok)

Sesuai README, data lama **tidak** saya ubah. Ada tiga pilihan:

1. **(Disarankan) Nonaktifkan tanpa menghapus.** Isi `CORPUS_FILES=fatwa_tambahan.json` di `.env` (atau di environment hosting saat deploy). File lama tetap ada di repo, tetapi tidak dipakai aplikasi.
2. Hapus 12 entri itu dan ganti `expected` `mui-*` di golden set dengan `[]` untuk topik yang belum punya fatwa asli (tarawih, qunut, paylater, dan lain-lain).
3. Biarkan dulu, tetapi beri label "data contoh" di laporan. Risikonya dosen menemukan kutipan palsu saat demo.

Pengaruh pilihan 1 pada evaluasi (mode TF-IDF) ada di bagian 4.

---

## 2. Tugas 5: Verifikasi korpus tambahan (`add-001` s.d. `add-014`)

Setiap entri dibandingkan kata per kata dengan sumber di `sumber_url`. Hasilnya dicatat di field baru `verifikasi` pada setiap entri.

| id | Sumber | Hasil |
|---|---|---|
| add-001 s.d. 003 | PDF Fatwa MUI No. 1/2004 (Bunga) | ✅ Cocok. Perbedaannya hanya urutan kata akibat teks Arab dua kolom di PDF |
| add-004, 005 | PDF Fatwa MUI No. 3/2003 (Zakat Penghasilan) | ✅ Cocok. Perbaikan salah ketik "maupub" → "maupun" sudah benar |
| add-006 s.d. 010 | PDF Fatwa MUI No. 14/2020 (Ibadah saat COVID-19) | ✅ Cocok |
| add-011 s.d. 013 | Fatwa DSN-MUI No. 117/2018 (Fintech) | ⚠️ **Belum terverifikasi.** Situs Mahkamah Agung memblokir akses otomatis (Cloudflare), dan PDF di dsnmui.or.id disimpan di Google Drive. **Perlu dicek manual**, cukup buka `sumber_url` di browser |
| add-014 | Ijtima' Ulama VII 2021 (Kripto) | ⚠️ **Sebagian.** Angka 2 dan 3 cocok dengan halaman mui.or.id. Angka 1 di korpus lebih panjang (ada "(ketidakjelasan)", "(bahaya)", dan nama lengkap UU/PBI) daripada versi mui.or.id. Perlu dicek ke dokumen Ijtima' asli, atau ganti dengan versi mui.or.id |

---

## 3. Tugas 6: Perluasan korpus

Semua teks disalin dari **lampiran PDF resmi di mui.or.id**. File teks sumbernya disimpan di `data/sumber_txt/` supaya bisa dicek ulang atau di-ingest ulang. Yang diambil hanya bagian *Ketentuan Umum* dan *Ketentuan Hukum*. Bagian *Rekomendasi* dan *Penutup* tidak diambil.

Pemeriksaan: setiap rangkaian 3 kata di file teks dicari di teks PDF-nya. Ketidakcocokan yang tersisa hanya terjadi di batas antarbagian dan pada kata yang di PDF terpenggal di akhir baris (mis. "hu-kumnya" → "hukumnya", "Ketahan-an" → "Ketahanan").

| Fatwa | Nomor | id |
|---|---|---|
| Hukum Masalah-Masalah Terkait Zakat Fitrah | No. 65 Tahun 2022 | add-015 s.d. 018 |
| Air Daur Ulang | No. 02 Tahun 2010 | add-019 s.d. 022 |
| Imunisasi | No. 04 Tahun 2016 | add-023 s.d. 025 |
| Hukum dan Pedoman Bermuamalah melalui Media Sosial | No. 24 Tahun 2017 | add-026 s.d. 030 |
| Shalat Jum'at secara Virtual | No. 28 Tahun 2021 | add-031, 032 |
| 'Udzur Syar'i Meninggalkan Shalat Jum'at | No. 47 Tahun 2017 | add-033 s.d. 036 |
| Shalat Jum'at bagi Musafir di Kapal | Keputusan Komisi Fatwa, 10 Feb 1976 | add-037 |
| Wanita Menjadi Imam Shalat | No. 9/MUNAS VII/MUI/13/2005 | add-038 |
| Kewarisan Beda Agama | No. 5/MUNAS VII/MUI/9/2005 | add-039 |
| Nikah di Bawah Tangan | No. 10 Tahun 2008 | add-040, 041 |
| Wakaf Uang | Komisi Fatwa, 11 Mei 2002 | add-042 |
| Risywah, Ghulul (Korupsi), dan Hadiah kepada Pejabat | Munas VI MUI, 2000 | add-043 s.d. 046 |
| Pencurian Energi Listrik | No. 17 Tahun 2016 | add-047, 048 |
| Menggunakan Atribut Keagamaan Non-Muslim | No. 56 Tahun 2016 | add-049, 050 |
| Produk Makanan dan Minuman Mengandung Alkohol/Etanol | No. 10 Tahun 2018 | add-051 s.d. 054 |
| Pembakaran Hutan dan Lahan | No. 30 Tahun 2016 | add-055, 056 |
| Pengelolaan Sampah | No. 41 Tahun 2014 | add-057 |
| Adopsi (Pengangkatan Anak) | Rakernas MUI, Maret 1984 | add-058 |
| Penyalahgunaan Narkotika | Komisi Fatwa, 8 Feb 1976 | add-059 |

Catatan:

- **Topik yang belum ada:** merokok, musik, judi online, dan tato **tidak ada** di daftar fatwa mui.or.id, jadi belum ditambahkan. Untuk saat ini sistem tetap menolak menjawab topik itu, dan itu memang perilaku yang benar.
- **Vaksin:** sebelumnya ditolak, sekarang terjawab lewat Fatwa Imunisasi No. 4/2016.
- **Embedding semantik:** kalau Gemini sudah aktif (Tugas 1), jalankan `python ingest.py embed` supaya 45 potongan baru ikut pencarian semantik.

Cara menambah dari file teks (contoh yang dipakai):

```bash
python ingest.py tambah --file data/sumber_txt/wakaf-uang-2002.txt \
  --nomor "Fatwa Komisi Fatwa MUI tentang Wakaf Uang (28 Shafar 1423 H / 11 Mei 2002)" \
  --tahun 2002 --tema muamalah --judul "Tentang Wakaf Uang" \
  --sumber-url "https://mui.or.id/storage/fatwa/9c9838ad6b6dda1b88eb6a66d63a3756-lampiran.pdf" \
  --sumber-nama "mui.or.id (lampiran PDF resmi)"
```

---

## 4. Tugas 7: Golden set dan hasil evaluasi

Perubahan di `data/golden_set.json`:

- **27 pertanyaan baru** untuk fatwa baru, termasuk parafrase sehari-hari seperti "nikah siri", "shalat Jumat lewat Zoom", dan "atribut Natal".
- **3 pertanyaan baru di luar korpus** (anjing, Python, operasi plastik).
- **6 pertanyaan lama** diberi rujukan fatwa asli, di samping `mui-*`.
- "Bagaimana hukum vaksin dalam Islam?" sebelumnya termasuk di luar korpus. Sekarang punya rujukan (`add-023`–`add-025`).

Hasil `python eval.py` (mode TF-IDF, tanpa API key, ambang 0.35):

| Metrik | Sebelum (README Iqbal) | Sesudah, korpus lengkap | Sesudah, tanpa 12 entri lama |
|---|---|---|---|
| Ukuran korpus / golden set | 26 / 40 | 71 / 70 | 59 / 70 |
| hit@1 | 29/32 (91%) | 47/60 (78%) | 37/60 (62%)* |
| hit@4 | 32/32 (100%) | 58/60 (97%) | 47/60 (78%)* |
| Pertanyaan valid dijawab benar | 22/32 (69%) | 38/60 (63%) | 27/60 (45%)* |
| Pertanyaan di luar korpus ditolak | 8/8 | 10/10 | 10/10 |
| Saran ambang dari eval.py | 0.32 | 0.33 | 0.29 |

\* Angka di kolom terakhir turun terutama karena 11 pertanyaan yang hanya punya rujukan `mui-*` (tarawih, qunut, paylater, dan lain-lain) otomatis dihitung salah. Padahal kalau fatwanya memang tidak ada, sistem **seharusnya** menolak menjawab. Kalau pilihan 1 di bagian 1.3 disetujui, `expected` pertanyaan-pertanyaan itu perlu diganti `[]`.

Temuan dari evaluasi (untuk Tugas 2 dan 3, PIC Iqbal):

- Dengan korpus lengkap, **entri palsu `mui-001` mengalahkan fatwa Jumat yang asli** di peringkat 1 (untuk pertanyaan Jumat lewat Zoom, uzur Jumat, dan Jumat di kapal). Ini satu alasan lagi untuk menonaktifkan korpus lama.
- TF-IDF lemah untuk sinonim. Contohnya "narkoba" vs "narkotika", "bitcoin" vs "cryptocurrency", dan "buzzer bayaran". Pencarian semantik (Gemini embedding) seharusnya memperbaiki ini, jadi perlu diuji ulang setelah API key aktif.
- Ambang 0.35 masih terlalu ketat: 16 pertanyaan valid ditolak. Kalibrasinya termasuk Tugas 2.

---

## 5. Yang masih perlu dikerjakan

- [ ] **Kelompok:** putuskan nasib 12 entri lama (bagian 1.3).
- [ ] **Manual:** cek `add-011`–`add-013` (DSN-MUI 117/2018) dan angka 1 `add-014` lewat browser.
- [ ] **Setelah Tugas 1:** jalankan `python ingest.py embed`, lalu `python eval.py` untuk angka mode semantik.
- [ ] **Opsional:** tambah fatwa DSN-MUI (asuransi syariah No. 21/DSN-MUI/X/2001, murabahah, dan lain-lain) dari dsnmui.or.id secara manual.

## Tambahan 10 Desember 2026: verifikasi lanjutan dan keputusan korpus

- **add-014 (Ijtima' Ulama VII 2021, kripto):** angka 1 dicocokkan dengan halaman resmi mui.or.id ([arsip](https://mui.or.id/arsip-mirror/berita/32209/keputusan-fatwa-hukum-uang-kripto-atau-cryptocurrency)). Versi lama menambahkan "(ketidakjelasan)", "(bahaya)", dan judul lengkap UU 7/2011 serta PBI 17/2015, yang tidak ada di teks MUI. Teks sudah disamakan. Angka 2 dan 3 sudah cocok sejak awal.
- **add-011 s.d. add-013 (DSN-MUI 117/DSN-MUI/II/2018):** situs Mahkamah Agung dan PDF DSN masih tidak bisa diakses otomatis. Teks dicocokkan dengan kutipan fatwa di dua jurnal independen (Madinah: Jurnal Studi Islam 6(2) 2019, dan jurnal analisis kesesuaian layanan pembiayaan berbasis TI di Semantic Scholar). Hasilnya cocok kata per kata, kecuali satu frasa di add-011 ("ketentuan **yang** terdapat") yang sudah disamakan dengan kedua jurnal. Status: **terverifikasi sekunder**. Kalau ada anggota yang bisa membuka PDF resmi DSN, cukup cek ulang tiga entri ini.
- **Keputusan korpus:** aplikasi sekarang hanya memuat `fatwa_tambahan.json` (default `CORPUS_FILES`). `fatwa_corpus.json` disimpan sebagai arsip dan tidak dipakai. Golden set disesuaikan: pertanyaan yang hanya punya rujukan palsu dipindah ke kategori "di luar korpus" (sistem harus menolak).
