# Peninjauan kode — 4 November 2026

## Perubahan

- Monitoring → Direct Selling kini menggunakan API FBL5N yang sudah ada. Tersedia rincian dokumen, pencarian customer/nomor dokumen, filter sumber dan mata uang, serta pagination 25–200 baris. Kedua sumber tetap terpisah dalam perhitungan.
- Akses HANYA MELIHAT dan TERTENTU (Centang Menu) kini diterapkan pada server, termasuk API dan unduhan. Sumber daya ditentukan dari route serta parameter yang benar-benar dipakai handler. Mengganti parameter `page` atau menyisipkan `kind` pada query POST tidak dapat melewati pembatasan.
- Navigasi dan hasil pencarian global mengikuti menu yang diizinkan. Perubahan izin dan penonaktifan akun berlaku pada permintaan berikutnya tanpa menunggu login ulang. Pemilik dan SUPER ADMIN tetap memiliki akses penuh. API referensi yang diperlukan suatu editor mengikuti izin editor tersebut.
- Mutasi AR Direct Selling tidak lagi gagal saat sumber aging kosong; penjumlahan kosong tetap bertipe Decimal.
- Dashboard mengikuti periode pada URL. Penyimpanan target menggunakan periode/mata uang data yang sedang ditampilkan, dan tombol simpan dinonaktifkan ketika data sedang dimuat atau akun hanya melihat.
- Tempel baris Excel tagihan mendukung format saat ini beserta format lama yang menyertakan nomor urut. Penambahan GROUP, NAME 2, dan PROJECT tidak lagi menggeser kolom data lama.
- Tes lama disesuaikan dengan perubahan fitur yang sudah ada: 21 kolom tagihan, kolom aging hasil hitung, alamat pajak invoice, penandatangan eksternal, total setahun, dan prognose dari Action & Prognose. Endpoint prognose manual yang sudah dihapus tidak diaktifkan kembali.
- Tes Passenger memakai mode pengujian agar tidak meninggalkan worker email yang terus membaca database sementara setelah tes selesai.
- Template awal FBL5N Open Item pada folder `excel-templates` diperbarui agar menyertakan Tanggal Penarikan SAP dan kolom aging yang sesuai pembuat template saat ini.

## Verifikasi

Semua pengujian memakai database sementara. Data usaha pada `instance/buku.sqlite3` tidak dipakai sebagai fixture dan tidak dimigrasikan melalui aplikasi selama peninjauan.

- Render seluruh 49 halaman menggunakan database kosong.
- Pemeriksaan sintaks Python dan JavaScript aplikasi.
- Tes server mencakup pembukuan, impor/ekspor Excel, dokumen/PDF, PO, aging, reminder, autentikasi, deployment, dan otorisasi.
- Tes browser Microsoft Edge mencakup Monitoring Direct Selling, input tagihan, prognose dari Action & Prognose, serta harga PO.
- Pemeriksaan dependensi menggunakan `python -m pip check`.

Hasil: 333 kasus tes server unik lulus (332 pada suite regresi lengkap, ditambah satu kasus batas akses ekspor kas; 12 tes otorisasi/Passenger dijalankan ulang setelah perubahan terakhir). Kelima skrip browser di bawah lulus. Sintaks 100 file Python dan 22 skrip JavaScript aplikasi diperiksa. Kedua arsip deployment diperbarui serta diverifikasi integritas ZIP, checksum, keberadaan modul otorisasi, dan pengecualian database usaha.

Perintah utama:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py'
.\.venv\Scripts\python.exe tests/browser_smoke.py
.\.venv\Scripts\python.exe tests/browser_direct_selling.py
.\.venv\Scripts\python.exe tests/browser_invoices.py
.\.venv\Scripts\python.exe tests/browser_ds_receipts.py
.\.venv\Scripts\python.exe tests/browser_po_pricing.py
```

## Pembaruan lanjutan

Grafik Dashboard Customer menampilkan Release/Payment, pembanding tahun sebelumnya, arus bersih, detail angka interaktif, dan ringkasan berdasarkan filter aktif. Perbandingan persentase memakai bulan yang tersedia pada kedua tahun; nol dan bulan tanpa data tetap dibedakan. Notifikasi masalah data kini membuka daftar sumber tersaring, menandai kolom bermasalah, dan mengarahkan Edit ke kolom tersebut. Aturan klasifikasi mengikuti masing-masing laporan, termasuk jenis dokumen dan tahun pada Penerimaan Transaksi DS. Pemeriksaan izin sumber tetap berlaku. Validasi mencakup tes grafik/diagnostik, regresi dashboard, filter dan laporan, serta `tests/browser_customer_chart.py` dan `tests/browser_data_notices.py`.

Pembaruan tampilan Mutasi AR Direct Selling: tabel dirapikan dengan header/nama pelanggan yang tetap terlihat saat digeser, subtotal berwarna lembut, total berwarna hijau tua, dan penekanan saldo akhir. Persentase kontribusi ditampilkan dua desimal dalam badge dan bar proporsi; nilai negatif tetap bertanda minus dan memakai warna berbeda. Perhitungan saldo dan rumus kontribusi tetap sama. Tiga tes dashboard dan tes browser AR lulus, termasuk nilai nol, negatif, tidak tersedia, lebih dari 100%, serta format angka persentase Excel.

Pembaruan berikutnya pada 4 November 2026: FBL5N ALL ITEM menyediakan hapus berdasarkan Tanggal Penarikan SAP melalui daftar tanggal, pratinjau jumlah seluruh dataset, dan konfirmasi. Jumlah dicek ulang dalam transaksi sebelum penghapusan; akses hanya melihat dan akun tanpa izin ALL ITEM ditolak. Pengujian fitur beserta regresi filter/otorisasi: 24 tes server dan `tests/browser_sap_date_delete.py` lulus. Penghapusan Clearing Document OPEN ITEM diuji tetap berfungsi.

## Pekerjaan yang bergantung pada lingkungan tambahan

- OCR, konversi Office, PDF/A, redaksi permanen, terjemahan, dan peringkas AI masih ditandai belum tersedia di Edit PDF. Implementasinya membutuhkan mesin pemrosesan tambahan; tombol tidak diaktifkan tanpa implementasi tersebut.
- Pengiriman WhatsApp/email nyata membutuhkan konfigurasi API/SMTP/OAuth dan server yang aktif. Pengujian lokal tidak membuktikan pesan diterima oleh penerima.
- Penerbitan domain/hosting dan ketepatan hasil terhadap data SAP operasional belum diverifikasi. Paket lokal tidak otomatis menerbitkan situs.

## Pemeriksaan lokal — 5 November 2026

- Python 3.12.10 pada `.venv` dapat dijalankan. Seluruh dependensi aplikasi dan pengujian sesuai `requirements-dev.txt` tersedia; `python -m pip check` tidak menemukan konflik. VS Code sudah menunjuk interpreter `.venv`.
- Editor dokumen menyediakan tombol **Isian tambahan** untuk membuka dan menyembunyikan kolom manual yang sebelumnya tidak dapat diakses pada Surat Pengantar dan kedua E-Invoice. Menyembunyikan isian tidak menghapus nilainya; penguncian kolom dari sumber database tetap berlaku.
- Catatan E-Invoice 2 kini ikut ditampilkan pada pratinjau dan cetak browser, sesuai catatan yang tersedia dalam unduhan PDF. Catatan kosong tidak menambah teks pada dokumen.
- Tes browser diperbarui mengikuti enam filter ALL ITEM, navigasi utama yang terpisah dari breadcrumb, pilihan beberapa penandatangan, alamat pajak invoice, serta jatuh tempo yang dihitung dari jumlah hari. Tes email menunggu pengambilan status awal sebelum mensimulasikan perubahan pengiriman agar pemeriksaan notifikasi tidak bergantung pada urutan respons jaringan.
- Sintaks 108 file Python, 36 template Jinja, dan 23 skrip JavaScript aplikasi diperiksa. Seluruh **348 tes server lulus**. Pengujian menggunakan database sementara; database usaha tidak digunakan sebagai fixture.
- Seluruh **28 skrip tes browser lulus**, termasuk uji ulang setelah perbaikan. Rangkuman hasil terakhir tersimpan di `.test-artifacts/verification-results.json`; log kegagalan percobaan awal tetap tersedia sebagai riwayat pemeriksaan.
- Integritas database lokal diperiksa dengan `PRAGMA quick_check` dan hasilnya `ok`. Server lokal berjalan menggunakan interpreter `.venv` dan Waitress pada `http://127.0.0.1:5000`; halaman login, aset, dan `/healthz` merespons HTTP 200. Mozilla Firefox terpasang dan berhasil merender halaman login; gambar verifikasi tersimpan di `.test-artifacts/firefox-login.png`.

## Catatan kualitas data yang dapat diklik — 5 November 2026

- Catatan pada Dashboard/KPI DS/Monitoring Direct Selling membuka daftar baris sumber sesuai jenis masalah. Status, tanggal clearing/jatuh tempo, nominal, dan mata uang ditandai; Edit mengarahkan fokus ke kolom terkait. Catatan mata uang lain memfokuskan pilihan mata uang pada filter dashboard.
- Klasifikasi baris dan pemilihan nominal lokal/dokumen memakai parser dashboard yang sama agar jumlah notifikasi sesuai dengan daftar. Filter dipertahankan pada edit, pencarian, pagination, dan ekspor. Tautan mengikuti izin menu sumber dan tetap tersedia setelah menyimpan target.
- Verifikasi: 20 tes server untuk notifikasi, diagnostik data, dashboard, dan otorisasi lulus. Tiga skrip browser (`browser_dashboard_notices.py`, `browser_data_notices.py`, `browser_direct_selling.py`) lulus, meliputi klik, fokus kolom, perbaikan data, mata uang, tampilan ponsel, dan regresi. Semua pengujian menggunakan database sementara.
- Pratinjau notifikasi tersimpan di `.test-artifacts/dashboard-clickable-notices.png`; log server pada `.test-artifacts/dashboard-notice-tests.log`.

## Grafik Outstanding >136 hari — 5 November 2026

- Ditambahkan ringkasan outstanding, rasio terhadap total piutang neto, perubahan MoM/YoY, tren 13 bulan, peringkat Group bertumpuk (136–365 dan >365 hari), serta saldo per kelompok umur. Batang dan titik dapat dipilih dengan mouse/keyboard; detail Group mengarah ke baris tabel.
- Data grafik berasal dari agregasi laporan yang sama. Snapshot terakhir per bulan dipakai untuk tren, bulan tanpa snapshot tetap kosong, koreksi kredit/angka nol dipertahankan, dan perubahan bulan memperbarui seluruh grafik. Rasio terhadap saldo neto tidak dihitung jika penyebut nol/negatif.
- Cetak browser memuat grafik SVG. PDF A4 landscape menyertakan halaman grafik vektor dengan data yang sama, tanpa dependensi atau koneksi internet tambahan.
- Verifikasi: 12 tes server untuk grafik, aging, dan dashboard lulus; `browser_outstanding_charts.py` meliputi interaksi, nilai negatif/nol/tidak tersedia, filter periode, tampilan 320–1440 piksel, serta cetak browser dan unduhan PDF. Artefak: `.test-artifacts/outstanding-charts.png`.

## Penyegaran tampilan tabel aging — 5 November 2026

- Aging All Group dan Aging Customer & Project menampilkan kartu ringkasan saldo, informasi sumber berbentuk badge, header umur piutang dengan warna berbeda, subtotal yang lebih jelas, serta Grand Total yang tetap terlihat pada tabel. Nilai negatif dan nol dibedakan secara visual.
- Header dan dua kolom identitas tetap terlihat saat menggulir tabel pada desktop. Pada layar kecil, kolom pertama tetap terlihat dan kolom lainnya dapat digeser. Cetak A4 mengembalikan tabel ke alur halaman agar seluruh baris tercetak.
- Verifikasi: 11 tes regresi aging lulus. Pemeriksaan browser kedua laporan mencakup posisi header/kolom saat digeser, lebar 320/390/768/1440 piksel, nilai negatif/nol, serta kelengkapan baris pada cetak A4. Pratinjau tersimpan di `.test-artifacts/aging_all_group-refined-page.png` dan `.test-artifacts/aging_all_group-refined-table.png`.
