// Searchable pages and navigation items for the command palette.
// Mirrors the links available in the sidebar so the palette stays in sync.
const navItems = [
  {
    title: "eCommerce Dashboard",
    href: "index.html",
    section: "Dashboard",
    keywords: "home overview ecommerce analytics",
  },
  {
    title: "Calendar",
    href: "calendar.html",
    section: "Menu",
    keywords: "events schedule appointments",
  },
  {
    title: "User Profile",
    href: "profile.html",
    section: "Menu",
    keywords: "account settings user",
  },
  {
    title: "Form Elements",
    href: "form-elements.html",
    section: "Forms",
    keywords: "input fields select checkbox",
  },
  {
    title: "Basic Tables",
    href: "basic-tables.html",
    section: "Tables",
    keywords: "data grid rows columns",
  },
  {
    title: "Blank Page",
    href: "blank.html",
    section: "Pages",
    keywords: "empty starter template",
  },
  {
    title: "404 Error",
    href: "404.html",
    section: "Pages",
    keywords: "not found error",
  },
  {
    title: "Line Chart",
    href: "line-chart.html",
    section: "Charts",
    keywords: "graph analytics visualization",
  },
  {
    title: "Bar Chart",
    href: "bar-chart.html",
    section: "Charts",
    keywords: "graph analytics visualization",
  },
  {
    title: "Alerts",
    href: "alerts.html",
    section: "UI Elements",
    keywords: "notification message toast",
  },
  {
    title: "Avatars",
    href: "avatars.html",
    section: "UI Elements",
    keywords: "user image profile picture",
  },
  {
    title: "Badges",
    href: "badge.html",
    section: "UI Elements",
    keywords: "label tag status",
  },
  {
    title: "Buttons",
    href: "buttons.html",
    section: "UI Elements",
    keywords: "cta action click",
  },
  {
    title: "Images",
    href: "images.html",
    section: "UI Elements",
    keywords: "media picture gallery",
  },
  {
    title: "Videos",
    href: "videos.html",
    section: "UI Elements",
    keywords: "media player embed",
  },
  {
    title: "Sign In",
    href: "signin.html",
    section: "Authentication",
    keywords: "login auth account",
  },
  {
    title: "Sign Up",
    href: "signup.html",
    section: "Authentication",
    keywords: "register auth create account",
  },
];

export default function commandPalette() {
  return {
    open: false,
    query: "",
    activeIndex: 0,
    items: navItems,

    // Items matching the current query (matches title, section and keywords).
    get filtered() {
      const query = this.query.trim().toLowerCase();
      if (!query) return this.items;
      return this.items.filter((item) =>
        `${item.title} ${item.section} ${item.keywords || ""}`
          .toLowerCase()
          .includes(query),
      );
    },

    init() {
      // Open with Cmd/Ctrl+K from anywhere, or "/" when not already typing.
      this.onGlobalKeydown = (event) => {
        if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
          event.preventDefault();
          this.toggle();
          return;
        }

        if (event.key === "/" && !this.open && !this.isTyping(event.target)) {
          event.preventDefault();
          this.openPalette();
        }
      };

      window.addEventListener("keydown", this.onGlobalKeydown);
    },

    destroy() {
      window.removeEventListener("keydown", this.onGlobalKeydown);
    },

    isTyping(element) {
      if (!element) return false;
      const tag = element.tagName;
      return (
        tag === "INPUT" ||
        tag === "TEXTAREA" ||
        tag === "SELECT" ||
        element.isContentEditable
      );
    },

    toggle() {
      if (this.open) {
        this.closePalette();
      } else {
        this.openPalette();
      }
    },

    openPalette() {
      this.open = true;
      this.query = "";
      this.activeIndex = 0;
      this.$nextTick(() => {
        if (this.$refs.input) this.$refs.input.focus();
      });
    },

    closePalette() {
      this.open = false;
    },

    onInput() {
      this.activeIndex = 0;
    },

    move(delta) {
      const count = this.filtered.length;
      if (!count) return;
      this.activeIndex = (this.activeIndex + delta + count) % count;
      this.scrollActiveIntoView();
    },

    select() {
      const item = this.filtered[this.activeIndex];
      if (item) window.location.href = item.href;
    },

    scrollActiveIntoView() {
      this.$nextTick(() => {
        if (!this.$refs.list) return;
        const active = this.$refs.list.querySelector('[data-active="true"]');
        if (active) active.scrollIntoView({ block: "nearest" });
      });
    },
  };
}
