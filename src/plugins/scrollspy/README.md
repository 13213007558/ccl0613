# Scrollspy

Automatically update navigation or list group components based on scroll position to indicate which link is currently active in the viewport.

[![npm](https://img.shields.io/badge/npm-v4.2.0-blue)](https://www.npmjs.com/package/@preline/scrollspy) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT) [![Demo](https://img.shields.io/badge/demo-online-brightgreen)](https://preline.co/plugins/scrollspy.html)

## Contents

- [Overview](#overview)
- [Installation](#installation)
- [Basic usage](#basic-usage)
- [Configuration Options](#configuration-options)
- [JavaScript API](#javascript-api)
- [Events](#events)
- [Common Patterns](#common-patterns)
  - [Pattern 1: Custom Scrollable Container](#pattern-1-custom-scrollable-container)
  - [Pattern 2: With Offset](#pattern-2-with-offset)
  - [Pattern 3: Long Document TOC with Sticky Sidebar, Nested Sections & Mobile Collapse](#pattern-3-long-document-toc-with-sticky-sidebar-nested-sections--mobile-collapse)
- [License](#license)

## Overview

The Scrollspy component automatically highlights navigation links based on the scroll position of the page. It tracks which section is currently visible in the viewport and updates the corresponding navigation item accordingly.

**Key Features:**
- Automatic navigation highlighting based on scroll position
- Customizable scroll offset
- Support for custom scrollable containers
- Programmatic control via JavaScript API
- Event system for scroll tracking
- Accessibility support

## Installation

To get started, install Scrollspy plugin via npm, else you can skip this step if you are already using Preline UI as a package.

```bash
npm i @preline/scrollspy
```

### CSS

Use [`@source`](https://tailwindcss.com/docs/functions-and-directives#source-directive) to register the plugin's JavaScript path for Tailwind CSS scanning, then [`@import`](https://tailwindcss.com/docs/functions-and-directives#import-directive) the plugin's CSS files into your Tailwind CSS file.

```css
@import "tailwindcss";

/* @preline/scrollspy */
@source "../node_modules/@preline/scrollspy/*.js";
@import "./node_modules/@preline/scrollspy/variants.css";
@import "./node_modules/@preline/scrollspy/theme.css";
```

### JavaScript

Include the JavaScript that powers the interactive elements near the end of your `</body>` tag:

```html
<script src="./node_modules/@preline/scrollspy/index.js"></script>
```

### Manual Initialization

Use the `non-auto` entry if you need manual initialization. In this mode, automatic initialization on page load is not included, so the component should be initialized explicitly.

```html
<script type="module">
  import HSScrollspy from "@preline/scrollspy/non-auto.mjs";

  new HSScrollspy(document.querySelector("#scrollspy"));
</script>
```

### Via Bundler

When using a bundler (Vite, webpack, etc.), import the plugin directly as an ES module.

`@preline/scrollspy` is the auto-init entry: it scans the DOM and initializes matching elements automatically.

```js
import "@preline/scrollspy";
```

`@preline/scrollspy/non-auto` is the manual entry: use it when you want explicit control over when initialization happens, either via `autoInit()` or by creating a specific instance yourself.

```js
import HSScrollspy from "@preline/scrollspy/non-auto";

HSScrollspy.autoInit();

// Or initialize a specific element manually
const el = document.querySelector("#scrollspy");
if (el) new HSScrollspy(el);
```

### TypeScript

This package ships with TypeScript type definitions. No additional `@types/` package is needed.

## Basic usage

The following example demonstrates the minimal HTML structure required for a scrollspy component. This is a base template without custom styling - you can apply your own CSS classes and styles as needed. The navigation links are automatically highlighted as you scroll through the sections.

```html
<div id="hs-scrollspy-scrollable-parent-first" class="max-h-96 overflow-y-auto">
  <div data-hs-scrollspy="#hs-scrollspy-first" class="flex flex-wrap gap-3">
    <a class="active" href="#hs-first">First</a>
    <a href="#hs-second">Second</a>
    <a href="#hs-third">Third</a>
    <a href="#hs-fourth">Fourth</a>
    <a href="#hs-fifth">Fifth</a>
  </div>

  <div id="hs-scrollspy-first">
    <div id="hs-first" class="h-48">
      First
    </div>
    <div id="hs-second" class="h-48">
      Second
    </div>
    <div id="hs-third" class="h-48">
      Third
    </div>
    <div id="hs-fourth" class="h-48">
      Fourth
    </div>
    <div id="hs-fifth" class="h-48">
      Fifth
    </div>
  </div>
</div>
```

**Structure Requirements:**
- `data-hs-scrollspy`: Required on the navigation container, must be a valid CSS selector pointing to the sections container
- Navigation links with `href` attributes pointing to section IDs
- Sections with matching `id` attributes
- `active` class on the initially active navigation link

**Initial State:**
- Add `active` class to the navigation link that corresponds to the initially visible section
- Ensure sections have sufficient height to enable scrolling

## Configuration Options

### Data Attributes

Data attributes are added directly to HTML elements to configure scrollspy behavior.

| Attribute | Target Element | Type | Default | Description |
| --- | --- | --- | --- | --- |
| `data-hs-scrollspy` | Navigation container | string (CSS selector) | - | A container containing sections. This must be a valid CSS selector pointing to the sections container. Should be added to the nav that contains Scrollspy links. |
| `data-hs-scrollspy-scrollable-parent` | Navigation container | string (CSS selector) | `"window"` | Specifies the element to be scrolled. This must be a valid CSS selector. Should be added to the nav that contains Scrollspy links. Defaults to `window` if not specified. |

### CSS Classes (Modifiers)

CSS class modifiers use Tailwind-style syntax with `--` prefix to control scrollspy behavior.

| Class Modifier | Target Element | Values | Default | Description |
| --- | --- | --- | --- | --- |
| `[--scrollspy-offset:*]` | Navigation container | number | `0` | Adds offset when scrolling to the section and to determine if the section is active. Useful for fixed headers or navigation bars. |

**Example:**
```html
<div data-hs-scrollspy="#hs-sections" --scrollspy-offset:100>
  <!-- Navigation links -->
</div>
```

### Tailwind Modifiers

| Name | Description |
| --- | --- |
| `hs-scrollspy-active:*` | A modifier that allows you to set Tailwind classes when the section is active for the corresponding link. |

## JavaScript API

The `HSScrollspy` object is available in the global `window` object after the plugin is loaded.

### Instance Methods

These methods are called on a scrollspy instance.

| Method | Parameters | Return Type | Description |
| --- | --- | --- | --- |
| `destroy()` | None | `void` | Destroys the scrollspy instance, removes all generated markup, classes, and event listeners. Use when removing scrollspy from DOM. |

### Static Methods

These methods are called directly on the `HSScrollspy` class.

| Method | Parameters | Return Type | Description |
| --- | --- | --- | --- |
| `HSScrollspy.getInstance(target, isInstance)` | `target`: `HTMLElement \| string` (CSS selector)<br>`isInstance`: `boolean` (optional) | `HTMLElement \| { id: string \| number, element: HSScrollspy } \| null` | Returns the scrollspy instance or element associated with the target. If `isInstance` is `true`, returns collection item object `{ id, element }` where `element` is the `HSScrollspy` instance. If `isInstance` is `false` or omitted, returns the DOM element (`HTMLElement`). Returns `null` if scrollspy instance is not found. |

### Usage Examples

**Example 1: Destroying scrollspy instance**
```javascript
const instance = HSScrollspy.getInstance('#hs-scrollspy', true);

if (instance) {
  const { element } = instance;
  const destroyBtn = document.querySelector('#hs-destroy-btn');

  destroyBtn.addEventListener('click', () => {
    element.destroy();
  });
}
```

**Example 2: Getting instance and using methods (recommended pattern)**
```javascript
// Get the scrollspy instance
const instance = HSScrollspy.getInstance('[data-hs-scrollspy="#hs-scrollspy"]', true);

if (instance) {
  const { element } = instance;

  // Access instance properties
  console.log('Scrollspy links:', element.links);
  console.log('Scrollspy sections:', element.sections);

  // Clean up when removing from DOM
  function removeScrollspy() {
    element.destroy();
  }
}
```

## Events

Scrollspy instances emit events that can be listened to for scroll tracking and custom behavior.

| Event Name | When Fired | Callback Parameter | Description |
| --- | --- | --- | --- |
| `on:beforeScroll` | Before scrolling begins | `HSScrollspy` (scrollspy instance) | Fires before scrolling to a section begins. Can return a Promise to delay scrolling until async operations complete. Useful for animations or other preparations. |

### Event Usage Example

```javascript
// Get scrollspy instance
const instance = HSScrollspy.getInstance('[data-hs-scrollspy="#hs-scrollspy"]', true);

if (instance) {
  const { element } = instance;
  const collapse = HSCollapse.getInstance('[data-hs-collapse="#hs-navbar-collapse"]', true);

  // Listen to beforeScroll event
  element.on('beforeScroll', (scrollspyInstance) => {
    return new Promise((resolve) => {
      if (collapse && collapse.element.el.classList.contains('open')) {
        collapse.element.hide();
        HSStaticMethods.afterTransition(collapse.element.content, () => resolve(true));
      } else {
        resolve(true);
      }
    });
  });
}
```

## Common Patterns

### Pattern 1: Custom Scrollable Container

Use scrollspy with a custom scrollable container instead of the window.

```html
<div id="hs-scrollable-container" class="max-h-96 overflow-y-auto">
  <nav data-hs-scrollspy="#hs-sections" data-hs-scrollspy-scrollable-parent="#hs-scrollable-container">
    <a href="#hs-section-first">Section 1</a>
    <a href="#hs-section-second">Section 2</a>
  </nav>
  
  <div id="hs-sections">
    <div id="hs-section-first">Content 1</div>
    <div id="hs-section-second">Content 2</div>
  </div>
</div>
```

### Pattern 2: With Offset

Add offset for fixed navigation bars.

```html
<nav data-hs-scrollspy="#hs-sections" --scrollspy-offset:100>
  <!-- Navigation links -->
</nav>
```

### Pattern 3: Long Document TOC with Sticky Sidebar, Nested Sections & Mobile Collapse

A complete table-of-contents example for long documents: sticky sidebar TOC on desktop, collapsible navigation on mobile, nested chapter/section hierarchy via `data-hs-scrollspy-group`, and `--scrollspy-offset` to account for a fixed header.

Requires both `@preline/scrollspy` and `@preline/collapse`.

```html
<!-- Fixed header (64 px tall — matches the scrollspy offset below) -->
<header class="sticky top-0 z-50 w-full h-16 bg-white border-b border-gray-200 dark:bg-neutral-900 dark:border-neutral-700">
  <!-- Header content -->
</header>

<!-- Scrollspy container — wraps sidebar + content so both are reachable -->
<div data-hs-scrollspy="#hs-doc-content" style="--scrollspy-offset: 80">

  <!-- ===== Sidebar TOC ===== -->
  <aside class="hidden lg:block lg:sticky lg:top-16 lg:h-[calc(100vh-4rem)] lg:overflow-y-auto lg:w-64 lg:shrink-0">
    <nav class="py-4 text-sm">
      <ul class="flex flex-col gap-1">
        <!-- Chapter 1 (parent group) -->
        <li data-hs-scrollspy-group>
          <a href="#hs-chapter-1"
             class="block px-4 py-1.5 font-medium text-gray-900 dark:text-white
                    hs-scrollspy-active:text-blue-600 dark:hs-scrollspy-active:text-blue-400">
            Chapter 1
          </a>
          <ul class="ms-4 mt-1 flex flex-col gap-0.5 border-s border-gray-200 dark:border-neutral-700">
            <li>
              <a href="#hs-section-1-1"
                 class="block px-3 py-1 text-gray-500 dark:text-neutral-400
                        hover:text-gray-900 dark:hover:text-white
                        hs-scrollspy-active:text-blue-600 dark:hs-scrollspy-active:text-blue-400
                        hs-scrollspy-active:border-s-2 hs-scrollspy-active:border-blue-600
                        hs-scrollspy-active:-ms-px">
                Section 1.1
              </a>
            </li>
            <li>
              <a href="#hs-section-1-2"
                 class="block px-3 py-1 text-gray-500 dark:text-neutral-400
                        hover:text-gray-900 dark:hover:text-white
                        hs-scrollspy-active:text-blue-600 dark:hs-scrollspy-active:text-blue-400
                        hs-scrollspy-active:border-s-2 hs-scrollspy-active:border-blue-600
                        hs-scrollspy-active:-ms-px">
                Section 1.2
              </a>
            </li>
          </ul>
        </li>

        <!-- Chapter 2 (parent group) -->
        <li data-hs-scrollspy-group>
          <a href="#hs-chapter-2"
             class="block px-4 py-1.5 font-medium text-gray-900 dark:text-white
                    hs-scrollspy-active:text-blue-600 dark:hs-scrollspy-active:text-blue-400">
            Chapter 2
          </a>
          <ul class="ms-4 mt-1 flex flex-col gap-0.5 border-s border-gray-200 dark:border-neutral-700">
            <li>
              <a href="#hs-section-2-1"
                 class="block px-3 py-1 text-gray-500 dark:text-neutral-400
                        hover:text-gray-900 dark:hover:text-white
                        hs-scrollspy-active:text-blue-600 dark:hs-scrollspy-active:text-blue-400
                        hs-scrollspy-active:border-s-2 hs-scrollspy-active:border-blue-600
                        hs-scrollspy-active:-ms-px">
                Section 2.1
              </a>
            </li>
            <li>
              <a href="#hs-section-2-2"
                 class="block px-3 py-1 text-gray-500 dark:text-neutral-400
                        hover:text-gray-900 dark:hover:text-white
                        hs-scrollspy-active:text-blue-600 dark:hs-scrollspy-active:text-blue-400
                        hs-scrollspy-active:border-s-2 hs-scrollspy-active:border-blue-600
                        hs-scrollspy-active:-ms-px">
                Section 2.2
              </a>
            </li>
          </ul>
        </li>
      </ul>
    </nav>
  </aside>

  <!-- ===== Mobile TOC toggle (uses Collapse) ===== -->
  <div class="lg:hidden border-b border-gray-200 dark:border-neutral-700">
    <button type="button"
            class="hs-collapse-toggle flex items-center w-full px-4 py-3 text-sm font-medium text-gray-700 dark:text-neutral-300"
            id="hs-toc-toggle"
            aria-expanded="false"
            aria-controls="hs-toc-collapse"
            data-hs-collapse="#hs-toc-collapse">
      <span class="hs-collapse-open:hidden">Show table of contents</span>
      <span class="hs-collapse-open:block hidden">Hide table of contents</span>
      <svg class="hs-collapse-open:hidden shrink-0 size-4 ms-auto" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="m6 9 6 6 6-6"/>
      </svg>
      <svg class="hs-collapse-open:block hidden shrink-0 size-4 ms-auto" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
        <path d="m18 15-6-6-6 6"/>
      </svg>
    </button>

    <div id="hs-toc-collapse"
         class="hs-collapse hidden w-full overflow-hidden transition-[height] duration-300 lg:block"
         aria-labelledby="hs-toc-toggle">
      <nav class="px-4 pb-3 text-sm">
        <!-- Same nav structure as sidebar, repeated for mobile -->
        <ul class="flex flex-col gap-1">
          <li data-hs-scrollspy-group>
            <a href="#hs-chapter-1" class="block py-1.5 font-medium text-gray-900 dark:text-white hs-scrollspy-active:text-blue-600">Chapter 1</a>
            <ul class="ms-4 flex flex-col gap-0.5">
              <li><a href="#hs-section-1-1" class="block py-1 text-gray-500 dark:text-neutral-400 hs-scrollspy-active:text-blue-600">Section 1.1</a></li>
              <li><a href="#hs-section-1-2" class="block py-1 text-gray-500 dark:text-neutral-400 hs-scrollspy-active:text-blue-600">Section 1.2</a></li>
            </ul>
          </li>
          <li data-hs-scrollspy-group>
            <a href="#hs-chapter-2" class="block py-1.5 font-medium text-gray-900 dark:text-white hs-scrollspy-active:text-blue-600">Chapter 2</a>
            <ul class="ms-4 flex flex-col gap-0.5">
              <li><a href="#hs-section-2-1" class="block py-1 text-gray-500 dark:text-neutral-400 hs-scrollspy-active:text-blue-600">Section 2.1</a></li>
              <li><a href="#hs-section-2-2" class="block py-1 text-gray-500 dark:text-neutral-400 hs-scrollspy-active:text-blue-600">Section 2.2</a></li>
            </ul>
          </li>
        </ul>
      </nav>
    </div>
  </div>

  <!-- ===== Document Content ===== -->
  <main id="hs-doc-content" class="max-w-3xl mx-auto px-4 py-8">
    <section id="hs-chapter-1" class="pt-8">
      <h2 class="text-2xl font-bold text-gray-900 dark:text-white">Chapter 1</h2>
      <p class="mt-2 text-gray-600 dark:text-neutral-400">Introduction to the first chapter.</p>
    </section>

    <section id="hs-section-1-1" class="pt-6" style="--scrollspy-offset: 80">
      <h3 class="text-xl font-semibold text-gray-800 dark:text-neutral-200">Section 1.1</h3>
      <p class="mt-2 text-gray-600 dark:text-neutral-400">Content for section 1.1 with enough height to enable scrolling.</p>
      <div class="h-96"></div>
    </section>

    <section id="hs-section-1-2" class="pt-6">
      <h3 class="text-xl font-semibold text-gray-800 dark:text-neutral-200">Section 1.2</h3>
      <p class="mt-2 text-gray-600 dark:text-neutral-400">Content for section 1.2.</p>
      <div class="h-96"></div>
    </section>

    <section id="hs-chapter-2" class="pt-8">
      <h2 class="text-2xl font-bold text-gray-900 dark:text-white">Chapter 2</h2>
      <p class="mt-2 text-gray-600 dark:text-neutral-400">Introduction to the second chapter.</p>
    </section>

    <section id="hs-section-2-1" class="pt-6">
      <h3 class="text-xl font-semibold text-gray-800 dark:text-neutral-200">Section 2.1</h3>
      <p class="mt-2 text-gray-600 dark:text-neutral-400">Content for section 2.1.</p>
      <div class="h-96"></div>
    </section>

    <section id="hs-section-2-2" class="pt-6">
      <h3 class="text-xl font-semibold text-gray-800 dark:text-neutral-200">Section 2.2</h3>
      <p class="mt-2 text-gray-600 dark:text-neutral-400">Content for section 2.2.</p>
      <div class="h-96"></div>
    </section>
  </main>
</div>
```

```javascript
// Auto-close mobile TOC when a scrollspy link is clicked
const scrollspyInstance = HSScrollspy.getInstance('[data-hs-scrollspy="#hs-doc-content"]', true);

if (scrollspyInstance) {
  const { element } = scrollspyInstance;
  const collapse = HSCollapse.getInstance('#hs-toc-collapse', true);

  element.on('beforeScroll', () => {
    return new Promise((resolve) => {
      if (collapse && collapse.element.el.classList.contains('open')) {
        collapse.element.hide();
        HSStaticMethods.afterTransition(collapse.element.content, () => resolve(true));
      } else {
        resolve(true);
      }
    });
  });
}
```

**Key points:**

- **Sticky sidebar** — `lg:sticky lg:top-16` keeps the TOC visible while scrolling on desktop. The `lg:h-[calc(100vh-4rem)]` with `overflow-y-auto` allows the TOC itself to scroll when it exceeds viewport height.
- **Nested sections** — `data-hs-scrollspy-group` on each chapter `<li>` causes the parent chapter link to also receive the `active` class when any of its child sections is active.
- **Mobile collapse** — The mobile TOC toggle uses the Collapse plugin (`hs-collapse-toggle` + `data-hs-collapse`). The `hidden` class hides the content on mobile; `lg:block` overrides this on desktop so the sidebar is always visible.
- **Offset** — `style="--scrollspy-offset: 80"` on the scrollspy container sets a global 80 px offset matching the fixed header height, preventing sections from scrolling underneath it. Individual sections can override the global offset with their own `style="--scrollspy-offset: *"` attribute.
- **Auto-close on scroll** — The `beforeScroll` event returns a Promise that waits for the Collapse hide animation to finish before allowing smooth scroll to begin.

## License

Copyright (c) 2024 Htmlstream.

Licensed under the [MIT License](https://opensource.org/licenses/MIT).
