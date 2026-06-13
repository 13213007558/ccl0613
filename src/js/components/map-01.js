import jsVectorMap from "jsvectormap";
import "jsvectormap/dist/maps/world";

// Default example data – used when the HTML element has no data attributes.
const DEFAULT_MARKERS = [
  { name: "Egypt", coords: [26.8206, 30.8025] },
  { name: "United Kingdom", coords: [55.3781, 3.436] },
  { name: "United States", coords: [37.0902, -95.7129] },
];

const DEFAULT_REGIONS = {
  EG: { label: "1,240 Customers", value: 45 },
  GB: { label: "870 Customers", value: 32 },
  US: { label: "2,379 Customers", value: 79 },
  FR: { label: "589 Customers", value: 23 },
};

/**
 * Safely parse a JSON data-attribute. Returns `fallback` on any error.
 */
function parseDataAttr(el, attr, fallback) {
  const raw = el.getAttribute(attr);
  if (!raw) return fallback;
  try {
    return JSON.parse(raw);
  } catch {
    return fallback;
  }
}

/**
 * Build a plain-text tooltip string for a region.
 * Never injects HTML – all values are treated as untrusted text.
 */
function regionTooltipText(code, regions) {
  const data = regions[code];
  if (!data) return "";
  // Only use the `label` field (plain text). Ignore any HTML-looking strings.
  return data.label ? " \u2014 " + data.label : "";
}

/**
 * Build a plain-text tooltip string for a marker.
 */
function markerTooltipText(marker) {
  if (!marker) return "";
  const extra = marker.label ? " \u2014 " + marker.label : "";
  return extra;
}

const map01 = () => {
  const el = document.querySelector("#mapOne");

  if (!el) return;

  // Read data from HTML attributes, falling back to built-in defaults.
  const markers = parseDataAttr(el, "data-markers", DEFAULT_MARKERS);
  const regions = parseDataAttr(el, "data-regions", DEFAULT_REGIONS);

  new jsVectorMap({
    selector: "#mapOne",
    map: "world",
    zoomButtons: false,

    regionStyle: {
      initial: {
        fontFamily: "Outfit",
        fill: "#D9D9D9",
      },
      hover: {
        fillOpacity: 1,
        fill: "#465fff",
      },
    },

    markers,

    markerStyle: {
      initial: {
        strokeWidth: 1,
        fill: "#465fff",
        fillOpacity: 1,
        r: 4,
      },
      hover: {
        fill: "#465fff",
        fillOpacity: 1,
      },
      selected: {},
      selectedHover: {},
    },

    // ── Region tooltip ──────────────────────────────────────────────
    // jsVectorMap v1.6.0 callback signature: (event, tooltip, code)
    // `tooltip.text(str)` uses textContent (safe). Passing `true` as
    // the second arg would use innerHTML – we intentionally avoid that
    // so user-supplied data attributes cannot inject script.
    onRegionTooltipShow(_event, tooltip, code) {
      const extra = regionTooltipText(code, regions);
      // tooltip.text() with no args returns current text (region name).
      const baseName = tooltip.text();
      tooltip.text(baseName + extra);
    },

    // ── Marker tooltip ──────────────────────────────────────────────
    // Callback signature: (event, tooltip, index)
    onMarkerTooltipShow(_event, tooltip, index) {
      const marker = markers[index];
      const extra = markerTooltipText(marker);
      const baseName = tooltip.text();
      tooltip.text(baseName + extra);
    },
  });
};

export default map01;
