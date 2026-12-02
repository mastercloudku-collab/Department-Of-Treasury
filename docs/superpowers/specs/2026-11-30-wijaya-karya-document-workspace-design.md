# Rancangan Ruang Dokumen PT Wijaya Karya

## Tujuan

Menambahkan submenu **Dokumen & Presentasi (PT WIJAYA KARYA)** di bawah Membuat Dokumen agar migrasi dokumen satu PT lebih terfokus dan datanya tidak bercampur dengan Dokumen Tagihan yang sekarang.

## Rancangan yang dipilih

Submenu baru memiliki halaman Input Data Tagihan dan satu halaman untuk tiap jenis: Surat Pengantar, E-Invoice Wijaya Karya, BAP, BAOP, BASTB, dan Lampiran BASTB. Halaman memakai ulang komponen formulir, pratinjau, dan pembuat PDF yang ada, tetapi baris tagihan serta draft tiap dokumen tersimpan dalam ruang kerja PT Wijaya Karya tersendiri. Ruang lama tetap memakai data lamanya.

Referensi Perusahaan dan Karyawan tetap dibagikan supaya pengisian identitas serta penandatangan dapat menggunakan direktori yang sudah ada. Data PO Direct Selling juga tetap menjadi sumber harga seperti perilaku Input Data Tagihan sekarang.

## Pendekatan yang dipertimbangkan

1. **Ruang kerja dan penyimpanan terpisah (dipilih):** salinan menu dan jenis dokumen memakai data tagihan serta draft terpisah; layout dan mesin dokumen dipakai ulang. Mendukung migrasi PT tanpa mencampur dokumen lama.
2. **Menu baru dengan data bersama:** lebih sedikit perubahan, tetapi isi baru tercampur dengan Dokumen Tagihan saat ini sehingga tidak memenuhi tujuan pemisahan.

## Cakupan

- Tambahkan halaman hub dan tautan submenu dengan kunci izin baru yang dapat diberikan terpisah dari izin Dokumen Tagihan.
- Tambahkan satu halaman Input Data Tagihan terpisah beserta penyimpanan, impor, unduh, dan revisinya.
- Tambahkan draft terpisah untuk Surat Pengantar, E-Invoice Wijaya Karya (varian yang ada saat ini), BAP, BAOP, BASTB, dan Lampiran BASTB.
- Pastikan pemilihan data tagihan, penyimpanan draft, dan pembuatan PDF menggunakan ruang kerja yang sama.
- Pertahankan halaman lama dan datanya tanpa perubahan.

## Di luar cakupan

- Menyalin data tagihan atau draft historis dari ruang lama; ruang baru dimulai kosong untuk migrasi.
- Membuat varian E-Invoice baru atau mengganti desain/isi format dokumen yang ada.
- Memisahkan direktori perusahaan/karyawan atau lembar PO Direct Selling.

## Risiko yang perlu dijaga

- Semua operasi baca/tulis dokumen harus membawa ruang kerja agar ID tagihan dari ruang lama tidak dapat dipakai atau ditimpa oleh dokumen baru.
- Endpoint dan pemeriksaan izin harus tetap membatasi akses berdasarkan halaman baru yang diizinkan; akses menu lama tidak otomatis memberi akses ke ruang baru.
- Format PDF lama perlu tetap dipakai untuk memastikan perilaku nomor, nilai, dan penandatangan konsisten.
