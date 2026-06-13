/**
 * table-enhance.js
 *
 * Reusable table enhancements: column sorting, pagination and empty state.
 *
 * Opt-in via HTML data attributes on <table>:
 *   data-table-enhance          – required, activates the module
 *   data-table-page-size="N"    – enables pagination (N rows per page)
 *   data-table-empty-text="..." – custom message when tbody has no rows
 *
 * On <th> elements:
 *   data-sort="string"  – alphabetical sort
 *   data-sort="number"  – numeric sort (handles K / M / B suffixes)
 */

const SORT_ICONS = {
  idle: `<svg class="inline-block ml-1 opacity-40" width="12" height="12" viewBox="0 0 12 12" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d="M6 1L9 4H3L6 1Z" fill="currentColor"/>
    <path d="M6 11L3 8H9L6 11Z" fill="currentColor"/>
  </svg>`,
  asc: `<svg class="inline-block ml-1" width="12" height="12" viewBox="0 0 12 12" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d="M6 1L9 4H3L6 1Z" fill="currentColor"/>
    <path d="M6 11L3 8H9L6 11Z" fill="currentColor" opacity="0.25"/>
  </svg>`,
  desc: `<svg class="inline-block ml-1" width="12" height="12" viewBox="0 0 12 12" fill="none" xmlns="http://www.w3.org/2000/svg">
    <path d="M6 1L9 4H3L6 1Z" fill="currentColor" opacity="0.25"/>
    <path d="M6 11L3 8H9L6 11Z" fill="currentColor"/>
  </svg>`,
};

/**
 * Parse numeric strings like "3.9K", "24.9K", "1.2M", "500B" into numbers.
 */
function parseNumericValue(raw) {
  if (raw == null) return 0;
  const cleaned = String(raw).replace(/,/g, "").trim();
  const match = cleaned.match(/^([\d.]+)\s*([KkMmBb])?$/);
  if (!match) return parseFloat(cleaned) || 0;
  const base = parseFloat(match[1]);
  const suffix = (match[2] || "").toUpperCase();
  if (suffix === "K") return base * 1e3;
  if (suffix === "M") return base * 1e6;
  if (suffix === "B") return base * 1e9;
  return base;
}

/**
 * Get the visible text content of a <td>, trimmed.
 */
function getCellText(td) {
  return (td.textContent || "").trim();
}

class TableEnhance {
  constructor(table) {
    this.table = table;
    this.tbody = table.querySelector("tbody");
    this.thead = table.querySelector("thead");
    if (!this.tbody || !this.thead) return;

    // All original rows
    this.allRows = Array.from(this.tbody.querySelectorAll("tr"));

    // Sort state
    this.sortColIndex = null;
    this.sortDir = "asc";
    this.sortableHeaders = [];

    // Pagination state
    this.pageSize = parseInt(table.dataset.tablePageSize, 10) || 0;
    this.currentPage = 1;

    // Empty state
    this.emptyText = table.dataset.tableEmptyText || "No records found";

    // Cache the overflow wrapper (parent of <table>) so pagination goes after it
    this.wrapper = table.parentElement;
    // The card container (parent of the overflow wrapper)
    this.card = this.wrapper ? this.wrapper.parentElement : null;

    this._initSort();
    this._initPagination();
    this._render();
  }

  /* ─── Sort ──────────────────────────────────────────────── */

  _initSort() {
    const ths = this.thead.querySelectorAll("th");
    ths.forEach((th, index) => {
      const sortType = th.dataset.sort;
      if (!sortType) return;

      this.sortableHeaders.push({ th, index, sortType });

      // Make header look clickable
      const p = th.querySelector("p");
      if (p) {
        th.classList.add("cursor-pointer", "select-none");
        p.classList.add("inline-flex", "items-center", "gap-1");
        p.insertAdjacentHTML(
          "beforeend",
          `<span class="sort-icon">${SORT_ICONS.idle}</span>`,
        );
      }

      th.addEventListener("click", () => this._onSort(index, sortType, th));
    });
  }

  _onSort(colIndex, sortType, th) {
    // Toggle direction if same column, otherwise default ascending
    if (this.sortColIndex === colIndex) {
      this.sortDir = this.sortDir === "asc" ? "desc" : "asc";
    } else {
      this.sortColIndex = colIndex;
      this.sortDir = "asc";
    }

    // Update sort icons on all headers
    this.sortableHeaders.forEach((h) => {
      const icon = h.th.querySelector(".sort-icon");
      if (!icon) return;
      if (h.index === colIndex) {
        icon.innerHTML =
          this.sortDir === "asc" ? SORT_ICONS.asc : SORT_ICONS.desc;
      } else {
        icon.innerHTML = SORT_ICONS.idle;
      }
    });

    // Sort rows
    const dir = this.sortDir === "asc" ? 1 : -1;
    this.allRows.sort((a, b) => {
      const aTd = a.children[colIndex];
      const bTd = b.children[colIndex];
      if (!aTd || !bTd) return 0;

      if (sortType === "number") {
        return (
          (parseNumericValue(getCellText(aTd)) -
            parseNumericValue(getCellText(bTd))) *
          dir
        );
      }
      return getCellText(aTd).localeCompare(getCellText(bTd)) * dir;
    });

    this.currentPage = 1;
    this._render();
  }

  /* ─── Pagination ────────────────────────────────────────── */

  _initPagination() {
    if (!this.pageSize || !this.card) return;

    // Build pagination bar
    this.paginationBar = document.createElement("div");
    this.paginationBar.className =
      "flex items-center justify-between border-t border-gray-100 dark:border-gray-800 px-5 py-3 sm:px-6";
    this.paginationBar.innerHTML = `
      <p class="text-theme-xs text-gray-500 dark:text-gray-400 pagination-info"></p>
      <div class="flex items-center gap-2">
        <button type="button"
          class="pagination-prev inline-flex items-center gap-1 rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-theme-xs font-medium text-gray-700 shadow-theme-xs hover:bg-gray-50 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-400 dark:hover:bg-white/[0.03] disabled:opacity-40 disabled:pointer-events-none">
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M8.75 3.5L5.25 7L8.75 10.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
          Prev
        </button>
        <button type="button"
          class="pagination-next inline-flex items-center gap-1 rounded-lg border border-gray-300 bg-white px-3 py-1.5 text-theme-xs font-medium text-gray-700 shadow-theme-xs hover:bg-gray-50 dark:border-gray-700 dark:bg-gray-800 dark:text-gray-400 dark:hover:bg-white/[0.03] disabled:opacity-40 disabled:pointer-events-none">
          Next
          <svg width="14" height="14" viewBox="0 0 14 14" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M5.25 10.5L8.75 7L5.25 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/>
          </svg>
        </button>
      </div>
    `;

    // Insert after the overflow-x-auto wrapper, inside the card
    this.card.appendChild(this.paginationBar);

    this.paginationBar
      .querySelector(".pagination-prev")
      .addEventListener("click", () => {
        if (this.currentPage > 1) {
          this.currentPage--;
          this._render();
        }
      });
    this.paginationBar
      .querySelector(".pagination-next")
      .addEventListener("click", () => {
        const totalPages = Math.ceil(this.allRows.length / this.pageSize) || 1;
        if (this.currentPage < totalPages) {
          this.currentPage++;
          this._render();
        }
      });
  }

  /* ─── Render ────────────────────────────────────────────── */

  _render() {
    // Clear tbody
    this.tbody.innerHTML = "";

    const total = this.allRows.length;

    // Empty state
    if (total === 0) {
      this._showEmpty();
      this._updatePaginationUI(0);
      return;
    }

    // Determine visible slice
    let start = 0;
    let end = total;
    if (this.pageSize) {
      const totalPages = Math.ceil(total / this.pageSize);
      if (this.currentPage > totalPages) this.currentPage = totalPages;
      start = (this.currentPage - 1) * this.pageSize;
      end = Math.min(start + this.pageSize, total);
    }

    const visibleRows = this.allRows.slice(start, end);
    const fragment = document.createDocumentFragment();
    visibleRows.forEach((row) => fragment.appendChild(row));
    this.tbody.appendChild(fragment);

    this._updatePaginationUI(total);
  }

  _showEmpty() {
    const colCount = this.thead.querySelectorAll("th").length;
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td colspan="${colCount}" class="px-5 py-12 sm:px-6">
        <div class="flex flex-col items-center justify-center text-center">
          <svg class="mb-3 text-gray-300 dark:text-gray-600" width="48" height="48" viewBox="0 0 48 48" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M24 4C12.954 4 4 12.954 4 24s8.954 20 20 20 20-8.954 20-20S35.046 4 24 4Zm0 36c-8.837 0-16-7.163-16-16S15.163 8 24 8s16 7.163 16 16-7.163 16-16 16Z" fill="currentColor"/>
            <path d="M18 20h12M18 28h8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/>
          </svg>
          <p class="text-theme-sm font-medium text-gray-500 dark:text-gray-400">${this.emptyText}</p>
        </div>
      </td>`;
    this.tbody.appendChild(tr);
  }

  _updatePaginationUI(total) {
    if (!this.paginationBar) return;

    const totalPages = this.pageSize
      ? Math.ceil(total / this.pageSize) || 1
      : 1;
    const info = this.paginationBar.querySelector(".pagination-info");
    const prev = this.paginationBar.querySelector(".pagination-prev");
    const next = this.paginationBar.querySelector(".pagination-next");

    if (this.pageSize) {
      const start = Math.min((this.currentPage - 1) * this.pageSize + 1, total);
      const end = Math.min(this.currentPage * this.pageSize, total);
      info.textContent = `Showing ${start}-${end} of ${total}`;
    } else {
      info.textContent = total ? `${total} record${total > 1 ? "s" : ""}` : "";
    }

    prev.disabled = this.currentPage <= 1;
    next.disabled = this.currentPage >= totalPages;
  }
}

export default function initTableEnhance() {
  const tables = document.querySelectorAll("[data-table-enhance]");
  tables.forEach((table) => new TableEnhance(table));
}
