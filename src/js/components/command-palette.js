// Navigation items extracted from sidebar.html
const navItems = [
  { title: "eCommerce Dashboard", url: "index.html", group: "Dashboard" },
  { title: "Calendar", url: "calendar.html", group: "Menu" },
  { title: "User Profile", url: "profile.html", group: "Menu" },
  { title: "Form Elements", url: "form-elements.html", group: "Forms" },
  { title: "Basic Tables", url: "basic-tables.html", group: "Tables" },
  { title: "Blank Page", url: "blank.html", group: "Pages" },
  { title: "404 Error", url: "404.html", group: "Pages" },
  { title: "Line Chart", url: "line-chart.html", group: "Charts" },
  { title: "Bar Chart", url: "bar-chart.html", group: "Charts" },
  { title: "Alerts", url: "alerts.html", group: "UI Elements" },
  { title: "Avatars", url: "avatars.html", group: "UI Elements" },
  { title: "Badges", url: "badge.html", group: "UI Elements" },
  { title: "Buttons", url: "buttons.html", group: "UI Elements" },
  { title: "Images", url: "images.html", group: "UI Elements" },
  { title: "Videos", url: "videos.html", group: "UI Elements" },
  { title: "Sign In", url: "signin.html", group: "Authentication" },
  { title: "Sign Up", url: "signup.html", group: "Authentication" },
];

// Page icon SVG (simple page/document icon)
const pageIcon = `<svg class="shrink-0 fill-current" width="18" height="18" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg"><path fill-rule="evenodd" clip-rule="evenodd" d="M8.50391 4.25C8.50391 3.83579 8.83969 3.5 9.25391 3.5H15.2777C15.4766 3.5 15.6674 3.57902 15.8081 3.71967L18.2807 6.19234C18.4214 6.333 18.5004 6.52376 18.5004 6.72268V16.75C18.5004 17.1642 18.1646 17.5 17.7504 17.5H9.25391C8.83969 17.5 8.50391 17.1642 8.50391 16.75V4.25ZM7.00391 4.99854V4.25C7.00391 3.00736 8.01127 2 9.25391 2H15.2777C15.8745 2 16.4468 2.23705 16.8687 2.659L19.3414 5.13168C19.7634 5.55364 20.0004 6.12594 20.0004 6.72268V16.75C20.0004 17.9926 18.9931 19 17.7504 19H9.25391C8.01126 19 7.00391 17.9926 7.00391 16.75V4.99854Z" fill=""/></svg>`;

export default function initCommandPalette() {
  const palette = document.getElementById("command-palette");
  const input = document.getElementById("cmd-input");
  const resultsContainer = document.getElementById("cmd-results");
  const backdrop = document.getElementById("cmd-backdrop");
  const closeBtn = document.getElementById("cmd-close-btn");
  const searchInput = document.getElementById("search-input");

  if (!palette || !input || !resultsContainer) return;

  let activeIndex = 0;
  let filteredItems = [...navItems];
  let isOpen = false;

  // ─── Render ──────────────────────────────────────────────
  function renderResults() {
    if (filteredItems.length === 0) {
      resultsContainer.innerHTML = `
        <div class="flex flex-col items-center justify-center py-8 text-center">
          <p class="text-sm text-gray-400 dark:text-gray-500">No results found.</p>
          <p class="mt-1 text-xs text-gray-300 dark:text-gray-600">Try a different search term.</p>
        </div>`;
      return;
    }

    // Group items
    const groups = {};
    filteredItems.forEach((item, i) => {
      if (!groups[item.group]) groups[item.group] = [];
      groups[item.group].push({ ...item, _index: i });
    });

    let html = "";
    for (const [group, items] of Object.entries(groups)) {
      html += `<div class="mb-1">
        <p class="px-3 py-1.5 text-xs font-medium uppercase tracking-wider text-gray-400 dark:text-gray-500">${group}</p>`;
      items.forEach((item) => {
        const isActive = item._index === activeIndex;
        html += `
          <a
            href="${item.url}"
            data-cmd-index="${item._index}"
            class="cmd-item flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors ${
              isActive
                ? "bg-brand-500 text-white"
                : "text-gray-700 hover:bg-gray-100 dark:text-gray-300 dark:hover:bg-white/5"
            }"
          >
            <span class="${isActive ? "text-white" : "text-gray-400 dark:text-gray-500"}">${pageIcon}</span>
            <span class="truncate">${item.title}</span>
          </a>`;
      });
      html += `</div>`;
    }

    resultsContainer.innerHTML = html;

    // Scroll active item into view
    const activeEl = resultsContainer.querySelector(
      `[data-cmd-index="${activeIndex}"]`
    );
    if (activeEl) {
      activeEl.scrollIntoView({ block: "nearest" });
    }
  }

  // ─── Filter ──────────────────────────────────────────────
  function filterItems(query) {
    const q = query.toLowerCase().trim();
    if (!q) {
      filteredItems = [...navItems];
    } else {
      filteredItems = navItems.filter(
        (item) =>
          item.title.toLowerCase().includes(q) ||
          item.group.toLowerCase().includes(q)
      );
    }
    activeIndex = 0;
    renderResults();
  }

  // ─── Open / Close ────────────────────────────────────────
  function open() {
    if (isOpen) return;
    isOpen = true;
    palette.classList.remove("hidden");
    palette.classList.add("flex");
    input.value = "";
    filterItems("");
    // Focus input after display
    requestAnimationFrame(() => input.focus());
    document.body.style.overflow = "hidden";
  }

  function close() {
    if (!isOpen) return;
    isOpen = false;
    palette.classList.add("hidden");
    palette.classList.remove("flex");
    document.body.style.overflow = "";
  }

  // ─── Event: Input ────────────────────────────────────────
  input.addEventListener("input", () => filterItems(input.value));

  // ─── Event: Keyboard inside palette ──────────────────────
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (filteredItems.length > 0) {
        activeIndex = (activeIndex + 1) % filteredItems.length;
        renderResults();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (filteredItems.length > 0) {
        activeIndex =
          (activeIndex - 1 + filteredItems.length) % filteredItems.length;
        renderResults();
      }
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (filteredItems[activeIndex]) {
        window.location.href = filteredItems[activeIndex].url;
      }
    } else if (e.key === "Escape") {
      e.preventDefault();
      close();
    }
  });

  // ─── Event: Backdrop click ───────────────────────────────
  backdrop.addEventListener("click", close);

  // ─── Event: Close button ─────────────────────────────────
  closeBtn.addEventListener("click", close);

  // ─── Event: Result click ─────────────────────────────────
  resultsContainer.addEventListener("click", (e) => {
    const item = e.target.closest(".cmd-item");
    if (item) {
      // Let the <a> navigate naturally
      close();
    }
  });

  // ─── Event: Global keyboard shortcuts ────────────────────
  document.addEventListener("keydown", (e) => {
    // Cmd+K / Ctrl+K → toggle
    if ((e.metaKey || e.ctrlKey) && e.key === "k") {
      e.preventDefault();
      isOpen ? close() : open();
      return;
    }
    // "/" key → open (only when not focused in an input)
    if (
      e.key === "/" &&
      document.activeElement.tagName !== "INPUT" &&
      document.activeElement.tagName !== "TEXTAREA"
    ) {
      e.preventDefault();
      open();
    }
    // Escape → close
    if (e.key === "Escape" && isOpen) {
      e.preventDefault();
      close();
    }
  });

  // ─── Event: Click on header search input to open palette ──
  if (searchInput) {
    searchInput.addEventListener("click", (e) => {
      e.preventDefault();
      open();
    });
    // Prevent the search input from being editable (it's just a trigger now)
    searchInput.addEventListener("focus", (e) => {
      e.target.blur();
      open();
    });
  }

  // ─── Event: Click on search button (⌘K badge) ────────────
  const searchButton = document.getElementById("search-button");
  if (searchButton) {
    searchButton.addEventListener("click", (e) => {
      e.preventDefault();
      open();
    });
  }

  // ─── Mobile search trigger ───────────────────────────────
  const mobileSearchBtn = document.getElementById("mobile-search-trigger");
  if (mobileSearchBtn) {
    mobileSearchBtn.addEventListener("click", (e) => {
      e.preventDefault();
      open();
    });
  }
}
