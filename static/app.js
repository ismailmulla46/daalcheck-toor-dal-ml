const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const tok = (t, el) => $$(`[data-design-text-token="${t}"]`, el);
const set = (el, v) => { if (el) el.textContent = v; };
const card = title => $$('main article').find(a => $('h2', a)?.textContent.includes(title));

const CLASS_COLORS = {
  'good toor dal': '#2E7D32',
  'broken toor dal': '#F9A825',
  'discoloured toor dal': '#B45309',
  'fungal infected toor dal': '#6A1B9A',
  'infested toor dal': '#C62828',
  'live infestation': '#93000A',
};
const FALLBACK_COLORS = ['#2E7D32', '#F9A825', '#B45309', '#6A1B9A', '#C62828', '#1565C0'];

const classColor = (name, names = []) => {
  const key = String(name || '').trim().toLowerCase();
  if (CLASS_COLORS[key]) return CLASS_COLORS[key];
  if (key.startsWith('good')) return '#2E7D32';
  const defects = names.filter(n => !/^good/i.test(n));
  const idx = Math.max(0, defects.indexOf(name));
  return FALLBACK_COLORS[1 + (idx % (FALLBACK_COLORS.length - 1))];
};

const gradeStyle = grade => {
  if (grade === 'Premium') return { badge: 'bg-success-container text-on-success-container', stroke: '#2E7D32' };
  if (grade === 'Standard') return { badge: 'bg-warning-container text-on-warning-container', stroke: '#F9A825' };
  return { badge: 'bg-danger-container text-on-danger-container', stroke: '#C62828' };
};

const pct = (n, t) => (t ? ((100 * n) / t).toFixed(1) + '%' : '0.0%');
const defectPct = r => (r.score != null ? Math.max(0, 100 - r.score) : 0);

const replaceCardBodyWithNote = (article, text) => {
  if (!article) return;
  [...article.children].slice(1).forEach(c => c.remove());
  const p = document.createElement('p');
  p.className = 'font-body text-body-md text-on-surface-muted';
  p.textContent = text;
  article.append(p);
};

const fillContainer = (box, items, edit) => {
  if (!box || !box.firstElementChild) return;
  const tpl = box.firstElementChild.cloneNode(true);
  box.replaceChildren(
    ...items.map(item => {
      const node = tpl.cloneNode(true);
      node.classList.remove('hidden');
      edit(node, item);
      return node;
    })
  );
};

const drawDonut = (svg, parts) => {
  const base = $('circle', svg);
  if (!base) return;
  const radius = +base.getAttribute('r');
  const circumference = 2 * Math.PI * radius;
  $$('circle', svg).slice(1).forEach(c => c.remove());
  let used = 0;
  parts.forEach(([share, col]) => {
    const circle = base.cloneNode();
    circle.removeAttribute('class');
    circle.setAttribute('fill', 'none');
    circle.style.stroke = col;
    circle.setAttribute('stroke-dasharray', `${share * circumference} ${circumference}`);
    circle.setAttribute('stroke-dashoffset', `${-used * circumference}`);
    svg.append(circle);
    used += share;
  });
};

const showToast = message => {
  const toast = $('#action-toast');
  const text = $('#action-toast-text');
  if (!toast || !text) return;
  text.textContent = message;
  toast.classList.remove('hidden');
  clearTimeout(window.__daalToastTimer);
  window.__daalToastTimer = setTimeout(() => toast.classList.add('hidden'), 2800);
};

const populateSupplierOptions = (select, suppliers, allValue) => {
  if (!select) return;
  const prev = select.value;
  select.replaceChildren(
    new Option('All Suppliers', allValue),
    ...[...new Set(suppliers.filter(Boolean))].map(s => new Option(s, s))
  );
  if ([...select.options].some(o => o.value === prev)) select.value = prev;
};

const page = location.pathname;

/* -------------------------------------------------------------------------- */
/* Landing Home Page                                                          */
/* -------------------------------------------------------------------------- */
if (page === '/' || page.includes('landing_home')) {
  fetch('/api/predictions')
    .then(r => (r.ok ? r.json() : []))
    .then(all => {
      if (!all.length) return;
      const latest = all[0];
      const heroCard = $('main section article');
      if (!heroCard) return;
      const img = $('img', heroCard);
      if (img && latest.image) img.src = latest.annotated_image || latest.image;
      const scoreBadge = $('span.font-mono', heroCard);
      set(scoreBadge, latest.score != null ? latest.score : '—');
      set(tok('label-md', heroCard)[0], `Batch ${latest.batch}`);
      set(tok('body-sm', heroCard)[0], `${latest.score ?? 0}% Good · Latest saved inspection`);
      const gradePill = $('span.uppercase', heroCard);
      if (gradePill) {
        gradePill.textContent = latest.grade;
        gradePill.className = `px-2.5 py-1 rounded-full font-label text-label-md uppercase ${gradeStyle(latest.grade).badge}`;
      }
    })
    .catch(() => {});
}

/* -------------------------------------------------------------------------- */
/* Upload / Capture Page                                                      */
/* -------------------------------------------------------------------------- */
if (page.includes('upload_capture')) {
  const input = Object.assign(document.createElement('input'), {
    type: 'file',
    accept: 'image/jpeg,image/png,.jpg,.jpeg,.png',
    hidden: true,
  });
  document.body.append(input);

  const previewImg = $('main img');
  const defaultPreviewSrc = previewImg ? previewImg.src : '';
  const previewNameEl = $('#preview-filename');
  const errorBox = $('#upload-error');
  const statusBadge = $('#pipeline-status-badge');
  const runBtn = $('#btn-run-analysis');
  const cropBtn = $('#btn-crop');
  const retakeBtn = $('#btn-retake');
  const stepsList = $$('#pipeline-steps li');

  const STEP_LABELS = [
    'Pre-processing & Validation',
    'YOLOv8 Grain Detection',
    'CNN Classification',
    'Foreign Matter (not included)',
    'Adulteration (not included)',
    'Quality Grading',
  ];

  const setPipelineStep = (index, state) => {
    const li = stepsList[index];
    if (!li) return;
    const span = $('span', li);
    if (span) span.textContent = STEP_LABELS[index];
    li.className = 'flex items-center gap-3 p-3 rounded ';
    const icon = $('i, svg', li);
    if (state === 'done') {
      li.className += 'bg-success-container text-on-success-container';
      if (icon) icon.outerHTML = '<i data-lucide="check-circle-2" class="w-4 h-4 shrink-0" aria-hidden="true"></i>';
    } else if (state === 'running') {
      li.className += 'bg-golden-container text-on-golden-container border border-warning';
      if (icon) icon.outerHTML = '<i data-lucide="loader-2" class="w-4 h-4 shrink-0 animate-spin" aria-hidden="true"></i>';
    } else if (state === 'error') {
      li.className += 'bg-danger-container text-on-danger-container';
      if (icon) icon.outerHTML = '<i data-lucide="alert-circle" class="w-4 h-4 shrink-0" aria-hidden="true"></i>';
    } else {
      li.className += 'bg-surface-container text-on-surface-muted';
      if (icon) icon.outerHTML = '<i data-lucide="circle" class="w-4 h-4 shrink-0" aria-hidden="true"></i>';
    }
    if (window.lucide) lucide.createIcons();
  };

  const resetSteps = () => {
    STEP_LABELS.forEach((_, idx) => setPipelineStep(idx, 'idle'));
  };
  resetSteps();

  const showError = msg => {
    if (!errorBox) return;
    if (!msg) {
      errorBox.classList.add('hidden');
      errorBox.textContent = '';
    } else {
      errorBox.textContent = msg;
      errorBox.classList.remove('hidden');
    }
  };

  let originalFile = null;
  let activeFile = null;
  let isCropped = false;

  const validateClientFile = f => {
    if (!f) return 'Please select a JPG or PNG image.';
    const extOk = /\.(jpe?g|png)$/i.test(f.name) || ['image/jpeg', 'image/png'].includes(f.type);
    if (!extOk) return 'Unsupported file type. Please choose a JPG, JPEG, or PNG image.';
    if (f.size > 15 * 1024 * 1024) return 'Image exceeds the 15 MB maximum upload limit.';
    if (f.size === 0) return 'Selected file is empty.';
    return null;
  };

  const pickFile = f => {
    const err = validateClientFile(f);
    if (err) {
      showError(err);
      return;
    }
    showError('');
    originalFile = f;
    activeFile = f;
    isCropped = false;
    if (previewImg) previewImg.src = URL.createObjectURL(f);
    set(previewNameEl, `Selected Preview · ${f.name}`);
    resetSteps();
  };

  input.onchange = () => {
    if (input.files[0]) pickFile(input.files[0]);
    input.value = '';
  };

  $('#btn-take-photo').onclick = () => input.click();
  $('#btn-use-sample').onclick = async () => {
    try {
      const head = await fetch('/static/sample_toor_dal.jpg', { method: 'HEAD' });
      if (head.ok) {
        const blob = await fetch('/static/sample_toor_dal.jpg').then(r => r.blob());
        pickFile(new File([blob], 'sample_toor_dal.jpg', { type: 'image/jpeg' }));
        return;
      }
    } catch (_) {}
    input.click();
  };

  const zone = $('#btn-take-photo').closest('article, section, div[class*="border-dashed"]');
  if (zone) {
    zone.ondragover = e => {
      e.preventDefault();
      zone.classList.add('border-primary');
    };
    zone.ondragleave = () => zone.classList.remove('border-primary');
    zone.ondrop = e => {
      e.preventDefault();
      zone.classList.remove('border-primary');
      if (e.dataTransfer.files[0]) pickFile(e.dataTransfer.files[0]);
    };
  }

  if (cropBtn) {
    cropBtn.onclick = () => {
      if (!originalFile) {
        showError('Select an image first before cropping.');
        return;
      }
      if (isCropped) {
        activeFile = originalFile;
        isCropped = false;
        if (previewImg) previewImg.src = URL.createObjectURL(originalFile);
        set(previewNameEl, `Selected Preview · ${originalFile.name}`);
        showError('');
        return;
      }
      const img = new Image();
      img.onload = () => {
        const targetRatio = 4 / 3;
        const srcRatio = img.width / img.height;
        let sx = 0, sy = 0, sw = img.width, sh = img.height;
        if (srcRatio > targetRatio) {
          sw = Math.round(img.height * targetRatio);
          sx = Math.round((img.width - sw) / 2);
        } else {
          sh = Math.round(img.width / targetRatio);
          sy = Math.round((img.height - sh) / 2);
        }
        // Trim 10% border to focus on centered grain spread
        const insetX = Math.round(sw * 0.08);
        const insetY = Math.round(sh * 0.08);
        sx += insetX;
        sy += insetY;
        sw = Math.max(1, sw - 2 * insetX);
        sh = Math.max(1, sh - 2 * insetY);

        const canvas = document.createElement('canvas');
        canvas.width = sw;
        canvas.height = sh;
        canvas.getContext('2d').drawImage(img, sx, sy, sw, sh, 0, 0, sw, sh);
        canvas.toBlob(blob => {
          if (!blob) return;
          activeFile = new File([blob], originalFile.name.replace(/\.[^.]+$/, '') + '_cropped.jpg', {
            type: 'image/jpeg',
          });
          isCropped = true;
          if (previewImg) previewImg.src = URL.createObjectURL(activeFile);
          set(previewNameEl, `Selected Preview · ${activeFile.name} (center-cropped; click Crop to undo)`);
        }, 'image/jpeg', 0.94);
      };
      img.src = URL.createObjectURL(originalFile);
    };
  }

  if (retakeBtn) {
    retakeBtn.onclick = () => {
      originalFile = null;
      activeFile = null;
      isCropped = false;
      if (previewImg) previewImg.src = defaultPreviewSrc;
      set(previewNameEl, 'No image selected yet');
      showError('');
      resetSteps();
    };
  }

  ['#supplier-name', '#batch-number', '#sample-weight'].forEach(s => {
    const el = $(s);
    if (el) el.value = '';
  });
  const dateInput = $('#sample-date');
  if (dateInput) dateInput.valueAsDate = new Date();

  fetch('/api/health')
    .then(r => r.json())
    .then(h => {
      if (h.status === 'ok') {
        set(statusBadge, 'Ready');
      } else {
        set(statusBadge, 'Models Pending');
        const missing = [
          ...(h.yolov8?.missing_requirements || []),
          ...(h.cnn?.missing_requirements || []),
        ];
        if (missing.length) {
          showError('Model setup incomplete: ' + missing.join(' · '));
        }
      }
    })
    .catch(() => {});

  runBtn.onclick = async () => {
    if (!activeFile) {
      showError('Please upload or drop a Toor Dal image first.');
      return input.click();
    }
    showError('');
    const form = new FormData();
    form.append('image', activeFile);
    for (const [k, s] of [
      ['supplier', '#supplier-name'],
      ['batch', '#batch-number'],
      ['weight', '#sample-weight'],
      ['date', '#sample-date'],
    ]) {
      const val = $(s)?.value?.trim();
      if (val) form.append(k, val);
    }

    runBtn.disabled = true;
    set(statusBadge, 'Analysing…');
    setPipelineStep(0, 'done');
    setPipelineStep(1, 'running');
    setPipelineStep(2, 'running');

    try {
      const res = await fetch('/api/predict', { method: 'POST', body: form });
      const payload = await res.json();
      if (!res.ok) {
        setPipelineStep(1, 'error');
        setPipelineStep(2, 'error');
        throw new Error(payload.error || 'Prediction request failed.');
      }
      setPipelineStep(1, 'done');
      setPipelineStep(2, payload.cnn?.status === 'completed' ? 'done' : 'idle');
      setPipelineStep(5, 'done');
      set(statusBadge, 'Complete');
      location.href = '/result_page_batch_td_2041.html?id=' + payload.id;
    } catch (err) {
      showError(err.message);
      runBtn.disabled = false;
      set(statusBadge, 'Error');
    }
  };
}

/* -------------------------------------------------------------------------- */
/* Result Detail Page                                                         */
/* -------------------------------------------------------------------------- */
if (page.includes('result_page')) {
  const id = new URLSearchParams(location.search).get('id');
  const url = id ? `/api/predictions/${encodeURIComponent(id)}` : '/api/predictions';

  fetch(url)
    .then(async res => {
      if (!res.ok) return null;
      const data = await res.json();
      return Array.isArray(data) ? data[0] : data;
    })
    .then(r => {
      if (!r) return location.replace('/upload_capture.html');

      document.title = `Result Page — Batch ${r.batch} | DaalCheck`;
      const names = Object.keys(r.counts || {});
      const head = $('main section');
      const meta = $$('span:not([aria-hidden])', head.firstElementChild);
      set(meta[0], `Batch ${r.batch}`);
      set(meta[1], r.date);
      set(meta[2], r.weight != null ? `${r.weight} g sample` : 'Weight not given');
      set($('h1', head), r.supplier);
      set($('[role=status] span', head), 'Adulteration not tested');

      // YOLOv8 Detection Preview Card
      const pic = card('Grain Detection');
      const img = $('img', pic);
      const svg = $('#grain-overlay-svg');
      const toggleAnnotatedBtn = $('#btn-toggle-annotated');
      const overlayToggle = $('#overlay-toggle');
      let showingAnnotated = false;

      const syncPreview = () => {
        if (showingAnnotated && r.annotated_image) {
          img.src = r.annotated_image;
          svg.classList.add('opacity-0');
          if (overlayToggle) overlayToggle.disabled = true;
          if (toggleAnnotatedBtn) $('span', toggleAnnotatedBtn).textContent = 'Original + SVG';
        } else {
          img.src = r.image;
          svg.classList.toggle('opacity-0', overlayToggle ? !overlayToggle.checked : false);
          if (overlayToggle) overlayToggle.disabled = false;
          if (toggleAnnotatedBtn) $('span', toggleAnnotatedBtn).textContent = 'Annotated View';
        }
      };

      if (toggleAnnotatedBtn) {
        if (!r.annotated_image) toggleAnnotatedBtn.classList.add('hidden');
        toggleAnnotatedBtn.onclick = () => {
          showingAnnotated = !showingAnnotated;
          syncPreview();
        };
      }
      syncPreview();

      const avgConfText = r.yolov8?.avg_confidence != null
        ? ` · Avg confidence ${(r.yolov8.avg_confidence * 100).toFixed(1)}%`
        : '';
      set($('p', pic), `${r.total} grains detected by YOLOv8 (${r.yolov8?.model_name || 'best.pt'})${avgConfText}`);

      svg.setAttribute('viewBox', `0 0 ${r.width} ${r.height}`);
      svg.setAttribute('preserveAspectRatio', 'xMidYMid ' + (getComputedStyle(img).objectFit === 'contain' ? 'meet' : 'slice'));
      svg.replaceChildren(
        ...(r.boxes || []).map(({ c, b, conf }) => {
          const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
          const stroke = classColor(c, names);
          const attrs = {
            x: b[0],
            y: b[1],
            width: Math.max(1, b[2] - b[0]),
            height: Math.max(1, b[3] - b[1]),
            fill: 'none',
            stroke,
            'stroke-width': Math.max(1.5, r.width / 300),
          };
          for (const k in attrs) rect.setAttribute(k, attrs[k]);
          const title = document.createElementNS('http://www.w3.org/2000/svg', 'title');
          title.textContent = conf != null ? `${c} (${(conf * 100).toFixed(1)}%)` : c;
          rect.append(title);
          return rect;
        })
      );

      fillContainer(pic.lastElementChild, names, (node, clsName) => {
        const [dot, label] = node.children;
        dot.style.background = classColor(clsName, names);
        set(label, clsName);
      });

      // Quality Score Card
      const qCard = $$('main article')[1];
      const ring = $$('circle', qCard)[1];
      const gStyle = gradeStyle(r.grade);
      const scoreVal = r.score ?? 0;
      set(tok('display-lg', qCard)[0], r.score != null ? r.score : '—');
      if (ring) {
        const circ = 2 * Math.PI * ring.getAttribute('r');
        ring.setAttribute('stroke', gStyle.stroke);
        ring.setAttribute('stroke-dasharray', circ);
        ring.setAttribute('stroke-dashoffset', circ * (1 - scoreVal / 100));
      }
      const gradeBadge = $('[role=status]', qCard);
      if (gradeBadge) {
        gradeBadge.className = `inline-flex items-center gap-2 px-4 py-1.5 rounded-full ${gStyle.badge}`;
        set($('span', gradeBadge), `${r.grade} Grade`);
      }
      set($('p', qCard), r.assessment?.basis || 'Score is the percentage of good grains detected by YOLOv8.');
      const sumTokens = tok('mono-lg', qCard);
      set(sumTokens[0], r.assessment?.good_percentage != null ? `${r.assessment.good_percentage}%` : '—');
      set(sumTokens[1], r.assessment?.defect_percentage != null ? `${r.assessment.defect_percentage}%` : '—');
      set(sumTokens[2], r.yolov8?.avg_confidence != null ? `${(r.yolov8.avg_confidence * 100).toFixed(1)}%` : 'N/A');
      const thirdLabel = sumTokens[2]?.previousElementSibling;
      if (thirdLabel) thirdLabel.textContent = 'Avg Conf';

      // Grain Condition Breakdown (YOLOv8)
      const gCard = card('Grain Condition');
      set(
        $('p', gCard),
        `YOLOv8 detection across ${names.length} categories found (${r.yolov8?.model_name || 'best.pt'})`
      );
      set(tok('mono-md', $('header', gCard))[0], `${r.total} grains`);
      drawDonut($('svg', gCard), names.map(c => [r.total ? r.counts[c] / r.total : 0, classColor(c, names)]));
      set(tok('headline-md', gCard)[0], r.assessment?.good_percentage != null ? `${r.assessment.good_percentage}%` : '0%');
      const legend = tok('body-md', gCard)[0]?.closest('div').parentElement.parentElement;
      fillContainer(legend, names, (node, clsName) => {
        const spans = $$('span', node);
        spans[0].style.background = classColor(clsName, names);
        set(spans[1], clsName);
        set(spans[2], pct(r.counts[clsName], r.total));
      });
      fillContainer($('tbody', gCard), names, (node, clsName) => {
        const spans = $$('span', node);
        const clsConf = r.yolov8?.class_avg_confidence?.[clsName];
        set(spans[0], clsConf != null ? `${clsName} (${(clsConf * 100).toFixed(0)}% conf)` : clsName);
        set(spans[1], r.counts[clsName]);
        set(spans[2], pct(r.counts[clsName], r.total));
      });

      // Independent CNN Classification Card
      const cnnCard = $('#cnn-classification-card');
      if (cnnCard && r.cnn) {
        const modeBadge = $('#cnn-mode-badge');
        const summaryBox = $('#cnn-predicted-summary');
        const probList = $('#cnn-probabilities-list');
        const metaNote = $('#cnn-meta-note');

        if (r.cnn.status === 'completed') {
          set(modeBadge, r.cnn.is_multilabel ? 'Multi-label' : 'Single-label');
          modeBadge.className = 'inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-success-container text-on-success-container font-label text-label-md uppercase';
          const predText = (r.cnn.predicted_classes || []).length
            ? r.cnn.predicted_classes.join(', ')
            : `None >= ${((r.cnn.threshold ?? 0.5) * 100).toFixed(0)}%`;
          set($$('span', summaryBox)[1], predText);

          probList.replaceChildren(
            ...(r.cnn.scores || []).map(item => {
              const row = document.createElement('div');
              row.className = 'flex flex-col gap-1';
              const pctVal = (item.probability * 100).toFixed(1);
              row.innerHTML = `
                <div class="flex items-center justify-between text-body-sm">
                  <span class="font-body text-on-surface ${item.is_positive ? 'font-semibold text-primary' : ''}">${item.class_name}${item.is_positive ? ' ✓' : ''}</span>
                  <span class="font-mono tabular-nums text-on-surface">${pctVal}%</span>
                </div>
                <div class="w-full h-2 rounded-full bg-surface-container overflow-hidden">
                  <div class="h-full rounded-full ${item.is_positive ? 'bg-primary' : 'bg-outline-strong'}" style="width: ${Math.min(100, Math.max(0, item.probability * 100))}%"></div>
                </div>
              `;
              return row;
            })
          );
          set(
            metaNote,
            `Model: ${r.cnn.model_name || 'CNN'} · Threshold: ${r.cnn.threshold != null ? (r.cnn.threshold * 100).toFixed(0) + '%' : 'N/A'}`
          );
        } else {
          set(modeBadge, 'Not Configured');
          modeBadge.className = 'inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-warning-container text-on-warning-container font-label text-label-md uppercase';
          set($$('span', summaryBox)[1], 'Unavailable');
          probList.replaceChildren();
          set(metaNote, r.cnn.error_detail || 'CNN classification model and specification are not configured.');
        }
      }

      replaceCardBodyWithNote(card('Foreign Matter'), 'Not tested. YOLOv8 is trained on the 6 Toor Dal grain/defect classes.');
      replaceCardBodyWithNote(card('Adulteration'), 'Not tested. Photographic inspection cannot confirm synthetic surface dyes.');

      const defectDetails = names
        .filter(c => !/^good/i.test(c))
        .map(c => `${c}: ${r.counts[c]} (${pct(r.counts[c], r.total)})`);
      const cnnLine = r.cnn?.status === 'completed'
        ? ` CNN output: ${(r.cnn.predicted_classes || []).join(', ') || 'below threshold'}.`
        : '';
      replaceCardBodyWithNote(
        card('Why'),
        `${r.assessment?.good_percentage ?? 0}% of ${r.total} detected grains are Good Toor Dal (${r.grade} Grade). ` +
          (defectDetails.length ? `Defects: ${defectDetails.join(', ')}.` : 'No defective grains detected.') +
          cnnLine
      );

      // Action Bar Buttons
      $('#btn-download').onclick = () => {
        window.print();
        showToast(`Print / PDF dialog opened for Batch ${r.batch}`);
      };
      $('#btn-share').onclick = async () => {
        const shareUrl = `${location.origin}${location.pathname}?id=${r.id}`;
        try {
          await navigator.clipboard.writeText(shareUrl);
          showToast('Shareable inspection link copied');
        } catch (_) {
          showToast(shareUrl);
        }
      };
      const saveBtn = $('#btn-save');
      if (saveBtn) {
        saveBtn.onclick = () => {
          const blob = new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' });
          const a = document.createElement('a');
          a.href = URL.createObjectURL(blob);
          a.download = `${r.batch || 'prediction'}_report.json`;
          a.click();
          showToast(`Exported ${r.batch} JSON report`);
        };
      }
      const delBtn = $('#btn-delete-record');
      if (delBtn) {
        delBtn.onclick = async () => {
          if (!confirm(`Delete inspection record for Batch ${r.batch}?`)) return;
          const res = await fetch(`/api/predictions/${r.id}`, { method: 'DELETE' });
          if (res.ok) {
            location.href = '/history.html';
          } else {
            showToast('Failed to delete record.');
          }
        };
      }
      $('#btn-another').onclick = () => {
        location.href = '/upload_capture.html';
      };
    });
}

/* -------------------------------------------------------------------------- */
/* History Page                                                               */
/* -------------------------------------------------------------------------- */
if (page.includes('history')) {
  const body = $('#history-tbody');
  const search = $('#history-search');
  const gradeFilter = $('#grade-filter');
  const supplierFilter = $('#supplier-filter');
  const footer = $$('main button').find(b => b.textContent.trim() === 'Next')?.parentElement.parentElement;
  const template = body.firstElementChild.cloneNode(true);
  const PAGE_SIZE = 10;
  let currentPage = 1;
  let allRecords = [];

  const renderPagination = (totalCount, totalPages, startIdx, endIdx) => {
    if (!footer) return;
    const countSpan = $('span', footer);
    set(
      countSpan,
      totalCount === 0
        ? 'Showing 0 inspections'
        : `Showing ${startIdx + 1}–${endIdx} of ${totalCount} inspections`
    );
    const btnGroup = footer.lastElementChild;
    const btns = [];
    const makeBtn = (label, disabled, active, onClick) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.textContent = label;
      btn.disabled = disabled;
      btn.className = active
        ? 'px-3 py-1.5 rounded bg-primary text-on-primary font-label text-label-md'
        : disabled
        ? 'px-3 py-1.5 rounded border border-outline bg-surface-container text-on-surface-muted font-label text-label-md cursor-not-allowed'
        : 'px-3 py-1.5 rounded border border-outline bg-surface-card text-on-surface font-label text-label-md hover:bg-surface-container';
      if (!disabled) btn.onclick = onClick;
      return btn;
    };

    btns.push(makeBtn('Previous', currentPage <= 1, false, () => { currentPage--; draw(); }));
    for (let p = 1; p <= Math.max(1, totalPages); p++) {
      btns.push(makeBtn(String(p), false, p === currentPage, () => { currentPage = p; draw(); }));
    }
    btns.push(makeBtn('Next', currentPage >= totalPages, false, () => { currentPage++; draw(); }));
    btnGroup.replaceChildren(...btns);
  };

  const draw = () => {
    const q = (search?.value || '').trim().toLowerCase();
    const g = gradeFilter?.value || 'all';
    const s = supplierFilter?.value || 'all';

    const filtered = allRecords.filter(r => {
      const matchQ = !q || `${r.batch} ${r.supplier} ${r.original_filename}`.toLowerCase().includes(q);
      const matchG = g === 'all' || r.grade === g;
      const matchS = s === 'all' || r.supplier === s;
      return matchQ && matchG && matchS;
    });

    const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
    if (currentPage > totalPages) currentPage = totalPages;
    const startIdx = (currentPage - 1) * PAGE_SIZE;
    const pageRows = filtered.slice(startIdx, startIdx + PAGE_SIZE);
    const endIdx = startIdx + pageRows.length;

    if (!pageRows.length) {
      const emptyTr = document.createElement('tr');
      emptyTr.innerHTML = `<td colspan="7" class="py-10 px-4 text-center font-body text-body-md text-on-surface-muted">No matching inspections found. Upload a Toor Dal sample on the Analyse page to get started.</td>`;
      body.replaceChildren(emptyTr);
      renderPagination(0, 1, 0, 0);
      return;
    }

    body.replaceChildren(
      ...pageRows.map(r => {
        const tr = template.cloneNode(true);
        const tds = $$('td', tr);
        const vals = [
          r.date,
          r.batch,
          r.supplier,
          r.grade,
          r.score != null ? r.score : '—',
          defectPct(r).toFixed(1) + '%',
        ];
        vals.forEach((v, idx) => {
          let el = tds[idx];
          while (el.firstElementChild && el.firstElementChild.tagName !== 'I') el = el.firstElementChild;
          set(el, v);
          if (idx === 3) {
            el.className = `inline-flex items-center px-2.5 py-0.5 rounded-full font-label text-label-md ${gradeStyle(r.grade).badge}`;
          }
        });

        const delBtn = $('.btn-delete-row', tds[6]);
        if (delBtn) {
          delBtn.onclick = async e => {
            e.stopPropagation();
            if (!confirm(`Delete Batch ${r.batch}?`)) return;
            const res = await fetch(`/api/predictions/${r.id}`, { method: 'DELETE' });
            if (res.ok) {
              allRecords = allRecords.filter(item => item.id !== r.id);
              populateSupplierOptions(supplierFilter, allRecords.map(x => x.supplier), 'all');
              draw();
            }
          };
        }

        tr.onclick = () => {
          location.href = '/result_page_batch_td_2041.html?id=' + r.id;
        };
        return tr;
      })
    );

    renderPagination(filtered.length, totalPages, startIdx, endIdx);
  };

  fetch('/api/predictions')
    .then(r => r.json())
    .then(data => {
      allRecords = Array.isArray(data) ? data : [];
      populateSupplierOptions(supplierFilter, allRecords.map(x => x.supplier), 'all');
      draw();
    });

  search?.addEventListener('input', () => { currentPage = 1; draw(); });
  gradeFilter?.addEventListener('change', () => { currentPage = 1; draw(); });
  supplierFilter?.addEventListener('change', () => { currentPage = 1; draw(); });
  $('#btn-export-csv').onclick = () => { location.href = '/api/export'; };
}

/* -------------------------------------------------------------------------- */
/* Analytics Dashboard Page                                                   */
/* -------------------------------------------------------------------------- */
if (page.includes('analytics')) {
  const [periodSelect, supplierSelect] = $$('main select');
  const alertSection = $$('main section').find(s => s.textContent.includes('Repeat Issue Alert'));

  const loadSuppliers = async () => {
    const all = await fetch('/api/predictions').then(r => r.json());
    populateSupplierOptions(supplierSelect, all.map(r => r.supplier), 'All Suppliers');
  };

  const drawDashboard = async () => {
    const params = new URLSearchParams();
    if (periodSelect.selectedIndex === 0) params.set('days', '30');
    else if (periodSelect.selectedIndex === 1) params.set('days', '90');
    else params.set('ytd', 'true');
    if (supplierSelect.value && supplierSelect.value !== 'All Suppliers') {
      params.set('supplier', supplierSelect.value);
    }

    const d = await fetch(`/api/dashboard?${params.toString()}`).then(r => r.json());
    const kpiCards = $$('main article').slice(0, 4);
    const meanDisplay = d.avg_quality_score != null ? d.avg_quality_score.toFixed(1) : '—';
    const values = [
      [d.total_samples, 'In selected period'],
      [meanDisplay, d.total_samples ? 'Out of 100' : 'No samples yet'],
      [d.premium_percentage.toFixed(1) + '%', `${d.premium_count} of ${d.total_samples} batches`],
      ['N/A', 'Not tested'],
    ];
    kpiCards.forEach((a, i) => {
      set(tok('headline-lg', a)[0], values[i][0]);
      set(tok('body-sm', a)[0], values[i][1]);
    });

    if (alertSection) {
      if (d.repeat_issue_alerts && d.repeat_issue_alerts.length) {
        const topAlert = d.repeat_issue_alerts[0];
        alertSection.style.display = '';
        set(tok('title-md', alertSection)[0], `Repeat Issue Alert: ${topAlert.supplier}`);
        set(
          tok('body-md', alertSection)[0],
          `${topAlert.low_batches} of ${topAlert.total_batches} batches graded Low (avg score ${topAlert.avg_score}).`
        );
      } else {
        alertSection.style.display = 'none';
      }
    }

    // Trend Chart
    const trendCard = card('Quality Score Trend');
    const trendSvg = $('svg', trendCard);
    const trendPts = d.trend || [];
    set($('header > span', trendCard), `Avg ${meanDisplay}`);
    set($('p', trendCard), 'Score of the latest 20 batches in selected period (0–100)');
    trendSvg.setAttribute('viewBox', '0 0 400 120');
    if (trendPts.length) {
      const coords = trendPts.map((pt, idx) => {
        const x = trendPts.length > 1 ? 15 + (idx * 370) / (trendPts.length - 1) : 200;
        const y = 105 - Math.min(100, Math.max(0, pt.score));
        return { x, y, pt };
      });
      trendSvg.innerHTML =
        `<line x1="10" y1="105" x2="390" y2="105" stroke="#E2E3DE" />` +
        `<polyline fill="none" stroke="#1B5E20" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" points="${coords
          .map(c => `${c.x},${c.y}`)
          .join(' ')}" />` +
        coords
          .map(
            c =>
              `<circle cx="${c.x}" cy="${c.y}" r="4" fill="#1B5E20"><title>${c.pt.batch} (${c.pt.date}): ${c.pt.score}</title></circle>`
          )
          .join('');
    } else {
      trendSvg.innerHTML = `<text x="200" y="65" text-anchor="middle" fill="#5D5F5B" font-size="13">No inspection data in selected period</text>`;
    }

    // Grade Distribution Donut
    const gradeCard = card('Grade Distribution');
    const gradeCounts = [d.premium_count, d.standard_count, d.low_count];
    const gradePcts = [d.premium_percentage, d.standard_percentage, d.low_percentage];
    drawDonut(
      $('svg', gradeCard),
      gradeCounts.map((cnt, i) => [d.total_samples ? cnt / d.total_samples : 0, ['#2E7D32', '#F9A825', '#C62828'][i]])
    );
    set(tok('headline-md', gradeCard)[0], `${d.premium_percentage.toFixed(0)}%`);
    tok('mono-md', gradeCard).forEach((el, i) => set(el, `${gradePcts[i].toFixed(1)}%`));

    // Supplier Comparison Table
    const supCard = card('Supplier Comparison');
    const supBody = $('tbody', supCard);
    supBody.dataset.tpl ||= supBody.firstElementChild.outerHTML;
    if (!d.suppliers.length) {
      supBody.innerHTML = `<tr><td colspan="4" class="py-6 px-4 text-center font-body text-body-md text-on-surface-muted">No supplier records in selected period.</td></tr>`;
    } else {
      supBody.innerHTML = '';
      d.suppliers.forEach(row => {
        supBody.insertAdjacentHTML('beforeend', supBody.dataset.tpl);
        const tds = $$('td', supBody.lastElementChild);
        set(tds[0], row.supplier);
        set(tds[1], row.avg_score.toFixed(1));
        set(tds[2], row.defect_pct.toFixed(1) + '%');
        set(tds[3], row.low_count);
      });
    }

    // Top Defects Breakdown
    const defCard = card('Top Defects');
    set($('p', defCard), `Share of all detected grains across ${d.total_samples} inspections`);
    const listBox = defCard.lastElementChild;
    listBox.dataset.tpl ||= listBox.firstElementChild.outerHTML;
    if (!d.top_defects.length) {
      listBox.innerHTML = `<p class="font-body text-body-md text-on-surface-muted">No defective grains recorded yet.</p>`;
    } else {
      listBox.innerHTML = '';
      d.top_defects.forEach(item => {
        listBox.insertAdjacentHTML('beforeend', listBox.dataset.tpl);
        const row = listBox.lastElementChild;
        const spans = $$('span', row);
        set(spans[0], item.class_name);
        set(spans[1], item.percentage.toFixed(1) + '%');
        const bar = row.lastElementChild.firstElementChild;
        bar.style.width = `${Math.min(100, item.percentage)}%`;
        bar.style.backgroundColor = classColor(item.class_name);
      });
    }
  };

  loadSuppliers().then(drawDashboard);
  periodSelect.onchange = drawDashboard;
  supplierSelect.onchange = drawDashboard;
}
