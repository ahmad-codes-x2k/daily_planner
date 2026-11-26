window.chartRegistry = window.chartRegistry || {};

function createChart(id, type, labels, values, options = {}) {
  if (window.chartRegistry[id]) window.chartRegistry[id].destroy();
  const canvas = document.getElementById(id);
  if (!canvas) return null;
  const ctx = canvas.getContext("2d");
  const isDark = document.documentElement.dataset.theme === "dark";
  const chart = new Chart(ctx, {
    type,
    data: {
      labels,
      datasets: options.datasets || [{
        label: options.label || "Tasks",
        data: values,
        backgroundColor: options.backgroundColor || ["#5b5bd6", "#20b486", "#df5a57", "#f3b64a", "#38bdf8"],
        borderColor: options.borderColor || "#5b5bd6",
        borderWidth: options.borderWidth ?? 2,
        fill: options.fill ?? false,
        tension: .35,
      }],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: {mode:"nearest", intersect:false},
      onHover: (event, elements) => {
        if (event.native) event.native.target.style.cursor = elements.length ? "pointer" : "default";
      },
      cutout: options.cutout,
      plugins: {
        legend: {display: options.legend ?? true, position: "bottom", labels: {color: isDark ? "#d1d5db" : "#697386", usePointStyle: true, boxWidth: 7}},
        tooltip: {enabled: true},
      },
      scales: type === "line" || type === "bar" ? {
        x: {ticks: {color: isDark ? "#aab2bf" : "#8790a1", maxTicksLimit: 7}, grid: {display:false}},
        y: {beginAtZero: true, max: type === "line" ? 100 : undefined, ticks: {color: isDark ? "#aab2bf" : "#8790a1"}, grid: {color:isDark ? "#374151" : "#edf0f5"}},
      } : undefined,
      ...options.chartOptions,
    },
  });
  window.chartRegistry[id] = chart;
  return chart;
}
