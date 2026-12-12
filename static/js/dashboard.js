/**
 * dashboard.js — Loads real analytics from GET /api/stats and renders KPI cards,
 * repeat issue alerts, score trend line, grade donut, supplier table, and top defects.
 */

(function () {
  const SVG_NS = 'http://www.w3.org/2000/svg';

  function populateSuppliers(selectEl, suppliers) {
    if (!selectEl) return;
    const prev = selectEl.value || 'all';
    selectEl.innerHTML = '<option value="all">All Suppliers</option>';
    (suppliers || []).forEach((sup) => {
      const opt = document.createElement('option');
      opt.value = sup;
      opt.textContent = sup;
      selectEl.appendChild(opt);
    });
    if ([...selectEl.options].some((o) => o.value === prev)) {
      selectEl.value = prev;
    } else {
      selectEl.value = 'all';
    }
  }

  function shortDateLabel(isoDate) {
    if (!isoDate) return '';
    const parts = String(isoDate).split('-');
    if (parts.length !== 3) return isoDate;
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const m = parseInt(parts[1], 10);
    const d = parseInt(parts[2], 10);
    if (m >= 1 && m <= 12) return `${d} ${months[m - 1]}`;
    return isoDate;
  }

  function renderTrendChart(trend) {
    const svg = document.getElementById('trend-svg');
    const emptyEl = document.getElementById('trend-empty');
    if (!svg || !emptyEl) return;

    if (!trend || trend.length === 0) {
      svg.classList.add('hidden');
      emptyEl.classList.remove('hidden');
      return;
    }

    svg.classList.remove('hidden');
    emptyEl.classList.add('hidden');
    svg.innerHTML = '';

    // Gridlines for 100, 50, 0
    const y100 = 30;
    const y50 = 100;
    const y0 = 170;

    const gridLines = [
      { y: y100, label: '100', dashed: true },
      { y: y50, label: '50', dashed: true },
      { y: y0, label: '0', dashed: false },
    ];

    gridLines.forEach((g) => {
      const line = document.createElementNS(SVG_NS, 'line');
      line.setAttribute('x1', '40');
      line.setAttribute('y1', String(g.y));
      line.setAttribute('x2', '580');
      line.setAttribute('y2', String(g.y));
      line.setAttribute('stroke', g.dashed ? '#E2E3DE' : '#C6C7C2');
      if (g.dashed) line.setAttribute('stroke-dasharray', '4 4');
      svg.appendChild(line);

      const txt = document.createElementNS(SVG_NS, 'text');
      txt.setAttribute('x', '8');
      txt.setAttribute('y', String(g.y + 4));
      txt.setAttribute('fill', '#5D5F5B');
      txt.setAttribute('font-size', '11');
      txt.setAttribute('font-family', 'Source Code Pro, monospace');
      txt.textContent = g.label;
      svg.appendChild(txt);
    });

    const xLeft = 65;
    const xRight = 560;
    const n = trend.length;
    const points = trend.map((pt, idx) => {
      const x = n === 1 ? (xLeft + xRight) / 2 : xLeft + (idx * (xRight - xLeft)) / (n - 1);
      const clamped = Math.max(0, Math.min(100, Number(pt.avg_score) || 0));
      const y = y0 - (clamped / 100) * (y0 - y100);
      return { x, y, label: shortDateLabel(pt.date), score: clamped };
    });

    if (points.length >= 2) {
      const poly = document.createElementNS(SVG_NS, 'polyline');
      poly.setAttribute('fill', 'none');
      poly.setAttribute('stroke', '#1B5E20');
      poly.setAttribute('stroke-width', '3');
      poly.setAttribute('stroke-linecap', 'round');
      poly.setAttribute('stroke-linejoin', 'round');
      poly.setAttribute('points', points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' '));
      svg.appendChild(poly);
    }

    points.forEach((p, idx) => {
      const isLast = idx === points.length - 1;
      const circle = document.createElementNS(SVG_NS, 'circle');
      circle.setAttribute('cx', p.x.toFixed(1));
      circle.setAttribute('cy', p.y.toFixed(1));
      circle.setAttribute('r', isLast ? '5' : '4.5');
      circle.setAttribute('fill', isLast ? '#F4B400' : '#1B5E20');
      if (isLast) {
        circle.setAttribute('stroke', '#1B5E20');
        circle.setAttribute('stroke-width', '2');
      }
      svg.appendChild(circle);

      const xTxt = document.createElementNS(SVG_NS, 'text');
      xTxt.setAttribute('x', p.x.toFixed(1));
      xTxt.setAttribute('y', '190');
      xTxt.setAttribute('text-anchor', 'middle');
      xTxt.setAttribute('fill', isLast ? '#1A1C19' : '#5D5F5B');
      xTxt.setAttribute('font-size', '11');
      if (isLast) xTxt.setAttribute('font-weight', '600');
      xTxt.setAttribute('font-family', 'Instrument Sans, sans-serif');
      xTxt.textContent = p.label;
      svg.appendChild(xTxt);
    });
  }

  function renderGradeDonut(stats) {
    const svg = document.getElementById('grade-donut-svg');
    const centerPct = document.getElementById('grade-donut-center-pct');
    const centerLabel = document.getElementById('grade-donut-center-label');
    if (!svg) return;

    const circumference = 2 * Math.PI * 54; // 339.29
    svg.innerHTML = '';

    if (stats.total_batches === 0) {
      const bg = document.createElementNS(SVG_NS, 'circle');
      bg.setAttribute('cx', '70');
      bg.setAttribute('cy', '70');
      bg.setAttribute('r', '54');
      bg.setAttribute('fill', 'none');
      bg.setAttribute('stroke', '#E2E3DE');
      bg.setAttribute('stroke-width', '18');
      svg.appendChild(bg);
      if (centerPct) centerPct.textContent = '—';
      if (centerLabel) centerLabel.textContent = 'No data';
    } else {
      const segments = [
        { count: stats.premium_count, color: '#2E7D32' },
        { count: stats.standard_count, color: '#F9A825' },
        { count: stats.low_count, color: '#C62828' },
      ];
      let offset = 0;
      segments.forEach((seg) => {
        if (seg.count <= 0) return;
        const len = (seg.count / stats.total_batches) * circumference;
        const circle = document.createElementNS(SVG_NS, 'circle');
        circle.setAttribute('cx', '70');
        circle.setAttribute('cy', '70');
        circle.setAttribute('r', '54');
        circle.setAttribute('fill', 'none');
        circle.setAttribute('stroke', seg.color);
        circle.setAttribute('stroke-width', '18');
        circle.setAttribute('stroke-dasharray', `${len.toFixed(2)} ${circumference.toFixed(2)}`);
        circle.setAttribute('stroke-dashoffset', (-offset).toFixed(2));
        svg.appendChild(circle);
        offset += len;
      });

      if (centerPct) centerPct.textContent = `${Math.round(stats.premium_pct)}%`;
      if (centerLabel) centerLabel.textContent = 'Premium';
    }

    document.getElementById('grade-pct-premium').textContent = `${stats.premium_pct.toFixed(1)}%`;
    document.getElementById('grade-pct-standard').textContent = `${stats.standard_pct.toFixed(1)}%`;
    document.getElementById('grade-pct-low').textContent = `${stats.low_pct.toFixed(1)}%`;
  }

  function renderSuppliersTable(suppliers) {
    const tbody = document.getElementById('supplier-table-body');
    const emptyEl = document.getElementById('supplier-table-empty');
    const esc = window.DaalCheck.escapeHtml;
    if (!tbody || !emptyEl) return;

    if (!suppliers || suppliers.length === 0) {
      tbody.innerHTML = '';
      emptyEl.classList.remove('hidden');
      return;
    }

    emptyEl.classList.add('hidden');
    tbody.innerHTML = suppliers
      .map((s) => {
        const scoreCls =
          s.avg_score >= 90
            ? 'text-success'
            : s.avg_score >= 70
            ? 'text-on-warning-container'
            : 'text-danger';
        const defectCls = s.avg_defect_pct > 20 ? 'text-danger' : 'text-on-surface';
        const issueCls = s.repeat_issues > 0 ? 'text-danger' : 'text-on-surface-muted';
        return `
          <tr>
            <td class="py-3 px-4 font-body text-body-md text-on-surface">${esc(s.supplier)}</td>
            <td class="py-3 px-4 text-right font-mono text-mono-md ${scoreCls} tabular-nums">${s.avg_score}</td>
            <td class="py-3 px-4 text-right font-mono text-mono-md ${defectCls} tabular-nums">${s.avg_defect_pct}%</td>
            <td class="py-3 px-4 text-right font-mono text-mono-md ${issueCls} tabular-nums">${s.repeat_issues}</td>
          </tr>
        `;
      })
      .join('');
  }

  function renderTopDefects(topDefects, totalBatches) {
    const listEl = document.getElementById('top-defects-list');
    const emptyEl = document.getElementById('top-defects-empty');
    const subEl = document.getElementById('top-defects-subtitle');
    const esc = window.DaalCheck.escapeHtml;

    if (subEl) {
      subEl.textContent =
        totalBatches > 0
          ? `Average share across ${totalBatches} inspection${totalBatches === 1 ? '' : 's'}`
          : 'Average share across analysed inspections';
    }

    if (!listEl || !emptyEl) return;
    if (!topDefects || topDefects.length === 0) {
      listEl.innerHTML = '';
      emptyEl.classList.remove('hidden');
      return;
    }

    emptyEl.classList.add('hidden');
    const maxPct = Math.max(1, ...topDefects.map((d) => Number(d.pct) || 0));
    const barColors = ['#F9A825', '#F4B400', '#BA8800', '#C62828', '#7B1FA2'];

    listEl.innerHTML = topDefects
      .slice(0, 6)
      .map((d, idx) => {
        const widthPct = Math.min(100, Math.round((d.pct / maxPct) * 100));
        const color = barColors[idx % barColors.length];
        return `
          <div class="flex flex-col gap-1.5">
            <div class="flex items-center justify-between">
              <span class="font-body text-body-md text-on-surface">${esc(d.name)}</span>
              <span class="font-mono text-mono-md text-on-surface tabular-nums">${d.pct}%</span>
            </div>
            <div class="w-full h-2.5 rounded-full bg-surface-container overflow-hidden">
              <div class="h-full rounded-full" style="width: ${widthPct}%; background-color: ${color};"></div>
            </div>
          </div>
        `;
      })
      .join('');
  }

  function renderRepeatAlerts(alerts) {
    const banner = document.getElementById('repeat-alert-banner');
    const titleEl = document.getElementById('repeat-alert-title');
    const msgEl = document.getElementById('repeat-alert-message');
    const linkEl = document.getElementById('repeat-alert-link');
    if (!banner) return;

    if (!alerts || alerts.length === 0) {
      banner.classList.add('hidden');
      banner.classList.remove('flex');
      return;
    }

    const first = alerts[0];
    banner.classList.remove('hidden');
    banner.classList.add('flex');
    if (titleEl) titleEl.textContent = `Repeat Issue Alert: ${first.supplier}`;
    if (msgEl) msgEl.textContent = first.message;
    if (linkEl) linkEl.href = `/history?supplier=${encodeURIComponent(first.supplier)}`;
  }

  document.addEventListener('DOMContentLoaded', () => {
    const periodSelect = document.getElementById('period-filter');
    const supplierSelect = document.getElementById('dashboard-supplier-filter');

    async function loadStats() {
      const period = periodSelect?.value || '30d';
      const supplier = supplierSelect?.value || 'all';
      const qs = new URLSearchParams({ period, supplier });

      try {
        const resp = await fetch(`/api/stats?${qs.toString()}`);
        if (!resp.ok) throw new Error('Failed to load dashboard stats');
        const stats = await resp.json();

        populateSuppliers(supplierSelect, stats.suppliers_list);

        document.getElementById('kpi-total').textContent = String(stats.total_batches);
        document.getElementById('kpi-total-sub').textContent =
          stats.total_batches === 1 ? '1 inspection recorded' : `${stats.total_batches} inspections recorded`;

        document.getElementById('kpi-avg-score').textContent =
          stats.avg_score !== null && stats.avg_score !== undefined ? String(stats.avg_score) : '—';
        document.getElementById('kpi-avg-sub').textContent =
          stats.avg_score === null
            ? 'No batches yet'
            : stats.avg_score >= 90
            ? 'Premium average'
            : stats.avg_score >= 70
            ? 'Standard average'
            : 'Low average';

        document.getElementById('kpi-premium-pct').textContent =
          stats.total_batches > 0 ? `${stats.premium_pct.toFixed(1)}%` : '—';
        document.getElementById('kpi-premium-sub').textContent = `${stats.premium_count} of ${stats.total_batches} batches`;

        document.getElementById('kpi-adulteration').textContent = stats.adulteration || 'Not tested';
        document.getElementById('trend-avg-badge').textContent =
          stats.avg_score !== null && stats.avg_score !== undefined ? `Avg ${stats.avg_score}` : 'Avg —';

        renderRepeatAlerts(stats.repeat_alerts);
        renderTrendChart(stats.trend);
        renderGradeDonut(stats);
        renderSuppliersTable(stats.suppliers);
        renderTopDefects(stats.top_defects, stats.total_batches);
      } catch (_err) {
        renderRepeatAlerts([]);
        renderTrendChart([]);
        renderSuppliersTable([]);
        renderTopDefects([], 0);
      }
    }

    if (periodSelect) periodSelect.addEventListener('change', loadStats);
    if (supplierSelect) supplierSelect.addEventListener('change', loadStats);
    loadStats();
  });
})();
