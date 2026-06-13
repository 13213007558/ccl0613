import ApexCharts from "apexcharts";

// ===== chartOne
const chart01 = () => {
  const chartEl = document.querySelector("#chartOne");
  const chartSelector = document.querySelectorAll("#chartOne");

  if (!chartSelector.length) return;

  // Default data (matches original hardcoded values)
  const defaultSeries = [
    {
      name: "Sales",
      data: [168, 385, 201, 298, 187, 195, 291, 110, 215, 390, 280, 112],
    },
  ];
  const defaultCategories = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
  ];
  const defaultTooltipUnit = "";

  // Read configuration from HTML data attributes
  const rawSeries = chartEl.getAttribute("data-series");
  const rawCategories = chartEl.getAttribute("data-categories");
  const tooltipUnit =
    chartEl.getAttribute("data-tooltip-unit") ?? defaultTooltipUnit;

  const series = rawSeries ? JSON.parse(rawSeries) : defaultSeries;
  const categories = rawCategories
    ? JSON.parse(rawCategories)
    : defaultCategories;

  const chartOneOptions = {
    series: series,
    colors: ["#465fff"],
    chart: {
      fontFamily: "Outfit, sans-serif",
      type: "bar",
      height: 180,
      toolbar: {
        show: false,
      },
    },
    plotOptions: {
      bar: {
        horizontal: false,
        columnWidth: "39%",
        borderRadius: 5,
        borderRadiusApplication: "end",
      },
    },
    dataLabels: {
      enabled: false,
    },
    stroke: {
      show: true,
      width: 4,
      colors: ["transparent"],
    },
    xaxis: {
      categories: categories,
      axisBorder: {
        show: false,
      },
      axisTicks: {
        show: false,
      },
    },
    legend: {
      show: true,
      position: "top",
      horizontalAlign: "left",
      fontFamily: "Outfit",

      markers: {
        radius: 99,
      },
    },
    yaxis: {
      title: false,
    },
    grid: {
      yaxis: {
        lines: {
          show: true,
        },
      },
    },
    fill: {
      opacity: 1,
    },

    tooltip: {
      x: {
        show: false,
      },
      y: {
        formatter: function (val) {
          return val + tooltipUnit;
        },
      },
    },
  };

  const chartFour = new ApexCharts(chartEl, chartOneOptions);
  chartFour.render();
};

export default chart01;
