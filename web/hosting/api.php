<?php
declare(strict_types=1);

if (!is_file(__DIR__ . '/config.php')) {
    http_response_code(500);
    exit('config.php belum dibuat.');
}
require __DIR__ . '/config.php';
require __DIR__ . '/pustaka.php';

foreach (['sesi', 'unggahan'] as $d) {
    if (!is_dir(__DIR__ . '/' . $d)) {
        @mkdir(__DIR__ . '/' . $d, 0700);
    }
}
$a = (string) ($_GET['a'] ?? '');
$post = ($_SERVER['REQUEST_METHOD'] ?? '') === 'POST';

function isian(): array
{
    if (!empty($_POST)) {
        return $_POST;
    }
    $j = json_decode((string) file_get_contents('php://input'), true);
    return is_array($j) ? $j : [];
}

try {
    // ================= mesin (laptop admin) =================
    if (str_starts_with($a, 'mesin_')) {
        $kunci = (string) ($_SERVER['HTTP_X_KUNCI_MESIN'] ?? '');
        if ($kunci === '' || !hash_equals(SUARATEKS_KUNCI_HASH, hash('sha256', $kunci))) {
            gagal('Kunci mesin salah.', 401);
        }
        $b = isian();
        switch ($a) {
            case 'mesin_detak':
                if (isset($b['kamus'])) {
                    db()->prepare("REPLACE INTO dd_suarateks_kamus (pengguna, kamus, istilah) VALUES ('admin', ?, '')")
                        ->execute([mb_substr((string) $b['kamus'], 0, 10000)]);
                }
                $waktu = !empty($b['hidup']) ? 'NOW()' : 'NULL';
                $khusus = empty($b['khusus']) ? 0 : 1;
                db()->exec("INSERT INTO dd_suarateks_mesin (id, detak, khusus) VALUES (1, $waktu, $khusus) ON DUPLICATE KEY UPDATE detak = $waktu, khusus = $khusus");
                if (random_int(1, 20) === 1) {
                    bersihkanLama();
                }
                out(['ok' => true, 'antre' => (int) db()->query("SELECT COUNT(*) FROM dd_suarateks_tugas WHERE status = 'menunggu'")->fetchColumn()]);

            case 'mesin_ambil':
                // tugas yang macet (laptop mati di tengah jalan) dikembalikan ke antrean
                db()->exec("UPDATE dd_suarateks_tugas SET status = 'menunggu', persen = 0 WHERE status = 'diproses' AND diubah < (NOW() - INTERVAL 10 MINUTE)");
                $t = db()->query("SELECT t.id, t.nama, t.berkas, t.bahasa, t.mode, t.maks, t.pembicara, COALESCE(k.kamus, '') AS kamus, COALESCE(k.istilah, '') AS istilah
                    FROM dd_suarateks_tugas t LEFT JOIN dd_suarateks_kamus k ON k.pengguna = t.pengguna
                    WHERE t.status = 'menunggu'" . (empty($b['khusus']) ? '' : " AND t.pengguna LIKE 'l%'") . ' ORDER BY t.id LIMIT 1')->fetch();
                if (!$t) {
                    out(['tugas' => null]);
                }
                $s = db()->prepare("UPDATE dd_suarateks_tugas SET status = 'diproses', diubah = NOW() WHERE id = ? AND status = 'menunggu'");
                $s->execute([$t['id']]);
                out(['tugas' => $s->rowCount() ? $t : null]);

            case 'mesin_berkas':
                $s = db()->prepare('SELECT berkas FROM dd_suarateks_tugas WHERE id = ?');
                $s->execute([(int) ($_GET['id'] ?? 0)]);
                $nama = (string) $s->fetchColumn();
                $p = DIR_UNGGAH . '/' . $nama;
                if ($nama === '' || !is_file($p)) {
                    gagal('Berkas tidak ada.', 404);
                }
                header('Content-Type: application/octet-stream');
                header('Content-Length: ' . filesize($p));
                readfile($p);
                exit;

            case 'mesin_lapor':
                $id = (int) ($b['id'] ?? 0);
                $s = db()->prepare('SELECT berkas, status FROM dd_suarateks_tugas WHERE id = ?');
                $s->execute([$id]);
                $t = $s->fetch();
                if (!$t || $t['status'] !== 'diproses') {
                    out(['batal' => true]);
                }
                $status = (string) ($b['status'] ?? 'diproses');
                if ($status === 'selesai') {
                    $kata = array_map('intval', array_slice((array) ($b['kata'] ?? []), 0, 60000));
                    db()->prepare("UPDATE dd_suarateks_tugas SET status = 'selesai', persen = 100, hasil = ?, kata = ?, diubah = NOW() WHERE id = ?")
                        ->execute([json_encode($b['baris'] ?? [], JSON_UNESCAPED_UNICODE), json_encode(array_values($kata)), $id]);
                    hapusBerkas($t['berkas']);
                } elseif ($status === 'gagal') {
                    db()->prepare("UPDATE dd_suarateks_tugas SET status = 'gagal', galat = ?, diubah = NOW() WHERE id = ?")
                        ->execute([mb_substr((string) ($b['galat'] ?? ''), 0, 300), $id]);
                    hapusBerkas($t['berkas']);
                } else {
                    db()->prepare('UPDATE dd_suarateks_tugas SET persen = ?, diubah = NOW() WHERE id = ?')
                        ->execute([max(0, min(99, (int) ($b['persen'] ?? 0))), $id]);
                }
                out(['batal' => false]);

            case 'mesin_pesan':
                out(['pesan' => db()->query('SELECT id, nama, email, email_balas, tanggal, dari, sampai, isi, balasan, dibaca, dibuat
                    FROM dd_suarateks_pesan ORDER BY id DESC LIMIT 50')->fetchAll()]);

            case 'mesin_balas': {
                $s = db()->prepare('SELECT id, nama, email, email_balas, tanggal, dari, sampai FROM dd_suarateks_pesan WHERE id = ?');
                $s->execute([(int) ($b['id'] ?? 0)]);
                if (!($m = $s->fetch())) {
                    gagal('Permintaan tidak ditemukan.', 404);
                }
                $tgl = (string) ($b['tanggal'] ?? '');
                $dari = (string) ($b['dari'] ?? '');
                $sampai = (string) ($b['sampai'] ?? '');
                if (!empty($b['bisa'])) {
                    if (!tanggalSah($tgl) || !jamSah($dari) || !jamSah($sampai) || $dari >= $sampai) {
                        gagal('Isi tanggal dan jam dengan benar (contoh 09:00 sampai 11:00).');
                    }
                    $inti = 'Server SuaraTeks BISA Anda pakai pada ' . tglIndo($tgl) . ", jam $dari sampai $sampai WIB.\n"
                        . 'Buka lewat https://contoh.com/#/suarateks';
                } else {
                    if (!tanggalSah($tgl) || !jamSah($sampai)) {
                        gagal('Isi sampai kapan server belum bisa dipakai.');
                    }
                    $inti = 'Mohon maaf, server SuaraTeks BELUM BISA dipakai sampai ' . tglIndo($tgl) . " jam $sampai WIB.";
                }
                $catatan = mb_substr(trim((string) ($b['pesan'] ?? '')), 0, 1000);
                $balasan = $inti . ($catatan !== '' ? "\n\nCatatan admin: $catatan" : '');
                $ke = $m['email_balas'] !== '' ? $m['email_balas'] : $m['email'];
                if (!kirimSurat($ke, 'Balasan admin SuaraTeks', "Halo {$m['nama']},\n\n$balasan\n\nSalam,\nAdmin SuaraTeks\n")) {
                    gagal('Email gagal dikirim server. Coba lagi.', 502);
                }
                db()->prepare('UPDATE dd_suarateks_pesan SET balasan = ?, dibalas = NOW(), dibaca = 1 WHERE id = ?')->execute([$balasan, $m['id']]);
                out(['ok' => true, 'ke' => $ke]);
            }

            case 'mesin_kopi': {
                if (isset($b['menit'])) {
                    db()->prepare('REPLACE INTO dd_suarateks_kopi (id, awal, menit) VALUES (1, ?, ?)')
                        ->execute([empty($b['awal']) ? 0 : 1, max(0, min(10000, (int) $b['menit']))]);
                }
                out(aturanKopi());
            }

            case 'mesin_nota':
                out(['nota' => db()->query('SELECT id, nama, email, nominal, berkas, kabar, dibuat FROM dd_suarateks_nota ORDER BY id LIMIT 30')->fetchAll()]);

            case 'mesin_nota_berkas':
            case 'mesin_nota_selesai': {
                $s = db()->prepare('SELECT id, berkas FROM dd_suarateks_nota WHERE id = ?');
                $s->execute([(int) ($a === 'mesin_nota_berkas' ? ($_GET['id'] ?? 0) : ($b['id'] ?? 0))]);
                $n = $s->fetch();
                if ($a === 'mesin_nota_selesai') {
                    if ($n) {
                        hapusBerkas($n['berkas']);
                        db()->prepare('DELETE FROM dd_suarateks_nota WHERE id = ?')->execute([$n['id']]);
                    }
                    out(['ok' => true]);
                }
                if (!$n || !is_file(DIR_UNGGAH . '/' . $n['berkas'])) {
                    gagal('Berkas tidak ada.', 404);
                }
                header('Content-Type: application/octet-stream');
                readfile(DIR_UNGGAH . '/' . $n['berkas']);
                exit;
            }

            case 'mesin_link_buat': {
                $nama = mb_substr(trim((string) ($b['nama'] ?? '')), 0, 100);
                if ($nama === '') {
                    gagal('Tulis untuk siapa link ini.');
                }
                if ((int) db()->query('SELECT COUNT(*) FROM dd_suarateks_link WHERE dimatikan = 0 AND kedaluwarsa > NOW()')->fetchColumn() >= 10) {
                    gagal('Sudah ada 10 link aktif. Matikan salah satu dulu.');
                }
                $token = bin2hex(random_bytes(32));
                db()->prepare('INSERT INTO dd_suarateks_link (hash, nama, kedaluwarsa) VALUES (?, ?, NOW() + INTERVAL ' . LINK_JAM . ' HOUR)')
                    ->execute([hash('sha256', $token), $nama]);
                out(['id' => (int) db()->lastInsertId(), 'token' => $token, 'sampai' => wib()->modify('+' . LINK_JAM . ' hours')->format('Y-m-d H:i')]);
            }

            case 'mesin_link':
                out(['link' => db()->query('SELECT id, nama, perangkat, jumlah, dimatikan, GREATEST(0, TIMESTAMPDIFF(SECOND, NOW(), kedaluwarsa)) AS sisa
                    FROM dd_suarateks_link ORDER BY id DESC LIMIT 30')->fetchAll()]);

            case 'mesin_link_matikan': {
                $id = (int) ($b['id'] ?? 0);
                db()->prepare('UPDATE dd_suarateks_link SET dimatikan = 1 WHERE id = ?')->execute([$id]);
                $s = db()->prepare('SELECT id, berkas FROM dd_suarateks_tugas WHERE pengguna = ?');
                $s->execute(["l$id"]);
                foreach ($s->fetchAll() as $t) {
                    hapusBerkas($t['berkas']);
                    db()->prepare('DELETE FROM dd_suarateks_tugas WHERE id = ?')->execute([$t['id']]);
                }
                out(['ok' => true]);
            }

            case 'mesin_kabar':
                out(['kabar' => db()->query('SELECT email, nama, dibuat FROM dd_suarateks_kabar ORDER BY dibuat')->fetchAll()]);

            case 'mesin_jadwal': {
                if (isset($b['buka'])) {
                    $buka = (string) $b['buka'];
                    $tutup = (string) ($b['tutup'] ?? '');
                    $libur = (string) ($b['libur_sampai'] ?? '');
                    if (!jamSah($buka) || !jamSah($tutup) || $buka >= $tutup) {
                        gagal('Jam buka harus lebih awal dari jam tutup, contoh 08:00 dan 20:00.');
                    }
                    if ($libur !== '' && !(preg_match('/^(\S{10}) (\S{5})$/', $libur, $x) && tanggalSah($x[1]) && jamSah($x[2]))) {
                        gagal('Tanggal "belum bisa dipakai sampai" tidak benar.');
                    }
                    db()->prepare('REPLACE INTO dd_suarateks_jadwal (id, buka, tutup, libur_sampai, catatan) VALUES (1, ?, ?, ?, ?)')
                        ->execute([$buka, $tutup, $libur, mb_substr(trim((string) ($b['catatan'] ?? '')), 0, 300)]);
                }
                out(jadwal());
            }

            case 'mesin_pesan_baca':
                db()->prepare('UPDATE dd_suarateks_pesan SET dibaca = 1 WHERE id = ?')->execute([(int) ($b['id'] ?? 0)]);
                out(['ok' => true]);

            case 'mesin_akses':
                out(['akses' => db()->query("SELECT email, nama, status, jumlah, terakhir, dibuat FROM dd_suarateks_akses
                    ORDER BY status = 'menunggu' DESC, dibuat DESC LIMIT 200")->fetchAll()]);

            case 'mesin_akses_atur': {
                $email = mb_strtolower(trim((string) ($b['email'] ?? '')));
                $status = (string) ($b['status'] ?? '');
                if (!filter_var($email, FILTER_VALIDATE_EMAIL) || mb_strlen($email) > 150 || !in_array($status, ['diterima', 'ditolak', 'diblokir'], true)) {
                    gagal('Email atau status tidak benar.');
                }
                db()->prepare('INSERT INTO dd_suarateks_akses (email, status) VALUES (?, ?) ON DUPLICATE KEY UPDATE status = VALUES(status)')
                    ->execute([$email, $status]);
                if ($status !== 'diterima') {   // antrean orang yang diblokir ikut dibatalkan
                    $s = db()->prepare("SELECT t.id, t.berkas FROM dd_suarateks_tugas t JOIN dd_suarateks_akses a ON a.pengguna = t.pengguna WHERE a.email = ?");
                    $s->execute([$email]);
                    foreach ($s->fetchAll() as $t) {
                        hapusBerkas($t['berkas']);
                        db()->prepare('DELETE FROM dd_suarateks_tugas WHERE id = ?')->execute([$t['id']]);
                    }
                }
                out(['ok' => true]);
            }

            case 'mesin_latih':
                out(['latih' => db()->query('SELECT id, email, kunci, teks, sumber, mulai, akhir, mode FROM dd_suarateks_latih ORDER BY id LIMIT 50')->fetchAll()]);

            case 'mesin_latih_berkas':
            case 'mesin_latih_selesai': {
                $s = db()->prepare('SELECT id, berkas FROM dd_suarateks_latih WHERE id = ?');
                $s->execute([(int) ($a === 'mesin_latih_berkas' ? ($_GET['id'] ?? 0) : ($b['id'] ?? 0))]);
                $l = $s->fetch();
                if ($a === 'mesin_latih_selesai') {
                    if ($l) {
                        hapusBerkas($l['berkas']);
                        db()->prepare('DELETE FROM dd_suarateks_latih WHERE id = ?')->execute([$l['id']]);
                    }
                    out(['ok' => true]);
                }
                if (!$l || !is_file(DIR_UNGGAH . '/' . $l['berkas'])) {
                    gagal('Berkas tidak ada.', 404);
                }
                header('Content-Type: audio/wav');
                readfile(DIR_UNGGAH . '/' . $l['berkas']);
                exit;
            }
        }
        gagal('Aksi tidak dikenal.', 404);
    }

    // ================= pengunjung =================
    session_save_path(__DIR__ . '/sesi');
    ini_set('session.gc_maxlifetime', '86400');
    session_name('suarateks');
    session_set_cookie_params(['lifetime' => 86400, 'path' => '/', 'secure' => !empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off', 'httponly' => true, 'samesite' => 'Lax']);
    session_start();
    $saya = $_SESSION['saya'] ?? null;
    $linkHabis = false;
    if (isset($saya['link']) && !linkSah((int) $saya['link'])) {   // lewat 24 jam atau dimatikan admin
        $_SESSION = [];
        $saya = null;
        $linkHabis = true;
    }
    $tamu = isset($saya['link']);

    if ($a === 'status') {
        $balasan = null;
        if ($saya) {
            $s = db()->prepare('SELECT balasan, dibalas FROM dd_suarateks_pesan WHERE pengguna = ? AND dibalas > (NOW() - INTERVAL 3 DAY) ORDER BY dibalas DESC LIMIT 1');
            $s->execute([$saya['pengguna']]);
            $balasan = $s->fetch() ?: null;
        }
        $kabar = false;
        if ($saya) {
            $s = db()->prepare('SELECT 1 FROM dd_suarateks_kabar WHERE email = ?');
            $s->execute([mb_strtolower($saya['email'])]);
            $kabar = (bool) $s->fetchColumn();
        }
        out(['tamu' => $tamu ? ['sisa' => (int) linkSah((int) $saya['link'])['sisa']] : null, 'link_habis' => $linkHabis,
            'kabar' => $kabar, 'hidup' => bisaDipakai($tamu), 'jadwal' => jadwal(), 'kopi' => aturanKopi(), 'balasan' => $balasan['balasan'] ?? '',
            'kontak' => emailKontak(), 'saya' => $saya ? ['nama' => $saya['nama'], 'email' => $tamu ? '' : $saya['email']] : null,
            'akses' => $saya ? akses($saya) : '', 'csrf' => $_SESSION['csrf'] ?? '']);
    }
    if ($a === 'masuk' && $post) {
        $hash = hash('sha256', (string) (isian()['tiket'] ?? ''));
        $s = db()->prepare('SELECT pengguna, nama, email FROM dd_suarateks_tiket WHERE hash = ? AND kedaluwarsa > NOW()');
        $s->execute([$hash]);
        $t = $s->fetch();
        $h = db()->prepare('DELETE FROM dd_suarateks_tiket WHERE hash = ?');
        $h->execute([$hash]);
        if (!$t || !$h->rowCount()) {
            gagal('Tautan masuk sudah tidak berlaku. Masuk lagi lewat DDApps.', 401);
        }
        session_regenerate_id(true);
        // dicatat supaya admin melihat siapa saja yang memakai; status yang sudah diblokir tidak berubah
        db()->prepare("INSERT INTO dd_suarateks_akses (email, pengguna, nama, status) VALUES (?, ?, ?, 'diterima')
            ON DUPLICATE KEY UPDATE pengguna = VALUES(pengguna), nama = VALUES(nama)")
            ->execute([mb_strtolower($t['email']), $t['pengguna'], $t['nama']]);
        $_SESSION['saya'] = $t;
        $_SESSION['csrf'] = bin2hex(random_bytes(16));
        out(['ok' => true]);
    }

    if ($a === 'masuk_tamu' && $post) {
        $s = db()->prepare('SELECT id, nama FROM dd_suarateks_link WHERE hash = ? AND dimatikan = 0 AND kedaluwarsa > NOW()');
        $s->execute([hash('sha256', (string) (isian()['link'] ?? ''))]);
        if (!($l = $s->fetch())) {
            gagal('Link ini sudah habis atau dimatikan admin. Minta link baru ke admin.', 401);
        }
        if ((int) ($saya['link'] ?? 0) !== (int) $l['id']) {   // perangkat yang sama tidak dihitung dua kali
            $h = db()->prepare('UPDATE dd_suarateks_link SET perangkat = perangkat + 1 WHERE id = ? AND perangkat < ' . LINK_PERANGKAT);
            $h->execute([$l['id']]);
            if (!$h->rowCount()) {
                gagal('Link ini sudah dibuka di ' . LINK_PERANGKAT . ' perangkat. Minta link baru ke admin.', 403);
            }
            session_regenerate_id(true);
            $_SESSION['saya'] = ['pengguna' => 'l' . $l['id'], 'nama' => $l['nama'], 'email' => "tamu{$l['id']}@link.invalid", 'link' => (int) $l['id']];
            $_SESSION['csrf'] = bin2hex(random_bytes(16));
        }
        out(['ok' => true]);
    }

    // semua aksi di bawah ini wajib sudah masuk lewat DDApps atau link khusus
    if (!$saya) {
        gagal('Masuk lewat DDApps dulu.', 401);
    }
    if ($post) {
        $token = (string) ($_SERVER['HTTP_X_CSRF_TOKEN'] ?? '');
        if (!$token || !hash_equals((string) ($_SESSION['csrf'] ?? ''), $token)) {
            // unggahan yang melebihi post_max_size tiba tanpa isi apa pun
            gagal('Sesi kedaluwarsa. Muat ulang halaman.', 403);
        }
    }
    $uid = $saya['pengguna'];
    // tamu hanya boleh memakai transkripsi, bukan fitur yang memakai email akun
    if ($tamu && !in_array($a, ['keluar', 'kamus', 'latih', 'unggah', 'tugas', 'hapus', 'traktir', 'nota'], true)) {
        gagal('Fitur ini perlu akun DDApps.', 403);
    }
    // akun yang diblokir hanya boleh keluar atau mengirim pesan ke admin
    if (!in_array($a, ['keluar', 'pesan'], true) && akses($saya) !== 'diterima') {
        gagal('Akses akun ini dihentikan admin.', 403);
    }

    switch ($a) {
        case 'kamus': {
            if ($post) {
                $b = isian();
                db()->prepare('REPLACE INTO dd_suarateks_kamus (pengguna, kamus, istilah) VALUES (?, ?, ?)')
                    ->execute([$uid, mb_substr(trim((string) ($b['kamus'] ?? '')), 0, 5000), mb_substr(trim((string) ($b['istilah'] ?? '')), 0, 2000)]);
                out(['ok' => true]);
            }
            $s = db()->prepare('SELECT kamus, istilah FROM dd_suarateks_kamus WHERE pengguna = ?');
            $s->execute([$uid]);
            $punya = $s->fetch() ?: ['kamus' => '', 'istilah' => ''];
            $punya['bawaan'] = (string) db()->query("SELECT kamus FROM dd_suarateks_kamus WHERE pengguna = 'admin'")->fetchColumn();
            out($punya);
        }

        case 'latih': {
            if (!$post) {
                break;
            }
            if (($_POST['setuju'] ?? '') !== '1') {
                gagal('Persetujuan diperlukan.');
            }
            $f = $_FILES['suara'] ?? null;
            if (!$f || $f['error'] !== UPLOAD_ERR_OK || $f['size'] > 1500000 || $f['size'] < 1000) {
                gagal('Potongan suara tidak diterima (maksimal 30 detik).');
            }
            $kepala = (string) file_get_contents($f['tmp_name'], false, null, 0, 12);
            if (substr($kepala, 0, 4) !== 'RIFF' || substr($kepala, 8, 4) !== 'WAVE') {
                gagal('Potongan suara harus WAV.');
            }
            $teks = mb_substr(trim((string) ($_POST['teks'] ?? '')), 0, 500);
            $mulai = (int) ($_POST['mulai'] ?? -1);
            $akhir = (int) ($_POST['akhir'] ?? -1);
            if ($teks === '' || $mulai < 0 || $akhir <= $mulai || $akhir - $mulai > 30000) {
                gagal('Baris tidak bisa dipakai (maksimal 30 detik dan harus ada teks).');
            }
            $sumber = mb_substr(basename((string) ($_POST['sumber'] ?? '')), 0, 200);
            $kunci = sha1("$sumber|$mulai|$akhir");
            $s = db()->prepare('SELECT COUNT(*) FROM dd_suarateks_latih WHERE pengguna = ?');
            $s->execute([$uid]);
            if ((int) $s->fetchColumn() >= 300) {
                gagal('Kiriman Anda sedang menunggu diambil admin. Coba lagi nanti.', 429);
            }
            $s = db()->prepare('SELECT berkas FROM dd_suarateks_latih WHERE pengguna = ? AND kunci = ?');
            $s->execute([$uid, $kunci]);
            hapusBerkas((string) $s->fetchColumn());
            $nama = bin2hex(random_bytes(16)) . '.wav';
            if (!move_uploaded_file($f['tmp_name'], DIR_UNGGAH . '/' . $nama)) {
                gagal('Server tidak bisa menyimpan file.', 500);
            }
            db()->prepare('REPLACE INTO dd_suarateks_latih (pengguna, email, kunci, berkas, teks, sumber, mulai, akhir, mode) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)')
                ->execute([$uid, $saya['email'], $kunci, $nama, $teks, $sumber, $mulai, $akhir,
                    in_array($_POST['mode'] ?? '', MODE_BICARA, true) ? $_POST['mode'] : MODE_BICARA[0]]);
            out(['ok' => true]);
        }

        case 'keluar':
            if (!$post) {
                break;
            }
            $_SESSION = [];
            session_destroy();
            out(['ok' => true]);

        case 'unggah': {
            if (!$post) {
                break;
            }
            if (!bisaDipakai($tamu)) {
                gagal('Server SuaraTeks sedang dimatikan.', 503);
            }
            $f = $_FILES['berkas'] ?? null;
            if (!$f || $f['error'] !== UPLOAD_ERR_OK) {
                gagal('Unggahan gagal. Ukuran file maksimal 100 MB.');
            }
            $ext = strtolower(pathinfo((string) $f['name'], PATHINFO_EXTENSION));
            if (!in_array($ext, EKSTENSI, true)) {
                gagal('Jenis file tidak didukung.');
            }
            if ($f['size'] > MAKS_BYTE) {
                gagal('Ukuran file maksimal 100 MB.');
            }
            $s = db()->prepare("SELECT SUM(status IN ('menunggu','diproses')), COUNT(*) FROM dd_suarateks_tugas WHERE pengguna = ? AND dibuat > (NOW() - INTERVAL 24 HOUR)");
            $s->execute([$uid]);
            [$aktif, $total] = $s->fetch(PDO::FETCH_NUM);
            if ((int) $aktif >= MAKS_AKTIF) {
                gagal('Tunggu antrean Anda selesai dulu (maksimal ' . MAKS_AKTIF . ' file).', 429);
            }
            if ((int) $total >= MAKS_HARIAN) {
                gagal('Batas ' . MAKS_HARIAN . ' file per hari sudah tercapai.', 429);
            }
            $bahasa = in_array($_POST['bahasa'] ?? '', ['id', 'en', 'auto'], true) ? $_POST['bahasa'] : 'id';
            $mode = in_array($_POST['mode'] ?? '', MODE_BICARA, true) ? $_POST['mode'] : MODE_BICARA[0];
            $maks = in_array((int) ($_POST['maks'] ?? 5), [0, 3, 5, 7, 10], true) ? (int) $_POST['maks'] : 5;
            $orang = (int) ($_POST['pembicara'] ?? 1);
            if (!in_array($orang, [0, 1, 2, 3, 4], true)) {
                $orang = 1;
            }
            $nama = bin2hex(random_bytes(16)) . '.' . $ext;
            if (!move_uploaded_file($f['tmp_name'], DIR_UNGGAH . '/' . $nama)) {
                gagal('Server tidak bisa menyimpan file.', 500);
            }
            db()->prepare('INSERT INTO dd_suarateks_tugas (pengguna, nama, berkas, bahasa, mode, maks, pembicara) VALUES (?, ?, ?, ?, ?, ?, ?)')
                ->execute([$uid, mb_substr(basename((string) $f['name']), 0, 200), $nama, $bahasa, $mode, $maks, $orang]);
            $baru = (int) db()->lastInsertId();
            if ($tamu) {
                db()->prepare('UPDATE dd_suarateks_link SET jumlah = jumlah + 1 WHERE id = ?')->execute([$saya['link']]);
            }
            db()->prepare('UPDATE dd_suarateks_akses SET jumlah = jumlah + 1, terakhir = NOW(), pengguna = ?, nama = ? WHERE email = ?')
                ->execute([$uid, $saya['nama'], mb_strtolower($saya['email'])]);
            out(['id' => $baru]);
        }

        case 'tugas': {
            $s = db()->prepare('SELECT id, nama, mode, status, persen, hasil, kata, galat FROM dd_suarateks_tugas WHERE pengguna = ? ORDER BY id DESC LIMIT 20');
            $s->execute([$uid]);
            $daftar = array_map(function ($t) {
                $t['id'] = (int) $t['id'];
                $t['persen'] = (int) $t['persen'];
                $t['hasil'] = $t['hasil'] !== null ? json_decode($t['hasil'], true) : null;
                $t['kata'] = $t['kata'] !== null ? json_decode($t['kata'], true) : [];
                return $t;
            }, $s->fetchAll());
            out(['tugas' => $daftar, 'hidup' => bisaDipakai($tamu)]);
        }

        case 'hapus': {
            if (!$post) {
                break;
            }
            $s = db()->prepare('SELECT id, berkas FROM dd_suarateks_tugas WHERE id = ? AND pengguna = ?');
            $s->execute([(int) (isian()['id'] ?? 0), $uid]);
            if ($t = $s->fetch()) {
                hapusBerkas($t['berkas']);
                db()->prepare('DELETE FROM dd_suarateks_tugas WHERE id = ?')->execute([$t['id']]);
            }
            out(['ok' => true]);
        }

        case 'pesan': {
            if (!$post) {
                break;
            }
            $b = isian();
            $emailBalas = trim((string) ($b['email'] ?? ''));
            $tgl = (string) ($b['tanggal'] ?? '');
            $dari = (string) ($b['dari'] ?? '');
            $sampai = (string) ($b['sampai'] ?? '');
            $isi = mb_substr(trim((string) ($b['isi'] ?? '')), 0, 500);
            $j = jadwal();
            if (!filter_var($emailBalas, FILTER_VALIDATE_EMAIL) || mb_strlen($emailBalas) > 150) {
                gagal('Isi alamat email yang benar supaya admin bisa membalas.');
            }
            if (!tanggalSah($tgl) || $tgl < wib()->format('Y-m-d') || $tgl > wib()->modify('+30 days')->format('Y-m-d')) {
                gagal('Pilih tanggal antara hari ini dan 30 hari ke depan.');
            }
            if (!jamSah($dari) || !jamSah($sampai) || $dari >= $sampai) {
                gagal('Jam selesai harus setelah jam mulai.');
            }
            if ($dari < $j['buka'] || $sampai > $j['tutup']) {
                gagal("Server hanya bisa dibuka jam {$j['buka']} sampai {$j['tutup']} WIB.");
            }
            if ("$tgl $sampai" <= wib()->format('Y-m-d H:i')) {
                gagal('Jam itu sudah lewat.');
            }
            $s = db()->prepare('SELECT COUNT(*) FROM dd_suarateks_pesan WHERE pengguna = ? AND dibuat > (NOW() - INTERVAL 1 HOUR)');
            $s->execute([$uid]);
            if ((int) $s->fetchColumn() >= 3) {
                gagal('Permintaan Anda sudah kami terima. Coba kirim lagi satu jam lagi.', 429);
            }
            db()->prepare('INSERT INTO dd_suarateks_pesan (pengguna, nama, email, email_balas, tanggal, dari, sampai, isi) VALUES (?, ?, ?, ?, ?, ?, ?, ?)')
                ->execute([$uid, $saya['nama'], $saya['email'], $emailBalas, $tgl, $dari, $sampai, $isi]);
            kabariAdminEmail('permintaan jadwal', $saya['nama'], $saya['email'],
                'Minta dipakai: ' . tglIndo($tgl) . ", $dari sampai $sampai WIB\nBalas ke: $emailBalas\n\n$isi\n\nBalas lewat jendela \"Server Web SuaraTeks\", tab Permintaan.");
            out(['ok' => true]);
        }

        case 'kabar': {
            if (!$post) {
                break;
            }
            $mau = !empty(json_decode((string) file_get_contents('php://input'), true)['mau']);
            if ($mau) {
                db()->prepare('REPLACE INTO dd_suarateks_kabar (email, nama) VALUES (?, ?)')->execute([mb_strtolower($saya['email']), $saya['nama']]);
            } else {
                db()->prepare('DELETE FROM dd_suarateks_kabar WHERE email = ?')->execute([mb_strtolower($saya['email'])]);
            }
            out(['kabar' => $mau]);
        }

        case 'nota': {
            if (!$post) {
                break;
            }
            $email = mb_strtolower(trim((string) ($_POST['email'] ?? '')));
            if (!filter_var($email, FILTER_VALIDATE_EMAIL) || mb_strlen($email) > 150) {
                gagal('Isi alamat email yang benar.');
            }
            $f = $_FILES['nota'] ?? null;
            if (!$f || $f['error'] !== UPLOAD_ERR_OK || $f['size'] > 5242880) {
                gagal('Pilih tangkapan layar atau nota transaksi (maksimal 5 MB).');
            }
            // jenis ditentukan dari isi file, bukan dari namanya
            $info = @getimagesize($f['tmp_name']);
            $ext = [IMAGETYPE_JPEG => 'jpg', IMAGETYPE_PNG => 'png', IMAGETYPE_WEBP => 'webp'][$info[2] ?? 0] ?? '';
            if ($ext === '') {
                gagal('Nota harus berupa gambar (JPG, PNG, atau WebP).');
            }
            $s = db()->prepare('SELECT COUNT(*) FROM dd_suarateks_nota WHERE pengguna = ? AND dibuat > (NOW() - INTERVAL 24 HOUR)');
            $s->execute([$uid]);
            if ((int) $s->fetchColumn() >= 5) {
                gagal('Nota Anda sudah kami terima. Coba lagi besok.', 429);
            }
            $berkas = bin2hex(random_bytes(16)) . '.' . $ext;
            if (!move_uploaded_file($f['tmp_name'], DIR_UNGGAH . '/' . $berkas)) {
                gagal('Server tidak bisa menyimpan file.', 500);
            }
            $nominal = max(0, min(TRAKTIR_MAKS, (int) ($_POST['nominal'] ?? 0)));
            $kabar = ($_POST['kabar'] ?? '') === '1' ? 1 : 0;
            db()->prepare('INSERT INTO dd_suarateks_nota (pengguna, nama, email, nominal, berkas, kabar) VALUES (?, ?, ?, ?, ?, ?)')
                ->execute([$uid, $saya['nama'], $email, $nominal, $berkas, $kabar]);
            if ($kabar) {
                db()->prepare('REPLACE INTO dd_suarateks_kabar (email, nama) VALUES (?, ?)')->execute([$email, $saya['nama']]);
            }
            kabariAdminEmail('nota Traktir Kopi', $saya['nama'], $email, 'Nominal: Rp' . number_format($nominal, 0, ',', '.') . "\nBuka panel \"Server Web SuaraTeks\", tab Traktir Kopi.");
            out(['ok' => true]);
        }

        case 'traktir': {
            if (!$post) {
                break;
            }
            $n = (int) (isian()['nominal'] ?? 0);
            if ($n < TRAKTIR_MIN || $n > TRAKTIR_MAKS) {
                gagal('Nominal antara Rp1.000 dan Rp1.000.000.');
            }
            out(['payload' => qrisBernominal($n), 'nominal' => $n]);
        }
    }
    gagal('Aksi tidak dikenal.', 404);
} catch (Throwable $e) {
    error_log('suarateks: ' . $e->getMessage());
    gagal('Terjadi gangguan di server.', 500);
}
