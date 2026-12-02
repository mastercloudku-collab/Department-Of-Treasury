# Salin Text Dokumen Bank — Rancangan

## Tujuan

Tambahkan submenu **Salin Text Dokumen Bank** di bawah **Input Data Presentasi Bank** pada hub WIKA, dengan tabel tersimpan untuk pasangan Kode, Name, dan Text.

## Data dan perilaku

Gunakan dataset generik aplikasi dengan kolom tepat `Kode`, `Name`, `Text`. Contoh format satu baris: `B5` / `Incoming SWIFT Header 5` / `F01BMRIIDJAX1070000000000`. Pengguna dapat mengelola tabel melalui CRUD dan Excel yang sudah tersedia.

Pengisian otomatis dari PDF hasil scan adalah integrasi lanjutan. Fitur ini menyiapkan tempat data yang akan menerima hasil tersebut; OCR dan pembacaan PDF tidak termasuk sekarang.

## Batasan

- Halaman hanya tersedia lewat submenu baru di hub Dokumen & Presentasi WIKA dan tetap mengikuti `g.allowed_pages`.
- Jangan menambahkan record contoh ke data tersimpan; nilai B5 menjadi contoh format.
- Gunakan penyimpanan dan endpoint generik yang sudah ada.
