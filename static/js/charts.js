/* charts.js — all Chart.js instances */

const BLUE   = '#3b82f6';
const GREEN  = '#10b981';
const ORANGE = '#f59e0b';
const RED    = '#ef4444';
const PURPLE = '#8b5cf6';
const TEAL   = '#14b8a6';
const GRAY   = '#94a3b8';

function chartDefaults() {
  Chart.defaults.font.family = 'Inter, system-ui, sans-serif';
  Chart.defaults.color = getComputedStyle(document.documentElement)
    .getPropertyValue('--text-muted').trim() || '#718096';
}

/* ── Real-Time Line Chart ─────────────────────── */
let realtimeChart;
const MAX_POINTS = 30;
const realtimeLabels = [];
const realtimeData   = [];
const forecastData   = [];

function initRealtimeChart() {
  const ctx = document.getElementById('chart-realtime').getContext('2d');
  realtimeChart = new Chart(ctx, {
    type: 'line',
    data: {
      labels: realtimeLabels,
      datasets: [
        {
          label: 'Current (Mbps)',
          data: realtimeData,
          borderColor: BLUE,
          backgroundColor: BLUE + '18',
          borderWidth: 2.5,
          fill: true,
          tension: 0.4,
          pointRadius: 0,
          pointHoverRadius: 5,
        },
        {
          label: 'AI Forecast (Mbps)',
          data: forecastData,
          borderColor: GREEN,
          backgroundColor: 'transparent',
          borderWidth: 2,
          borderDash: [6, 3],
          tension: 0.4,
          pointRadius: 0,
          pointHoverRadius: 5,
        },
      ],
    },
    options: {
      responsive: true,
      animation: { duration: 400 },
      interaction: { mode: 'index', intersect: false },
      plugins: { legend: { position: 'top', labels: { boxWidth: 12, font: { size: 12 } } } },
      scales: {
        x: { grid: { color: 'rgba(0,0,0,.06)' }, ticks: { maxTicksLimit: 8 } },
        y: {
          grid: { color: 'rgba(0,0,0,.06)' },
          min: 0,
          ticks: { callback: v => v + ' Mbps' },
        },
      },
    },
  });
}

function pushRealtimePoint(time, current, forecast) {
  if (realtimeLabels.length >= MAX_POINTS) {
    realtimeLabels.shift(); realtimeData.shift(); forecastData.shift();
  }
  realtimeLabels.push(time);
  realtimeData.push(current);
  forecastData.push(forecast);
  realtimeChart.update('none');
}

/* ── Donut Chart ──────────────────────────────── */
let donutChart;
function initDonutChart() {
  const ctx = document.getElementById('chart-donut').getContext('2d');
  donutChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      labels: ['Used', 'Available'],
      datasets: [{
        data: [40, 60],
        backgroundColor: [BLUE, GRAY + '44'],
        borderWidth: 0,
        hoverOffset: 6,
      }],
    },
    options: {
      cutout: '72%',
      plugins: {
        legend: { position: 'bottom', labels: { boxWidth: 12 } },
        tooltip: { callbacks: { label: ctx => ` ${ctx.parsed.toFixed(1)} Mbps` } },
      },
    },
  });
}
function updateDonut(used, total) {
  const avail = Math.max(0, total - used);
  donutChart.data.datasets[0].data = [used, avail];
  donutChart.update('none');
}

/* ── Gauge (half-doughnut) ────────────────────── */
let gaugeChart;
function initGaugeChart() {
  const ctx = document.getElementById('chart-gauge').getContext('2d');
  gaugeChart = new Chart(ctx, {
    type: 'doughnut',
    data: {
      datasets: [{
        data: [0, 100],
        backgroundColor: [GREEN, GRAY + '33'],
        borderWidth: 0,
      }],
    },
    options: {
      circumference: 180,
      rotation: -90,
      cutout: '78%',
      plugins: { legend: { display: false }, tooltip: { enabled: false } },
    },
  });
}
function updateGauge(pct) {
  const color = pct > 80 ? RED : pct > 60 ? ORANGE : GREEN;
  gaugeChart.data.datasets[0].data = [pct, 100 - pct];
  gaugeChart.data.datasets[0].backgroundColor[0] = color;
  gaugeChart.update('none');
  document.getElementById('gauge-label').textContent =
    pct.toFixed(1) + '% utilized';
  document.getElementById('gauge-label').style.color = color;
}

/* ── Hourly Pattern Bar ───────────────────────── */
let hourlyChart;
function initHourlyChart() {
  const hours = Array.from({ length: 24 }, (_, i) => i + ':00');
  const pattern = [2,1,1,1,2,4,8,15,20,22,18,16,14,13,14,16,18,22,28,30,26,20,12,6];
  const ctx = document.getElementById('chart-hourly').getContext('2d');
  hourlyChart = new Chart(ctx, {
    type: 'bar',
    data: {
      labels: hours,
      datasets: [{
        label: 'Avg Usage (Mbps)',
        data: pattern,
        backgroundColor: PURPLE + 'aa',
        borderRadius: 4,
      }],
    },
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false }, ticks: { maxTicksLimit: 8 } },
        y: { grid: { color: 'rgba(0,0,0,.06)' }, ticks: { callback: v => v + ' M' } },
      },
    },
  });
}

/* ── Analytics: Compare Chart ────────────────── */
let compareChart;
function initCompareChart() {
  const ctx = document.getElementById('chart-compare').getContext('2d');
  compareChart = new Chart(ctx, {
    type: 'line',
    data: { labels: [], datasets: [
      { label: 'Download', data: [], borderColor: BLUE,  backgroundColor: BLUE + '15', fill: true, tension: .4, borderWidth: 2, pointRadius: 0 },
      { label: 'Predicted', data: [], borderColor: GREEN, backgroundColor: 'transparent', borderDash: [6,3], tension: .4, borderWidth: 2, pointRadius: 0 },
    ]},
    options: {
      responsive: true,
      plugins: { legend: { position: 'top', labels: { boxWidth: 12 } } },
      scales: {
        x: { ticks: { maxTicksLimit: 10 } },
        y: { ticks: { callback: v => v + ' Mbps' } },
      },
    },
  });
}
function loadCompareChart(history) {
  const labels  = history.map(r => r.timestamp ? r.timestamp.slice(11,16) : '');
  const dl      = history.map(r => r.current_mbps);
  const pred    = history.map(r => r.predicted_mbps);
  compareChart.data.labels                  = labels.reverse();
  compareChart.data.datasets[0].data        = dl.reverse();
  compareChart.data.datasets[1].data        = pred.reverse();
  compareChart.update();
}

/* ── Analytics: Device Chart ─────────────────── */
let deviceChart;
function initDeviceChart() {
  const ctx = document.getElementById('chart-devices').getContext('2d');
  deviceChart = new Chart(ctx, {
    type: 'bar',
    data: { labels: [], datasets: [{
      label: 'Connected Devices',
      data: [],
      backgroundColor: TEAL + 'bb',
      borderRadius: 4,
    }]},
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { maxTicksLimit: 10 } },
        y: { ticks: { stepSize: 1 } },
      },
    },
  });
}
function loadDeviceChart(history) {
  const labels  = history.map(r => r.timestamp ? r.timestamp.slice(11,16) : '').reverse();
  const devices = history.map(r => r.connected_devices || 0).reverse();
  deviceChart.data.labels              = labels;
  deviceChart.data.datasets[0].data   = devices;
  deviceChart.update();
}

/* ── Models MAE Bar Chart ─────────────────────── */
let modelChart;
function initModelChart() {
  const ctx = document.getElementById('chart-models').getContext('2d');
  modelChart = new Chart(ctx, {
    type: 'bar',
    data: { labels: [], datasets: [{
      label: 'MAE (lower = better)',
      data: [],
      backgroundColor: [BLUE, GREEN, ORANGE],
      borderRadius: 6,
    }]},
    options: {
      indexAxis: 'y',
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { callback: v => v.toFixed(2) } },
      },
    },
  });
}
function loadModelChart(metrics) {
  if (!metrics.length) return;
  const names = metrics.map(m => m.model_name);
  const maes  = metrics.map(m => m.mae);
  modelChart.data.labels             = names;
  modelChart.data.datasets[0].data   = maes;
  modelChart.update();
}

/* ── Accuracy Scatter ─────────────────────────── */
let accuracyChart;
function initAccuracyChart() {
  const ctx = document.getElementById('chart-accuracy').getContext('2d');
  accuracyChart = new Chart(ctx, {
    type: 'scatter',
    data: { datasets: [{
      label: 'Actual vs Predicted',
      data: [],
      backgroundColor: PURPLE + 'bb',
      pointRadius: 4,
    }]},
    options: {
      plugins: { legend: { display: false } },
      scales: {
        x: { title: { display: true, text: 'Actual (Mbps)' } },
        y: { title: { display: true, text: 'Predicted (Mbps)' } },
      },
    },
  });
}
function loadAccuracyChart(history) {
  const pts = history.map(r => ({ x: r.current_mbps, y: r.predicted_mbps }));
  accuracyChart.data.datasets[0].data = pts;
  accuracyChart.update();
}

/* ── R2 Score Chart ───────────────────────────── */
let r2Chart;
function initR2Chart() {
  const ctx = document.getElementById('chart-r2')?.getContext('2d');
  if (!ctx) return;
  r2Chart = new Chart(ctx, {
    type: 'bar',
    data: { labels: [], datasets: [{
      label: 'R² Score',
      data: [],
      backgroundColor: [PURPLE, GREEN, TEAL],
      borderRadius: 6,
    }]},
    options: {
      indexAxis: 'y',
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { min: 0, max: 1, ticks: { callback: v => v.toFixed(2) } },
      },
    },
  });
}

/* ── RMSE Chart ───────────────────────────────── */
let rmseChart;
function initRmseChart() {
  const ctx = document.getElementById('chart-rmse')?.getContext('2d');
  if (!ctx) return;
  rmseChart = new Chart(ctx, {
    type: 'bar',
    data: { labels: [], datasets: [{
      label: 'RMSE',
      data: [],
      backgroundColor: [BLUE + 'cc', GREEN + 'cc', ORANGE + 'cc'],
      borderRadius: 6,
    }]},
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { grid: { display: false } },
        y: { ticks: { callback: v => v.toFixed(2) } },
      },
    },
  });
}

function loadAllModelCharts(metrics) {
  if (!metrics.length) return;
  const names = metrics.map(m => m.model_name);
  const maes  = metrics.map(m => m.mae);
  const r2s   = metrics.map(m => m.r2_score);
  const rmses = metrics.map(m => m.rmse);

  // MAE chart
  modelChart.data.labels           = names;
  modelChart.data.datasets[0].data = maes;
  modelChart.update();

  // R2 chart
  if (r2Chart) {
    r2Chart.data.labels           = names;
    r2Chart.data.datasets[0].data = r2s;
    r2Chart.update();
  }

  // RMSE chart
  if (rmseChart) {
    rmseChart.data.labels           = names;
    rmseChart.data.datasets[0].data = rmses;
    rmseChart.update();
  }
}