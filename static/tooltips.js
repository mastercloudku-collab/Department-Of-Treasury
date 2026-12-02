(() => {
  const pages = {
    dashboard: 'Ringkasan piutang dan kinerja keuangan. Gunakan menu laporan untuk melihat rincian.',
    transactions: 'Lihat, cari, tambah, dan kelola transaksi pemasukan atau pengeluaran.',
    journal: 'Lihat pencatatan debit dan kredit yang terbentuk dari transaksi.',
    reports: 'Lihat ringkasan keuangan sesuai periode yang dipilih.',
    dashboard_kpi_ds: 'Bandingkan pencapaian penerimaan Direct Selling dengan targetnya.',
    dashboard_customer: 'Lihat mutasi dan pembayaran pelanggan berdasarkan data FBL5N ALL ITEM.',
    mutasi_ar_direct_selling: 'Telusuri perubahan piutang Direct Selling dari saldo dan transaksi pelanggan.',
    dashboard_laporan_ds: 'Lihat perkembangan kinerja Direct Selling dari bulan ke bulan.',
    analisis_action_plan: 'Kenali risiko piutang dan tentukan prioritas tindak lanjut penagihan.',
    outstanding_136: 'Periksa piutang yang menunggak lebih dari 136 hari untuk ditindaklanjuti.',
    aging_all_group: 'Lihat umur piutang yang dikelompokkan menurut grup pelanggan.',
    aging_customer_project: 'Lihat umur piutang berdasarkan pelanggan dan proyek.',
    penerimaan_transaksi_ds: 'Telusuri realisasi penerimaan dan perkiraan penerimaan per pelanggan.',
    fbl5n_open_item: 'Kelola data piutang yang masih terbuka atau belum diselesaikan dari laporan SAP.',
    fbl5n_all_item: 'Kelola seluruh transaksi pelanggan dari SAP, termasuk yang sudah diselesaikan.',
    fb5ln_clearing: 'Kelola data clearing, yaitu penyelesaian atau pencocokan transaksi pelanggan.',
    database_payment_ds: 'Kelola rincian pembayaran Direct Selling sebagai sumber laporan.',
    database_manual_ds: 'Isi dan simpan laporan kinerja Direct Selling secara manual.',
    database_manual_penerimaan_ds: 'Isi penerimaan Direct Selling secara manual berdasarkan bulan dan tahun.',
    database_kpi_direct_selling: 'Kelola data yang digunakan dalam laporan pencapaian KPI Direct Selling.',
    database_kpi_penerimaan: 'Kelola data penerimaan dari SAP untuk perhitungan KPI.',
    database_kpi_penerimaan_bulanan: 'Pantau penerimaan dan perbandingan pencapaian antarbulan.',
    soldto_customer: 'Kelola kode pelanggan beserta grup, nama, dan proyeknya untuk pencocokan data.',
    action_prognose: 'Catat tindakan penagihan, perkiraan penerimaan, dan bukti pendukung.',
    database_perusahaan: 'Simpan identitas perusahaan yang akan digunakan kembali saat membuat dokumen.',
    database_karyawan: 'Kelola identitas dan kontak karyawan untuk kebutuhan administrasi.',
    database_bank: 'Kelola informasi bank dan nomor rekening untuk dokumen.',
    database_perpajakan: 'Kelola identitas perpajakan seperti NPWP dan NITKU.',
    otorisasi_akses: 'Kelola akun pengguna, status akun, dan menu yang boleh diakses.',
    log_cache: 'Lihat riwayat aktivitas dan kelola cache serta penyimpanan aplikasi.',
    meetings: 'Atur jadwal, agenda, notulen, dan berkas pendukung rapat.',
    direct_selling: 'Pantau laporan piutang dan kinerja Direct Selling.',
    po_direct_selling: 'Kelola pesanan, harga, dan sisa kuantitas PO Direct Selling.',
    keamanan_aplikasi: 'Periksa pengaturan keamanan dan jalankan pemeriksaan aplikasi.',
    notifikasi_keamanan: 'Lihat informasi ancaman dan langkah penanganan yang disarankan.',
    reminder_email: 'Siapkan pengingat email, penerima, lampiran, dan jadwal pengirimannya.',
    reminder_whatsapp: 'Siapkan pengingat WhatsApp dan jadwal pengirimannya.',
    signature: 'Tambahkan tanda tangan pada dokumen PDF.',
    stamp: 'Tambahkan stempel pada dokumen PDF.',
    logo: 'Kelola logo yang dapat dipakai kembali pada dokumen.',
    edit_pdf: 'Gabungkan, atur halaman, dan olah dokumen PDF.',
    membuat_dokumen: 'Pilih jenis dokumen yang ingin dibuat menggunakan data yang sudah tersimpan.',
    dokumen_tagihan: 'Pilih dan siapkan dokumen yang berkaitan dengan penagihan.',
    dokumen_presentasi_skbdn: 'Siapkan dokumen presentasi untuk kebutuhan SKBDN.',
    dokumen_presentasi_bank: 'Siapkan dokumen presentasi untuk kebutuhan bank.',
    input_data_tagihan: 'Isi rincian tagihan di tabel. Tekan Simpan agar perubahan tersimpan.',
    surat_pengantar: 'Buat surat pengantar berdasarkan data perusahaan dan dokumen tagihan.',
    e_invoice_1: 'Buat dokumen invoice menggunakan format E-Invoice 1.',
    e_invoice_3: 'Buat invoice tabel tanpa stempel, meterai, dan gambar tanda tangan.',
    e_invoice_2: 'Buat dokumen invoice menggunakan format E-Invoice 2.',
    bap: 'Siapkan dokumen BAP menggunakan data yang dipilih.',
    bastb: 'Siapkan dokumen Berita Acara Serah Terima Barang.',
    lampiran_bastb: 'Buat rincian lampiran untuk dokumen serah terima barang.',
    chatbot: 'Ajukan pertanyaan kepada SIG Assistant dan cari informasi yang tersedia di aplikasi.',
  };
  const groups = {
    'dashboard-nav': 'Buka kumpulan laporan kinerja, penerimaan, dan umur piutang Direct Selling.',
    'top-ten-nav': 'Lihat peringkat sepuluh pelanggan atau grup sesuai jenis laporan.',
    'external-apps-nav': 'Buka layanan pendukung seperti tanda tangan dan meterai elektronik di tab baru.',
    'database-nav': 'Unggah dan kelola data sumber yang digunakan oleh laporan dan dokumen.',
    'directory-nav': 'Kelola data perusahaan, karyawan, bank, dan perpajakan.',
    'security-nav': 'Lihat pemeriksaan keamanan dan pemberitahuan ancaman.',
    'monitoring-nav': 'Buka pemantauan Direct Selling dan pengelolaan PO.',
    'reminder-nav': 'Siapkan pengingat melalui email atau WhatsApp.',
    'document-nav': 'Pilih jenis dokumen administrasi atau penagihan yang ingin dibuat.',
    'specimen-nav': 'Kelola tanda tangan, stempel, logo, dan pengolahan PDF.',
    'kpi-nav': 'Kelola data KPI penerimaan dan lihat pemantauannya dari bulan ke bulan.',
  };
  const controls = {
    'global-app-search': 'Cari informasi di seluruh bagian aplikasi yang dapat Anda akses.',
    'header-location-button': 'Atur nama kota secara manual atau gunakan lokasi perangkat dengan izin Anda.',
    'header-connection-button': 'Lihat kecepatan respons dan kualitas koneksi ke aplikasi.',
    'header-detect-location': 'Minta izin lokasi perangkat untuk mendeteksi nama kota.',
    'header-connection-test': 'Jalankan pemeriksaan koneksi sekarang dan lihat hasilnya.',
    'directory-add-row': 'Tambahkan baris kosong untuk mengisi data baru.',
    'directory-save': 'Simpan perubahan tabel. Lakukan sebelum mengunduh atau mencetak.',
    'directory-download': 'Unduh data yang sudah disimpan ke Excel. Perubahan baru perlu disimpan terlebih dahulu.',
    'directory-print': 'Buka tampilan cetak untuk data yang sudah disimpan.',
    'directory-reload': 'Ambil kembali data tersimpan. Perubahan yang belum disimpan dapat hilang.',
    'invoice-save': 'Simpan perubahan tagihan agar perhitungan dan laporan menggunakan data terbaru.',
    'invoice-add-row': 'Tambahkan baris kosong untuk mencatat tagihan baru.',
    'invoice-reload': 'Muat kembali data tagihan tersimpan. Simpan perubahan Anda terlebih dahulu.',
    'invoice-download': 'Unduh rincian tagihan yang sudah disimpan dalam format Excel.',
    'invoice-import': 'Tambahkan data tagihan dari file Excel yang sudah dipilih.',
    'chatbot-toggle': 'Buka SIG Assistant untuk mengajukan pertanyaan tentang aplikasi.',
  };
  const actions = {
    'Cari': 'Tampilkan data yang sesuai dengan kata kunci yang Anda masukkan.',
    'Upload Excel': 'Masukkan data dari file Excel yang dipilih. Periksa formatnya menggunakan template.',
    'Unduh template': 'Unduh contoh Excel berisi susunan kolom dan petunjuk pengisian, lalu isi sebelum diunggah.',
    'Download Excel': 'Unduh data halaman ini dalam format Excel sesuai pilihan dan filter yang berlaku.',
    'Cetak PDF': 'Buka versi PDF untuk diperiksa, dicetak, atau disimpan.',
    'Tambah data': 'Buka formulir untuk memasukkan data baru.',
    'Tambah baris': 'Tambahkan baris kosong ke tabel untuk diisi.',
    'Tambah transaksi': 'Catat pemasukan atau pengeluaran baru.',
    'Simpan': 'Simpan isian atau perubahan yang sudah Anda buat.',
    'Simpan data': 'Simpan isian sebagai data baru di aplikasi.',
    'Simpan perubahan': 'Terapkan perubahan pada data yang sedang diedit.',
    'Muat ulang': 'Ambil kembali data yang sudah tersimpan. Simpan perubahan Anda terlebih dahulu.',
    'Edit': 'Buka data ini untuk diperiksa atau diubah.',
    'Hapus': 'Hapus data yang dipilih setelah konfirmasi. Periksa kembali sebelum melanjutkan.',
    'Reset': 'Kembalikan pilihan atau filter pada bagian ini ke keadaan awal.',
    'Batal': 'Batalkan tindakan ini dan tetap berada di aplikasi.',
    'Terapkan': 'Tampilkan laporan berdasarkan periode atau filter yang dipilih.',
    'Semua': 'Tampilkan data tanpa batasan periode pada bagian ini.',
    'Keluar': 'Akhiri sesi akun setelah konfirmasi. Anda dapat masuk kembali nanti.',
    'Ya, keluar': 'Konfirmasikan keluar dari akun. Simpan perubahan penting sebelum melanjutkan.',
    'Ekspor CSV': 'Unduh data sebagai file CSV yang dapat dibuka di Excel.',
    'Masuk ke SIG': 'Masuk ke ruang kerja menggunakan nama pengguna dan kata sandi yang terdaftar.',
    'Buat akun pemilik': 'Buat akun pemilik menggunakan nama pengguna dan kata sandi yang sudah Anda isi.',
  };
  const selector = '[data-tooltip],button,a[href],summary,input:not([type="hidden"]),select';
  function describe(element) {
    // Confirmation dialogs already explain their actions; avoid covering them.
    if (element.closest('dialog') && !element.dataset.tooltip) return '';
    if (element.matches('#app-sidebar .nav-submenu[popover] .sidebar-entry')) return '';
    if (element.id === 'sidebar-toggle') return element.getAttribute('aria-expanded') === 'true'
      ? 'Sembunyikan menu samping agar area kerja lebih luas. Tekan lagi untuk membukanya.'
      : 'Tampilkan menu samping untuk berpindah ke laporan, database, dan dokumen.';
    if (element.matches('.sidebar-icons #app-sidebar :is(.nav-item, .sidebar-device, .sidebar-logout)')) {
      if (element.matches('summary[aria-expanded="true"]')) return '';
      return element.textContent.trim().replace(/\s+/g, ' ');
    }
    if (controls[element.id]) return controls[element.id];
    if (element.dataset.tooltip) return element.dataset.tooltip;
    if (element.matches('[data-password-toggle]')) return element.getAttribute('aria-pressed') === 'true'
      ? 'Sembunyikan kembali kata sandi yang sedang terlihat.' : 'Perlihatkan kata sandi sementara untuk memeriksa pengetikannya.';
    if (element.matches('[data-nav-order-toggle]')) return 'Atur urutan menu dengan menyeret atau memakai tombol panah. Urutan disimpan di browser ini.';
    if (element.matches('[data-nav-order-reset]')) return 'Kembalikan urutan menu sidebar seperti semula.';
    if (element.matches('.data-select-page')) return 'Pilih semua hasil pencarian, termasuk data pada halaman lain, untuk tindakan bersama.';
    if (element.matches('.data-select-row')) return 'Pilih baris ini untuk diunduh atau dikelola bersama baris lain.';
    if (element.matches('summary')) {
      for (const [name, tip] of Object.entries(groups)) if (element.parentElement.classList.contains(name)) return tip;
    }
    if (element.matches('a[href]')) {
      const url = new URL(element.href, location.href);
      const page = url.searchParams.get('page');
      if (pages[page]) return pages[page];
      if (page?.startsWith('top_ten')) return 'Lihat peringkat sepuluh pelanggan atau grup pada laporan ini.';
      if (element.closest('#app-sidebar') && url.origin !== location.origin) return 'Buka layanan ini di tab baru. Anda mungkin perlu masuk menggunakan akun layanan tersebut.';
    }
    if (element.matches('input[name="snapshot_date"]')) return 'Isi tanggal pengambilan data jika kolom tanggal snapshot belum ada pada file Excel.';
    if (element.matches('input[name="period"]')) return 'Pilih bulan dan tahun laporan yang ingin ditampilkan.';
    if (element.matches('input[name="username"]')) return element.closest('form')?.action.endsWith('/setup')
      ? 'Pilih nama pengguna untuk akun pemilik yang akan Anda buat.' : 'Isi nama pengguna akun Anda sesuai yang terdaftar.';
    if (element.matches('input[type="password"],input[autocomplete="current-password"],input[autocomplete="new-password"]')) return element.minLength >= 12
      ? 'Buat kata sandi minimal 12 karakter. Gunakan kata sandi yang sulit ditebak.' : 'Masukkan kata sandi akun Anda. Gunakan tombol mata untuk memeriksa pengetikannya.';
    if (element.matches('input[type="file"][name="excel_file"]')) return 'Pilih file .xlsx atau .xls. Anda dapat memilih beberapa file sesuai batas yang tertera di halaman.';
    if (element.matches('input[type="search"],input[name="q"]')) return 'Ketik kata kunci untuk mencari data pada bagian ini.';
    const label = element.textContent.trim().replace(/\s+/g, ' ').replace(/^[+\u2193\u2191]\s*/, '');
    return actions[label] || element.getAttribute('title') || element.dataset.sigNativeTooltip || '';
  }
  function prepare(element) {
    const description = describe(element);
    if (!description) return null;
    if (element.hasAttribute('title')) element.dataset.sigNativeTooltip = element.getAttribute('title');
    element.removeAttribute('title');
    return {element, description};
  }
  const tip = document.createElement('div');
  tip.id = 'sig-help-tooltip';
  tip.className = 'sig-tooltip';
  tip.setAttribute('role', 'tooltip');
  const popover = typeof tip.showPopover === 'function';
  if (popover) tip.setAttribute('popover', 'manual');
  else tip.hidden = true;
  document.body.append(tip);
  let active = null;
  let timer = null;
  let touch = null;
  let suppressClick = null;
  let keyboardMode = false;
  function hide() {
    window.clearTimeout(timer);
    if (active) {
      const ids = (active.getAttribute('aria-describedby') || '').split(/\s+/).filter(id => id && id !== tip.id);
      if (ids.length) active.setAttribute('aria-describedby', ids.join(' '));
      else active.removeAttribute('aria-describedby');
    }
    active = null;
    if (popover && tip.matches(':popover-open')) tip.hidePopover();
    else if (!popover) tip.hidden = true;
  }
  function show(element) {
    const prepared = prepare(element);
    if (!prepared || !element.isConnected || element.closest('[inert]') || !element.getClientRects().length) return;
    hide();
    active = element;
    tip.textContent = prepared.description;
    const ids = new Set((element.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean));
    ids.add(tip.id);
    element.setAttribute('aria-describedby', [...ids].join(' '));
    if (popover) tip.showPopover();
    else tip.hidden = false;
    const target = element.getBoundingClientRect();
    const box = tip.getBoundingClientRect();
    const viewport = window.visualViewport;
    const width = viewport?.width || innerWidth;
    const height = viewport?.height || innerHeight;
    let left = target.left + (target.width - box.width) / 2;
    let top = target.bottom + 9;
    if (element.closest('#app-sidebar') && target.right + 10 + box.width <= width - 12) {
      left = target.right + 10;
      top = target.top + (target.height - box.height) / 2;
    } else if (top + box.height > height - 12) top = target.top - box.height - 9;
    tip.style.left = Math.max(12, Math.min(left, width - box.width - 12)) + 'px';
    tip.style.top = Math.max(12, Math.min(top, height - box.height - 12)) + 'px';
  }
  function schedule(element, delay) {
    window.clearTimeout(timer);
    if (active && active !== element) hide();
    const prepared = prepare(element);
    if (prepared) timer = window.setTimeout(() => show(element), delay);
  }
  document.addEventListener('pointerover', event => {
    if (event.pointerType === 'touch') return;
    if (event.target === tip) { window.clearTimeout(timer); return; }
    const target = event.target.closest(selector);
    if (target && !target.contains(event.relatedTarget)) schedule(target, 400);
  });
  document.addEventListener('pointerout', event => {
    if (event.pointerType === 'touch') return;
    const target = event.target.closest(selector);
    if (event.relatedTarget === tip || (target && target.contains(event.relatedTarget))) return;
    if (event.target === tip || target) {
      window.clearTimeout(timer);
      timer = window.setTimeout(hide, 140);
    }
  });
  document.addEventListener('focusin', event => {
    if (!keyboardMode || touch) return;
    const target = event.target.closest(selector);
    if (target) show(target);
  });
  document.addEventListener('focusout', event => {
    if (active?.contains(event.target) && !active.contains(event.relatedTarget)) hide();
  });
  document.addEventListener('pointerdown', event => {
    if (event.pointerType === 'mouse' && event.sourceCapabilities?.firesTouchEvents) return;
    keyboardMode = false;
    hide();
    touch = null;
    suppressClick = null;
    if (event.pointerType !== 'touch') return;
    const target = event.target.closest(selector);
    if (!target || !prepare(target)) return;
    touch = {target, x: event.clientX, y: event.clientY};
    timer = window.setTimeout(() => {
      if (!touch) return;
      show(target);
      suppressClick = target;
    }, 450);
  }, true);
  document.addEventListener('pointermove', event => {
    if (touch && Math.hypot(event.clientX - touch.x, event.clientY - touch.y) > 10) {
      touch = null;
      suppressClick = null;
      hide();
    }
  }, {passive: true});
  document.addEventListener('pointerup', () => {
    if (!touch) return;
    touch = null;
    window.clearTimeout(timer);
  }, true);
  document.addEventListener('pointercancel', () => {
    touch = null;
    window.clearTimeout(timer);
    if (!suppressClick) hide();
  }, true);
  document.addEventListener('contextmenu', event => {
    if (touch?.target.contains(event.target) || suppressClick?.contains(event.target)) {
      event.preventDefault();
      if (touch && !suppressClick) {
        const target = touch.target;
        show(target);
        suppressClick = target;
      }
    }
  }, true);
  document.addEventListener('click', event => {
    if (suppressClick?.contains(event.target)) {
      event.preventDefault();
      event.stopImmediatePropagation();
      suppressClick = null;
      return;
    }
    if (event.target.closest('[data-tooltip-help]')) show(event.target.closest('[data-tooltip-help]'));
    else hide();
  }, true);
  document.addEventListener('keydown', event => {
    if (['Tab', 'Enter', ' ', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight'].includes(event.key)) {
      keyboardMode = true;
      suppressClick = null;
    }
    if (event.key === 'Escape' && active) {
      hide();
      if (!document.querySelector('#app-sidebar .nav-submenu[popover]')) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    }
  }, true);
  document.addEventListener('scroll', hide, true);
  document.addEventListener('input', hide);
  window.addEventListener('resize', hide);
  window.visualViewport?.addEventListener('resize', hide);
})();
