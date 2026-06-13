import ApexCharts from "apexcharts";

// ===== chartOne
const chart01 = () => {
  const chartEl = document.querySelector("#chartOne");

  if (!chartEl) {
    return;
  }

  // Defaults preserve the original chart output when no data attributes are set.
  const defaultCategories = [
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
  ];
  const defaultData = [
    168, 385, 201, 298, 187, 195, 291, 110, 215, 390, 280, 112,
  ];

  // Allow template users to configure the chart via HTML data attributes
  // (data-categories, data-series, data-unit) without editing this file.
  const parseJsonAttr = (value, fallback) => {
    if (!value) {
      return fallback;
    }
    try {
      return JSON.parse(value);
    } catch (e) {
      return fallback;
    }
  };

  const categories = parseJsonAttr(chartEl.dataset.categories, defaultCategories);
  const seriesData = parseJsonAttr(chartEl.dataset.series, defaultData);
  const unit = chartEl.dataset.unit || "";

  const chartOneOptions = {
    series: [
      {
        name: "Sales",
        data: seriesData,
      },
    ],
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
          return unit ? `${val}${unit}` : val;
        },
      },
    },
  };

  const chartOne = new ApexCharts(chartEl, chartOneOptions);
  chartOne.render();
};

export default chart01;
