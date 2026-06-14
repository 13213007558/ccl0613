/**
 * Products page filtering: search by name, filter by Technology and Discount.
 * Works with Hugo server-rendered rows — no extra framework needed.
 */

function initProductsFilter() {
    const searchInput  = document.getElementById('products-search');
    const techSelect   = document.getElementById('filter-technology');
    const discSelect   = document.getElementById('filter-discount');
    const tbody        = document.getElementById('products-table-body');
    const emptyRow     = document.getElementById('products-empty-state');
    const showingRange = document.getElementById('products-showing-range');
    const showingTotal = document.getElementById('products-showing-total');

    // Bail out if we're not on the products page
    if (!searchInput || !techSelect || !discSelect || !tbody) {
        return;
    }

    // Collect all data rows (skip the empty-state row)
    const allRows = Array.from(tbody.querySelectorAll('tr')).filter(
        (row) => row.id !== 'products-empty-state'
    );

    const totalProducts = allRows.length;

    /**
     * Apply all active filters and update the table visibility + Showing text.
     */
    function applyFilters() {
        const query      = searchInput.value.trim().toLowerCase();
        const techFilter = techSelect.value;
        const discFilter = discSelect.value;

        let visibleCount = 0;

        allRows.forEach((row) => {
            const cells = row.querySelectorAll('td');
            if (cells.length < 7) {
                row.style.display = 'none';
                return;
            }

            // Column indices (0-based): 0=checkbox, 1=name, 2=technology,
            // 3=description, 4=id, 5=price, 6=discount, 7=actions
            const name       = (cells[1].textContent || '').toLowerCase();
            const technology = (cells[2].textContent || '').trim();
            const discount   = (cells[6].textContent || '').trim();

            const matchesSearch  = !query || name.includes(query);
            const matchesTech    = !techFilter || technology === techFilter;
            const matchesDiscount = !discFilter || discount === discFilter;

            if (matchesSearch && matchesTech && matchesDiscount) {
                row.style.display = '';
                visibleCount++;
            } else {
                row.style.display = 'none';
            }
        });

        // Update "Showing" text
        if (visibleCount === 0) {
            showingRange.textContent = '0';
        } else {
            showingRange.textContent = '1-' + visibleCount;
        }
        showingTotal.textContent = visibleCount;

        // Toggle empty state
        if (emptyRow) {
            if (visibleCount === 0) {
                emptyRow.classList.remove('hidden');
            } else {
                emptyRow.classList.add('hidden');
            }
        }
    }

    // Wire up events
    searchInput.addEventListener('input', applyFilters);
    techSelect.addEventListener('change', applyFilters);
    discSelect.addEventListener('change', applyFilters);

    // Set correct initial Showing text (Hugo renders a static placeholder)
    showingRange.textContent = '1-' + totalProducts;
    showingTotal.textContent = totalProducts;
}

// Run after DOM is ready
if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initProductsFilter);
} else {
    initProductsFilter();
}
