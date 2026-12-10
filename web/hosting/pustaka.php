<?php
declare(strict_types=1);

const DIR_UNGGAH = __DIR__ . '/unggahan';
const EKSTENSI = ['mp3', 'wav', 'm4a', 'ogg', 'opus', 'flac', 'aac', 'mp4', 'mkv', 'mov', 'webm'];
const MAKS_BYTE = 104857600;          // 100 MB
const DETIK_HIDUP = 60;               // mesin dianggap mati bila tidak berdetak selama ini
const MAKS_AKTIF = 5;                 // antrean per akun
const MAKS_HARIAN = 20;               // unggahan per akun per 24 jam
const MODE_BICARA = ['Indonesia Umum', 'Logat Timur/NTT - tulis baku', 'Logat Timur/NTT - apa adanya'];
const LINK_JAM = 24;                  // umur link khusus
const LINK_PERANGKAT = 3;             // satu link hanya bisa dibuka di sebanyak ini perangkat
const TRAKTIR_MIN = 1000;
const TRAKTIR_MAKS = 1000000;
// Isi dengan teks QRIS statis Anda sendiri.
const QRIS_STATIS = '';

function db(): PDO
{
    static $p = null;
    if (!$p) {
        $p = new PDO('mysql:host=' . DB_HOST . ';dbname=' . DB_NAME . ';charset=utf8mb4', DB_USER, DB_PASS,
            [PDO::ATTR_ERRMODE => PDO::ERRMODE_EXCEPTION, PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC]);
        skema($p);
    }
    return $p;
}

function skema(PDO $p): void
{
    if (is_file(__DIR__ . '/sesi/skema-7')) {
        return;
    }
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_akses (
        email VARCHAR(150) PRIMARY KEY, pengguna VARCHAR(40) NOT NULL DEFAULT '', nama VARCHAR(100) NOT NULL DEFAULT '',
        status VARCHAR(10) NOT NULL, jumlah INT NOT NULL DEFAULT 0, terakhir DATETIME NULL,
        dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP) COMMENT 'Siapa yang boleh memakai SuaraTeks'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_kamus (
        pengguna VARCHAR(40) PRIMARY KEY, kamus TEXT NOT NULL, istilah TEXT NOT NULL) COMMENT 'Kamus logat per pengguna (admin = bawaan)'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_latih (
        id INT AUTO_INCREMENT PRIMARY KEY, pengguna VARCHAR(40) NOT NULL, email VARCHAR(150) NOT NULL, kunci CHAR(40) NOT NULL,
        berkas VARCHAR(60) NOT NULL, teks VARCHAR(500) NOT NULL, sumber VARCHAR(200) NOT NULL, mulai INT NOT NULL, akhir INT NOT NULL,
        mode VARCHAR(40) NOT NULL, dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        UNIQUE KEY (pengguna, kunci)) COMMENT 'Potongan suara kiriman pengguna, menunggu diambil laptop admin'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_tiket (
        hash CHAR(64) PRIMARY KEY, pengguna VARCHAR(40) NOT NULL, nama VARCHAR(100) NOT NULL, email VARCHAR(150) NOT NULL,
        kedaluwarsa DATETIME NOT NULL) COMMENT 'Tiket masuk sekali pakai dari DDApps ke SuaraTeks'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_tugas (
        id INT AUTO_INCREMENT PRIMARY KEY, pengguna VARCHAR(40) NOT NULL, nama VARCHAR(200) NOT NULL, berkas VARCHAR(60) NOT NULL,
        bahasa VARCHAR(5) NOT NULL, mode VARCHAR(40) NOT NULL, maks TINYINT NOT NULL, status VARCHAR(12) NOT NULL DEFAULT 'menunggu',
        persen TINYINT NOT NULL DEFAULT 0, hasil MEDIUMTEXT NULL, galat VARCHAR(300) NOT NULL DEFAULT '',
        dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP, diubah DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY (status), KEY (pengguna)) COMMENT 'Antrean transkrip SuaraTeks'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_mesin (
        id TINYINT PRIMARY KEY, detak DATETIME NULL) COMMENT 'Tanda hidup laptop admin SuaraTeks'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_pesan (
        id INT AUTO_INCREMENT PRIMARY KEY, pengguna VARCHAR(40) NOT NULL, nama VARCHAR(100) NOT NULL, email VARCHAR(150) NOT NULL,
        isi VARCHAR(1000) NOT NULL, dibaca TINYINT NOT NULL DEFAULT 0, dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
        KEY (dibaca)) COMMENT 'Pesan pengguna ke admin SuaraTeks'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_jadwal (
        id TINYINT PRIMARY KEY, buka CHAR(5) NOT NULL, tutup CHAR(5) NOT NULL, libur_sampai VARCHAR(16) NOT NULL DEFAULT '',
        catatan VARCHAR(300) NOT NULL DEFAULT '') COMMENT 'Jam buka server SuaraTeks (WIB)'");
    // database hosting tidak mengenal ADD COLUMN IF NOT EXISTS, jadi diperiksa dulu
    $ada = array_column($p->query('SHOW COLUMNS FROM dd_suarateks_pesan')->fetchAll(), 'Field');
    $kolom = ['email_balas' => "VARCHAR(150) NOT NULL DEFAULT ''", 'tanggal' => "VARCHAR(10) NOT NULL DEFAULT ''", 'dari' => "VARCHAR(5) NOT NULL DEFAULT ''",
        'sampai' => "VARCHAR(5) NOT NULL DEFAULT ''", 'balasan' => 'TEXT NULL', 'dibalas' => 'DATETIME NULL'];
    foreach ($kolom as $nama => $jenis) {
        if (!in_array($nama, $ada, true)) {
            $p->exec("ALTER TABLE dd_suarateks_pesan ADD COLUMN $nama $jenis");
        }
    }
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_kopi (
        id TINYINT PRIMARY KEY, awal TINYINT NOT NULL, menit INT NOT NULL) COMMENT 'Aturan pop-up Traktir Kopi'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_nota (
        id INT AUTO_INCREMENT PRIMARY KEY, pengguna VARCHAR(40) NOT NULL, nama VARCHAR(100) NOT NULL, email VARCHAR(150) NOT NULL,
        nominal INT NOT NULL DEFAULT 0, berkas VARCHAR(60) NOT NULL, kabar TINYINT NOT NULL DEFAULT 0,
        dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP) COMMENT 'Nota Traktir Kopi, menunggu diambil laptop admin'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_kabar (
        email VARCHAR(150) PRIMARY KEY, nama VARCHAR(100) NOT NULL, dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP)
        COMMENT 'Yang setuju dikirimi kabar baru DDApps'");
    $p->exec("CREATE TABLE IF NOT EXISTS dd_suarateks_link (
        id INT AUTO_INCREMENT PRIMARY KEY, hash CHAR(64) NOT NULL UNIQUE, nama VARCHAR(100) NOT NULL, kedaluwarsa DATETIME NOT NULL,
        dimatikan TINYINT NOT NULL DEFAULT 0, perangkat INT NOT NULL DEFAULT 0, jumlah INT NOT NULL DEFAULT 0,
        dibuat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP) COMMENT 'Link khusus 24 jam untuk tamu'");
    if (!in_array('khusus', array_column($p->query('SHOW COLUMNS FROM dd_suarateks_mesin')->fetchAll(), 'Field'), true)) {
        $p->exec('ALTER TABLE dd_suarateks_mesin ADD COLUMN khusus TINYINT NOT NULL DEFAULT 0');
    }
    if (!in_array('pembicara', array_column($p->query('SHOW COLUMNS FROM dd_suarateks_tugas')->fetchAll(), 'Field'), true)) {
        $p->exec("ALTER TABLE dd_suarateks_tugas ADD COLUMN pembicara TINYINT NOT NULL DEFAULT 1 COMMENT '1 satu orang, 0 otomatis, 2-4 jumlah orang'");
    }
    if (!in_array('kata', array_column($p->query('SHOW COLUMNS FROM dd_suarateks_tugas')->fetchAll(), 'Field'), true)) {
        $p->exec("ALTER TABLE dd_suarateks_tugas ADD COLUMN kata MEDIUMTEXT NULL COMMENT 'waktu mulai tiap kata (ms), untuk sorotan'");
    }
    @file_put_contents(__DIR__ . '/sesi/skema-7', '7');
}

/** Semua akun DDApps boleh memakai, kecuali yang diblokir admin. */
function akses(array $saya): string
{
    if (str_starts_with($saya['pengguna'], 'u')) {
        return 'diterima';
    }
    if (isset($saya['link'])) {
        return linkSah((int) $saya['link']) ? 'diterima' : 'diblokir';
    }
    $s = db()->prepare('SELECT status FROM dd_suarateks_akses WHERE email = ?');
    $s->execute([mb_strtolower($saya['email'])]);
    return in_array($s->fetchColumn(), ['diblokir', 'ditolak'], true) ? 'diblokir' : 'diterima';
}

/** Kapan pop-up Traktir Kopi muncul (sekali saja per pengguna). */
function aturanKopi(): array
{
    $a = db()->query('SELECT awal, menit FROM dd_suarateks_kopi WHERE id = 1')->fetch() ?: ['awal' => 0, 'menit' => 60];
    return ['awal' => (bool) $a['awal'], 'menit' => (int) $a['menit']];
}

function wib(): DateTimeImmutable
{
    return new DateTimeImmutable('now', new DateTimeZone('Asia/Jakarta'));
}

/** 'YYYY-MM-DD' yang benar-benar ada di kalender. */
function tanggalSah(string $t): bool
{
    return preg_match('/^(\d{4})-(\d\d)-(\d\d)$/', $t, $m) && checkdate((int) $m[2], (int) $m[3], (int) $m[1]);
}

function jamSah(string $j): bool
{
    return (bool) preg_match('/^([01]\d|2[0-3]):[0-5]\d$/', $j);
}

function tglIndo(string $t): string
{
    $bulan = ['', 'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni', 'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember'];
    [$y, $b, $h] = array_map('intval', explode('-', $t));
    return "$h {$bulan[$b]} $y";
}

/** Jam buka server (WIB). libur_sampai hanya diisi bila masih berlaku. */
function jadwal(): array
{
    $j = db()->query('SELECT buka, tutup, libur_sampai, catatan FROM dd_suarateks_jadwal WHERE id = 1')->fetch()
        ?: ['buka' => '08:00', 'tutup' => '20:00', 'libur_sampai' => '', 'catatan' => ''];
    if ($j['libur_sampai'] !== '' && $j['libur_sampai'] <= wib()->format('Y-m-d H:i')) {
        $j['libur_sampai'] = '';
        $j['catatan'] = '';
    }
    return $j;
}

/** Link khusus yang masih berlaku, atau null. */
function linkSah(int $id): ?array
{
    $s = db()->prepare('SELECT id, nama, TIMESTAMPDIFF(SECOND, NOW(), kedaluwarsa) AS sisa FROM dd_suarateks_link WHERE id = ? AND dimatikan = 0 AND kedaluwarsa > NOW()');
    $s->execute([$id]);
    return $s->fetch() ?: null;
}

/** Server bisa dipakai. Tamu link khusus cukup laptopnya menyala; umum juga harus sedang dibuka admin. */
function bisaDipakai(bool $tamu = false): bool
{
    if (!mesinHidup()) {
        return false;
    }
    return $tamu || (!db()->query('SELECT khusus FROM dd_suarateks_mesin WHERE id = 1')->fetchColumn() && jadwal()['libur_sampai'] === '');
}

function qrisCrc(string $s): string
{
    $c = 0xFFFF;
    for ($i = 0, $n = strlen($s); $i < $n; $i++) {
        $c ^= ord($s[$i]) << 8;
        for ($j = 0; $j < 8; $j++) {
            $c = ($c & 0x8000) ? ((($c << 1) ^ 0x1021) & 0xFFFF) : (($c << 1) & 0xFFFF);
        }
    }
    return strtoupper(str_pad(dechex($c), 4, '0', STR_PAD_LEFT));
}

/** QRIS statis -> QRIS bernominal (cara yang sama dengan toko): tag 01 jadi 12, sisipkan tag 54, hitung ulang CRC. */
function qrisBernominal(int $nominal): string
{
    $s = substr(QRIS_STATIS, 0, -8);
    $hasil = '';
    for ($i = 0; $i + 4 <= strlen($s); $i += 4 + $l) {
        $tag = substr($s, $i, 2);
        $l = (int) substr($s, $i + 2, 2);
        $v = substr($s, $i + 4, $l);
        if ($tag === '54') {
            continue;
        }
        if ($tag === '01') {
            $v = '12';
        }
        $hasil .= $tag . sprintf('%02d', strlen($v)) . $v;
        if ($tag === '53') {
            $hasil .= '54' . sprintf('%02d', strlen((string) $nominal)) . $nominal;
        }
    }
    $hasil .= '6304';
    return $hasil . qrisCrc($hasil);
}

/** Balasan admin ke pengguna. true bila server surat menerimanya. */
function kirimSurat(string $ke, string $subjek, string $teks): bool
{
    if (defined('SUARATEKS_UJI') && SUARATEKS_UJI) {
        file_put_contents(__DIR__ . '/sesi/surat-uji.log', "Kepada: $ke\n$subjek\n$teks\n", FILE_APPEND);
        return true;
    }
    $dari = emailKontak();
    if (!filter_var($dari, FILTER_VALIDATE_EMAIL)) {
        $dari = 'otp@contoh.com';
    }
    $kepala = "From: SuaraTeks <$dari>\r\nReply-To: $dari\r\nContent-Type: text/plain; charset=utf-8";
    return @mail($ke, '=?UTF-8?B?' . base64_encode($subjek) . '?=', $teks, $kepala, "-f$dari");
}

function out($data, int $code = 200): void
{
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    header('Cache-Control: no-store');
    echo json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

function gagal(string $pesan, int $code = 400): void
{
    out(['error' => $pesan], $code);
}

function mesinHidup(): bool
{
    return (bool) db()->query('SELECT COUNT(*) FROM dd_suarateks_mesin WHERE id = 1 AND detak > (NOW() - INTERVAL ' . DETIK_HIDUP . ' SECOND)')->fetchColumn();
}

function hapusBerkas(string $nama): void
{
    if (preg_match('/^[a-f0-9]{32}\.[a-z0-9]{2,4}$/', $nama)) {
        @unlink(DIR_UNGGAH . '/' . $nama);
    }
}

/** Rekaman dan hasil tidak disimpan lebih dari 24 jam. */
function bersihkanLama(): void
{
    foreach (db()->query('SELECT berkas FROM dd_suarateks_tugas WHERE dibuat < (NOW() - INTERVAL 24 HOUR)')->fetchAll(PDO::FETCH_COLUMN) as $b) {
        hapusBerkas((string) $b);
    }
    db()->exec('DELETE FROM dd_suarateks_tugas WHERE dibuat < (NOW() - INTERVAL 24 HOUR)');
    db()->exec('DELETE FROM dd_suarateks_tiket WHERE kedaluwarsa < NOW()');
    db()->exec('DELETE FROM dd_suarateks_link WHERE kedaluwarsa < (NOW() - INTERVAL 7 DAY)');
}

function kabariAdminEmail(string $judul, string $nama, string $email, string $isi): void
{
    try {
        $subjek = "SuaraTeks: $judul dari " . preg_replace('/[\r\n]+/', ' ', $nama);
        $teks = "Ada $judul dari pengguna SuaraTeks.\n\nNama : $nama\nEmail: $email\n\n$isi\n";
        if (defined('SUARATEKS_UJI') && SUARATEKS_UJI) {
            file_put_contents(__DIR__ . '/sesi/surat-uji.log', $subjek . "\n" . $teks, FILE_APPEND);
            return;
        }
        $kepala = "From: SuaraTeks <otp@contoh.com>\r\nContent-Type: text/plain; charset=utf-8";
        foreach (db()->query("SELECT email FROM dd_pengguna WHERE peran = 'admin'")->fetchAll(PDO::FETCH_COLUMN) as $ke) {
            @mail((string) $ke, '=?UTF-8?B?' . base64_encode($subjek) . '?=', $teks, $kepala, '-fotp@contoh.com');
        }
    } catch (Throwable $e) {
        error_log('suarateks: email admin gagal ' . $e->getMessage());
    }
}

/** Email kontak yang ditampilkan: dari config, atau dari pengaturan "kontak" di panel DDApps. */
function emailKontak(): string
{
    if (defined('SUARATEKS_EMAIL') && SUARATEKS_EMAIL !== '') {
        return SUARATEKS_EMAIL;
    }
    try {
        $k = (string) db()->query("SELECT v FROM dd_pengaturan WHERE k = 'kontak'")->fetchColumn();
        return preg_match('/[\w.+-]+@[\w-]+\.[\w.-]+/', $k, $m) ? $m[0] : '';
    } catch (Throwable $e) {
        return '';
    }
}
