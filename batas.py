"""Pengaturan lama maksimal satu baris, dan pemecah baris panjang."""
import difflib
import json
import math
import re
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


def awal_bicara(mulai, selesai, bicara):
    """Kalau `mulai` jatuh di hening, kembalikan saat suara berikutnya terdengar. `bicara` = [(awal, akhir)] detik."""
    for a, b in bicara:
        if b <= mulai + 0.12:      # suara yang sudah (hampir) selesai milik kata sebelumnya
            continue
        return a if mulai < a < max(selesai, mulai + 0.8) else mulai
    return mulai


def tepatkan(segments, suara):
    """Whisper sering menaruh awal kata di hening sebelum orang bicara (kira-kira 0,4 detik).

    Geser ke saat suara benar-benar terdengar, supaya subtitle dan sorotan kata tidak mendahului.
    `suara` = rekaman 16 kHz yang sama dengan yang ditranskrip.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    opsi = VadOptions(min_silence_duration_ms=200, speech_pad_ms=30)
    bicara = [(x["start"] / 16000, x["end"] / 16000) for x in get_speech_timestamps(suara, opsi)]
    for s in segments:
        if s.words:
            for k in s.words:
                k.start = awal_bicara(k.start, k.end, bicara)
                k.end = max(k.end, k.start + 0.1)
            s.start = s.words[0].start
            s.end = max(s.end, s.words[-1].end)
        yield s


def selaraskan(baris, terdengar):
    """Waktu (ms) untuk setiap kata di teks yang SUDAH ada, dicocokkan dengan hasil dengar ulang.

    baris = [[mulai_ms, akhir_ms, teks]], terdengar = [(kata, detik)]. Teks tidak diubah.
    Kata yang tidak cocok (sudah diperbaiki pengguna) diperkirakan dari kata di kiri-kanannya.
    """
    polos = lambda k: re.sub(r"\W", "", k.lower())
    per_baris = [re.sub(r"^\[[1-9]\]\s*", "", b[2]).split() for b in baris]
    tulis = [(n, k) for n, kata in enumerate(per_baris) for k in kata]
    pencocok = difflib.SequenceMatcher(None, [polos(k) for _, k in tulis], [polos(k) for k, _ in terdengar], autojunk=False)
    cocok = {}
    for i, j, banyak in pencocok.get_matching_blocks():
        for d in range(banyak):
            mulai, akhir, _ = baris[tulis[i + d][0]]
            t = int(terdengar[j + d][1] * 1000)
            if mulai - 1500 <= t < akhir + 300:      # kata sama tetapi jauh dari barisnya = kebetulan
                cocok[i + d] = t
    hasil, i = [], 0
    for (mulai, akhir, _), kata in zip(baris, per_baris):
        letak, jalan = [], 0
        for k in kata:
            letak.append(jalan)
            jalan += len(k) + 1
        patokan = [(0, mulai)] + [(letak[n], cocok[i + n]) for n in range(len(kata)) if i + n in cocok] + [(jalan, akhir)]
        sebelum = mulai
        for n, x in enumerate(letak):
            if i + n in cocok:
                t = cocok[i + n]
            else:
                kiri = [p for p in patokan if p[0] <= x][-1]
                kanan = next(p for p in patokan if p[0] > x)
                t = kiri[1] + (kanan[1] - kiri[1]) * (x - kiri[0]) / (kanan[0] - kiri[0])
            sebelum = int(max(sebelum, min(t, akhir - 20)))
            hasil.append(sebelum)
        i += len(kata)
    return hasil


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
    return SimpleNamespace(start=grup[0].start, end=grup[-1].end, text="".join(k.word for k in grup).strip(), words=grup)


def pecah_baris(baris, maks):
    """Untuk hasil yang sudah ada (waktu dalam milidetik). Waktu dibagi sesuai panjang teks."""
    if not maks:
        return [list(b) for b in baris]
    hasil = []
    for mulai, akhir, teks in baris:
        tanda = re.match(r"\[[1-9]\]\s*", teks)   # tanda pembicara diulang di setiap pecahan
        tanda = tanda.group(0) if tanda else ""
        kata = teks[len(tanda):].split()
        n = min(len(kata), math.ceil((akhir - mulai) / (maks * 1000)))
        if n <= 1:
            hasil.append([mulai, akhir, teks])
            continue
        bagian = [" ".join(kata[len(kata) * i // n:len(kata) * (i + 1) // n]) for i in range(n)]
        total = sum(len(b) for b in bagian)
        t = mulai
        for i, b in enumerate(bagian):
            selesai = akhir if i == n - 1 else int(t + (akhir - mulai) * len(b) / total)
            hasil.append([t, selesai, tanda + b])
            t = selesai
    return hasil
