/**
 * Video Player Module
 *
 * Clicking any `.video-card` element opens a full-screen modal overlay with
 * the video embedded in an iframe.  Closing the modal (button, Escape key,
 * or clicking the backdrop) removes the iframe, which stops playback.
 *
 * Video cards are configured via HTML data attributes:
 *   data-video-src   — YouTube / Vimeo embed URL  (required)
 *   data-video-title — Accessible title            (optional, defaults to "Video")
 */

let modal = null;
let previousFocus = null;

function openPlayer(src, title) {
  if (modal) return; // already open
  previousFocus = document.activeElement;

  modal = document.createElement("div");
  modal.className =
    "fixed inset-0 z-[9999] flex items-center justify-center bg-gray-900/80 backdrop-blur-sm p-4";
  modal.setAttribute("role", "dialog");
  modal.setAttribute("aria-modal", "true");
  modal.setAttribute("aria-label", title);

  modal.innerHTML = `
    <div class="relative w-full max-w-4xl aspect-video">
      <button
        class="absolute -top-12 right-0 flex items-center justify-center w-10 h-10 rounded-full bg-white/10 text-white hover:bg-white/20 transition-colors focus:outline-none focus-visible:ring-2 focus-visible:ring-white"
        aria-label="Close video player"
      >
        <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M18 6L6 18M6 6l12 12"/>
        </svg>
      </button>
      <iframe
        src="${src}?autoplay=1"
        title="${title}"
        frameborder="0"
        allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
        allowfullscreen
        class="w-full h-full rounded-lg"
      ></iframe>
    </div>
  `;

  document.body.appendChild(modal);
  document.body.style.overflow = "hidden";

  // Focus the close button for keyboard users
  const closeBtn = modal.querySelector("button");
  closeBtn.focus();

  // Close on button click
  closeBtn.addEventListener("click", closePlayer);

  // Close on backdrop click (outside the video container)
  modal.addEventListener("click", (e) => {
    if (e.target === modal) closePlayer();
  });

  // Close on Escape key
  document.addEventListener("keydown", handleKeydown);
}

function closePlayer() {
  if (!modal) return;

  // Removing the iframe immediately stops video/audio playback
  modal.remove();
  modal = null;
  document.body.style.overflow = "";
  document.removeEventListener("keydown", handleKeydown);

  // Restore focus to the element that triggered the player
  if (previousFocus) {
    previousFocus.focus();
    previousFocus = null;
  }
}

function handleKeydown(e) {
  if (e.key === "Escape") {
    e.preventDefault();
    closePlayer();
  }
}

export default function initVideoPlayer() {
  const cards = document.querySelectorAll(".video-card");

  cards.forEach((card) => {
    const src = card.dataset.videoSrc;
    const title = card.dataset.videoTitle || "Video";

    if (!src) return;

    card.addEventListener("click", () => openPlayer(src, title));

    // Keyboard activation: Enter or Space
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openPlayer(src, title);
      }
    });
  });
}
