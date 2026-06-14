// Language & Time settings persistence and live preview

const STORAGE_KEY = 'lang-time-preferences';

const langSelect = document.getElementById('settings-language');
const tzSelect = document.getElementById('settings-timezone');
const previewLang = document.getElementById('preview-language');
const previewTz = document.getElementById('preview-timezone');
const previewTime = document.getElementById('preview-localtime');
const saveBtn = document.getElementById('btn-save-lang-time');
const toast = document.getElementById('save-lang-time-toast');

// Update preview display
function updatePreview() {
  if (!langSelect || !tzSelect) return;

  if (previewLang) previewLang.textContent = langSelect.value;
  if (previewTz) previewTz.textContent = tzSelect.value;

  // Show current time in selected timezone
  if (previewTime) {
    try {
      const tzOffset = tzSelect.value.match(/GMT([+-]?\d+)/);
      if (tzOffset) {
        const offset = parseInt(tzOffset[1]);
        const now = new Date();
        const utc = now.getTime() + (now.getTimezoneOffset() * 60000);
        const tzTime = new Date(utc + (3600000 * offset));
        previewTime.textContent = tzTime.toLocaleTimeString('en-US', {
          hour: '2-digit',
          minute: '2-digit',
          hour12: true
        });
      }
    } catch (e) {
      previewTime.textContent = '--';
    }
  }
}

// Save to localStorage
function savePreferences() {
  if (!langSelect || !tzSelect) return;

  const prefs = {
    language: langSelect.value,
    timezone: tzSelect.value
  };

  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs));
    showToast();
  } catch (e) {
    console.warn('Could not save preferences:', e);
  }
}

// Load from localStorage
function loadPreferences() {
  if (!langSelect || !tzSelect) return;

  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored) {
      const prefs = JSON.parse(stored);

      if (prefs.language) {
        const langOption = Array.from(langSelect.options).find(opt => opt.value === prefs.language);
        if (langOption) langSelect.value = prefs.language;
      }

      if (prefs.timezone) {
        const tzOption = Array.from(tzSelect.options).find(opt => opt.value === prefs.timezone);
        if (tzOption) tzSelect.value = prefs.timezone;
      }
    }
  } catch (e) {
    console.warn('Could not load preferences:', e);
  }
}

// Show save confirmation toast
function showToast() {
  if (!toast) return;

  toast.classList.remove('hidden');
  toast.classList.add('inline-flex');

  setTimeout(() => {
    toast.classList.add('hidden');
    toast.classList.remove('inline-flex');
  }, 2000);
}

// Initialize
if (langSelect && tzSelect) {
  loadPreferences();
  updatePreview();

  langSelect.addEventListener('change', updatePreview);
  tzSelect.addEventListener('change', updatePreview);

  if (saveBtn) {
    saveBtn.addEventListener('click', savePreferences);
  }
}
