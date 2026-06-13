/**
 * Theme Manager — light / dark / system three-state theme.
 *
 * Storage:
 *   - New key:  localStorage.theme  →  "light" | "dark" | "system"
 *   - Legacy:   localStorage.darkMode  →  true / false  (read once on migration)
 *
 * The resolved mode ("light" | "dark") is applied as a CSS class on <body>.
 * Cross-tab synchronisation is handled via the `storage` event.
 */

const STORAGE_KEY = "theme";
const LEGACY_KEY = "darkMode";
const MODES = ["light", "dark", "system"];

function readMode() {
  // 1. Prefer the new key
  const raw = localStorage.getItem(STORAGE_KEY);
  if (MODES.includes(raw)) return raw;

  // 2. Migrate from legacy darkMode boolean
  const legacy = localStorage.getItem(LEGACY_KEY);
  if (legacy !== null) {
    try {
      const val = JSON.parse(legacy);
      if (val === true) return "dark";
      if (val === false) return "light";
    } catch (_) {
      // ignore
    }
  }

  // 3. Default
  return "system";
}

function writeMode(mode) {
  localStorage.setItem(STORAGE_KEY, mode);
}

function getSystemDark() {
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function resolveDark(mode) {
  return mode === "system" ? getSystemDark() : mode === "dark";
}

function applyDark(isDark) {
  const body = document.body;
  if (isDark) {
    body.classList.add("dark", "bg-gray-900");
  } else {
    body.classList.remove("dark", "bg-gray-900");
  }
}

// ---- singleton state ----
let mode = readMode();

// Apply immediately (before Alpine starts)
applyDark(resolveDark(mode));

// ---- system preference listener ----
const mql = window.matchMedia("(prefers-color-scheme: dark)");
mql.addEventListener("change", () => {
  if (mode === "system") {
    applyDark(resolveDark(mode));
    syncAlpine();
  }
});

// ---- cross-tab sync ----
window.addEventListener("storage", (e) => {
  if (e.key === STORAGE_KEY) {
    const newMode = MODES.includes(e.newValue) ? e.newValue : "system";
    mode = newMode;
    applyDark(resolveDark(mode));
    syncAlpine();
  }
});

// ---- Alpine bridge ----
function syncAlpine() {
  if (window.Alpine && window.Alpine.store) {
    window.Alpine.store("darkMode", resolveDark(mode));
  }
}

// ---- public API ----
const themeManager = {
  /** Current persisted mode: "light" | "dark" | "system" */
  get mode() {
    return mode;
  },

  /** Is the page currently rendered in dark mode? */
  get isDark() {
    return resolveDark(mode);
  },

  /** Set a specific mode. */
  setMode(newMode) {
    if (!MODES.includes(newMode)) return;
    mode = newMode;
    writeMode(mode);
    applyDark(resolveDark(mode));
    syncAlpine();
  },

  /** Cycle: light → dark → system → light … */
  cycle() {
    const idx = MODES.indexOf(mode);
    this.setMode(MODES[(idx + 1) % MODES.length]);
  },

  /** Called once from index.js after Alpine.store is ready. */
  _initAlpineStore() {
    window.Alpine.store("darkMode", resolveDark(mode));
  },
};

window.themeManager = themeManager;

export default themeManager;
