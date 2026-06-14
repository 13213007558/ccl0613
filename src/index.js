import './style.css';
import 'flowbite/dist/flowbite.js';
import './sidebar';
import './charts';
import './dark-mode';

// Have the courage to follow your heart and intuition.


if (document.getElementById("default-table") && typeof simpleDatatables.DataTable !== 'undefined') {
    const dataTable = new simpleDatatables.DataTable("#default-table", {
        searchable: false,
        perPageSelect: false
    });
}

// Backend users list: search + pagination (class options) with the checkbox and
// Actions columns excluded from sorting (data-sortable="false" + columns option),
// plus a current-page "select all" header checkbox and a bulk actions toolbar.
if (document.getElementById("users-datatable") && typeof simpleDatatables !== 'undefined' && typeof simpleDatatables.DataTable !== 'undefined') {
    const usersTable = document.getElementById("users-datatable");
    const usersDataTable = new simpleDatatables.DataTable(usersTable, {
        searchable: true,
        sortable: true,
        paging: true,
        perPage: 10,
        perPageSelect: [10, 20, 50, 100],
        labels: {
            placeholder: "Search users...",
            perPage: "{select} users per page",
            noRows: "No users found",
            info: "Showing {start} to {end} of {rows} users",
        },
        // Index 0 is the checkbox column, index 6 is the Actions column.
        columns: [
            { select: 0, sortable: false },
            { select: 6, sortable: false },
        ],
    });

    const selectAll = document.getElementById("checkbox-all");
    const toolbar = document.getElementById("bulk-actions-toolbar");
    const countLabel = document.getElementById("bulk-selected-count");

    // Only the checkboxes of the rows currently rendered (i.e. the current page).
    const rowCheckboxes = () => Array.from(usersTable.querySelectorAll("tbody input[type='checkbox']"));

    const refreshSelectionUI = () => {
        const boxes = rowCheckboxes();
        const checked = boxes.filter((cb) => cb.checked);
        if (countLabel) countLabel.textContent = String(checked.length);
        if (toolbar) toolbar.style.display = checked.length > 0 ? "flex" : "none";
        if (selectAll) {
            selectAll.checked = boxes.length > 0 && checked.length === boxes.length;
            selectAll.indeterminate = checked.length > 0 && checked.length < boxes.length;
        }
    };

    // Header checkbox toggles every row on the current page only.
    if (selectAll) {
        selectAll.addEventListener("change", () => {
            rowCheckboxes().forEach((cb) => { cb.checked = selectAll.checked; });
            refreshSelectionUI();
        });
    }

    // Delegated so it survives the table re-rendering on page/sort/search changes.
    usersTable.addEventListener("change", (event) => {
        const target = event.target;
        if (target && target.matches && target.matches("tbody input[type='checkbox']")) {
            refreshSelectionUI();
        }
    });

    // Selection is scoped to the visible page, so reset it whenever the rows change.
    ["datatable.page", "datatable.perpage", "datatable.sort", "datatable.search", "datatable.update"].forEach((evt) => {
        usersDataTable.on(evt, () => {
            if (selectAll) {
                selectAll.checked = false;
                selectAll.indeterminate = false;
            }
            refreshSelectionUI();
        });
    });

    refreshSelectionUI();
}
