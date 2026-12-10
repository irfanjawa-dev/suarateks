"""Mengenali siapa berbicara kapan, dan menandai baris dengan nomor pembicara: "[2] teks".

Tandanya bagian dari teks, jadi bisa dibetulkan langsung di editor dan ikut tersimpan di .srt.
Semuanya berjalan di komputer ini (model di models/pembicara).
"""
import re
from pathlib import Path
from types import SimpleNamespace

from batas import pecah_kata

FOLDER = Path(__file__).resolve().parent / "models" / "pembicara"
MODEL_GILIRAN = FOLDER / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx"
MODEL_SUARA = FOLDER / "suara.onnx"
# 1 = satu orang (tanpa tanda), 0 = jumlahnya dicari sendiri
PILIHAN = {"Satu orang": 1, "Otomatis": 0, "2 orang": 2, "3 orang": 3, "4 orang": 4}
TANDA = re.compile(r"^\[([1-9])\]\s*")


def tersedia():
    return MODEL_GILIRAN.exists() and MODEL_SUARA.exists()


def kenali(sampel, jumlah=0):
    """Daftar (mulai detik, akhir detik, pembicara) dari suara 16 kHz mono."""
    import sherpa_onnx as so

    if not tersedia():
        raise RuntimeError("Model pengenal pembicara belum ada di models/pembicara.")
    pengaturan = so.OfflineSpeakerDiarizationConfig(
        segmentation=so.OfflineSpeakerSegmentationModelConfig(
            pyannote=so.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(MODEL_GILIRAN)), num_threads=4),
        embedding=so.SpeakerEmbeddingExtractorConfig(model=str(MODEL_SUARA), num_threads=4),
        clustering=so.FastClusteringConfig(num_clusters=jumlah if jumlah >= 2 else -1, threshold=0.7),
        min_duration_on=0.3, min_duration_off=0.5)
    hasil = so.OfflineSpeakerDiarization(pengaturan).process(sampel).sort_by_start_time()
    return [(s.start, s.end, s.speaker) for s in hasil]


def _siapa(kata, giliran):
    """Pembicara yang paling banyak bersuara selama satu kata; kalau tidak ada, yang terdekat."""
    lama = {}
    for a, b, orang in giliran:
        sama = min(b, kata.end) - max(a, kata.start)
        if sama > 0:
            lama[orang] = lama.get(orang, 0) + sama
    if lama:
        return max(lama, key=lama.get)
    tengah = (kata.start + kata.end) / 2
    return min(giliran, key=lambda g: max(g[0] - tengah, tengah - g[1], 0))[2]


def baris_baru(segments, giliran, maks):
    """Seperti batas.pecah_kata, tetapi juga membelah saat pembicara berganti.

    Menghasilkan (nomor pembicara atau None, potongan). Nomor diurutkan dari yang pertama bicara.
    """
    if not giliran or len({g[2] for g in giliran}) < 2:
        for s in pecah_kata(segments, maks):
            yield None, s
        return
    nomor = {}
    for s in segments:
        if not s.words:
            kelompok = [(_siapa(s, giliran), s)]
        else:
            grup = []
            for kata in s.words:
                orang = _siapa(kata, giliran)
                if not grup or grup[-1][0] != orang:
                    grup.append((orang, []))
                grup[-1][1].append(kata)
            kelompok = [(orang, SimpleNamespace(start=k[0].start, end=k[-1].end, words=k,
                                                text="".join(x.word for x in k).strip())) for orang, k in grup]
        for orang, bagian in kelompok:
            n = nomor.setdefault(orang, min(len(nomor) + 1, 9))
            for potongan in pecah_kata([bagian], maks):
                yield n, potongan


def tandai(teks, n):
    return f"[{n}] {teks}" if n and teks else teks


def pisahkan(teks):
    """'[2] halo' -> (2, 'halo'); tanpa tanda -> (None, teks)."""
    m = TANDA.match(teks)
    return (int(m.group(1)), teks[m.end():]) if m else (None, teks)


def per_pembicara(baris):
    """{nomor: baris tanpa tanda}. Kosong bila pembicaranya kurang dari dua."""
    hasil = {}
    for a, b, teks in baris:
        n, isi = pisahkan(teks)
        if n:
            hasil.setdefault(n, []).append([a, b, isi])
    return dict(sorted(hasil.items())) if len(hasil) > 1 else {}
