# SuaraTeks

**Ubah rekaman menjadi teks dan subtitle bahasa Indonesia, termasuk logat Timur/NTT.**
Gratis, dan di aplikasi desktop rekaman Anda diproses di komputer sendiri, tidak diunggah ke mana pun.

![Layar Dengar & Perbaiki: daftar baris per pembicara dan blok hijau pada kata yang sedang diucapkan](docs/dengar-perbaiki.png)

<sub>Foto memakai percakapan karangan.</sub>

## Bisa apa
| Fitur | Gunanya |
|---|---|
| **Logat Timur/NTT** | Pilih gaya bicara: ditulis sesuai ucapan, dirapikan ke bahasa baku, atau Indonesia umum. |
| **Subtitle siap pakai** | File `.srt` untuk CapCut dan Premiere Pro, juga naskah `.txt`. |
| **Mengenali pembicara** | Tiap orang diberi tanda dan warna, plus file subtitle terpisah per orang. |
| **Dengar & Perbaiki** | Putar per baris, blok hijau mengikuti kata, gabung atau pisah baris, Undo/Redo. |
| **Cari kata** | Satu pencarian untuk semua file yang terbuka, loncat dari hasil ke hasil. |
| **Kamus Nama** | Nama orang dan lembaga yang Anda betulkan diingat untuk transkrip berikutnya. |
| **Koreksi otomatis** | Kata yang sering salah dengar bisa diganti sendiri (`salah = benar`). |
| **Potong audio/video** | Buang bagian yang tidak perlu. Rekaman asli tidak diubah. |
| **Versi web untuk HP** | Unggah dari HP, komputer Anda yang mengerjakan. |

Cocok untuk wartawan, mahasiswa dan peneliti yang menyalin wawancara, serta editor video yang butuh subtitle.

## Memasang di Windows
Perlu [Python](https://www.python.org/downloads/) 3.10 ke atas dan [FFmpeg](https://ffmpeg.org/download.html). GPU NVIDIA disarankan; tanpa itu tetap jalan, hanya lebih lambat.

1. Tekan tombol hijau **Code**, pilih **Download ZIP**, lalu ekstrak.
2. Buka PowerShell di folder hasil ekstrak, jalankan dua perintah ini:

```powershell
python -m venv venv
```
```powershell
.\venv\Scripts\pip install -r requirements.txt
```

3. Klik dua kali `Aplikasi SuaraTeks.bat`.

Saat pertama dipakai, model suara diunduh otomatis (perlu internet sekali itu saja).

## Mengenali pembicara (opsional)
Unduh dari [rilis sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx/releases) ke `models/pembicara/`:
`sherpa-onnx-pyannote-segmentation-3-0.tar.bz2` (ekstrak di situ) dan `wespeaker_en_voxceleb_resnet34.onnx` (ubah nama menjadi `suara.onnx`).

## Versi web (opsional, untuk yang paham hosting)
1. Unggah isi `web/hosting/` ke hosting PHP 8 + MySQL.
2. Salin `config.contoh.php` menjadi `config.php` dan isi.
3. Di komputer, buat `%USERPROFILE%\SuaraTeksData\web.json`: `{"url": "https://alamat-anda", "kunci": "kunci-rahasia-anda"}`.
4. Jalankan `Server Web SuaraTeks.bat`.

Panel admin bisa membuka dan menutup server, membuat link khusus 24 jam, dan memblokir pengguna.
Masuk dengan akun memakai tiket sekali pakai dari sistem akun terpisah (tidak disertakan);
link khusus 24 jam bisa dipakai tanpa sistem itu.

## Rencana
- Plugin Premiere Pro (belum dibuat).
- Melatih model dari baris yang sudah diperiksa, supaya makin paham logat.

## Keamanan
File dari internet diperiksa isinya sebelum dibuka (`web/aman.py`). Komputer tidak menerima sambungan masuk;
ia yang bertanya ke situs. Menemukan celah? Tolong laporkan lewat Security Advisory di GitHub, jangan di Issues.

## Ikut mengembangkan
Masukan soal kata logat yang salah dengar sangat membantu: tulis di **Issues**. Pull request juga diterima.
Jangan sertakan rekaman, hasil transkrip, atau kunci rahasia.

Dibangun di atas [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Lisensi MIT.

*In short: free, offline speech-to-text and subtitle editor for Indonesian, including Eastern Indonesian dialects.*
