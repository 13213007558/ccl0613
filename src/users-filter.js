// Users page filtering and search functionality

function initUsersFilter() {
  const table = document.getElementById('users-table');
  if (!table) return;

  const tbody = document.getElementById('users-tbody');
  const rows = Array.from(tbody.querySelectorAll('tr.user-row'));
  const totalRows = rows.length;

  const filterStatus = document.getElementById('filter-status');
  const filterCountry = document.getElementById('filter-country');
  const filterPosition = document.getElementById('filter-position');
  const searchInput = document.getElementById('users-search');
  const clearBtn = document.getElementById('clear-filters');
  const emptyRow = document.getElementById('empty-state-row');
  const emptyStateClear = document.getElementById('empty-state-clear');
  const resultsCount = document.getElementById('filter-results-count');
  const showingRange = document.getElementById('showing-range');
  const totalCount = document.getElementById('total-count');

  // Prevent the search form from submitting
  const searchForm = searchInput ? searchInput.closest('form') : null;
  if (searchForm) {
    searchForm.addEventListener('submit', function (e) {
      e.preventDefault();
    });
  }

  function applyFilters() {
    const statusVal = filterStatus ? filterStatus.value : '';
    const countryVal = filterCountry ? filterCountry.value : '';
    const positionVal = filterPosition ? filterPosition.value : '';
    const searchVal = searchInput ? searchInput.value.toLowerCase().trim() : '';

    const hasFilter = statusVal || countryVal || positionVal || searchVal;

    let visibleCount = 0;

    rows.forEach(function (row) {
      const rowStatus = row.getAttribute('data-status') || '';
      const rowCountry = row.getAttribute('data-country') || '';
      const rowPosition = row.getAttribute('data-position') || '';
      const rowName = (row.getAttribute('data-name') || '').toLowerCase();
      const rowEmail = (row.getAttribute('data-email') || '').toLowerCase();

      let match = true;

      if (statusVal && rowStatus !== statusVal) match = false;
      if (countryVal && rowCountry !== countryVal) match = false;
      if (positionVal && rowPosition !== positionVal) match = false;
      if (searchVal && rowName.indexOf(searchVal) === -1 && rowEmail.indexOf(searchVal) === -1) match = false;

      if (match) {
        row.style.display = '';
        visibleCount++;
      } else {
        row.style.display = 'none';
      }
    });

    // Update empty state
    if (emptyRow) {
      if (visibleCount === 0) {
        emptyRow.classList.remove('hidden');
      } else {
        emptyRow.classList.add('hidden');
      }
    }

    // Update results count in filter bar
    if (resultsCount) {
      if (hasFilter) {
        resultsCount.textContent = visibleCount + ' of ' + totalRows + ' users';
      } else {
        resultsCount.textContent = '';
      }
    }

    // Update pagination info
    if (showingRange) {
      if (visibleCount === 0) {
        showingRange.textContent = '0';
      } else {
        showingRange.textContent = '1-' + visibleCount;
      }
    }
    if (totalCount) {
      totalCount.textContent = visibleCount;
    }

    // Show/hide clear filters button
    if (clearBtn) {
      if (hasFilter) {
        clearBtn.classList.remove('hidden');
        clearBtn.classList.add('inline-flex');
      } else {
        clearBtn.classList.add('hidden');
        clearBtn.classList.remove('inline-flex');
      }
    }
  }

  function clearFilters() {
    if (filterStatus) filterStatus.value = '';
    if (filterCountry) filterCountry.value = '';
    if (filterPosition) filterPosition.value = '';
    if (searchInput) searchInput.value = '';
    applyFilters();
  }

  // Event listeners
  if (filterStatus) filterStatus.addEventListener('change', applyFilters);
  if (filterCountry) filterCountry.addEventListener('change', applyFilters);
  if (filterPosition) filterPosition.addEventListener('change', applyFilters);

  if (searchInput) {
    searchInput.addEventListener('input', applyFilters);
  }

  if (clearBtn) clearBtn.addEventListener('click', clearFilters);
  if (emptyStateClear) emptyStateClear.addEventListener('click', clearFilters);

  // Initial state
  applyFilters();
}

// Initialize when DOM is ready
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', initUsersFilter);
} else {
  initUsersFilter();
}
