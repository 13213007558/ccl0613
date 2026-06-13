import ApexCharts from "apexcharts";

// ===== chartTwo
const chart02 = () => {
  const chartEl = document.querySelector("#chartTwo");
  const chartSelector = document.querySelectorAll("#chartTwo");

  if (!chartSelector.length) return;

  // Default data (matches original hardcoded values)
  const defaultValue = 75.55;
  const defaultLabel = "Progress";

  // Read configuration from HTML data attributes
  const rawValue = chartEl.getAttribute("data-value");
  const label = chartEl.getAttribute("data-label") ?? defaultLabel;

  const value = rawValue !== null ? parseFloat(rawValue) : defaultValue;

  const chartTwoOptions = {
    series: [value],
    colors: ["#465FFF"],
    chart: {
      fontFamily: "Outfit, sans-serif",
      type: "radialBar",
      height: 330,
      sparkline: {
        enabled: true,
      },
    },
    plotOptions: {
      radialBar: {
        startAngle: -90,
        endAngle: 90,
        hollow: {
          size: "80%",
        },
        track: {
          background: "#E4E7EC",
          strokeWidth: "100%",
          margin: 5, // margin is in pixels
        },
        dataLabels: {
          name: {
            show: false,
          },
          value: {
            fontSize: "36px",
            fontWeight: "600",
            offsetY: 60,
            color: "#1D2939",
            formatter: function (val) {
              return val + "%";
            },
          },
        },
      },
    },
    fill: {
      type: "solid",
      colors: ["#465FFF"],
    },
    stroke: {
      lineCap: "round",
    },
    labels: [label],
  };

  const chartFour = new ApexCharts(chartEl, chartTwoOptions);
  chartFour.render();
};

export default chart02;
