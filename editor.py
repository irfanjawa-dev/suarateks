"""Dengar & Perbaiki: putar rekaman sambil membetulkan teksnya."""
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import unicodedata
import tkinter as tk
import wave
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from batas import PILIHAN, baca_maks, pecah_baris, simpan_maks
import data_latih
import dialek
import nama
import pembicara
from batas import selaraskan, tepatkan
from dialek import baca_mode
from gaya import pasang, warnai
from potong import ada_gambar, gabung, potong_audio, potong_video, sesuaikan


def mci(perintah):
    """Pemutar audio bawaan Windows."""
    hasil = ctypes.create_unicode_buffer(128)
    kode = ctypes.windll.winmm.mciSendStringW(perintah, hasil, 127, 0)
    if kode:
        pesan = ctypes.create_unicode_buffer(200)
        ctypes.windll.winmm.mciGetErrorStringW(kode, pesan, 199)
        raise RuntimeError(pesan.value)
    return hasil.value


def ke_wav(sumber, tujuan):
    """Ambil suara dari audio/video menjadi WAV supaya bisa diputar."""
    import av
    with av.open(str(sumber)) as masuk, wave.open(str(tujuan), "wb") as keluar:
        keluar.setnchannels(1)
        keluar.setsampwidth(2)
        keluar.setframerate(22050)
        ubah = av.AudioResampler(format="s16", layout="mono", rate=22050)
        for frame in masuk.decode(audio=0):
            for f in ubah.resample(frame):
                keluar.writeframes(f.to_ndarray().tobytes())


def waktu_srt(ms):
    jam, ms = divmod(int(ms), 3_600_000)
    menit, ms = divmod(ms, 60_000)
    dtk, ms = divmod(ms, 1000)
    return f"{jam:02}:{menit:02}:{dtk:02},{ms:03}"


def jam_pendek(ms):
    menit, dtk = divmod(int(ms) // 1000, 60)
    return f"{menit:02}:{dtk:02}"


def baca_srt(path):
    baris = []
    for blok in re.split(r"\n\s*\n", path.read_text(encoding="utf-8-sig").strip()):
        isi = blok.splitlines()
        for i, l in enumerate(isi):
            m = re.match(r"(\d+):(\d+):(\d+),(\d+) --> (\d+):(\d+):(\d+),(\d+)", l)
            if m:
                a = [int(x) for x in m.groups()]
                mulai = ((a[0] * 60 + a[1]) * 60 + a[2]) * 1000 + a[3]
                akhir = ((a[4] * 60 + a[5]) * 60 + a[6]) * 1000 + a[7]
                baris.append([mulai, akhir, " ".join(isi[i + 1:]).strip()])
                break
    return baris


def tulis_srt(path, baris):
    path.write_text("\n".join(
        f"{i}\n{waktu_srt(a)} --> {waktu_srt(b)}\n{t}\n" for i, (a, b, t) in enumerate(baris, 1)),
        encoding="utf-8")


def pecah_subtitle(baris, lebar=42):
    """Kalimat panjang dipecah jadi maksimal 2 baris per tampilan; waktunya dibagi sesuai panjang teks."""
    hasil = []
    for mulai, akhir, teks in baris:
        potongan = textwrap.wrap(teks, lebar)
        grup = ["\n".join(potongan[i:i + 2]) for i in range(0, len(potongan), 2)]
        total = sum(len(g) for g in grup)
        t = mulai
        for g in grup:
            selesai = t + (akhir - mulai) * len(g) / total
            hasil.append([t, selesai, g])
            t = selesai
    return hasil


HASIL = Path(__file__).resolve().parent / "Hasil"


def folder_hasil(media):
    """Hasil/<folder asal>/<nama rekaman>. Rekaman lain yang bernama sama mendapat folder bernomor."""
    media = Path(media).resolve()
    induk = HASIL / (media.parent.name or "Lainnya")
    nomor = 1
    while True:
        folder = induk / (media.stem if nomor == 1 else f"{media.stem} ({nomor})")
        tanda = folder / "Arsip" / "sumber.txt"
        if not tanda.exists() or tanda.read_text(encoding="utf-8").lower() == str(media).lower():
            return folder
        nomor += 1


def asing(c):
    return c.isalpha() and not unicodedata.name(c, "").startswith(("LATIN", "FEMININE", "MASCULINE"))


def bersihkan(baris):
    """Buang karakter rusak, dan huruf asing yang terselip di rekaman berhuruf Latin."""
    huruf = [c for b in baris for c in b[2] if c.isalpha()]
    latin = sum(not asing(c) for c in huruf) > len(huruf) * 0.9
    hasil = []
    for a, b, teks in baris:
        baru = "".join(c for c in teks if c != "�" and not (latin and asing(c)))
        if baru != teks:
            baru = " ".join(baru.split())
            if not any(c.isalnum() for c in baru):
                continue
        hasil.append([a, b, baru])
    return hasil


def simpan_semua(media, baris, transkrip_baru=False):
    folder = folder_hasil(media)
    arsip = folder / "Arsip"
    arsip.mkdir(parents=True, exist_ok=True)
    (arsip / "sumber.txt").write_text(str(Path(media).resolve()), encoding="utf-8")
    kerja = arsip / "kerja.srt"
    if transkrip_baru:
        baris = bersihkan(baris)
    isi = [b for b in baris if b[2].strip()]
    if transkrip_baru:
        # transkrip ulang tidak boleh menghapus perbaikan lama tanpa cadangan
        if kerja.exists():
            n = 1
            while (arsip / f"sebelum transkrip ulang {n}.srt").exists():
                n += 1
            shutil.copy(kerja, arsip / f"sebelum transkrip ulang {n}.srt")
        tulis_srt(arsip / "transkrip asli.srt", isi)
    tulis_srt(kerja, isi)
    tulis_srt(folder / f"{folder.name} - subtitle.srt", pecah_subtitle(isi))
    # dua pembicara atau lebih: satu file subtitle per orang, untuk dipasang di jalur terpisah di Premiere/CapCut
    orang = pembicara.per_pembicara(isi)
    for n in range(1, 10):
        berkas = folder / f"{folder.name} - subtitle pembicara {n}.srt"
        if n in orang:
            tulis_srt(berkas, pecah_subtitle(orang[n]))
        else:
            berkas.unlink(missing_ok=True)
    (folder / f"{folder.name} - naskah.txt").write_text(
        "\n".join(t for _, _, t in isi), encoding="utf-8")
    (folder / f"{folder.name} - naskah waktu.txt").write_text(
        "\n".join(f"[{jam_pendek(a)}] {t}" for a, _, t in isi), encoding="utf-8")
    return folder


def baca_tujuan(media):
    """Folder lain pilihan pengguna untuk rekaman ini. None = belum pernah ditanya, "" = folder bawaan saja."""
    try:
        return (folder_hasil(media) / "Arsip" / "tujuan.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return None


def simpan_tujuan(media, tujuan):
    arsip = folder_hasil(media) / "Arsip"
    arsip.mkdir(parents=True, exist_ok=True)
    (arsip / "tujuan.txt").write_text(tujuan, encoding="utf-8")


def salin_hasil(media):
    """Salin subtitle dan naskah ke folder pilihan. Mengembalikan folder itu, atau "" bila tidak dipilih."""
    tujuan = baca_tujuan(media)
    if not tujuan:
        return ""
    folder = folder_hasil(media)
    Path(tujuan).mkdir(parents=True, exist_ok=True)
    akhiran = ["subtitle.srt", "naskah.txt", "naskah waktu.txt"] + [f"subtitle pembicara {n}.srt" for n in range(1, 10)]
    for a in akhiran:
        berkas = f"{folder.name} - {a}"
        if (folder / berkas).exists():
            shutil.copy(folder / berkas, Path(tujuan) / berkas)
        elif "pembicara" in a:   # pembicaranya sudah tidak ada: buang salinan lamanya
            (Path(tujuan) / berkas).unlink(missing_ok=True)
    return tujuan


def simpan_kata(media, kata):
    """Waktu mulai tiap kata (milidetik), untuk sorotan per kata saat rekaman diputar."""
    arsip = folder_hasil(media) / "Arsip"
    arsip.mkdir(parents=True, exist_ok=True)
    (arsip / "kata.json").write_text(json.dumps([int(k) for k in kata]), encoding="utf-8")


def baca_kata(media):
    try:
        return json.loads((folder_hasil(media) / "Arsip" / "kata.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


MODEL = []     # model Whisper, dipakai bersama dengan aplikasi utama supaya hanya dimuat sekali


def model_whisper():
    if not MODEL:
        from transkrip import muat_model
        MODEL.append(muat_model())
    return MODEL[0]


def dengar_waktu_kata(media, baris):
    """Dengarkan ulang rekaman hanya untuk mencatat kapan tiap kata diucapkan."""
    from faster_whisper.audio import decode_audio
    suara = decode_audio(str(media))
    segmen = model_whisper().transcribe(suara, vad_filter=True, condition_on_previous_text=False, word_timestamps=True)[0]
    return selaraskan(baris, [(k.word, k.start) for s in tepatkan(segmen, suara) for k in s.words or []])


def kata_ke(kata, jumlah, mulai, akhir, kini, panjang):
    """Nomor kata yang sedang terdengar di satu baris; None bila kata pertamanya belum diucapkan.

    Memakai waktu kata dari Whisper bila ada (tetap cocok walau teksnya sudah diperbaiki sedikit);
    rekaman lama tanpa data itu diperkirakan dari panjang tiap kata.
    """
    di_baris = [k for k in kata if mulai - 50 <= k < akhir - 10]
    if di_baris:
        lewat = sum(k <= kini for k in di_baris)
        return min(jumlah - 1, (lewat - 1) * jumlah // len(di_baris)) if lewat else None
    if kini < mulai:
        return None
    porsi = (kini - mulai) / max(1, akhir - mulai) * sum(panjang)
    jalan = 0
    for i, p in enumerate(panjang):
        jalan += p
        if porsi < jalan:
            return i
    return jumlah - 1


def cari_baris(baris, kata, kini, arah):
    """Nomor baris yang memuat kata (huruf besar/kecil sama saja) dan baris yang harus dibuka.

    arah 1 = berikutnya, -1 = sebelumnya, 0 = mulai dari baris yang sedang dibuka. Sampai ujung, berputar.
    """
    kata = kata.lower()
    ketemu = [i for i, b in enumerate(baris) if kata in b[2].lower()]
    if not ketemu:
        return ketemu, None
    kini = kini or 0
    if arah < 0:
        return ketemu, next((i for i in reversed(ketemu) if i < kini), ketemu[-1])
    return ketemu, next((i for i in ketemu if i >= kini + arah), ketemu[0])


class Editor:
    def __init__(self, win, induk=None):
        self.win = win
        self.induk = induk     # EditorBanyak bila menjadi salah satu tab file
        self.jam = None
        self.jam_kata = None
        self.kata = []         # waktu mulai tiap kata
        self.media = None
        self.baris = []
        self.aktif = None
        self.berubah = False
        self.sampai = 0
        self.wav = Path(tempfile.gettempdir()) / f"whisper_putar_{id(self)}.wav"
        self.alias = f"w{id(self)}"
        self.terbuka = False
        self.satu = None        # baris yang sedang/terakhir diputar lewat "Putar baris ini"
        self.boleh_geser = False
        self.laju = 1.0        # 0.75 saat putar lambat
        self.wav_lambat = Path(tempfile.gettempdir()) / f"whisper_lambat_{id(self)}.wav"
        self.ikuti = False    # sorotan mengikuti suara saat "Putar terus"
        self.menggeser = False

        self.mundur = []   # riwayat: [nomor baris, teks lama, teks baru, masih bisa digabung]
        self.maju = []
        self.tersimpan = []
        # bisa dipasang sebagai tab di aplikasi utama, atau berdiri sendiri
        self.mandiri = win is win.winfo_toplevel()
        if self.mandiri:
            win.title("Dengar & Perbaiki")
            win.geometry("860x600")
            win.minsize(700, 450)

        atas = ttk.Frame(win, padding=8)
        atas.pack(fill="x")
        ttk.Button(atas, text="Buka Rekaman", command=self.pilih).pack(side="left")
        if induk:
            ttk.Button(atas, text="✕ Tutup file", command=lambda: induk.tutup_tab(self)).pack(side="left", padx=(6, 0))
        self.judul = ttk.Label(atas, text="Belum ada rekaman")
        self.judul.pack(side="left", padx=10)
        ttk.Button(atas, text="Pecah baris panjang", command=self.pecah_panjang).pack(side="right")
        self.batas = ttk.Combobox(atas, values=list(PILIHAN), state="readonly", width=12, postcommand=self.segarkan_batas)
        self.segarkan_batas()
        self.batas.bind("<<ComboboxSelected>>", lambda e: simpan_maks(PILIHAN[self.batas.get()]))
        self.batas.bind("<Map>", lambda e: self.segarkan_batas())
        self.batas.pack(side="right", padx=6)
        ttk.Label(atas, text="Maks. per baris:").pack(side="right")

        bawah = ttk.Frame(win, padding=8)
        bawah.pack(side="bottom", fill="x")
        ttk.Button(bawah, text="💾 Simpan (Ctrl+S)", command=self.simpan).pack(side="left")
        self.btn_undo = ttk.Button(bawah, text="↶ Undo (Ctrl+Z)", command=self.undo, state="disabled")
        self.btn_undo.pack(side="left", padx=(6, 0))
        self.btn_redo = ttk.Button(bawah, text="↷ Redo (Ctrl+Y)", command=self.redo, state="disabled")
        self.btn_redo.pack(side="left", padx=(6, 0))
        ttk.Button(bawah, text="Buka Folder Hasil", command=self.buka_folder).pack(side="left", padx=6)
        self.btn_sinkron = ttk.Button(bawah, text="🎯 Sinkronkan kata", command=self.sinkronkan)
        self.btn_sinkron.pack(side="left")
        ttk.Button(bawah, text="📖 Kamus Nama", command=self.panen_nama).pack(side="left", padx=(6, 0))
        self.jendela_nama = None
        self.status = ttk.Label(bawah, text="")
        self.status.pack(side="left", padx=6)

        tombol = ttk.Frame(win, padding=(8, 4))
        tombol.pack(side="bottom", fill="x")
        for teks, aksi in (("▶ Putar baris ini", self.putar_baris), ("▶ Putar terus", self.putar_terus),
                           ("⏯ Lanjutkan", self.jeda_lanjut), ("⏪ 3 detik", lambda: self.geser(-3000)),
                           ("3 detik ⏩", lambda: self.geser(3000))):
            btn = ttk.Button(tombol, text=teks, command=aksi)
            btn.pack(side="left", padx=(0, 6))
            if aksi == self.jeda_lanjut:
                self.btn_jeda = btn
                btn.config(width=13)
        self.posisi = ttk.Label(tombol, text="00:00")
        self.posisi.pack(side="right")
        self.lambat = tk.BooleanVar(win, value=False)
        ttk.Checkbutton(tombol, text="Lambat 0,75×", variable=self.lambat, command=self.ubah_laju).pack(side="right", padx=8)

        # pemotongan audio
        self.potongan = []
        self.memotong = False
        self.awal = self.akhir = None
        self.panjang = 0
        potong = ttk.LabelFrame(win, text="Potong audio (rekaman asli tidak diubah)", padding=4)
        potong.pack(side="bottom", fill="x", padx=8)
        deret1 = ttk.Frame(potong)
        deret1.pack(fill="x")
        deret2 = ttk.Frame(potong)
        deret2.pack(fill="x", pady=(4, 0))
        for deret, teks, aksi in ((deret1, "[ Tandai awal", self.tandai_awal), (deret1, "Tandai akhir ]", self.tandai_akhir),
                                  (deret1, "▶ Dengar bagian", self.dengar_bagian), (deret1, "✂ Buang bagian", self.buang_bagian),
                                  (deret1, "✂ Buang depan sampai sini", self.buang_depan),
                                  (deret2, "Batalkan potongan terakhir", self.batal_potong),
                                  (deret2, "💾 Simpan audio", self.simpan_potongan),
                                  (deret2, "🎬 Simpan video MP4", lambda: self.simpan_potongan(video=True))):
            ttk.Button(deret, text=teks, command=aksi).pack(side="left", padx=(0, 6))
        self.info_potong = ttk.Label(deret2, text="")
        self.info_potong.pack(side="left")

        # garis waktu yang bisa diklik dan digeser
        garis = ttk.Frame(win, padding=(8, 2))
        garis.pack(side="bottom", fill="x")
        self.lama = ttk.Label(garis, text="00:00 / 00:00", width=13)
        self.lama.pack(side="right")
        self.diseret = False
        self.geseran = ttk.Scale(garis, from_=0, to=1)
        self.geseran.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.geseran.bind("<Button-1>", self.seret)
        self.geseran.bind("<B1-Motion>", self.seret)
        self.geseran.bind("<ButtonRelease-1>", self.lompat)

        ttk.Label(win, padding=(8, 0),
                  text="Betulkan di kotak ini. Enter = lanjut ke baris berikutnya, F5 = ulangi suara.").pack(side="bottom", anchor="w")
        self.kotak = tk.Text(win, height=3, wrap="word", font=("Segoe UI", 13))
        self.kotak.pack(side="bottom", fill="x", padx=8)
        # blok hijau terang berhuruf gelap: terbaca di latar putih maupun hitam
        self.kotak.tag_configure("kata", background="#4ade80", foreground="#052e16")
        self.kotak.tag_raise("sel")

        # cari kata; bila ada beberapa tab file, kata yang dicari sama untuk semuanya
        self.kotak.tag_configure("cari", background="#fde047", foreground="#111111")
        self.kotak.tag_raise("kata")
        self.kotak.tag_raise("sel")
        deret_cari = ttk.Frame(win, padding=(8, 0, 8, 6))
        deret_cari.pack(fill="x")
        ttk.Button(deret_cari, text="📁 Folder simpan", command=self.ganti_tujuan).pack(side="right")
        self.jendela_tujuan = None
        ttk.Label(deret_cari, text="🔍 Cari (Ctrl+F):").pack(side="left")
        self.dicari = induk.dicari if induk else tk.StringVar(win)
        self.isian_cari = ttk.Entry(deret_cari, textvariable=self.dicari, width=28)
        self.isian_cari.pack(side="left", padx=6)
        ttk.Button(deret_cari, text="▲ Sebelumnya", command=lambda: self.cari_kata(-1)).pack(side="left")
        ttk.Button(deret_cari, text="▼ Berikutnya", command=lambda: self.cari_kata(1)).pack(side="left", padx=6)
        self.hasil_cari = ttk.Label(deret_cari, text="")
        self.hasil_cari.pack(side="left")
        # hanya tab yang sedang dibuka yang ikut bergerak saat kata diketik
        self.jejak_cari = self.dicari.trace_add(
            "write", lambda *_: (self.induk is None or self.induk.aktif() is self) and self.cari_kata(0))
        self.isian_cari.bind("<Return>", lambda e: self.cari_kata(1) or "break")
        self.isian_cari.bind("<Shift-Return>", lambda e: self.cari_kata(-1) or "break")
        self.isian_cari.bind("<Escape>", lambda e: self.dicari.set(""))

        # gabung baris
        self.memilih = False
        self.dipilih = None   # (baris pertama, baris terakhir); selalu berurutan
        self.deret_gabung = ttk.Frame(win, padding=(8, 0, 8, 6))
        self.deret_gabung.pack(fill="x")
        self.btn_mode = ttk.Button(self.deret_gabung, text="☐ Gabung Baris", command=self.mode_gabung)
        self.btn_mode.pack(side="left")
        ttk.Button(self.deret_gabung, text="↵ Pisah Baris (Ctrl+Enter)", command=self.pisah).pack(side="left", padx=(0, 6))
        self.btn_mode.pack_forget()
        self.btn_mode.pack(side="left")
        self.btn_gabung = ttk.Button(self.deret_gabung, text="✔ Gabungkan", command=self.gabungkan, state="disabled")
        self.btn_batal = ttk.Button(self.deret_gabung, text="Batal", command=self.mode_gabung)
        self.petunjuk = ttk.Label(self.deret_gabung, text="")
        self.total = ttk.Label(self.deret_gabung, text="")
        self.total.pack(side="right")
        ttk.Button(self.deret_gabung, text="✓ Sudah benar (F8)", command=self.sudah_benar).pack(side="right", padx=8)
        ttk.Button(self.deret_gabung, text="👤 Ganti pembicara (F6)", command=self.ganti_pembicara).pack(side="right")
        self.tampil_total()

        tengah = ttk.Frame(win, padding=(8, 0))
        tengah.pack(fill="both", expand=True)
        self.tabel = ttk.Treeview(tengah, columns=("pilih", "waktu", "teks"),
                                  displaycolumns=("waktu", "teks"), show="headings", selectmode="browse")
        self.tabel.heading("pilih", text="Pilih")
        self.tabel.column("pilih", width=50, stretch=False, anchor="center")
        for n, latar in enumerate(("#e3f0ff", "#fff0d9", "#e5f6e3", "#f6e5f4"), 1):
            self.tabel.tag_configure(f"orang{n}", background=latar, foreground="#111111")
        self.tabel.tag_configure("dicentang", background="#d6e8ff")
        self.tabel.heading("waktu", text="Waktu")
        self.tabel.heading("teks", text="Teks")
        self.tabel.column("waktu", width=70, stretch=False)
        self.tabel.column("teks", width=700)
        geser = ttk.Scrollbar(tengah, command=self.tabel.yview)
        self.tabel.config(yscrollcommand=geser.set)
        geser.pack(side="right", fill="y")
        self.tabel.pack(fill="both", expand=True)

        self.tabel.bind("<<TreeviewSelect>>", self.pindah)
        self.tabel.bind("<Double-1>", lambda e: self.putar_baris())
        self.kotak.bind("<KeyRelease>", lambda e: self.catat())
        self.kotak.bind("<Return>", self.lanjut)
        # klik atau mengetik = pengguna ambil alih, sorotan berhenti mengikuti
        self.tabel.bind("<Button-1>", self.klik_tabel, add="+")
        self.kotak.bind("<Button-1>", self.lepas, add="+")
        self.tabel.bind("<MouseWheel>", self.lepas, add="+")
        self.kotak.bind("<Key>", self.lepas, add="+")
        atas_sendiri = win.winfo_toplevel()
        for tombol_cepat, aksi in (("<F5>", self.putar_baris), ("<Control-s>", self.simpan),
                                   ("<Control-z>", self.undo), ("<F8>", self.sudah_benar), ("<F6>", self.ganti_pembicara), ("<Control-Return>", self.pisah), ("<Control-y>", self.redo), ("<Control-f>", self.ke_cari)):
            def jalankan(_, aksi=aksi):
                if self.win.winfo_exists() and self.win.winfo_ismapped():
                    aksi()
                    return "break"
            atas_sendiri.bind(tombol_cepat, jalankan, add="+")
            self.kotak.bind(tombol_cepat, jalankan)
        if self.mandiri:
            win.protocol("WM_DELETE_WINDOW", self.tutup)
        self.detak()
        self.sorot_kata()

    def sinkronkan(self):
        """Supaya blok hijau pas dengan suara. Teks, baris gabungan, dan waktu subtitle tidak diubah."""
        if not self.media or self.memotong:
            return
        self.catat()
        media, baris, waktu = self.media, [list(b) for b in self.baris], []
        self.btn_sinkron.config(state="disabled")
        self.status.config(text="Mendengarkan ulang rekaman, tunggu...")
        try:
            self.jalankan_menunggu(lambda: waktu.extend(dengar_waktu_kata(media, baris)))
            simpan_kata(media, waktu)
            self.kata = waktu
            self.status.config(text="✓ Kata sudah sinkron" + (" (teks belum disimpan)" if self.berubah else ""))
        except Exception as e:
            self.status.config(text="")
            messagebox.showerror("Gagal menyinkronkan", str(e), parent=self.win)
        finally:
            self.btn_sinkron.config(state="normal")

    def sorot_kata(self):
        """Blok hijau pindah dari kata ke kata mengikuti suara, juga saat garis waktu ditarik."""
        self.kotak.tag_remove("kata", "1.0", "end")
        putar = self.sedang_putar()
        kini = int(self.geseran.get()) if self.diseret else self.sekarang()
        if self.ikuti and putar and not self.diseret:
            self.sorot(kini)      # pindah baris tepat waktu, tidak menunggu detak 200 ms
        if self.aktif is not None and self.aktif < len(self.baris) and (putar or self.diseret):
            mulai, akhir, _ = self.baris[self.aktif]
            teks = self.kotak.get("1.0", "end-1c")
            awal = len(teks) - len(pembicara.pisahkan(teks)[1])   # tanda pembicara tidak diucapkan
            posisi = [(m.start(), m.end()) for m in re.finditer(r"\S+", teks) if m.start() >= awal]
            n = kata_ke(self.kata, len(posisi), mulai, akhir, kini, [z - y for y, z in posisi]) if posisi and kini <= akhir + 400 else None
            if n is not None:
                a, b = posisi[n]
                self.kotak.tag_add("kata", f"1.0+{a}c", f"1.0+{b}c")
                self.kotak.see(f"1.0+{a}c")
        self.jam_kata = self.win.after(40, self.sorot_kata)

    def pilih(self):
        paths = filedialog.askopenfilenames(
            parent=self.win, title="Pilih rekaman yang sudah ditranskrip (boleh beberapa)",
            filetypes=[("Audio/Video", "*.mp3 *.wav *.m4a *.ogg *.opus *.flac *.aac *.mp4 *.mkv *.mov *.webm")])
        for path in paths:
            (self.induk or self).buka(Path(path))

    def buka(self, media):
        if self.memotong or not self.boleh_buang():
            return
        calon = [folder_hasil(media) / "Arsip" / "kerja.srt",
                 media.parent / "Koreksi" / (media.stem + ".srt"), media.with_name(media.name + ".srt")]
        srt = next((c for c in calon if c.exists()), None)
        if not srt:
            messagebox.showinfo("Belum ada teks", "Transkrip dulu rekaman ini di aplikasi utama.", parent=self.win)
            return
        self.tutup_audio()
        self.judul.config(text="Menyiapkan suara...")
        self.win.update_idletasks()
        try:
            ke_wav(media, self.wav)
            self.wav_lambat.unlink(missing_ok=True)
            self.laju = 1.0
            self.lambat.set(False)
            self.buka_suara(self.wav)
            self.panjang = self.ujung
        except Exception as e:
            messagebox.showerror("Suara tidak bisa dibuka", str(e), parent=self.win)
            return
        if self.memilih:
            self.mode_gabung()
        self.media, self.baris, self.aktif, self.berubah = media, baca_srt(srt), None, False
        self.kata = baca_kata(media)
        self.satu = None
        self.judul.config(text=f"{media.name}  ({len(self.baris)} baris)")
        self.tersimpan = [b[2] for b in self.baris]
        self.mundur.clear()
        self.maju.clear()
        self.perbarui_tombol()
        self.status.config(text="" if self.kata else "Blok kata masih perkiraan: klik Sinkronkan kata")
        self.geseran.config(to=max(1, self.panjang))
        self.potongan, self.awal, self.akhir = [], None, None
        self.info()
        self.isi_tabel()
        self.kotak.delete("1.0", "end")
        if self.baris:
            self.tabel.selection_set("0")

    def segarkan_batas(self):
        self.batas.set(next(k for k, v in PILIHAN.items() if v == baca_maks()))

    def isi_tabel(self):
        self.tabel.delete(*self.tabel.get_children())
        for i, (a, _, t) in enumerate(self.baris):
            self.tabel.insert("", "end", iid=str(i), values=("☐", jam_pendek(a), t), tags=self.warna(i))
        try:
            tersimpan = data_latih.baca()
        except Exception:
            tersimpan = {}
        for i, (a, b, t) in enumerate(self.baris):
            d = tersimpan.get(data_latih.kunci(self.media, a, b)) if self.media and tersimpan else None
            if d and d["teks"] == pembicara.pisahkan(t)[1]:
                self.tandai_benar(i)

    def warna(self, i):
        n = pembicara.pisahkan(self.baris[i][2])[0]
        return (f"orang{(n - 1) % 4 + 1}",) if n else ()

    def ganti_pembicara(self):
        """Baris yang disorot pindah ke pembicara berikutnya: 1, 2, ... lalu tanpa tanda."""
        if not self.media or self.aktif is None:
            return
        self.catat()
        n, isi = pembicara.pisahkan(self.baris[self.aktif][2])
        terbanyak = max([pembicara.pisahkan(b[2])[0] or 0 for b in self.baris] + [2])
        baru = 1 if n is None else (n + 1 if n < terbanyak else None)
        teks = pembicara.tandai(isi, baru)
        self.mundur.append([self.aktif, self.baris[self.aktif][2], teks, False])
        self.maju.clear()
        self.tampilkan(self.aktif, teks)

    def pecah_panjang(self):
        if not self.media:
            return
        maks = PILIHAN[self.batas.get()]
        self.catat()
        baru = pecah_baris(self.baris, maks)
        tambah = len(baru) - len(self.baris)
        if not tambah:
            messagebox.showinfo("Tidak ada yang dipecah", "Tidak ada baris yang bisa dipecah dengan batas ini.", parent=self.win)
            return
        if not messagebox.askyesno("Pecah baris", f"Jumlah baris akan menjadi {len(baru)} (tambah {tambah}). "
                                   "Waktu pecahannya perkiraan, dan riwayat Undo dikosongkan. Lanjutkan?", parent=self.win):
            return
        kerja = folder_hasil(self.media) / "Arsip" / "kerja.srt"
        if kerja.exists():
            n = 1
            while kerja.with_name(f"sebelum dipecah {n}.srt").exists():
                n += 1
            shutil.copy(kerja, kerja.with_name(f"sebelum dipecah {n}.srt"))
        if self.memilih:
            self.mode_gabung()
        self.ikuti = False
        self.baris, self.aktif = baru, None
        self.mundur.clear()
        self.maju.clear()
        self.perbarui_tombol()
        self.kotak.delete("1.0", "end")
        self.isi_tabel()
        self.tabel.selection_set("0")
        self.pindah()
        self.berubah = True
        self.judul.config(text=f"{self.media.name}  ({len(self.baris)} baris)")
        self.status.config(text="Belum disimpan")

    def klik_tabel(self, ev):
        self.lepas()
        if not self.memilih or self.tabel.identify_region(ev.x, ev.y) not in ("cell", "tree"):
            return None
        baris = self.tabel.identify_row(ev.y)
        if baris:
            self.centang(int(baris))
        return "break"

    def centang(self, n):
        """Hanya baris berurutan yang bisa digabung, jadi baris di antaranya ikut tercentang."""
        if self.dipilih is None:
            self.dipilih = (n, n)
        else:
            a, b = self.dipilih
            if n < a or n > b:
                self.dipilih = (min(a, n), max(b, n))
            elif a == b:
                self.dipilih = None
            elif n == a:
                self.dipilih = (a + 1, b)
            else:
                self.dipilih = (a, n - 1)
        self.gambar_centang()

    def gambar_centang(self):
        a, b = self.dipilih or (1, 0)
        for i in range(len(self.baris)):
            ya = a <= i <= b
            self.tabel.set(str(i), "pilih", "☑" if ya else "☐")
            self.tabel.item(str(i), tags=("dicentang",) if ya else self.warna(i))
        jumlah = b - a + 1 if self.dipilih else 0
        self.btn_gabung.config(state="normal" if jumlah >= 2 else "disabled",
                               text=f"✔ Gabungkan {jumlah} baris" if jumlah >= 2 else "✔ Gabungkan")
        if jumlah >= 2:
            lama = (self.baris[b][1] - self.baris[a][0]) / 1000
            self.petunjuk.config(text=f"Hasilnya satu baris sepanjang {lama:.1f} detik")
        else:
            self.petunjuk.config(text="Klik baris pertama, lalu klik baris terakhir")

    def mode_gabung(self):
        if not self.media:
            return
        self.catat()
        self.memilih = not self.memilih
        self.dipilih = None
        if self.memilih:
            self.tabel.config(displaycolumns=("pilih", "waktu", "teks"))
            self.btn_mode.pack_forget()
            self.btn_gabung.pack(side="left")
            self.btn_batal.pack(side="left", padx=6)
            self.petunjuk.pack(side="left")
        else:
            self.tabel.config(displaycolumns=("waktu", "teks"))
            for w in (self.btn_gabung, self.btn_batal, self.petunjuk):
                w.pack_forget()
            self.btn_mode.pack(side="left")
        self.gambar_centang()

    def gabungkan(self):
        if not self.dipilih or self.dipilih[0] == self.dipilih[1]:
            return
        a, b = self.dipilih
        lama = [list(x) for x in self.baris]
        orang = pembicara.pisahkan(lama[a][2])[0]
        teks = pembicara.tandai(" ".join(pembicara.pisahkan(x[2])[1] for x in lama[a:b + 1] if x[2]), orang)
        baru = lama[:a] + [[lama[a][0], lama[b][1], teks]] + lama[b + 1:]
        self.mode_gabung()
        self.mundur.append(["susunan", (lama, a), (baru, a), False])
        self.maju.clear()
        self.pasang_susunan(baru, a)

    def pisah(self):
        """Pecah baris yang dipilih menjadi dua, tepat di posisi kursor pada kotak teks."""
        if not self.media or self.aktif is None:
            return
        self.catat()
        n = self.aktif
        kiri = " ".join(self.kotak.get("1.0", "insert").split())
        kanan = " ".join(self.kotak.get("insert", "end").split())
        if not kiri or not kanan:
            messagebox.showinfo("Taruh kursor dulu", "Klik di kotak teks, tepat di antara dua kata tempat baris akan dipisah.",
                                parent=self.win)
            return
        mulai, akhir, _ = self.baris[n]
        orang = pembicara.pisahkan(kiri)[0]
        if orang and not pembicara.pisahkan(kanan)[0]:
            kanan = pembicara.tandai(kanan, orang)
        posisi = self.sekarang()
        if mulai + 300 < posisi < akhir - 300:
            batas = posisi  # suara sedang berhenti/berjalan di baris ini: pakai titik itu
        else:
            batas = int(mulai + (akhir - mulai) * len(kiri) / (len(kiri) + len(kanan)))
        lama = [list(x) for x in self.baris]
        baru = lama[:n] + [[mulai, batas, kiri], [batas, akhir, kanan]] + lama[n + 1:]
        self.mundur.append(["susunan", (lama, n), (baru, n), False])
        self.maju.clear()
        self.pasang_susunan(baru, n)

    def pasang_susunan(self, baris, n):
        """Dipakai saat menggabung, serta undo/redo penggabungan."""
        if self.memilih:
            self.mode_gabung()
        self.ikuti = False
        self.baris, self.aktif = [list(x) for x in baris], None
        self.kotak.delete("1.0", "end")
        self.isi_tabel()
        self.tabel.selection_set(str(n))
        self.pindah()
        self.tabel.update_idletasks()
        self.tabel.see(str(n))
        self.berubah = [x[2] for x in self.baris] != self.tersimpan
        self.status.config(text="Belum disimpan" if self.berubah else "")
        self.judul.config(text=f"{self.media.name}  ({len(self.baris)} baris)")
        self.perbarui_tombol()

    def pindah(self, _=None):
        pilih = self.tabel.selection()
        if pilih:
            self.aktif = int(pilih[0])
            self.kotak.delete("1.0", "end")
            self.kotak.insert("1.0", self.baris[self.aktif][2])
            self.tandai_cari()
            if self.mundur:
                self.mundur[-1][3] = False

    def ke_cari(self):
        self.isian_cari.focus_set()
        self.isian_cari.select_range(0, "end")

    def cari_kata(self, arah):
        kata = self.dicari.get().strip()
        if not kata:
            self.info_cari()
            return
        self.catat()
        ketemu, n = cari_baris(self.baris, kata, self.aktif, arah)
        if arah and self.induk:
            # hasil di tab ini sudah habis ke arah itu: lanjut ke tab lain yang memuat kata
            kini = self.aktif or 0
            habis = n is None or (n <= kini if arah > 0 else n >= kini)
            if habis and self.induk.cari_di_tab_lain(self, kata, arah):
                return
        if n is None:
            self.info_cari()
        else:
            self.ke_hasil(n)

    def ke_hasil(self, n):
        self.lepas()    # sorotan berhenti mengikuti suara supaya tidak langsung pindah lagi
        self.tabel.selection_set(str(n))
        self.tabel.see(str(n))
        if n != self.aktif:
            self.pindah()
        self.info_cari()

    def info_cari(self):
        """Warnai kata yang dicari dan tulis jumlah hasil, termasuk yang ada di tab lain."""
        self.tandai_cari()
        kata = self.dicari.get().strip()
        if not kata:
            self.hasil_cari.config(text="")
            return
        ketemu = cari_baris(self.baris, kata, None, 0)[0]
        lain = sum(len(cari_baris(e.baris, kata, None, 0)[0])
                   for e in self.induk.daftar if e is not self) if self.induk else 0
        if not ketemu:
            teks = "Tidak ada di file ini" if lain else "Tidak ditemukan"
        elif self.aktif in ketemu:
            teks = f"{ketemu.index(self.aktif) + 1} dari {len(ketemu)} baris"
        else:
            teks = f"{len(ketemu)} baris"
        if lain:
            teks += f"  ·  {lain} di tab lain (▼)"
        self.hasil_cari.config(text=teks)

    def tandai_cari(self):
        """Beri warna kuning pada kata yang dicari di kotak teks."""
        self.kotak.tag_remove("cari", "1.0", "end")
        kata = self.dicari.get().strip()
        if not kata:
            return
        teks = self.kotak.get("1.0", "end-1c")
        for m in re.finditer(re.escape(kata), teks, re.I):
            self.kotak.tag_add("cari", f"1.0+{m.start()}c", f"1.0+{m.end()}c")

    def catat(self):
        if self.aktif is None:
            return
        teks = " ".join(self.kotak.get("1.0", "end").split())
        lama = self.baris[self.aktif][2]
        if teks == lama:
            return
        akhir = self.mundur[-1] if self.mundur else None
        if akhir and akhir[3] and akhir[0] == self.aktif:
            akhir[2] = teks
        else:
            akhir = [self.aktif, lama, teks, True]
            self.mundur.append(akhir)
        # satu langkah undo = satu kata, bukan satu huruf
        if self.kotak.get("insert-1c") in (" ", ".", ",", "?", "!"):
            akhir[3] = False
        self.maju.clear()
        self.terapkan(self.aktif, teks)

    def terapkan(self, n, teks):
        self.baris[n][2] = teks
        self.tabel.set(str(n), "teks", teks)
        self.tabel.item(str(n), tags=self.warna(n))
        self.berubah = [b[2] for b in self.baris] != self.tersimpan
        self.status.config(text="Belum disimpan" if self.berubah else "")
        self.perbarui_tombol()

    def perbarui_tombol(self):
        self.btn_undo.config(state="normal" if self.mundur else "disabled")
        self.btn_redo.config(state="normal" if self.maju else "disabled")

    def undo(self):
        self.catat()
        if self.mundur:
            langkah = self.mundur.pop()
            langkah[3] = False
            self.maju.append(langkah)
            if langkah[0] == "susunan":
                self.pasang_susunan(*langkah[1])
            else:
                self.tampilkan(langkah[0], langkah[1])

    def redo(self):
        if self.maju:
            langkah = self.maju.pop()
            self.mundur.append(langkah)
            if langkah[0] == "susunan":
                self.pasang_susunan(*langkah[2])
            else:
                self.tampilkan(langkah[0], langkah[2])

    def tampilkan(self, n, teks):
        self.terapkan(n, teks)
        self.aktif = n
        self.tabel.selection_set(str(n))
        self.tabel.see(str(n))
        self.kotak.delete("1.0", "end")
        self.kotak.insert("1.0", teks)
        self.kotak.focus_set()

    def lanjut(self, _=None):
        self.catat()
        if self.aktif is not None and self.aktif + 1 < len(self.baris):
            berikut = str(self.aktif + 1)
            self.tabel.selection_set(berikut)
            self.tabel.see(berikut)
            self.pindah()
            self.putar_baris()
        return "break"

    def lepas(self, _=None):
        self.ikuti = False
        self.boleh_geser = False

    def sorot(self, ms):
        """Pindahkan sorotan ke baris yang sedang terdengar."""
        n = next((i for i in range(len(self.baris) - 1, -1, -1) if self.baris[i][0] <= ms), 0)
        if self.baris and n != self.aktif:
            self.tabel.selection_set(str(n))
            self.pindah()
            if not self.menggeser:
                self.gulir()

    def terlihat(self, n):
        kotak = self.tabel.bbox(str(n))
        return bool(kotak) and kotak[1] + kotak[3] <= self.tabel.winfo_height()

    def gulir(self):
        """Saat sorotan sampai di baris terbawah, geser mulus sehingga baris itu menjadi paling atas."""
        if not self.boleh_geser or self.aktif is None:
            return
        n = self.aktif
        di_bawah = n + 1 < len(self.baris) and not self.terlihat(n + 1)
        if not self.terlihat(n) or di_bawah:
            self.menggeser = True
            self.luncur(n)

    def luncur(self, tujuan):
        """Geser bertahap: cepat di awal, melambat menjelang sampai."""
        if not self.boleh_geser:
            self.menggeser = False
            return
        jumlah = len(self.baris)
        atas = round(self.tabel.yview()[0] * jumlah)
        jarak = tujuan - atas
        if jarak == 0:
            self.menggeser = False
            return
        langkah = max(1, abs(jarak) // 5) * (1 if jarak > 0 else -1)
        if abs(jarak) > 60:
            langkah = jarak  # lompatan jauh tidak perlu dianimasikan
        sebelum = self.tabel.yview()
        self.tabel.yview_moveto((atas + langkah + 0.01) / jumlah)
        self.tabel.update_idletasks()
        if self.tabel.yview() == sebelum:  # sudah mentok di akhir daftar
            self.menggeser = False
            return
        self.win.after(25 + max(0, 6 - abs(jarak)) * 8, self.luncur, tujuan)

    def putar(self, dari, sampai):
        if not self.terbuka:
            return
        self.ikuti = sampai >= 10 ** 9
        self.satu = None
        self.boleh_geser = True
        dari = max(0, min(int(dari), self.panjang))
        self.sampai = max(dari, min(int(sampai), self.panjang))
        mci(f"play {self.alias} from {int(dari / self.laju)} to {min(int(self.sampai / self.laju), self.ujung)}")

    def putar_baris(self):
        if self.aktif is not None:
            a, b, _ = self.baris[self.aktif]
            self.putar(a, b + 300)
            self.satu = self.aktif
            if not self.menggeser:
                self.gulir()
            self.kotak.focus_set()

    def putar_terus(self):
        self.lanjutkan()

    def berhenti(self):
        self.ikuti = False
        self.boleh_geser = False   # hentikan juga geseran yang masih berjalan
        if self.terbuka:
            mci(f"stop {self.alias}")

    def titik_lanjut(self):
        """Satu patokan untuk semua tombol putar: baris yang sedang disorot."""
        posisi = self.sekarang()
        n = self.aktif
        if n is None:
            return posisi
        mulai, akhir, _ = self.baris[n]
        berikut = self.baris[n + 1][0] if n + 1 < len(self.baris) else self.panjang
        # "Putar baris ini" sudah sampai ujung: teruskan ke baris sesudahnya
        if self.satu == n and posisi >= akhir - 80:
            return berikut if n + 1 < len(self.baris) else 0
        # berhenti di tengah baris ini: teruskan dari titik itu; kalau pindah baris: mulai dari baris itu
        if mulai <= posisi < max(berikut, akhir) - 80:
            return posisi
        return mulai

    def lanjutkan(self):
        """Putar terus dari baris yang disorot, dan sorotan berjalan mengikuti."""
        if self.terbuka:
            posisi = self.titik_lanjut()
            self.putar(posisi, 10 ** 9)
            self.aktif = None
            self.sorot(posisi)

    def sedang_putar(self):
        return self.terbuka and mci(f"status {self.alias} mode") == "playing"

    def jeda_lanjut(self):
        if self.sedang_putar():
            self.berhenti()
        else:
            self.lanjutkan()
        self.label_jeda()

    def label_jeda(self):
        teks = "⏸ Berhenti" if self.sedang_putar() else "⏯ Lanjutkan"
        if self.btn_jeda.cget("text") != teks:
            self.btn_jeda.config(text=teks)

    def geser(self, ms):
        if self.terbuka:
            self.putar(self.sekarang() + ms, 10 ** 9)

    def seret(self, ev):
        if self.terbuka:
            self.diseret = True
            ms = max(0, min(1, ev.x / max(1, self.geseran.winfo_width()))) * self.panjang
            self.geseran.set(ms)
            self.lama.config(text=f"{jam_pendek(ms)} / {jam_pendek(self.panjang)}")
            if self.baris:       # baris dan kata ikut maju mundur selama ditarik
                self.sorot(ms)
                self.tabel.see(str(self.aktif))
        return "break"

    def lompat(self, _=None):
        if self.diseret:
            self.diseret = False
            self.putar(self.geseran.get(), 10 ** 9)
        return "break"

    def sekarang(self):
        return int(int(mci(f"status {self.alias} position")) * self.laju) if self.terbuka else 0

    def info(self):
        bagian = []
        if self.awal is not None or self.akhir is not None:
            a = "?" if self.awal is None else jam_pendek(self.awal)
            b = "?" if self.akhir is None else jam_pendek(self.akhir)
            bagian.append(f"Ditandai {a} - {b}")
        if self.potongan:
            bagian.append("Dibuang: " + ", ".join(f"{jam_pendek(a)}-{jam_pendek(b)}" for a, b in gabung(self.potongan)))
        self.info_potong.config(text="   ".join(bagian))

    def tandai_awal(self):
        if self.terbuka:
            self.awal = self.sekarang()
            self.info()

    def tandai_akhir(self):
        if self.terbuka:
            self.akhir = self.sekarang()
            self.info()

    def bagian_sah(self):
        if self.awal is None or self.akhir is None or self.akhir <= self.awal:
            messagebox.showinfo("Tandai dulu", "Tandai awal, lalu tandai akhir yang letaknya sesudah awal.", parent=self.win)
            return False
        return True

    def dengar_bagian(self):
        if self.terbuka and self.bagian_sah():
            self.putar(self.awal, self.akhir)

    def buang_bagian(self):
        if self.terbuka and self.bagian_sah():
            self.potongan.append([self.awal, self.akhir])
            self.awal = self.akhir = None
            self.info()

    def buang_depan(self):
        if self.terbuka and self.sekarang() > 0:
            self.potongan.append([0, self.sekarang()])
            self.info()

    def batal_potong(self):
        if self.potongan:
            self.potongan.pop()
            self.info()

    def simpan_potongan(self, video=False):
        if not self.media or not self.potongan:
            messagebox.showinfo("Belum ada potongan", "Buang dulu bagian yang tidak dipakai.", parent=self.win)
            return
        if video and not ada_gambar(self.media):
            messagebox.showinfo("Bukan video", "Rekaman ini hanya berisi suara, tidak ada gambarnya. Pakai Simpan audio.", parent=self.win)
            return
        self.catat()
        folder = folder_hasil(self.media)
        folder.mkdir(parents=True, exist_ok=True)
        n = 1
        while any((folder / f"{folder.name} - potong {n}{x}").exists() for x in (".wav", ".mp4", " subtitle.srt")):
            n += 1
        keluaran = folder / f"{folder.name} - potong {n}{'.mp4' if video else '.wav'}"
        self.info_potong.config(text="Memotong video, tunggu sebentar..." if video else "Memotong audio...")
        self.win.update_idletasks()
        try:
            self.jalankan_menunggu(potong_video if video else potong_audio, self.media, keluaran, list(self.potongan))
            tulis_srt(folder / f"{folder.name} - potong {n} subtitle.srt",
                      pecah_subtitle(sesuaikan([b for b in self.baris if b[2].strip()], self.potongan)))
        except Exception as e:
            self.info()
            messagebox.showerror("Gagal memotong", str(e), parent=self.win)
            return
        self.info_potong.config(text=f"Tersimpan: {keluaran.name} dan subtitlenya")

    def jalankan_menunggu(self, fungsi, *isi):
        """Jalankan di thread lain supaya jendela tidak membeku."""
        if self.memotong:
            raise RuntimeError("Masih memotong, tunggu sampai selesai.")
        self.memotong = True
        galat = []

        def kerja():
            try:
                fungsi(*isi)
            except Exception as x:
                galat.append(x)

        t = threading.Thread(target=kerja)
        t.start()
        try:
            while t.is_alive():
                self.win.update()
                t.join(0.05)
        finally:
            self.memotong = False
        if galat:
            raise galat[0]

    def detak(self):
        if self.terbuka:
            ms = self.sekarang()
            self.posisi.config(text=jam_pendek(ms))
            if not self.diseret:
                self.geseran.set(ms)
                self.lama.config(text=f"{jam_pendek(ms)} / {jam_pendek(self.panjang)}")
            if self.ikuti and not self.diseret:
                if mci(f"status {self.alias} mode") == "playing":
                    self.sorot(ms)
                else:
                    self.ikuti = False
        self.label_jeda()
        self.jam = self.win.after(200, self.detak)

    def simpan(self, tanya=True):
        if not self.media:
            return
        self.catat()
        sebelum = list(self.tersimpan)
        try:
            if baca_tujuan(self.media) is None:     # simpan pertama: tanya foldernya
                pilihan = self.tanya_tujuan()
                if pilihan is not None:
                    simpan_tujuan(self.media, pilihan)
            simpan_semua(self.media, self.baris)
        except OSError as e:
            messagebox.showerror("Gagal menyimpan", str(e), parent=self.win)
            return
        self.berubah = False
        self.tersimpan = [b[2] for b in self.baris]
        if self.mundur:
            self.mundur[-1][3] = False
        self.status.config(text="Tersimpan")
        self.salin_ke_tujuan()
        if tanya:
            temuan = nama.calon(sebelum, self.tersimpan, nama.kata_biasa(sebelum + self.tersimpan))
            baru, ganti = nama.saring(temuan), nama.pasangan(temuan)
            if baru or ganti:
                self.tawarkan_nama(baru, ganti)

    def salin_ke_tujuan(self):
        try:
            tujuan = salin_hasil(self.media)
        except OSError as e:
            messagebox.showwarning(
                "Folder pilihan tidak bisa dipakai",
                f"Hasil sudah tersimpan di folder bawaan, tetapi tidak bisa disalin ke:\n{baca_tujuan(self.media)}\n\n{e}"
                "\n\nPilih folder lain lewat tombol 📁 Folder simpan.", parent=self.win)
            return
        if tujuan:
            self.status.config(text=f"Tersimpan, juga di folder {Path(tujuan).name or tujuan}")

    def ganti_tujuan(self):
        if not self.media:
            return
        pilihan = self.tanya_tujuan()
        if pilihan is None:
            return
        simpan_tujuan(self.media, pilihan)
        if not (folder_hasil(self.media) / f"{folder_hasil(self.media).name} - subtitle.srt").exists():
            return
        self.status.config(text="Folder simpan: bawaan")
        self.salin_ke_tujuan()    # hasil yang terakhir disimpan langsung disalin

    def tanya_tujuan(self):
        """Tanya di mana hasil disimpan. "" = bawaan saja, alamat = folder lain, None = jendela ditutup."""
        j = self.jendela_tujuan = tk.Toplevel(self.win)
        j.title("Simpan hasil di mana?")
        j.transient(self.win.winfo_toplevel())
        j.resizable(False, False)
        isi = ttk.Frame(j, padding=16)
        isi.pack(fill="both", expand=True)
        ttk.Label(isi, wraplength=520, justify="left",
                  text=f"Subtitle dan naskah \"{self.media.name}\" mau disimpan di mana?\n\n"
                       f"Folder bawaan:\n{folder_hasil(self.media)}\n\n"
                       "Bila memilih folder lain, hasilnya disimpan di sana (salinan di folder bawaan tetap ada). "
                       "Pilihan ini diingat untuk rekaman ini.").pack(anchor="w")
        jawab = [None]

        def bawaan():
            jawab[0] = ""
            j.destroy()

        def lain():
            folder = filedialog.askdirectory(parent=j, title="Pilih folder untuk hasil")
            if folder:      # batal memilih: jendela ini tetap terbuka
                jawab[0] = str(Path(folder))
                j.destroy()

        deret = ttk.Frame(isi)
        deret.pack(fill="x", pady=(14, 0))
        ttk.Button(deret, text="📁 Pilih folder lain...", command=lain).pack(side="left")
        ttk.Button(deret, text="Pakai folder bawaan", command=bawaan).pack(side="left", padx=8)
        j.pilih_lain, j.pakai_bawaan = lain, bawaan
        warnai(j)
        j.update_idletasks()
        atas = self.win.winfo_toplevel()
        x = atas.winfo_rootx() + (atas.winfo_width() - j.winfo_reqwidth()) // 2
        y = atas.winfo_rooty() + (atas.winfo_height() - j.winfo_reqheight()) // 3
        j.geometry(f"+{max(0, x)}+{max(0, y)}")
        j.wait_visibility()
        j.grab_set()
        self.win.wait_window(j)
        return jawab[0]

    def panen_nama(self):
        """Kumpulkan nama dari semua perbaikan yang pernah dibuat, di semua rekaman."""
        calon, semua = [], []
        pasangan = []
        for kerja in HASIL.rglob("Arsip/kerja.srt"):
            asli = kerja.with_name("transkrip asli.srt")
            if asli.exists():
                a, b = [x[2] for x in baca_srt(asli)], [x[2] for x in baca_srt(kerja)]
                pasangan.append((a, b))
                semua += a + b
        biasa = nama.kata_biasa(semua)
        for a, b in pasangan:
            calon += nama.calon(a, b, biasa)
        self.tawarkan_nama(nama.saring(calon, lewati_yang_ditolak=False),
                           nama.pasangan(calon, lewati_yang_ditolak=False), dari_semua=True)

    def tawarkan_nama(self, calon, ganti=(), dari_semua=False):
        """Jendela centang: hanya yang dicentang pengguna yang masuk kamus."""
        if self.jendela_nama and self.jendela_nama.winfo_exists():
            self.jendela_nama.destroy()
        j = self.jendela_nama = tk.Toplevel(self.win)
        j.title("Kamus Nama")
        induk = self.win.winfo_toplevel()
        j.transient(induk)
        # di tengah jendela aplikasi, dan seluruhnya di dalam layar
        induk.update_idletasks()
        lebar, tinggi = 640, min(660, j.winfo_screenheight() - 130)
        x = induk.winfo_rootx() + (induk.winfo_width() - lebar) // 2
        y = induk.winfo_rooty() + (induk.winfo_height() - tinggi) // 2
        x = max(10, min(x, j.winfo_screenwidth() - lebar - 10))
        y = max(10, min(y, j.winfo_screenheight() - tinggi - 90))
        j.geometry(f"{lebar}x{tinggi}+{x}+{y}")
        latar = ttk.Style(j).lookup("TFrame", "background")
        j.configure(background=latar)
        ada = bool(calon or ganti)
        ttk.Label(j, padding=10, wraplength=610,
                  text=("Yang dicentang dipakai saat mentranskrip rekaman berikutnya." if ada
                        else "Belum ada yang baru. Semua perbaikan nama Anda sudah ada di kamus.")).pack(fill="x")
        deret = ttk.Frame(j, padding=10)
        deret.pack(side="bottom", fill="x")
        bingkai = ttk.Frame(j, padding=(10, 0))
        bingkai.pack(fill="both", expand=True)
        kanvas = tk.Canvas(bingkai, highlightthickness=0, background=latar)
        geser = ttk.Scrollbar(bingkai, command=kanvas.yview)
        isi = ttk.Frame(kanvas)
        isi.bind("<Configure>", lambda e: kanvas.config(scrollregion=kanvas.bbox("all")))
        dalam = kanvas.create_window(0, 0, window=isi, anchor="nw")
        kanvas.bind("<Configure>", lambda e: kanvas.itemconfigure(dalam, width=e.width))
        kanvas.config(yscrollcommand=geser.set)
        geser.pack(side="right", fill="y")
        kanvas.pack(side="left", fill="both", expand=True)
        j.bind("<MouseWheel>", lambda e: kanvas.yview_scroll(-e.delta // 120, "units"))
        j.pilihan, j.ganti = [], []

        def judul(teks, penjelasan, semua, kosong):
            atas = ttk.Frame(isi)
            atas.pack(fill="x", pady=(8, 0))
            ttk.Label(atas, text=teks, font=("Segoe UI", 10, "bold")).pack(side="left")
            ttk.Button(atas, text="Kosongkan", command=kosong).pack(side="right", padx=(6, 4))
            ttk.Button(atas, text="☑ Centang semua", command=semua).pack(side="right")
            ttk.Label(isi, text=penjelasan, wraplength=590, foreground="#555555").pack(anchor="w", pady=(2, 4))

        def centang(daftar, nilai):
            for isian, v in daftar:
                v.set(nilai and isian not in j.ragu)

        j.ragu = set()
        if ganti:
            diperiksa = " ".join(b[2] for f in HASIL.rglob("Arsip/kerja.srt") for b in baca_srt(f))
            j.ragu = {p for p in ganti if nama.ragu(p[0], diperiksa)}
        j.centang_nama = lambda nilai=True: centang(j.pilihan, nilai)
        j.centang_koreksi = lambda nilai=True: centang(j.ganti, nilai)
        if calon:
            judul(f"Nama baru ({len(calon)})", "Centang yang benar-benar nama orang, tempat, atau lembaga.",
                  j.centang_nama, lambda: j.centang_nama(False))
        for n, tadinya in calon:
            v = tk.BooleanVar(j, value=False)
            ttk.Checkbutton(isi, variable=v, text=n + (f"      (tadinya: {tadinya[:40]})" if tadinya else "")).pack(anchor="w", pady=2)
            j.pilihan.append((n, v))
        if ganti:
            judul(f"Koreksi otomatis ({len(ganti)})",
                  "Centang hanya bila tulisan di kiri SELALU salah. Yang bertanda ⚠ bisa jadi kata yang benar, "
                  "jadi dilewati oleh Centang semua.",
                  j.centang_koreksi, lambda: j.centang_koreksi(False))
        for salah, benar in ganti:
            v = tk.BooleanVar(j, value=False)
            tanda = "      ⚠ bisa jadi benar" if (salah, benar) in j.ragu else ""
            ttk.Checkbutton(isi, variable=v, text=f"{salah}   →   {benar}{tanda}").pack(anchor="w", pady=2)
            j.ganti.append(((salah, benar), v))

        tolak = lambda semua: ([n for n, v in j.pilihan if semua or not v.get()]
                               + [f"{s} = {b}" for (s, b), v in j.ganti if semua or not v.get()])

        def tambahkan():
            koreksi = nama.tambah_koreksi([p for p, v in j.ganti if v.get()])
            # tulisan benar dari koreksi juga masuk Kamus Nama
            masuk = nama.tambah(list(dict.fromkeys([n for n, v in j.pilihan if v.get()] + [b for _, b in koreksi])))
            if not dari_semua:
                nama.abaikan(tolak(False))
            self.status.config(text=f"✓ Tersimpan: {len(masuk)} nama, {len(koreksi)} koreksi")
            j.destroy()

        def lewati():
            if not dari_semua:
                nama.abaikan(tolak(True))
            j.destroy()

        j.tambahkan = tambahkan
        if ada:
            ttk.Button(deret, text="Simpan yang dicentang", command=tambahkan).pack(side="left")
            ttk.Button(deret, text="Lewati", command=lewati).pack(side="left", padx=6)
        else:
            ttk.Button(deret, text="Tutup", command=j.destroy).pack(side="left")
        ttk.Button(deret, text="Ekspor kamus...", command=lambda: self.ekspor_nama(j)).pack(side="right")
        ttk.Button(deret, text="Lihat koreksi", command=self.lihat_koreksi).pack(side="right", padx=6)
        warnai(j)

    def lihat_koreksi(self):
        """Buka daftar koreksi di Notepad supaya bisa diubah atau dihapus."""
        if not dialek.KOREKSI.exists():
            dialek.KOREKSI.write_text("# Koreksi otomatis:  tulisan salah = tulisan benar. Satu per baris.\n", encoding="utf-8")
        os.startfile(dialek.KOREKSI)

    def ekspor_nama(self, induk):
        tujuan = filedialog.asksaveasfilename(parent=induk, title="Simpan daftar nama", defaultextension=".txt",
                                              initialfile="Kamus Nama.txt", filetypes=[("Teks", "*.txt")])
        if tujuan:
            Path(tujuan).write_text("\n".join(sorted(nama.daftar(), key=str.lower)) + "\n", encoding="utf-8-sig")

    def buka_folder(self):
        folder = folder_hasil(self.media) if self.media else HASIL
        tujuan = baca_tujuan(self.media) if self.media else None
        if tujuan and Path(tujuan).is_dir():
            folder = Path(tujuan)
        if not folder.exists():
            folder = HASIL
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def boleh_buang(self):
        if not self.berubah:
            return True
        jawab = messagebox.askyesnocancel("Belum disimpan", "Simpan perubahan dulu?", parent=self.win)
        if jawab:
            self.simpan(tanya=False)
            return not self.berubah
        return jawab is False

    def buka_suara(self, berkas):
        mci(f'open "{berkas}" type waveaudio alias {self.alias}')
        self.terbuka = True
        mci(f"set {self.alias} time format milliseconds")
        self.ujung = int(mci(f"status {self.alias} length"))

    def ubah_laju(self):
        if not self.terbuka:
            return
        lambat = self.lambat.get()
        posisi, main = self.sekarang(), self.sedang_putar()
        if lambat and not self.wav_lambat.exists():
            self.status.config(text="Menyiapkan suara lambat...")
            self.win.update_idletasks()
            r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(self.wav), "-af", "atempo=0.75",
                                str(self.wav_lambat)], capture_output=True,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            self.status.config(text="Belum disimpan" if self.berubah else "")
            if r.returncode:
                self.wav_lambat.unlink(missing_ok=True)
                self.lambat.set(False)
                messagebox.showerror("Gagal", "Suara lambat tidak bisa dibuat.", parent=self.win)
                return
        mci(f"close {self.alias}")
        self.terbuka = False
        self.laju = 0.75 if lambat else 1.0
        self.buka_suara(self.wav_lambat if lambat else self.wav)
        mci(f"seek {self.alias} to {min(int(posisi / self.laju), self.ujung)}")
        if main:
            self.lanjutkan()

    def sudah_benar(self):
        """Simpan potongan suara dan teks baris ini sebagai data latihan."""
        if not self.media or self.aktif is None:
            return
        self.catat()
        mulai, akhir, teks = self.baris[self.aktif]
        if not teks or akhir - mulai > 30000:
            messagebox.showinfo("Tidak bisa dipakai", "Baris harus berisi teks dan tidak lebih dari 30 detik.", parent=self.win)
            return
        try:
            data_latih.tambah(self.media, mulai, akhir, pembicara.pisahkan(teks)[1], baca_mode())
        except Exception as e:
            messagebox.showerror("Gagal menyimpan data latih", str(e), parent=self.win)
            return
        self.tandai_benar(self.aktif)
        self.tampil_total()
        self.lanjut()

    def tandai_benar(self, n):
        self.tabel.set(str(n), "waktu", "✓ " + jam_pendek(self.baris[n][0]))

    def tampil_total(self):
        try:
            self.total.config(text=f"Data latih: {data_latih.total_menit():.1f} menit")
        except Exception:
            self.total.config(text="Data latih: daftar rusak")

    def tutup_audio(self):
        if self.terbuka:
            mci(f"close {self.alias}")
            self.terbuka = False
        self.wav.unlink(missing_ok=True)
        self.wav_lambat.unlink(missing_ok=True)

    def tutup(self):
        if not self.memotong and self.boleh_buang():
            self.tutup_audio()
            self.win.destroy()


class EditorBanyak:
    """Satu tab untuk setiap rekaman yang dibuka, masing-masing dengan teks, undo, dan potongannya sendiri."""

    def __init__(self, win):
        self.win = win
        self.mandiri = win is win.winfo_toplevel()
        if self.mandiri:
            win.title("Dengar & Perbaiki")
            win.geometry("860x640")
            win.minsize(700, 480)
            win.protocol("WM_DELETE_WINDOW", self.tutup)
        self.buku = ttk.Notebook(win)
        self.buku.pack(fill="both", expand=True)
        self.daftar = []
        self.dicari = tk.StringVar(win)    # satu pencarian untuk semua tab
        self.baru()
        self.buku.bind("<<NotebookTabChanged>>", self.pindah_tab)
        self.segarkan_judul()

    def baru(self):
        hal = ttk.Frame(self.buku)
        self.buku.add(hal, text="  File baru  ")
        e = Editor(hal, induk=self)
        self.daftar.append(e)
        warnai(hal)
        return e

    def aktif(self):
        pilih = self.buku.select()
        return next((e for e in self.daftar if str(e.win) == pilih), self.daftar[-1])

    @property
    def media(self):
        return self.aktif().media

    @property
    def memotong(self):
        return any(e.memotong for e in self.daftar)

    def buka(self, media):
        media = Path(media)
        sudah = next((e for e in self.daftar if e.media and e.media.resolve() == media.resolve()), None)
        if sudah:
            self.buku.select(sudah.win)
            return
        kosong = next((e for e in self.daftar if e.media is None), None)
        e = kosong or self.baru()
        self.buku.select(e.win)
        e.buka(media)
        if e.media is None and not kosong:   # gagal dibuka: jangan tinggalkan tab kosong
            self.buang(e)

    def buang(self, e):
        for jam in (e.jam, e.jam_kata):
            if jam:
                e.win.after_cancel(jam)
        e.tutup_audio()
        self.dicari.trace_remove("write", e.jejak_cari)
        self.daftar.remove(e)
        self.buku.forget(e.win)
        e.win.destroy()

    def tutup_tab(self, e):
        if e.memotong:
            return
        self.buku.select(e.win)
        if not e.boleh_buang():
            return
        if len(self.daftar) == 1:
            self.baru()
        self.buang(e)

    def pindah_tab(self, _=None):
        # suara dari tab lain tidak boleh terus berbunyi
        aktif = self.aktif()
        for e in self.daftar:
            if e is not aktif:
                e.berhenti()
        aktif.tampil_total()
        aktif.info_cari()

    def cari_di_tab_lain(self, dari, kata, arah):
        """Buka tab berikutnya (atau sebelumnya) yang memuat kata. Salah bila tidak ada."""
        k = self.daftar.index(dari)
        for langkah in range(1, len(self.daftar)):
            e = self.daftar[(k + arah * langkah) % len(self.daftar)]
            e.catat()
            ketemu = cari_baris(e.baris, kata, None, 0)[0]
            if ketemu:
                self.buku.select(e.win)
                e.ke_hasil(ketemu[0 if arah > 0 else -1])
                e.isian_cari.focus_set()
                return True
        return False

    def segarkan_judul(self):
        for e in self.daftar:
            nama = e.media.name if e.media else "File baru"
            if len(nama) > 24:
                nama = nama[:21] + "..."
            teks = f"  {'● ' if e.berubah else ''}{nama}  "
            if self.buku.tab(e.win, "text") != teks:
                self.buku.tab(e.win, text=teks)
        self.win.after(500, self.segarkan_judul)

    def boleh_buang(self):
        for e in self.daftar:
            if e.berubah:
                self.buku.select(e.win)
                if not e.boleh_buang():
                    return False
        return True

    def tutup_audio(self):
        for e in self.daftar:
            e.tutup_audio()

    def tutup(self):
        if not self.memotong and self.boleh_buang():
            self.tutup_audio()
            self.win.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    pasang(root)
    app = EditorBanyak(root)
    warnai(root)
    for p in sys.argv[1:]:
        app.buka(Path(p))
    root.mainloop()
