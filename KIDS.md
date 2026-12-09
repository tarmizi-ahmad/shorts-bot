# Mode kids_trend

Cerita anak orisinal berbahasa Indonesia, 1920x1080, di atas 3 menit, tokoh tetap "Momo".
Video orang lain tidak diunduh atau disalin; judul/tag populer hanya dipakai untuk memilih tema.

## Persiapan (sekali)
1. Buat channel YouTube khusus anak.
2. Jalankan `python tok.py`, pilih channel tersebut, simpan hasilnya sebagai GitHub Secret `YT_REFRESH_TOKEN_KIDS`.
   Bila memakai OAuth client berbeda, tambahkan juga secret `YT_CLIENT_ID_KIDS` dan `YT_CLIENT_SECRET_KIDS`
   dan masukkan keduanya ke `env` di `.github/workflows/kids.yml`.
3. Pastikan `YOUTUBE_API_KEY`, `GEMINI_API_KEY`, `GROQ_API_KEY`, `CF_ACCOUNT_ID`, `CF_API_TOKEN`,
   `SUPABASE_URL`, `SUPABASE_KEY` sudah ada.

## Tes dulu
Actions > kids-trend > Run workflow, biarkan "upload_youtube" mati. Unduh video dari Artifacts dan tonton.

## Upload
- Run otomatis tiap 05:00 WIB, membuat 2 video.
- `"auto_publish": false` (config.json): video diunggah private. Publikasikan manual setelah ditinjau.
- `"auto_publish": true`: video tayang publik otomatis pukul 12:00 dan 19:00 WIB.

## Catatan
- Run terjadwal aktif begitu file workflow masuk ke branch utama. Tanpa token, run gagal di awal.
- Upload dibatalkan bila durasi < 185 detik atau kurang dari 70% adegan mendapat gambar AI.
- 2 video = 44 gambar per hari. Bila kuota gratis tidak cukup, ubah `"videos_per_run"` menjadi 1.
- Video "dibuat untuk anak" tidak mendapat komentar dan iklan yang dipersonalisasi.
- Saringan kata otomatis tidak menggantikan peninjauan: cek fakta, gambar, dan suara sebelum publikasi.
