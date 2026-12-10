"""Kamus Nama: mengenali nama orang, tempat, dan lembaga dari perbaikan teks pengguna.

Nama yang disetujui masuk istilah.txt, lalu dipakai Whisper saat mentranskrip rekaman berikutnya.
Versi web (index.html, fungsi calonNama) memakai aturan yang sama.
"""
import difflib
import re
from pathlib import Path

import dialek

ABAIKAN = Path(__file__).resolve().parent / "nama_abaikan.txt"   # yang sudah pernah tidak dicentang
# kata biasa yang sering berhuruf besar karena ada di awal kalimat
UMUM = set("""ada adalah agar akan aku anda apa atau bagaimana bahwa baik banyak baru begitu belum berapa
bila bisa boleh bukan dalam dan dari dengan di dia dulu enam ini itu iya jadi jangan jika juga kalau kali
kami kamu karena ke kemudian kenapa ketika kita lagi lalu lebih maka mana masih mau mereka mungkin nah
oh oke pada pak pokoknya saat saja sama sampai sangat saya sebagai sebelum sekarang selama semua sudah
supaya tadi tapi tetapi terus tidak tiba-tiba untuk waktu yang ya""".split())


def pecah(baris):
    """Daftar (kata tanpa tanda baca, apakah diikuti tanda baca) dari daftar teks baris."""
    hasil = []
    for teks in baris:
        for mentah in re.sub(r"^\[[1-9]\]\s*", "", teks).split():
            kata = re.sub(r"^\W+|\W+$", "", mentah)
            if kata:
                hasil.append((kata, not mentah.endswith(kata)))
    return hasil


def kata_biasa(baris):
    """Kata yang pernah ditulis dengan huruf kecil semua: itu kata biasa, bukan nama."""
    return UMUM | {k for k, _ in pecah(baris) if k.islower()}


def calon(sebelum, sesudah, biasa):
    """Nama yang baru dibetulkan: [(nama, tulisan sebelumnya)]. sebelum/sesudah = daftar teks baris."""
    a, b = pecah(sebelum), pecah(sesudah)
    pencocok = difflib.SequenceMatcher(None, [k.lower() for k, _ in a], [k.lower() for k, _ in b], autojunk=False)
    hasil = []
    for jenis, i1, i2, j1, j2 in pencocok.get_opcodes():
        if jenis not in ("replace", "insert") or j2 - j1 > 6:
            continue
        rangkaian = [[]]
        for kata, putus in b[j1:j2]:
            if kata[0].isupper():
                rangkaian[-1].append(kata)
            if putus or not kata[0].isupper():
                rangkaian.append([])
        for r in rangkaian:
            while r and r[0].lower() in UMUM:
                r = r[1:]
            while r and r[-1].lower() in UMUM:
                r = r[:-1]
            nama = " ".join(r)
            if 3 <= len(nama) <= 60 and len(r) <= 4 and any(k.lower() not in biasa for k in r):
                hasil.append((nama, " ".join(k for k, _ in a[i1:i2])))
    return hasil


def daftar():
    return dialek._baris(dialek.ISTILAH)


def diabaikan():
    try:
        return {x.strip().lower() for x in ABAIKAN.read_text(encoding="utf-8").splitlines() if x.strip()}
    except OSError:
        return set()


def saring(calonnya, lewati_yang_ditolak=True):
    """Buang yang sudah ada di kamus dan yang kembar; urutkan dari yang paling sering."""
    ada = {x.lower() for x in daftar()}
    kata_ada = {k for x in ada for k in x.split()}
    tolak = diabaikan() if lewati_yang_ditolak else set()
    kumpul = {}
    for nama, tadinya in calonnya:
        kunci = nama.lower()
        if kunci in ada or kunci in tolak or all(k in kata_ada for k in kunci.split()):
            continue
        isi = kumpul.setdefault(kunci, [nama, tadinya, 0])
        isi[2] += 1
    return [(n, t) for n, t, _ in sorted(kumpul.values(), key=lambda x: -x[2])]


def tambah(nama_baru):
    """Tambahkan di akhir istilah.txt. Isi lama tidak diubah."""
    dialek.siapkan()
    ada = {x.lower() for x in daftar()}
    baru = [n for n in nama_baru if n.lower() not in ada]
    if baru:
        lama = dialek.ISTILAH.read_text(encoding="utf-8-sig", errors="replace")
        with open(dialek.ISTILAH, "a", encoding="utf-8") as f:
            f.write(("" if lama.endswith("\n") or not lama else "\n") + "\n".join(baru) + "\n")
    return baru


def mirip(a, b):
    return difflib.SequenceMatcher(None, a.lower().replace(" ", ""), b.lower().replace(" ", ""), autojunk=False).ratio()


def pasangan(calonnya, lewati_yang_ditolak=True):
    """Calon koreksi otomatis [(salah, benar)] dari hasil calon().

    Dibuang: yang hanya beda huruf besar, kata biasa, terlalu pendek, atau tidak mirip
    (itu penggantian isi kalimat, bukan salah dengar).
    """
    sudah = dialek.koreksi()
    nama_ada = {x.lower() for x in daftar()}
    tolak = diabaikan() if lewati_yang_ditolak else set()
    kumpul = {}
    for benar, salah in calonnya:
        k, kata = salah.lower(), salah.lower().split()
        if (not kata or k == benar.lower() or k in sudah or k in nama_ada or "=" in salah
                or len(k.replace(" ", "")) < 4 or k.replace(" ", "").isdigit() or len(kata) > len(benar.split()) + 1
                or all(x in UMUM for x in kata) or mirip(salah, benar) < 0.55
                or f"{k} = {benar.lower()}" in tolak):
            continue
        isi = kumpul.setdefault(k, [salah, benar, 0])
        isi[2] += 1
    return [(s, b) for s, b, _ in sorted(kumpul.values(), key=lambda x: -x[2])]


def ragu(salah, teks_benar):
    """Apakah tulisan 'salah' mungkin sebenarnya benar.

    Ya bila berhuruf kecil semua atau tiap katanya pernah ditulis kecil (kata biasa: lelah, profesi),
    atau masih dipakai di teks yang sudah diperiksa.
    """
    biasa = UMUM | set(re.findall(r"[a-z][a-z-]*", teks_benar))
    return (salah.islower() or all(x in biasa for x in salah.lower().split())
            or bool(re.search(rf"(?<!\w){re.escape(salah)}(?!\w)", teks_benar, re.I)))


def tambah_koreksi(pasang):
    """Tambahkan 'salah = benar' di akhir koreksi.txt."""
    sudah = dialek.koreksi()
    baru = [(s, b) for s, b in pasang if s.lower() not in sudah]
    if baru:
        awal = "" if dialek.KOREKSI.exists() else "# Koreksi otomatis:  tulisan salah = tulisan benar. Hapus baris yang tidak diinginkan.\n"
        lama = "" if awal else dialek.KOREKSI.read_text(encoding="utf-8-sig", errors="replace")
        with open(dialek.KOREKSI, "a", encoding="utf-8") as f:
            f.write(awal + ("" if not lama or lama.endswith("\n") else "\n") + "".join(f"{s} = {b}\n" for s, b in baru))
    return baru


def abaikan(nama_ditolak):
    if nama_ditolak:
        with open(ABAIKAN, "a", encoding="utf-8") as f:
            f.write("\n".join(nama_ditolak) + "\n")
