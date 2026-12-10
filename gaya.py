"""Warna tombol. Biru = tombol utama, hijau = simpan, merah = membuang, abu-abu = lainnya."""
from tkinter import ttk

WARNA = {  # nama gaya: (latar, latar saat disorot, warna huruf)
    "TButton": ("#e4e7eb", "#d3d8de", "#1f2933"),
    "Utama.TButton": ("#1d6fe0", "#155ab8", "white"),
    "Simpan.TButton": ("#1e8e4e", "#17713e", "white"),
    "Buang.TButton": ("#d64545", "#b53333", "white"),
}

# kata di tulisan tombol yang menentukan warnanya (diperiksa berurutan)
ATURAN = (
    ("Buang", "Buang.TButton"),
    ("Simpan", "Simpan.TButton"),
    ("Gabungkan", "Simpan.TButton"),
    ("Sudah benar", "Simpan.TButton"),
    ("Mulai", "Utama.TButton"),
    ("Putar", "Utama.TButton"),
    ("Lanjutkan", "Utama.TButton"),
    ("Pilih File", "Utama.TButton"),
    ("Buka Rekaman", "Utama.TButton"),
    ("Gabung Baris", "Utama.TButton"),
    ("Pisah Baris", "Utama.TButton"),
)


def pasang(root):
    s = ttk.Style(root)
    s.theme_use("clam")  # tema bawaan Windows tidak bisa diberi warna
    for nama, (latar, sorot, huruf) in WARNA.items():
        tebal = "normal" if nama == "TButton" else "bold"
        s.configure(nama, background=latar, foreground=huruf, bordercolor=latar, lightcolor=latar,
                    darkcolor=latar, focuscolor=huruf, padding=(10, 5), font=("Segoe UI", 9, tebal))
        s.map(nama,
              background=[("disabled", "#eceef0"), ("pressed", sorot), ("active", sorot)],
              foreground=[("disabled", "#9aa3ad")],
              bordercolor=[("disabled", "#eceef0")], lightcolor=[("disabled", "#eceef0")],
              darkcolor=[("disabled", "#eceef0")])
    s.configure("Treeview", rowheight=24)
    s.map("Treeview", background=[("selected", "#1d6fe0")], foreground=[("selected", "white")])


def warnai(widget):
    for anak in widget.winfo_children():
        if isinstance(anak, ttk.Button):
            teks = str(anak.cget("text"))
            gaya = next((g for kata, g in ATURAN if kata in teks), None)
            if gaya:
                anak.config(style=gaya)
        warnai(anak)
