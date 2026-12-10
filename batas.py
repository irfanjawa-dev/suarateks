"""Pengaturan lama maksimal satu baris, dan pemecah baris panjang."""
import json
import math
from pathlib import Path
from types import SimpleNamespace

BERKAS = Path(__file__).resolve().parent / "pengaturan.json"
PILIHAN = {"3 detik": 3, "5 detik": 5, "7 detik": 7, "10 detik": 10, "Tanpa batas": 0}


def baca_maks():
    try:
        nilai = json.loads(BERKAS.read_text(encoding="utf-8"))["maks_detik"]
        return nilai if nilai in PILIHAN.values() else 5
    except (OSError, ValueError, KeyError, TypeError):
        return 5


def simpan_maks(detik):
    BERKAS.write_text(json.dumps({"maks_detik": detik}), encoding="utf-8")


def pecah_kata(segments, maks):
    """Untuk transkrip baru: potong berdasarkan waktu tiap kata (perlu word_timestamps=True)."""
    for s in segments:
        if not maks or not s.words or s.end - s.start <= maks:
            yield s
            continue
        grup = []
        for kata in s.words:
            if grup and kata.end - grup[0].start > maks:
                yield _jadi(grup)
                grup = []
            grup.append(kata)
        if grup:
            yield _jadi(grup)


def _jadi(grup):
    return SimpleNamespace(start=grup[0].start, end=grup[-1].end, text="".join(k.word for k in grup).strip())


def pecah_baris(baris, maks):
    """Untuk hasil yang sudah ada (waktu dalam milidetik). Waktu dibagi sesuai panjang teks."""
    if not maks:
        return [list(b) for b in baris]
    hasil = []
    for mulai, akhir, teks in baris:
        kata = teks.split()
        n = min(len(kata), math.ceil((akhir - mulai) / (maks * 1000)))
        if n <= 1:
            hasil.append([mulai, akhir, teks])
            continue
        bagian = [" ".join(kata[len(kata) * i // n:len(kata) * (i + 1) // n]) for i in range(n)]
        total = sum(len(b) for b in bagian)
        t = mulai
        for i, b in enumerate(bagian):
            selesai = akhir if i == n - 1 else int(t + (akhir - mulai) * len(b) / total)
            hasil.append([t, selesai, b])
            t = selesai
    return hasil
