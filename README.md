# Buku — Akuntansi Usaha

Aplikasi web akuntansi Python dengan Flask dan login pemilik. Pengembangan lokal memakai SQLite; hosting cPanel menggunakan MariaDB melalui `BUKU_DATABASE=mysql://...`. Deployment utama menggunakan **cPanel → Setup Python App (Passenger)**. Menjalankan `app.py` di komputer lokal mengaktifkan pemuat ulang kode otomatis.

**Untuk cPanel: unggah `deploy-package/buku-akuntansi-cpanel.zip` dan ikuti [CPANEL.md](CPANEL.md).** Startup file: `passenger_wsgi.py`; entry point: `application`.

Domain tujuan: **https://mastercloud.biz.id/**. Entry point Passenger membatasi hostname ke `mastercloud.biz.id` secara bawaan; konfigurasi dapat diganti melalui `BUKU_TRUSTED_HOSTS` di cPanel. Domain perlu diarahkan ke hosting cPanel dan diberi SSL sebelum aplikasi tersedia.

Panduan alternatif Render, Docker/VPS, dan jaringan Wi-Fi/LAN tetap tersedia di **[DEPLOY.md](DEPLOY.md)**. Paket ini belum menerbitkan URL internet.

## Menjalankan

Gunakan Python 3.10 atau lebih baru. Jalankan dari direktori proyek di Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Buka **http://127.0.0.1:5000**. Server lokal dimulai ulang otomatis saat file Python berubah; template diperbarui saat halaman dimuat ulang. Saat pertama kali dibuka dari komputer server, aplikasi otomatis menampilkan formulir **Siapkan akun usaha**. Tentukan nama pengguna dan kata sandi minimal 12 karakter, lalu masuk dengan akun tersebut. Tidak ada kata sandi bawaan atau perintah terminal yang wajib untuk membuat akun lokal. Hentikan server dengan Ctrl+C.

Penyiapan tanpa token hanya tersedia melalui localhost/loopback pada komputer server dalam mode lokal. Buat akun lokal terlebih dahulu sebelum membuka aplikasi dari perangkat lain. Hosting cPanel tetap memerlukan `BUKU_SETUP_TOKEN` sesuai CPANEL.md. Alternatif untuk pengelola melalui terminal: `python manage.py admin`.

Jangan masukkan key sungguhan ke source code, frontend, dokumentasi, atau screenshot. File `.env`, folder `secrets/`, serta file key dan sertifikat privat dikecualikan dari Git dan image Docker; simpan key produksi di pengaturan environment/secret hosting. Gunakan key terpisah dengan izin dan batas biaya seperlunya. Jika key pernah terunggah atau dibagikan, cabut dan buat pengganti di dashboard provider, lalu periksa pemakaian dan tagihan.

## CSS Tailwind

Template utama memakai utility Tailwind CSS yang dibangun menjadi `static/tailwind.css`. Hasil build sudah disertakan saat deploy; untuk memperbaruinya di Windows, jalankan `.\scripts\build_tailwind.ps1`. CLI Tailwind 3.4.17 akan diunduh otomatis saat pertama kali dibutuhkan. Aturan CSS khusus fitur masih berada di stylesheet masing-masing.

Server lokal menerima koneksi dari jaringan privat agar bisa dibuka lewat HP atau komputer lain pada Wi-Fi yang sama. Setelah membuat akun dari komputer server, jalankan `ipconfig`, cari alamat IPv4 komputer, lalu buka `http://<alamat-ipv4>:5000` di perangkat lain. Jika Windows Firewall meminta izin, izinkan Python pada jaringan **Privat** saja. Lihat [DEPLOY.md](DEPLOY.md) untuk langkah LAN dan akses dari luar jaringan.

Untuk akses melalui jaringan seluler atau Wi-Fi lain, aplikasi harus dipasang pada hosting publik dengan HTTPS; alamat `127.0.0.1` dan alamat LAN tidak dapat diakses dari internet. Domain tujuan di dokumentasi belum berarti aplikasi sudah dipublikasikan.

Untuk mengaktifkan verifikasi perangkat, masuk di ponsel melalui HTTPS, buka **Keamanan perangkat** pada menu, konfirmasi kata sandi, lalu daftarkan perangkat. Simpan kode pemulihan yang ditampilkan sekali. Setelah diaktifkan, akun memerlukan verifikasi perangkat setelah kata sandi dan CAPTCHA. Perangkat memilih sidik jari, pengenalan wajah, atau PIN berdasarkan pengaturannya. Gunakan kode pemulihan jika perangkat tidak tersedia, lalu daftarkan perangkat kembali.

## Tes dan buka aplikasi otomatis setelah perubahan

Untuk tes otomatis dan browser yang ikut disegarkan setelah perubahan, jalankan mode watcher berikut. `app.py` biasa tetap memuat ulang server saat kode Python berubah.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe dev.py
```

Mode ini memeriksa gambar/aset dan menjalankan tes server serta tes browser ketika dimulai dan setiap file Python, HTML, CSS, JavaScript, atau isi folder `static` berubah (termasuk gambar yang ditambah/dihapus). Setelah semua pemeriksaan lulus, kedua ZIP deployment dibuat ulang dan diverifikasi, server dimulai ulang, lalu halaman browser disegarkan otomatis. Browser dibuka sekali saat pratinjau pertama siap. Perubahan yang disimpan saat tes berjalan akan diuji ulang sebelum server diperbarui.

Tes browser menggunakan Microsoft Edge yang terpasang di Windows dengan database sementara. Data usaha lokal tidak digunakan untuk tes. Pratinjau tetap menggunakan database lokal `instance/buku.sqlite3` dan memerlukan akun pemilik seperti biasa. Jika formulir belum disimpan, halaman menampilkan tombol muat ulang agar isian tidak hilang. Jika tes gagal, kesalahan ditampilkan di terminal dan server tidak dimulai ulang sampai tes lulus.

Hentikan dengan Ctrl+C pada terminal yang menjalankan watcher, atau dari terminal lain:

```powershell
.\.venv\Scripts\python.exe dev.py --stop
```

Pilihan tambahan: `--port 5001` jika port 5000 dipakai, `--no-browser` untuk tidak membuka tab, dan `--no-browser-tests` untuk hanya menjalankan tes server. Mode otomatis hanya mengikat `127.0.0.1`, menggunakan konfigurasi lokal, serta tidak menerbitkan perubahan ke hosting. Endpoint penyegaran halaman tidak aktif pada mode produksi. Setelah dependensi berubah, pasang ulang requirements dan mulai ulang watcher.

## Gambar dan transisi login

Halaman login memakai tiga gambar dengan nama file sederhana `login-factory.png`, `login-control-room.png`, dan `login-night.png`. Jika akses gambar melalui `/static` gagal, galeri mencoba jalur aplikasi `/login/visual/<nama>`. Hanya gambar yang berhasil dimuat yang masuk slideshow. Jika semuanya gagal, ilustrasi SIG ringan yang tertanam di halaman tetap tampil. Galeri berganti setiap 6,5 detik dengan crossfade lembut dan zoom tipis, dapat dijeda/dipilih manual, berhenti saat tab tidak aktif atau kursor/fokus berada di galeri, dan menghormati pengaturan kurangi gerakan. Uji browser khusus: `.\.venv\Scripts\python.exe tests/browser_login.py`; uji ini juga ikut dalam watcher ketika tes browser diaktifkan.

## Indikator koneksi web

Di sebelah jam WIB terdapat indikator **Lancar / Cukup / Lambat / Terputus**, waktu respons (ms), dan perkiraan unduh (Mbps). Klik indikator untuk melihat detail atau **Uji sekarang**. Batang sinyal menggambarkan kualitas akses ke aplikasi, bukan pembacaan kekuatan radio Wi-Fi/dBm. Pada localhost hasil hanya mengukur akses ke komputer sendiri; pada alamat LAN hasil mengukur akses jaringan lokal; pada hosting publik hasil mengukur akses ke server tersebut. Indikator ini tidak mengukur kapasitas maksimal paket internet atau kecepatan unggah.

Pemeriksaan respons memakai endpoint kecil setiap 30 detik. Sampel unduh tetap sebesar 128 KiB diambil otomatis paling sering sekali per 5 menit per tab; hasilnya dipakai kembali saat berpindah halaman. Uji manual mengambil satu sampel tambahan. Pemeriksaan dijeda pada tab tersembunyi, dibatasi waktu 8 detik per permintaan, dan tidak mengisi Log & Cache. Sampel unduh adalah data acak tetap di memori, tanpa membaca dokumen atau data usaha. Halaman yang dilindungi tetap memerlukan login untuk mengakses endpoint pengukuran.

Kualitas menggunakan batas praktis respons ?250 ms (lancar), ?800 ms (cukup), dan di atasnya (lambat). Unduh di bawah 3 Mbps dapat menurunkan penilaian ke cukup, di bawah 1 Mbps ke lambat. Hasil dipengaruhi respons server dan ukuran sampel; bukan standar penilaian ISP. Pengukuran memakai [waktu monotonik browser](https://developer.mozilla.org/en-US/docs/Web/API/Performance/now) dan respons yang tidak di-cache, tanpa bergantung pada [Network Information API](https://developer.mozilla.org/en-US/docs/Web/API/NetworkInformation) yang dukungannya terbatas.

## Kapasitas penyimpanan

Bar **Disk** di samping indikator koneksi menampilkan persentase pemakaian dan ruang tersisa pada disk server yang menyimpan database. Klik untuk melihat total kapasitas, pemakaian, ukuran database/log (termasuk WAL/SHM/journal), perubahan ukuran sejak pengukuran sebelumnya pada tab ini, dan pengurangan terakhir setelah pembersihan pada sesi browser tersebut. Nilai memakai satuan biner KiB/MiB/GiB. Angka disk juga mencakup file di luar aplikasi, sedangkan subtotal aplikasi hanya menghitung database dan riwayat log terkelola. Kuota akun hosting dapat berbeda dari kapasitas disk sistem.

Peringatan muncul pada pemakaian **80%**, kondisi kritis pada **90%**. Ruang tersisa di bawah 256 MiB juga memicu peringatan, dan di bawah 64 MiB dianggap kritis. Status diperbarui setiap 60 detik pada tab aktif, memakai cache server 10 detik agar ringan; tombol **Perbarui** meminta pengukuran baru. Endpoint memerlukan login dan tidak menambah riwayat aktivitas. Pengukuran gagal ditampilkan sebagai belum tersedia.

Pemilik/Super Admin dapat membuka **Log & Cache → Rapikan database** untuk menjalankan [SQLite VACUUM](https://www.sqlite.org/lang_vacuum.html) setelah konfirmasi. Proses mengembalikan halaman kosong bekas data yang sudah dihapus tanpa menghapus catatan aktif. Penulisan lain bisa tertunda selama perapian; jalankan saat aktivitas lebih sepi. Aplikasi mensyaratkan ruang bebas dua kali ukuran database beserta berkas pendukung, ditambah cadangan 64 MiB, dan menunda perapian jika checkpoint sedang dipakai pembaca lain. Kebutuhan ruang sementara yang sebenarnya dapat dipengaruhi filesystem dan pengaturan hosting.

Hasil pengurangan setelah **Rapikan database** atau **Hapus log** dihitung dari ukuran berkas database/log sebelum dan setelah tindakan serta catatan auditnya. Hasil bisa 0 B, dan penulisan bersamaan dapat memengaruhi pengukuran. Membersihkan cache memori tidak menjamin pengurangan disk. Tidak ada penghapusan otomatis data usaha atau pembatasan unggahan berdasarkan bar ini: peringatan membantu pengelolaan, tetapi tidak menjamin disk/kuota hosting tidak pernah penuh.

## Log & Cache

Menu **Log & Cache** di sidebar tersedia untuk pemilik akun dan **SUPER ADMIN**. Filter **Akun** menampilkan halaman atau tindakan per akun, 100 catatan per halaman. Pilih **Akses akun** untuk melihat login, logout, dan verifikasi perangkat, atau **Bermasalah** untuk menemukan percobaan login yang gagal dan kesalahan HTTP. Log menyimpan waktu WIB, status HTTP, dan durasi respons. Isi formulir, kata sandi, token, pencarian, dan isi unggahan tidak dicatat.

Riwayat disimpan terpisah di sebelah database usaha, dengan nama `buku.activity.sqlite3` untuk database bawaan. Retensi otomatis membatasi riwayat menjadi **1.000 catatan dan 30 hari**. Tombol **Hapus log** menghapus riwayat dan menyisakan catatan pembersihan; aktivitas berikutnya tetap direkam. File stdout/stderr server yang dikelola terminal atau hosting tidak ikut dihapus.

Tombol **Bersihkan cache** melepaskan cache perhitungan KPI, logo PDF, dan template dari memori proses yang melayani permintaan. Cache terbentuk kembali saat diperlukan; akses pertama bisa lebih lambat. Pada hosting dengan beberapa proses, pembersihan memori tidak disiarkan ke proses lain. Data usaha, akun, unggahan, dokumen, cookie login, dan preferensi browser tetap tersimpan. Pembersihan cache bukan pengganti optimasi kueri atau pengurangan ukuran database usaha.

Aplikasi juga mengirim [`Clear-Site-Data: "cache"`](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Clear-Site-Data) untuk meminta pembersihan cache browser pada HTTPS/localhost jika didukung browser. Halaman tidak dapat membaca ukuran cache HTTP browser atau menjamin jumlah RAM yang dilepas oleh sistem operasi.

## E-Email: pengirim, lampiran, jadwal, dan status

Menu **Auto Reminder → E-Email** menyediakan beberapa akun pengirim dari SMTP hosting, Gmail/Google Workspace (App Password/OAuth), dan Outlook/Microsoft 365 (OAuth). Pemilik/Super Admin mengatur akun dan menghubungkan OAuth di aplikasi. Kredensial disimpan terenkripsi; kata sandi tidak ditampilkan kembali. Isi penerima, subjek, text, maksimal 5 lampiran (5 MiB/file, 10 MiB total), waktu WIB, dan pola sekali/harian/mingguan/bulanan beserta tanggal akhir. Lampiran disimpan sekali per jadwal.

Status pengiriman mencakup menunggu, sedang mengirim, terkirim ke SMTP, sebagian ditolak, gagal, belum pasti, dan dibatalkan. Riwayat/notifikasi di halaman diperbarui ketika tab aktif. Diterima SMTP belum memastikan inbox atau dibaca. Pengiriman tidak pasti tidak diulang otomatis, dan klaim slot jadwal mencegah pengiriman ganda antar-worker. Jadwal serta lampiran tetap tersimpan ketika aplikasi ditutup.

Server harus aktif untuk menjalankan jadwal. Worker lokal berjalan setelah permintaan Web pertama; hosting yang menidurkan proses Web sebaiknya memakai cron `python manage.py email-dispatch --limit 10`, atau worker khusus `python manage.py email-worker`. `BUKU_EMAIL_WORKER=0` menonaktifkan worker tertanam. Lihat [panduan pengaturan ketiga penyedia dan worker](static/EMAIL_SETUP.md), termasuk callback OAuth, kebutuhan izin organisasi, makna status, backup kredensial, dan keterbatasan pengiriman.

## Fitur

- Header menampilkan jam berjalan dalam WIB (Asia/Jakarta), hari, tanggal, nama bulan, dan tahun. Klik **Deteksi kota → Gunakan lokasi perangkat** untuk meminta izin lokasi browser dan mencari nama kota melalui [BigDataCloud](https://www.bigdatacloud.com/docs/article/why-is-reverse-geocoding-api-free). Permintaan dikirim langsung dari browser memakai koordinat saat itu; koordinat tidak disimpan oleh aplikasi. Nama kota dapat diisi manual dan disimpan pada browser. Deteksi lokasi memerlukan localhost atau HTTPS serta koneksi internet; nama kota hasil deteksi digunakan kembali hingga lima menit saat berpindah halaman, dan dapat diperbarui lewat tombol lokasi.

- Input Data Tagihan menyediakan saran otomatis saat mengetik pada kolom GROUP, NAME 2, dan PROJECT dari Data Soldto Customer. Tombol panah membuka daftar dengan kotak pencarian; pilih saran dengan klik atau tombol panah atas/bawah lalu Enter. Nilai manual tetap dapat disimpan.

- Upload Excel pada menu DATA BASE dapat memilih hingga 10 file `.xlsx`/`.xls` sekaligus menggunakan Ctrl atau Shift. Batas tiap file tetap 10 MB dan 10.000 baris. Semua file divalidasi dan disimpan bersama; bila satu file gagal, seluruh upload dibatalkan. Pada OPEN ITEM, Tanggal Penarikan SAP mengikuti isi tiap file; tanggal snapshot manual menjadi pengisi tanggal yang kosong. Upload tetap menambahkan data, jadi hindari mengunggah ulang file yang sama.

- **DATA BASE → Data base KPI Penerimaan → Monitoring KPI Penerimaan** menampilkan kolom detail transaksi dari database, TRIGGER, nilai otomatis Des 25–Des 26, serta perbandingan Des–Jan sampai Nov–Des. Detail dan nilai bulanan terisi berdasarkan TRIGGER; nilai bulanan mengikuti VLOOKUP exact match dan mengambil Amount in local currency sesuai bulan Tanggal Penarikan SAP. Nominal tidak memakai awalan Rp; jika tidak ditemukan, nilainya 0. Isi TRIGGER dan kolom perbandingan secara manual, tambah/hapus baris, lalu klik **Simpan**. Unduhan Excel memakai hasil hitung terbaru; perubahan dari tab lain harus dimuat ulang sebelum penyimpanan.

- Dashboard saldo kas, pemasukan, pengeluaran, dan laba bersih.
- Submenu Dashboard **Penerimaan Transaksi DS** menampilkan realisasi Januari–Desember dari FBL5N ALL ITEM dalam tabel seperti Excel. Pilihan awal Document Type adalah **AB + DZ + DA**, dengan tanggal dari **Tanggal Penarikan SAP** dan nominal **kebalikan tanda total Amount in local currency**. Koreksi tetap mengurangi penerimaan bersih. Nominal dijumlahkan pada kolom Jan–Des sesuai bulan dan tahun Tanggal Penarikan SAP; tanggal kosong/tidak valid tidak dijumlahkan. Tanda nominal, tahun, customer, dan bulan prognose bisa dipilih pada filter. Customer dikelompokkan menurut Name 2 di Data Soldto Customer melalui kode Customer/Soldto; jika pemetaan belum tersedia, Name 1 dipakai. Kolom Prognose kuning dijumlahkan dari **PROGNOSE** di **Action & Prognose** untuk TAHUN dan BULAN terpilih, lalu dicocokkan ke Name 2 melalui kode Customer/Soldto. Baris prognose untuk customer yang belum memiliki realisasi pada tahun tersebut tetap ditampilkan. Kolom Total Setahun menjumlahkan realisasi Januari sampai Desember per customer dan Grand Total. Unduhan Excel/PDF dan cetak A4 mengikuti filter.
- Submenu Dashboard **AGING CUSTOMER & PROJECT** merangkum piutang FBL5N OPEN ITEM menurut **NAME2** dan **PROJECT** dari Data Soldto Customer, dihubungkan melalui kode Customer/Soldto. Laporan menampilkan subtotal per customer dan Grand Total, dengan bucket CURRENT, 0–45, 46–135, 136–365, dan >365 berdasarkan Arrears after net due date. Filter bulan/tahun Clearing Document, customer, project, dan Soldto juga berlaku pada unduhan Excel/PDF serta cetak A4. Nominal tampil tanpa awalan Rp. Jika pemetaan Soldto belum tersedia, kolom Name2/Project pada FBL5N dipakai; nilai kosong ditandai Tanpa Name 2 atau Tanpa Project.
- Tambah dan hapus transaksi, pencarian, dan filter bulan.
- Jurnal debit/kredit otomatis dan laporan laba rugi berbasis kas.
- Grafik arus kas enam bulan dan pengeluaran per kategori.
- Ekspor CSV, cetak laporan, dan tampilan responsif.
- **FBL5N OPEN ITEM** menyediakan filter daftar centang untuk Company Code, Customer/Soldto, Name 1, Document Type, dan Clearing Document. Pilihan diambil dari seluruh data tersimpan. Centang beberapa nilai pada kolom yang sama untuk menggabungkannya; filter antar kolom diterapkan bersama. Tanpa centang berarti semua nilai, sedangkan `(Kosong)` memilih sel kosong. Klik **Terapkan Filter**; hasil, pagination, Excel/PDF, serta **Pilih semua hasil** mengikuti filter aktif. Klik **Reset** untuk menampilkan seluruh data kembali.
- **FBL5N ALL ITEM** menyediakan filter daftar centang untuk Company Code, Customer/Soldto, Name 1, dan Document Type, dengan cara penggunaan yang sama. Pilihan, hasil, unduhan Excel/PDF, serta pilihan baris mengikuti data ALL ITEM.
- Login dengan password hash, pembatasan percobaan masuk, CSRF, cookie sesi, dan logout.
- Penyiapan akun pertama melalui token rahasia pada hosting.
- Pemeriksaan kesehatan `/healthz`, backup database yang dikonfigurasi (SQLite lokal atau MariaDB cPanel), dan konfigurasi disk persisten.
- Menu sidebar **DATA BASE**: **FBL5N OPEN ITEM**, **FBL5N ALL ITEM**, **FB5LN CLEARING**, dan **Data Soldto Customer**. Tiap submenu mempunyai penyimpanan data terpisah, upload `.xlsx`/`.xls`, tambah/edit/hapus baris, pencarian, pagination, download Excel, cetak PDF, serta centang dan hapus beberapa baris. Data Soldto Customer memakai kolom awal Customer, Name 1, Project, Name 2, Group, dan Status Soldto; header dapat mengikuti file Excel saat tabel masih kosong. Kolom nominal ditampilkan sesuai kode mata uang (IDR menjadi Rp), dan kolom tanggal memakai format DD-MMM-YYYY; format ini juga digunakan pada PDF dan unduhan Excel. Belum ada koneksi langsung ke SAP.
- Menu **Data Base Perusahaan & Karyawan** berisi **Data Perusahaan** dan **Data Karyawan**, dengan kolom sesuai lembar kerja perusahaan dan karyawan. Ketik langsung pada sel atau tempel beberapa baris dari Excel; gunakan Tab untuk pindah sel dan Enter untuk pindah baris. Tambah atau hapus baris, lalu klik **Simpan**. Data kedua tabel disimpan terpisah dan dapat diunduh sebagai Excel. Nomor pegawai dan telepon dipertahankan sebagai teks agar nol di depan tidak hilang. Kolom Spesimen dapat diisi nama atau keterangan spesimen.
- **Membuat Dokumen** menggunakan database perusahaan dan karyawan yang sama. Pilih perusahaan, karyawan penandatangan, dan karyawan penerima pada dokumen tagihan, Presentasi SKBDN, atau Presentasi Bank. Nama, alamat, proyek, jabatan, serta kontak mengikuti data tersimpan terbaru, termasuk saat PDF dibuat. Klik **Sinkronkan database** setelah mengubah sumber; halaman juga memeriksa pembaruan saat kembali aktif dan setiap 15 detik. Data terhubung dapat diubah melalui menu database; pilih **Isi manual** untuk melepas hubungan. Draf lama yang diisi manual tetap dapat dipakai. Status E-sign dan Spesimen ditampilkan sebagai referensi data karyawan; pembubuhan tanda tangan dilakukan melalui menu Bubuhkan Spesimen. Presentasi SKBDN/Bank mempunyai draf dan PDF tersendiri, dengan bank tujuan serta rincian dokumen yang diisi manual; referensi tagihan bersifat opsional.
- Dokumen memakai logo SIG dari [sumber resmi](https://sig.id/identitas-perusahaan), disimpan lokal pada `static/sig-logo-source.jpg` dan ditampilkan melalui viewport `static/sig-logo.svg`. Footer mencantumkan alamat South Quarter, telepon, faks, situs SIG, serta balok hitam–abu–merah bertingkat. Surat Pengantar menampilkan proyek dan SOLDTO pada paragraf pembuka, kemudian Periode, Nilai Tagihan bulat dengan notasi `Rp. 61.912.193,-` beserta terbilang tanpa sen, serta keterangan PPN. Nilai pada dokumen keuangan lain tetap mengikuti nominal dan pecahan sumber. Terbilang diawali huruf kapital. Angka contoh tidak dijadikan data bawaan.
- Tombol pilihan pada **Tempat surat** membuka daftar kota. Kota baru dapat disimpan sekali dan dipilih kembali pada dokumen lain. **Kontak konfirmasi — lembar 2** dan **Kontak penerima** mempunyai pilihan karyawan tersendiri, sehingga kontak dapat berbeda dari penandatangan. Cari nama pada pop-up untuk mengisi jabatan/unit, perusahaan, telepon, dan email dari Data Karyawan. Pilihan kontak ikut disimpan dalam draf dan mengikuti perubahan sumber. Mode **Ikuti penandatangan** mempertahankan perilaku draf lama; **Isi manual** melepas hubungan kontak tersebut.
- Menu sidebar **Monitoring** dengan submenu **Direct Selling**. Halaman tersendiri sudah tersedia; data monitoring masih kosong.

Database lokal `instance/buku.sqlite3` dibuat otomatis dan dimulai kosong. Data tetap tersimpan setelah browser atau server ditutup. Buat cadangan konsisten dengan `python manage.py backup backups/nama-baru.sqlite3`. CSV merupakan arsip ekspor; impor CSV belum tersedia. Nominal menggunakan rupiah bulat, maksimum Rp 1 triliun per transaksi.

Pengujian pilihan kota dan kontak: `.venv/Scripts/python.exe tests/browser_document_contacts.py --screenshots .test-artifacts` (Microsoft Edge). Tes memakai database sementara dan memeriksa penyimpanan draf, sinkronisasi kontak, PDF dua halaman, serta tampilan ponsel.

Data localStorage dari versi React/Next.js tidak otomatis dipindahkan ke SQLite. Jika sebelumnya ada transaksi di versi tersebut, simpan ekspornya terlebih dahulu.

File utama: `app.py` (server dan logika), `manage.py` (akun dan backup), `templates/` (halaman), dan `static/` (tampilan responsif). Halaman dirender oleh Python; JavaScript hanya untuk kemudahan antarmuka. Jalankan server, bukan membuka HTML secara langsung.

## Dashboard Laporan DS

Buka **Dashboard → Dashboard Laporan DS** untuk tabel **TREND AR DIRECT SELLING** seperti Excel. Pilih periode laporan dan satuan IDR Miliar, IDR Juta, atau Rupiah. Periode awal tampilan mengikuti bulan terbaru pada FBL5N ALL ITEM. Tabel memuat tiga periode pembanding, total YTD kedua tahun, MoM/YoY/YTD, serta kesimpulan kinerja.

Beginning Balance memakai total Amount in local currency dari **FBL5N OPEN ITEM** untuk bulan yang sama berdasarkan **Clearing Document**. Bila satu bulan memiliki beberapa tanggal snapshot, hanya tanggal terakhir bulan itu yang dijumlahkan. Bulan yang tidak memiliki total sumber dapat dihitung dari Ending Balance bulan sebelumnya bila arus bulan terkait lengkap. Saldo akhir snapshot pada bulan paling awal tetap menjadi saldo acuan untuk menghitung periode yang tidak memiliki total bulanan langsung.

Payment & Clearing = kebalikan tanda Amount in local currency untuk **AB + DZ + DA**; New Invoice = Amount in local currency **RV** sesuai tanda sumber. Keduanya mengikuti **Tanggal Penarikan SAP**. Balance After = Beginning Balance − Payment & Clearing; Ending Balance = Balance After + New Invoice.

MoM = bulan ini / bulan lalu − 1. **YoY memakai bulan yang sama pada tahun lalu** (contoh Mar 2026 dibanding Mar 2025, selisih 12 bulan). **YTD = total tahun ini / total tahun lalu − 1**. Rumus berlaku pada Payment & Clearing dan New Invoice; selisih nominal juga ditampilkan dengan arah tahun ini dikurangi tahun lalu. Total YTD masing-masing tahun menjumlahkan Januari sampai bulan laporan. MoM/YoY saldo akhir juga disediakan.

Bulan yang belum diunggah tidak dianggap nol. Celah bulan pada rantai saldo membuat saldo lanjutan belum dapat ditentukan. Total YTD dengan cakupan belum lengkap ditandai sebagai total sementara; perbandingan YTD menunggu cakupan kedua tahun lengkap. Pembagian nol ditampilkan sebagai belum dapat dihitung. Hitungan memakai nilai IDR penuh dan tampilan dibulatkan setengah ke atas menjadi dua desimal.

**Download Excel** menghasilkan workbook berumus dengan lembar Dashboard Laporan DS, Sumber Bulanan, dan Saldo Acuan; Excel menghitung ulang saat dibuka. **Cetak A4** menyediakan laporan landscape. Laporan hanya membaca sumber dan tidak menulis ulang transaksi atau saldo.

Pengujian: `.venv/Scripts/python.exe -m unittest discover -s tests -p test_ds_trend_report.py` dan `.venv/Scripts/python.exe tests/browser_ds_trend_report.py` (Microsoft Edge, database sementara).

## TOP TEN DS

Menu **Dashboard → TOP TEN DS** menyediakan **Penerimaan**, **Aging Customer**, dan **New Invoice**. Ketiganya menyediakan grafik batang horizontal hingga 10 customer terbesar, ringkasan nilai, filter periode, pilihan tampilan grafik/tabel, dan cetak. Nama mengikuti Name 2 dari Data Soldto Customer; nama sumber dipakai bila belum terhubung. Saldo diurutkan dari yang terbesar; koreksi/kredit tetap diperhitungkan dan hanya saldo positif yang masuk peringkat.

**Penerimaan** bersumber dari FBL5N ALL ITEM dengan perhitungan yang sama seperti Penerimaan Transaksi DS: Document Type AB + DZ + DA, kebalikan tanda Amount in local currency, serta bulan/tahun dari Tanggal Penarikan SAP. Filter semua bulan menjumlahkan satu tahun; memilih satu bulan menampilkan penerimaan bulan tersebut.

**New Invoice** berada di **Dashboard → TOP TEN DS → New Invoice**, dengan grafik, tabel, filter periode, ringkasan, dan cetak yang sama seperti Penerimaan. Sumbernya FBL5N ALL ITEM khusus **Document Type RV**. Nilai invoice bersih menjumlahkan **Amount in local currency sesuai tanda sumber**, sehingga koreksi negatif mengurangi nilai invoice. Bulan/tahun mengikuti **Tanggal Penarikan SAP** dan customer mengikuti Name 2. Data AB, DZ, DA, dan jenis dokumen lain tidak masuk grafik New Invoice.

**Aging Customer** bersumber dari FBL5N OPEN ITEM dan menggabungkan nilai customer dari rincian laporan aging tanpa menghitung ulang subtotal. Pilih peringkat Total piutang, Piutang jatuh tempo, Current, 1–45, 46–135, 136–365, atau >365 hari. Umur mengikuti kolom arrears sumber, atau dihitung dari Net due date jika kolom arrears belum tersedia. Filter bulan/tahun mengikuti Clearing Document, seperti laporan aging yang sudah ada; pilihan awal mencakup seluruh periode. Tampilan tabel menyediakan rincian kelompok umur piutang.

Pengujian: `.venv/Scripts/python.exe -m unittest discover -s tests -p test_top_ten_ds.py` dan `.venv/Scripts/python.exe tests/browser_top_ten_ds.py` (Microsoft Edge, database sementara).

## Mengelola data Excel

Pada **FBL5N ALL ITEM**, bagian **Hapus berdasarkan Tanggal Penarikan SAP** menyediakan daftar tanggal dari data tersimpan. Pilih tanggal, klik **Lihat jumlah**, lalu **Hapus … baris** dan konfirmasikan. Jumlah serta penghapusan mencakup seluruh baris ALL ITEM pada tanggal tersebut, termasuk halaman lain dan baris di luar filter/pencarian aktif. Tanggal lain, tanggal kosong/tidak valid, serta dataset lain tetap tersimpan. Jika jumlah berubah sejak pratinjau, penghapusan dibatalkan agar jumlah diperiksa kembali. Akun hanya melihat tidak dapat menghapus. Fitur OPEN ITEM tetap memakai Clearing Document.

Template awal FBL5N OPEN ITEM tersedia dalam `excel-templates/Template_FBL5N_OPEN_ITEM.xlsx` (18 kolom sumber beserta kolom aging hasil hitung); ALL ITEM dalam `excel-templates/Template_FBL5N_ALL_ITEM.xlsx` (24 kolom). Urutan ALL ITEM: Tanggal Penarikan SAP, Company Code, Customer, Name 1, Assignment, Document Number, Invoice reference, Baseline Payment Dte, Document Type, Clearing Document, Clearing Fiscal Year, Posting Date, Document Date, Net due date, Arrears, Currency, Amount in doc. curr., Amount in local currency, User Name, Text, Terms of Payment, G/L Account, Material, dan Material Description. Keduanya berisi sheet Data kosong dan Petunjuk, dengan format teks untuk kode, tanggal untuk kolom tanggal, serta angka untuk nominal. Arrears berformat angka bulat. Isi Data mulai baris 2. Buat ulang file dengan `python scripts/create_excel_templates.py`.

Tombol **Unduh template** selalu memakai kolom tabel saat ini, termasuk layout hasil upload Anda. Kolom bawaan baru diterapkan pada tabel awal yang kosong; data yang sudah terisi dan kolom kustom tetap dipertahankan.

Pada **FBL5N ALL ITEM**, kolom **Tanggal Penarikan SAP** berada di samping nomor urut, sebelum Company Code. Pada template Excel, tanggal menjadi kolom pertama. Isi tanggal pengambilan data dari SAP melalui template atau kalender pada formulir tambah/edit. Saat memperbarui data lama atau mengunggah file SAP tanpa kolom ini, tanggal dibiarkan kosong; nilai kolom lainnya tetap sesuai. Tanggal ini menjadi acuan bulan dan tahun realisasi Penerimaan Transaksi DS. Contoh: tanggal 31 Oktober 2026 memasukkan nominal pada kolom Okt tahun 2026.

Pengujian browser untuk filter ALL ITEM, pilihan lintas halaman, ekspor, serta kalender tambah/edit Tanggal Penarikan SAP: `.venv/Scripts/python.exe tests/browser_all_item_filters.py` (Microsoft Edge, database sementara).

Buka salah satu submenu DATA BASE. Klik **Upload Excel** untuk menambahkan data, atau **Unduh template** jika ingin mengisi format awal. Selama tabel masih kosong, header pada baris pertama dari sheet pertama yang berisi data menentukan kolom. Setelah ada data, file berikutnya harus mempunyai header yang sama; urutan kolom boleh berbeda. Impor menambahkan baris dan tidak mengganti data lama; mengunggah file yang sama lagi akan menambahkan baris duplikat.

Klik **Tambah data**, **Edit**, atau **Hapus** pada tabel untuk mengelola baris. Minimal satu kolom harus diisi. Tanggal Excel ditampilkan sebagai ISO, kode dengan nol awal dipertahankan jika disimpan sebagai teks atau format angka nol, dan tipe angka/boolean dari impor dipertahankan saat diedit. Isian baru secara manual disimpan sebagai teks agar kode dokumen tidak berubah. Pencarian berlaku pada seluruh kolom; tabel menampilkan 50 baris per halaman.

**Download Excel** dan **Cetak PDF** mengikuti pencarian dan mencakup semua halaman hasil. PDF dibuka di tab baru untuk disimpan atau dicetak melalui penampil PDF browser. Tabel lebar dibagi menjadi kelompok maksimal 8 kolom dengan kolom pertama diulang, dan judul kolom diulang pada setiap halaman.

Batas: file 10 MB, 10.000 baris per upload, 60 kolom, header 100 karakter, dan sel 2.000 karakter. PDF maksimal 2.000 baris; gunakan pencarian untuk membatasi hasil. Excel tetap mengekspor seluruh hasil. Sheet lain, style rumit, merge cell, makro, dan rumus tidak diimpor sebagai fitur spreadsheet. `.xlsx` yang berisi rumus ditolak; gunakan **Paste Values** terlebih dahulu. Teks mirip formula diekspor sebagai teks sehingga tidak dieksekusi Excel.

Data tersimpan pada database SQLite yang sama, dalam tabel terpisah dari transaksi kas; impor tidak membuat jurnal kas otomatis. Backup melalui `manage.py backup` mencakup data Excel dan akun. Konflik edit dari dua perangkat ditolak agar perubahan terbaru tidak tertimpa tanpa sengaja.

## Membuat paket deploy

```powershell
.\.venv\Scripts\python.exe scripts/package_deploy.py
```

Hasil: `deploy-package/buku-akuntansi-cpanel.zip` untuk diunggah ke cPanel, `deploy-package/buku-akuntansi-deploy.zip` untuk source lengkap, dan checksum SHA-256. Database, password, `.env`, dan virtual environment tidak disertakan.

Sebelum membuat ZIP, skrip memeriksa referensi static dalam template, URL static literal dalam HTML/JavaScript, URL gambar dalam CSS lokal, serta isi gambar raster dan SVG. Nama file harus cocok persis, termasuk huruf besar/kecil agar sesuai hosting Linux. Seluruh file `static` dimasukkan dan dicocokkan ukuran/hash-nya dengan isi kedua ZIP. File `static-assets-manifest.json` ikut di dalam ZIP untuk memeriksa hasil ekstraksi di hosting. Jika pemeriksaan gagal, ZIP sebelumnya tetap dipertahankan; perbaiki kesalahan lalu buat ulang sebelum diunggah.

Untuk pemeriksaan aset saja: `.\.venv\Scripts\python.exe scripts/check_assets.py`. Setelah ekstraksi di cPanel, jalankan `python scripts/check_cpanel.py --assets-only` dari virtualenv aplikasi. Pemeriksaan ini mendeteksi aset yang hilang atau berbeda dari manifest tanpa mengakses database. Pengaturan URL dan izin akses web server tetap perlu diperiksa melalui browser.

## Pengujian

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe tests/browser_smoke.py
```

Aplikasi menggunakan satu pembukuan bersama yang dapat diakses pemilik dan akun staf dari beberapa perangkat. Otorisasi Akses menyediakan All Menu, menu tertentu, dan HANYA MELIHAT. Batasan berlaku pada halaman, API, unduhan, dan pencarian global. HANYA MELIHAT mengizinkan baca/unduh serta pemrosesan PDF tanpa menyimpan perubahan; penyimpanan dan pengiriman reminder ditolak. Pemilik dan SUPER ADMIN memiliki akses pengelolaan penuh. Data referensi yang diperlukan editor dokumen tetap dapat dibaca melalui API editor tersebut. Belum ada isolasi banyak perusahaan atau audit perubahan setiap kolom; jurnal kas belum mencakup piutang, utang, persediaan, pajak, atau penyusutan. Produksi memerlukan HTTPS, `BUKU_SECRET_KEY` tetap, dan disk persisten; konfigurasi dan langkahnya ada di DEPLOY.md.

Referensi: [dokumentasi resmi Flask dan SQLite](https://flask.palletsprojects.com/en/stable/tutorial/database/).

## Bubuhkan Spesimen

Menu **Bubuhkan Spesimen** menyediakan **Tanda Tangan**, **Stempel**, dan **Logo**. Unggah PDF (maksimal 10 MB, 200 halaman, tanpa kata sandi) dan gambar PNG/JPG (maksimal 2 MB). Pratinjau PDF tampil langsung di halaman. Geser gambar dengan mouse/jari atau klik halaman untuk menempatkannya. Tarik kotak hijau di sudut kanan bawah gambar untuk mengubah ukuran dengan proporsi tetap. Pilih halaman dengan tombol panah; perbesar tampilan jika diperlukan. Posisi juga dapat disesuaikan lewat tombol panah keyboard atau isian angka di **Atur posisi dan ukuran dengan angka**. Pilih semua halaman bila diperlukan, lalu klik **Bubuhkan & Unduh PDF**. Gambar mempertahankan proporsinya dan transparansi PNG. File PDF asli tidak diubah dan tidak disimpan. Gambar hanya disimpan bila Anda memilih **Simpan logo** pada menu Logo. Untuk menambahkan beberapa spesimen, unggah kembali PDF hasil unduhan melalui submenu berikutnya. Tanda tangan yang dibubuhkan adalah gambar, bukan tanda tangan digital tersertifikasi.

Pratinjau menggunakan PDF.js yang disertakan secara lokal di `static/vendor/pdfjs/`; dokumen tidak dikirim ke layanan luar. Tes interaksi penempatan: `.venv/Scripts/python.exe tests/browser_specimens.py` (Microsoft Edge).

Submenu **Edit PDF** menyediakan gabung, pisah ke ZIP, hapus/ekstrak/atur halaman, kompres dan perbaiki PDF, gambar ke PDF, PDF ke JPG per halaman, rotasi, nomor halaman, tanda air teks, potong margin, tambah teks, isi formulir PDF, buka PDF berkata sandi, proteksi AES-256, bandingkan teks, dan ekspor Markdown. Berkas diproses tanpa disimpan; batasnya 10 MB dan 200 halaman per PDF. Konversi Office, OCR, PDF/A, redaksi permanen, terjemahan, dan fitur AI memerlukan mesin tambahan dan ditandai belum tersedia.

Pada submenu **Logo**, unggah gambar, isi nama opsional, lalu klik **Simpan logo**. Koleksi tersimpan dalam database SQLite aplikasi sehingga tetap tersedia setelah browser/server ditutup dan tercakup dalam backup `manage.py backup`. Klik **Gunakan** untuk memasang logo tersimpan pada PDF tanpa unggah ulang, atau **Hapus** lalu konfirmasikan untuk menghapusnya dari koleksi. File identik tidak disimpan dua kali. Gambar tanda tangan dan stempel tetap diproses tanpa disimpan.

Menu **Dashboard** memiliki submenu **Dashboard KPI DS** dan **Dashboard Laporan DS**, masing-masing dengan halaman tersendiri. Dashboard Laporan DS menampilkan tabel tren AR, perbandingan periode, kesimpulan, dan Excel berumus. Dashboard KPI DS dan halaman utama Dashboard menampilkan ringkasan FBL5N, umur piutang debit, realisasi clearing, tren bulanan, serta target penagihan per periode dan mata uang. Pilihan periode pada URL dipakai saat halaman dibuka. Klik panah di sebelah kanan Dashboard untuk membuka/menutup submenu.

Menu **Membuat Dokumen** menyediakan submenu **Dokumen Tagihan**, **Dokumen Presentasi SKBDN**, dan **Dokumen Presentasi Bank**. Dokumen Tagihan memiliki submenu **Input Data Tagihan**, **Surat Pengantar**, **E-Invoice 1**, **E-Invoice 2**, **BAP**, **BASTB**, dan **Lampiran BASTB**. Kedua jenis presentasi menyediakan draf dan PDF tersendiri dengan bank tujuan, rincian dokumen, serta referensi tagihan opsional.

Klik **Isian tambahan** pada editor dokumen untuk membuka kolom manual yang diringkas, termasuk penerima, alamat, penandatangan, dan catatan. Tombol yang sama dapat menyembunyikan kembali isian tanpa menghapus nilainya. Kolom yang terhubung ke database tetap mengikuti sumbernya. Catatan E-Invoice 2 juga ditampilkan pada pratinjau dan cetak browser.

## Input Data Tagihan

Buka **Membuat Dokumen ? Dokumen Tagihan ? Input Data Tagihan**. Isi sel langsung seperti Excel, tambah baris, atau tempel beberapa sel/baris sekaligus dari Excel. Tab berpindah sel dan Enter berpindah baris. Klik **Simpan** untuk menyimpan semua perubahan, termasuk penghapusan baris. Data tetap tersimpan di SQLite dan termasuk dalam backup aplikasi; tidak menambah transaksi kas otomatis. Maksimal 500 baris, kode teks 500 karakter dan angka nonnegatif dengan maksimal 6 desimal. Gunakan koma untuk angka desimal.

Kolom mengikuti contoh: No, Nomer Surat/NPO, SOLDTO, TPP/FP, No Kwitansi/Invoice, Nomor SPB, Nomor Faktur Pajak, Bulan Release, Quantity, Sisa Quantity otomatis, Harga Jual, DPP, PPN 12%, PPH 1,5%, Nilai Piutang SAP, serta dua kolom Tagihan WAPU. Nomor baris otomatis. Pilih Nomor SPB/PO sumber dan isi Quantity; Harga/ton otomatis dari Harga Satuan Monitoring PO dan Harga Jual otomatis dari Quantity dikali Harga/ton. Kedua kolom harga hanya dapat dibaca.

Rumus menggunakan ketentuan pada contoh pengguna: DPP = Harga Jual ? 11/12; PPN = DPP ? 12%; PPH = Harga Jual ? 1,5%; Nilai Piutang SAP = Harga Jual + PPN; Tagihan WAPU = DPP ? PPH; Tagihan WAPU berikutnya = DPP + PPN ? PPH. Nilai ditampilkan dua desimal dengan pembulatan setengah ke atas, dan total dijumlahkan sebelum pembulatan tampilan.

**Unduh template** menyediakan workbook kosong; **Download Excel** mengekspor data dan total. Kolom Harga per ton tambahan ada di kolom U Excel (setelah penambahan GROUP, NAME 2, dan PROJECT) untuk menjaga data saat diunggah kembali. **Upload Excel** menambahkan data menggunakan template .xlsx/.xls; file identik yang diunggah ulang juga menambahkan baris. Hasil rumus Excel harus ditempel sebagai nilai (Paste Values) sebelum upload. Kolom hasil hitung akan dihitung ulang oleh aplikasi. Saat versi data di tab/perangkat lain berubah, penyimpanan ditolak tanpa menghapus isian lokal; muat ulang setelah menyalin perubahan yang ingin dipertahankan.

Pengujian: `.venv/Scripts/python.exe -m unittest discover -s tests -p test_invoices.py` dan `.venv/Scripts/python.exe tests/browser_invoices.py` (Microsoft Edge).

## PO Direct Selling

Buka **Monitoring ? PO Direct Selling**. Tabel mengikuti contoh: No, SOLDTO, Tanggal Input Jaminan, Tanggal SPB/PO, Nomor SPB/PO, Jenis Material/Barang, Spesifikasi, Volume PO (TON), Harga Satuan, Harga Jual, DPP, PPN 12%, dan Nilai Total SPB; dua kolom tambahan menampilkan Quantity Terpakai dan Sisa PO. Isi dan edit sel langsung, tambahkan/hapus baris, atau salin-tempel beberapa sel dari Excel. Tekan **Simpan** untuk menyimpan semua perubahan. Data PO memiliki penyimpanan dan versi sendiri, terpisah dari tagihan, DATA BASE, dan jurnal kas; seluruhnya tercakup dalam backup SQLite aplikasi.

Harga Jual = Volume PO ? Harga Satuan; DPP = Harga Jual ? 11/12; PPN = DPP ? 12%; Nilai Total SPB = Harga Jual + PPN. Perhitungan mengikuti contoh pengguna, dengan pembulatan setengah ke atas pada tampilan dua desimal dan total dari nilai sebelum pembulatan. Total Harga Satuan juga dijumlahkan sesuai baris Total pada lampiran.

Angka desimal memakai koma; harga dapat ditempel seperti `Rp1.235.000`. Tanggal menerima `2026-05-10`, `10 Mei 2026`, atau format hari-bulan-tahun. Kode dan nomor disimpan sebagai teks untuk mempertahankan nol di depan. **Unduh template**, **Upload Excel**, dan **Download Excel** menggunakan format kolom yang sama; upload menambahkan baris (maksimal 500 baris total), sehingga upload file yang sama lagi dapat menambahkan duplikat. Bila Excel memakai rumus, gunakan Paste Values sebelum upload; kolom hasil dihitung ulang oleh aplikasi.

Pengujian: `.venv/Scripts/python.exe -m unittest discover -s tests -p test_po_direct_selling.py` dan `.venv/Scripts/python.exe tests/browser_po_direct_selling.py` (Microsoft Edge).

## Pemakaian volume PO oleh tagihan

**Nomor SPB/PO** pada Input Data Tagihan mengacu ke **Nomor SPB/PO** di Monitoring ? PO Direct Selling, misalnya `KU.08.02/WB-4B.0745/2025`. Quantity semua tagihan yang tersimpan untuk nomor itu dijumlahkan sebagai pemakaian. **Sisa PO = total Volume PO ? total Quantity tagihan**. Contoh Volume 1.000 ton, tagihan 70 ton, sisa 930 ton; tagihan berikutnya 30 ton membuat sisa 900 ton. Volume awal tidak dikurangi secara permanen. Mengedit, memindahkan acuan PO, atau menghapus tagihan otomatis menghitung ulang pemakaian dan sisa setelah Simpan.

Nomor PO dicocokkan tanpa membedakan huruf besar/kecil atau spasi. Beberapa baris PO dengan nomor sama dijumlahkan volumenya; pemakaian dan sisa dihitung satu kali per nomor pada TOTAL. Sisa Quantity di tagihan berupa nilai otomatis yang tidak bisa diedit; angka sisa dari Excel diabaikan dan dihitung ulang. PO yang belum ditemukan ditandai pada tabel, dengan sisa kosong; data lama tetap tersedia agar nomor dapat diperbaiki.

Monitoring PO menampilkan **Quantity Terpakai** dan **Sisa PO** di kolom N dan O. Klik **Muat ulang** untuk mengambil perubahan terbaru dari halaman lain. Penyimpanan menolak peningkatan pemakaian yang melebihi volume PO, dan menolak penghapusan/penggantian nomor atau pengurangan volume PO yang sudah dipakai tagihan. Perubahan versi PO atau tagihan pada tab lain menyebabkan penyimpanan ditolak tanpa menghapus isian lokal. Excel PO lama 13 kolom tetap diterima; unduhan baru memiliki 15 kolom.

Tes integrasi: `.venv/Scripts/python.exe -m unittest discover -s tests -p test_po_balances.py` dan `.venv/Scripts/python.exe tests/browser_po_balances.py` (Microsoft Edge).

## Harga tagihan otomatis dari Monitoring PO

Pilih **Nomor SPB/PO** pada Input Data Tagihan, lalu isi **Quantity**. Harga per ton dibaca dari **Harga Satuan** PO yang cocok. **Harga Jual tagihan = Quantity tagihan × Harga Satuan PO**, sehingga tagihan 70 ton pada PO dengan harga Rp750.000/ton memiliki Harga Jual Rp52.500.000. Harga Jual penuh PO tetap memakai Volume PO, bukan Quantity tagihan.

Harga/ton dan Harga Jual pada tagihan hanya dapat dibaca. DPP, PPN 12%, PPH 1,5%, Nilai Piutang SAP, dan kedua Tagihan WAPU otomatis mengikuti Harga Jual tagihan. Nilai harga/hasil hitung yang ditempel atau diunggah melalui Excel tidak mengganti harga sumber PO yang cocok. Tampilan, simpan, dan unduhan memakai perhitungan sumber yang sama; saat Harga Satuan PO berubah, muat ulang tagihan untuk memperoleh hasil terbaru.

Jika beberapa baris memiliki nomor PO sama, semua Harga Satuannya harus lengkap dan sama agar harga tagihan dapat ditentukan. Harga yang kosong atau berbeda ditandai, tanpa memilih harga secara acak; perbaiki sumber di Monitoring PO terlebih dahulu. Data harga manual dari catatan lama yang belum memiliki pasangan PO tetap tersimpan untuk mencegah kehilangan data, tetapi antarmuka mengosongkan tampilan hitungan sampai PO sumber dipilih.

Pengujian harga PO: `.venv/Scripts/python.exe -m unittest discover -s tests -p test_po_pricing.py` dan `.venv/Scripts/python.exe tests/browser_po_pricing.py` (Microsoft Edge).

## Format dokumen tagihan

Periode mengikuti Bulan Release secara otomatis pada Surat Pengantar dan kedua E-Invoice. Singkatan seperti `Okt-26` ditampilkan sebagai `Oktober 2026` pada formulir, pratinjau, dan PDF; data sumber tetap disimpan seperti semula. Format bulan yang tidak dikenali dipertahankan sesuai isian.

Pada daftar kontak penerima, pilih satu atau beberapa karyawan untuk mengisi **Nama - Nomor telepon**. Kontak konfirmasi di lembar kedua otomatis memakai dua baris: **Unit/Jabatan – Perusahaan**, lalu **u.p. Nama (HP: nomor telepon)**. Format yang sama digunakan saat kontak mengikuti penandatangan. Data kontak mengikuti Data Karyawan terbaru; contoh dari gambar tidak ditambahkan sebagai data bawaan.

Setiap submenu dokumen memiliki draf sendiri yang disimpan di SQLite, termasuk dalam backup aplikasi. Pilih tagihan yang sudah disimpan pada Input Data Tagihan; invoice, SPB/PO, SOLDTO, dan nilai tagihan dibaca dari sumber terbaru. Nomor dan periode mengikuti sumber untuk Surat Pengantar serta kedua E-Invoice; pada dokumen lainnya nomor dan periode dapat diisi manual. Lengkapi tanggal dokumen, penerima, alamat, nama/jabatan penandatangan, serta isian tambahan sesuai jenis dokumen. Klik **Simpan draf** untuk menyimpan isian. Perubahan pada tab lain dilindungi pemeriksaan versi.

**Surat Pengantar** menyediakan pratinjau dan **Download PDF** dua halaman A4 mengikuti lampiran pengguna: rincian dokumen tagihan dan ketentuan administrasi pada halaman pertama, batas waktu konfirmasi serta penandatangan pada halaman kedua. PDF memakai Nilai Piutang SAP dari tagihan yang dipilih, termasuk PPN, dan selalu menghitung ulang dari sumber PO terbaru. PDF dibuat dari isian saat ini; mengunduh tidak otomatis menyimpan draf. Nomor surat, tanggal, penerima, nama/jabatan penandatangan, dan sumber tagihan yang lengkap diperlukan untuk membuat PDF. Teks yang terlalu panjang untuk dua halaman ditolak dengan pesan perbaikan. Tanda tangan/stempel dapat ditambahkan setelah unduh melalui **Bubuhkan Spesimen**.

**E-Invoice 1**, **E-Invoice 2**, **BAP**, **BASTB**, dan **Lampiran BASTB** memiliki format, pratinjau, penyimpanan draf, dan **Download PDF** masing-masing. Pilih satu data tagihan tersimpan untuk mengisi invoice, SPB/PO, SOLDTO, quantity, harga per ton, DPP, PPN, PPh, Nilai Piutang SAP, dan Tagihan WAPU secara otomatis. Jenis material dan spesifikasi mengikuti Monitoring PO bila sumbernya konsisten. Nominal pada PDF selalu dibaca dari sumber terbaru; isian formulir tidak dapat mengganti quantity atau harga.

E-Invoice 1 mengikuti contoh invoice dengan bingkai hitam: judul INVOICE, identitas perusahaan dan penerima, tabel NO/URAIAN/JUMLAH, Harga Jual, DPP, PPN 12%, total Nilai Piutang SAP, terbilang otomatis, jatuh tempo pembayaran, rekening, kotak PERHATIAN, serta bagian penandatangan. Nama proyek, alamat perusahaan, tempat surat, dan rekening dapat dilengkapi manual; nomor rekening tidak diisi otomatis dari contoh gambar. E-Invoice 2 menyajikan rekap nilai dan referensi dokumen. BAP menyediakan judul dan uraian yang dapat diedit, rincian tagihan, serta bagian penandatangan. BASTB menyediakan tanggal/lokasi serah terima, rincian barang dari PO, dan bagian tanda tangan kedua pihak. Lampiran BASTB menyajikan rekap invoice, SPB/PO, faktur pajak, quantity, dan nominal.

Surat Pengantar, E-Invoice 1, dan E-Invoice 2 mengambil nomor dan periode langsung dari **Input Data Tagihan**. Nomor Surat Pengantar mengikuti **Nomer Surat/NPO**, nomor kedua invoice mengikuti **No Kwitansi / Invoice**, periode mengikuti **Bulan Release**, serta SPB/PO, faktur pajak, SOLDTO, quantity, dan nominal mengikuti baris yang dipilih. Nomor dan periode pada tiga formulir tersebut hanya dapat dibaca. Nilai lama pada draf tidak mengganti sumber; edit dan simpan baris Input Data Tagihan lalu muat ulang dokumen untuk memperbarui pratinjau. Nomor Surat/NPO yang kosong perlu dilengkapi sebelum membuat Surat Pengantar.

PDF menggunakan kertas A4 dengan logo SIG. Invoice 1 tetap satu halaman dan isian yang terlalu panjang diberi pesan perbaikan; Surat Pengantar tetap dua halaman. Dokumen lain dapat melanjutkan teks dan tabel ke halaman berikutnya. Nomor dokumen BAP, BASTB, dan Lampiran BASTB diisi manual. Berkas dibuat dari isian saat ini tanpa menyimpan draf otomatis; klik **Simpan draf** untuk mempertahankan perubahan. Tanda tangan dan stempel dapat dibubuhkan setelah PDF diunduh melalui **Bubuhkan Spesimen**.

Pengujian: `.venv/Scripts/python.exe -m unittest discover -s tests -p test_billing_documents.py` dan `.venv/Scripts/python.exe tests/browser_billing_documents.py` (Microsoft Edge).


## Monitoring Direct Selling dan pemeriksaan kode

**Dashboard Customer / MUTASI GROUP CUSTOMER** menyediakan grafik Release dan Payment per bulan, garis pembanding tahun sebelumnya yang bisa dinonaktifkan, serta grafik arus bersih Release − Payment. Pilih bulan pada grafik untuk melihat angka lengkap; keyboard dan layar sentuh juga didukung. Ringkasan mencakup total pada filter aktif, perubahan terhadap tahun sebelumnya pada bulan yang sebanding, cakupan data, dan bulan Payment tertinggi. Bulan kosong tidak dianggap nol. Grafik mengikuti filter Group, Customer, bulan, dan tahun.

Notifikasi masalah tanggal/nominal pada **Dashboard Customer**, **Dashboard Laporan DS**, dan **Penerimaan Transaksi DS** dapat diklik melalui **Periksa data**. Tujuannya adalah daftar sumber yang sudah disaring sesuai aturan laporan, dengan kolom bermasalah ditandai. Klik **Edit** untuk langsung menuju kolom tersebut; semua kolom tidak valid pada baris ditandai agar dapat diperbaiki sebelum disimpan. Baris yang sudah valid otomatis keluar dari daftar. Filter tetap berlaku saat pencarian, pergantian halaman, dan ekspor. Notifikasi kolom/data belum tersedia membuka sumber atau bagian upload terkait. Tautan hanya ditampilkan jika akun memiliki izin ke sumber tersebut.

Pada **Dashboard**, **Dashboard KPI DS**, dan **Monitoring → Direct Selling**, setiap **Catatan kualitas data** juga menyediakan **Periksa data** untuk status clearing yang belum dikenali/tidak konsisten, tanggal clearing atau jatuh tempo tidak valid, nominal tidak valid, serta mata uang kosong. Daftar yang dibuka mengikuti klasifikasi dan kolom nominal yang digunakan dashboard. Klik catatan mata uang lain atau **Pilih mata uang** untuk langsung menuju pilihan mata uang di filter dashboard.

**Outstanding >136 hari** dilengkapi ringkasan saldo, rasio terhadap total piutang neto, perubahan MoM/YoY, tren 13 bulan, peringkat Group dengan pembagian 136–365 dan >365 hari, serta grafik saldo per kelompok umur. Pilih batang Group untuk melihat rinciannya dan menuju baris pada tabel; pilihan **Semua group** menampilkan seluruh kelompok. Grafik mengikuti pilihan bulan, memakai snapshot terakhir setiap bulan, mempertahankan nilai negatif, dan tidak menganggap bulan tanpa snapshot sebagai nol. Rasio tidak tersedia bila total saldo neto nol atau negatif. Grafik juga disertakan pada cetak browser serta halaman tambahan PDF A4.

Tabel **Mutasi AR DIRECT SELLING** menampilkan subtotal grup dan total keseluruhan dengan penekanan warna, kolom saldo akhir yang lebih tegas, serta header dan nama pelanggan yang tetap terlihat saat tabel digeser. Persentase kontribusi saldo akhir memakai badge, dua angka desimal, dan bar proporsi pada subtotal grup; nilai negatif ditandai warna berbeda. Persentase pada Excel tetap berupa angka dan ditampilkan dengan dua desimal. Pengujian tampilan: `.venv/Scripts/python.exe tests/browser_ar_direct_selling.py`.

Menu **Monitoring ? Direct Selling** menampilkan ringkasan dan rincian dokumen dari FBL5N Open Item serta All Item. Gunakan pencarian customer/nomor dokumen, pilihan sumber, mata uang, dan 25/50/100/200 baris per halaman. Pencarian serta pilihan sumber hanya membatasi rincian; ringkasan tetap mengikuti periode dan mata uang. Open Item dan All Item tidak dijumlahkan bersama. Tanggal acuan menentukan umur piutang; periode penagihan menentukan realisasi clearing, sedangkan rincian menampilkan baris sumber dalam mata uang terpilih.

Tes tambahan: `.venv/Scripts/python.exe tests/browser_direct_selling.py` untuk interaksi monitoring dan akses hanya melihat. Ringkasan peninjauan serta keterbatasan fitur ada pada [CODE_REVIEW.md](CODE_REVIEW.md).
