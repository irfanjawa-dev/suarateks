"""Panel admin web SuaraTeks: nyalakan/matikan server, atur akses dan jam buka, balas permintaan jadwal."""
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import webbrowser
from datetime import timedelta
from pathlib import Path
from tkinter import messagebox, simpledialog, ttk
from urllib.error import HTTPError

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

from mesin import AKAR, BERKAS_SETELAN, FOLDER_LATIH, FOLDER_TRAKTIR, Mesin, kapasitas, sekarang_wib

from kabar_fitur import TabKabar
from link_khusus import TabLink
from cek_windows import TabCek

sys.path.insert(0, str(AKAR))
from gaya import pasang, warnai

STATUS = {"menunggu": "Aktif", "diterima": "Aktif", "ditolak": "Diblokir", "diblokir": "Diblokir"}
# aturan pop-up juga disimpan di laptop supaya aplikasi desktop mengikutinya
ATURAN_KOPI = Path(os.environ.get("SUARATEKS_KOPI_ATURAN", AKAR / "traktir.json"))


def alasan(e):
    """Pesan galat dari situs, bila ada."""
    if isinstance(e, HTTPError):
        try:
            return json.loads(e.read().decode("utf-8-sig"))["error"]
        except Exception:
            pass
    return str(e)


def jadwal_diminta(p):
    return f"{p['tanggal'][8:10]}/{p['tanggal'][5:7]} {p['dari']}-{p['sampai']}" if p.get("tanggal") else "-"


class Panel:
    def __init__(self, root):
        self.root = root
        self.antrean = queue.Queue()
        self.mesin = Mesin(catat=lambda t: self.antrean.put(("catat", t)))
        self.pesan = {}
        self.pengguna = {}
        self.sudah_diberi_tahu = set()
        self.segera = threading.Event()   # minta data terbaru tanpa menunggu
        self.jadwal = {"buka": "08:00", "tutup": "20:00", "libur_sampai": "", "catatan": ""}
        self.jadwal_terisi = False
        self.kopi_terisi = False
        self.nota = []
        self.dalam_jam = None

        root.title("SuaraTeks - Admin Web")
        root.geometry("780x680")
        root.minsize(700, 600)
        pasang(root)

        atas = ttk.Frame(root, padding=10)
        atas.pack(fill="x")
        self.status = tk.Label(atas, text="● Server web MATI", fg="#d64545", font=("Segoe UI", 14, "bold"))
        self.status.pack(side="left")
        self.tombol = ttk.Button(atas, text="Mulai server web", command=self.ubah)
        self.tombol.pack(side="right")
        ttk.Button(atas, text="Buka situs", command=lambda: webbrowser.open(self.mesin.url)).pack(side="right", padx=6)
        ttk.Label(root, padding=(10, 0), text="Server hanya berjalan selama jendela ini terbuka dan laptop tidak tidur.").pack(anchor="w")

        self.buku = ttk.Notebook(root)
        self.buku.pack(fill="both", expand=True, padx=10, pady=8)

        # tab Pengguna
        self.tab_pengguna = ttk.Frame(self.buku, padding=8)
        self.buku.add(self.tab_pengguna, text="Pengguna")
        ttk.Label(self.tab_pengguna, text="Semua akun DDApps boleh memakai. Blokir bila ada yang mencurigakan.").pack(anchor="w", pady=(0, 6))
        tombol = ttk.Frame(self.tab_pengguna)
        tombol.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(tombol, text="Blokir", command=lambda: self.atur("diblokir")).pack(side="left")
        ttk.Button(tombol, text="Buka blokir", command=lambda: self.atur("diterima")).pack(side="left", padx=6)
        self.tabel_pengguna = self.buat_tabel(self.tab_pengguna, (
            ("status", "Status", 80), ("nama", "Nama", 130), ("email", "Email", 220), ("jumlah", "File", 50),
            ("terakhir", "Terakhir pakai", 130)), "email")

        # tab Permintaan jadwal
        self.tab_pesan = ttk.Frame(self.buku, padding=8)
        self.buku.add(self.tab_pesan, text="Permintaan")
        tombol = ttk.Frame(self.tab_pesan)
        tombol.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(tombol, text="Buka & balas...", command=self.balas).pack(side="left")
        self.tabel = self.buat_tabel(self.tab_pesan, (
            ("status", "Status", 70), ("dari", "Dari", 130), ("jadwal", "Minta dipakai", 130), ("isi", "Keterangan", 320)), "isi")
        self.tabel.bind("<Double-1>", lambda e: self.balas())

        # tab Jadwal
        tab = ttk.Frame(self.buku, padding=12)
        self.buku.add(tab, text="Jam buka")
        self.v_buka, self.v_tutup = tk.StringVar(value="08:00"), tk.StringVar(value="20:00")
        self.v_libur = tk.BooleanVar(value=False)
        self.v_libur_tgl, self.v_libur_jam = tk.StringVar(), tk.StringVar(value="08:00")
        self.v_catatan = tk.StringVar()
        baris = ttk.Frame(tab)
        baris.pack(anchor="w")
        ttk.Label(baris, text="Server bisa dibuka dari jam").pack(side="left")
        ttk.Entry(baris, textvariable=self.v_buka, width=7).pack(side="left", padx=6)
        ttk.Label(baris, text="sampai").pack(side="left")
        ttk.Entry(baris, textvariable=self.v_tutup, width=7).pack(side="left", padx=6)
        ttk.Label(baris, text="WIB").pack(side="left")
        ttk.Checkbutton(tab, text="Umumkan di situs: server BELUM BISA dipakai", variable=self.v_libur).pack(anchor="w", pady=(12, 4))
        baris = ttk.Frame(tab)
        baris.pack(anchor="w")
        ttk.Label(baris, text="sampai tanggal (tahun-bulan-hari)").pack(side="left")
        ttk.Entry(baris, textvariable=self.v_libur_tgl, width=12).pack(side="left", padx=6)
        ttk.Label(baris, text="jam").pack(side="left")
        ttk.Entry(baris, textvariable=self.v_libur_jam, width=7).pack(side="left", padx=6)
        baris = ttk.Frame(tab)
        baris.pack(fill="x", pady=(8, 0))
        ttk.Label(baris, text="Alasan (boleh kosong)").pack(side="left")
        ttk.Entry(baris, textvariable=self.v_catatan).pack(side="left", fill="x", expand=True, padx=6)
        ttk.Button(tab, text="Simpan ke situs", command=self.simpan_jadwal).pack(anchor="w", pady=10)
        baris = ttk.Frame(tab)
        baris.pack(fill="x")
        ttk.Button(baris, text="Cek RAM laptop", command=self.cek_ram).pack(side="left")
        self.label_ram = ttk.Label(baris, text="", wraplength=520)
        self.label_ram.pack(side="left", padx=8)

        # tab Traktir Kopi
        tab = self.tab_kopi = ttk.Frame(self.buku, padding=8)
        self.buku.add(tab, text="Traktir Kopi")
        self.v_awal = tk.BooleanVar(value=False)
        self.v_menit = tk.StringVar(value="60")
        baris = ttk.Frame(tab)
        baris.pack(fill="x")
        ttk.Label(baris, text="Pop-up muncul sekali:").pack(side="left")
        ttk.Checkbutton(baris, text="saat pertama masuk", variable=self.v_awal).pack(side="left", padx=6)
        ttk.Label(baris, text="atau setelah dipakai").pack(side="left")
        ttk.Entry(baris, textvariable=self.v_menit, width=5).pack(side="left", padx=4)
        ttk.Label(baris, text="menit (0 = tidak)").pack(side="left")
        ttk.Button(baris, text="Simpan", command=self.simpan_kopi).pack(side="right")
        tombol = ttk.Frame(tab)
        tombol.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Button(tombol, text="Buka nota", command=self.buka_nota).pack(side="left")
        ttk.Button(tombol, text="Buka folder", command=lambda: self.buka_folder(FOLDER_TRAKTIR)).pack(side="left", padx=6)
        ttk.Button(tombol, text="Salin email yang mau dikabari", command=self.salin_kabar).pack(side="right")
        self.tabel_nota = self.buat_tabel(tab, (
            ("waktu", "Waktu", 130), ("nama", "Nama", 130), ("email", "Email", 200), ("nominal", "Nominal", 90), ("kabar", "Mau dikabari", 90)), "email")
        self.tabel_nota.bind("<Double-1>", lambda e: self.buka_nota())

        self.kabar = TabKabar(self)
        self.link = TabLink(self)
        self.cek = TabCek(self)

        latih = ttk.Frame(root, padding=(10, 0))
        latih.pack(fill="x")
        self.label_latih = ttk.Label(latih, text="")
        self.label_latih.pack(side="left")
        ttk.Button(latih, text="Buka folder data latih web", command=self.buka_latih).pack(side="right")

        ttk.Label(root, padding=(10, 6, 10, 4), text="Catatan kerja", font=("Segoe UI", 10, "bold")).pack(anchor="w")
        self.log = tk.Text(root, height=6, wrap="word", state="disabled", font=("Segoe UI", 9))
        self.log.pack(fill="x", padx=10, pady=(0, 10))

        warnai(root)
        root.protocol("WM_DELETE_WINDOW", self.tutup)
        threading.Thread(target=self.ambil_data, daemon=True).start()
        self.tampil_latih()
        self.isi_nota()
        self.detik()

    def buat_tabel(self, induk, kolom, melar):
        t = ttk.Treeview(induk, columns=[k[0] for k in kolom], show="headings", height=7)
        for kol, judul, lebar in kolom:
            t.heading(kol, text=judul)
            t.column(kol, width=lebar, stretch=kol == melar)
        t.tag_configure("baru", font=("Segoe UI", 9, "bold"), background="#fff3cd")
        t.pack(fill="both", expand=True)
        return t

    def ubah(self):
        if self.mesin.hidup:
            threading.Thread(target=self.mesin.matikan, daemon=True).start()
            self.mesin.berhenti.set()
        else:
            if not self.jam_buka() and not messagebox.askyesno(
                    "SuaraTeks", f"Sekarang di luar jam buka ({self.jadwal['buka']}-{self.jadwal['tutup']} WIB). Tetap nyalakan?"):
                return
            if not self.ram_boleh():
                return
            self.mesin.khusus = False
            self.mesin.nyalakan()

    def ram_boleh(self):
        k = kapasitas()
        return k["cukup"] or messagebox.askyesno(
            "SuaraTeks", f"Laptop sedang sibuk.\n{k['teks']}\n\nTutup aplikasi lain dulu, atau umumkan \"belum bisa dipakai\" di tab Jam buka.\n\nTetap nyalakan?")

    def jam_buka(self):
        return self.jadwal["buka"] <= sekarang_wib().strftime("%H:%M") < self.jadwal["tutup"]

    # ---------- jam buka ----------
    def simpan_jadwal(self):
        libur = f"{self.v_libur_tgl.get().strip()} {self.v_libur_jam.get().strip()}" if self.v_libur.get() else ""
        data = {"buka": self.v_buka.get().strip(), "tutup": self.v_tutup.get().strip(), "libur_sampai": libur, "catatan": self.v_catatan.get()}

        def kirim():
            try:
                self.antrean.put(("jadwal", self.mesin.minta("mesin_jadwal", data)))
                self.antrean.put(("catat", "Jam buka tersimpan di situs."))
            except Exception as e:
                self.antrean.put(("catat", f"Jam buka belum tersimpan: {alasan(e)}"))
        threading.Thread(target=kirim, daemon=True).start()

    def isi_jadwal(self, j):
        self.jadwal = j
        if self.jadwal_terisi:
            return   # jangan menimpa yang sedang diketik admin
        self.jadwal_terisi = True
        self.v_buka.set(j["buka"])
        self.v_tutup.set(j["tutup"])
        self.v_libur.set(bool(j["libur_sampai"]))
        besok = (sekarang_wib() + timedelta(days=1)).strftime("%Y-%m-%d")
        self.v_libur_tgl.set(j["libur_sampai"][:10] or besok)
        self.v_libur_jam.set(j["libur_sampai"][11:] or j["buka"])
        self.v_catatan.set(j["catatan"])

    def cek_ram(self):
        k = kapasitas()
        if self.mesin.hidup:
            saran = "Server sedang menyala."
        else:
            saran = "Cukup, server bisa dinyalakan." if k["cukup"] else "Kurang. Tutup aplikasi lain, atau balas pengguna \"belum bisa\"."
        self.label_ram.config(text=f"{k['teks']}. {saran}")

    def ambil_data(self):
        while True:
            self.segera.clear()
            for jenis, aksi, kunci in (("pengguna", "mesin_akses", "akses"), ("pesan", "mesin_pesan", "pesan")):
                try:
                    self.antrean.put((jenis, self.mesin.minta(aksi)[kunci]))
                except Exception:
                    pass
            try:
                self.antrean.put(("jadwal", self.mesin.minta("mesin_jadwal")))
                self.antrean.put(("kopi", self.mesin.minta("mesin_kopi")))
            except Exception:
                pass
            try:
                self.antrean.put(("link", self.mesin.minta("mesin_link")["link"]))
            except Exception:
                pass
            try:
                baru = self.mesin.ambil_nota()
                if baru:
                    self.antrean.put(("nota", baru))
            except Exception as e:
                self.antrean.put(("catat", f"Nota belum bisa diambil: {e}"))
            self.segera.wait(20)

    def catat(self, teks):
        self.log.config(state="normal")
        self.log.insert("end", f"{time.strftime('%H:%M:%S')}  {teks}\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def detik(self):
        while not self.antrean.empty():
            jenis, data = self.antrean.get()
            if jenis == "catat":
                self.catat(data)
                self.tampil_latih()
            elif jenis == "pengguna":
                self.isi_pengguna(data)
            elif jenis == "jadwal":
                self.isi_jadwal(data)
            elif jenis == "link":
                self.link.isi(data)
            elif jenis == "kopi":
                self.isi_kopi(data)
            elif jenis == "nota":
                for n in data:
                    self.catat(f"NOTA Traktir Kopi dari {n['nama']} ({n['email']}).")
                self.isi_nota()
                self.beri_tahu()
            else:
                self.isi_pesan(data)
        # tepat saat jam tutup, server dimatikan otomatis
        kini = self.jam_buka()
        if self.dalam_jam and not kini and self.mesin.hidup and not self.mesin.khusus:
            if self.link.aktif:
                self.mesin.khusus = True
                self.catat(f"Sudah jam tutup ({self.jadwal['tutup']} WIB). Server tinggal melayani tamu link khusus.")
            else:
                self.catat(f"Sudah jam tutup ({self.jadwal['tutup']} WIB). Server dimatikan.")
                self.mesin.berhenti.set()
                threading.Thread(target=self.mesin.matikan, daemon=True).start()
        self.dalam_jam = kini
        if not self.mesin.hidup:
            teks, warna = "● Server web MATI", "#d64545"
        elif self.mesin.tersambung and self.mesin.khusus:
            teks, warna = f"● MENYALA khusus link  (antrean: {self.mesin.antre})", "#1d6fe0"
        elif self.mesin.tersambung:
            teks, warna = f"● Server web MENYALA  (antrean: {self.mesin.antre})", "#1e8e4e"
        else:
            teks, warna = "● Sedang menyalakan...", "#b7791f"
        self.status.config(text=teks, fg=warna)
        self.tombol.config(text="Matikan server web" if self.mesin.hidup else "Mulai server web")
        self.root.after(500, self.detik)

    # ---------- pengguna ----------
    def isi_pengguna(self, daftar):
        dipilih = self.tabel_pengguna.selection()
        self.pengguna = {p["email"]: p for p in daftar}
        self.tabel_pengguna.delete(*self.tabel_pengguna.get_children())
        for p in daftar:
            self.tabel_pengguna.insert("", "end", iid=p["email"], values=(
                STATUS.get(p["status"], p["status"]), p["nama"] or "(belum masuk)", p["email"], p["jumlah"], p["terakhir"] or "-"))
        if dipilih and self.tabel_pengguna.exists(dipilih[0]):
            self.tabel_pengguna.selection_set(dipilih[0])

    def atur(self, status):
        s = self.tabel_pengguna.selection()
        if not s:
            messagebox.showinfo("SuaraTeks", "Klik dulu salah satu pengguna.")
            return
        if status == "diblokir" and not messagebox.askyesno("SuaraTeks", f"Blokir {s[0]}?\nAntreannya ikut dibatalkan."):
            return
        self.kirim_atur(s[0], status)

    def kirim_atur(self, email, status):
        def kirim():
            try:
                self.mesin.minta("mesin_akses_atur", {"email": email, "status": status})
                self.antrean.put(("catat", f"{email}: {STATUS[status].lower()}."))
            except Exception as e:
                self.antrean.put(("catat", f"Gagal mengubah {email}. Periksa alamat email dan internet ({e})."))
            self.segera.set()
        threading.Thread(target=kirim, daemon=True).start()

    # ---------- data latih ----------
    def tampil_latih(self):
        try:
            d = json.loads((FOLDER_LATIH / "daftar.json").read_text(encoding="utf-8"))
            teks = f"Data latih dari pengguna web: {len(d)} baris, {sum(x['detik'] for x in d.values()) / 60:.1f} menit"
        except FileNotFoundError:
            teks = "Data latih dari pengguna web: belum ada"
        except Exception:
            teks = "Data latih web: daftar.json rusak, periksa foldernya"
        self.label_latih.config(text=teks)

    def buka_latih(self):
        FOLDER_LATIH.mkdir(parents=True, exist_ok=True)
        os.startfile(FOLDER_LATIH)

    # ---------- Traktir Kopi ----------
    def buka_folder(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)

    def isi_nota(self):
        try:
            self.nota = json.loads((FOLDER_TRAKTIR / "daftar.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.nota = []
        except Exception:
            self.catat("Traktir\\daftar.json rusak, periksa foldernya.")
            return
        self.tabel_nota.delete(*self.tabel_nota.get_children())
        for i in range(len(self.nota) - 1, -1, -1):
            n = self.nota[i]
            nominal = f"Rp{n['nominal']:,}".replace(",", ".") if n["nominal"] else "-"
            self.tabel_nota.insert("", "end", iid=str(i), values=(n["waktu"], n["nama"], n["email"], nominal, "Ya" if n["kabar"] else "-"))

    def buka_nota(self):
        s = self.tabel_nota.selection()
        if not s:
            messagebox.showinfo("SuaraTeks", "Klik dulu salah satu nota.")
            return
        berkas = FOLDER_TRAKTIR / self.nota[int(s[0])]["file"]
        if berkas.suffix not in (".jpg", ".png", ".webp"):
            messagebox.showwarning("SuaraTeks", "File ini bukan gambar, jadi tidak dibuka.")
            return
        os.startfile(berkas)

    def isi_kopi(self, a):
        self.tulis_aturan_kopi(a)
        if self.kopi_terisi:
            return
        self.kopi_terisi = True
        self.v_awal.set(a["awal"])
        self.v_menit.set(str(a["menit"]))

    def tulis_aturan_kopi(self, a):
        try:
            ATURAN_KOPI.write_text(json.dumps({"awal": a["awal"], "menit": a["menit"]}), encoding="utf-8")
        except OSError as e:
            self.catat(f"Aturan untuk aplikasi desktop belum tersimpan: {e}")

    def simpan_kopi(self):
        menit = self.v_menit.get().strip()
        if not menit.isdigit():
            messagebox.showinfo("SuaraTeks", "Menit diisi angka, contoh 60.")
            return
        data = {"awal": self.v_awal.get(), "menit": int(menit)}

        def kirim():
            try:
                self.antrean.put(("kopi", self.mesin.minta("mesin_kopi", data)))
                self.antrean.put(("catat", "Aturan pop-up Traktir Kopi tersimpan (web dan desktop)."))
            except Exception as e:
                self.antrean.put(("catat", f"Aturan belum tersimpan: {alasan(e)}"))
        threading.Thread(target=kirim, daemon=True).start()

    def salin_kabar(self):
        try:
            daftar = self.mesin.minta("mesin_kabar")["kabar"]
        except Exception as e:
            messagebox.showerror("SuaraTeks", alasan(e))
            return
        if daftar:
            self.root.clipboard_clear()
            self.root.clipboard_append(", ".join(d["email"] for d in daftar))
        messagebox.showinfo("SuaraTeks", f"{len(daftar)} email disalin." if daftar else "Belum ada yang minta dikabari.")

    # ---------- permintaan jadwal ----------
    def isi_pesan(self, daftar):
        dipilih = self.tabel.selection()
        self.pesan = {str(p["id"]): p for p in daftar}
        self.tabel.delete(*self.tabel.get_children())
        baru = False
        for p in daftar:
            belum = not p["balasan"]
            self.tabel.insert("", "end", iid=str(p["id"]), tags=("baru",) if belum else (), values=(
                "Baru" if belum else "Dibalas", p["nama"], jadwal_diminta(p), p["isi"].replace("\n", " ")))
            if belum and ("pesan", p["id"]) not in self.sudah_diberi_tahu:
                self.sudah_diberi_tahu.add(("pesan", p["id"]))
                self.catat(f"PERMINTAAN JADWAL baru dari {p['nama']} ({jadwal_diminta(p)}).")
                baru = True
        if dipilih and self.tabel.exists(dipilih[0]):
            self.tabel.selection_set(dipilih[0])
        jumlah = sum(not p["balasan"] for p in daftar)
        self.buku.tab(self.tab_pesan, text=f"Permintaan ({jumlah} baru)" if jumlah else "Permintaan")
        if baru:
            self.beri_tahu()

    def balas(self):
        s = self.tabel.selection()
        if not s:
            messagebox.showinfo("SuaraTeks", "Klik dulu salah satu permintaan.")
            return
        FormBalas(self, self.pesan[s[0]])

    def beri_tahu(self):
        """Bunyi dan kedipkan jendela di taskbar, tanpa merebut layar."""
        self.root.bell()
        try:
            import ctypes
            ctypes.windll.user32.FlashWindow(int(self.root.wm_frame(), 16), True)
        except Exception:
            pass

    def tutup(self):
        if self.mesin.hidup:
            if not messagebox.askyesno("SuaraTeks", "Menutup jendela ini akan MEMATIKAN server web. Lanjutkan?"):
                return
            self.mesin.matikan()
        self.root.destroy()


class FormBalas:
    """Jendela balasan: situs yang mengirim emailnya, admin cukup menekan Kirim."""

    def __init__(self, panel, p):
        self.panel, self.p = panel, p
        j = self.jendela = tk.Toplevel(panel.root)
        j.title(f"Balas {p['nama']}")
        j.geometry("560x520")
        j.transient(panel.root)
        isi = ttk.Frame(j, padding=12)
        isi.pack(fill="both", expand=True)
        ke = p["email_balas"] or p["email"]
        rincian = f"Dari: {p['nama']} (akun {p['email']})\nBalasan dikirim ke: {ke}\nMinta dipakai: {jadwal_diminta(p)} WIB\nKeterangan: {p['isi'] or '-'}"
        if p["balasan"]:
            rincian += f"\n\nSudah dibalas:\n{p['balasan']}"
        ttk.Label(isi, text=rincian, wraplength=520, justify="left").pack(anchor="w")

        k = kapasitas()
        saran = "server sedang menyala" if panel.mesin.hidup else ("cukup" if k["cukup"] else "KURANG, sebaiknya jawab belum bisa")
        ttk.Label(isi, text=f"{k['teks']} → {saran}.", wraplength=520).pack(anchor="w", pady=(8, 0))

        self.bisa = tk.BooleanVar(value=panel.mesin.hidup or k["cukup"])
        pilih = ttk.Frame(isi)
        pilih.pack(anchor="w", pady=(8, 4))
        ttk.Radiobutton(pilih, text="Bisa dipakai", variable=self.bisa, value=True, command=self.ubah).pack(side="left")
        ttk.Radiobutton(pilih, text="Belum bisa", variable=self.bisa, value=False, command=self.ubah).pack(side="left", padx=12)

        self.tanggal = tk.StringVar(value=p["tanggal"] or sekarang_wib().strftime("%Y-%m-%d"))
        self.dari = tk.StringVar(value=p["dari"] or panel.jadwal["buka"])
        self.sampai = tk.StringVar(value=p["sampai"] or panel.jadwal["tutup"])
        baris = ttk.Frame(isi)
        baris.pack(anchor="w")
        self.label_tgl = ttk.Label(baris, text="")
        self.label_tgl.pack(side="left")
        ttk.Entry(baris, textvariable=self.tanggal, width=12).pack(side="left", padx=6)
        self.bagian_dari = ttk.Frame(baris)
        ttk.Label(self.bagian_dari, text="jam").pack(side="left")
        ttk.Entry(self.bagian_dari, textvariable=self.dari, width=7).pack(side="left", padx=6)
        self.label_sampai = ttk.Label(baris, text="")
        self.label_sampai.pack(side="left")
        ttk.Entry(baris, textvariable=self.sampai, width=7).pack(side="left", padx=6)
        ttk.Label(baris, text="WIB").pack(side="left")

        ttk.Label(isi, text="Pesan tambahan (boleh kosong)").pack(anchor="w", pady=(10, 4))
        self.teks = tk.Text(isi, height=5, wrap="word", font=("Segoe UI", 10))
        self.teks.pack(fill="both", expand=True)
        bawah = ttk.Frame(isi)
        bawah.pack(fill="x", pady=(10, 0))
        self.tombol = ttk.Button(bawah, text="Kirim balasan lewat email", command=self.kirim)
        self.tombol.pack(side="right")
        ttk.Button(bawah, text="Tutup", command=j.destroy).pack(side="right", padx=6)
        self.ubah()
        warnai(j)

    def ubah(self):
        if self.bisa.get():
            self.label_tgl.config(text="Tanggal")
            self.bagian_dari.pack(side="left", before=self.label_sampai)
            self.label_sampai.config(text="sampai")
        else:
            self.label_tgl.config(text="Belum bisa sampai tanggal")
            self.bagian_dari.pack_forget()
            self.label_sampai.config(text="jam")

    def kirim(self):
        panel, p = self.panel, self.p
        data = {"id": p["id"], "bisa": self.bisa.get(), "tanggal": self.tanggal.get().strip(), "dari": self.dari.get().strip(),
                "sampai": self.sampai.get().strip(), "pesan": self.teks.get("1.0", "end").strip()}
        akun = panel.pengguna.get(p["email"].lower())
        if data["bisa"] and akun and STATUS.get(akun["status"]) == "Diblokir" and messagebox.askyesno(
                "SuaraTeks", f"{p['nama']} sedang diblokir. Buka blokirnya?", parent=self.jendela):
            panel.kirim_atur(p["email"].lower(), "diterima")
        self.tombol.config(state="disabled", text="Mengirim...")
        hasil = queue.Queue()

        def jalan():
            try:
                hasil.put((True, panel.mesin.minta("mesin_balas", data)["ke"]))
            except Exception as e:
                hasil.put((False, alasan(e)))

        def tunggu():
            if hasil.empty():
                self.jendela.after(300, tunggu)
                return
            ok, keterangan = hasil.get()
            if ok:
                panel.catat(f"Balasan terkirim ke {keterangan}.")
                panel.segera.set()
                self.jendela.destroy()
            else:
                self.tombol.config(state="normal", text="Kirim balasan lewat email")
                messagebox.showerror("SuaraTeks", keterangan, parent=self.jendela)

        threading.Thread(target=jalan, daemon=True).start()
        tunggu()


if __name__ == "__main__":
    root = tk.Tk()
    if not BERKAS_SETELAN.exists():
        root.withdraw()
        messagebox.showerror("SuaraTeks", f"Setelan web belum ada:\n{BERKAS_SETELAN}\n\nJalankan web\\perintah\\pasang-hosting.ps1 dulu.")
        sys.exit(1)
    Panel(root)
    root.mainloop()
