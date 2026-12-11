"""Mesin web SuaraTeks: laptop ini mengambil antrean dari situs, mentranskrip, lalu mengirim hasilnya.
Memakai modul aplikasi desktop (transkrip, dialek, batas, editor) tanpa mengubahnya."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

AKAR = Path(__file__).resolve().parent.parent   # folder aplikasi
sys.path.insert(0, str(AKAR))
sys.path.insert(0, str(AKAR / "web"))
from aman import baca_audio, buka_url, nota_sah  # noqa: E402
BERKAS_SETELAN = Path(os.environ.get("SUARATEKS_SETELAN", Path.home() / "SuaraTeksData" / "web.json"))
# data latih kiriman pengguna web dipisah dari milik admin, supaya bisa diperiksa dulu
FOLDER_LATIH = Path(os.environ.get("SUARATEKS_LATIH", AKAR / "Data latih" / "web"))
FOLDER_TRAKTIR = Path(os.environ.get("SUARATEKS_TRAKTIR", AKAR / "Traktir"))   # nota Traktir Kopi


WIB = timezone(timedelta(hours=7))
# perkiraan kebutuhan model large-v3-turbo, dengan sedikit cadangan
PERLU_RAM_GB = 3.0
PERLU_VRAM_GB = 2.5


def sekarang_wib():
    return datetime.now(WIB)


def kapasitas():
    """RAM dan memori kartu grafis yang masih kosong (GB). cukup=False berarti sebaiknya server tidak dinyalakan."""
    import ctypes

    class Memori(ctypes.Structure):
        _fields_ = [("panjang", ctypes.c_ulong), ("persen", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "kosong", "t2", "k2", "t3", "k3", "k4")]

    m = Memori()
    m.panjang = ctypes.sizeof(m)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    ram, ram_total = m.kosong / 1024 ** 3, m.total / 1024 ** 3
    vram = None
    try:
        keluaran = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True, timeout=15, check=True,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        vram = float(keluaran.splitlines()[0]) / 1024
    except Exception:
        pass
    cukup = ram >= PERLU_RAM_GB and (vram is None or vram >= PERLU_VRAM_GB)
    teks = f"RAM kosong {ram:.1f} dari {ram_total:.1f} GB"
    teks += ", kartu grafis tidak terbaca" if vram is None else f", memori grafis kosong {vram:.1f} GB"
    return {"cukup": cukup, "ram": ram, "vram": vram, "teks": teks}


def baca_setelan():
    d = json.loads(BERKAS_SETELAN.read_text(encoding="utf-8-sig"))
    return d["url"].rstrip("/"), d["kunci"]


class Mesin:
    def __init__(self, catat=print):
        self.url, self.kunci = baca_setelan()
        self.catat = catat
        self.model = None
        self.berhenti = threading.Event()
        self.berhenti.set()
        self.thread = []
        self.antre = 0
        self.tersambung = False
        self.khusus = False   # True: hanya melayani tamu link khusus

    # ---------- jaringan ----------
    def minta(self, aksi, data=None, mentah=False):
        req = urllib.request.Request(
            f"{self.url}/api.php?a={aksi}",
            data=None if data is None else json.dumps(data).encode(),
            headers={"X-Kunci-Mesin": self.kunci, "Content-Type": "application/json", "User-Agent": "SuaraTeks-Mesin/1.0"})
        isi = buka_url(req, 120)
        return isi if mentah else json.loads(isi.decode("utf-8-sig"))

    # ---------- nyala / mati ----------
    @property
    def hidup(self):
        return not self.berhenti.is_set()

    def nyalakan(self):
        if self.hidup:
            return
        if any(t.is_alive() for t in self.thread):
            self.catat("Masih menyelesaikan file sebelumnya, tunggu sebentar.")
            return
        self.berhenti = threading.Event()
        self.thread = [threading.Thread(target=f, args=(self.berhenti,), daemon=True) for f in (self._detak, self._kerja)]
        for t in self.thread:
            t.start()

    def matikan(self):
        self.berhenti.set()
        try:
            self.minta("mesin_detak", {"hidup": False})
            self.catat("Server web dimatikan.")
        except Exception as e:
            self.catat(f"Gagal memberi tahu situs ({e}). Situs akan menganggap mati dalam 1 menit.")

    def _detak(self, stop):
        # menunggu model siap dulu, supaya situs tidak menerima unggahan terlalu cepat
        while not stop.is_set():
            if self.model is not None:
                try:
                    kabar = {"hidup": True, "khusus": self.khusus}
                    try:
                        kabar["kamus"] = (AKAR / "kamus.txt").read_text(encoding="utf-8-sig", errors="replace")
                    except OSError:
                        pass
                    r = self.minta("mesin_detak", kabar)
                    if stop.is_set():   # dimatikan saat detak sedang dikirim
                        self.minta("mesin_detak", {"hidup": False})
                        return
                    self.antre = r.get("antre", 0)
                    if not self.tersambung:
                        self.catat("Server web MENYALA khusus tamu link." if self.khusus else "Server web MENYALA. Pengguna sudah bisa mengunggah.")
                    self.tersambung = True
                except Exception as e:
                    if self.tersambung:
                        self.catat(f"Sambungan ke situs terputus: {e}")
                    self.tersambung = False
                stop.wait(15)
            else:
                stop.wait(1)
        self.tersambung = False

    def _kerja(self, stop):
        if self.model is None:
            self.catat("Memuat model Whisper...")
            try:
                from transkrip import muat_model
                self.model = muat_model()
            except Exception as e:
                self.catat(f"Model gagal dimuat: {e}")
                stop.set()
                return
        while not stop.is_set():
            try:
                tugas = self.minta("mesin_ambil", {"khusus": self.khusus}).get("tugas")
            except urllib.error.HTTPError as e:
                self.catat("Kunci mesin ditolak situs." if e.code == 401 else f"Situs galat {e.code}.")
                tugas = None
                stop.wait(25)
            except Exception as e:
                self.catat(f"Tidak bisa menghubungi situs: {e}")
                tugas = None
                stop.wait(10)
            if tugas:
                self.proses(tugas)
            else:
                try:
                    self.ambil_latih()
                except Exception as e:
                    self.catat(f"Data latih belum bisa diambil: {e}")
                    stop.wait(30)
                stop.wait(5)

    # ---------- data latih kiriman pengguna ----------
    def ambil_latih(self):
        daftar_server = self.minta("mesin_latih").get("latih", [])
        if not daftar_server:
            return
        berkas_daftar = FOLDER_LATIH / "daftar.json"
        try:
            daftar = json.loads(berkas_daftar.read_text(encoding="utf-8"))
        except FileNotFoundError:
            daftar = {}   # file rusak sengaja menimbulkan error, supaya data tidak tertimpa
        (FOLDER_LATIH / "suara").mkdir(parents=True, exist_ok=True)
        for d in daftar_server:
            kunci = hashlib.sha1(f"{d['email']}|{d['kunci']}".encode()).hexdigest()[:16]
            suara = FOLDER_LATIH / "suara" / f"{kunci}.wav"
            suara.write_bytes(self.minta(f"mesin_latih_berkas&id={int(d['id'])}", mentah=True))
            daftar[kunci] = {"suara": f"suara/{suara.name}", "teks": d["teks"],
                             "detik": round((int(d["akhir"]) - int(d["mulai"])) / 1000, 2),
                             "sumber": d["sumber"], "mulai_ms": int(d["mulai"]), "mode": d["mode"], "dari": d["email"]}
            sementara = FOLDER_LATIH / "daftar.tmp"
            sementara.write_text(json.dumps(daftar, ensure_ascii=False, indent=1), encoding="utf-8")
            sementara.replace(berkas_daftar)
            # baru dihapus dari server setelah tersimpan di laptop
            self.minta("mesin_latih_selesai", {"id": int(d["id"])})
        self.catat(f"Data latih dari pengguna diterima: {len(daftar_server)} baris.")

    # ---------- nota Traktir Kopi ----------
    def ambil_nota(self):
        """Pindahkan nota dari situs ke laptop. Mengembalikan daftar nota yang baru."""
        daftar_server = self.minta("mesin_nota").get("nota", [])
        if not daftar_server:
            return []
        berkas_daftar = FOLDER_TRAKTIR / "daftar.json"
        try:
            daftar = json.loads(berkas_daftar.read_text(encoding="utf-8"))
        except FileNotFoundError:
            daftar = []   # file rusak sengaja menimbulkan error, supaya tidak tertimpa
        (FOLDER_TRAKTIR / "nota").mkdir(parents=True, exist_ok=True)
        baru = []
        for d in daftar_server:
            akhiran = d["berkas"].rsplit(".", 1)[-1]
            if akhiran not in ("jpg", "png", "webp"):
                continue
            nama = f"{d['dibuat'][:10]}-{int(d['id'])}-{d['berkas'][:8]}.{akhiran}"
            if not nama.replace("-", "").replace(".", "").isalnum():
                continue
            isi = self.minta(f"mesin_nota_berkas&id={int(d['id'])}", mentah=True)
            if not nota_sah(isi, akhiran):
                self.catat(f"Nota dari {d['email']} ditolak: isinya bukan gambar.")
                self.minta("mesin_nota_selesai", {"id": int(d["id"])})
                continue
            (FOLDER_TRAKTIR / "nota" / nama).write_bytes(isi)
            catatan = {"waktu": d["dibuat"], "nama": d["nama"], "email": d["email"], "nominal": int(d["nominal"]),
                       "kabar": bool(int(d["kabar"])), "file": f"nota/{nama}"}
            daftar.append(catatan)
            sementara = FOLDER_TRAKTIR / "daftar.tmp"
            sementara.write_text(json.dumps(daftar, ensure_ascii=False, indent=1), encoding="utf-8")
            sementara.replace(berkas_daftar)
            self.minta("mesin_nota_selesai", {"id": int(d["id"])})
            baru.append(catatan)
        return baru

    # ---------- satu file ----------
    def proses(self, t):
        import pembicara
        from batas import tepatkan
        from dialek import olah, opsi, pisah_istilah, urai
        from editor import bersihkan

        nomor = int(t["id"])
        self.catat(f"Memproses #{nomor}: {t['nama']}")
        try:
            with tempfile.TemporaryDirectory() as tmp:
                berkas = Path(tmp) / "rekaman"
                berkas.write_bytes(self.minta(f"mesin_berkas&id={nomor}", mentah=True))
                bahasa = None if t["bahasa"] == "auto" else t["bahasa"]
                kata = urai(t.get("kamus", "").splitlines())
                istilah, koreksi = pisah_istilah(t.get("istilah", "").splitlines())
                suara = baca_audio(berkas)
                orang, giliran = int(t.get("pembicara", 1)), []
                if orang != 1:
                    try:
                        giliran = pembicara.kenali(suara, orang)
                    except Exception as e:
                        self.catat(f"#{nomor}: pembicara tidak bisa dikenali ({e}). Dilanjutkan tanpa tanda.")
                segments, info = self.model.transcribe(
                    suara, language=bahasa, vad_filter=True, condition_on_previous_text=False,
                    word_timestamps=True, **opsi(t["mode"], kata, istilah, nama_laptop=False))
                segments = tepatkan(segments, suara)
                baris, waktu_kata, lapor_terakhir = [], [], 0
                for siapa, s in pembicara.baris_baru(segments, giliran, int(t["maks"])):
                    isi = pembicara.tandai(olah(s.text.strip(), t["mode"], kata, koreksi, nama_laptop=False), siapa)
                    waktu_kata += [int(w.start * 1000) for w in s.words or []]
                    baris.append([int(s.start * 1000), int(s.end * 1000), isi])
                    if time.time() - lapor_terakhir > 3:
                        lapor_terakhir = time.time()
                        persen = int(100 * min(1, s.end / info.duration)) if info.duration else 0
                        if self.minta("mesin_lapor", {"id": nomor, "persen": persen}).get("batal"):
                            self.catat(f"#{nomor} dibatalkan pengguna.")
                            return
            baris = [b for b in bersihkan(baris) if b[2].strip()]
            self.minta("mesin_lapor", {"id": nomor, "status": "selesai", "baris": baris, "kata": waktu_kata})
            self.catat(f"Selesai #{nomor}: {len(baris)} baris.")
        except Exception as e:
            self.catat(f"Gagal #{nomor}: {e}")
            try:
                # rincian galat hanya di laptop; pengguna mendapat pesan umum
                self.minta("mesin_lapor", {"id": nomor, "status": "gagal",
                                           "galat": "File tidak bisa diproses. Pastikan berisi suara dan tidak rusak."})
            except Exception:
                pass
