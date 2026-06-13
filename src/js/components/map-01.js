import jsVectorMap from "jsvectormap";
import "jsvectormap/dist/maps/world";

// Default example data — used when the matching data-* attribute is missing
// or invalid, so the template still renders a working example out of the box.
const DEFAULT_MARKERS = [
  { name: "Egypt", coords: [26.8206, 30.8025] },
  { name: "United Kingdom", coords: [55.3781, 3.436] },
  { name: "United States", coords: [37.0902, -95.7129] },
];

// Brand gradient (brand-100 -> brand-500) for the region choropleth.
const DEFAULT_REGION_COLORS = ["#E0EAFF", "#465FFF"];

// Safely read + parse a JSON value from a data-* attribute. Returns `fallback`
// (and warns) when the attribute is absent or not valid JSON, so a bad value
// can never break the map.
const parseJsonAttr = (el, attr, fallback) => {
  const raw = el.getAttribute(attr);

  if (raw === null) {
    return fallback;
  }

  try {
    return JSON.parse(raw);
  } catch (error) {
    console.warn(`[map-01] Ignoring invalid JSON in ${attr}:`, error);
    return fallback;
  }
};

const isValidMarkers = (value) =>
  Array.isArray(value) &&
  value.length > 0 &&
  value.every(
    (marker) =>
      marker &&
      Array.isArray(marker.coords) &&
      marker.coords.length === 2 &&
      marker.coords.every((coord) => typeof coord === "number"),
  );

const isValidColors = (value) =>
  Array.isArray(value) &&
  value.length === 2 &&
  value.every((color) => typeof color === "string");

const toNumeric = (value) => {
  if (value === null || value === undefined || value === "") {
    return null;
  }

  const number = Number(value);

  return Number.isFinite(number) ? number : null;
};

const map01 = () => {
  const mapElement = document.querySelector("#mapOne");

  if (!mapElement) {
    return;
  }

  // Read business data from HTML data-* attributes (template users edit these,
  // not this file). Each falls back to a safe default.
  const markersData = parseJsonAttr(mapElement, "data-markers", DEFAULT_MARKERS);
  const markers = isValidMarkers(markersData) ? markersData : DEFAULT_MARKERS;

  const regionsData = parseJsonAttr(mapElement, "data-regions", {});
  const regions =
    regionsData && typeof regionsData === "object" && !Array.isArray(regionsData)
      ? regionsData
      : {};

  const metricLabel = mapElement.getAttribute("data-region-metric-label");

  const colorsData = parseJsonAttr(
    mapElement,
    "data-region-colors",
    DEFAULT_REGION_COLORS,
  );
  const regionColors = isValidColors(colorsData)
    ? colorsData
    : DEFAULT_REGION_COLORS;

  const hasRegionMetrics = Object.keys(regions).length > 0;

  const options = {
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

    // Append the region metric to the tooltip as PLAIN TEXT. tooltip.text(str)
    // writes to textContent (jsVectorMap only uses innerHTML when a truthy 2nd
    // arg is passed), so business data can never inject HTML.
    onRegionTooltipShow(event, tooltip, code) {
      const value = toNumeric(regions[code]);

      if (value === null) {
        return;
      }

      const formatted = value.toLocaleString();
      const suffix = metricLabel ? ` ${metricLabel}` : "";

      tooltip.text(`${tooltip.text()}: ${formatted}${suffix}`);
    },

    // Optional per-marker value, also rendered as plain text.
    onMarkerTooltipShow(event, tooltip, index) {
      const marker = markers[index];
      const value = marker ? toNumeric(marker.value) : null;

      if (value === null) {
        return;
      }

      tooltip.text(`${tooltip.text()}: ${value.toLocaleString()}`);
    },
  };

  // Only enable the choropleth gradient when metrics are supplied; otherwise
  // regions keep the flat default fill.
  if (hasRegionMetrics) {
    options.visualizeData = {
      scale: regionColors,
      values: regions,
    };
  }

  new jsVectorMap(options);
};

export default map01;
