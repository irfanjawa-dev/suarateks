"""Traktir Kopi di aplikasi desktop: pop-up dan QRIS bernominal. Isinya mengikuti versi web (web\\hosting)."""
import json
import os
import tkinter as tk
import webbrowser
from pathlib import Path

AKAR = Path(__file__).resolve().parent
ATURAN = Path(os.environ.get("SUARATEKS_KOPI_ATURAN", AKAR / "traktir.json"))   # ditulis panel admin
CATATAN = Path(os.environ.get("SUARATEKS_KOPI_CATATAN", Path.home() / "SuaraTeksData" / "kopi.json"))
WEB = "https://contoh.com/#/suarateks"
EMAIL = "pemesanan@contoh.com"
# Isi dengan teks QRIS statis Anda sendiri, sama dengan di web/hosting/pustaka.php. Kosong = tanpa pop-up.
QRIS_STATIS = ""
COKELAT, KRIM, MUDA = "#6f4326", "#fffaf3", "#d9b48f"


def _crc(s):
    c = 0xFFFF
    for b in s.encode():
        c ^= b << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return f"{c:04X}"


def qris_bernominal(nominal):
    """QRIS statis -> QRIS bernominal: tag 01 jadi 12, sisipkan tag 54, hitung ulang CRC."""
    s, i, hasil = QRIS_STATIS[:-8], 0, ""
    while i + 4 <= len(s):
        tag, panjang = s[i:i + 2], int(s[i + 2:i + 4])
        v = s[i + 4:i + 4 + panjang]
        i += 4 + panjang
        if tag == "54":
            continue
        if tag == "01":
            v = "12"
        hasil += f"{tag}{len(v):02d}{v}"
        if tag == "53":
            hasil += f"54{len(str(nominal)):02d}{nominal}"
    hasil += "6304"
    return hasil + _crc(hasil)


def rp(n):
    return "Rp" + f"{n:,}".replace(",", ".")


def _baca(berkas, bawaan):
    try:
        return {**bawaan, **json.loads(berkas.read_text(encoding="utf-8"))}
    except (OSError, ValueError):
        return dict(bawaan)


class JendelaKopi:
    def __init__(self, root):
        self.root = root
        self.habis = None
        j = self.jendela = tk.Toplevel(root, bg=KRIM)
        j.title("Traktir Kopi")
        j.resizable(False, False)
        j.transient(root)
        atas = tk.Frame(j, bg=COKELAT)
        atas.pack(fill="x")
        tk.Label(atas, text="☕", font=("Segoe UI Emoji", 38), bg=COKELAT, fg="white").pack(pady=(14, 0))
        tk.Label(atas, text="Traktir Kopi, yuk!", font=("Segoe UI", 16, "bold"), bg=COKELAT, fg="white").pack(pady=(0, 14))
        self.isi = tk.Frame(j, bg=KRIM, padx=22, pady=14)
        self.isi.pack(fill="both", expand=True)
        self.pilihan()
        j.update_idletasks()
        j.geometry(f"+{root.winfo_rootx() + max(0, (root.winfo_width() - j.winfo_reqwidth()) // 2)}+{root.winfo_rooty() + 40}")

    def tulis(self, teks, **gaya):
        gaya = {"font": ("Segoe UI", 10), "fg": "#3b2a1d", **gaya}
        label = tk.Label(self.isi, text=teks, bg=KRIM, wraplength=340, justify="center", **gaya)
        label.pack(pady=3)
        return label

    def tombol(self, induk, teks, perintah, utama=False):
        return tk.Button(induk, text=teks, command=perintah, relief="flat", cursor="hand2", font=("Segoe UI", 10, "bold"),
                         bg=COKELAT if utama else "white", fg="white" if utama else COKELAT, activebackground=MUDA,
                         padx=12, pady=6, highlightthickness=1, highlightbackground=MUDA)

    def bersihkan(self):
        self.habis = None
        for w in self.isi.winfo_children():
            w.destroy()

    def pilihan(self):
        self.bersihkan()
        self.tulis("SuaraTeks gratis. Secangkir kopi membantu admin terus mengembangkannya. Sukarela.")
        baris = tk.Frame(self.isi, bg=KRIM)
        baris.pack(pady=8)
        for n in (5000, 10000, 20000):
            self.tombol(baris, rp(n), lambda n=n: self.qr(n)).pack(side="left", padx=4)
        baris = tk.Frame(self.isi, bg=KRIM)
        baris.pack()
        tk.Label(baris, text="Nominal lain: Rp", bg=KRIM, fg="#3b2a1d").pack(side="left")
        self.lain = tk.Entry(baris, width=10, font=("Segoe UI", 10))
        self.lain.pack(side="left", padx=4)
        self.tombol(baris, "Buat QR", self.qr_lain, utama=True).pack(side="left")
        self.pesan = self.tulis("", fg="#b53333")
        self.tombol(self.isi, "Nanti saja", self.jendela.destroy).pack(pady=(4, 0))

    def qr_lain(self):
        angka = self.lain.get().strip().replace(".", "")
        if not angka.isdigit() or not 1000 <= int(angka) <= 1000000:
            self.pesan.config(text="Nominal antara Rp1.000 dan Rp1.000.000.")
            return
        self.qr(int(angka))

    def qr(self, nominal):
        try:
            import qrcode
        except ImportError:
            webbrowser.open(WEB)
            return
        self.bersihkan()
        self.tulis(f"{rp(nominal)}  •  QRIS Traktir Kopi", font=("Segoe UI", 13, "bold"))
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=2)
        q.add_data(qris_bernominal(nominal))
        q.make(fit=True)
        kotak = q.get_matrix()
        s = max(3, 260 // len(kotak))
        kanvas = tk.Canvas(self.isi, width=s * len(kotak), height=s * len(kotak), bg="white", highlightthickness=0)
        kanvas.pack(pady=4)
        for y, baris in enumerate(kotak):
            for x, hitam in enumerate(baris):
                if hitam:
                    kanvas.create_rectangle(x * s, y * s, (x + 1) * s, (y + 1) * s, fill="black", width=0)
        self.tulis("Tulis di keterangan transfer (bila bank Anda menyediakannya):")
        baris = tk.Frame(self.isi, bg=KRIM)
        baris.pack()
        self.nama = tk.Entry(baris, width=28, font=("Segoe UI", 10))
        self.nama.insert(0, "Traktir Kopi - (nama Anda)")
        self.nama.pack(side="left", padx=4)
        self.tombol(baris, "Salin", self.salin).pack(side="left")
        self.sisa = self.tulis("")
        self.tulis(f"Sudah bayar? Kirim nota di web SuaraTeks atau ke {EMAIL}.")
        baris = tk.Frame(self.isi, bg=KRIM)
        baris.pack(pady=4)
        self.tombol(baris, "Kirim nota di web", lambda: webbrowser.open(WEB), utama=True).pack(side="left", padx=4)
        self.tombol(baris, "Buat QR lain", self.pilihan).pack(side="left", padx=4)
        self.habis = 300
        self.hitung_mundur(self.sisa)

    def salin(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.nama.get())

    def hitung_mundur(self, label):
        if not label.winfo_exists() or self.habis is None:
            return
        if self.habis <= 0:
            self.pilihan()
            return
        label.config(text=f"QR untuk sekali bayar, hilang dalam {self.habis // 60:02d}:{self.habis % 60:02d}")
        self.habis -= 1
        self.jendela.after(1000, lambda: self.hitung_mundur(label))


def perlu_popup(aturan, catatan):
    """Pop-up hanya sekali: saat pertama dibuka, atau setelah dipakai sekian menit."""
    if catatan["tampil"]:
        return False
    return bool(aturan["awal"] or (aturan["menit"] > 0 and catatan["detik"] >= aturan["menit"] * 60))


def pasang_popup(root, selang=60):
    if not QRIS_STATIS:
        return
    def cek(tambah):
        catatan = _baca(CATATAN, {"detik": 0, "tampil": False})
        catatan["detik"] += tambah
        muncul = perlu_popup(_baca(ATURAN, {"awal": False, "menit": 60}), catatan)
        catatan["tampil"] = catatan["tampil"] or muncul
        try:
            CATATAN.parent.mkdir(parents=True, exist_ok=True)
            CATATAN.write_text(json.dumps(catatan), encoding="utf-8")
        except OSError:
            return   # tanpa catatan, pop-up bisa muncul terus; lebih baik tidak usah
        if muncul:
            JendelaKopi(root)
        if not catatan["tampil"]:
            root.after(selang * 1000, lambda: cek(selang))

    root.after(1500, lambda: cek(0))
