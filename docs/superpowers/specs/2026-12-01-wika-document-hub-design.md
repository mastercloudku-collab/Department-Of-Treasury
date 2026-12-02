# Rancangan tampilan Dokumen PT Wijaya Karya

## Tujuan

Membuat halaman hub PT Wijaya Karya lebih rapi dan mudah dipindai. Pengguna tetap langsung melihat Input Data Tagihan sebagai aksi utama, lalu dapat membuka enam jenis dokumen, PO Direct Selling, Routing Tanda tangan, dan empat menu data perusahaan.

## Arah desain

- **Poles ringan:** mempertahankan tampilan saat ini dan memperbaiki jarak, kontras, serta posisi panah. Paling kecil, tetapi katalog dokumen masih terasa seperti kartu-kartu terpisah.
- **Katalog dokumen tegas (dipilih):** menata enam dokumen sebagai satu kelompok katalog dengan hierarki ikon, judul, dan panah yang konsisten. Aksi Input Data Tagihan tetap menjadi hero hijau. Pilihan ini cocok dengan fungsi halaman dan hanya memerlukan perubahan pada template serta CSS halaman.
- **Alur bernomor:** mengubah dokumen menjadi langkah berurutan. Tidak dipilih karena enam dokumen bukan proses yang wajib dijalankan berurutan.

## Visual

- **Warna:** hero memakai gradasi hijau yang lebih cerah; kartu mendapat aksen teal `#147a5c`, biru `#356cc0`, amber `#a76b13`, indigo `#5b5db8`, zaitun `#687d32`, dan ungu `#8251a6`. Warna aksen dipadankan dengan latar lembut, garis kartu, dan ikon agar kategori mudah dikenali.
- **Tipografi:** gunakan keluarga sans-serif yang sudah dipakai aplikasi; perkuat hierarki melalui ukuran dan bobot, tanpa menambah font eksternal.
- **Tata letak:** rata kiri. Aksi utama membentang selebar area konten. Katalog memakai tiga kolom di layar lebar, dua di tablet, dan satu di ponsel.

```text
[ Ikon ] Input Data Tagihan                         [ Buka data tagihan ]
         Data tagihan khusus untuk dokumen PT Wijaya Karya.

Dokumen PT Wijaya Karya
[ ikon  Surat Pengantar        ↗ ] [ ikon  E-Invoice         ↗ ] [ ikon  BAP             ↗ ]
[ ikon  BAOP                   ↗ ] [ ikon  BASTB             ↗ ] [ ikon  Lampiran BASTB  ↗ ]
[ ikon  PO Direct Selling      ↗ ]
[ ikon  Routing Tanda tangan   ↗ ] [ ikon  Data Perusahaan   ↗ ] [ ikon  Data Karyawan  ↗ ]
[ ikon  Data Bank              ↗ ] [ ikon  Data Perpajakan   ↗ ]
```

Ikon dan judul menjadi penanda utama kartu; panah ditempatkan konsisten di sisi kanan atas. Hover dan fokus keyboard terlihat jelas, dan animasi mengikuti pengaturan reduced motion.

## Batasan

- Hanya halaman `dokumen_presentasi_wika` yang disentuh; halaman dokumen lain tidak ikut berubah.
- Tidak mengubah URL, aturan akses, nama dokumen, atau perilaku navigasi.
- PO Direct Selling memakai halaman dan aturan akses yang sudah ada; menu sampingnya tetap tersedia. Pengelompokan satu paket per PT adalah rencana lanjutan, bukan bagian dari perubahan ini.
- Tidak menambah dependensi, gambar, atau teks deskripsi baru.
- Implementasi dibatasi pada `templates/wika_document_hub.html` dan aturan khusus di `static/billing-documents.css`; perbarui versi URL CSS di `templates/index.html` agar browser mengambil stylesheet terbaru.
