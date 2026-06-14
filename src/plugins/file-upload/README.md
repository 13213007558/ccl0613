# File Upload

Tailwind CSS File Upload plugin using Dropzone library to enable drag-and-drop functionality, previews, and progress bars.

[![npm](https://img.shields.io/badge/npm-v4.2.0-blue)](https://www.npmjs.com/package/@preline/file-upload) [![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT) [![Demo](https://img.shields.io/badge/demo-online-brightgreen)](https://preline.co/plugins/file-upload.html)

## Contents

- [Overview](#overview)
- [Installation](#installation)
- [Basic usage](#basic-usage)
- [Configuration Options](#configuration-options)
- [JavaScript API](#javascript-api)
- [Events](#events)
- [Common Patterns](#common-patterns)
- [Failure & Retry Example](#failure--retry-example)
- [License](#license)

## Overview

The File Upload component provides a drag-and-drop file upload interface with preview functionality, progress tracking, and integration with Dropzone.js. It supports multiple file uploads, file type validation, and customizable preview templates.

**Key Features:**
- Drag-and-drop file upload
- File previews with thumbnails
- Upload progress tracking
- Multiple file support
- File type and extension validation
- Integration with Dropzone.js
- Programmatic control via JavaScript API
- Event system for upload tracking

## Installation

To get started, install File Upload plugin via npm, else you can skip this step if you are already using Preline UI as a package.

```bash
npm i lodash dropzone @preline/file-upload
```

### CSS

Use [`@source`](https://tailwindcss.com/docs/functions-and-directives#source-directive) to register the plugin's JavaScript path for Tailwind CSS scanning, then [`@import`](https://tailwindcss.com/docs/functions-and-directives#import-directive) the plugin's CSS files into your Tailwind CSS file.

```css
@import "tailwindcss";

/* @preline/file-upload */
@source "../node_modules/@preline/file-upload/*.js";
@import "./node_modules/@preline/file-upload/variants.css";
@import "./node_modules/@preline/file-upload/theme.css";
```

### JavaScript

Include the JavaScript that powers the interactive elements near the end of your `</body>` tag:

```html
<script src="./node_modules/lodash/lodash.min.js"></script>
<script src="./node_modules/dropzone/dist/dropzone-min.js"></script>
<script src="./node_modules/@preline/file-upload/index.js"></script>
```

### Manual Initialization

Use the `non-auto` entry if you need manual initialization. In this mode, automatic initialization on page load is not included, so the component should be initialized explicitly.

```html
<script src="./node_modules/lodash/lodash.min.js"></script>
<script src="./node_modules/dropzone/dist/dropzone-min.js"></script>
<script type="module">
  import HSFileUpload from "@preline/file-upload/non-auto.mjs";

  new HSFileUpload(document.querySelector("#file-upload"));
</script>
```

### Via Bundler

When using a bundler (Vite, webpack, etc.), import the plugin directly as an ES module. `Dropzone` and `_` (Lodash) are referenced as globals, so expose them on `window` before importing the plugin.

`@preline/file-upload` is the auto-init entry: it scans the DOM and initializes matching elements automatically.

```js
import _ from "lodash";
window._ = _;
import Dropzone from "dropzone";
window.Dropzone = Dropzone;

import "@preline/file-upload";
```

`@preline/file-upload/non-auto` is the manual entry: use it when you want explicit control over when initialization happens, either via `autoInit()` or by creating a specific instance yourself.

```js
import _ from "lodash";
window._ = _;
import Dropzone from "dropzone";
window.Dropzone = Dropzone;

import HSFileUpload from "@preline/file-upload/non-auto";

HSFileUpload.autoInit();

// Or initialize a specific element manually
const el = document.querySelector("#file-upload");
if (el) new HSFileUpload(el);
```

### TypeScript

This package ships with TypeScript type definitions. No additional `@types/` package is needed.

## Basic usage

The following example demonstrates the minimal HTML structure required for a file upload component. This is a base template without custom styling - you can apply your own CSS classes and styles as needed. The component supports drag-and-drop and file previews.

```html
<div id="hs-file-upload-first" data-hs-file-upload='{
  "url": "/upload"
}'>
  <template data-hs-file-upload-preview>
    <button type="button" data-hs-file-upload-remove>
      Delete!
    </button>
    <span data-hs-file-upload-file-icon>
      <img class="hidden" data-dz-thumbnail />
    </span>
    <div>
      <span data-hs-file-upload-file-name></span>.<span data-hs-file-upload-file-ext></span>
    </div>
    <div data-hs-file-upload-file-size></div>
    <div role="progressbar" aria-valuenow="0" aria-valuemin="0" aria-valuemax="100" data-hs-file-upload-progress-bar>
      <div style="width: 0" data-hs-file-upload-progress-bar-pane></div>
    </div>
    <span data-hs-file-upload-progress-bar-value>0</span>%
  </template>

  <div class="cursor-pointer" data-hs-file-upload-trigger>
    Drop your file here or browse
  </div>

  <div data-hs-file-upload-previews></div>
</div>
```

**Structure Requirements:**
- `data-hs-file-upload`: Required on the container element, contains configuration options
- `data-hs-file-upload-preview`: Required template element for file previews (should be a `<template>` element)
- `data-hs-file-upload-trigger`: Required clickable element for file selection
- `data-hs-file-upload-previews`: Required container for file preview items
- Various data attributes for preview elements (file name, extension, size, progress, etc.)

**Initial State:**
- Upload trigger is visible
- Previews container is empty
- Template is hidden (it's a template element)

## Configuration Options

### Data Options

> **Note:** Please note that this component requires the use of the [Dropzone.js](https://www.dropzone.dev/) plugin. Most options available in the plugin are available in our wrapper.

Data options are specified in the `data-hs-file-upload` attribute as a JSON object.

| Option | Target Element | Type | Default | Description |
| --- | --- | --- | --- | --- |
| `data-hs-file-upload` | Container | - | - | Activate a File Upload by specifying on an element. Should be added to the container. |
| `:url` | Inside `data-hs-file-upload` | string | - | The URL where files will be uploaded. Required for file upload functionality. |
| `:extensions` | Inside `data-hs-file-upload` | object | Includes markup. See the code. | A list of extensions and associated icons that will be added inside the container with the `data-hs-file-upload-file-icon` selector if they match the extension name. |
| `:autoHideTrigger` | Inside `data-hs-file-upload` | boolean | `false` | If the attribute value is `true`, then `data-hs-file-upload-trigger` will disappear if at least one item is added to the upload and will appear if more than one item is not in the upload. |
| `:singleton` | Inside `data-hs-file-upload` | boolean | `false` | If the attribute value is `true`, then the plugin will remove any previously uploaded file. It needs for emulate simple input file behavior (only one file at a time). |

**Example:**
```html
<div data-hs-file-upload='{
  "url": "/api/upload",
  "autoHideTrigger": true,
  "singleton": false
}'>
  <!-- File upload structure -->
</div>
```

### Required CSS Classes / Data Attributes

These data attributes define the structure and must be present for the file upload to function.

| Data Attribute | Required On | Purpose |
| --- | --- | --- |
| `data-hs-file-upload-trigger` | Clickable element | Determines which element inside the initialized element will act as a clickable element for file selection. |
| `data-hs-file-upload-previews` | Container element | Determines which element inside the initialized element will act as a wrapper for uploaded items. |
| `data-hs-file-upload-preview` | Template element | Determines which element inside the initialized element will act as a template for the uploading item. Should be a `template` HTML element. |

### Optional CSS Classes / Data Attributes

| Data Attribute | Required On | Purpose |
| --- | --- | --- |
| `data-hs-file-upload-clear` | Button element | Determines which element inside the initialized element will act as a button that deletes all files. |
| `data-hs-file-upload-file-icon` | Element inside preview | Determines which element inside the uploading item will act as a wrapper for the file icon defined in the `extensions` property. |
| `data-hs-file-upload-file-name` | Element inside preview | Determines which element inside the uploading item will act as a wrapper for the file name. |
| `data-hs-file-upload-file-ext` | Element inside preview | Determines which element inside the uploading item will act as a wrapper for the file extension. |
| `data-hs-file-upload-file-size` | Element inside preview | Determines which element inside the uploading item will act as a wrapper for the file size. |
| `data-hs-file-upload-remove` | Button element inside preview | Determines which element inside the uploading item will act as a remove button. |
| `data-hs-file-upload-reload` | Button element inside preview | Determines which element inside the uploading item will act as a re-upload button. |
| `data-hs-file-upload-progress-bar` | Element inside preview | Determines which element inside the uploading item will act as a progressbar. |
| `data-hs-file-upload-progress-bar-pane` | Element inside preview | Determines which element inside the uploading item will act as a progressbar pane, which width will dynamically increase during the uploading process. |
| `data-hs-file-upload-progress-bar-value` | Element inside preview | Determines which element inside the uploading item will act as a current progress value, which will dynamically increase during the uploading process. |

### Tailwind Modifiers

| Name | Description |
| --- | --- |
| `hs-file-upload-complete:*` | A modifier that allows you to set Tailwind classes to items that successfully uploaded. |

## JavaScript API

The `HSFileUpload` object is available in the global `window` object after the plugin is loaded.

### Instance Methods

These methods are called on a file upload instance.

| Method | Parameters | Return Type | Description |
| --- | --- | --- | --- |
| `destroy()` | None | `void` | Destroys the file upload instance, removes all generated markup, classes, and event listeners. Use when removing file upload from DOM. |

### Static Methods

These methods are called directly on the `HSFileUpload` class.

| Method | Parameters | Return Type | Description |
| --- | --- | --- | --- |
| `HSFileUpload.getInstance(target, isInstance)` | `target`: `HTMLElement \| string` (CSS selector)<br>`isInstance`: `boolean` (optional) | `HTMLElement \| { id: string \| number, element: HSFileUpload } \| null` | Returns the file upload instance or element associated with the target. If `isInstance` is `true`, returns collection item object `{ id, element }` where `element` is the `HSFileUpload` instance. If `isInstance` is `false` or omitted, returns the DOM element (`HTMLElement`). Returns `null` if file upload instance is not found. |

### Usage Examples

**Example 1: Destroying file upload instance**
```javascript
const instance = HSFileUpload.getInstance('#hs-file-upload', true);

if (instance) {
  const { element } = instance;
  const destroyBtn = document.querySelector('#hs-destroy-btn');

  destroyBtn.addEventListener('click', () => {
    element.destroy();
  });
}
```

**Example 2: Accessing Dropzone instance**
```javascript
const instance = HSFileUpload.getInstance('#hs-file-upload', true);

if (instance) {
  const { element } = instance;
  // Access underlying Dropzone instance
  const { dropzone } = element;

  if (dropzone) {
    // Use Dropzone methods
    dropzone.removeAllFiles();
  }
}
```

**Example 3: Destroying file upload instance**
```javascript
const instance = HSFileUpload.getInstance('#hs-file-upload', true);

if (instance) {
  const { element } = instance;
  const removeBtn = document.querySelector('#hs-remove-btn');

  removeBtn.addEventListener('click', () => {
    // Clean up before removing from DOM
    element.destroy();
    // Now safe to remove the element
    document.querySelector('#hs-file-upload').remove();
  });
}
```

## Events

> **Note:** Please note that this component requires the use of the [Dropzone.js](https://www.dropzone.dev/) plugin. Most events available in the plugin are available in our wrapper.

File upload instances emit events through the underlying Dropzone instance. Access the Dropzone instance via `element.dropzone` to listen to events.

**Common Dropzone Events:**
- `addedfile` - When a file is added
- `removedfile` - When a file is removed
- `uploadprogress` - During file upload
- `success` - When file upload succeeds
- `error` - When file upload fails
- `complete` - When upload completes (success or error)

### Event Usage Example

```javascript
// Get file upload instance
const instance = HSFileUpload.getInstance('#hs-file-upload', true);

if (instance) {
  const { element } = instance;
  const { dropzone } = element;

  if (dropzone) {
    // Listen to complete event
    dropzone.on('complete', (file) => {
      console.log('File uploaded:', file);
      // Perform actions after file upload completes
      // e.g., update UI, show success message
    });

    // Listen to error event
    dropzone.on('error', (file, errorMessage) => {
      console.log('Upload error:', errorMessage);
      // Handle upload errors
    });

    // Listen to success event
    dropzone.on('success', (file, response) => {
      console.log('Upload successful:', response);
      // Handle successful upload
    });
  }
}
```

## Common Patterns

### Pattern 1: Single File Upload

Allow only one file at a time.

```html
<div data-hs-file-upload='{
  "url": "/upload",
  "singleton": true
}'>
  <!-- File upload structure -->
</div>
```

### Pattern 2: Auto-hide Trigger

Hide trigger after files are added.

```html
<div data-hs-file-upload='{
  "url": "/upload",
  "autoHideTrigger": true
}'>
  <!-- File upload structure -->
</div>
```

## Failure & Retry Example

The following example demonstrates a realistic file upload interface with drag-and-drop styling, file restriction hints, error state handling, and a retry button. It uses the global `hs-error:*` Tailwind variant (defined in `variants.css`) to style failed items and custom JavaScript to handle retry logic via the underlying Dropzone instance.

> **Note:** No real backend is required. The example uses a mock URL and simulates failure through Dropzone's `error` event so you can verify the visual states locally.

### HTML

```html
<div id="hs-file-upload-retry" data-hs-file-upload='{
  "url": "/api/upload",
  "maxFilesize": 5,
  "acceptedFiles": ".pdf,.doc,.docx,.png,.jpg,.jpeg",
  "maxFiles": 5,
  "autoHideTrigger": true
}'>
  <!-- Preview template -->
  <template data-hs-file-upload-preview>
    <div class="p-3 bg-white border border-solid border-gray-300 rounded-xl
                hs-error:border-red-300 hs-error:bg-red-50
                dark:bg-neutral-800 dark:border-neutral-600
                dark:hs-error:border-red-500/30 dark:hs-error:bg-red-500/10">
      <!-- Top row: icon + file info + actions -->
      <div class="mb-2 flex justify-between items-center">
        <div class="flex items-center gap-x-3">
          <span class="size-8 flex justify-center items-center border border-gray-200 text-gray-500 rounded-lg
                       hs-error:border-red-200 hs-error:text-red-500
                       dark:border-neutral-700 dark:text-neutral-500
                       dark:hs-error:border-red-500/30 dark:hs-error:text-red-400"
                data-hs-file-upload-file-icon>
            <img class="hidden" data-dz-thumbnail />
          </span>
          <div>
            <p class="text-sm font-medium text-gray-800 dark:text-white">
              <span class="truncate inline-block max-w-75 align-bottom"
                    data-hs-file-upload-file-name></span>.<span data-hs-file-upload-file-ext></span>
            </p>
            <p class="text-xs text-gray-500 dark:text-neutral-500"
               data-hs-file-upload-file-size></p>
          </div>
        </div>
        <div class="inline-flex items-center gap-x-2">
          <!-- Retry button (visible only on error) -->
          <button type="button"
                  class="hidden hs-error:inline-flex items-center gap-x-1 text-xs font-medium text-red-600 hover:text-red-800
                         dark:text-red-400 dark:hover:text-red-300"
                  data-hs-file-upload-retry>
            <svg class="size-3.5" xmlns="http://www.w3.org/2000/svg" width="24" height="24"
                 viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                 stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>
              <path d="M3 3v5h5"/>
              <path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/>
              <path d="M16 16h5v5"/>
            </svg>
            Retry
          </button>
          <!-- Remove button -->
          <button type="button"
                  class="text-gray-500 hover:text-gray-800 dark:text-neutral-500 dark:hover:text-neutral-200"
                  data-hs-file-upload-remove>
            <svg class="shrink-0 size-4" xmlns="http://www.w3.org/2000/svg" width="24" height="24"
                 viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                 stroke-linecap="round" stroke-linejoin="round">
              <path d="M3 6h18"/><path d="M19 6v14c0 1-1 2-2 2H7c-1 0-2-1-2-2V6"/>
              <path d="M8 6V4c0-1 1-2 2-2h4c1 0 2 1 2 2v2"/>
              <line x1="10" x2="10" y1="11" y2="17"/><line x1="14" x2="14" y1="11" y2="17"/>
            </svg>
          </button>
        </div>
      </div>
      <!-- Error message (visible only on error) -->
      <p class="hidden hs-error:block text-xs text-red-600 mb-2 dark:text-red-400"
         data-hs-file-upload-error-msg>
        Upload failed. Please try again.
      </p>
      <!-- Progress bar -->
      <div class="flex items-center gap-x-3 whitespace-nowrap">
        <div class="flex w-full h-2 bg-gray-200 rounded-full overflow-hidden dark:bg-neutral-700"
             role="progressbar" aria-valuenow="0" aria-valuemin="0" aria-valuemax="100"
             data-hs-file-upload-progress-bar>
          <div class="flex flex-col justify-center rounded-full overflow-hidden
                      bg-blue-600 text-xs text-white text-center whitespace-nowrap
                      transition-all duration-500
                      hs-file-upload-complete:bg-green-600
                      hs-error:bg-red-500
                      dark:bg-blue-500 dark:hs-error:bg-red-400"
               style="width: 0"
               data-hs-file-upload-progress-bar-pane></div>
        </div>
        <div class="w-10 text-end">
          <span class="text-sm text-gray-800 dark:text-white">
            <span data-hs-file-upload-progress-bar-value>0</span>%
          </span>
        </div>
      </div>
    </div>
  </template>

  <!-- Drop zone trigger -->
  <div class="relative flex flex-col items-center justify-center p-6 sm:p-10
              border-2 border-dashed border-gray-300 rounded-xl cursor-pointer
              hover:border-gray-400 transition-colors
              dark:border-neutral-600 dark:hover:border-neutral-500"
       data-hs-file-upload-trigger>
    <svg class="size-10 text-gray-400 mb-3 dark:text-neutral-500"
         xmlns="http://www.w3.org/2000/svg" width="24" height="24"
         viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"
         stroke-linecap="round" stroke-linejoin="round">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/>
      <polyline points="17 8 12 3 7 8"/>
      <line x1="12" x2="12" y1="3" y2="15"/>
    </svg>
    <p class="text-sm font-medium text-gray-800 dark:text-white">
      Drag and drop files here or <span class="text-blue-600 dark:text-blue-500">browse</span>
    </p>
    <p class="mt-1 text-xs text-gray-500 dark:text-neutral-500">
      PDF, DOC, DOCX, PNG, JPG up to 5 MB &middot; Max 5 files
    </p>
  </div>

  <!-- Previews container -->
  <div class="mt-3 space-y-2" data-hs-file-upload-previews></div>

  <!-- Clear all button -->
  <div class="mt-3 text-end">
    <button type="button"
            class="text-xs font-medium text-gray-500 hover:text-gray-800
                   dark:text-neutral-500 dark:hover:text-neutral-200"
            data-hs-file-upload-clear>
      Clear all
    </button>
  </div>
</div>
```

### JavaScript

After the plugin is initialized, attach error and retry handlers via the Dropzone instance:

```javascript
// Get the file upload instance
const instance = HSFileUpload.getInstance('#hs-file-upload-retry', true);

if (instance) {
  const { element } = instance;
  const { dropzone } = element;

  if (dropzone) {
    // Handle upload errors: add .error class and show error message
    dropzone.on('error', (file, errorMessage) => {
      const { previewElement } = file;

      // Add error class — activates hs-error:* Tailwind variants
      previewElement.classList.add('error');

      // Update error message if a custom element exists
      const errorMsg = previewElement.querySelector('[data-hs-file-upload-error-msg]');
      if (errorMsg) {
        errorMsg.textContent = typeof errorMessage === 'string'
          ? errorMessage
          : 'Upload failed. Please try again.';
      }
    });

    // Remove error state when a retry starts
    dropzone.on('sending', (file) => {
      const { previewElement } = file;

      previewElement.classList.remove('error');

      const errorMsg = previewElement.querySelector('[data-hs-file-upload-error-msg]');
      if (errorMsg) errorMsg.textContent = '';
    });

    // Wire up retry buttons inside each preview item
    // (Use Dropzone's addedfile event so the button exists in the DOM)
    dropzone.on('addedfile', (file) => {
      const retryBtn = file.previewElement.querySelector('[data-hs-file-upload-retry]');

      if (retryBtn) {
        retryBtn.addEventListener('click', (e) => {
          e.preventDefault();
          e.stopPropagation();

          // Re-enqueue the same file for upload
          file.status = Dropzone.QUEUED;
          dropzone.enqueueFile(file);
        });
      }
    });
  }
}
```

### How It Works

| Concern | Mechanism |
| --- | --- |
| **Error state styling** | The `dropzone.on('error')` handler adds the `.error` class to `previewElement`, which activates the global `hs-error:*` Tailwind variant (red borders, red progress bar, error message visibility). |
| **Retry button** | The `[data-hs-file-upload-retry]` button is hidden by default (`hidden`) and shown only when the `.error` class is present (`hs-error:inline-flex`). Clicking it sets `file.status = Dropzone.QUEUED` and calls `dropzone.enqueueFile(file)` to re-upload the same file. |
| **Clearing error state** | The `sending` event fires when Dropzone starts a new upload attempt. The handler removes `.error` and resets the error message. |
| **File restrictions** | `maxFilesize`, `acceptedFiles`, and `maxFiles` are Dropzone options passed via `data-hs-file-upload`. The trigger area displays these limits as text hints for the user. |
| **Drag-and-drop styling** | The trigger uses a dashed border, centered layout, and `hover:border-gray-400` transition. Dropzone's built-in `dz-drag-hover` class can be combined with additional Tailwind classes for a drag-over highlight if desired. |

### Simulating Failure for Testing

To test the error and retry flow without a real backend, you can intercept the upload with a mock response:

```javascript
// Force all uploads to fail (add before initializing the plugin)
const instance = HSFileUpload.getInstance('#hs-file-upload-retry', true);

if (instance) {
  const { element } = instance;

  // Override the URL to a mock endpoint that returns 500
  element.dropzone.options.url = '/api/mock-upload-fail';
}
```

Or use Dropzone's built-in mock file support to demonstrate a pre-populated error state:

```javascript
// Add a mock file that appears as already-failed
const instance = HSFileUpload.getInstance('#hs-file-upload-retry', true);

if (instance) {
  const { dropzone } = instance.element;

  dropzone.emit('addedfile', {
    name: 'report-final.pdf',
    size: 2048576,
    type: 'application/pdf',
    status: Dropzone.ERROR,
  });
  dropzone.emit('error', dropzone.files[dropzone.files.length - 1], 'Server returned 500 Internal Server Error');
}
```

## License

Copyright (c) 2024 Htmlstream.

Licensed under the [MIT License](https://opensource.org/licenses/MIT).
