# Pemasangan Buku di internet dan jaringan lokal

**Target utama sekarang cPanel dengan Setup Python App.** Gunakan paket `buku-akuntansi-cpanel.zip` dan ikuti **[CPANEL.md](CPANEL.md)**. Bagian di bawah merupakan pilihan hosting alternatif.

Paket ini menyiapkan aplikasi Python dengan login pemilik, server produksi Waitress, database SQLite persisten, konfigurasi Render, serta Docker + Caddy untuk VPS. Paket belum menerbitkan URL internet atau membuat layanan berbayar.

## Pilihan A — Render

### Deploy dari layar New

1. Ekstrak `buku-akuntansi-deploy.zip` ke repository GitHub pribadi. Push isi ZIP ke root repository. Jangan unggah `.env`, folder `instance`, atau cadangan database.
2. Di Render, pilih **New → Web Services**, lalu hubungkan repository. Pilih runtime **Python 3**. Jangan pilih **Static Sites** karena aplikasi ini menjalankan Flask dan membutuhkan server Python.
3. Isi **Build Command** dengan `pip install -r requirements.txt` dan **Start Command** dengan `python app.py`.
4. Pilih instance berbayar yang mendukung persistent disk. Tambahkan disk 1 GB dengan mount path `/var/data`; jangan gunakan konfigurasi tanpa disk untuk database SQLite.
5. Atur **Health Check Path** ke `/healthz`. Tambahkan environment berikut:

   | Key | Value |
   | --- | --- |
   | `PYTHON_VERSION` | `3.13.14` |
   | `BUKU_ENV` | `production` |
   | `HOST` | `0.0.0.0` |
   | `BUKU_DATABASE` | `/var/data/buku.sqlite3` |
   | `BUKU_PROXY_HOPS` | `1` |
   | `BUKU_SECRET_KEY` | Secret acak minimal 32 karakter |
   | `BUKU_SETUP_TOKEN` | Token acak rahasia untuk setup pertama |

   Render mengatur `PORT` secara otomatis. Simpan `BUKU_SECRET_KEY` dan `BUKU_SETUP_TOKEN` sebagai secret di Render, jangan di repository.
6. Deploy. Setelah berhasil, buka URL HTTPS `https://<nama-layanan>.onrender.com` yang diberikan Render. Buka `/setup`, masukkan `BUKU_SETUP_TOKEN`, lalu buat nama pengguna dan kata sandi minimal 12 karakter. Tidak ada akun atau kata sandi bawaan.
7. Periksa `/healthz`; hasil yang diharapkan `{"status":"ok"}`. Penyiapan akun tidak dapat dibuka lagi setelah akun dibuat.

### Deploy otomatis dengan Blueprint

Jika ingin Render menerapkan pengaturan di atas otomatis, hubungkan repository yang sama melalui **New → Blueprint**. Blueprint membaca `render.yaml` dari root repository, membuat satu Web Service berbayar (`0.5c-512mb`), disk persisten 1 GB, dan menghasilkan `BUKU_SECRET_KEY` serta `BUKU_SETUP_TOKEN`.

Periksa biaya sebelum menerapkan. SQLite berada di `/var/data/buku.sqlite3`; filesystem di luar disk dapat hilang saat deploy. Blueprint memakai satu instance karena aplikasi ini belum dirancang untuk autoscaling banyak instance. Salin nilai `BUKU_SETUP_TOKEN` dari Environment secara pribadi untuk setup pertama.

Anda dapat menambahkan domain pribadi melalui pengaturan Custom Domains Render dan mengikuti record DNS yang diberikan Render. Jangan memindahkan database ke direktori source.

Referensi resmi: [Blueprint](https://render.com/docs/blueprint-spec), [web services](https://render.com/docs/web-services), [persistent disk](https://render.com/docs/disks).

## Pilihan B — VPS dengan Docker dan HTTPS

Prasyarat: VPS Linux dengan Docker Engine dan Compose, domain/subdomain, serta akses DNS. Arahkan record A domain ke IPv4 publik VPS. Jika memakai AAAA, arahkan ke IPv6 yang aktif. Izinkan koneksi masuk TCP 80 dan 443 pada firewall VPS/penyedia hosting; UDP 443 opsional untuk HTTP/3. Jangan membuka port aplikasi 5000 ke internet.

Salin isi paket ke folder baru di VPS, lalu:

```sh
cp .env.example .env
```

Isi `.env` dengan domain asli tanpa `https://` atau path serta dua secret acak yang berbeda, masing-masing minimal 32 karakter. Jika Python sudah tersedia beserta dependensi proyek:

```sh
python manage.py secrets
```

Atau gunakan image Python tanpa memasang dependensi di VPS:

```sh
docker run --rm python:3.13-slim python -c 'import secrets; print("BUKU_SECRET_KEY="+secrets.token_hex(32)); print("BUKU_SETUP_TOKEN="+secrets.token_urlsafe(32))'
```

Salin hasilnya ke `.env` secara pribadi. Jangan commit file tersebut. Setelah domain dan secret diisi:

```sh
docker compose config --quiet
docker compose up -d --build
docker compose ps
docker compose logs --tail=50
```

Buka `https://domain-anda/setup`, masukkan `BUKU_SETUP_TOKEN`, dan buat akun pemilik. Caddy memperoleh serta memperbarui sertifikat HTTPS ketika domain, DNS, dan port yang diperlukan benar. Database berada pada named volume `buku_data`; sertifikat disimpan pada volume Caddy. App berjalan sebagai pengguna non-root dan hanya dapat dicapai melalui proxy pada konfigurasi ini.

Referensi: [automatic HTTPS Caddy](https://caddyserver.com/docs/automatic-https), [Waitress untuk Flask](https://flask.palletsprojects.com/en/stable/deploying/waitress/).

### Update dan restart

Cadangkan database sebelum memperbarui source. Setelah mengganti source:

```sh
docker compose up -d --build
```

Untuk restart biasa:

```sh
docker compose restart
```

Jangan gunakan `docker compose down -v` pada data produksi: opsi `-v` menghapus volume database dan sertifikat.

### Cadangan database

Gunakan API backup SQLite agar cadangan konsisten walaupun aplikasi berjalan:

```sh
mkdir -p backups
docker compose exec app python manage.py backup /data/backup-2026-10-15.sqlite3
docker compose cp app:/data/backup-2026-10-15.sqlite3 ./backups/backup-2026-10-15.sqlite3
```

Ganti tanggal/nama pada setiap backup. Tujuan yang sudah ada ditolak agar cadangan sebelumnya tidak tertimpa. Simpan salinan di tempat lain yang terlindungi, karena berisi transaksi dan hash kata sandi pemilik. Salinan di `/data` tetap memakai ruang volume; hapus cadangan lama hanya setelah salinan eksternal diverifikasi.

Untuk Render, jalankan `python manage.py backup /var/data/backup-<tanggal>.sqlite3` melalui Shell layanan, lalu unduh lewat akses SSH/SCP yang diberikan Render. Salinan lokal lama tidak otomatis diunggah ke cloud.

Untuk memulihkan data, hentikan aplikasi, simpan salinan database aktif, lalu ganti database beserta penanganan file pendamping WAL/SHM melalui pengelola server. Jangan menimpa database yang sedang dipakai. Gunakan berkas hasil `manage.py backup` sebagai sumber pemulihan, bukan menyalin file SQLite aktif secara langsung.

### Pemulihan akun

```sh
docker compose exec app python manage.py admin --reset
```

Nama pengguna dan kata sandi dimasukkan melalui prompt; kata sandi tidak ditampilkan. Sesi lama otomatis tidak berlaku setelah reset. Di Render, gunakan perintah yang sama tanpa prefiks Docker melalui Shell layanan. Ini mengganti akun pemilik pada workspace yang sama; tidak menghapus transaksi.

## Pilihan C — Windows dan jaringan Wi-Fi/LAN

Untuk menjalankan aplikasi dari proyek yang dependensinya sudah terpasang:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\run_lan.ps1
```

Terminal menampilkan alamat komputer dan alamat untuk HP. Hubungkan HP ke Wi-Fi yang sama, buka alamat `http://<IPv4-komputer>:5000`, lalu masuk dengan akun yang terdaftar. `localhost` dan `127.0.0.1` pada HP merujuk ke HP tersebut.

Jika koneksi diblokir Windows Firewall, biarkan server menyala lalu jalankan dari PowerShell **Administrator**:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\allow_lan_firewall.ps1
```

Aturan ini dibatasi ke program Python server SIG, TCP 5000, subnet lokal, interface Wi-Fi, dan profil jaringan Wi-Fi yang sedang aktif. Untuk interface lain gunakan `-InterfaceAlias 'nama-interface'`. Kedua skrip menerima `-Port` bila menggunakan port lain. Pengaturan VS Code **Jalankan SIG (Wi-Fi / LAN)** juga memakai `0.0.0.0`; watcher `dev.py` tetap khusus localhost.

Jalankan dari folder proyek:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe manage.py admin
$env:HOST = "0.0.0.0"
.\.venv\Scripts\python.exe app.py
```

Cari IPv4 komputer pada `ipconfig`. Dari perangkat lain di jaringan yang sama, buka `http://<IPv4-komputer>:5000`. Komputer server harus tetap menyala. Jika Windows Firewall memblokir, izinkan Python/port 5000 hanya pada profil jaringan privat yang Anda gunakan. Jaringan tamu dengan client isolation mungkin tidak mengizinkan akses antardevice.

Mode LAN menggunakan HTTP dan hanya ditujukan untuk jaringan privat tepercaya. Untuk akses melalui jaringan seluler, Wi-Fi luar rumah, atau internet, gunakan pilihan Render/VPS dengan HTTPS. Binding `0.0.0.0` saja tidak menghasilkan URL publik. Jangan mengaktifkan `BUKU_PROXY_HOPS` jika Waitress diakses langsung tanpa reverse proxy.

## Konfigurasi environment

### Log error aplikasi

Kesalahan server yang tidak tertangani dan kegagalan operasi SQLite dicatat ke folder `instance/errors/application.log` secara default. Folder dan log dibuat otomatis, dibatasi 5 MB per file dengan maksimal 5 file rotasi. Lokasi dapat diatur dengan `BUKU_ERROR_DIR`. Pada hosting, arahkan ke volume persisten (misalnya `/var/data/errors` di Render) bila log harus tetap tersedia setelah restart/deploy. Folder `instance` dan file log diabaikan Git agar data internal tidak ikut terunggah.

| Variabel | Fungsi |
| --- | --- |
| `HOST` | Alamat bind; default `0.0.0.0` agar perangkat dalam LAN dapat terhubung. Gunakan `127.0.0.1` untuk akses lokal saja. |
| `PORT` | Port HTTP internal; default 5000, Render memasok nilainya sendiri. |
| `BUKU_ENV` | `production` mengaktifkan cookie Secure dan menolak secret lemah. |
| `BUKU_SECRET_KEY` | Secret sesi tetap minimal 32 karakter. Menggantinya mengakhiri seluruh sesi. |
| `BUKU_SETUP_TOKEN` | Token rahasia untuk membuat akun pertama melalui `/setup`. |
| `BUKU_DATABASE` | Path database pada disk/volume persisten. |
| `BUKU_PROXY_HOPS` | Jumlah proxy tepercaya untuk IP dan skema HTTPS; 0 untuk akses langsung. Konfigurasi yang disertakan memakai 1. |
| `BUKU_TRUSTED_HOSTS` | Daftar hostname dipisah koma; opsional. Sertakan domain asli dan hostname health check. |
| `BUKU_DOMAIN` | Domain Caddy pada Docker Compose. |

Docker Compose membaca `.env` otomatis. `python app.py` tidak membaca file `.env`; atur variabel melalui shell atau panel hosting. Pada mode lokal, secret sesi disimpan otomatis di `instance/.session-secret`.

## Dukungan perangkat dan batasan

Antarmuka responsif untuk browser modern di ponsel, tablet, dan desktop. Tabel lebar dapat digeser ke samping tanpa membuat seluruh halaman melebar. Tidak memerlukan instalasi aplikasi atau layanan font eksternal. Akses internet memerlukan hosting aktif, HTTPS, DNS yang benar, dan jaringan yang mengizinkan domain tersebut; aplikasi bukan aplikasi offline.

Satu akun pemilik digunakan untuk satu pembukuan bersama. Belum ada pemisahan perusahaan, peran staf, audit perubahan, MFA, ataupun sinkronisasi offline. Paket bukan sistem pembukuan multi-tenant. Jangan menggunakan satu akun untuk beberapa usaha yang membutuhkan isolasi data.

## Verifikasi

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tests/browser_smoke.py
.\.venv\Scripts\python.exe scripts/validate_deploy.py
```

Pengujian browser memakai Microsoft Edge yang terpasang di Windows, menjalankan server dan database sementara, serta memeriksa ukuran 320, 375, 390, 768, 1024, dan 1440 piksel. Ini simulasi viewport, bukan pengujian pada seluruh perangkat fisik/browser. Docker dan penerbitan HTTPS perlu diverifikasi di hosting/VPS tujuan.

Audit lokal 12 November 2026: 385 tes unit lulus; 4 tes integrasi dilewati karena server uji MariaDB/PostgreSQL tidak disediakan. `scripts/validate_deploy.py` meloloskan skema Render dan Docker Compose. `scripts/check_cpanel.py --wsgi` lulus dengan konfigurasi produksi uji terisolasi, dan paket ZIP lolos pemeriksaan manifest serta isi runtime. Uji browser Release Vs Payment juga lulus untuk tambah, rumus persentase, simpan, kosongkan form, dan pemanggilan kembali data. Koneksi MariaDB cPanel, DNS, SSL, dan filesystem hosting belum diuji langsung; verifikasi tersebut dilakukan setelah kredensial dan layanan hosting tersedia.
