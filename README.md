# SuaraTeks

Mengubah rekaman menjadi teks dan subtitle bahasa Indonesia, termasuk logat Timur/NTT.
Memakai [faster-whisper](https://github.com/SYSTRAN/faster-whisper) dan berjalan di komputer sendiri.

## Isi
- Aplikasi desktop Windows: transkrip, editor subtitle, potong audio/video, kamus logat.
- Versi web: halaman PHP + MySQL; transkripsi tetap dikerjakan komputer Anda.
- Panel admin: buka/tutup server, link khusus 24 jam, blokir pengguna.

## Mengenali pembicara (opsional)
Unduh dari [rilis sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases) ke `models/pembicara/`:
`sherpa-onnx-pyannote-segmentation-3-0.tar.bz2` (ekstrak di situ) dan `wespeaker_en_voxceleb_resnet34.onnx` (ubah nama menjadi `suara.onnx`).

## Memasang di Windows
Perlu Python 3.10 ke atas dan FFmpeg. GPU NVIDIA disarankan.

```powershell
python -m venv venv
```
```powershell
.\venv\Scripts\pip install -r requirements.txt
```

Lalu jalankan `Aplikasi SuaraTeks.bat`.

## Versi web (opsional)
1. Unggah isi `web/hosting/` ke hosting PHP 8 + MySQL.
2. Salin `config.contoh.php` menjadi `config.php` dan isi.
3. Di komputer, buat `%USERPROFILE%\SuaraTeksData\web.json`: `{"url": "https://alamat-anda", "kunci": "kunci-rahasia-anda"}`.
4. Jalankan `Server Web SuaraTeks.bat`.

Masuk dengan akun memakai tiket sekali pakai dari sistem akun terpisah (tidak disertakan).
Link khusus 24 jam bisa dipakai tanpa sistem itu.

## Keamanan
File dari internet diperiksa isinya sebelum dibuka (`web/aman.py`). Komputer tidak menerima sambungan masuk;
ia yang bertanya ke situs. Menemukan celah? Tolong laporkan lewat Security Advisory di GitHub, jangan di Issues.

## Ikut mengembangkan
Pull request diterima. Jangan sertakan rekaman, hasil transkrip, atau kunci rahasia.

Lisensi MIT.
