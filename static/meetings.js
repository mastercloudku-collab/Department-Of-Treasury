(() => {
  const root = document.querySelector('.meeting-capture');
  if (!root) return;
  const $ = (selector) => root.querySelector(selector);
  const video = $('[data-screen-preview]');
  const placeholder = $('[data-preview-placeholder]');
  const status = $('[data-capture-status]');
  const chooseButton = $('[data-choose-screen]');
  const shotButton = $('[data-take-shot]');
  const recordButton = $('[data-start-record]');
  const stopRecordButton = $('[data-stop-record]');
  const stopScreenButton = $('[data-stop-screen]');
  const audioCheckbox = $('[data-record-audio]');
  const microphoneCheckbox = $('[data-record-microphone]');
  let displayStream = null;
  let recorder = null;
  let microphoneStream = null;
  let audioContext = null;
  let frameRequest = 0;
  let recordingCanvas = null;
  let chunks = [];
  let pendingArtifact = null;
  const pendingPanel = $('[data-pending-file]');

  const setStatus = (message) => { status.textContent = message; };
  const supported = window.isSecureContext && navigator.mediaDevices && navigator.mediaDevices.getDisplayMedia;
  if (!supported) {
    chooseButton.disabled = true;
    setStatus('Berbagi layar memerlukan localhost atau koneksi HTTPS pada browser yang mendukungnya.');
  }
  const recordFormat = $('[data-record-format]');
  if (window.MediaRecorder && typeof MediaRecorder.isTypeSupported === 'function') {
    [...recordFormat.options].forEach((option) => {
      if (option.value !== 'auto' && !MediaRecorder.isTypeSupported(option.value)) {
        option.disabled = true;
        option.textContent += ' · tidak didukung browser ini';
      }
    });
  } else if (!window.MediaRecorder) {
    [...recordFormat.options].forEach((option) => { if (option.value !== 'auto') option.disabled = true; });
  }

  const resolution = (kind) => {
    const select = $(`[data-${kind}-size]`);
    if (select.value === 'source') return [video.videoWidth, video.videoHeight];
    if (select.value === 'custom') {
      const width = Number($(`[data-${kind}-width]`).value);
      const height = Number($(`[data-${kind}-height]`).value);
      if (!Number.isFinite(width) || !Number.isFinite(height) || width < 320 || height < 240) {
        throw new Error('Ukuran khusus minimal 320 × 240 piksel.');
      }
      return [Math.min(4096, Math.round(width)), Math.min(4096, Math.round(height))];
    }
    return select.value.split('x').map(Number);
  };

  const drawFrame = (canvas) => {
    const context = canvas.getContext('2d');
    const sourceWidth = video.videoWidth;
    const sourceHeight = video.videoHeight;
    if (!sourceWidth || !sourceHeight) return;
    context.fillStyle = '#101815';
    context.fillRect(0, 0, canvas.width, canvas.height);
    const scale = Math.min(canvas.width / sourceWidth, canvas.height / sourceHeight);
    const width = sourceWidth * scale;
    const height = sourceHeight * scale;
    context.drawImage(video, (canvas.width - width) / 2, (canvas.height - height) / 2, width, height);
  };

  const makeCanvas = (kind) => {
    const [width, height] = resolution(kind);
    if (!width || !height) throw new Error('Pratinjau layar belum siap.');
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    drawFrame(canvas);
    return canvas;
  };

  const download = (blob, name) => {
    const link = document.createElement('a');
    const objectUrl = URL.createObjectURL(blob);
    link.href = objectUrl;
    link.download = name;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(objectUrl), 60000);
  };

  const mediaExtension = (blob) => {
    const type = blob.type.split(';')[0].toLowerCase();
    return ({ 'image/jpeg': 'jpg', 'image/png': 'png', 'image/webp': 'webp',
      'video/mp4': 'mp4', 'video/webm': 'webm' })[type] || 'bin';
  };

  const setPendingArtifact = (blob, kind, width, height) => {
    if (pendingArtifact && !window.confirm('File sementara sebelumnya belum disimpan. Ganti dengan file baru?')) return;
    const capturedAt = new Date();
    const kindLabel = kind === 'screenshot' ? 'Screenshot' : 'Rekaman layar';
    const title = `${kindLabel} ${capturedAt.toLocaleString('id-ID')}`;
    pendingArtifact = { blob, kind, width, height, capturedAt: capturedAt.toISOString() };
    $('[data-pending-title]').value = title;
    $('[data-pending-description]').textContent = `${kindLabel} · ${width}x${height} · ${(blob.size / (1024 * 1024)).toFixed(1)} MB`;
    $('[data-save-file]').disabled = blob.size > 200 * 1024 * 1024;
    $('[data-save-file]').title = blob.size > 200 * 1024 * 1024 ? 'Ukuran file melampaui batas penyimpanan 200 MB.' : '';
    pendingPanel.hidden = false;
    setStatus(`${kindLabel} siap. Pilih simpan ke web atau unduh ke perangkat.`);
    pendingPanel.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  };

  const clearPendingArtifact = () => {
    pendingArtifact = null;
    pendingPanel.hidden = true;
  };

  $('[data-download-file]').addEventListener('click', () => {
    if (!pendingArtifact) return;
    download(pendingArtifact.blob, `${$('[data-pending-title]').value.trim() || 'meeting-media'}.${mediaExtension(pendingArtifact.blob)}`);
    setStatus('File diunduh ke perangkat. File sementara masih tersedia untuk disimpan ke web.');
  });

  $('[data-save-file]').addEventListener('click', async (event) => {
    if (!pendingArtifact) return;
    const button = event.currentTarget;
    const title = $('[data-pending-title]').value.trim();
    if (!title) {
      setStatus('Isi nama arsip sebelum menyimpan.');
      return;
    }
    button.disabled = true;
    setStatus('Menyimpan media ke database aplikasi...');
    const formData = new FormData();
    const normalizedMime = pendingArtifact.blob.type.split(';')[0].toLowerCase();
    const extension = mediaExtension(pendingArtifact.blob);
    formData.set('title', title);
    formData.set('kind', pendingArtifact.kind);
    formData.set('mimetype', normalizedMime);
    formData.set('width', pendingArtifact.width);
    formData.set('height', pendingArtifact.height);
    formData.set('captured_at', pendingArtifact.capturedAt);
    formData.set('file', pendingArtifact.blob, `${title}.${extension}`);
    try {
      const response = await window.SIGTransfers.fetch(root.dataset.saveUrl, {
        method: 'POST', body: formData, headers: { 'X-CSRF-Token': root.dataset.csrf },
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.description || result.message || `Gagal menyimpan file (${response.status}).`);
      clearPendingArtifact();
      setStatus('File tersimpan di arsip Meeting. Memuat daftar arsip...');
      window.location.reload();
    } catch (error) {
      button.disabled = false;
      setStatus(error.message);
    }
  });

  $('[data-discard-file]').addEventListener('click', () => {
    clearPendingArtifact();
    setStatus('File sementara dibuang.');
  });

  const enableCustomFields = (select, target) => {
    $(target).hidden = select.value !== 'custom';
  };
  $('[data-shot-size]').addEventListener('change', (event) => enableCustomFields(event.currentTarget, '[data-shot-custom]'));
  $('[data-record-size]').addEventListener('change', (event) => enableCustomFields(event.currentTarget, '[data-record-custom]'));

  const stopScreen = () => {
    if (recorder && recorder.state !== 'inactive') recorder.stop();
    if (displayStream) displayStream.getTracks().forEach((track) => track.stop());
    displayStream = null;
    video.srcObject = null;
    placeholder.hidden = false;
    shotButton.disabled = true;
    recordButton.disabled = true;
    stopScreenButton.disabled = true;
    setStatus('Berbagi layar dihentikan.');
  };

  const releaseAudioCapture = () => {
    if (microphoneStream) microphoneStream.getTracks().forEach((track) => track.stop());
    microphoneStream = null;
    if (audioContext && audioContext.state !== 'closed') audioContext.close();
    audioContext = null;
  };

  chooseButton.addEventListener('click', async () => {
    if (!supported) return;
    try {
      if (displayStream) stopScreen();
      displayStream = await navigator.mediaDevices.getDisplayMedia({
        video: true,
        audio: audioCheckbox.checked,
      });
      video.srcObject = displayStream;
      await video.play();
      placeholder.hidden = true;
      shotButton.disabled = false;
      recordButton.disabled = false;
      stopScreenButton.disabled = false;
      displayStream.getVideoTracks()[0].addEventListener('ended', stopScreen, { once: true });
      const settings = displayStream.getVideoTracks()[0].getSettings();
      setStatus(`Layar aktif · sumber ${settings.width || video.videoWidth} × ${settings.height || video.videoHeight}.`);
    } catch (error) {
      displayStream = null;
      setStatus(error.name === 'NotAllowedError' ? 'Izin berbagi layar dibatalkan.' : `Layar tidak dapat dibuka: ${error.message}`);
    }
  });

  shotButton.addEventListener('click', () => {
    try {
      const canvas = makeCanvas('shot');
      const type = $('[data-shot-format]').value;
      const quality = Number($('[data-shot-quality]').value);
      canvas.toBlob((blob) => {
        if (!blob) {
          setStatus('Screenshot gagal dibuat. Coba format lain.');
          return;
        }
        setPendingArtifact(blob, 'screenshot', canvas.width, canvas.height);
      }, type, quality);
    } catch (error) {
      setStatus(error.message);
    }
  });

  const chooseMimeType = () => {
    const selected = $('[data-record-format]').value;
    if (selected !== 'auto') {
      if (!MediaRecorder.isTypeSupported(selected)) throw new Error('Format ini tidak didukung browser. Pilih format otomatis atau format lain.');
      return selected;
    }
    return ['video/webm;codecs=vp9,opus', 'video/webm;codecs=vp8,opus',
      'video/mp4;codecs=avc1.42E01E,mp4a.40.2', 'video/webm', 'video/mp4']
      .find((type) => MediaRecorder.isTypeSupported(type)) || '';
  };

  const animationFrame = () => {
    if (!recorder || recorder.state === 'inactive') return;
    drawFrame(recordingCanvas);
    frameRequest = window.requestAnimationFrame(animationFrame);
  };

  recordButton.addEventListener('click', async () => {
    recordButton.disabled = true;
    let videoStream = null;
    try {
      if (!window.MediaRecorder || !HTMLCanvasElement.prototype.captureStream) {
        throw new Error('Browser ini belum mendukung rekam layar.');
      }
      const mimeType = chooseMimeType();
      recordingCanvas = makeCanvas('record');
      videoStream = recordingCanvas.captureStream(30);
      const audioContextType = window.AudioContext || window.webkitAudioContext;
      const audioSources = [];
      const systemTracks = audioCheckbox.checked && displayStream
        ? displayStream.getAudioTracks() : [];
      if (systemTracks.length || microphoneCheckbox.checked) {
        if (!audioContextType) throw new Error('Browser ini belum mendukung pencampuran audio rekaman.');
        audioContext = new audioContextType();
        await audioContext.resume();
        const destination = audioContext.createMediaStreamDestination();
        systemTracks.forEach((track) => {
          audioContext.createMediaStreamSource(new MediaStream([track])).connect(destination);
          audioSources.push('audio sistem');
        });
        if (microphoneCheckbox.checked) {
          microphoneStream = await navigator.mediaDevices.getUserMedia({
            audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
          });
          audioContext.createMediaStreamSource(microphoneStream).connect(destination);
          audioSources.push('mikrofon');
        }
        await audioContext.resume();
        const mixedTrack = destination.stream.getAudioTracks()[0];
        if (mixedTrack) videoStream.addTrack(mixedTrack);
      }
      const options = { videoBitsPerSecond: Number($('[data-record-bitrate]').value) };
      if (mimeType) options.mimeType = mimeType;
      chunks = [];
      recorder = new MediaRecorder(videoStream, options);
      recorder.addEventListener('dataavailable', (event) => { if (event.data.size) chunks.push(event.data); });
      recorder.addEventListener('stop', () => {
        window.cancelAnimationFrame(frameRequest);
        const type = recorder.mimeType || mimeType || 'video/webm';
        const blob = new Blob(chunks, { type });
        setPendingArtifact(blob, 'recording', recordingCanvas.width, recordingCanvas.height);
        videoStream.getTracks().forEach((track) => track.stop());
        releaseAudioCapture();
        stopRecordButton.disabled = true;
        recordButton.disabled = !displayStream;
        setStatus(`Rekaman selesai.${audioSources.length ? ` Audio: ${audioSources.join(' + ')}.` : ' Tanpa audio.'}`);
      }, { once: true });
      recorder.start(1000);
      animationFrame();
      stopRecordButton.disabled = false;
      setStatus(`Sedang merekam ${recordingCanvas.width}x${recordingCanvas.height}${audioSources.length ? ` dengan ${audioSources.join(' + ')}` : ''}.`);
    } catch (error) {
      if (videoStream) videoStream.getTracks().forEach((track) => track.stop());
      releaseAudioCapture();
      recordButton.disabled = !displayStream;
      setStatus(error.name === 'NotAllowedError'
        ? 'Izin mikrofon tidak diberikan. Izinkan mikrofon lalu mulai merekam lagi.'
        : error.message);
    }
  });

  stopRecordButton.addEventListener('click', () => {
    if (recorder && recorder.state !== 'inactive') recorder.stop();
  });
  stopScreenButton.addEventListener('click', stopScreen);
  root.querySelectorAll('.meeting-delete-form').forEach((form) => {
    form.addEventListener('submit', (event) => {
      if (!window.confirm('Hapus jadwal meeting ini?')) event.preventDefault();
    });
  });

  const gallery = document.querySelector('.meeting-gallery');
  if (!gallery) return;
  const g$ = (selector) => gallery.querySelector(selector);
  const rows = [...gallery.querySelectorAll('[data-file-row]')];
  const searchInput = g$('[data-gallery-search]');
  const kindFilter = g$('[data-gallery-kind]');
  const formatFilter = g$('[data-gallery-format]');
  const fromFilter = g$('[data-gallery-from]');
  const toFilter = g$('[data-gallery-to]');
  const selectVisible = g$('[data-select-visible]');
  const selectedCount = g$('[data-selected-count]');
  const viewButton = g$('[data-view-selected]');
  const downloadButton = g$('[data-download-selected]');
  const deleteButton = g$('[data-delete-selected]');
  const galleryStatus = g$('[data-gallery-status]');
  const noResults = g$('[data-gallery-no-results]');
  const preview = g$('[data-gallery-preview]');
  const player = g$('[data-gallery-player]');
  const totalCount = rows.length;

  const visibleRows = () => rows.filter((row) => !row.hidden);
  const selectedRows = () => rows.filter((row) => row.querySelector('[data-file-check]').checked);
  const updateSelection = () => {
    const selected = selectedRows();
    const visible = visibleRows();
    const tooMany = selected.length > 100;
    selectedCount.textContent = tooMany ? `${selected.length} dipilih · maksimal 100 per aksi` : `${selected.length} dipilih`;
    viewButton.disabled = !selected.length;
    downloadButton.disabled = !selected.length || tooMany;
    if (deleteButton) deleteButton.disabled = !selected.length || tooMany;
    selectVisible.checked = visible.length > 0 && visible.every((row) => row.querySelector('[data-file-check]').checked);
    selectVisible.indeterminate = visible.some((row) => row.querySelector('[data-file-check]').checked) && !selectVisible.checked;
  };

  const applyFilters = () => {
    const search = searchInput.value.trim().toLocaleLowerCase('id');
    const kind = kindFilter.value;
    const format = formatFilter.value;
    const from = fromFilter.value;
    const to = toFilter.value;
    let visibleCount = 0;
    rows.forEach((row) => {
      const match = (!search || row.dataset.search.includes(search))
        && (!kind || row.dataset.kind === kind)
        && (!format || row.dataset.format === format)
        && (!from || row.dataset.date >= from)
        && (!to || row.dataset.date <= to);
      row.hidden = !match;
      if (match) visibleCount += 1;
      else row.querySelector('[data-file-check]').checked = false;
    });
    noResults.hidden = visibleCount > 0 || totalCount === 0;
    g$('[data-gallery-count]').textContent = `${visibleCount} / ${totalCount} file`;
    updateSelection();
  };

  [searchInput, kindFilter, formatFilter, fromFilter, toFilter].forEach((control) => {
    control.addEventListener('input', applyFilters);
    control.addEventListener('change', applyFilters);
  });
  rows.forEach((row) => row.querySelector('[data-file-check]').addEventListener('change', updateSelection));
  selectVisible.addEventListener('change', () => {
    visibleRows().forEach((row) => { row.querySelector('[data-file-check]').checked = selectVisible.checked; });
    updateSelection();
  });

  let previewIndex = 0;
  const renderSelectedPreview = () => {
    const selected = selectedRows();
    if (!selected.length) {
      player.replaceChildren();
      preview.hidden = true;
      return;
    }
    previewIndex = Math.max(0, Math.min(previewIndex, selected.length - 1));
    const row = selected[previewIndex];
    player.replaceChildren();
    const media = document.createElement(row.dataset.mimetype.startsWith('image/') ? 'img' : 'video');
    media.src = row.dataset.viewUrl;
    media.alt = row.dataset.title;
    if (media.tagName === 'VIDEO') {
      media.controls = true;
      media.playsInline = true;
      media.preload = 'metadata';
    }
    g$('[data-preview-title]').textContent = row.dataset.title;
    g$('[data-preview-position]').textContent = `${previewIndex + 1} dari ${selected.length}`;
    g$('[data-preview-prev]').disabled = previewIndex === 0;
    g$('[data-preview-next]').disabled = previewIndex >= selected.length - 1;
    player.append(media);
    preview.hidden = false;
  };
  viewButton.addEventListener('click', () => {
    previewIndex = 0;
    renderSelectedPreview();
    preview.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
  });
  g$('[data-preview-prev]').addEventListener('click', () => {
    previewIndex -= 1;
    renderSelectedPreview();
  });
  g$('[data-preview-next]').addEventListener('click', () => {
    previewIndex += 1;
    renderSelectedPreview();
  });
  g$('[data-close-preview]').addEventListener('click', () => {
    player.replaceChildren();
    preview.hidden = true;
  });

  downloadButton.addEventListener('click', async () => {
    const selected = selectedRows();
    if (!selected.length) return;
    if (selected.length === 1) {
      const link = document.createElement('a');
      link.href = selected[0].dataset.downloadUrl;
      link.download = '';
      link.click();
      return;
    }
    downloadButton.disabled = true;
    galleryStatus.textContent = 'Menyiapkan arsip ZIP...';
    const formData = new FormData();
    formData.set('csrf', gallery.dataset.csrf);
    selected.forEach((row) => formData.append('id', row.dataset.id));
    try {
      const response = await window.SIGTransfers.fetch(gallery.dataset.bulkDownloadUrl, {
        method: 'POST', body: formData, headers: { 'X-CSRF-Token': gallery.dataset.csrf },
      });
      if (!response.ok) throw new Error(`Unduhan gagal (${response.status}).`);
      const blob = await response.blob();
      download(blob, 'meeting-media.zip');
      galleryStatus.textContent = `${selected.length} file diunduh dalam satu ZIP.`;
    } catch (error) {
      galleryStatus.textContent = error.message;
    } finally {
      updateSelection();
    }
  });

  if (deleteButton) deleteButton.addEventListener('click', async () => {
    const selected = selectedRows();
    if (!selected.length || !window.confirm(`Hapus ${selected.length} file yang dipilih dari arsip Meeting?`)) return;
    deleteButton.disabled = true;
    galleryStatus.textContent = 'Menghapus file terpilih...';
    const formData = new FormData();
    formData.set('csrf', gallery.dataset.csrf);
    selected.forEach((row) => formData.append('id', row.dataset.id));
    try {
      const response = await window.SIGTransfers.fetch(gallery.dataset.bulkDeleteUrl, {
        method: 'POST', body: formData, headers: { 'X-CSRF-Token': gallery.dataset.csrf },
      });
      if (!response.ok) throw new Error(`Penghapusan gagal (${response.status}).`);
      window.location.reload();
    } catch (error) {
      galleryStatus.textContent = error.message;
      updateSelection();
    }
  });
  applyFilters();
})();
