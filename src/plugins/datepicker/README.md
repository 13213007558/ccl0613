# Advanced Datepicker

Create visually appealing and interactive datepickers in combination with the Datepicker JavaScript plugin.

[![npm](https://img.shields.io/badge/npm-v4.2.0-blue)](https://www.npmjs.com/package/@preline/datepicker) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT) [![Demo](https://img.shields.io/badge/demo-online-brightgreen)](https://preline.co/plugins/advanced-datepicker.html)

## Contents

- [Overview](#overview)
- [Installation](#installation)
- [Basic usage](#basic-usage)
- [Configuration Options](#configuration-options)
- [JavaScript API](#javascript-api)
- [Events](#events)
- [Common Patterns](#common-patterns)
- [Hotel Booking Form](#hotel-booking-form)
- [License](#license)

## Overview

The Advanced Datepicker component provides a comprehensive date selection interface with support for custom templates, multiple date formats, time selection, and integration with Vanilla Calendar Pro. It offers flexible configuration options for styling and behavior.

**Key Features:**
- Date and time selection
- Custom select inputs for months, years, and time
- Multiple date formats and locales
- Custom templates for arrows and time display
- Integration with Vanilla Calendar Pro
- Programmatic control via JavaScript API
- Utility classes support

## Installation

To get started, install Datepicker plugin via npm, else you can skip this step if you are already using Preline UI as a package.

```bash
npm i @preline/select @preline/datepicker
```

### CSS

Use [`@source`](https://tailwindcss.com/docs/functions-and-directives#source-directive) to register the plugin's JavaScript path for Tailwind CSS scanning, then [`@import`](https://tailwindcss.com/docs/functions-and-directives#import-directive) the plugin's CSS files into your Tailwind CSS file.

Use `styles.css` with `theme.css` for the default themed appearance:

```css
@import "tailwindcss";

/* @preline/select */
@source "../node_modules/@preline/select/*.js";
@import "./node_modules/@preline/select/variants.css";

/* @preline/datepicker */
@source "../node_modules/@preline/datepicker/*.js";
@import "./node_modules/@preline/datepicker/variants.css";
@import "./node_modules/@preline/datepicker/styles.css";
@import "./node_modules/@preline/datepicker/theme.css";
```

Use `styles-utility.css` instead when you plan to style the datepicker entirely with Tailwind utility classes. In this case `theme.css` is not needed:

```css
@import "tailwindcss";

/* @preline/select */
@source "../node_modules/@preline/select/*.js";
@import "./node_modules/@preline/select/variants.css";
@import "./node_modules/@preline/select/theme.css";

/* @preline/datepicker */
@source "../node_modules/@preline/datepicker/*.js";
@import "./node_modules/@preline/datepicker/variants.css";
@import "./node_modules/@preline/datepicker/styles-utility.css";
```

`@preline/select` is required for styling the embedded select dropdowns used in `custom-select` mode.

### JavaScript

Include the JavaScript that powers the interactive elements near the end of your `</body>` tag:

```html
<script src="./node_modules/@preline/datepicker/index.js"></script>
```

### Manual Initialization

Use the `non-auto` entry if you need manual initialization. In this mode, automatic initialization on page load is not included, so the component should be initialized explicitly.

```html
<script type="module">
  import HSDatepicker from "@preline/datepicker/non-auto.mjs";

  new HSDatepicker(document.querySelector("#datepicker"));
</script>
```

### Via Bundler

When using a bundler (Vite, webpack, etc.), import the plugin directly as an ES module. `vanilla-calendar-pro` and the Advanced Select plugin are bundled inside `@preline/datepicker`, so no separate imports are needed.

`@preline/datepicker` is the auto-init entry: it scans the DOM and initializes matching elements automatically.

```js
import "@preline/datepicker";
```

`@preline/datepicker/non-auto` is the manual entry: use it when you want explicit control over when initialization happens, either via `autoInit()` or by creating a specific instance yourself.

```js
import HSDatepicker from "@preline/datepicker/non-auto";

HSDatepicker.autoInit();

// Or initialize a specific element manually
const el = document.querySelector("#datepicker");
if (el) new HSDatepicker(el);
```

### TypeScript

This package ships with TypeScript type definitions. No additional `@types/` package is needed.

## Basic usage

The following example demonstrates the minimal HTML structure required for an advanced datepicker component. This is a base template without custom styling - you can apply your own CSS classes and styles as needed. The datepicker appears when the input is focused.

```html
<input
  class="hs-datepicker"
  type="text" placeholder="" 
  readonly
  data-hs-datepicker='{
    "type": "default",
    "dateMax": "2050-12-31",
    "styles": {
      "week": "vc-week",
      "weekDay": "vc-week__day",
      "dates": "vc-dates",
      "date": "vc-date",
      "arrowPrev": "vc-arrow vc-arrow_prev",
      "arrowNext": "vc-arrow vc-arrow_next"
    },
    "mode": "custom-select"
  }'>
```

**Structure Requirements:**
- `hs-datepicker`: Required class on the input element
- `data-hs-datepicker`: Required attribute containing configuration options as JSON
- `readonly` attribute on the input to prevent manual editing
- `type="text"` on the input element

**Initial State:**
- Input field is empty by default
- Datepicker appears when input is focused or clicked

## Configuration Options

### Data Options

> **Note:** This component requires the use of the [Vanilla Calendar Pro](https://vanilla-calendar.pro/) plugin. Most options available in the plugin are available in our wrapper. Check [Vanilla Calendar Pro Options](https://vanilla-calendar.pro/docs/reference/settings/) for more details.

Data options are specified in the `data-hs-datepicker` attribute as a JSON object.

| Option | Target Element | Type | Default | Description |
| --- | --- | --- | --- | --- |
| `data-hs-datepicker` | Input element | - | - | Activate a Datepicker by specifying on an element. Should be added to the element itself. |
| `:mode` | Inside `data-hs-datepicker` | `"default"` \| `"custom-select"` | `"default"` | This option allows you to specify the operational mode of the datepicker. `default` uses standard layout provided by Vanilla Calendar Pro. `custom-select` activates custom select inputs for months, years and time elements. |
| `:applyUtilityClasses` | Inside `data-hs-datepicker` | boolean | `false` | Specifies whether to apply utility classes to the datepicker. If set to `true`, the datepicker receives utility classes based on the `primary` theme. |
| `:inputModeOptions.dateSeparator` | Inside `data-hs-datepicker` | string | `"."` | Specifies the character used to separate the year, month, and day in the date format displayed in the input field. E.g., `/` produces a date format like `2024/01/22`. |
| `:inputModeOptions.itemsSeparator` | Inside `data-hs-datepicker` | string | `", "` | Specifies the character or string used to separate multiple date entries in the input field when multiple dates are selected. E.g., `\|` produces a format like `2024-01-22 \| 2024-01-23`. |
| `:styles.customSelect.shared` | Inside `data-hs-datepicker` | object | - | Defines shared styling configurations for Advanced Custom Select components. These styles are consistently applied to all instances of the Advanced Custom Select within the wrapper. See [Advanced Select Options](advanced-select.md#js-data-options) for available options. |
| `:styles.customSelect.months` | Inside `data-hs-datepicker` | object | - | Defines additional styling configurations specifically for the "months" instance of the Advanced Custom Select. See [Advanced Select Options](advanced-select.md#js-data-options) for available options. |
| `:styles.customSelect.years` | Inside `data-hs-datepicker` | object | - | Defines additional styling configurations specifically for the "years" instance of the Advanced Custom Select. See [Advanced Select Options](advanced-select.md#js-data-options) for available options. |
| `:styles.customSelect.hours` | Inside `data-hs-datepicker` | object | - | Defines additional styling configurations specifically for the "hours" instance of the Advanced Custom Select. See [Advanced Select Options](advanced-select.md#js-data-options) for available options. |
| `:styles.customSelect.minutes` | Inside `data-hs-datepicker` | object | - | Defines additional styling configurations specifically for the "minutes" instance of the Advanced Custom Select. See [Advanced Select Options](advanced-select.md#js-data-options) for available options. |
| `:styles.customSelect.meridiem` | Inside `data-hs-datepicker` | object | - | Defines additional styling configurations specifically for the "meridiem" instance of the Advanced Custom Select. See [Advanced Select Options](advanced-select.md#js-data-options) for available options. |
| `:templates.time` | Inside `data-hs-datepicker` | string | - | Allows to define a custom HTML template for rendering the time selection interface within the datepicker. |
| `:templates.arrowPrev` | Inside `data-hs-datepicker` | string | - | Allows to define a custom HTML template for the "previous" navigation arrow in the datepicker. |
| `:templates.arrowNext` | Inside `data-hs-datepicker` | string | - | Allows to define a custom HTML template for the "next" navigation arrow in the datepicker. |
| `:dateFormat` | Inside `data-hs-datepicker` | string | - | Allows to define a custom date format. |
| `:dateLocale` | Inside `data-hs-datepicker` | string | - | Allows to define the locale for the datepicker. |
| `:replaceTodayWithText` | Inside `data-hs-datepicker` | boolean | - | Replace the current day name with the text "Today". |

**Example:**
```html
<input
  class="hs-datepicker"
  type="text"
  readonly
  data-hs-datepicker='{
    "mode": "custom-select",
    "dateFormat": "YYYY-MM-DD",
    "dateLocale": "en",
    "inputModeOptions": {
      "dateSeparator": "/"
    }
  }'>
```

### Tailwind Modifiers

| Name | Description |
| --- | --- |
| `hs-vc-date-today:*` | A modifier that applies Tailwind classes to the current date (marked as "today") using the attribute `data-vc-date-today`. |
| `hs-vc-date-selected:*` | A modifier that applies Tailwind classes to the selected dates using the attribute `data-vc-date-selected`. |
| `hs-vc-date-weekend:*` | A modifier that applies Tailwind classes to weekend dates using the attribute `data-vc-date-weekend`. |
| `hs-vc-week-day-off:*` | A modifier that applies Tailwind classes to weekdays marked as "day off" using the attribute `data-vc-week-day-off`. |
| `hs-vc-date-month-prev:*` | A modifier that applies Tailwind classes to dates belonging to the previous month using the class `data-vc-date-month="prev"`. |
| `hs-vc-date-month-next:*` | A modifier that applies Tailwind classes to dates belonging to the next month using the attribute `data-vc-date-month="next"`. |
| `hs-vc-calendar-selected-middle:*` | A modifier that applies Tailwind classes to dates that are in the middle of a selected range using the attribute `data-vc-date-selected="middle"`. |
| `hs-vc-calendar-selected-first:*` | A modifier that applies Tailwind classes to the first date in a selected range using the attribute `data-vc-date-selected="first"`. |
| `hs-vc-calendar-selected-last:*` | A modifier that applies Tailwind classes to the last date in a selected range using the attribute `data-vc-date-selected="last"`. |
| `hs-vc-months-month-selected:*` | A modifier that applies Tailwind classes to the currently selected month using the attribute `data-vc-months-month-selected`. |
| `hs-vc-years-year-selected:*` | A modifier that applies Tailwind classes to the currently selected year using the attribute `data-vc-years-year-selected`. |

## JavaScript API

> **Note:** This component requires the use of the [Vanilla Calendar Pro](https://vanilla-calendar.pro/) plugin. Most methods available in the plugin are available through our wrapper. Check [Vanilla Calendar Pro Methods](https://vanilla-calendar.pro/docs/reference/methods/) for more details.

The `HSDatepicker` object is available in the global `window` object after the plugin is loaded. Most methods from Vanilla Calendar Pro are available through the wrapper.

### Instance Methods

These methods are called on a datepicker instance.

| Method | Parameters | Return Type | Description |
| --- | --- | --- | --- |
| `getCurrentState()` | None | `{ selectedDates: DatesArr, selectedTime: string }` | Returns the current state of the datepicker including selected dates and time. |
| `formatDate(date, format)` | `date`: `string \| number \| Date`<br>`format`: `string` (optional) | `string` | Formats a date according to the specified format or the datepicker's default format. |
| `destroy()` | None | `void` | Destroys the datepicker instance, removes all generated markup, classes, and event listeners. Use when removing datepicker from DOM. |

### Static Methods

These methods are called directly on the `HSDatepicker` class.

| Method | Parameters | Return Type | Description |
| --- | --- | --- | --- |
| `HSDatepicker.getInstance(target, isInstance)` | `target`: `HTMLElement \| string` (CSS selector)<br>`isInstance`: `boolean` (optional) | `HTMLElement \| { id: string \| number, element: HSDatepicker } \| null` | Returns the datepicker instance or element associated with the target. If `isInstance` is `true`, returns collection item object `{ id, element }` where `element` is the `HSDatepicker` instance. If `isInstance` is `false` or omitted, returns the DOM element (`HTMLElement`). Returns `null` if datepicker instance is not found. |

### Usage Examples

**Example 1: Getting current state**
```javascript
// Get the datepicker instance
const instance = HSDatepicker.getInstance('.hs-datepicker', true);

if (instance) {
  const { element } = instance;
  // Get current state
  const state = element.getCurrentState();

  console.log('Selected dates:', state.selectedDates);
  console.log('Selected time:', state.selectedTime);
}
```

**Example 2: Formatting dates**
```javascript
const instance = HSDatepicker.getInstance('.hs-datepicker', true);

if (instance) {
  const { element } = instance;
  // Format a date
  const formatted = element.formatDate(new Date(), 'YYYY-MM-DD');

  console.log('Formatted date:', formatted);
}
```

**Example 3: Destroying datepicker instance**
```javascript
const instance = HSDatepicker.getInstance('.hs-datepicker', true);

if (instance) {
  const { element } = instance;
  const removeBtn = document.querySelector('#hs-remove-btn');

  removeBtn.addEventListener('click', () => {
    // Clean up before removing from DOM
    element.destroy();
    // Now safe to remove the element
    document.querySelector('.hs-datepicker').remove();
  });
}
```

## Events

Datepicker instances emit events that can be listened to for date selection lifecycle hooks.

| Event Name | When Fired | Callback Parameter | Description |
| --- | --- | --- | --- |
| `on:change` | When the selected date or time changes | `{ selectedDates: string[], selectedTime: string }` (current selection state) | Fires after the user picks a date or changes the time. The payload matches the shape returned by `getCurrentState()`. |

### Event Usage Example

```javascript
// Get datepicker instance
const instance = HSDatepicker.getInstance('.hs-datepicker', true);

if (instance) {
  const { element } = instance;

  // Listen for date or time changes
  element.on('change', ({ selectedDates, selectedTime }) => {
    console.log('Selected dates:', selectedDates);
    console.log('Selected time:', selectedTime);
    // Update dependent fields, validate form, etc.
  });
}
```

## Common Patterns

### Pattern 1: Custom Select Mode

Use custom select inputs for months, years, and time.

```html
<input
  class="hs-datepicker"
  type="text"
  readonly
  data-hs-datepicker='{
    "mode": "custom-select"
  }'>
```

### Pattern 2: Custom Date Format

Set a custom date format and separator.

```html
<input
  class="hs-datepicker"
  type="text"
  readonly
  data-hs-datepicker='{
    "dateFormat": "YYYY-MM-DD",
    "inputModeOptions": {
      "dateSeparator": "/"
    }
  }'>
```

### Pattern 3: Date Range Selection

Select a start and end date using `selectionDatesMode: "multiple-ranged"`.

```html
<input
  class="hs-datepicker"
  type="text"
  readonly
  data-hs-datepicker='{
    "selectionDatesMode": "multiple-ranged",
    "dateFormat": "YYYY-MM-DD",
    "inputModeOptions": {
      "dateSeparator": " – "
    }
  }'>
```

## Hotel Booking Form

The following example demonstrates a complete hotel booking form with check-in / check-out date range selection, guest count controls, and a themed calendar. It uses `selectionDatesMode: "multiple-ranged"` so the user picks both nights in a single calendar, plus custom CSS variables to give the calendar a warm, hospitality-oriented look.

### HTML

```html
<!-- Hotel Booking Card -->
<div class="max-w-lg mx-auto bg-white rounded-2xl shadow-xl border border-gray-100 overflow-hidden">
  <!-- Header -->
  <div class="bg-gradient-to-r from-amber-500 to-orange-500 px-6 py-5">
    <h2 class="text-xl font-bold text-white">Book Your Stay</h2>
    <p class="text-amber-100 text-sm mt-1">Select your dates and guest details</p>
  </div>

  <form class="p-6 space-y-5" id="hotel-booking-form">
    <!-- Date Range Picker -->
    <div>
      <label class="block text-sm font-semibold text-gray-700 mb-2">
        <svg class="inline-block size-4 me-1 -mt-0.5" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="18" x="3" y="4" rx="2" ry="2"/><line x1="16" x2="16" y1="2" y2="6"/><line x1="8" x2="8" y1="2" y2="6"/><line x1="3" x2="21" y1="10" y2="10"/></svg>
        Check-in / Check-out
      </label>
      <div class="relative">
        <input
          id="hotel-date-range"
          class="hs-datepicker w-full py-3 px-4 pe-10 block bg-gray-50 border border-gray-200 rounded-xl text-sm text-gray-800 focus:border-amber-500 focus:ring-amber-500 placeholder:text-gray-400"
          type="text"
          placeholder="Select dates"
          readonly
          data-hs-datepicker='{
            "selectionDatesMode": "multiple-ranged",
            "mode": "custom-select",
            "dateFormat": "MMM DD, YYYY",
            "dateMin": "today",
            "displayMonthsCount": 2,
            "inputModeOptions": {
              "dateSeparator": "  →  "
            },
            "styles": {
              "week": "vc-week",
              "weekDay": "vc-week__day",
              "dates": "vc-dates",
              "date": "vc-date",
              "arrowPrev": "vc-arrow vc-arrow_prev",
              "arrowNext": "vc-arrow vc-arrow_next"
            },
            "templates": {
              "arrowPrev": "<button type=\"button\"><svg class=\"size-5\" xmlns=\"http://www.w3.org/2000/svg\" width=\"24\" height=\"24\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><path d=\"m15 18-6-6 6-6\"/></svg></button>",
              "arrowNext": "<button type=\"button\"><svg class=\"size-5\" xmlns=\"http://www.w3.org/2000/svg\" width=\"24\" height=\"24\" viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"2\" stroke-linecap=\"round\" stroke-linejoin=\"round\"><path d=\"m9 18 6-6-6-6\"/></svg></button>"
            }
          }'>
        <div class="absolute top-1/2 inset-e-3 -translate-y-1/2 pointer-events-none">
          <svg class="shrink-0 size-4 text-gray-400" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/></svg>
        </div>
      </div>
    </div>

    <!-- Guest Selection Row -->
    <div class="grid grid-cols-2 gap-4">
      <!-- Adults -->
      <div>
        <label class="block text-sm font-semibold text-gray-700 mb-2">
          <svg class="inline-block size-4 me-1 -mt-0.5" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
          Adults
        </label>
        <div class="flex items-center bg-gray-50 border border-gray-200 rounded-xl overflow-hidden">
          <button type="button" class="guest-btn px-3.5 py-2.5 text-gray-500 hover:text-amber-600 hover:bg-amber-50 transition-colors" data-target="adults" data-action="decrease">
            <svg class="size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M5 12h14"/></svg>
          </button>
          <input id="adults" type="number" min="1" max="10" value="2" class="w-full text-center text-sm font-medium text-gray-800 bg-transparent border-0 focus:ring-0 focus:outline-none [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none [-moz-appearance:textfield]" readonly>
          <button type="button" class="guest-btn px-3.5 py-2.5 text-gray-500 hover:text-amber-600 hover:bg-amber-50 transition-colors" data-target="adults" data-action="increase">
            <svg class="size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M5 12h14"/><path d="M12 5v14"/></svg>
          </button>
        </div>
      </div>

      <!-- Children -->
      <div>
        <label class="block text-sm font-semibold text-gray-700 mb-2">
          <svg class="inline-block size-4 me-1 -mt-0.5" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
          Children
        </label>
        <div class="flex items-center bg-gray-50 border border-gray-200 rounded-xl overflow-hidden">
          <button type="button" class="guest-btn px-3.5 py-2.5 text-gray-500 hover:text-amber-600 hover:bg-amber-50 transition-colors" data-target="children" data-action="decrease">
            <svg class="size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M5 12h14"/></svg>
          </button>
          <input id="children" type="number" min="0" max="6" value="0" class="w-full text-center text-sm font-medium text-gray-800 bg-transparent border-0 focus:ring-0 focus:outline-none [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none [-moz-appearance:textfield]" readonly>
          <button type="button" class="guest-btn px-3.5 py-2.5 text-gray-500 hover:text-amber-600 hover:bg-amber-50 transition-colors" data-target="children" data-action="increase">
            <svg class="size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M5 12h14"/><path d="M12 5v14"/></svg>
          </button>
        </div>
      </div>
    </div>

    <!-- Night Count Display -->
    <div id="night-summary" class="hidden rounded-xl bg-amber-50 border border-amber-200 px-4 py-3">
      <div class="flex items-center justify-between text-sm">
        <span class="text-amber-800 font-medium">
          <svg class="inline-block size-4 me-1 -mt-0.5" xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/></svg>
          <span id="night-count-text">0 nights</span>
        </span>
        <span class="text-amber-600 text-xs" id="date-range-text"></span>
      </div>
    </div>

    <!-- Submit Button -->
    <button type="submit" class="w-full py-3 px-4 bg-gradient-to-r from-amber-500 to-orange-500 text-white text-sm font-semibold rounded-xl hover:from-amber-600 hover:to-orange-600 focus:outline-none focus:ring-2 focus:ring-amber-500 focus:ring-offset-2 transition-all disabled:opacity-50 disabled:pointer-events-none">
      Check Availability
    </button>
  </form>
</div>
```

### Themed Calendar CSS

Add these styles to customize the calendar with a warm hotel-booking theme. They override the default `vc-*` classes from `styles.css`:

```css
/* Hotel-themed datepicker overrides */

/* Calendar container */
.hotel-calendar .vc {
  @apply bg-white border-0 shadow-none rounded-2xl;
}

/* Week header (Mon–Sun) */
.hotel-calendar .vc-week__day {
  @apply text-xs font-semibold uppercase tracking-wider text-amber-700;
}

/* Weekend column */
.hotel-calendar .vc-week__day:hs-vc-week-day-off:* {
  @apply text-orange-400;
}

/* Individual date cell */
.hotel-calendar .vc-date {
  @apply text-sm font-medium text-gray-700 rounded-lg;
}

/* Today highlight */
.hotel-calendar .vc-date:hs-vc-date-today:* {
  @apply bg-amber-100 text-amber-800 font-bold;
}

/* Selected range endpoints (check-in / check-out) */
.hotel-calendar .vc-date:hs-vc-calendar-selected-first:*,
.hotel-calendar .vc-date:hs-vc-calendar-selected-last:* {
  @apply bg-amber-500 text-white font-bold;
}

.hotel-calendar .vc-date:hs-vc-calendar-selected-first:*::before,
.hotel-calendar .vc-date:hs-vc-calendar-selected-last:*::before {
  @apply bg-amber-500;
}

/* Middle of the selected range (nights between check-in and check-out) */
.hotel-calendar .vc-date:hs-vc-calendar-selected-middle:* {
  @apply bg-amber-100 text-amber-900;
}

/* Hover state on dates */
.hotel-calendar .vc-date:hover {
  @apply text-amber-600;
}

.hotel-calendar .vc-date:hover::before {
  @apply border-amber-400;
}

/* Disabled dates (past dates, etc.) */
.hotel-calendar .vc-date:hs-vc-date-month-prev:*,
.hotel-calendar .vc-date:hs-vc-date-month-next:* {
  @apply text-gray-300;
}

/* Navigation arrows */
.hotel-calendar .vc-arrow {
  @apply size-9 rounded-xl text-amber-600 hover:bg-amber-50;
}

/* Month/Year select dropdowns */
.hotel-calendar .vc-month,
.hotel-calendar .vc-year {
  @apply text-gray-800 font-semibold;
}
```

### JavaScript (Guest Counter & Night Summary)

```html
<script>
  // Guest counter buttons
  document.querySelectorAll('.guest-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      const input = document.getElementById(btn.dataset.target);
      const min = parseInt(input.getAttribute('min'));
      const max = parseInt(input.getAttribute('max'));
      const current = parseInt(input.value);

      if (btn.dataset.action === 'increase' && current < max) {
        input.value = current + 1;
      } else if (btn.dataset.action === 'decrease' && current > min) {
        input.value = current - 1;
      }
    });
  });

  // Night count summary from datepicker change event
  const dateInput = document.getElementById('hotel-date-range');

  if (dateInput) {
    // Wait for plugin to initialize, then listen for changes
    const tryBind = setInterval(() => {
      const instance = window.HSDatepicker?.getInstance(dateInput, true);
      if (!instance) return;
      clearInterval(tryBind);

      instance.element.on('change', ({ selectedDates }) => {
        const summary = document.getElementById('night-summary');
        const nightText = document.getElementById('night-count-text');
        const rangeText = document.getElementById('date-range-text');

        if (selectedDates.length === 2) {
          const start = new Date(selectedDates[0]);
          const end = new Date(selectedDates[1]);
          const nights = Math.round((end - start) / (1000 * 60 * 60 * 24));

          summary.classList.remove('hidden');
          nightText.textContent = `${nights} night${nights !== 1 ? 's' : ''}`;
          rangeText.textContent = `${selectedDates[0]} → ${selectedDates[1]}`;
        } else {
          summary.classList.add('hidden');
        }
      });
    }, 100);
  }

  // Form submit
  document.getElementById('hotel-booking-form')?.addEventListener('submit', (e) => {
    e.preventDefault();

    const dateRange = document.getElementById('hotel-date-range').value;
    const adults = document.getElementById('adults').value;
    const children = document.getElementById('children').value;

    console.log('Booking:', { dateRange, adults, children });
    // Send to your booking API
  });
</script>
```

### Key Configuration Explained

| Option | Value | Purpose |
| --- | --- | --- |
| `selectionDatesMode` | `"multiple-ranged"` | Lets the user select check-in and check-out as a range |
| `mode` | `"custom-select"` | Renders month/year as dropdown selects for compact navigation |
| `dateFormat` | `"MMM DD, YYYY"` | Displays dates like `Jun 14, 2026` for readability |
| `dateMin` | `"today"` | Prevents selecting past dates |
| `displayMonthsCount` | `2` | Shows two months side by side for easier range selection |
| `inputModeOptions.dateSeparator` | `"  →  "` | Visually separates check-in and check-out in the input |

## License

Copyright (c) 2024 Htmlstream.

Licensed under the [MIT License](https://opensource.org/licenses/MIT).
