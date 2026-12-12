/**
 * result.js — Loads a real batch inspection from /api/batches/<id> and renders
 * aligned bounding boxes, legend, score gauge, donut chart, breakdown table, and actions.
 */

(function () {
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const FALLBACK_PALETTE = ['#F4B400', '#0288D1', '#7B1FA2', '#5D5F5B', '#6D4C41', '#00897B'];

  function getClassColor(clsName, index) {
    const lower = String(clsName || '').trim().toLowerCase();
    if (lower.startsWith('good')) return '#2E7D32';
    if (lower.includes('live')) return '#93000A';
    if (lower.includes('infest')) return '#C62828';
    if (lower.includes('fung')) return '#7B1FA2';
    if (lower.includes('discol')) return '#BA8800';
    if (lower.includes('broken')) return '#F9A825';
    return FALLBACK_PALETTE[index % FALLBACK_PALETTE.length];
  }

  function formatDisplayDate(isoDate) {
    if (!isoDate) return '—';
    const parts = String(isoDate).split('-');
    if (parts.length !== 3) return isoDate;
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const y = parts[0];
    const m = parseInt(parts[1], 10);
    const d = parts[2];
    if (m >= 1 && m <= 12) {
      return `${d} ${months[m - 1]} ${y}`;
    }
    return isoDate;
  }

  let toastTimer = null;
  function showToast(message) {
    const toast = document.getElementById('action-toast');
    const toastText = document.getElementById('action-toast-text');
    if (!toast || !toastText) return;
    toastText.textContent = message;
    toast.classList.remove('hidden');
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      toast.classList.add('hidden');
    }, 3000);
  }

  function showEmptyState(title, message) {
    const emptyEl = document.getElementById('result-empty-state');
    const contentEl = document.getElementById('result-content');
    const emptyTitle = document.getElementById('result-empty-title');
    const emptyText = document.getElementById('result-empty-text');

    if (contentEl) contentEl.classList.add('hidden');
    if (emptyEl) emptyEl.classList.remove('hidden');
    if (emptyTitle && title) emptyTitle.textContent = title;
    if (emptyText && message) emptyText.textContent = message;
    if (window.lucide) window.lucide.createIcons();
  }

  function renderBatch(batch) {
    const esc = window.DaalCheck.escapeHtml;
    const contentEl = document.getElementById('result-content');
    const emptyEl = document.getElementById('result-empty-state');
    if (emptyEl) emptyEl.classList.add('hidden');
    if (contentEl) contentEl.classList.remove('hidden');

    // Header metadata
    document.title = `Batch ${batch.batch_number} — Inspection Result | DaalCheck`;
    document.getElementById('res-batch-number').textContent = `Batch ${batch.batch_number}`;
    document.getElementById('res-date').textContent = formatDisplayDate(batch.inspection_date);
    document.getElementById('res-weight').textContent =
      batch.weight !== null && batch.weight !== undefined ? `${batch.weight} g sample` : 'Weight not specified';
    document.getElementById('res-supplier').textContent = batch.supplier || 'Unspecified';

    // Grain detection image + aligned SVG bounding boxes
    const imgEl = document.getElementById('result-image');
    const svgEl = document.getElementById('grain-overlay-svg');
    const width = Number(batch.width) || 1;
    const height = Number(batch.height) || 1;

    if (imgEl) {
      imgEl.src = batch.image_path;
      imgEl.alt = `Uploaded Toor Daal sample for batch ${batch.batch_number}`;
    }

    const counts = batch.counts || {};
    const classNames = Object.keys(counts);
    const colorMap = {};
    classNames.forEach((clsName, idx) => {
      colorMap[clsName] = getClassColor(clsName, idx);
    });

    if (svgEl) {
      svgEl.setAttribute('viewBox', `0 0 ${width} ${height}`);
      svgEl.innerHTML = '';
      const strokeW = Math.max(1.8, Math.min(width, height) * 0.0032);
      const boxes = Array.isArray(batch.boxes) ? batch.boxes : [];

      boxes.forEach((box) => {
        const x1 = Number(box.x1) || 0;
        const y1 = Number(box.y1) || 0;
        const x2 = Number(box.x2) || 0;
        const y2 = Number(box.y2) || 0;
        const w = Math.max(1, x2 - x1);
        const h = Math.max(1, y2 - y1);
        const cls = box.class || 'Unknown';
        const color = colorMap[cls] || getClassColor(cls, 0);
        const isGood = cls.trim().toLowerCase().startsWith('good');
        const confPct = box.confidence ? ` (${Math.round(Number(box.confidence) * 100)}%)` : '';

        const rect = document.createElementNS(SVG_NS, 'rect');
        rect.setAttribute('x', String(x1));
        rect.setAttribute('y', String(y1));
        rect.setAttribute('width', String(w));
        rect.setAttribute('height', String(h));
        rect.setAttribute('rx', '3');
        rect.setAttribute('data-class', cls);
        rect.setAttribute('fill', isGood ? 'none' : `${color}24`);
        rect.setAttribute('stroke', color);
        rect.setAttribute('stroke-width', String(strokeW));
        rect.style.pointerEvents = 'auto';

        const title = document.createElementNS(SVG_NS, 'title');
        title.textContent = `${cls}${confPct}`;
        rect.appendChild(title);
        svgEl.appendChild(rect);
      });
    }

    const total = Number(batch.total) || 0;
    document.getElementById('res-grain-subtitle').textContent = `${total} grains detected and classified`;
    document.getElementById('res-total-grains').textContent = `${total} grains`;
    document.getElementById('res-class-subtitle').textContent = `YOLOv8 classification across ${classNames.length} classes`;

    // Interactive Legend (click a class pill to isolate/highlight its bounding boxes)
    const legendEl = document.getElementById('result-legend');
    let activeFilterClass = null;
    if (legendEl) {
      legendEl.innerHTML = classNames
        .map((clsName) => {
          const color = colorMap[clsName];
          return `
            <button type="button" data-filter-class="${esc(clsName)}" title="Click to highlight only ${esc(clsName)} boxes" class="inline-flex items-center gap-2 px-2 py-0.5 rounded-full border border-transparent hover:bg-surface-container transition-colors cursor-pointer">
              <span class="inline-block w-2.5 h-2.5 rounded-full" style="background-color: ${color};"></span>
              <span class="font-label text-label-md text-on-surface-container">${esc(clsName)} (${counts[clsName]})</span>
            </button>
          `;
        })
        .join('');

      legendEl.querySelectorAll('button[data-filter-class]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const clicked = btn.getAttribute('data-filter-class');
          activeFilterClass = activeFilterClass === clicked ? null : clicked;

          legendEl.querySelectorAll('button[data-filter-class]').forEach((other) => {
            const c = other.getAttribute('data-filter-class');
            const isSelected = activeFilterClass === c;
            other.classList.toggle('bg-surface-container', isSelected);
            other.classList.toggle('border-outline-strong', isSelected);
            other.classList.toggle('opacity-50', Boolean(activeFilterClass && !isSelected));
          });

          if (svgEl) {
            svgEl.querySelectorAll('rect[data-class]').forEach((r) => {
              const rc = r.getAttribute('data-class');
              r.style.opacity = !activeFilterClass || rc === activeFilterClass ? '1' : '0.08';
            });
          }
        });
      });
    }

    // Score gauge
    const score = Number(batch.score) || 0;
    const grade = batch.grade || 'Low';
    const goodPct = batch.good_pct !== undefined ? batch.good_pct : score;
    const defectPct = batch.defect_pct !== undefined ? batch.defect_pct : 100 - score;

    const circumference = 2 * Math.PI * 66; // 414.69
    const offset = circumference * (1 - Math.max(0, Math.min(100, score)) / 100);
    const gaugeCircle = document.getElementById('gauge-circle');
    if (gaugeCircle) {
      gaugeCircle.setAttribute('stroke-dashoffset', offset.toFixed(2));
      if (grade === 'Premium') gaugeCircle.setAttribute('stroke', '#2E7D32');
      else if (grade === 'Standard') gaugeCircle.setAttribute('stroke', '#F9A825');
      else gaugeCircle.setAttribute('stroke', '#C62828');
    }

    document.getElementById('res-score').textContent = String(score);
    const badgeEl = document.getElementById('res-grade-badge');
    const gradeLabelEl = document.getElementById('res-grade-label');
    const gradeNoteEl = document.getElementById('res-grade-note');

    if (gradeLabelEl) gradeLabelEl.textContent = `${grade} Grade`;
    if (badgeEl) {
      badgeEl.className = 'inline-flex items-center gap-2 px-4 py-1.5 rounded-full';
      if (grade === 'Premium') {
        badgeEl.classList.add('bg-success-container', 'text-on-success-container');
      } else if (grade === 'Standard') {
        badgeEl.classList.add('bg-warning-container', 'text-on-warning-container');
      } else {
        badgeEl.classList.add('bg-danger-container', 'text-on-danger-container');
      }
    }

    if (gradeNoteEl) {
      if (grade === 'Premium') {
        gradeNoteEl.textContent = 'Meets demo Premium threshold (90+ score).';
      } else if (grade === 'Standard') {
        gradeNoteEl.textContent = `Meets demo Standard threshold (70–89). ${90 - score} points below Premium (90+).`;
      } else {
        gradeNoteEl.textContent = 'Below demo Standard threshold (< 70). Review grain defects below.';
      }
    }

    document.getElementById('res-good-pct').textContent = `${goodPct}%`;
    document.getElementById('res-defect-pct').textContent = `${defectPct}%`;
    document.getElementById('res-impurities').textContent = 'Not tested';

    // Donut chart + Legend + Table
    const donutSvg = document.getElementById('res-donut-svg');
    const donutLegend = document.getElementById('res-donut-legend');
    const tbody = document.getElementById('res-breakdown-tbody');

    const donutCircumference = 2 * Math.PI * 54; // 339.29
    let accumulated = 0;

    if (donutSvg) donutSvg.innerHTML = '';
    if (donutLegend) donutLegend.innerHTML = '';
    if (tbody) tbody.innerHTML = '';

    // Sort classes: Good class first, then largest count first
    const sortedClasses = [...classNames].sort((a, b) => {
      const aGood = a.trim().toLowerCase().startsWith('good');
      const bGood = b.trim().toLowerCase().startsWith('good');
      if (aGood && !bGood) return -1;
      if (!aGood && bGood) return 1;
      return (counts[b] || 0) - (counts[a] || 0);
    });

    sortedClasses.forEach((clsName) => {
      const cnt = Number(counts[clsName]) || 0;
      const pct = total > 0 ? (cnt / total) * 100 : 0;
      const pctText = `${pct.toFixed(1)}%`;
      const color = colorMap[clsName];

      if (donutSvg && cnt > 0 && total > 0) {
        const segLen = (cnt / total) * donutCircumference;
        const circle = document.createElementNS(SVG_NS, 'circle');
        circle.setAttribute('cx', '70');
        circle.setAttribute('cy', '70');
        circle.setAttribute('r', '54');
        circle.setAttribute('fill', 'none');
        circle.setAttribute('stroke', color);
        circle.setAttribute('stroke-width', '18');
        circle.setAttribute('stroke-dasharray', `${segLen.toFixed(2)} ${donutCircumference.toFixed(2)}`);
        circle.setAttribute('stroke-dashoffset', (-accumulated).toFixed(2));
        donutSvg.appendChild(circle);
        accumulated += segLen;
      }

      if (donutLegend) {
        const item = document.createElement('div');
        item.className = 'flex items-center justify-between gap-2';
        item.innerHTML = `
          <div class="flex items-center gap-2 min-w-0">
            <span class="w-2.5 h-2.5 rounded-full shrink-0" style="background-color: ${color};"></span>
            <span class="font-body text-body-md text-on-surface truncate">${esc(clsName)}</span>
          </div>
          <span class="font-mono text-mono-md text-on-surface tabular-nums shrink-0">${pctText}</span>
        `;
        donutLegend.appendChild(item);
      }

      if (tbody) {
        const isGood = clsName.trim().toLowerCase().startsWith('good');
        const shareClass = isGood ? 'text-success' : cnt > 0 ? 'text-on-surface' : 'text-on-surface-muted';
        const tr = document.createElement('tr');
        tr.innerHTML = `
          <td class="py-2.5 px-4 text-on-surface">
            <span class="font-body text-body-md">${esc(clsName)}</span>
          </td>
          <td class="py-2.5 px-4 text-right text-on-surface tabular-nums">
            <span class="font-mono text-mono-md">${cnt}</span>
          </td>
          <td class="py-2.5 px-4 text-right ${shareClass} tabular-nums">
            <span class="font-mono text-mono-md">${pctText}</span>
          </td>
        `;
        tbody.appendChild(tr);
      }
    });

    document.getElementById('res-donut-center-pct').textContent = `${goodPct}%`;
    document.getElementById('res-donut-center-label').textContent = batch.good_class || 'Good';

    // Sample Condition Classifier (CSV multi-label model)
    const clfBadge = document.getElementById('classifier-status-badge');
    const clfDetected = document.getElementById('classifier-detected-text');
    const clfBars = document.getElementById('classifier-bars-list');
    const clfData = batch.classifier_scores || {};
    const clfProbs = clfData.probabilities || null;

    if (clfProbs && Object.keys(clfProbs).length > 0) {
      const detected = Array.isArray(clfData.detected) ? clfData.detected : [];
      if (clfBadge) {
        clfBadge.textContent = detected.length > 0 ? `${detected.length} Active` : 'Checked';
        clfBadge.className = 'inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-primary-container text-on-primary-container font-label text-label-md uppercase';
      }
      if (clfDetected) {
        clfDetected.textContent = detected.length > 0 ? detected.join(', ') : 'None above 50%';
      }
      if (clfBars) {
        clfBars.innerHTML = Object.entries(clfProbs)
          .sort((a, b) => Number(b[1]) - Number(a[1]))
          .map(([label, pct]) => {
            const val = Math.max(0, Math.min(100, Number(pct) || 0));
            const isGood = label.toLowerCase().includes('good');
            const barColor = isGood ? '#2E7D32' : val >= 50 ? '#C62828' : '#F9A825';
            return `
              <div class="flex flex-col gap-1">
                <div class="flex items-center justify-between gap-2">
                  <span class="font-body text-body-sm text-on-surface">${esc(label)}</span>
                  <span class="font-mono text-mono-md text-on-surface tabular-nums">${val.toFixed(1)}%</span>
                </div>
                <div class="w-full h-2 rounded-full bg-surface-container overflow-hidden">
                  <div class="h-full rounded-full" style="width: ${val}%; background-color: ${barColor};"></div>
                </div>
              </div>
            `;
          })
          .join('');
      }
    } else {
      if (clfBadge) {
        clfBadge.textContent = 'Not tested';
        clfBadge.className = 'inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-surface-container text-on-surface-muted font-label text-label-md uppercase';
      }
      if (clfDetected) clfDetected.textContent = 'Not tested';
      if (clfBars) clfBars.innerHTML = '';
    }

    // Why this grade list
    const reasonsList = document.getElementById('res-reasons-list');
    if (reasonsList) {
      const reasons = Array.isArray(batch.reasons) ? batch.reasons : [];
      reasonsList.innerHTML = reasons
        .map((reason, idx) => {
          const isLast = idx === reasons.length - 1;
          const icon = isLast ? 'info' : idx === 0 && grade === 'Premium' ? 'check-circle-2' : 'info';
          const iconColor = isLast
            ? 'text-on-surface-muted'
            : idx === 0 && grade === 'Premium'
            ? 'text-success'
            : 'text-on-warning-container';
          return `
            <li class="flex items-start gap-2.5">
              <i data-lucide="${icon}" class="w-4 h-4 ${iconColor} shrink-0 mt-0.5" aria-hidden="true"></i>
              <span class="font-body text-body-md text-on-surface-container text-pretty">${esc(reason)}</span>
            </li>
          `;
        })
        .join('');
    }

    if (window.lucide) window.lucide.createIcons();
  }

  document.addEventListener('DOMContentLoaded', async () => {
    const overlayToggle = document.getElementById('overlay-toggle');
    const overlaySvg = document.getElementById('grain-overlay-svg');
    if (overlayToggle && overlaySvg) {
      overlayToggle.addEventListener('change', () => {
        overlaySvg.classList.toggle('opacity-0', !overlayToggle.checked);
      });
    }

    const btnDownload = document.getElementById('btn-download');
    if (btnDownload) {
      btnDownload.addEventListener('click', () => {
        window.print();
      });
    }

    const btnShare = document.getElementById('btn-share');
    if (btnShare) {
      btnShare.addEventListener('click', async () => {
        const shareUrl = window.location.href;
        try {
          if (navigator.clipboard && navigator.clipboard.writeText) {
            await navigator.clipboard.writeText(shareUrl);
          } else {
            const ta = document.createElement('textarea');
            ta.value = shareUrl;
            document.body.appendChild(ta);
            ta.select();
            document.execCommand('copy');
            document.body.removeChild(ta);
          }
          showToast('Local link copied to clipboard');
        } catch (_err) {
          showToast('Copy the URL from your browser address bar');
        }
      });
    }

    const btnSave = document.getElementById('btn-save');
    if (btnSave) {
      btnSave.addEventListener('click', () => {
        showToast('Already saved in Inspection History');
      });
    }

    // Load batch from ?id=... or latest saved batch
    const params = new URLSearchParams(window.location.search);
    const idParam = params.get('id');

    try {
      if (idParam) {
        const resp = await fetch(`/api/batches/${encodeURIComponent(idParam)}`);
        if (!resp.ok) {
          showEmptyState('Inspection batch not found', `No saved batch matched ID "${idParam}".`);
          return;
        }
        const batch = await resp.json();
        renderBatch(batch);
      } else {
        const listResp = await fetch('/api/batches?per_page=1&page=1');
        if (!listResp.ok) {
          showEmptyState('Could not load inspection', 'Unable to reach the local database.');
          return;
        }
        const listData = await listResp.json();
        if (!listData.items || listData.items.length === 0) {
          showEmptyState(
            'No inspections saved yet',
            'Upload a Toor Daal photo to generate your first grain quality report.'
          );
          return;
        }
        const latestId = listData.items[0].id;
        const resp = await fetch(`/api/batches/${encodeURIComponent(latestId)}`);
        if (!resp.ok) {
          showEmptyState('Inspection batch not found', 'Could not load the latest batch.');
          return;
        }
        const batch = await resp.json();
        renderBatch(batch);
      }
    } catch (_err) {
      showEmptyState('Connection error', 'Could not load inspection data from the server.');
    }
  });
})();
