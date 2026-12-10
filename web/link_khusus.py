"""Tab "Link khusus" di panel admin: link 24 jam untuk satu orang, tanpa akun dan tanpa minta jadwal.

Membuat link otomatis menyalakan server khusus untuk tamu. Pengguna umum tetap melihat server mati.
"""
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk


class TabLink:
    def __init__(self, panel):
        self.panel = panel
        self.aktif = 0
        self.dibuat_pada = 0
        tab = ttk.Frame(panel.buku, padding=8)
        panel.buku.add(tab, text="Link khusus")
        ttk.Label(tab, text="Link berlaku 24 jam, maksimal 3 perangkat. Siapa pun yang memegang link bisa memakai, jadi kirim ke orangnya saja.",
                  wraplength=700).pack(anchor="w")
        baris = ttk.Frame(tab)
        baris.pack(fill="x", pady=(8, 4))
        ttk.Label(baris, text="Untuk siapa").pack(side="left")
        self.v_nama = tk.StringVar()
        ttk.Entry(baris, textvariable=self.v_nama, width=28).pack(side="left", padx=6)
        self.tombol_buat = ttk.Button(baris, text="Buat link 24 jam", command=self.buat)
        self.tombol_buat.pack(side="left")
        baris = ttk.Frame(tab)
        baris.pack(fill="x")
        self.v_link = tk.StringVar()
        ttk.Entry(baris, textvariable=self.v_link, state="readonly").pack(side="left", fill="x", expand=True)
        ttk.Button(baris, text="Salin link", command=self.salin).pack(side="left", padx=(6, 0))

        bawah = ttk.Frame(tab)
        bawah.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(bawah, text="Matikan link", command=self.matikan).pack(side="left")
        ttk.Button(bawah, text="Buka server untuk umum juga", command=self.umum).pack(side="right")
        self.tabel = ttk.Treeview(tab, columns=("nama", "sisa", "perangkat", "jumlah"), show="headings", height=4)
        for kol, judul, lebar in (("nama", "Untuk", 200), ("sisa", "Sisa waktu", 170), ("perangkat", "Perangkat", 90), ("jumlah", "File", 60)):
            self.tabel.heading(kol, text=judul)
            self.tabel.column(kol, width=lebar, stretch=kol == "nama")
        self.tabel.pack(fill="both", expand=True, pady=(6, 0))

    def buat(self):
        nama = self.v_nama.get().strip()
        if not nama:
            messagebox.showinfo("SuaraTeks", "Tulis dulu untuk siapa link ini.")
            return
        mesin = self.panel.mesin
        menyalakan = not mesin.hidup
        if menyalakan and not self.panel.ram_boleh():
            return
        try:
            h = mesin.minta("mesin_link_buat", {"nama": nama})
        except Exception as e:
            messagebox.showerror("SuaraTeks", f"Link belum dibuat: {e}")
            return
        self.v_link.set(f"{mesin.url}/#tamu={h['token']}")
        self.aktif += 1
        self.dibuat_pada = time.time()
        self.salin()
        if menyalakan:
            mesin.khusus = True
            mesin.nyalakan()
        self.v_nama.set("")
        self.panel.catat(f"Link untuk {nama} dibuat dan sudah disalin. Berlaku sampai {h['sampai']} WIB.")
        self.panel.segera.set()

    def salin(self):
        if self.v_link.get():
            self.panel.root.clipboard_clear()
            self.panel.root.clipboard_append(self.v_link.get())

    def isi(self, daftar):
        dipilih = self.tabel.selection()
        self.tabel.delete(*self.tabel.get_children())
        aktif = 0
        for d in daftar:
            sisa = int(d["sisa"])
            if int(d["dimatikan"]):
                teks = "Dimatikan"
            elif sisa <= 0:
                teks = "Habis"
            else:
                teks, aktif = f"{sisa // 3600} jam {sisa % 3600 // 60} menit", aktif + 1
            self.tabel.insert("", "end", iid=str(d["id"]), values=(d["nama"], teks, f"{d['perangkat']} dari 3", d["jumlah"]))
        if dipilih and self.tabel.exists(dipilih[0]):
            self.tabel.selection_set(dipilih[0])
        mesin = self.panel.mesin
        # semua link habis: server yang menyala hanya untuk tamu tidak perlu menyala lagi
        if self.aktif and not aktif and mesin.hidup and mesin.khusus and time.time() - self.dibuat_pada > 60:
            self.panel.catat("Tidak ada lagi link yang berlaku. Server dimatikan.")
            mesin.berhenti.set()
            threading.Thread(target=mesin.matikan, daemon=True).start()
        self.aktif = aktif

    def matikan(self):
        s = self.tabel.selection()
        if not s:
            messagebox.showinfo("SuaraTeks", "Klik dulu salah satu link.")
            return
        if not messagebox.askyesno("SuaraTeks", "Matikan link ini? Orangnya langsung keluar dan antreannya dibatalkan."):
            return
        try:
            self.panel.mesin.minta("mesin_link_matikan", {"id": int(s[0])})
        except Exception as e:
            messagebox.showerror("SuaraTeks", str(e))
            return
        self.dibuat_pada = 0
        self.panel.catat("Link dimatikan.")
        self.panel.segera.set()

    def umum(self):
        mesin = self.panel.mesin
        if mesin.hidup and not mesin.khusus:
            messagebox.showinfo("SuaraTeks", "Server sudah terbuka untuk umum.")
        elif mesin.hidup:
            mesin.khusus = False
            self.panel.catat("Server sekarang terbuka untuk umum juga (dalam 15 detik).")
        else:
            self.panel.ubah()
