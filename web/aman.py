"""Pengaman laptop: semua file dari internet diperiksa isinya sebelum dibuka.

Nama dan akhiran file tidak dipercaya. FFmpeg bisa mengenali "daftar putar" yang menyamar sebagai MP3
lalu membuka file lain, jadi jenisnya ditentukan dari isi dan dipaksakan.
"""
import urllib.request

MAKS_UNDUH = 110 * 1024 * 1024
MAKS_DETIK = 4 * 3600   # file kecil bisa berisi suara berhari-hari dan menghabiskan RAM


def jenis_asli(k):
    """Jenis audio/video dari 12 byte pertama, atau None bila bukan."""
    if k[:4] == b"RIFF" and k[8:12] == b"WAVE":
        return "wav"
    if k[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"):
        return "mov"          # mp4, m4a, mov
    if k[:4] == b"OggS":
        return "ogg"          # ogg, opus
    if k[:4] == b"fLaC":
        return "flac"
    if k[:4] == b"\x1a\x45\xdf\xa3":
        return "matroska"     # mkv, webm
    if k[:3] == b"ID3":
        return "mp3"
    if len(k) > 1 and k[0] == 0xFF:
        if k[1] & 0xF6 == 0xF0:
            return "aac"
        if k[1] & 0xE0 == 0xE0:
            return "mp3"
    return None


def baca_audio(berkas):
    """Isi suara sebagai angka (16 kHz mono), siap diberikan ke Whisper."""
    import av
    import numpy as np

    with open(berkas, "rb") as f:
        jenis = jenis_asli(f.read(12))
    if not jenis:
        raise ValueError("Isi file bukan audio atau video.")
    potongan, jumlah = [], 0
    with av.open(str(berkas), format=jenis, metadata_errors="ignore") as wadah:
        ubah = av.AudioResampler(format="s16", layout="mono", rate=16000)
        bingkai = wadah.decode(audio=0)
        selesai = False
        while not selesai:
            try:
                satu = next(bingkai)
            except StopIteration:
                satu, selesai = None, True   # None = keluarkan sisa suara
            except av.error.InvalidDataError:
                continue
            for hasil in ubah.resample(satu):
                potongan.append(hasil.to_ndarray().reshape(-1))
                jumlah += len(potongan[-1])
            if jumlah > MAKS_DETIK * 16000:
                raise ValueError("Rekaman lebih dari 4 jam.")
    if not jumlah:
        raise ValueError("Tidak ada suara di file ini.")
    return np.concatenate(potongan).astype(np.float32) / 32768.0


def nota_sah(isi, akhiran):
    """Isi nota harus cocok dengan akhirannya (nota dibuka dengan klik oleh admin)."""
    return {"jpg": isi[:2] == b"\xff\xd8", "png": isi[:8] == b"\x89PNG\r\n\x1a\n",
            "webp": isi[:4] == b"RIFF" and isi[8:12] == b"WEBP"}.get(akhiran, False)


class _TanpaAlihan(urllib.request.HTTPRedirectHandler):
    # kunci mesin tidak boleh ikut terkirim ke alamat lain
    def redirect_request(self, *a, **k):
        return None


def buka_url(req, timeout):
    """Ambil dari situs tanpa mengikuti pengalihan, dengan batas ukuran."""
    with urllib.request.build_opener(_TanpaAlihan).open(req, timeout=timeout) as r:
        isi = r.read(MAKS_UNDUH + 1)
    if len(isi) > MAKS_UNDUH:
        raise ValueError("Kiriman dari situs terlalu besar.")
    return isi
