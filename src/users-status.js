// Client-side status view for the Users CRUD page.
// Filters the rendered table by status / country / position, keeps the
// Active & Offline summary counts and the "Showing X of Y" footer in sync,
// and shows an empty state when nothing matches. It only ever toggles the
// visibility of table rows, so the Flowbite add/edit/delete modals are
// left completely untouched.

const HIDDEN = 'hidden';

function initUsersStatus() {
    const statusEl = document.getElementById('filter-status');

    // Bail out on every other page (the bundle is shared site-wide).
    if (!statusEl) {
        return;
    }

    const countryEl = document.getElementById('filter-country');
    const positionEl = document.getElementById('filter-position');
    const resetEl = document.getElementById('filter-reset');
    const rows = Array.prototype.slice.call(document.querySelectorAll('tr.user-row'));
    const emptyRow = document.getElementById('users-empty-row');
    const visibleCountEl = document.getElementById('users-visible-count');
    const activeCountEl = document.getElementById('count-active');
    const offlineCountEl = document.getElementById('count-offline');

    function applyFilters() {
        const status = statusEl.value;
        const country = countryEl ? countryEl.value : '';
        const position = positionEl ? positionEl.value : '';

        let visible = 0;
        let active = 0;
        let offline = 0;

        rows.forEach(function (row) {
            const matches =
                (!status || row.dataset.status === status) &&
                (!country || row.dataset.country === country) &&
                (!position || row.dataset.position === position);

            row.classList.toggle(HIDDEN, !matches);

            if (matches) {
                visible += 1;
                if (row.dataset.status === 'Active') {
                    active += 1;
                } else if (row.dataset.status === 'Offline') {
                    offline += 1;
                }
            }
        });

        if (visibleCountEl) {
            visibleCountEl.textContent = visible;
        }
        if (activeCountEl) {
            activeCountEl.textContent = active;
        }
        if (offlineCountEl) {
            offlineCountEl.textContent = offline;
        }
        if (emptyRow) {
            emptyRow.classList.toggle(HIDDEN, visible !== 0);
        }
    }

    [statusEl, countryEl, positionEl].forEach(function (el) {
        if (el) {
            el.addEventListener('change', applyFilters);
        }
    });

    if (resetEl) {
        resetEl.addEventListener('click', function () {
            statusEl.value = '';
            if (countryEl) {
                countryEl.value = '';
            }
            if (positionEl) {
                positionEl.value = '';
            }
            applyFilters();
        });
    }

    // Sync the counts/footer with the initial (unfiltered) table.
    applyFilters();
}

if (document.readyState !== 'loading') {
    initUsersStatus();
} else {
    document.addEventListener('DOMContentLoaded', initUsersStatus);
}
