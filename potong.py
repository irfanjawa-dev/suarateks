"""Membuang bagian audio, dan menyesuaikan waktu subtitle untuk audio hasil potongan. Rekaman asli tidak diubah."""
import subprocess


def gabung(potongan):
    """Urutkan dan satukan potongan yang bertumpuk. Satuan milidetik."""
    hasil = []
    for a, b in sorted(potongan):
        if hasil and a <= hasil[-1][1]:
            hasil[-1][1] = max(hasil[-1][1], b)
        else:
            hasil.append([a, b])
    return hasil


def waktu_baru(ms, potongan):
    return ms - sum(max(0, min(ms, b) - a) for a, b in gabung(potongan))


def sesuaikan(baris, potongan):
    """Baris yang terbuang seluruhnya (atau hampir) dihapus, sisanya dimajukan."""
    hasil = []
    for a, b, teks in baris:
        baru_a, baru_b = waktu_baru(a, potongan), waktu_baru(b, potongan)
        if baru_b - baru_a > max(200, (b - a) * 0.2):
            hasil.append([baru_a, baru_b, teks])
    return hasil


def potong_audio(sumber, tujuan, potongan):
    buang = "+".join(f"between(t,{a / 1000:.3f},{b / 1000:.3f})" for a, b in gabung(potongan))
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(sumber), "-vn",
         "-af", f"asetnsamples=n=256,aselect='not({buang})',asetpts=N/SR/TB", str(tujuan)],
        capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError(r.stderr[-500:] or "ffmpeg gagal")


def potong_video(sumber, tujuan, potongan):
    bagian = gabung(potongan)
    buang = "+".join(f"between(t,{a / 1000:.3f},{b / 1000:.3f})" for a, b in bagian)
    # setiap gambar dimajukan sebanyak durasi yang sudah dibuang sebelumnya, supaya tetap pas dengan suara
    maju = "+".join(f"gte(T,{b / 1000:.3f})*{(b - a) / 1000:.3f}" for a, b in bagian)
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", str(sumber),
         "-vf", f"select='not({buang})',setpts='PTS-({maju})/TB'",
         "-af", f"asetnsamples=n=256,aselect='not({buang})',asetpts=N/SR/TB",
         "-fps_mode", "vfr", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", str(tujuan)],
        capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise RuntimeError(r.stderr[-500:] or "ffmpeg gagal")


def ada_gambar(sumber):
    import av
    with av.open(str(sumber)) as f:
        return bool(f.streams.video)
