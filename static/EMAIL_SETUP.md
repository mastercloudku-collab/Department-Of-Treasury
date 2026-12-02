# Pengaturan E-Email SIG

Buka **Auto Reminder → E-Email → Akun email pengirim** sebagai pemilik akun atau Super Admin. Anda dapat menyimpan beberapa akun dari ketiga penyedia dan memilih pengirim untuk setiap jadwal. Masukkan kredensial hanya pada formulir aplikasi.

## 1. Hosting / SMTP perusahaan

Pilih **SMTP hosting**. Isi hostname, port, alamat pengirim, username dan sandi dari penyedia hosting. Pilih STARTTLS (umumnya port 587) atau SSL/TLS (umumnya 465). Relay internal tanpa login dapat memakai username kosong jika penyedia mengizinkan; koneksi tetap harus mendukung TLS.

Simpan akun, lalu gunakan **Tes koneksi**. Tombol ini hanya memeriksa koneksi dan login, tidak mengirim pesan. Aktifkan akun ketika sudah siap memproses jadwal.

## 2. Gmail / Google Workspace

Pilih **Gmail / Google Workspace** dengan server `smtp.gmail.com`, STARTTLS 587 atau SSL/TLS 465. Username biasanya sama dengan alamat pengirim.

**App Password:** aktifkan Verifikasi 2 Langkah dan buat App Password jika kebijakan akun mengizinkannya. Masukkan App Password pada kolom kredensial; jangan gunakan sandi login Google biasa. Organisasi dapat membatasi fitur ini. [Panduan resmi Google](https://support.google.com/mail/answer/185833?hl=en).

**OAuth:** pilih metode OAuth, daftarkan aplikasi Web OAuth milik Anda di Google Cloud, lalu isi Client ID dan Client Secret. Tambahkan alamat callback yang tampil di formulir sebagai Authorized redirect URI persis, termasuk protokol, port, dan subdirektori. Atur consent screen dan pengguna yang diizinkan. Scope SMTP yang digunakan adalah `https://mail.google.com/`, dengan akses offline untuk pengiriman terjadwal. Scope ini luas; ikuti kebijakan verifikasi dan akses organisasi Google. [Dokumentasi SMTP OAuth Google](https://developers.google.com/workspace/gmail/imap/xoauth2-protocol), [OAuth aplikasi Web](https://developers.google.com/identity/protocols/oauth2/web-server).

Simpan akun, klik **Hubungkan akun**, lalu masuk dengan akun Google yang sesuai dengan alamat pengirim/username. Setujui izin yang diperlukan. Aplikasi menyimpan refresh token terenkripsi dan meminta access token baru saat diperlukan.

## 3. Outlook.com / Microsoft 365

Pilih **Outlook / Microsoft 365** dan metode OAuth. Untuk Microsoft 365 gunakan `smtp.office365.com`; untuk akun Outlook.com/Hotmail pribadi gunakan `smtp-mail.outlook.com`. Gunakan STARTTLS port 587. Username harus merupakan mailbox yang memiliki izin mengirim dari alamat pengirim.

Daftarkan aplikasi Web pada Microsoft Entra. Pilih jenis akun yang sesuai: organisasi saja, atau organisasi dan akun Microsoft pribadi. Tambahkan alamat callback dari formulir aplikasi sebagai redirect URI Web, lalu buat Client Secret dan isi Client ID/Client Secret di SIG. Gunakan `common` untuk memilih akun Microsoft, `consumers` untuk akun pribadi, atau Tenant ID organisasi jika dibatasi pada organisasi tersebut.

Tambahkan izin delegated SMTP `https://outlook.office.com/SMTP.Send` serta akses `offline_access`. Admin tenant mungkin perlu memberikan consent dan mengaktifkan SMTP AUTH pada mailbox yang digunakan. Aplikasi ini menggunakan alur authorization code, PKCE, dan refresh token; bukan izin application-only SMTP.SendAsApp. [Dokumentasi resmi Microsoft OAuth SMTP](https://learn.microsoft.com/en-us/exchange/client-developer/legacy-protocols/how-to-authenticate-an-imap-pop-smtp-application-by-using-oauth/), [pengaturan SMTP AUTH](https://learn.microsoft.com/en-us/exchange/clients-and-mobile-in-exchange-online/authenticated-client-smtp-submission), [Outlook.com](https://support.microsoft.com/en-us/outlook/pop-imap-and-smtp-settings-for-outlook-com).

Simpan, klik **Hubungkan akun**, masuk sebagai pemilik mailbox yang sesuai dan izinkan akses. Jika server/username, Client ID, tenant atau alamat pengirim diubah, akun mungkin perlu diotorisasi ulang. SIG tidak mengasumsikan dukungan sandi biasa untuk Outlook.

## Jadwal dan lampiran

- Semua waktu menggunakan WIB (UTC+7).
- Isi akun pengirim, 1–20 penerima, subjek, text, waktu, dan pola sekali/harian/mingguan/bulanan. Semua penerima tercantum pada kolom To.
- Jadwal berulang wajib memiliki tanggal akhir. Tanggal bulanan mempertahankan tanggal awal: 31 Jan → 28/29 Feb → 31 Mar.
- Maksimal 5 lampiran, 5 MiB per file, total 10 MiB. Penyedia email dapat menerapkan batas ukuran lain setelah encoding MIME. Lampiran disimpan sebagai BLOB sekali per jadwal, tidak digandakan setiap pengulangan.
- **Kirim sekarang** memproses slot berikutnya lebih awal. Pengiriman terjadwal normal tidak dimulai sebelum waktu yang disimpan.
- Ketika server aktif setelah jadwal terlewat, satu slot tertunda diproses, lalu pengulangan berikutnya melompat ke waktu mendatang agar tidak mengirim banyak email lama sekaligus.
- Mengaktifkan akun mengizinkan pemrosesan jadwal yang sudah jatuh tempo. Pastikan penerima dan pesan sudah benar sebelum mengaktifkan akun.

## Status dan notifikasi

Halaman menampilkan status dan 50 hasil terbaru, diperbarui setiap 15 detik selama tab aktif. Notifikasi ini tampil di aplikasi; tidak memakai push notification ketika browser ditutup.

**Terkirim ke SMTP** berarti server SMTP menerima email untuk penerima yang tercantum, belum membuktikan email masuk inbox/dibaca. **Sebagian penerima ditolak** menyebutkan alamat yang ditolak. Aplikasi belum memantau bounce, delivery receipt, atau read receipt.

Email **gagal** dapat dimasukkan ke antrean coba ulang secara manual. Pengiriman **belum pasti**, misalnya koneksi terputus saat DATA atau server berhenti sebelum hasil tersimpan, tidak dikirim ulang otomatis. Periksa kotak Terkirim atau log penyedia sebelum membuat pengiriman baru. Kegagalan QUIT sesudah SMTP menerima pesan tidak menandai pesan sebagai gagal.

Klaim antrean bersifat atomik di SQLite dan setiap slot jadwal memiliki identitas unik untuk mencegah dua worker mengirim slot yang sama. SMTP dan database tidak memiliki transaksi bersama; pengiriman exactly-once tidak dapat dijamin ketika koneksi/proses terputus. Slot tidak pasti yang tersisa setelah 15 menit ditandai untuk pemeriksaan.

## Menjalankan penjadwal

Server Web menjalankan worker ringan setelah menerima permintaan pertama, kecuali `BUKU_EMAIL_WORKER=0`. Komputer/server dan koneksi email harus aktif. Waktu proses bergantung pada pemeriksaan antrean (sekitar 15 detik) dan respons penyedia. Jadwal tidak memerlukan halaman browser tetap terbuka.

Untuk proses worker khusus:

```powershell
.\.venv\Scripts\python.exe manage.py email-worker
```

Untuk hosting seperti cPanel yang dapat menidurkan proses Web, gunakan cron per menit dengan interpreter Python hosting, path absolut, database, dan `BUKU_SECRET_KEY` yang sama dengan aplikasi Web:

```sh
/path/venv/bin/python /path/app/manage.py email-dispatch --limit 10
```

Set `BUKU_EMAIL_WORKER=0` pada proses Web jika hanya memakai cron/worker khusus. Jangan jalankan perintah ini pada database uji yang berisi alamat nyata kecuali Anda memang mengizinkan pengiriman. Perintah admin/backup tidak memulai worker email otomatis.

## Penyimpanan dan kredensial

Sandi, Client Secret, dan refresh token dienkripsi dengan kunci yang diturunkan dari SECRET_KEY aplikasi. Jangan mengganti SECRET_KEY tanpa rencana menyambungkan ulang semua akun. Cadangan database mengandung kredensial terenkripsi dan lampiran; simpan dengan aman beserta kunci aplikasi pada tempat terpisah yang aman.

Hentikan jadwal sebelum menghapusnya. Penghapusan menghapus jadwal, lampiran, dan riwayat terkait; email yang sudah dikirim tidak ditarik kembali. Gunakan Log & Cache → Rapikan database untuk mengembalikan ruang kosong bekas penghapusan ke disk. Kebijakan kuota email, verifikasi pengirim, alias/Send As, serta pembatasan autentikasi tetap mengikuti penyedia akun.
