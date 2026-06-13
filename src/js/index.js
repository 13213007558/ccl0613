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

// Disable Dropzone auto-discovery to prevent double-init
Dropzone.autoDiscover = false;

// Init Dropzone
const dropzoneEl = document.getElementById("demo-upload");

if (dropzoneEl) {
  // Read configuration from HTML data attributes
  const maxFilesize = parseFloat(dropzoneEl.dataset.maxFilesize) || 5;
  const maxFiles = parseInt(dropzoneEl.dataset.maxFiles, 10) || 10;
  const acceptedFiles =
    dropzoneEl.dataset.acceptedFiles || "image/*,.pdf,.doc,.docx";

  // Grab DOM references
  const previewTemplate = document.getElementById("dz-preview-template");
  const previewList = document.getElementById("dz-preview-list");

  const myDropzone = new Dropzone(dropzoneEl, {
    url: "/file/post",
    method: "post",
    withCredentials: false,
    parallelUploads: 2,
    uploadMultiple: false,
    maxFilesize: maxFilesize,
    filesizeBase: 1024,
    paramName: "file",
    maxFiles: maxFiles,
    addRemoveLinks: false,
    previewTemplate: previewTemplate ? previewTemplate.innerHTML : undefined,
    previewsContainer: "#dz-preview-list",
    clickable: true,
    acceptedFiles: acceptedFiles,
    autoProcessQueue: false,
    dictDefaultMessage: "Drop File Here",
    dictMaxFilesExceeded: "You can only upload {{maxFiles}} files.",
    dictFileTooBig:
      "File is too big ({{filesize}}MB). Max file size: {{maxFilesize}}MB.",
    dictInvalidFileType: "This file type is not allowed.",
    dictResponseError: "Server error: {{statusCode}}",
  });

  // --- Event handlers ---

  // Show / hide the preview list container based on queued files
  myDropzone.on("addedfile", function () {
    if (myDropzone.getQueuedFiles().length > 0 && previewList) {
      previewList.classList.remove("hidden");
    }
  });

  myDropzone.on("removedfile", function () {
    if (myDropzone.getQueuedFiles().length === 0 && previewList) {
      previewList.classList.add("hidden");
    }
  });

  // Surface validation errors in each preview card
  myDropzone.on("error", function (file, message) {
    if (file.previewElement) {
      file.previewElement.classList.add("dz-error");
      const el = file.previewElement.querySelector("[data-dz-errormessage]");
      if (el) {
        el.textContent =
          typeof message === "string" ? message : message.error || "Upload error";
      }
    }
  });

  // Delegate remove-button clicks inside preview cards
  if (previewList) {
    previewList.addEventListener("click", function (e) {
      const btn = e.target.closest("[data-dz-remove]");
      if (btn) {
        const preview = btn.closest(".dz-preview");
        const file = myDropzone.files.find(function (f) {
          return f.previewElement === preview;
        });
        if (file) {
          myDropzone.removeFile(file);
        }
      }
    });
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
