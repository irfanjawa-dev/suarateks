"""Tab "Cek Windows" di panel admin: pemeriksaan keamanan laptop, otomatis tiap 3 hari.

Hanya membaca keadaan, tidak mengubah pengaturan apa pun. Kalau panel tertutup saat jadwalnya lewat,
pemeriksaan langsung jalan begitu panel dibuka.
"""
import json
import os
import subprocess
import threading
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import ttk

JEDA = timedelta(days=3)
CATATAN = Path(os.environ.get("SUARATEKS_CEK", Path.home() / "SuaraTeksData" / "cek_windows.json"))
PERINTAH = r"""
$h = @{}
try { $h.firewall_mati = @(Get-NetFirewallProfile | Where-Object { "$($_.Enabled)" -ne 'True' } | ForEach-Object { $_.Name }) } catch {}
try { $d = Get-MpComputerStatus; $h.antivirus = [bool]$d.RealTimeProtectionEnabled; $h.umur_antivirus = [int]$d.AntivirusSignatureAge } catch {}
try { $u = New-Object -ComObject Microsoft.Update.Session; $h.pembaruan = @($u.CreateUpdateSearcher().Search("IsInstalled=0 and IsHidden=0 and Type='Software'").Updates | ForEach-Object { $_.Title }) } catch {}
try { $h.perlu_restart = [bool](New-Object -ComObject Microsoft.Update.SystemInfo).RebootRequired } catch {}
try { $h.sisa_gb = [math]::Round((Get-PSDrive C).Free / 1GB, 1) } catch {}
$h | ConvertTo-Json -Compress
"""


def periksa():
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PERINTAH],
                       capture_output=True, text=True, errors="replace", timeout=300, creationflags=0x08000000)
    return json.loads(r.stdout.strip().splitlines()[-1])


def nilai(h):
    """Daftar (aman atau tidak, kalimat) dari hasil pemeriksaan. None = tidak bisa dicek."""
    baris = []
    mati = h.get("firewall_mati")
    if mati is None:
        baris.append((None, "Firewall tidak bisa dicek."))
    else:
        mati = mati if isinstance(mati, list) else [mati]
        baris.append((False, "Firewall MATI. Nyalakan di Windows Security.") if mati else (True, "Firewall aktif."))
    if "antivirus" not in h:
        baris.append((None, "Antivirus Windows tidak bisa dicek."))
    elif not h["antivirus"]:
        baris.append((False, "Perlindungan antivirus Windows MATI."))
    elif h.get("umur_antivirus", 0) > 7:
        baris.append((False, f"Data antivirus sudah {h['umur_antivirus']} hari tidak diperbarui."))
    else:
        baris.append((True, "Antivirus aktif dan terbaru."))
    baru = h.get("pembaruan")
    if baru is None:
        baris.append((None, "Pembaruan Windows tidak bisa dicek (cek internet)."))
    else:
        baru = baru if isinstance(baru, list) else [baru]
        baris.append((False, f"Ada {len(baru)} pembaruan Windows belum dipasang.") if baru else (True, "Windows sudah terbaru."))
    if h.get("perlu_restart"):
        baris.append((False, "Laptop perlu di-restart untuk menyelesaikan pembaruan."))
    if h.get("sisa_gb", 100) < 10:
        baris.append((False, f"Ruang drive C tinggal {h['sisa_gb']} GB."))
    return baris


class TabCek:
    def __init__(self, panel):
        self.panel = panel
        self.berjalan = False
        self.selesai = None
        try:
            self.catatan = json.loads(CATATAN.read_text(encoding="utf-8"))
        except Exception:
            self.catatan = {}
        tab = ttk.Frame(panel.buku, padding=8)
        panel.buku.add(tab, text="Cek Windows")
        ttk.Label(tab, text="Laptop ini menjadi server, jadi keamanannya dicek otomatis tiap 3 hari.", wraplength=700).pack(anchor="w")
        self.v_waktu = tk.StringVar()
        ttk.Label(tab, textvariable=self.v_waktu).pack(anchor="w", pady=(6, 4))
        self.teks = tk.Text(tab, height=8, wrap="word", state="disabled", relief="flat")
        self.teks.pack(fill="both", expand=True)
        bawah = ttk.Frame(tab)
        bawah.pack(fill="x", pady=(6, 0))
        self.tombol = ttk.Button(bawah, text="Cek sekarang", command=self.mulai)
        self.tombol.pack(side="left")
        ttk.Button(bawah, text="Buka Windows Update", command=lambda: os.startfile("ms-settings:windowsupdate")).pack(side="right")
        self.tampil()
        panel.root.after(5000, self.jadwal)

    def jatuh_tempo(self):
        try:
            return datetime.now() - datetime.fromisoformat(self.catatan["waktu"]) >= JEDA
        except Exception:
            return True

    def jadwal(self):
        if self.jatuh_tempo():
            self.mulai()
        self.panel.root.after(3600_000, self.jadwal)

    def mulai(self):
        if self.berjalan:
            return
        self.berjalan = True
        self.tombol.config(state="disabled")
        self.v_waktu.set("Sedang memeriksa, bisa sampai 1-2 menit...")

        def kerja():
            try:
                self.selesai = {"waktu": datetime.now().isoformat(timespec="minutes"), "hasil": periksa()}
            except Exception as e:
                self.selesai = {"galat": str(e)}

        threading.Thread(target=kerja, daemon=True).start()
        self.panel.root.after(1000, self.tunggu)

    def tunggu(self):
        if self.selesai is None:
            self.panel.root.after(1000, self.tunggu)
            return
        h, self.selesai, self.berjalan = self.selesai, None, False
        self.tombol.config(state="normal")
        if "galat" in h:
            self.v_waktu.set("Pemeriksaan gagal. Coba lagi dengan tombol Cek sekarang.")
            self.panel.catat(f"Cek Windows gagal: {h['galat']}")
            return
        self.catatan = h
        CATATAN.parent.mkdir(parents=True, exist_ok=True)
        CATATAN.write_text(json.dumps(h), encoding="utf-8")
        self.tampil()
        masalah = [t for aman, t in nilai(h["hasil"]) if aman is False]
        self.panel.catat("Cek Windows: " + (" ".join(masalah) if masalah else "semua aman."))

    def tampil(self):
        baris = []
        if self.catatan.get("hasil") is not None:
            waktu = datetime.fromisoformat(self.catatan["waktu"])
            self.v_waktu.set(f"Terakhir dicek {waktu:%d-%m-%Y %H:%M}. Berikutnya {waktu + JEDA:%d-%m-%Y}.")
            tanda = {True: "✔", False: "✖", None: "?"}
            baris = [f"{tanda[aman]}  {t}" for aman, t in nilai(self.catatan["hasil"])]
        else:
            self.v_waktu.set("Belum pernah dicek.")
        self.teks.config(state="normal")
        self.teks.delete("1.0", "end")
        self.teks.insert("1.0", "\n".join(baris))
        self.teks.config(state="disabled")
