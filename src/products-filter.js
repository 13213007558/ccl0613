// Client-side filter bar for the Products CRUD page.
// Filters the server-rendered rows by name (search) and by technology + discount
// (selects), combined with AND logic. Updates the footer "Showing N of TOTAL"
// count and shows an empty state when nothing matches. No external dependencies.

function orderDiscount(values) {
    // "No" first, then ascending percentage (5%, 10%, ... 50%).
    return values.sort((a, b) => {
        const na = a === 'No' ? -1 : parseInt(a, 10);
        const nb = b === 'No' ? -1 : parseInt(b, 10);
        return na - nb;
    });
}

function fillSelect(select, values, order) {
    const unique = Array.from(new Set(values.filter(Boolean)));
    (order ? order(unique) : unique.sort()).forEach((value) => {
        const option = document.createElement('option');
        option.value = value;
        option.textContent = value;
        select.appendChild(option);
    });
}

function initProductsFilter() {
    const searchInput = document.getElementById('products-search');
    const techSelect = document.getElementById('products-filter-technology');
    const discountSelect = document.getElementById('products-filter-discount');
    const rows = Array.from(document.querySelectorAll('.product-row'));
    const emptyRow = document.getElementById('products-empty-row');
    const showingCount = document.getElementById('products-showing-count');

    // Not on the products page (or nothing to filter) — do nothing.
    if (!searchInput || !techSelect || !discountSelect || rows.length === 0) {
        return;
    }

    // Build the dropdown options from the actual data so they never drift.
    fillSelect(techSelect, rows.map((row) => row.dataset.productTechnology));
    fillSelect(discountSelect, rows.map((row) => row.dataset.productDiscount), orderDiscount);

    function applyFilters() {
        const term = searchInput.value.trim().toLowerCase();
        const tech = techSelect.value;
        const discount = discountSelect.value;
        let visible = 0;

        rows.forEach((row) => {
            const name = (row.dataset.productName || '').toLowerCase();
            const matchesName = term === '' || name.indexOf(term) !== -1;
            const matchesTech = tech === '' || row.dataset.productTechnology === tech;
            const matchesDiscount = discount === '' || row.dataset.productDiscount === discount;
            const show = matchesName && matchesTech && matchesDiscount;

            row.classList.toggle('hidden', !show);
            if (show) {
                visible += 1;
            }
        });

        if (emptyRow) {
            emptyRow.classList.toggle('hidden', visible !== 0);
        }
        if (showingCount) {
            showingCount.textContent = String(visible);
        }
    }

    searchInput.addEventListener('input', applyFilters);
    techSelect.addEventListener('change', applyFilters);
    discountSelect.addEventListener('change', applyFilters);

    // Keep the decorative wrapping form from reloading the page on Enter.
    const form = searchInput.closest('form');
    if (form) {
        form.addEventListener('submit', (event) => event.preventDefault());
    }

    applyFilters();
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initProductsFilter);
} else {
    initProductsFilter();
}
