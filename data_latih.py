"""Mengumpulkan pasangan suara + teks yang sudah dipastikan benar, untuk melatih model nanti."""
import hashlib
import json
import subprocess
from pathlib import Path

FOLDER = Path(__file__).resolve().parent / "Data latih"


def baca():
    try:
        return json.loads((FOLDER / "daftar.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    # file rusak sengaja dibiarkan menimbulkan error, supaya data tidak tertimpa daftar kosong


def kunci(media, mulai, akhir):
    return hashlib.sha1(f"{str(Path(media).resolve()).lower()}|{int(mulai)}|{int(akhir)}".encode()).hexdigest()[:16]


def tambah(media, mulai, akhir, teks, mode):
    """Waktu dalam milidetik. Menandai baris yang sama dua kali hanya memperbarui teksnya."""
    daftar = baca()
    k = kunci(media, mulai, akhir)
    (FOLDER / "suara").mkdir(parents=True, exist_ok=True)
    suara = FOLDER / "suara" / f"{k}.wav"
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-ss", f"{mulai / 1000:.3f}", "-t", f"{(akhir - mulai) / 1000:.3f}",
         "-i", str(media), "-vn", "-ac", "1", "-ar", "16000", str(suara)],
        capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError(r.stderr[-400:] or "ffmpeg gagal")
    daftar[k] = {"suara": f"suara/{suara.name}", "teks": teks, "detik": round((akhir - mulai) / 1000, 2),
                 "sumber": Path(media).name, "mulai_ms": int(mulai), "mode": mode}
    sementara = FOLDER / "daftar.tmp"
    sementara.write_text(json.dumps(daftar, ensure_ascii=False, indent=1), encoding="utf-8")
    sementara.replace(FOLDER / "daftar.json")


def total_menit():
    return sum(d["detik"] for d in baca().values()) / 60
