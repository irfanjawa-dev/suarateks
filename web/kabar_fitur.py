"""Tab "Kabar Fitur" di panel admin: tulis pengumuman, setujui, jadwalkan. JDMailer yang mengirim emailnya.

Draf yang belum disetujui (fitur masih dikembangkan) tidak pernah terkirim.
"""
import json
import os
import tkinter as tk
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk
from urllib.error import HTTPError

from mesin import AKAR, sekarang_wib

BERKAS = Path(os.environ.get("SUARATEKS_KABAR", AKAR / "kabar_fitur.json"))
SETELAN = Path(os.environ.get("SUARATEKS_JDM", Path.home() / "SuaraTeksData" / "jdmailer.json"))   # berisi API key
URL_JDM = "https://mailer.contoh.com"
PENGIRIM = "ads@suarateks.contoh.com"
TAUTAN = "https://contoh.com/#/suarateks"


def baca_daftar():
    # daftar yang rusak harus menimbulkan galat, jangan diganti daftar kosong
    return json.loads(BERKAS.read_text(encoding="utf-8")) if BERKAS.exists() else []


def simpan_daftar(daftar):
    sementara = BERKAS.with_suffix(".tmp")
    sementara.write_text(json.dumps(daftar, ensure_ascii=False, indent=1), encoding="utf-8")
    sementara.replace(BERKAS)


def jdmailer(aksi, data):
    s = json.loads(SETELAN.read_text(encoding="utf-8"))
    req = urllib.request.Request(
        f"{s.get('url', URL_JDM)}/api.php?a={aksi}", data=json.dumps(data).encode(),
        headers={"Authorization": "Bearer " + s["kunci"], "Content-Type": "application/json", "User-Agent": "SuaraTeks-Admin/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.loads(r.read().decode("utf-8-sig"))
    except HTTPError as e:
        try:
            pesan = json.loads(e.read().decode("utf-8-sig"))["pesan"]
        except Exception:
            pesan = f"JDMailer menjawab galat {e.code}"
        raise RuntimeError(pesan) from None


class TabKabar:
    def __init__(self, panel):
        self.panel = panel
        tab = ttk.Frame(panel.buku, padding=8)
        panel.buku.add(tab, text="Kabar Fitur")
        ttk.Label(tab, text="Email hanya terkirim setelah Anda menekan Setujui. Fitur yang masih dikembangkan simpan saja sebagai draf.").pack(anchor="w")

        bawah = ttk.Frame(tab)
        bawah.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(bawah, text="Tulis baru", command=self.baru).pack(side="left")
        ttk.Button(bawah, text="Simpan draf", command=self.simpan).pack(side="left", padx=6)
        ttk.Button(bawah, text="Setujui & jadwalkan", command=self.setujui).pack(side="left")
        ttk.Button(bawah, text="Batalkan jadwal", command=self.batalkan).pack(side="left", padx=6)
        ttk.Button(bawah, text="Sambungkan JDMailer...", command=self.sambungkan).pack(side="right")

        waktu = ttk.Frame(tab)
        waktu.pack(side="bottom", fill="x", pady=(6, 0))
        besok = sekarang_wib() + timedelta(days=1)
        self.v_tanggal, self.v_jam = tk.StringVar(value=besok.strftime("%Y-%m-%d")), tk.StringVar(value="09:00")
        ttk.Label(waktu, text="Kirim tanggal").pack(side="left")
        ttk.Entry(waktu, textvariable=self.v_tanggal, width=12).pack(side="left", padx=6)
        ttk.Label(waktu, text="jam").pack(side="left")
        ttk.Entry(waktu, textvariable=self.v_jam, width=7).pack(side="left", padx=6)
        ttk.Label(waktu, text="WIB").pack(side="left")

        self.tabel = ttk.Treeview(tab, columns=("status", "judul", "waktu"), show="headings", height=3)
        for kol, judul, lebar in (("status", "Status", 150), ("judul", "Judul", 360), ("waktu", "Jadwal kirim", 130)):
            self.tabel.heading(kol, text=judul)
            self.tabel.column(kol, width=lebar, stretch=kol == "judul")
        self.tabel.pack(fill="x", pady=6)
        self.tabel.bind("<<TreeviewSelect>>", lambda e: self.pilih())
        baris = ttk.Frame(tab)
        baris.pack(fill="x")
        ttk.Label(baris, text="Judul").pack(side="left")
        self.v_judul = tk.StringVar()
        ttk.Entry(baris, textvariable=self.v_judul).pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.isi = tk.Text(tab, height=3, wrap="word", font=("Segoe UI", 10))
        self.isi.pack(fill="both", expand=True, pady=(6, 0))
        self.dipilih = None
        self.tampil()

    def daftar(self):
        try:
            return baca_daftar()
        except Exception:
            messagebox.showerror("SuaraTeks", f"File pengumuman rusak, periksa dulu:\n{BERKAS}")
            raise

    def tampil(self):
        self.tabel.delete(*self.tabel.get_children())
        kini = sekarang_wib().strftime("%Y-%m-%d %H:%M")
        for k in reversed(self.daftar()):
            if k["status"] != "dijadwalkan":
                status = "Draf (belum dikirim)"
            else:
                status = "Disetujui, menunggu" if k["waktu"] > kini else "Sudah dikirim"
            self.tabel.insert("", "end", iid=k["id"], values=(status, k["judul"], k.get("waktu") or "-"))

    def cari(self, daftar):
        return next((k for k in daftar if k["id"] == self.dipilih), None)

    def pilih(self):
        s = self.tabel.selection()
        if not s:
            return
        self.dipilih = s[0]
        k = self.cari(self.daftar())
        self.v_judul.set(k["judul"])
        self.isi.delete("1.0", "end")
        self.isi.insert("1.0", k["isi"])
        if k.get("waktu"):
            self.v_tanggal.set(k["waktu"][:10])
            self.v_jam.set(k["waktu"][11:])

    def baru(self):
        self.dipilih = None
        self.tabel.selection_set(())
        self.v_judul.set("")
        self.isi.delete("1.0", "end")

    def simpan(self):
        """Simpan isian sebagai draf. Mengembalikan pengumumannya, atau None bila belum boleh."""
        judul, isi = self.v_judul.get().strip(), self.isi.get("1.0", "end").strip()
        if not judul or not isi:
            messagebox.showinfo("SuaraTeks", "Isi judul dan isi pengumuman dulu.")
            return None
        daftar = self.daftar()
        k = self.cari(daftar)
        if k and k["status"] == "dijadwalkan":
            messagebox.showinfo("SuaraTeks", "Pengumuman ini sudah disetujui. Batalkan jadwalnya dulu, atau tekan Tulis baru.")
            return None
        if not k:
            k = {"id": datetime.now().strftime("%Y%m%d%H%M%S%f"), "status": "draf", "waktu": ""}
            daftar.append(k)
            self.dipilih = k["id"]
        k.update(judul=judul, isi=isi)
        simpan_daftar(daftar)
        self.tampil()
        return k

    def setujui(self):
        if not SETELAN.exists():
            messagebox.showinfo("SuaraTeks", "Tekan Sambungkan JDMailer dulu.")
            return
        waktu = f"{self.v_tanggal.get().strip()} {self.v_jam.get().strip()}"
        try:
            kapan = datetime.strptime(waktu, "%Y-%m-%d %H:%M")
        except ValueError:
            messagebox.showinfo("SuaraTeks", "Tanggal ditulis seperti 2026-12-31 dan jam seperti 09:00.")
            return
        tunda = (kapan - sekarang_wib().replace(tzinfo=None)).total_seconds()
        if tunda < -300:
            messagebox.showinfo("SuaraTeks", "Waktu itu sudah lewat.")
            return
        k = self.simpan()
        if not k:
            return
        try:
            penerima = self.panel.mesin.minta("mesin_kabar")["kabar"]
        except Exception as e:
            messagebox.showerror("SuaraTeks", f"Daftar email belum bisa diambil: {e}")
            return
        if not penerima:
            messagebox.showinfo("SuaraTeks", "Belum ada pengguna yang minta dikabari.")
            return
        waktu = kapan.strftime("%Y-%m-%d %H:%M")
        if not messagebox.askyesno("SuaraTeks", f"Kirim email \"{k['judul']}\" ke {len(penerima)} orang pada {waktu} WIB?\n\n"
                                   "Pastikan fiturnya sudah selesai dan bisa dipakai."):
            return
        try:
            h = jdmailer("kabar_jadwalkan", {
                "sumber": "SuaraTeks", "pengirim": PENGIRIM, "judul": k["judul"], "isi": k["isi"], "tautan": TAUTAN,
                "tunda_detik": max(0, int(tunda)), "penerima": [{"email": p["email"], "nama": p["nama"]} for p in penerima]})
        except Exception as e:
            messagebox.showerror("SuaraTeks", f"Belum terjadwal:\n{e}")
            return
        daftar = self.daftar()
        self.cari(daftar).update(status="dijadwalkan", waktu=waktu, jdmailer_id=h["id"])
        simpan_daftar(daftar)
        self.tampil()
        self.panel.catat(f"Pengumuman disetujui: {h['total']} email, jadwal {waktu} WIB.")
        if h.get("peringatan"):
            messagebox.showinfo("SuaraTeks", h["peringatan"])

    def batalkan(self):
        k = self.cari(self.daftar())
        if not k or k["status"] != "dijadwalkan":
            messagebox.showinfo("SuaraTeks", "Klik dulu pengumuman yang sudah disetujui.")
            return
        if not messagebox.askyesno("SuaraTeks", f"Batalkan pengiriman \"{k['judul']}\"?"):
            return
        try:
            jdmailer("kabar_batal", {"id": k["jdmailer_id"]})
        except Exception as e:
            messagebox.showerror("SuaraTeks", str(e))
            return
        daftar = self.daftar()
        self.cari(daftar).update(status="draf")
        simpan_daftar(daftar)
        self.tampil()
        self.panel.catat("Jadwal pengumuman dibatalkan. Tersimpan lagi sebagai draf.")

    def sambungkan(self):
        kunci = simpledialog.askstring(
            "Sambungkan JDMailer", "Tempel API key JDMailer (diawali jdm_).\n"
            "Buat di mailer.contoh.com, menu API.", show="•", parent=self.panel.root)
        if not kunci:
            return
        kunci = kunci.strip()
        if not kunci.startswith("jdm_"):
            messagebox.showinfo("SuaraTeks", "API key JDMailer diawali jdm_.")
            return
        SETELAN.parent.mkdir(parents=True, exist_ok=True)
        SETELAN.write_text(json.dumps({"url": URL_JDM, "kunci": kunci}), encoding="utf-8")
        self.panel.catat("API key JDMailer tersimpan di laptop ini.")
