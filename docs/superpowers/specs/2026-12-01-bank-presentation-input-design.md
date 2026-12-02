# Input Data Presentasi Bank — Rancangan

## Tujuan

Tambahkan menu **Input Data Presentasi Bank** pada hub Dokumen & Presentasi PT Wijaya Karya. Menu dapat dibuka untuk menampilkan submenu **BANK MANDIRI**, yang menuju lembar data tersimpan.

## Data dan perilaku

Gunakan kerangka data generik aplikasi agar tabel dapat ditambah, diedit, dihapus, dicari, diimpor, dan diunduh melalui Excel. Kolom disimpan berurutan: `Tanggal Presentasi`, `Nilai`, `Terbilang`, `Draft At`, `Bank / Alamat`, `Drawee`, `Document Credit Number/SKBDN`, `Date Of Issue`, `Currenct Code, Amount`, `No. Invoice`, `Tanggal Invoice`, `Nama Barang`, `Beneficary`, `Approve`, `Cabang`, `No. Rekeking`, `Dokumen`, `Kwintansi`, `BAP`, `BASTB`, `Extra Copy`. Kolom `No.` adalah nomor urut tampilan.

Submenu mengikuti akses yang sudah ada untuk halamannya. Halaman data hanya dijangkau melalui submenu di hub, tanpa menambah tautan langsung di grup DATA BASE. Paket lintas PT tetap menjadi rencana lanjutan.

## Batasan implementasi

- Tambahkan dataset `bank_mandiri_presentasi` ke pencatatan dan penyimpanan generik.
- Tampilkan dropdown **Input Data Presentasi Bank → BANK MANDIRI** di halaman Dokumen & Presentasi WIKA.
- Pertahankan perilaku generik tabel, kontrol akses, dan pengelolaan file Excel; tidak membuat sistem bank atau editor dokumen kedua.
