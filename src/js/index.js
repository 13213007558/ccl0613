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

// ===== Profile page data store =====
// Centralizes profile data so the page display and both edit modals share a
// single source of truth. Each section keeps four layers of state:
//   - committed  : published values shown on the page (persisted)
//   - draft      : work-in-progress saved via "Save Draft" (persisted, null = none)
//   - form       : the live editing buffer bound to the modal inputs (not persisted)
//   - snapshot   : the form state captured when the modal opened (for cancel/revert)
const deepCopy = (value) => JSON.parse(JSON.stringify(value));

const defaultProfileInfo = {
  facebook: "https://facebook.com/PimjoHQ",
  x: "https://x.com/PimjoHQ",
  linkedin: "https://linkedin.com/PimjoHQ",
  instagram: "https://instagram.com/PimjoHQ",
  firstName: "Musharof",
  lastName: "Chowdhury",
  email: "randomuser@pimjo.com",
  phone: "+09 363 398 46",
  bio: "Team Manager",
};

const defaultProfileAddress = {
  country: "United States",
  cityState: "Arizona, United States",
  postalCode: "ERT 2489",
  taxId: "AS4568384",
};

Alpine.store("profile", {
  // Published values (shown on the page), persisted across refresh.
  info: Alpine.$persist(deepCopy(defaultProfileInfo)).as("tailadmin_profile_info"),
  address: Alpine.$persist(deepCopy(defaultProfileAddress)).as(
    "tailadmin_profile_address",
  ),

  // Saved drafts, persisted across refresh. null means "no draft".
  infoDraft: Alpine.$persist(null).as("tailadmin_profile_info_draft"),
  addressDraft: Alpine.$persist(null).as("tailadmin_profile_address_draft"),

  // Transient editing buffers + open-time snapshots (not persisted).
  infoForm: deepCopy(defaultProfileInfo),
  addressForm: deepCopy(defaultProfileAddress),
  infoSnapshot: deepCopy(defaultProfileInfo),
  addressSnapshot: deepCopy(defaultProfileAddress),

  // Whether the "Draft saved" confirmation is currently showing.
  infoDraftSaved: false,
  addressDraftSaved: false,

  get hasInfoDraft() {
    return this.infoDraft !== null;
  },
  get hasAddressDraft() {
    return this.addressDraft !== null;
  },

  // ----- Personal information -----
  openInfo() {
    this.infoForm = deepCopy(this.infoDraft ?? this.info);
    this.infoSnapshot = deepCopy(this.infoForm);
    this.infoDraftSaved = false;
  },
  saveInfoDraft() {
    this.infoDraft = deepCopy(this.infoForm);
    this.infoDraftSaved = true;
  },
  cancelInfo() {
    // Revert the inputs to how they were when the modal opened. Any explicitly
    // saved draft is kept untouched.
    this.infoForm = deepCopy(this.infoSnapshot);
    this.infoDraftSaved = false;
  },
  saveInfo() {
    this.info = deepCopy(this.infoForm);
    this.infoDraft = null; // published, so the draft is no longer pending
    this.infoDraftSaved = false;
  },

  // ----- Address -----
  openAddress() {
    this.addressForm = deepCopy(this.addressDraft ?? this.address);
    this.addressSnapshot = deepCopy(this.addressForm);
    this.addressDraftSaved = false;
  },
  saveAddressDraft() {
    this.addressDraft = deepCopy(this.addressForm);
    this.addressDraftSaved = true;
  },
  cancelAddress() {
    this.addressForm = deepCopy(this.addressSnapshot);
    this.addressDraftSaved = false;
  },
  saveAddress() {
    this.address = deepCopy(this.addressForm);
    this.addressDraft = null;
    this.addressDraftSaved = false;
  },
});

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
  let myDropzone = new Dropzone("#demo-upload", { url: "/file/post" });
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
