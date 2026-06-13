import "jsvectormap/dist/jsvectormap.min.css";
import "flatpickr/dist/flatpickr.min.css";
import "dropzone/dist/dropzone.css";
import "../css/style.css";

import Alpine from "alpinejs";
import persist from "@alpinejs/persist";
import flatpickr from "flatpickr";
import Dropzone from "dropzone";

import chart01 from "./components/charts/chart-01";
import chart02 from "./components/charts/chart-02";
import chart03 from "./components/charts/chart-03";
import map01 from "./components/map-01";
import "./components/calendar-init.js";
import "./components/image-resize";

Alpine.plugin(persist);
window.Alpine = Alpine;
Alpine.start();

// Init flatpickr
flatpickr(".datepicker", {
  mode: "range",
  static: true,
  monthSelectorType: "static",
  dateFormat: "M j",
  defaultDate: [new Date().setDate(new Date().getDate() - 6), new Date()],
  prevArrow:
    '<svg class="stroke-current" width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg"><path d="M15.25 6L9 12.25L15.25 18.5" stroke="" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  nextArrow:
    '<svg class="stroke-current" width="24" height="24" viewBox="0 0 24 24" fill="none" xmlns="http://www.w3.org/2000/svg"><path d="M8.75 19L15 12.75L8.75 6.5" stroke="" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>',
  onReady: (selectedDates, dateStr, instance) => {
    // eslint-disable-next-line no-param-reassign
    instance.element.value = dateStr.replace("to", "-");
    const customClass = instance.element.getAttribute("data-class");
    instance.calendarContainer.classList.add(customClass);
  },
  onChange: (selectedDates, dateStr, instance) => {
    // eslint-disable-next-line no-param-reassign
    instance.element.value = dateStr.replace("to", "-");
  },
});

// Init Dropzone
const dropzoneArea = document.querySelectorAll("#demo-upload");

if (dropzoneArea.length) {
  // Dropzone 6 does not auto-discover ".dropzone" elements, so a single manual
  // instantiation is safe (no double-init).
  const el = dropzoneArea[0];

  // Configuration is driven from the HTML data-* attributes so the markup stays
  // the single source of truth for the allowed file types and size.
  const acceptedFiles = el.dataset.acceptedFiles || null;
  const maxFilesize = el.dataset.maxFilesize
    ? parseFloat(el.dataset.maxFilesize)
    : 256;
  const maxFiles = el.dataset.maxFiles
    ? parseInt(el.dataset.maxFiles, 10)
    : null;

  // Tailwind-styled preview: thumbnail (with a fallback icon for non-images),
  // file name + size, an inline error message, and a delete button.
  const previewTemplate = `
    <div class="dz-preview dz-file-preview group relative m-0! flex! w-full items-center gap-4 rounded-xl border border-gray-200 bg-white p-3 [&.dz-error]:border-red-300 dark:border-gray-800 dark:bg-white/[0.03] dark:[&.dz-error]:border-red-500/40">
      <div class="relative h-14 w-14 shrink-0 overflow-hidden rounded-lg bg-gray-100 dark:bg-gray-800">
        <img data-dz-thumbnail alt="" class="h-full w-full object-cover opacity-0 transition-opacity duration-200 group-[.dz-image-preview]:opacity-100" />
        <span class="absolute inset-0 flex items-center justify-center text-gray-400 group-[.dz-image-preview]:hidden">
          <svg class="fill-current" width="22" height="22" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M6 2a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6H6Zm7 1.5L18.5 9H14a1 1 0 0 1-1-1V3.5Z"/></svg>
        </span>
      </div>
      <div class="min-w-0 flex-1">
        <p data-dz-name class="truncate text-sm font-medium text-gray-800 dark:text-white/90"></p>
        <p data-dz-size class="text-theme-xs mt-0.5 text-gray-500 dark:text-gray-400"></p>
        <p data-dz-errormessage class="text-theme-xs mt-1 hidden text-red-500 group-[.dz-error]:block"></p>
      </div>
      <button type="button" data-dz-remove aria-label="Remove file" class="shrink-0 rounded-lg p-2 text-gray-400 transition hover:bg-red-50 hover:text-red-500 dark:hover:bg-red-500/10">
        <svg class="fill-current" width="18" height="18" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill-rule="evenodd" clip-rule="evenodd" d="M9 3a1 1 0 0 0-1 1v1H4.5a.75.75 0 0 0 0 1.5h.62l.74 12.06A2.25 2.25 0 0 0 8.6 21.75h6.8a2.25 2.25 0 0 0 2.24-2.19L18.38 6.5H19a.75.75 0 0 0 0-1.5H16V4a1 1 0 0 0-1-1H9Zm6 2H9V4.5h6V5ZM10.25 9.5a.75.75 0 0 1 .75.75v6a.75.75 0 0 1-1.5 0v-6a.75.75 0 0 1 .75-.75Zm4.25.75a.75.75 0 0 0-1.5 0v6a.75.75 0 0 0 1.5 0v-6Z"/></svg>
      </button>
    </div>`;

  const myDropzone = new Dropzone(el, {
    url: el.getAttribute("action") || "/upload",
    acceptedFiles,
    maxFilesize, // in MiB
    maxFiles,
    addRemoveLinks: false, // the custom remove button lives in the preview template
    autoProcessQueue: false, // demo has no real backend; keep valid files in preview state
    previewTemplate,
  });

  // Mirror the HTML config into the empty-state hint so the displayed limits
  // always match the configured ones.
  const hint = el.querySelector("[data-upload-hint]");
  if (hint) {
    const types = acceptedFiles
      ? acceptedFiles
          .split(",")
          .map((type) =>
            type
              .trim()
              .replace(/^image\//, "")
              .replace(/\+xml$/, "")
              .replace(/^\./, "")
              .toUpperCase(),
          )
          .join(", ")
      : "Any file";
    hint.textContent = `${types} \u2014 up to ${maxFilesize}MB`;
  }
}

// Document Loaded
document.addEventListener("DOMContentLoaded", () => {
  chart01();
  chart02();
  chart03();
  map01();
});

// Get the current year
const year = document.getElementById("year");
if (year) {
  year.textContent = new Date().getFullYear();
}

// For Copy//
document.addEventListener("DOMContentLoaded", () => {
  const copyInput = document.getElementById("copy-input");
  if (copyInput) {
    // Select the copy button and input field
    const copyButton = document.getElementById("copy-button");
    const copyText = document.getElementById("copy-text");
    const websiteInput = document.getElementById("website-input");

    // Event listener for the copy button
    copyButton.addEventListener("click", () => {
      // Copy the input value to the clipboard
      navigator.clipboard.writeText(websiteInput.value).then(() => {
        // Change the text to "Copied"
        copyText.textContent = "Copied";

        // Reset the text back to "Copy" after 2 seconds
        setTimeout(() => {
          copyText.textContent = "Copy";
        }, 2000);
      });
    });
  }
});

document.addEventListener("DOMContentLoaded", function () {
  const searchInput = document.getElementById("search-input");
  const searchButton = document.getElementById("search-button");

  // Function to focus the search input
  function focusSearchInput() {
    searchInput.focus();
  }

  // Add click event listener to the search button
  searchButton.addEventListener("click", focusSearchInput);

  // Add keyboard event listener for Cmd+K (Mac) or Ctrl+K (Windows/Linux)
  document.addEventListener("keydown", function (event) {
    if ((event.metaKey || event.ctrlKey) && event.key === "k") {
      event.preventDefault(); // Prevent the default browser behavior
      focusSearchInput();
    }
  });

  // Add keyboard event listener for "/" key
  document.addEventListener("keydown", function (event) {
    if (event.key === "/" && document.activeElement !== searchInput) {
      event.preventDefault(); // Prevent the "/" character from being typed
      focusSearchInput();
    }
  });
});
