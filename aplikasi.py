"""Tampilan jendela untuk Whisper. Dibuka lewat Aplikasi SuaraTeks.bat"""
import os
import queue
import sys
import threading
import webbrowser
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from gaya import pasang, warnai
from dialek import ISTILAH, KAMUS, MODE, baca_mode, olah, opsi, siapkan, simpan_mode
from batas import PILIHAN, baca_maks, pecah_kata, simpan_maks
from kopi import WEB, JendelaKopi, pasang_popup
import pembicara

# pythonw tidak punya konsol, jadi print() harus dibuang ke suatu tempat
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

BAHASA = {"Indonesia": "id", "Inggris": "en", "Deteksi otomatis": None}


class Aplikasi:
    def __init__(self, root):
        self.root = root
        self.files = []
        self.model = None
        self.sibuk = False
        self.antrean = queue.Queue()

        root.title("SuaraTeks - Suara ke Teks")
        root.geometry("920x780")
        root.minsize(780, 640)
        self.tab = ttk.Notebook(root)
        self.tab.pack(fill="both", expand=True)
        hal = ttk.Frame(self.tab)
        hal_edit = ttk.Frame(self.tab)
        self.tab.add(hal, text="  Transkrip  ")
        self.tab.add(hal_edit, text="  Dengar & Perbaiki  ")
        from editor import EditorBanyak
        self.editor = EditorBanyak(hal_edit)
        root.protocol("WM_DELETE_WINDOW", self.tutup)
        pasang(root)
        root.after_idle(warnai, root)

        atas = ttk.Frame(hal, padding=10)
        atas.pack(fill="x")
        self.btn_pilih = ttk.Button(atas, text="Pilih File (bisa banyak)", command=self.pilih)
        self.btn_pilih.pack(side="left")
        self.lbl_file = ttk.Label(atas, text="Belum ada file")
        self.lbl_file.pack(side="left", padx=10)

        self.daftar = tk.Listbox(hal, height=5, activestyle="none")
        self.daftar.pack(fill="x", padx=10, pady=(0, 8))

        baris = ttk.Frame(hal, padding=(10, 0))
        baris.pack(fill="x")
        ttk.Label(baris, text="Bahasa:").pack(side="left")
        self.bahasa = ttk.Combobox(baris, values=list(BAHASA), state="readonly", width=18)
        self.bahasa.current(0)
        self.bahasa.pack(side="left", padx=6)
        ttk.Label(baris, text="Maks. per baris:").pack(side="left", padx=(8, 0))
        self.batas = ttk.Combobox(baris, values=list(PILIHAN), state="readonly", width=12)
        self.batas.set(next(k for k, v in PILIHAN.items() if v == baca_maks()))
        self.batas.bind("<<ComboboxSelected>>", lambda e: simpan_maks(PILIHAN[self.batas.get()]))
        self.batas.pack(side="left", padx=6)
        self.btn_mulai = ttk.Button(baris, text="Mulai", command=self.mulai, state="disabled")
        self.btn_mulai.pack(side="left", padx=6)

        logat = ttk.Frame(hal, padding=(10, 6, 10, 0))
        logat.pack(fill="x")
        ttk.Label(logat, text="Gaya bicara:").pack(side="left")
        self.mode = ttk.Combobox(logat, values=MODE, state="readonly", width=30)
        self.mode.set(baca_mode())
        self.mode.bind("<<ComboboxSelected>>", lambda e: simpan_mode(self.mode.get()))
        self.mode.pack(side="left", padx=6)
        ttk.Button(logat, text="Ubah Kamus", command=lambda: self.buka_teks(KAMUS)).pack(side="left", padx=(6, 0))
        ttk.Button(logat, text="Ubah Daftar Nama", command=lambda: self.buka_teks(ISTILAH)).pack(side="left", padx=6)
        ttk.Label(logat, text="Pembicara:").pack(side="left", padx=(8, 0))
        self.orang = ttk.Combobox(logat, values=list(pembicara.PILIHAN), state="readonly", width=11)
        self.orang.current(0)
        self.orang.pack(side="left", padx=6)
        self.progres = ttk.Progressbar(hal, maximum=100)
        self.progres.pack(fill="x", padx=10, pady=(10, 4))
        self.status = ttk.Label(hal, text="Pilih satu atau beberapa file audio/video.")
        self.status.pack(anchor="w", padx=10)

        bawah = ttk.Frame(hal, padding=10)
        bawah.pack(side="bottom", fill="x")
        ttk.Button(bawah, text="Salin Teks", command=self.salin).pack(side="left")
        ttk.Button(bawah, text="Buka Folder", command=self.buka_folder).pack(side="left", padx=6)
        ttk.Button(bawah, text="Dengar & Perbaiki", command=self.dengar).pack(side="left")
        ttk.Button(bawah, text="☕ Traktir Kopi", command=lambda: JendelaKopi(root)).pack(side="right")
        ttk.Button(bawah, text="📬 Kabar fitur baru", command=lambda: webbrowser.open(WEB)).pack(side="right", padx=6)

        self.teks = ScrolledText(hal, wrap="word", font=("Segoe UI", 11))
        self.teks.pack(fill="both", expand=True, padx=10, pady=(6, 0))

        self.root.after(100, self.cek_antrean)

    def pilih(self):
        paths = filedialog.askopenfilenames(
            title="Pilih rekaman (tahan Ctrl untuk memilih beberapa)",
            filetypes=[("Audio/Video", "*.mp3 *.wav *.m4a *.ogg *.opus *.flac *.aac *.mp4 *.mkv *.mov *.webm"),
                       ("Semua file", "*.*")])
        if paths:
            self.set_files(paths)

    def set_files(self, paths):
        self.files = [Path(p) for p in paths]
        self.daftar.delete(0, "end")
        for f in self.files:
            self.daftar.insert("end", f"Menunggu  -  {f.name}")
        self.lbl_file.config(text=f"{len(self.files)} file dipilih")
        self.btn_mulai.config(state="normal")
        self.status.config(text="Siap. Tekan Mulai.")

    def mulai(self):
        self.sibuk = True
        self.btn_mulai.config(state="disabled")
        self.btn_pilih.config(state="disabled")
        self.teks.delete("1.0", "end")
        self.progres["value"] = 0
        self.set_files(self.files)
        self.btn_mulai.config(state="disabled")
        self.status.config(text="Memuat model..." if self.model is None else "Memproses...")
        threading.Thread(target=self.kerja, args=(list(self.files), BAHASA[self.bahasa.get()], pembicara.PILIHAN[self.orang.get()]),
                         daemon=True).start()

    def kerja(self, files, bahasa, orang):
        # berjalan di thread terpisah: hanya boleh berkomunikasi lewat antrean
        try:
            from transkrip import waktu
            from editor import model_whisper
            from faster_whisper.audio import decode_audio
            from batas import tepatkan
            if self.model is None:
                self.model = model_whisper()
        except Exception as e:
            self.antrean.put(("gagal", str(e)))
            return
        gagal = []
        for n, file in enumerate(files):
            self.antrean.put(("file", n, "Diproses"))
            self.antrean.put(("status", f"Memproses {n + 1} dari {len(files)}: {file.name}"))
            self.antrean.put(("teks", f"=== {file.name} ===", n / len(files) * 100))
            try:
                sumber, giliran = decode_audio(str(file)), []
                if orang != 1:
                    self.antrean.put(("status", f"Mengenali pembicara: {file.name}"))
                    giliran = pembicara.kenali(sumber, orang)
                    self.antrean.put(("status", f"Memproses {n + 1} dari {len(files)}: {file.name}"))
                segments, info = self.model.transcribe(sumber, language=bahasa, vad_filter=True, condition_on_previous_text=False, word_timestamps=True, **opsi(baca_mode()))
                segments = tepatkan(segments, sumber)
                teks, srt, kata = [], [], []
                for i, (siapa, s) in enumerate(pembicara.baris_baru(segments, giliran, baca_maks()), 1):
                    kata += [w.start * 1000 for w in s.words or []]
                    isi = pembicara.tandai(olah(s.text.strip(), baca_mode()), siapa)
                    teks.append(isi)
                    srt.append(f"{i}\n{waktu(s.start)} --> {waktu(s.end)}\n{isi}\n")
                    bagian = min(1, s.end / info.duration)
                    self.antrean.put(("teks", isi, (n + bagian) / len(files) * 100))
                from editor import baca_srt, salin_hasil, simpan_kata, simpan_semua
                import tempfile
                with tempfile.TemporaryDirectory() as tmp:
                    sementara = Path(tmp) / "a.srt"
                    sementara.write_text("\n".join(srt), encoding="utf-8")
                    simpan_semua(file, baca_srt(sementara), transkrip_baru=True)
                    simpan_kata(file, kata)
                try:    # transkrip ulang: perbarui juga folder pilihan pengguna
                    salin_hasil(file)
                except OSError as e:
                    self.antrean.put(("teks", f"(Tidak bisa menyalin ke folder pilihan: {e})", (n + 1) / len(files) * 100))
                self.antrean.put(("file", n, "Selesai" if teks else "Tanpa suara"))
            except Exception as e:
                # satu file rusak tidak menghentikan antrean
                gagal.append(f"{file.name}: {e}")
                self.antrean.put(("file", n, "GAGAL"))
            self.antrean.put(("teks", "", (n + 1) / len(files) * 100))
        pesan = f"Selesai: {len(files) - len(gagal)} dari {len(files)} file. Hasil ada di folder Hasil (tombol Buka Folder)."
        self.antrean.put(("selesai", pesan))
        if gagal:
            self.antrean.put(("error", "\n\n".join(gagal)))

    def cek_antrean(self):
        while not self.antrean.empty():
            jenis, *data = self.antrean.get()
            if jenis == "status":
                self.status.config(text=data[0])
            elif jenis == "file":
                n, keadaan = data
                self.daftar.delete(n)
                self.daftar.insert(n, f"{keadaan}  -  {self.files[n].name}")
                self.daftar.see(n)
            elif jenis == "error":
                messagebox.showerror("Sebagian file gagal", data[0])
            elif jenis == "teks":
                self.teks.insert("end", data[0] + "\n")
                self.teks.see("end")
                self.progres["value"] = data[1]
            else:
                self.sibuk = False
                self.btn_mulai.config(state="normal")
                self.btn_pilih.config(state="normal")
                if jenis == "selesai":
                    self.progres["value"] = 100
                    self.status.config(text=data[0])
                else:
                    self.status.config(text="Gagal.")
                    messagebox.showerror("Gagal", data[0])
        self.root.after(100, self.cek_antrean)

    def dengar(self):
        self.tab.select(1)
        pilihan = self.daftar.curselection()
        if self.files and not self.sibuk:
            file = self.files[pilihan[0] if pilihan else 0]
            if file != self.editor.media:
                self.editor.buka(file)

    def tutup(self):
        if not self.editor.memotong and self.editor.boleh_buang():
            self.editor.tutup_audio()
            self.root.destroy()

    def buka_teks(self, berkas):
        siapkan()
        os.startfile(berkas)

    def salin(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.teks.get("1.0", "end").strip())
        self.status.config(text="Teks disalin.")

    def buka_folder(self):
        from editor import HASIL, folder_hasil
        folder = HASIL
        if self.files:
            pilihan = self.daftar.curselection()
            calon = folder_hasil(self.files[pilihan[0] if pilihan else 0])
            folder = calon if calon.exists() else HASIL
        folder.mkdir(parents=True, exist_ok=True)
        os.startfile(folder)


if __name__ == "__main__":
    root = tk.Tk()
    app = Aplikasi(root)
    pasang_popup(root)
    if len(sys.argv) > 1:
        app.set_files(sys.argv[1:])
    root.mainloop()
