"""Transkrip audio/video ke teks. Pakai: python transkrip.py file1 [file2 ...]"""
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
NVIDIA = BASE / "venv" / "Lib" / "site-packages" / "nvidia"
for dll_dir in NVIDIA.glob("*/bin"):
    os.environ["PATH"] = str(dll_dir) + os.pathsep + os.environ["PATH"]

from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

from dialek import baca_mode, olah, opsi
from batas import baca_maks, pecah_kata, tepatkan

MODEL = "large-v3-turbo"


def waktu(detik):
    ms = int(round(detik * 1000))
    jam, ms = divmod(ms, 3_600_000)
    menit, ms = divmod(ms, 60_000)
    dtk, ms = divmod(ms, 1000)
    return f"{jam:02}:{menit:02}:{dtk:02},{ms:03}"


def muat_model():
    opsi = {"download_root": str(BASE / "models")}
    try:
        model = WhisperModel(MODEL, device="cuda", compute_type="int8_float16", **opsi)
        print("Memakai GPU")
    except Exception as e:
        print(f"GPU gagal ({e}), memakai CPU (lebih lambat)")
        model = WhisperModel(MODEL, device="cpu", compute_type="int8", **opsi)
    return model


def main():
    files = [Path(f) for f in sys.argv[1:]]
    if not files:
        print("Seret file audio/video ke atas Transkrip.bat")
        return
    model = muat_model()
    for f in files:
        if not f.is_file():
            print(f"File tidak ditemukan: {f}")
            continue
        print(f"\nMemproses: {f.name}")
        suara = decode_audio(str(f))
        segments, _ = model.transcribe(suara, language="id", vad_filter=True, condition_on_previous_text=False, word_timestamps=True, **opsi(baca_mode()))
        segments = pecah_kata(tepatkan(segments, suara), baca_maks())
        baris, kata = [], []
        for i, s in enumerate(segments, 1):
            kata += [w.start * 1000 for w in s.words or []]
            isi = olah(s.text.strip(), baca_mode())
            print(isi)
            baris.append([s.start * 1000, s.end * 1000, isi])
        from editor import simpan_kata, simpan_semua
        folder = simpan_semua(f, baris, transkrip_baru=True)
        simpan_kata(f, kata)
        print(f"\nSelesai. Hasil: {folder}")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    main()
