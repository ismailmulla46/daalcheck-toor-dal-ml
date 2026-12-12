/**
 * upload.js — Handles image selection, camera capture, drag & drop,
 * interactive rectangle cropping, pipeline loading state, and POST /api/analyse.
 */

(function () {
  const MAX_BYTES = 15 * 1024 * 1024;
  const ALLOWED_TYPES = ['image/jpeg', 'image/png'];

  let selectedFile = null;
  let previewObjectUrl = null;
  let isSubmitting = false;

  // Crop state
  let cropMode = false;
  let isDragging = false;
  let dragStart = null;
  let cropRect = null; // { x, y, w, h } in canvas display pixels

  document.addEventListener('DOMContentLoaded', () => {
    const dropzone = document.getElementById('dropzone');
    const fileInput = document.getElementById('file-input');
    const btnTakePhoto = document.getElementById('btn-take-photo');
    const btnUseSample = document.getElementById('btn-use-sample');
    const btnCrop = document.getElementById('btn-crop');
    const btnRetake = document.getElementById('btn-retake');
    const btnApplyCrop = document.getElementById('btn-apply-crop');
    const btnCancelCrop = document.getElementById('btn-cancel-crop');
    const cropControls = document.getElementById('crop-controls');
    const previewFilename = document.getElementById('preview-filename');
    const previewEmpty = document.getElementById('preview-empty');
    const previewStage = document.getElementById('preview-stage');
    const previewImage = document.getElementById('preview-image');
    const cropCanvas = document.getElementById('crop-canvas');
    const sampleDateInput = document.getElementById('sample-date');
    const btnRun = document.getElementById('btn-run-analysis');
    const btnRunLabel = document.getElementById('btn-run-label');
    const uploadError = document.getElementById('upload-error');
    const pipelineBadge = document.getElementById('pipeline-status-badge');

    // Default inspection date to today (YYYY-MM-DD in local time)
    if (sampleDateInput && !sampleDateInput.value) {
      const now = new Date();
      const yyyy = now.getFullYear();
      const mm = String(now.getMonth() + 1).padStart(2, '0');
      const dd = String(now.getDate()).padStart(2, '0');
      sampleDateInput.value = `${yyyy}-${mm}-${dd}`;
    }

    // Use rear camera on mobile phones, standard file picker on laptops
    const isMobile = /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
    if (fileInput) {
      if (isMobile) {
        fileInput.setAttribute('capture', 'environment');
      } else {
        fileInput.removeAttribute('capture');
      }
    }

    function showError(msg) {
      if (!uploadError) return;
      uploadError.textContent = msg;
      uploadError.classList.remove('hidden');
    }

    function clearError() {
      if (!uploadError) return;
      uploadError.textContent = '';
      uploadError.classList.add('hidden');
    }

    function validateFile(file) {
      if (!file) return 'No image selected.';
      const nameLower = (file.name || '').toLowerCase();
      const extOk = nameLower.endsWith('.jpg') || nameLower.endsWith('.jpeg') || nameLower.endsWith('.png');
      const typeOk = !file.type || ALLOWED_TYPES.includes(file.type);
      if (!extOk && !typeOk) {
        return 'Wrong file type. Please choose a JPG or PNG image.';
      }
      if (file.size > MAX_BYTES) {
        return 'File is larger than 15 MB. Please upload a smaller JPG or PNG image.';
      }
      if (file.size === 0) {
        return 'The selected file is empty.';
      }
      return null;
    }

    function setPreviewFile(file) {
      const err = validateFile(file);
      if (err) {
        showError(err);
        return;
      }
      clearError();
      exitCropMode();
      selectedFile = file;

      if (previewObjectUrl) {
        URL.revokeObjectURL(previewObjectUrl);
      }
      previewObjectUrl = URL.createObjectURL(file);

      if (previewImage) {
        previewImage.src = previewObjectUrl;
      }
      if (previewEmpty) previewEmpty.classList.add('hidden');
      if (previewStage) previewStage.classList.remove('hidden');
      if (previewFilename) {
        const sizeKb = file.size >= 1024 * 1024
          ? `${(file.size / (1024 * 1024)).toFixed(1)} MB`
          : `${Math.max(1, Math.round(file.size / 1024))} KB`;
        previewFilename.textContent = `${file.name || 'selected-sample.jpg'} (${sizeKb})`;
      }
      if (btnCrop) btnCrop.disabled = false;
      if (btnRetake) btnRetake.disabled = false;
      resetPipelineUI();
    }

    function clearPreview() {
      exitCropMode();
      selectedFile = null;
      if (previewObjectUrl) {
        URL.revokeObjectURL(previewObjectUrl);
        previewObjectUrl = null;
      }
      if (fileInput) fileInput.value = '';
      if (previewImage) previewImage.src = '';
      if (previewStage) previewStage.classList.add('hidden');
      if (previewEmpty) previewEmpty.classList.remove('hidden');
      if (previewFilename) previewFilename.textContent = 'No image selected yet';
      if (btnCrop) btnCrop.disabled = true;
      if (btnRetake) btnRetake.disabled = true;
      clearError();
      resetPipelineUI();
    }

    // --- Crop helpers ---
    function syncCanvasSize() {
      if (!cropCanvas || !previewImage) return;
      cropCanvas.width = previewImage.clientWidth;
      cropCanvas.height = previewImage.clientHeight;
    }

    function drawCropOverlay() {
      if (!cropCanvas) return;
      const ctx = cropCanvas.getContext('2d');
      ctx.clearRect(0, 0, cropCanvas.width, cropCanvas.height);

      if (!cropRect || cropRect.w < 4 || cropRect.h < 4) {
        return;
      }

      // Dim area outside the crop box
      ctx.fillStyle = 'rgba(0, 0, 0, 0.45)';
      ctx.fillRect(0, 0, cropCanvas.width, cropCanvas.height);
      ctx.clearRect(cropRect.x, cropRect.y, cropRect.w, cropRect.h);

      // Crisp yellow/green dashed rectangle border
      ctx.strokeStyle = '#F4B400';
      ctx.lineWidth = 2;
      ctx.setLineDash([6, 4]);
      ctx.strokeRect(cropRect.x, cropRect.y, cropRect.w, cropRect.h);
      ctx.setLineDash([]);
    }

    function enterCropMode() {
      if (!selectedFile || !previewImage || !cropCanvas) return;
      cropMode = true;
      cropRect = null;
      cropCanvas.classList.remove('hidden');
      if (cropControls) {
        cropControls.classList.remove('hidden');
        cropControls.classList.add('flex');
      }
      syncCanvasSize();
      drawCropOverlay();
    }

    function exitCropMode() {
      cropMode = false;
      isDragging = false;
      dragStart = null;
      cropRect = null;
      if (cropCanvas) {
        const ctx = cropCanvas.getContext('2d');
        ctx.clearRect(0, 0, cropCanvas.width, cropCanvas.height);
        cropCanvas.classList.add('hidden');
      }
      if (cropControls) {
        cropControls.classList.add('hidden');
        cropControls.classList.remove('flex');
      }
    }

    function getCanvasPoint(evt) {
      const rect = cropCanvas.getBoundingClientRect();
      const x = Math.max(0, Math.min(rect.width, evt.clientX - rect.left));
      const y = Math.max(0, Math.min(rect.height, evt.clientY - rect.top));
      return { x, y };
    }

    if (cropCanvas) {
      cropCanvas.addEventListener('pointerdown', (evt) => {
        if (!cropMode) return;
        evt.preventDefault();
        cropCanvas.setPointerCapture(evt.pointerId);
        isDragging = true;
        dragStart = getCanvasPoint(evt);
        cropRect = { x: dragStart.x, y: dragStart.y, w: 0, h: 0 };
        drawCropOverlay();
      });

      cropCanvas.addEventListener('pointermove', (evt) => {
        if (!cropMode || !isDragging || !dragStart) return;
        const pt = getCanvasPoint(evt);
        cropRect = {
          x: Math.min(dragStart.x, pt.x),
          y: Math.min(dragStart.y, pt.y),
          w: Math.abs(pt.x - dragStart.x),
          h: Math.abs(pt.y - dragStart.y),
        };
        drawCropOverlay();
      });

      cropCanvas.addEventListener('pointerup', () => {
        isDragging = false;
      });
    }

    if (btnCrop) {
      btnCrop.addEventListener('click', () => {
        if (cropMode) {
          exitCropMode();
        } else {
          enterCropMode();
        }
      });
    }

    if (btnCancelCrop) {
      btnCancelCrop.addEventListener('click', exitCropMode);
    }

    window.addEventListener('resize', () => {
      if (cropMode) {
        syncCanvasSize();
        drawCropOverlay();
      }
    });

    if (btnApplyCrop) {
      btnApplyCrop.addEventListener('click', () => {
        if (!cropRect || cropRect.w < 12 || cropRect.h < 12) {
          showError('Please drag a rectangle over the image to crop.');
          return;
        }
        clearError();
        const scaleX = previewImage.naturalWidth / cropCanvas.width;
        const scaleY = previewImage.naturalHeight / cropCanvas.height;

        const sx = Math.round(cropRect.x * scaleX);
        const sy = Math.round(cropRect.y * scaleY);
        const sw = Math.max(1, Math.round(cropRect.w * scaleX));
        const sh = Math.max(1, Math.round(cropRect.h * scaleY));

        const outCanvas = document.createElement('canvas');
        outCanvas.width = sw;
        outCanvas.height = sh;
        const outCtx = outCanvas.getContext('2d');
        outCtx.drawImage(previewImage, sx, sy, sw, sh, 0, 0, sw, sh);

        const mime = selectedFile && selectedFile.type === 'image/png' ? 'image/png' : 'image/jpeg';
        const ext = mime === 'image/png' ? '.png' : '.jpg';
        const baseName = (selectedFile && selectedFile.name ? selectedFile.name : 'sample')
          .replace(/\.(jpg|jpeg|png)$/i, '');

        outCanvas.toBlob(
          (blob) => {
            if (!blob) {
              showError('Could not crop the image. Please try again.');
              return;
            }
            const croppedFile = new File([blob], `${baseName}-cropped${ext}`, { type: mime });
            setPreviewFile(croppedFile);
          },
          mime,
          0.94
        );
      });
    }

    // --- File picker, drag-drop, sample image, retake ---
    if (btnTakePhoto && fileInput) {
      btnTakePhoto.addEventListener('click', (evt) => {
        evt.stopPropagation();
        fileInput.click();
      });
    }

    if (dropzone && fileInput) {
      dropzone.addEventListener('click', (evt) => {
        if (evt.target.closest('button')) return;
        fileInput.click();
      });

      dropzone.addEventListener('dragover', (evt) => {
        evt.preventDefault();
        dropzone.classList.add('border-primary', 'bg-primary-container');
      });

      dropzone.addEventListener('dragleave', () => {
        dropzone.classList.remove('border-primary', 'bg-primary-container');
      });

      dropzone.addEventListener('drop', (evt) => {
        evt.preventDefault();
        dropzone.classList.remove('border-primary', 'bg-primary-container');
        const files = evt.dataTransfer && evt.dataTransfer.files;
        if (files && files.length > 0) {
          setPreviewFile(files[0]);
        }
      });
    }

    if (fileInput) {
      fileInput.addEventListener('change', () => {
        if (fileInput.files && fileInput.files.length > 0) {
          setPreviewFile(fileInput.files[0]);
        }
      });
    }

    if (btnUseSample) {
      btnUseSample.addEventListener('click', async (evt) => {
        evt.stopPropagation();
        clearError();
        try {
          const resp = await fetch('/static/sample.jpg');
          if (!resp.ok) {
            showError('Sample image (static/sample.jpg) has not been added yet. Please upload or drop a JPG/PNG photo.');
            return;
          }
          const blob = await resp.blob();
          const sampleFile = new File([blob], 'sample.jpg', { type: 'image/jpeg' });
          setPreviewFile(sampleFile);
        } catch (_err) {
          showError('Could not load sample image. Please upload a JPG or PNG file.');
        }
      });
    }

    if (btnRetake) {
      btnRetake.addEventListener('click', clearPreview);
    }

    // --- Pipeline Stepper UI ---
    function setStepState(id, state) {
      const el = document.getElementById(id);
      if (!el) return;
      el.className = 'flex items-center gap-3 p-3 rounded';
      let iconName = 'circle';
      let extraIconClass = '';

      if (state === 'done') {
        el.classList.add('bg-success-container', 'text-on-success-container');
        iconName = 'check-circle-2';
      } else if (state === 'active') {
        el.classList.add('bg-golden-container', 'text-on-golden-container', 'border', 'border-warning');
        iconName = 'loader-2';
        extraIconClass = 'animate-spin';
      } else if (state === 'skipped') {
        el.classList.add('bg-surface-container', 'text-on-surface-muted');
        iconName = 'minus-circle';
      } else {
        el.classList.add('bg-surface-container', 'text-on-surface-muted');
        iconName = 'circle';
      }

      const labelEl = el.querySelector('span');
      const labelText = labelEl ? labelEl.textContent : '';
      el.innerHTML = `<i data-lucide="${iconName}" class="w-4 h-4 shrink-0 ${extraIconClass}" aria-hidden="true"></i>
        <span data-design-text-token="label-lg" class="font-label text-label-lg">${window.DaalCheck.escapeHtml(labelText)}</span>`;
    }

    function resetPipelineUI() {
      if (pipelineBadge) {
        pipelineBadge.textContent = 'Ready';
        pipelineBadge.className = 'px-2.5 py-1 rounded-full bg-golden-container text-on-golden-container font-label text-label-md';
      }
      setStepState('step-preprocess', 'pending');
      setStepState('step-detect', 'pending');
      setStepState('step-classify', 'pending');
      setStepState('step-foreign', 'skipped');
      setStepState('step-adulteration', 'skipped');
      setStepState('step-grading', 'pending');
      if (window.lucide) window.lucide.createIcons();
    }

    function setLoadingPipelineUI() {
      if (pipelineBadge) {
        pipelineBadge.textContent = 'Analysing...';
        pipelineBadge.className = 'px-2.5 py-1 rounded-full bg-golden-container text-on-golden-container font-label text-label-md';
      }
      setStepState('step-preprocess', 'done');
      setStepState('step-detect', 'active');
      setStepState('step-classify', 'active');
      setStepState('step-foreign', 'skipped');
      setStepState('step-adulteration', 'skipped');
      setStepState('step-grading', 'pending');
      if (window.lucide) window.lucide.createIcons();
    }

    function setDonePipelineUI() {
      if (pipelineBadge) {
        pipelineBadge.textContent = 'Complete';
        pipelineBadge.className = 'px-2.5 py-1 rounded-full bg-success-container text-on-success-container font-label text-label-md';
      }
      setStepState('step-preprocess', 'done');
      setStepState('step-detect', 'done');
      setStepState('step-classify', 'done');
      setStepState('step-foreign', 'skipped');
      setStepState('step-adulteration', 'skipped');
      setStepState('step-grading', 'done');
      if (window.lucide) window.lucide.createIcons();
    }

    function setErrorPipelineUI() {
      if (pipelineBadge) {
        pipelineBadge.textContent = 'Error';
        pipelineBadge.className = 'px-2.5 py-1 rounded-full bg-danger-container text-on-danger-container font-label text-label-md';
      }
      setStepState('step-detect', 'pending');
      setStepState('step-classify', 'pending');
      setStepState('step-grading', 'pending');
      if (window.lucide) window.lucide.createIcons();
    }

    async function prepareUploadFile(file) {
      // Keep payloads cleanly under Vercel's 4.5 MB request limit while preserving YOLO detail.
      const VERCEL_SAFE_BYTES = 3.5 * 1024 * 1024;
      if (!file || file.size <= VERCEL_SAFE_BYTES) return file;
      return new Promise((resolve) => {
        const img = new Image();
        const url = URL.createObjectURL(file);
        img.onload = () => {
          URL.revokeObjectURL(url);
          const maxSide = 1920;
          const scale = Math.min(1, maxSide / Math.max(img.naturalWidth || 1, img.naturalHeight || 1));
          const w = Math.max(1, Math.round((img.naturalWidth || 1) * scale));
          const h = Math.max(1, Math.round((img.naturalHeight || 1) * scale));
          const canvas = document.createElement('canvas');
          canvas.width = w;
          canvas.height = h;
          const ctx = canvas.getContext('2d');
          ctx.drawImage(img, 0, 0, w, h);
          canvas.toBlob(
            (blob) => {
              if (!blob) return resolve(file);
              const base = (file.name || 'sample').replace(/\.[^.]+$/, '');
              resolve(new File([blob], `${base}.jpg`, { type: 'image/jpeg' }));
            },
            'image/jpeg',
            0.9
          );
        };
        img.onerror = () => {
          URL.revokeObjectURL(url);
          resolve(file);
        };
        img.src = url;
      });
    }

    // --- Submit to POST /api/analyse ---
    if (btnRun) {
      btnRun.addEventListener('click', async () => {
        if (isSubmitting) return;
        clearError();

        if (!selectedFile) {
          showError('Please upload, drop, or capture a JPG or PNG image first.');
          return;
        }

        const err = validateFile(selectedFile);
        if (err) {
          showError(err);
          return;
        }

        isSubmitting = true;
        btnRun.disabled = true;
        btnRun.setAttribute('aria-busy', 'true');
        if (btnRunLabel) btnRunLabel.textContent = 'Analysing...';
        setLoadingPipelineUI();

        try {
          const uploadFile = await prepareUploadFile(selectedFile);
          const formData = new FormData();
          formData.append('image', uploadFile, uploadFile.name || 'sample.jpg');
          formData.append('supplier', (document.getElementById('supplier-name')?.value || '').trim());
          formData.append('batch_number', (document.getElementById('batch-number')?.value || '').trim());
          formData.append('weight', (document.getElementById('sample-weight')?.value || '').trim());
          formData.append('inspection_date', (document.getElementById('sample-date')?.value || '').trim());

          const resp = await fetch('/api/analyse', {
            method: 'POST',
            body: formData,
          });
          const data = await resp.json().catch(() => ({}));

          if (!resp.ok) {
            setErrorPipelineUI();
            const fallbackMsg = resp.status === 413
              ? 'Image upload exceeded the server limit (4.5 MB). Please crop tighter or choose a smaller JPG/PNG.'
              : `Analysis failed (${resp.status}). Please try again.`;
            showError(data.error || fallbackMsg);
            isSubmitting = false;
            btnRun.disabled = false;
            btnRun.removeAttribute('aria-busy');
            if (btnRunLabel) btnRunLabel.textContent = 'Analyse Sample';
            return;
          }

          setDonePipelineUI();
          window.location.href = `/result?id=${encodeURIComponent(data.id)}`;
        } catch (_err) {
          setErrorPipelineUI();
          showError('Could not connect to the server. Make sure Flask is running.');
          isSubmitting = false;
          btnRun.disabled = false;
          btnRun.removeAttribute('aria-busy');
          if (btnRunLabel) btnRunLabel.textContent = 'Analyse Sample';
        }
      });
    }
  });
})();
