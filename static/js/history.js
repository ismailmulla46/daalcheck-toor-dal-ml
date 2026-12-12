/**
 * history.js — Loads inspection history from GET /api/batches with live search,
 * grade/supplier filters, 10-per-page pagination, row navigation, and CSV export.
 */

(function () {
  const PER_PAGE = 10;
  let currentPage = 1;
  let searchTimer = null;

  function formatDisplayDate(isoDate) {
    if (!isoDate) return '—';
    const parts = String(isoDate).split('-');
    if (parts.length !== 3) return isoDate;
    const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const y = parts[0];
    const m = parseInt(parts[1], 10);
    const d = parts[2];
    if (m >= 1 && m <= 12) return `${d} ${months[m - 1]} ${y}`;
    return isoDate;
  }

  function gradeBadgeHtml(grade) {
    const safeGrade = window.DaalCheck.escapeHtml(grade || 'Low');
    let cls = 'bg-danger-container text-on-danger-container';
    if (grade === 'Premium') cls = 'bg-success-container text-on-success-container';
    else if (grade === 'Standard') cls = 'bg-warning-container text-on-warning-container';
    return `<span class="inline-flex items-center px-2.5 py-0.5 rounded-full ${cls} font-label text-label-md">${safeGrade}</span>`;
  }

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

  function renderPagination(total, page, totalPages, onPageChange) {
    const container = document.getElementById('history-pagination');
    const countEl = document.getElementById('history-count');
    if (!container || !countEl) return;

    if (total === 0) {
      countEl.textContent = 'Showing 0 inspections';
      container.innerHTML = '';
      return;
    }

    const start = (page - 1) * PER_PAGE + 1;
    const end = Math.min(total, page * PER_PAGE);
    countEl.textContent = `Showing ${start}–${end} of ${total} inspections`;

    const buttons = [];
    const prevDisabled = page <= 1;
    buttons.push(`
      <button type="button" data-page="${page - 1}" ${prevDisabled ? 'disabled' : ''}
        class="px-3 py-1.5 rounded border border-outline font-label text-label-md ${
          prevDisabled
            ? 'bg-surface-container text-on-surface-muted cursor-not-allowed'
            : 'bg-surface-card text-on-surface hover:bg-surface-container'
        }">Previous</button>
    `);

    for (let p = 1; p <= totalPages; p += 1) {
      if (totalPages > 7 && Math.abs(p - page) > 2 && p !== 1 && p !== totalPages) {
        continue;
      }
      const isCurrent = p === page;
      buttons.push(`
        <button type="button" data-page="${p}"
          class="px-3 py-1.5 rounded font-label text-label-md ${
            isCurrent
              ? 'bg-primary text-on-primary'
              : 'border border-outline bg-surface-card text-on-surface hover:bg-surface-container'
          }">${p}</button>
      `);
    }

    const nextDisabled = page >= totalPages;
    buttons.push(`
      <button type="button" data-page="${page + 1}" ${nextDisabled ? 'disabled' : ''}
        class="px-3 py-1.5 rounded border border-outline font-label text-label-md ${
          nextDisabled
            ? 'bg-surface-container text-on-surface-muted cursor-not-allowed'
            : 'bg-surface-card text-on-surface hover:bg-surface-container'
        }">Next</button>
    `);

    container.innerHTML = buttons.join('');
    container.querySelectorAll('button[data-page]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.disabled) return;
        const targetPage = parseInt(btn.getAttribute('data-page'), 10);
        if (!Number.isNaN(targetPage) && targetPage >= 1 && targetPage <= totalPages) {
          onPageChange(targetPage);
        }
      });
    });
  }

  document.addEventListener('DOMContentLoaded', () => {
    const searchInput = document.getElementById('history-search');
    const gradeSelect = document.getElementById('grade-filter');
    const supplierSelect = document.getElementById('supplier-filter');
    const tbody = document.getElementById('history-tbody');
    const emptyBox = document.getElementById('history-empty');
    const emptyTitle = document.getElementById('history-empty-title');
    const emptyText = document.getElementById('history-empty-text');
    const exportBtn = document.getElementById('btn-export-csv');

    // Allow linking from Dashboard alert with ?supplier=...
    const urlParams = new URLSearchParams(window.location.search);
    const initialSupplier = urlParams.get('supplier');

    function getFilters() {
      return {
        search: (searchInput?.value || '').trim(),
        grade: gradeSelect?.value || 'all',
        supplier: supplierSelect?.value || 'all',
      };
    }

    async function loadBatches(page) {
      currentPage = page;
      const { search, grade, supplier } = getFilters();
      const qs = new URLSearchParams({
        search,
        grade,
        supplier,
        page: String(currentPage),
        per_page: String(PER_PAGE),
      });

      try {
        const resp = await fetch(`/api/batches?${qs.toString()}`);
        if (!resp.ok) throw new Error('Failed to load history');
        const data = await resp.json();

        populateSuppliers(supplierSelect, data.suppliers);
        if (initialSupplier && supplierSelect && !supplierSelect.dataset.appliedInitial) {
          supplierSelect.dataset.appliedInitial = 'true';
          if ([...supplierSelect.options].some((o) => o.value === initialSupplier)) {
            supplierSelect.value = initialSupplier;
            loadBatches(1);
            return;
          }
        }

        const esc = window.DaalCheck.escapeHtml;
        const items = data.items || [];

        if (items.length === 0) {
          if (tbody) tbody.innerHTML = '';
          if (emptyBox) emptyBox.classList.remove('hidden');
          const hasFilter = search || grade !== 'all' || supplier !== 'all';
          if (emptyTitle) {
            emptyTitle.textContent = hasFilter ? 'No matching batches found' : 'No inspections recorded yet';
          }
          if (emptyText) {
            emptyText.textContent = hasFilter
              ? 'Try clearing your search or changing the grade or supplier filter.'
              : 'Analyse a Toor Daal photo to save your first batch inspection.';
          }
          renderPagination(0, 1, 1, loadBatches);
          if (window.lucide) window.lucide.createIcons();
          return;
        }

        if (emptyBox) emptyBox.classList.add('hidden');
        if (tbody) {
          tbody.innerHTML = items
            .map((b) => {
              const scoreClass = b.grade === 'Low' ? 'text-danger' : 'text-on-surface';
              const defectClass =
                b.grade === 'Premium'
                  ? 'text-success'
                  : b.grade === 'Low'
                  ? 'text-danger'
                  : 'text-on-surface';
              return `
                <tr data-id="${b.id}" tabindex="0" class="hover:bg-surface-container transition-colors duration-state-change cursor-pointer">
                  <td class="py-3.5 px-4 text-on-surface-muted tabular-nums">
                    <span class="font-body text-body-md">${esc(formatDisplayDate(b.inspection_date))}</span>
                  </td>
                  <td class="py-3.5 px-4 text-primary">
                    <span class="font-mono text-mono-md">${esc(b.batch_number)}</span>
                  </td>
                  <td class="py-3.5 px-4 text-on-surface">
                    <span class="font-body text-body-md">${esc(b.supplier)}</span>
                  </td>
                  <td class="py-3.5 px-4">${gradeBadgeHtml(b.grade)}</td>
                  <td class="py-3.5 px-4 text-right ${scoreClass} tabular-nums">
                    <span class="font-mono text-mono-md">${b.score}</span>
                  </td>
                  <td class="py-3.5 px-4 text-right ${defectClass} tabular-nums">
                    <span class="font-mono text-mono-md">${b.defect_pct}%</span>
                  </td>
                </tr>
              `;
            })
            .join('');

          tbody.querySelectorAll('tr[data-id]').forEach((row) => {
            const openRow = () => {
              const id = row.getAttribute('data-id');
              window.location.href = `/result?id=${encodeURIComponent(id)}`;
            };
            row.addEventListener('click', openRow);
            row.addEventListener('keydown', (evt) => {
              if (evt.key === 'Enter' || evt.key === ' ') {
                evt.preventDefault();
                openRow();
              }
            });
          });
        }

        renderPagination(data.total, data.page, data.total_pages, loadBatches);
      } catch (_err) {
        if (tbody) tbody.innerHTML = '';
        if (emptyBox) emptyBox.classList.remove('hidden');
        if (emptyTitle) emptyTitle.textContent = 'Could not load inspection history';
        if (emptyText) emptyText.textContent = 'Please check that the Flask server is running.';
        renderPagination(0, 1, 1, loadBatches);
      }
    }

    if (searchInput) {
      searchInput.addEventListener('input', () => {
        if (searchTimer) clearTimeout(searchTimer);
        searchTimer = setTimeout(() => loadBatches(1), 200);
      });
    }
    if (gradeSelect) {
      gradeSelect.addEventListener('change', () => loadBatches(1));
    }
    if (supplierSelect) {
      supplierSelect.addEventListener('change', () => loadBatches(1));
    }

    if (exportBtn) {
      exportBtn.addEventListener('click', () => {
        const { search, grade, supplier } = getFilters();
        const qs = new URLSearchParams({ search, grade, supplier });
        window.location.href = `/api/export.csv?${qs.toString()}`;
      });
    }

    loadBatches(1);
  });
})();
