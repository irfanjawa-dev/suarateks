"""Mode logat Timur/NTT: kamus kata dan daftar istilah yang bisa diubah sendiri."""
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
KAMUS = BASE / "kamus.txt"
ISTILAH = BASE / "istilah.txt"
PILIHAN_MODE = BASE / "mode.txt"
KOREKSI = BASE / "koreksi.txt"     # koreksi otomatis yang disetujui pengguna:  tulisan salah = tulisan benar

UMUM = "Indonesia Umum"
BAKU = "Logat Timur/NTT - tulis baku"
ASLI = "Logat Timur/NTT - apa adanya"
MODE = [UMUM, BAKU, ASLI]

KAMUS_AWAL = """# Kamus logat. Satu kata per baris:  kata logat = kata baku
# Baris yang diawali # diabaikan. Tambah atau hapus sesuka Anda, lalu simpan.
sa = saya
beta = saya
su = sudah
pi = pergi
pu = punya
pung = punya
deng = dengan
ju = juga
mo = mau
tau = tahu
sonde = tidak
tra = tidak
trada = tidak ada
kitong = kita
kotong = kita
dorang = mereka
"""

ISTILAH_AWAL = """# Nama orang, tempat, dan lembaga yang sering disebut. Satu per baris.
Kupang
Ende
Manggarai
Nama Orang Contoh
"""


def siapkan():
    """Buat file awal kalau belum ada, tanpa menimpa isian pengguna."""
    for berkas, isi in ((KAMUS, KAMUS_AWAL), (ISTILAH, ISTILAH_AWAL)):
        if not berkas.exists():
            berkas.write_text(isi, encoding="utf-8")


def _baris(berkas):
    siapkan()
    teks = berkas.read_text(encoding="utf-8-sig", errors="replace")
    return [b.strip() for b in teks.splitlines() if b.strip() and not b.strip().startswith("#")]


def urai(baris):
    """Ubah baris 'kata logat = kata baku' menjadi dict."""
    hasil = {}
    for b in baris:
        if "=" in b and not b.strip().startswith("#"):
            lama, baru = (x.strip() for x in b.split("=", 1))
            if lama and baru:
                hasil[lama.lower()] = baru
    return hasil


def kamus():
    return urai(_baris(KAMUS))


def koreksi():
    try:
        return urai(KOREKSI.read_text(encoding="utf-8-sig", errors="replace").splitlines())
    except OSError:
        return {}


def pisah_istilah(baris):
    """Daftar nama milik pengguna web boleh berisi 'salah = benar'. -> (nama, koreksi)"""
    pasangan = urai(baris)
    nama = [b.strip() for b in baris if b.strip() and "=" not in b and not b.strip().startswith("#")]
    return nama + list(pasangan.values()), pasangan


def baca_mode():
    try:
        mode = PILIHAN_MODE.read_text(encoding="utf-8").strip()
    except OSError:
        return UMUM
    return mode if mode in MODE else UMUM


def simpan_mode(mode):
    PILIHAN_MODE.write_text(mode, encoding="utf-8")


def opsi(mode, kata_lain=None, istilah_lain=(), nama_laptop=True):
    """Tambahan untuk Whisper: kata-kata yang perlu diwaspadai saat mendengar.

    Kamus Nama dipakai di semua mode. kata_lain dan istilah_lain: tambahan milik pengguna web.
    nama_laptop=False untuk file dari web, supaya nama pribadi di laptop tidak muncul di hasil orang lain.
    Whisper hanya membaca bagian awal daftar yang panjang, jadi nama terbaru ditaruh paling depan.
    """
    kata = ((_baris(ISTILAH) if nama_laptop else []) + list(istilah_lain))[::-1]
    if mode == ASLI:
        kata += list({**kamus(), **(kata_lain or {})})
    return {"hotwords": ", ".join(dict.fromkeys(kata))} if kata else {}


def olah(teks, mode, kata_lain=None, koreksi_lain=None, nama_laptop=True):
    """Terapkan koreksi otomatis (semua mode), lalu pada mode tulis baku ganti kata logat."""
    teks = ganti_utuh(teks, {**(koreksi() if nama_laptop else {}), **(koreksi_lain or {})})
    if mode != BAKU:
        return teks
    return ganti_utuh(teks, {**kamus(), **(kata_lain or {})})


def ganti_utuh(teks, daftar):
    """Ganti hanya kata atau rangkaian kata yang utuh."""
    if not daftar:
        return teks
    pola = r"(?<![\w-])(" + "|".join(re.escape(k) for k in sorted(daftar, key=len, reverse=True)) + r")(?![\w-])"

    def ganti(m):
        asal = m.group(1)
        baru = daftar[asal.lower()]
        return baru[:1].upper() + baru[1:] if asal[:1].isupper() else baru

    return re.sub(pola, ganti, teks, flags=re.IGNORECASE)
