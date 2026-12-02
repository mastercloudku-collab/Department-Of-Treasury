# Deploy Buku melalui cPanel → Setup Python App

**Domain tujuan: https://mastercloud.biz.id**, menggantikan situs Lovable yang sekarang. URL login: `https://mastercloud.biz.id/login`; penyiapan awal: `https://mastercloud.biz.id/setup`. Konfigurasi ini belum berarti aplikasi sudah diunggah atau DNS/SSL hosting sudah siap.

> **Database hosting: MariaDB.** Aplikasi lokal memakai SQLite. Untuk cPanel, buat database dan pengguna melalui **MySQL Database Wizard**, kelola melalui **phpMyAdmin**, lalu atur `BUKU_DATABASE` dengan URL MariaDB pada bagian 4. Paket aplikasi mendukung MariaDB melalui PyMySQL.

## Paket kode siap unggah — 30 November 2026

ZIP kode cPanel dan deployment dibuat ulang dari source pada 30 November 2026. Snapshot database dan konfigurasi privat di bawah tetap bertanggal sesuai nama filenya; keduanya terpisah dari ZIP kode dan tidak ikut diperbarui saat paket dibuat.

Target pada tangkapan layar: **MariaDB 11.4.13**, localhost melalui Unix socket, dengan charset server latin1. Koneksi aplikasi dan tabel baru memakai **utf8mb4** secara eksplisit; tidak perlu mengubah charset seluruh server. Versi PHP/phpMyAdmin pada tangkapan layar tidak menentukan versi Python. Aplikasi tetap memerlukan **Setup Python App** atau Passenger/Application Manager dari penyedia hosting.

- Kode: `deploy-package/buku-akuntansi-cpanel.zip`. Ekstrak di application root, di luar `public_html`.
- Data untuk phpMyAdmin: `deploy-package/buku-data-mariadb-20261119.sql.gz`. Impor data usaha privat ini melalui tab **Import** hanya ke database baru/kosong. Jika aplikasi sudah berjalan dengan database MariaDB yang berisi data, cadangkan database hosting dan gunakan langkah update manual melalui ZIP.
- Alternatif data untuk migrasi Terminal: `deploy-package/buku-data-migration-20261119.sqlite3`. Kedua file migrasi dibuat dari salinan konsisten database lokal pada 19 November 2026.
- Nilai konfigurasi privat: `deploy-package/buku-hosting-private-20261111.env`. Salin nilainya ke Environment variables pada Setup Python App, lalu isi URL database yang sebenarnya. File ini tidak dimuat otomatis oleh Flask dan tidak disertakan dalam ZIP kode.
- Hasil pemeriksaan setelah impor ulang di MariaDB lokal: `deploy-package/migration-validation-20261119.json`.

Pilih **satu** cara pemindahan data: impor SQL di phpMyAdmin atau jalankan skrip SQLite pada bagian 5. Setelah SQL diimpor, jangan menjalankan migrasi SQLite ke database yang sama. Akun pemilik ikut dipindahkan, sehingga gunakan login lama dan lewati pembuatan akun baru.

Impor SQL dilakukan **sebelum** aplikasi dijalankan atau direstart pertama kali. File SQL tidak memilih nama database dan tidak membuat database server; pilih database tujuan yang benar di phpMyAdmin. SQL memuat definisi tabel dan data lengkap, sehingga hanya digunakan pada database baru/kosong. Bila batas unggah phpMyAdmin lebih kecil daripada file `.sql.gz`, gunakan migrasi Terminal.

Gunakan user database lengkap dari **MySQL Database Wizard**, termasuk prefix akun cPanel. User yang tampil pada beranda phpMyAdmin belum tentu user khusus aplikasi. Berikan hak akses pada database aplikasi tersebut. Format konfigurasi:

```text
BUKU_DATABASE=mysql://DB_USER:URL_ENCODED_PASSWORD@localhost:3306/DB_NAME
```

Jika TCP localhost tidak disediakan, minta path socket yang sebenarnya kepada hosting, lalu gunakan:

```text
BUKU_DATABASE=mysql://DB_USER:URL_ENCODED_PASSWORD@localhost/DB_NAME?unix_socket=/actual/path/mysql.sock
```

Jangan menyalin contoh path socket sebagai nilai nyata. Dukungan parameter socket mengikuti [parameter koneksi PyMySQL](https://pymysql.readthedocs.io/en/latest/modules/connections.html). Pembuatan database/user mengikuti [Database Wizard cPanel](https://docs.cpanel.net/cpanel/databases/database-wizard/).

**Saat memindahkan data yang sudah ada, pertahankan SECRET_KEY lama.** File privat yang disiapkan menggunakan secret lokal agar kredensial email dan kata sandi tersimpan yang terenkripsi tetap dapat dibaca. Mengganti secret mengharuskan pengisian ulang kredensial tersebut; hash login pemilik tetap terpisah. Jangan unggah file konfigurasi privat atau data usaha ke direktori publik.

Jika memakai ZIP `deploy-package/buku-akuntansi-cpanel.zip` atau `deploy-package/buku-akuntansi-deploy.zip`, salin ZIP dari folder `deploy-package` tersebut. Jangan gunakan arsip lama dengan nama sama yang mungkin berada di folder lain. Setelah perubahan kode, buat ulang paket menggunakan `python scripts/package_deploy.py` sebelum mengunggah.

Untuk shared hosting, contoh konfigurasi memakai `BUKU_EMAIL_WORKER=0`; aktifkan cron `python manage.py email-dispatch --limit 10` sesuai jadwal yang diizinkan hosting. Seluruh variabel harus diisi melalui Setup Python App; contoh `.env.cpanel.example` hanya panduan.

Urutan akhir: impor data → ekstrak kode → pilih `passenger_wsgi.py` / `application` → pasang `requirements-cpanel.txt` → isi variabel → jalankan `python scripts/check_cpanel.py --wsgi` dari virtualenv dengan variabel yang sama → Restart → periksa HTTPS `/healthz` dan `/login`.

## Panduan singkat: bawa aplikasi dan data dari VS Code ke cPanel

Database lokal di komputer VS Code adalah file SQLite `instance/buku.sqlite3`. File itu tidak otomatis ikut saat source diunggah dan tidak bisa dipakai langsung sebagai MariaDB. Buat database MariaDB baru di cPanel, lalu pindahkan data SQLite memakai skrip migrasi proyek. `requirements-cpanel.txt` sudah menyertakan PyMySQL.

Ikuti urutan ini untuk membawa data yang ada:

1. **Buat aplikasi di cPanel** mengikuti bagian 2 dan unggah/ekstrak `buku-akuntansi-cpanel.zip` mengikuti bagian 3.
2. **Buat MariaDB tujuan** melalui **MySQL Database Wizard** di cPanel. Catat nama database dan pengguna lengkap dengan prefix akun cPanel, kata sandi, host, dan port. Beri pengguna hak akses penuh pada database aplikasi.
3. **Pasang dependensi** di virtualenv aplikasi melalui **Run Pip Install** atau Terminal seperti pada bagian 5. Pastikan PyMySQL terpasang tanpa error.
4. **Atur variabel aplikasi** pada Setup Python App: `BUKU_DATABASE` memakai URL MariaDB cPanel, dan isi juga `BUKU_ENV`, `BUKU_SECRET_KEY`, `BUKU_SETUP_TOKEN`, serta `BUKU_TRUSTED_HOSTS` seperti pada bagian 4. Gunakan host/port persis dari penyedia hosting.
5. **Unggah snapshot SQLite** `deploy-package/buku-data-migration-20261119.sqlite3` melalui File Manager ke folder privat `/home/USERNAME/buku/`. Jika data lokal sudah berubah, buat snapshot baru dengan fitur backup SQLite sebelum mengunggah. Jangan letakkan di `public_html`, dan jangan mengunggah `.env` atau secret lokal.
6. **Jalankan migrasi** dari Terminal cPanel: aktifkan virtualenv yang ditampilkan Setup Python App, masuk ke `/home/USERNAME/buku`, lalu jalankan `scripts/migrate_sqlite_to_mariadb.py` dengan path file SQLite. Atur BUKU_DATABASE pada Terminal seperti contoh bagian 5. Skrip membaca variabel tersebut, membuat skema MariaDB, lalu menyalin data; database tujuan harus baru/kosong.
7. **Periksa hasilnya**: pastikan migrasi menampilkan `Migrasi selesai`, restart aplikasi, lalu buka `/healthz` dan login. Bandingkan beberapa data penting dengan aplikasi lokal. Setelah hasilnya benar, hapus salinan SQLite dari hosting. Simpan file lokal sebagai cadangan.

Jika data yang ingin dipindahkan saat ini hanya ada di PostgreSQL, skrip SQLite tersebut tidak memindahkannya. Ekspor/impor PostgreSQL ke MariaDB memerlukan konversi skema dan data tersendiri; jangan mengganti URL database sebelum membuat cadangan dan memastikan sumber data yang hendak dipertahankan.

Gunakan paket `buku-akuntansi-cpanel.zip`. Aplikasi dijalankan oleh Passenger melalui `passenger_wsgi.py`, bukan dengan menjalankan `app.py` atau membuka `index.html`. Tidak membutuhkan Docker, Node.js, ataupun proses Waitress terpisah di hosting.

Panduan ini untuk menu **Setup Python App** yang sudah tersedia di cPanel Anda. Langkah Python Selector dan pengaturan startup mengikuti [dokumentasi CloudLinux](https://docs.cloudlinux.com/cloudlinuxos/lve_manager/); cara kerja WSGI/Passenger mengikuti [dokumentasi cPanel](https://docs.cpanel.net/knowledge-base/web-services/how-to-install-a-python-wsgi-application/).

## 1. Siapkan domain dan HTTPS

Pilih **mastercloud.biz.id** melalui menu **Domains** di cPanel. Saat ini domain utama masih mengarah ke situs Lovable. Agar aplikasi cPanel menerima trafik, ubah record A/AAAA domain ke alamat yang diberikan penyedia hosting; jangan memakai IP Lovable atau menebak alamat IP. Jika DNS dikelola di registrar/Cloudflare, ubah record di sana. Simpan record lama untuk pemulihan dan pertahankan record email (MX/TXT). Aktifkan sertifikat SSL untuk domain ini dan alihkan HTTP ke HTTPS.

Siapkan database MariaDB dan selesaikan pemindahan data terlebih dahulu. Ubah DNS setelah aplikasi sudah restart dan siap diperiksa agar pengunjung tidak masuk ke aplikasi yang masih kosong.

Aplikasi produksi memakai cookie Secure sehingga harus dibuka melalui **HTTPS** agar login bekerja. Jika pengaturan SSL/redirect tidak tersedia, minta penyedia hosting mengaktifkannya.

## 2. Buat aplikasi Python

Buka **Setup Python App → Create Application**, lalu isi:

| Kolom | Nilai |
| --- | --- |
| Python version | Pilih versi yang benar-benar tersedia di Setup Python App; minimum 3.10. Untuk akun Rewumnet pada log saat ini, gunakan **3.11** jika tersedia. Versi ini harus sama dengan versi virtualenv yang dibuat cPanel. |
| Application root | `buku` — relatif terhadap home cPanel, bukan `public_html`. |
| Application URL | `mastercloud.biz.id`, dengan path kosong atau `/` (hasil: `https://mastercloud.biz.id/`). |
| Application startup file | `passenger_wsgi.py` |
| Application Entry point | `application` |

Klik **Create**. Target paket ini adalah root domain `/`. Jika nanti memilih subpath seperti `/akuntansi`, Passenger harus meneruskan mount path melalui `SCRIPT_NAME`. Path URL yang dibuat Flask telah diuji dengan mount subdirektori.

Deployment ini mengganti situs Lovable pada `mastercloud.biz.id`. Simpan cadangan/ekspor konten Lovable jika diperlukan sebelum mengganti DNS. Periksa document root domain di menu Domains; jika ada file index statis yang mengambil alih aplikasi, cadangkan file tersebut terlebih dahulu. Jangan menghapus seluruh `public_html` atau konfigurasi `.htaccess` Passenger.

## 3. Unggah dan ekstrak ZIP

Di **File Manager**, buka `/home/USERNAME/buku`, unggah ZIP khusus cPanel, lalu **Extract** di folder itu. Ganti `USERNAME` dengan username cPanel Anda; jangan menyalin contoh path secara literal.

Pastikan struktur hasil ekstrak seperti ini, tanpa folder `buku` tambahan di dalamnya:

```text
/home/USERNAME/buku/
  app.py
  database_items.py
  manage.py
  passenger_wsgi.py
  requirements-cpanel.txt
  CPANEL.md
  templates/
  static/
  scripts/check_cpanel.py
  scripts/migrate_sqlite_to_mariadb.py
```

Jika **Create Application** membuat contoh `passenger_wsgi.py`, ganti file contoh itu dengan file dari paket. Pertahankan konfigurasi Passenger/`.htaccess` yang dikelola hosting. Hapus ZIP unggahan setelah ekstrak selesai. Jangan unggah database, `.env`, secret, atau cadangan ke `public_html`.

Setelah dependensi terpasang, dari Terminal/virtualenv aplikasi dan direktori `/home/USERNAME/buku`, periksa kelengkapan gambar dan aset hasil ekstraksi:

```sh
python scripts/check_cpanel.py --assets-only
```

Kedua ZIP menyertakan `static-assets-manifest.json` di direktori root arsip. Pemeriksaan mencocokkan nama file, ukuran, dan SHA-256 seluruh aset terhadap manifest tersebut, serta memeriksa referensi halaman dan isi gambar. File hilang, aset tambahan yang tidak ada di paket, nama berbeda huruf besar/kecil, atau isi file berbeda akan dilaporkan beserta path-nya. Ekstrak ulang paket ke application root yang benar jika pemeriksaan gagal. Tidak perlu menghubungkan database untuk opsi `--assets-only`.

## 4. Tambahkan environment variables

Pada pengaturan aplikasi di **Setup Python App**, tambahkan variabel berikut, lalu simpan:

| Name | Value |
| --- | --- |
| `BUKU_ENV` | `production` |
| `BUKU_SECRET_KEY` | Secret acak tetap, minimal 32 karakter. |
| `BUKU_SETUP_TOKEN` | Token acak berbeda, minimal 32 karakter. |
| `BUKU_DATABASE` | `mysql://USER:PASSWORD@HOST:3306/CPANEL_DATABASE` |
| `BUKU_TRUSTED_HOSTS` | `mastercloud.biz.id` (nilai bawaan Passenger pada paket ini). |
| `BUKU_PROXY_HOPS` | `0` untuk Passenger yang menerima skema/IP dari web server secara langsung. |
| `BUKU_ERROR_DIR` | Opsional; folder log error. Default `instance/errors` di application root. Pastikan dapat ditulis dan berada di luar `public_html`. |

Buat database dan pengguna melalui **MySQL Database Wizard** di cPanel, lalu berikan pengguna hak akses ke database. Gunakan nama lengkap dengan prefix cPanel. Host dan port MariaDB mengikuti informasi penyedia hosting (sering kali `localhost:3306`); jangan memakai alamat IP situs kecuali hosting menyatakannya sebagai host database. Ganti `USER`, `PASSWORD`, `HOST`, dan `CPANEL_DATABASE` dengan nilai yang benar. Encode karakter khusus pada kata sandi sebagai URL encoding. Gunakan database baru/kosong untuk migrasi. Aplikasi membuat tabel kosong otomatis pada startup pertama.

Untuk membuat dua secret di komputer pengembangan:

```powershell
.\.venv\Scripts\python.exe manage.py secrets
```

Atau, setelah dependensi hosting dipasang, jalankan `python manage.py secrets` dari virtualenv hosting. Salin hasil secara pribadi ke kolom environment variables. Jangan mengirim secret/kata sandi ke chat atau menyimpannya pada repository. Gunakan nilai yang sama pada setiap restart agar sesi tidak berubah tanpa sengaja.

`BUKU_PROXY_HOPS` hanya boleh diubah jika penyedia hosting menjelaskan jumlah proxy tepercaya di depan aplikasi. Jangan langsung mengisinya dengan `1` pada semua cPanel. Aktifkan Force HTTPS pada hosting, bukan mode debug Flask.

## 5. Pasang dependensi di virtualenv aplikasi

Jika UI menyediakan kolom **Configuration files** dan tombol **Run Pip Install**, tambahkan `requirements-cpanel.txt` lalu jalankan instalasi tersebut.

Jika memakai **Execute Python Script** seperti pada screenshot, kolomnya meminta path file Python. Tempel path berikut lalu klik **Run Script** untuk memasang requirements cPanel:

```text
/home/mastercl/buku/cpanel_install.py
```

Path tersebut mengikuti application root dan username yang tampak pada Terminal Anda. Jika username atau application root berbeda, sesuaikan bagian `/home/mastercl/buku`. Pastikan file `cpanel_install.py` sudah ada di root aplikasi. Jika belum, unggah ZIP cPanel terbaru dan ekstrak/unggah file tersebut ke folder aplikasi. Setelah skrip selesai tanpa error, klik **Restart** pada Setup Python App.

Jika memakai **Terminal**, salin perintah aktivasi virtualenv yang ditampilkan oleh **Setup Python App**. Jangan menebak lokasi atau versi virtualenv. Setelah aktivasi:

```sh
cd /home/USERNAME/buku
python -m pip install -r requirements-cpanel.txt
read -s -p 'MariaDB URL: ' BUKU_DATABASE; echo
export BUKU_DATABASE
python scripts/check_cpanel.py
```

Pemeriksaan terakhir mengecek versi Python, dependensi, dan koneksi database menggunakan `SELECT 1`; perintah ini tidak mengubah transaksi.

Untuk menghindari mengetik perintah aktivasi yang panjang setiap kali membuka Terminal, jalankan dari application root:

```sh
bash scripts/cpanel.sh
```

Skrip mendeteksi virtualenv cPanel berdasarkan lokasi application root (`/home/USERNAME/virtualenv/APP_ROOT/<versi-python>/bin/activate`), mengaktifkannya, lalu membuka shell di application root. Perintah pintas: `bash scripts/cpanel.sh install` untuk memasang `requirements-cpanel.txt`, `bash scripts/cpanel.sh check` untuk pemeriksaan aset, atau `bash scripts/cpanel.sh health` untuk memeriksa URL produksi. Jika Terminal baru tetap menampilkan petunjuk aktivasi cPanel, jalankan skrip ini sekali pada sesi Terminal tersebut.

Pastikan `python` dan `pip` berasal dari virtualenv aplikasi yang sama. Jangan menggunakan `pip --user` atau memasang requirements-dev di hosting; Playwright dan watcher hanya untuk komputer pengembangan.

Pemindaian keamanan memakai **ClamAV** yang harus tersedia pada server. Pada shared hosting, minta penyedia hosting memasang `clamscan` dan menjaga signature virus tetap diperbarui. Aplikasi tidak memasang antivirus sendiri dan tidak dapat memindai seluruh server atau komputer pengguna.

Jika data masih berada di SQLite lokal, salin file database ke application root hosting melalui File Manager (di luar `public_html`). Hentikan aplikasi sementara, lalu aktifkan virtualenv di Terminal, atur `BUKU_DATABASE` ke URL MariaDB yang sama, dan jalankan:

```sh
cd /home/USERNAME/buku
read -s -p 'MariaDB URL: ' BUKU_DATABASE; echo
export BUKU_DATABASE
python scripts/migrate_sqlite_to_mariadb.py /home/USERNAME/buku/buku.sqlite3
```

Ganti path sumber dengan lokasi file SQLite yang diunggah. Tujuan harus baru/kosong; skrip membuat skema sendiri, lalu menyalin semua tabel termasuk akun dan lampiran. Data bawaan yang belum diubah boleh diganti; database yang sudah berisi data pengguna ditolak. Penyalinan berada dalam satu transaksi, dan AUTO_INCREMENT mengikuti ID sumber. Setelah migrasi berhasil, hapus salinan SQLite dari hosting, restart aplikasi, lalu periksa login dan data. Jangan membuka setup atau melayani pengguna sebelum penyalinan selesai.

Fitur Excel/PDF memerlukan dependensi terbaru pada `requirements-cpanel.txt` (termasuk openpyxl, xlrd, defusedxml, dan ReportLab). Jalankan **Run Pip Install** kembali ketika memperbarui paket. Batas upload aplikasi adalah 10 MB; batas request Apache/Passenger/hosting juga harus mengizinkannya. Jika file ditolak sebelum mencapai aplikasi, minta penyedia hosting memeriksa batas upload web server.

## 6. Restart dan buat akun pemilik

1. Klik **Restart** pada halaman aplikasi di cPanel.
2. Buka `https://mastercloud.biz.id/healthz`; hasil normal `{"status":"ok"}`.
3. Buka `https://mastercloud.biz.id/setup`.
4. Masukkan `BUKU_SETUP_TOKEN`, buat nama pengguna dan kata sandi minimal 12 karakter.
5. Masuk melalui `/login`. Tidak ada akun/password bawaan. Setelah akun dibuat, `/setup` ditutup otomatis.
6. Buka URL yang sama dari HP dan komputer, masuk, dan pastikan transaksi uji terlihat di kedua perangkat.

Setelah penyiapan, buka `https://mastercloud.biz.id/login`. Secret yang belum diatur akan membuat startup ditolak; perilaku ini melindungi data agar tidak memakai secret sementara di internet. Live reload selalu dinonaktifkan melalui entry point Passenger. Jika Anda juga ingin memakai `www.mastercloud.biz.id`, konfigurasi DNS/SSL alias tersebut di hosting dan tambahkan ke `BUKU_TRUSTED_HOSTS`, dipisah koma.

## Pemindaian keamanan terjadwal

Pusat keamanan dapat memulai pemindaian manual di latar belakang dan menyimpan jadwal harian atau mingguan pukul 02.00 WIB. Untuk menjalankan jadwal, tambahkan satu pekerjaan di **cPanel → Cron Jobs** dengan interval setiap 5 menit. Gunakan path virtualenv yang ditampilkan di **Setup Python App** dan ganti `USERNAME` dengan username cPanel:

```sh
<PYTHON_VIRTUALENV>/python /home/USERNAME/buku/scripts/security_scan.py --run-due >> /home/USERNAME/security-scan-cron.log 2>&1
```

Contoh nilai `<PYTHON_VIRTUALENV>` biasanya berbentuk `/home/USERNAME/virtualenv/buku/3.12/bin`, tetapi gunakan path yang ditampilkan hosting. Worker membaca konfigurasi database dari `instance/security-scan.json`, file privat yang dibuat aplikasi di luar `public_html`. Jangan pindahkan file itu ke folder publik. Pemindaian hanya mencakup folder aplikasi dan melewati `.git`, virtualenv, cache, serta paket deployment. Temuan ditampilkan di Pusat Keamanan; file tidak dihapus atau dikarantina otomatis. Atur frekuensi scan sesuai kapasitas hosting dan pastikan ClamAV memperbarui signature secara rutin.

## Update otomatis melalui Git

Untuk berhenti mengunggah ZIP setiap ada perubahan, gunakan **Git Version Control** di cPanel dengan metode *push deployment*. cPanel akan menjalankan tugas pada `.cpanel.yml` setiap kali commit dikirim langsung ke repository yang dikelola cPanel. Pastikan menu **cPanel → Files → Git Version Control** tersedia; penyedia hosting dapat menonaktifkan fitur ini.

Repository kode harus berada di folder terpisah dari application root, misalnya `/home/USERNAME/repositories/data-sig`, sedangkan aplikasi tetap di `/home/USERNAME/buku`. Jangan jadikan folder `buku` sebagai working tree Git: folder itu menyimpan konfigurasi/runtime aplikasi. Jangan deploy ke `public_html` karena aplikasi dijalankan oleh Passenger.

1. Buat repository kosong melalui **Git Version Control → Create** di cPanel. Gunakan path repository terpisah seperti contoh di atas.
2. Tambahkan `.cpanel.yml` di root repository lokal dan ganti `USERNAME` dengan username cPanel:

   ```yaml
   ---
   deployment:
     tasks:
       - export APPPATH=/home/USERNAME/buku
       - /usr/bin/find . -maxdepth 1 -type f -name '*.py' ! -name 'dev.py' -exec /bin/cp -f {} "$APPPATH"/ \;
       - /bin/cp -f requirements-cpanel.txt "$APPPATH"/
       - /bin/cp -R templates static scripts excel-templates "$APPPATH"/
       - /bin/mkdir -p "$APPPATH"/tmp
       - /usr/bin/touch "$APPPATH"/tmp/restart.txt
   ```

   Daftar sumber yang disalin hanya kode Python aplikasi, `requirements-cpanel.txt`, dan folder aset/runtime. Tugas ini tidak menghapus `instance`, database, upload, secret, atau file runtime lain di application root. File yang sengaja dihapus dari repository juga tidak otomatis dibersihkan dari server; hapus file lama secara terpisah setelah memastikan file itu bukan data.

3. Di cPanel, buka repository tersebut dan salin **Clone URL**. Di komputer pengembangan, tambahkan sebagai remote (gunakan nama `cpanel`):

   ```sh
   git remote add cpanel CLONE_URL_DARI_CPANEL
   ```

   Jika remote `cpanel` sudah ada, periksa dengan `git remote -v` dan jangan menambahkannya lagi. Repository privat biasanya memerlukan akses SSH yang sudah disiapkan pada cPanel.
4. Commit dan kirim perubahan ke cPanel:

   ```sh
   git add .
   git commit -m "Perbarui aplikasi"
   git push -u cpanel HEAD
   ```

   Setelah konfigurasi awal, pembaruan berikutnya cukup dengan `git add`, `git commit`, lalu `git push cpanel HEAD`. Push itu memicu deployment dan restart Passenger. Jika juga menggunakan GitHub, push ke GitHub tetap langkah terpisah; cPanel tidak otomatis menarik perubahan hanya karena GitHub menerima push.
5. Periksa `/healthz`, halaman login, dan log Passenger setelah deployment pertama. Jika `requirements-cpanel.txt` berubah, instal ulang dependensi dari **Setup Python App → Run Pip Install**. Backup database hosting sebelum perubahan besar.

Rincian dan persyaratan fitur ada di [dokumentasi push deployment cPanel](https://docs.cpanel.net/knowledge-base/web-services/guide-to-git-set-up-deployment/) dan [dokumentasi format `.cpanel.yml`](https://docs.cpanel.net/knowledge-base/web-services/guide-to-git-deployment/). Jika Git Version Control atau akses SSH tidak tersedia pada paket hosting, minta penyedia hosting mengaktifkannya; alternatifnya, GitHub Actions/layanan CI perlu akses SSH ke cPanel.

## Update manual melalui ZIP

Di komputer pengembangan, `python dev.py` tetap menjalankan tes serta memperbarui pratinjau lokal otomatis. Untuk cPanel, setelah tes lulus:

1. Buat paket baru dengan `python scripts/package_deploy.py`. Saat memakai watcher `python dev.py`, kedua ZIP diperbarui otomatis setiap kode/aset berubah setelah pemeriksaan dan tes lulus. Gambar hilang/rusak atau nama file yang tidak cocok akan menggagalkan pembuatan paket; ZIP lama dipertahankan sampai kesalahan diperbaiki.
2. Cadangkan database hosting.
3. Unggah/ekstrak source terbaru ke application root yang sama. Jangan mengganti nilai secret atau kredensial database.
4. Dari virtualenv aplikasi, jalankan `python -m pip install -r requirements-cpanel.txt` dan `python scripts/check_cpanel.py --assets-only`. Klik **Restart** pada Setup Python App, lalu periksa `/healthz`, login, dan gambar melalui browser.

Daftarkan verifikasi perangkat dari menu **Keamanan perangkat** di alamat HTTPS yang dipakai sehari-hari. Pendaftaran terikat ke alamat tersebut. Simpan kode pemulihan untuk mengakses akun saat mengganti perangkat atau alamat.

Jika tombol Restart tidak tersedia, restart Passenger melalui Terminal yang sudah berada di application root:

```sh
mkdir -p tmp
touch tmp/restart.txt
```

File `tmp/restart.txt` berada di dalam application root, bukan direktori `/tmp` sistem. Cara restart ini dijelaskan dalam [dokumentasi cPanel](https://docs.cpanel.net/knowledge-base/web-services/how-to-install-a-python-wsgi-application/#restart-the-application). Watcher lokal tidak otomatis mengunggah atau menerbitkan source ke hosting.

## Backup dan pemulihan akun

Environment variables yang diisi pada UI aplikasi tidak selalu tersedia pada sesi Terminal atau Cron. Sebelum perintah administrasi, aktifkan virtualenv dan pastikan `BUKU_DATABASE` menunjuk ke database hosting yang benar:

```sh
cd /home/USERNAME/buku
python manage.py backup /home/USERNAME/buku-backups/buku-TANGGAL.sql
```

Sebelum perintah, masukkan URL yang sama ke sesi Terminal tanpa menaruh password langsung di perintah:

```sh
read -s -p 'MariaDB URL: ' BUKU_DATABASE; echo
export BUKU_DATABASE
```

Ganti `TANGGAL` dengan nama unik, lalu unduh hasil SQL dari File Manager dan simpan secara privat. Backup MariaDB dibuat oleh perintah aplikasi tanpa memerlukan executable `mysqldump`; phpMyAdmin juga dapat digunakan untuk ekspor dan impor.

Untuk mengganti akun pemilik jika kata sandi terlupa:

```sh
python manage.py admin --reset
```

Pastikan variabel `BUKU_DATABASE` yang sama masih aktif. Password dimasukkan melalui prompt tersembunyi. Sesi lama tidak berlaku setelah reset dan transaksi tetap tersimpan.

Jika Terminal tidak tersedia dan Anda ingin menentukan sendiri kata sandi, buat file baru bernama `cpanel_new_password.txt` pada application root `/home/mastercl/buku`. Isi file itu dengan kata sandi baru saja (12–128 karakter), tanpa label. Lalu buka **Execute Python Script** dan jalankan:

```text
/home/mastercl/buku/cpanel_set_owner_password.py
```

Skrip memakai konfigurasi database privat aplikasi, menyimpan hash kata sandi, lalu menghapus `cpanel_new_password.txt` otomatis. Kata sandi tidak ditampilkan pada hasil eksekusi. File `instance/security-scan.json` harus sudah dibuat aplikasi; jika belum ada, buka/restart Passenger satu kali sebelum menjalankan skrip. Jika skrip gagal sebelum menghapus file input, hapus file tersebut sendiri melalui File Manager. Setelah berhasil, masuk dengan kata sandi baru.

Jika Terminal tidak tersedia dan akun yang terlupa adalah akun staf di **Data Akun dan Otorisasi**, gunakan fitur cPanel **Execute Python Script**. Pastikan environment aplikasi (`BUKU_DATABASE` dan `BUKU_SECRET_KEY`) tersedia untuk skrip, lalu jalankan dari application root:

```sh
python /home/USERNAME/bukulam/reset_access_password.py --list
python /home/USERNAME/bukulam/reset_access_password.py --reset-user USERNAME_LOGIN
```

Ganti `USERNAME` dengan akun cPanel dan `USERNAME_LOGIN` dengan nilai pada kolom **User**. Skrip membuat sandi sementara acak dan menampilkannya pada hasil eksekusi satu kali. Catat sandi tersebut, masuk, lalu segera ganti dari **Data Akun dan Otorisasi**. Skrip menolak akun nonaktif dan tidak mengubah akun lain atau data transaksi. Jika fitur Execute Python Script tidak mewariskan environment Setup Python App, reset perlu dijalankan melalui Terminal cPanel atau minta penyedia hosting menjalankan skrip dari virtualenv aplikasi dengan environment yang sama.

Database SQLite lokal tidak otomatis berpindah. Untuk memindahkan datanya, ikuti langkah migrasi pada bagian pemasangan sebelum membuat akun pemilik di hosting. Cadangkan database MariaDB sebelum update aplikasi.

## Jika muncul masalah

Error server dicatat di `instance/errors/application.log` secara default. Log berotasi pada 5 MB sampai lima file (`application.log.1` dan seterusnya). Folder ini berada di application root, bukan `public_html`; unduh melalui File Manager untuk diperiksa. Jika ingin menyimpannya di lokasi lain, atur `BUKU_ERROR_DIR` ke folder privat yang dapat ditulis. Jika folder berada pada storage yang tidak persisten, log dapat hilang saat restart/deploy.

Halaman 500/502/503/504 mencoba ulang otomatis satu kali untuk permintaan GET setelah 2,5 detik. Permintaan POST tidak dicoba ulang agar perubahan data tidak terkirim dua kali. Error yang tetap terjadi menampilkan ID laporan; cari ID yang sama di log aplikasi. Percobaan ulang membantu gangguan sementara, tetapi tidak memperbaiki bug kode.

| Gejala | Pemeriksaan |
| --- | --- |
| 503 / aplikasi gagal startup | Cek log aplikasi/Passenger atau `stderr.log` yang ditampilkan hosting; pastikan dependensi terpasang, secret terisi, Python tepat, dan startup/entry point sesuai tabel. |
| `No module named flask` | Instal requirements di virtualenv yang ditampilkan Setup Python App. |
| `No module named webauthn` | ZIP cPanel terbaru menyertakan `requirements-cpanel.txt` dan `webauthn`. Ekstrak ulang ZIP terbaru, lalu jalankan `python -m pip install -r requirements-cpanel.txt` dari virtualenv aplikasi yang dipilih di Setup Python App dan restart. Jangan memasang paket ke Python sistem atau virtualenv versi lain. |
| `virtualenv/.../3.9` tidak ditemukan, tetapi executable Python tercatat di `virtualenv/.../3.11` atau muncul `No module named encodings` | Versi Python dan path virtualenv pada konfigurasi Passenger tidak selaras. Pilih Python 3.11 di Setup Python App jika tersedia. Jika aplikasi yang sudah ada tetap menunjuk ke folder 3.9, minta Rewumnet memperbaiki atau membuat ulang virtualenv untuk versi yang dipilih sambil mempertahankan application root dan database. Instal ulang requirements setelah virtualenv benar. |
| Pemasangan modul selesai, tetapi pemeriksaan ketersediaan cPanel melaporkan `content type before operation ... doesn't equal ... after operation` | Pesan menyatakan operasi pemasangan sudah dilakukan; pemeriksaan sesudahnya gagal karena respons HTTP berubah. Buka URL aplikasi dan cek log Passenger terbaru. Jika aplikasi merespons normal, verifikasi `webauthn` dengan `python -m pip show webauthn` di virtualenv aplikasi. Jika URL menampilkan 500/503, tangani traceback terbaru di log sebelum mencoba instalasi lagi. |
| 500 / Internal Error saat unduh template Excel | Template dibuat oleh aplikasi saat diunduh. Paket terbaru mengirim template langsung sebagai byte agar tidak bergantung pada file wrapper server yang dapat menolak `BytesIO` (`UnsupportedOperation: fileno`). Ekstrak source terbaru dan restart aplikasi. Jika masih gagal, cocokkan traceback di log Passenger/`stderr.log`; screenshot 500 saja belum memastikan penyebab. |
| Koneksi MariaDB gagal | Pastikan nama database/pengguna memakai prefix cPanel, kata sandi ter-URL-encode, dan host/port sesuai penyedia hosting (sering `localhost:3306`). Pastikan layanan MariaDB menerima koneksi dari aplikasi. |
| Login kembali terus | Gunakan HTTPS, secret tetap, hostname yang benar, dan konfigurasi proxy sesuai hosting. |
| 400 ketika membuka domain | Pastikan `BUKU_TRUSTED_HOSTS` memuat domain yang dipakai, tanpa protokol atau path. |
| Perubahan belum muncul | Restart aplikasi melalui cPanel atau sentuh `tmp/restart.txt`. |
| Gambar login kosong / 404 | Slideshow login memuat delapan gambar, termasuk empat ilustrasi maskot, dengan interval 3 detik. Ekstrak seluruh ZIP agar kode login, JavaScript, dan gambar tersedia. Jika permintaan `/static/` gagal, slideshow mencoba URL aplikasi `/login/visual/` untuk ilustrasi bawaan. Restart aplikasi dan muat ulang halaman login. |
| Halaman statis / contoh bawaan masih muncul | Periksa Application URL, application root, file startup, serta file `index.html` contoh di document root; jangan hapus file website lain tanpa memeriksa asalnya. |

## Batas verifikasi

Pemeriksaan koneksi hanya memastikan MariaDB menerima koneksi; tetap periksa aplikasi pada hosting setelah migrasi. Pemeriksaan lokal tidak dapat memverifikasi kredensial, konfigurasi hak akses, Passenger, DNS, atau SSL pada server cPanel. Produksi tetap memerlukan token penyiapan yang diatur di environment.
