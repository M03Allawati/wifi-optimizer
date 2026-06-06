/* dashboard.js — main UI controller */

/* ── Init ─────────────────────────────────────── */
document.addEventListener('DOMContentLoaded', () => {
  checkAuthStatus();

  chartDefaults();
  initRealtimeChart();
  initDonutChart();
  initGaugeChart();
  initHourlyChart();
  initCompareChart();
  initDeviceChart();
  initModelChart();
  initAccuracyChart();
  initR2Chart();
  initRmseChart();

  startClock();
  // ── لا نبدأ Live Feed تلقائياً — المستخدم يختار ──────
  // startLiveFeed() ← removed, user starts manually
  loadHistory();
  loadAlerts();
  loadModelMetrics();
  updateScanButtons('idle'); // ← حالة الأزرار الأولية
});

/* ── Auth Check ───────────────────────────────── */
async function checkAuthStatus() {
  try {
    const res  = await fetch('/api/auth/me');
    const data = await res.json();
    if (!data.logged_in) {
      window.location.href = '/login';
      return;
    }
    const name = data.full_name || data.username || 'User';
    setText('user-name',  name);
    setText('user-email', '@' + data.username);

    window._userId   = data.user_id || '';
    window._userCode = data.user_code || `USR-${String(data.user_id).padStart(3,'0')}`;

    // ── Settings — Profile ────────────────────────────────
    const fn = document.getElementById('set-fullname');
    if (fn) fn.value = data.full_name || '';

    const em = document.getElementById('set-email');
    if (em) em.value = data.email || '';

    const rt = document.getElementById('set-router');
    if (rt) rt.value = data.router_name || '';

    // ── Settings — Account Information (read-only) ────────
    const infoUserId = document.getElementById('set-info-userid');
    if (infoUserId) infoUserId.textContent = window._userCode;

    const infoUser   = document.getElementById('set-info-username');
    if (infoUser)   infoUser.textContent   = data.username    || '--';

    const infoEmail  = document.getElementById('set-info-email');
    if (infoEmail)  infoEmail.textContent  = data.email       || '--';

    const infoRouter = document.getElementById('set-info-router');
    if (infoRouter) infoRouter.textContent = data.router_name || 'My Router';

    const infoDate   = document.getElementById('set-info-date');
    if (infoDate && data.created_at) {
      infoDate.textContent = data.created_at.slice(0, 10);
    }

    const authWrap = document.getElementById('auth-btn-wrap');
    if (authWrap) {
      authWrap.innerHTML = `
        <button class="auth-btn logout-btn" onclick="doLogout()">
          <i class="bi bi-box-arrow-right"></i> Sign Out
        </button>`;
    }
  } catch (e) {
    console.log('Auth check failed', e);
  }
}

/* ── Logout ───────────────────────────────────── */
async function doLogout() {
  try { await fetch('/api/auth/logout', { method: 'POST' }); } catch (_) {}
  window.location.href = '/login';
}

/* ── Clock ────────────────────────────────────── */
function startClock() {
  const el = document.getElementById('topbar-time');
  function tick() { el.textContent = new Date().toLocaleTimeString('en-GB'); }
  tick();
  setInterval(tick, 1000);
}

function startLiveFeed() {
  const uid = window._userId || '';
  const src = new EventSource('/api/live?uid=' + uid);
  _liveFeedSource = src; // ← احفظ reference للإيقاف

  src.onmessage = e => {
    try {
      const d = JSON.parse(e.data);

      // ── عرض KPIs دائماً ──────────────────────────
      if (d.current_mbps !== undefined) {
        updateKPIs(d);
        updateSidebarStats(d);
      }

      // ── AI Forecast ───────────────────────────────
      if (d.predicted_mbps !== undefined) {
        const pred = parseFloat(d.predicted_mbps);
        const curr = parseFloat(d.current_mbps || 0);

        if (pred > 0) {
          setText('forecast-speed', pred.toFixed(2) + ' Mbps');
          const diff = pred - curr;
          const sign = diff >= 0 ? '▲' : '▼';
          setText('forecast-sub', `${sign} ${Math.abs(diff).toFixed(2)} Mbps from now`);
          updateGauge((pred / 100) * 100);
        } else {
          fetch('/api/predict', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(d)
          })
          .then(r => r.json())
          .then(res => {
            if (res.status === 'ok' && res.predicted_mbps > 0) {
              setText('forecast-speed', res.predicted_mbps.toFixed(2) + ' Mbps');
              const diff = res.predicted_mbps - curr;
              const sign = diff >= 0 ? '▲' : '▼';
              setText('forecast-sub', `${sign} ${Math.abs(diff).toFixed(2)} Mbps from now`);
              updateGauge((res.predicted_mbps / 100) * 100);
              updateRecommendation(res.recommendation);
            }
          }).catch(() => {});
        }
      }

      // ── AI Recommendation ─────────────────────────
      if (d.recommendation) {
        updateRecommendation(d.recommendation);
      }

      // ── Real Chart: فقط إذا البيانات حقيقية ──────
      // الـ chart يتحدث من /api/speed-history كل 30 ثانية
      // هنا نضيف النقطة الحالية فقط إذا is_real = true
      if (d.is_real && d.current_mbps > 0) {
        const now = new Date().toLocaleTimeString('en-GB');
        pushRealtimePoint(now, d.current_mbps, d.predicted_mbps || null);
      }

    } catch (_) {}
  };

  src.onerror = () => {
    const el = document.getElementById('conn-status');
    if (el) el.innerHTML = '<span class="status-dot"></span> Reconnecting…';
    setTimeout(() => {
      const el2 = document.getElementById('conn-status');
      if (el2) el2.innerHTML = '<span class="status-dot active"></span> Live Feed Active';
    }, 5000);
  };
}

/* ── Real Chart Loader — يجلب التاريخ الحقيقي من DB ─────── */
function loadRealChart() {
  fetch('/api/speed-history?limit=60')
    .then(r => r.json())
    .then(res => {
      const history = res.data || [];
      if (!history.length) return;

      // امسح الـ chart الحالي
      realtimeLabels.length = 0;
      realtimeData.length   = 0;
      forecastData.length   = 0;

      history.forEach(p => {
        const t = p.timestamp ? p.timestamp.slice(11, 19) : '';
        realtimeLabels.push(t);
        realtimeData.push(parseFloat(p.download_mbps) || 0);
        forecastData.push(null); // الـ forecast يأتي من SSE
      });

      if (realtimeChart) realtimeChart.update('none');
      console.log(`[Chart] Loaded ${history.length} real points from DB`);
    })
    .catch(e => console.log('[Chart] speed-history error:', e));
}

/* ── يحدّث الـ chart من DB كل 30 ثانية ─────────────────── */
function startRealChartRefresh() {
  loadRealChart(); // تحميل أولي فوري
  setInterval(loadRealChart, 30000); // كل 30 ثانية
}

/* ── Update Recommendation Card ──────────────── */
function updateRecommendation(rec) {
  if (!rec) return;
  setText('rec-icon', rec.icon || '🤖');
  setText('rec-text', rec.text || 'Analyzing network…');
  setText('rec-time', 'Updated ' + new Date().toLocaleTimeString('en-GB'));
  const sevEl = document.getElementById('rec-severity');
  if (sevEl) {
    sevEl.textContent = rec.severity || 'info';
    sevEl.className   = 'rec-severity ' + (rec.severity || 'info');
  }
  colorCard('kpi-forecast', rec.severity || 'info');
}

/* ── KPI Updates ──────────────────────────────── */
function updateKPIs(d) {
  setText('current-speed', d.current_mbps.toFixed(2) + ' Mbps');
  setText('upload-speed',  (d.upload_mbps || 0).toFixed(2) + ' Mbps');
  setText('device-count',  d.connected_devices);
  const rssi = d.rssi || 0;
  setText('signal-rssi', rssi + ' dBm');
  const rssiLabel = rssi >= -50 ? 'Excellent' : rssi >= -60 ? 'Good' : rssi >= -70 ? 'Fair' : 'Weak';
  setText('rssi-label', rssiLabel);
  updateDonut(d.current_mbps, 100);
}

/* ── Sidebar Live Stats ───────────────────────── */
function updateSidebarStats(d) {
  const sbSpeed   = document.getElementById('sb-speed');
  const sbDevices = document.getElementById('sb-devices');
  if (sbSpeed)   sbSpeed.textContent   = (d.current_mbps || 0).toFixed(1) + ' Mbps';
  if (sbDevices) sbDevices.textContent = d.connected_devices || '--';
}

/* ── History ──────────────────────────────────── */
function loadHistory() {
  fetch('/api/history')
    .then(r => r.json())
    .then(res => {
      const rows  = res.data || [];
      const tbody = document.getElementById('history-body');
      if (!rows.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="loading-msg">No predictions yet.</td></tr>';
        return;
      }
      tbody.innerHTML = rows.map(r => `
        <tr>
          <td>${r.timestamp || '--'}</td>
          <td>${(r.current_mbps   || 0).toFixed(2)}</td>
          <td>${(r.predicted_mbps || 0).toFixed(2)}</td>
          <td><span class="tag tag-${r.recommendation||'info'}">${r.recommendation||'info'}</span></td>
          <td>${r.model_used || 'best'}</td>
        </tr>`).join('');
      loadCompareChart(rows);
      loadDeviceChart(rows);
      loadAccuracyChart(rows);
    }).catch(() => {});
}

/* ── Alerts ───────────────────────────────────── */
function loadAlerts() {
  fetch('/api/alerts')
    .then(r => r.json())
    .then(res => {
      const alerts = res.data || [];
      const el     = document.getElementById('alerts-list');
      const badge  = document.getElementById('alert-badge');
      if (!alerts.length) {
        el.innerHTML = '<div class="loading-msg"><i class="bi bi-shield-check"></i> No alerts recorded.</div>';
        return;
      }
      badge.textContent = alerts.length;
      badge.classList.add('visible');
      el.innerHTML = alerts.map(a => `
        <div class="alert-item ${a.severity||'info'}">
          <div class="alert-icon">${a.severity==='critical'?'🔴':a.severity==='warning'?'🟡':'ℹ️'}</div>
          <div class="alert-body">
            <div class="alert-title">${a.alert_type||'Alert'}</div>
            <div class="alert-msg">${a.message||''}</div>
          </div>
          <div class="alert-time">${(a.timestamp||'').slice(11,16)}</div>
        </div>`).join('');
    }).catch(() => {});
}

/* ── Model Metrics ────────────────────────────── */
function loadModelMetrics() {
  fetch('/api/model-metrics')
    .then(r => r.json())
    .then(res => {
      const metrics = res.data || [];
      const el      = document.getElementById('model-cards');
      if (!metrics.length) {
        el.innerHTML = '<div class="loading-msg">No model data.</div>';
        return;
      }

      // Fill KPI cards
      const best = metrics.find(m => m.is_best) || metrics[0];
      setText('best-model-name', best.model_name || '--');
      setText('best-mae',        (best.mae       || 0).toFixed(3));
      setText('best-r2',         (best.r2_score  || 0).toFixed(4));

      // Model cards
      el.innerHTML = metrics.map(m => `
        <div class="model-card">
          ${m.is_best ? '<span class="best-badge">★ Best</span>' : ''}
          <div class="model-name">${m.model_name}</div>
          <div class="model-metric"><span class="metric-label">MAE</span><span class="metric-val">${(m.mae||0).toFixed(3)}</span></div>
          <div class="model-metric"><span class="metric-label">RMSE</span><span class="metric-val">${(m.rmse||0).toFixed(3)}</span></div>
          <div class="model-metric"><span class="metric-label">R² Score</span><span class="metric-val">${(m.r2_score||0).toFixed(4)}</span></div>
          <div class="model-metric"><span class="metric-label">Trained</span><span class="metric-val" style="font-size:11px">${(m.trained_at||'').slice(0,10)}</span></div>
        </div>`).join('');

      loadAllModelCharts(metrics);
    }).catch(() => {});
}

/* ── Analytics — reads from DB ────────────────── */
function loadAnalytics() {
  fetch('/api/analytics')
    .then(r => r.json())
    .then(res => {
      const d = res.data || {};
      const stats  = d.stats  || {};
      const recent = d.recent || [];
      const alerts = d.alert_counts || {};

      // KPI summary cards
      setText('an-avg-dl',    stats.avg_download   ? parseFloat(stats.avg_download).toFixed(2)  + ' Mbps' : '--');
      setText('an-max-dl',    stats.max_download   ? parseFloat(stats.max_download).toFixed(2)  + ' Mbps' : '--');
      setText('an-min-dl',    stats.min_download   ? parseFloat(stats.min_download).toFixed(2)  + ' Mbps' : '--');
      setText('an-total',     stats.total_predictions ? stats.total_predictions + ' predictions' : '--');
      setText('an-critical',  (alerts.critical || 0) + ' critical');
      setText('an-warning',   (alerts.warning  || 0) + ' warnings');

      // Charts — use real DB data
      if (recent.length > 0) {
        loadCompareChart(recent);
        loadDeviceChart(recent);
        loadAccuracyChart(recent);
      }
    }).catch(() => {});
}

/* ── Navigation ───────────────────────────────── */
function showSection(name) {
  document.querySelectorAll('.content-section').forEach(s => s.classList.remove('active'));
  document.querySelectorAll('.sidebar-nav .nav-link').forEach(l => l.classList.remove('active'));
  const sec = document.getElementById('section-' + name);
  if (sec) sec.classList.add('active');
  document.querySelectorAll('.sidebar-nav .nav-link').forEach(l => {
    if (l.getAttribute('onclick')?.includes(name)) l.classList.add('active');
  });
  if (name === 'history')   loadHistory();
  if (name === 'alerts')    loadAlerts();
  if (name === 'models')    loadModelMetrics();
  if (name === 'analytics') loadAnalytics(); 
  if (name === 'devices') loadDevices();  // ← جديد
}

function toggleSidebar() {
  document.getElementById('sidebar').classList.toggle('collapsed');
  document.getElementById('main-content').classList.toggle('expanded');
}

/* ── Dark / Light Mode ────────────────────────── */
function toggleTheme() {
  document.body.classList.toggle('dark-mode');
  const icon = document.getElementById('theme-icon');
  icon.className = document.body.classList.contains('dark-mode')
    ? 'bi bi-sun-fill' : 'bi bi-moon-stars-fill';
  chartDefaults();
}

/* ── Theme setter ─────────────────────────────── */
function setTheme(mode) {
  if (mode === 'dark') {
    document.body.classList.add('dark-mode');
    document.getElementById('theme-icon').className = 'bi bi-sun-fill';
    document.getElementById('theme-dark')?.classList.add('selected');
    document.getElementById('theme-light')?.classList.remove('selected');
  } else {
    document.body.classList.remove('dark-mode');
    document.getElementById('theme-icon').className = 'bi bi-moon-stars-fill';
    document.getElementById('theme-light')?.classList.add('selected');
    document.getElementById('theme-dark')?.classList.remove('selected');
  }
}

/* ── Settings ─────────────────────────────────── */
function saveSettings() {
  const name   = document.getElementById('set-fullname')?.value.trim();
  const router = document.getElementById('set-router')?.value.trim();
  if (name) setText('user-name', name);
  const btn = document.querySelector('#section-settings .s-btn');
  if (btn) {
    btn.innerHTML = '<i class="bi bi-check-lg"></i> Saved!';
    btn.style.background = '#10b981';
    setTimeout(() => {
      btn.innerHTML = '<i class="bi bi-check-lg"></i> Save Changes';
      btn.style.background = '';
    }, 2000);
  }
}

/* ── Save network settings ────────────────────── */
function saveNetworkSettings() {
  const btn = document.querySelector('#section-settings .s-btn:last-child');
  if (btn) {
    btn.innerHTML = '<i class="bi bi-check-lg"></i> Applied!';
    btn.style.background = '#10b981';
    setTimeout(() => {
      btn.innerHTML = '<i class="bi bi-wifi"></i> Apply Network Settings';
      btn.style.background = '';
    }, 2000);
  }
}

/* ── Scan Buttons State Manager ──────────────── */
let _liveFeedActive   = false;
let _liveFeedSource   = null;

function updateScanButtons(state) {
  const fixedBtn = document.getElementById('scan-btn-fixed');
  const liveBtn  = document.getElementById('scan-btn-live');
  if (!fixedBtn || !liveBtn) return;

  if (state === 'idle') {
    fixedBtn.disabled = false;
    fixedBtn.style.opacity = '1';
    liveBtn.disabled  = false;
    liveBtn.style.opacity  = '1';
    liveBtn.innerHTML = '<i class="bi bi-broadcast"></i><span>Live Scan</span>';
    liveBtn.style.background = 'linear-gradient(135deg,#27ae60,#2ecc71)';
  } else if (state === 'scanning') {
    fixedBtn.disabled = true;
    fixedBtn.style.opacity = '0.6';
  } else if (state === 'live_on') {
    liveBtn.innerHTML = '<i class="bi bi-stop-circle-fill"></i><span>Stop Live</span>';
    liveBtn.style.background = 'linear-gradient(135deg,#e74c3c,#c0392b)';
    liveBtn.disabled  = false;
    fixedBtn.disabled = true;
    fixedBtn.style.opacity = '0.6';
  } else if (state === 'live_off') {
    updateScanButtons('idle');
  }
}

/* ── BUTTON 1: Fixed Scan — يسكان مرة واحدة ──────────── */
async function scanRealNetwork() {
  const status = document.getElementById('scan-status');
  const info   = document.getElementById('network-info');

  // إيقاف الـ live feed إذا كان يعمل
  if (_liveFeedActive) stopLiveScan();

  updateScanButtons('scanning');
  const fixedBtn = document.getElementById('scan-btn-fixed');
  if (fixedBtn) fixedBtn.innerHTML = '<i class="bi bi-radar"></i><span>Scanning…</span>';
  if (status) status.textContent = '⏳ Running fixed scan — wait ~60s…';

  try {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', '/api/trigger-scan', true);
    xhr.setRequestHeader('Content-Type', 'application/json');
    xhr.onload = function() {
      if (xhr.status === 200) {
        if (status) status.textContent = '⏳ Measuring speed — please wait…';

        setTimeout(async () => {
          try {
            const r2   = await fetch('/api/real-status');
            const d2   = await r2.json();
            const netR = await fetch('/api/network-info');
            const netD = await netR.json();

            if (d2.has_real) {
              setText('wifi-name',    netD.data?.wifi_name              || 'My WiFi');
              setText('local-ip',     netD.data?.local_ip               || '--');
              setText('real-speed',   (d2.data?.download_mbps  || '--') + ' Mbps');
              setText('real-devices', (d2.data?.connected_devices || '--') + ' devices');
              setText('real-rssi',    (d2.data?.rssi            || '--') + ' dBm');
              if (info) info.style.display = 'flex';
              if (status) status.textContent = '✅ Fixed scan complete!';

              // حدّث الـ KPIs من البيانات الحقيقية
              updateKPIs({
                current_mbps:      d2.data.download_mbps,
                upload_mbps:       d2.data.upload_mbps,
                connected_devices: d2.data.connected_devices,
                rssi:              d2.data.rssi,
              });

              setTimeout(() => { if (status) status.textContent = ''; }, 5000);
            } else {
              if (status) status.textContent = '⚠️ Still measuring — try again';
            }
          } catch(e) {
            if (status) status.textContent = '⚠️ Could not load results';
          }
          updateScanButtons('idle');
          if (fixedBtn) fixedBtn.innerHTML = '<i class="bi bi-radar"></i><span>Scan Real Network</span>';
        }, 65000);
      } else {
        throw new Error('Server error: ' + xhr.status);
      }
    };
    xhr.onerror = function() {
      if (status) status.textContent = '❌ Network error';
      updateScanButtons('idle');
      if (fixedBtn) fixedBtn.innerHTML = '<i class="bi bi-radar"></i><span>Scan Real Network</span>';
    };
    xhr.send(JSON.stringify({}));
  } catch(e) {
    if (status) status.textContent = '❌ ' + e.message;
    updateScanButtons('idle');
    if (fixedBtn) fixedBtn.innerHTML = '<i class="bi bi-radar"></i><span>Scan Real Network</span>';
  }
}

/* ── BUTTON 2: Live Scan — يتحدث كل 5 ثوان ────────────── */
function toggleLiveScan() {
  if (_liveFeedActive) {
    stopLiveScan();
  } else {
    startLiveScan();
  }
}

function startLiveScan() {
  if (_liveFeedActive) return;
  _liveFeedActive = true;
  updateScanButtons('live_on');

  const status = document.getElementById('scan-status');
  if (status) status.textContent = '📡 Live scan active…';

  startLiveFeed(); // تبدأ الـ SSE stream
}

function stopLiveScan() {
  _liveFeedActive = false;
  if (_liveFeedSource) {
    _liveFeedSource.close();
    _liveFeedSource = null;
  }
  updateScanButtons('live_off');
  const status = document.getElementById('scan-status');
  if (status) { status.textContent = '⏹ Live scan stopped'; setTimeout(() => { status.textContent=''; },3000); }
}

/* ── Utility ──────────────────────────────────── */
function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}
function colorCard(id, severity) {
  const el = document.getElementById(id);
  if (!el) return;
  el.style.borderColor = severity==='critical'?'#ef4444':severity==='warning'?'#f59e0b':'#10b981';
}

function loadDevices() {
  fetch('/api/real-status')
    .then(r => r.json())
    .then(res => {
      const d = res.data || {};
      const devices = d.connected_devices || 0;
      setText('dev-total',  devices || '--');
      setText('dev-active', devices || '--');
    }).catch(() => {});
}

/* ── Scan Device Details ──────────────────────── */
async function scanDeviceDetails() {
  const btn    = document.getElementById('dev-scan-btn');
  const status = document.getElementById('dev-scan-status');
  const tbody  = document.getElementById('dev-table-body');

  btn.disabled = true;
  btn.innerHTML = '<i class="bi bi-radar"></i> Scanning…';
  if (status) status.textContent = '⏳ Running ping sweep + nmap…';
  if (tbody)  tbody.innerHTML = '<tr><td colspan="8" class="loading-msg">⏳ Scanning network — please wait…</td></tr>';

  try {
    const res  = await fetch('/api/devices');
    const data = await res.json();
    if (data.status !== 'ok') throw new Error(data.message || 'Scan failed');

    const devices = data.data.ping_devices || [];
    const nmap    = data.data.nmap_devices  || [];
    const summary = data.data.summary       || {};

    // KPI cards
    setText('dev-total',   devices.length || '--');
    setText('dev-active',  devices.length || '--');
    setText('dev-router',  summary.router_ip || '--');
    setText('dev-myip',    summary.my_ip     || '--');
    setText('dev-vendors', Object.keys(summary.vendors || {}).length || '--');

    // Ping card
    setText('ping-count-badge', `${devices.length} devices`);
    const pingSum = document.getElementById('ping-summary');
    if (pingSum) {
      pingSum.innerHTML = devices.slice(0, 6).map(d =>
        `<span style="padding:3px 8px;background:var(--bg-secondary);border-radius:6px;font-size:11px">${d.ip}</span>`
      ).join('') + (devices.length > 6 ? `<span style="font-size:11px;color:var(--text-muted)"> +${devices.length - 6} more</span>` : '');
    }

    // nmap card
    setText('nmap-count-badge', `${nmap.length} hostnames`);
    const nmapSum = document.getElementById('nmap-summary');
    if (nmapSum) {
      nmapSum.innerHTML = nmap.length > 0
        ? nmap.slice(0, 5).map(([hostname]) =>
            `<span style="padding:3px 8px;background:var(--bg-secondary);border-radius:6px;font-size:11px">${hostname}</span>`
          ).join('')
        : '<span style="font-size:12px;color:var(--text-muted)">Not available (may be blocked on this network)</span>';
    }

    // Device Table — Identity System + Block / Limit
    setText('dev-table-count', `${devices.length} devices found`);
    if (tbody) {
      tbody.innerHTML = devices.length === 0
        ? '<tr><td colspan="11" class="loading-msg">No devices found</td></tr>'
        : devices.map((d, i) => {
            const isMe       = d.role && d.role.includes('This device');
            const isRouter   = d.role && d.role.includes('Router');
            const canControl = !isMe && !isRouter;

            // ── Identity confidence badge ──────────────────
            const confColor = d.confidence === 'high' ? '#27ae60'
                            : d.confidence === 'medium' ? '#f39c12' : '#95a5a6';
            const confIcon  = d.confidence === 'high' ? '🟢' : d.confidence === 'medium' ? '🟡' : '🔴';

            // ── Display name (Nickname → mDNS → type) ─────
            const displayName = d.display_name || d.nickname || d.mdns_name || d.type || d.hostname;
            const hasNickname = d.nickname && d.nickname.length > 0;
            const hasMdns     = d.mdns_name && d.mdns_name.length > 0;

            // ── Identity cell ──────────────────────────────
            let identityHtml = `<div style="font-weight:600;font-size:13px;color:${hasNickname?'#f39c12':'#e0e6f0'}">
              ${hasNickname ? '🏷️ ' : hasMdns ? '📡 ' : ''}${displayName}
            </div>`;
            if (d.mdns_name && !hasNickname) {
              identityHtml += `<div style="font-size:10px;color:#27ae60">mDNS: ${d.mdns_name}</div>`;
            }
            if (d.netbios_name) {
              identityHtml += `<div style="font-size:10px;color:#3498db">NetBIOS: ${d.netbios_name}</div>`;
            }
            if (d.os_hint) {
              identityHtml += `<div style="font-size:10px;color:#8892a4">${d.os_hint}</div>`;
            }
            if (d.open_ports && d.open_ports.length > 0) {
              const portStr = d.open_ports.slice(0,3).join(', ');
              identityHtml += `<div style="font-size:10px;color:#8b5cf6">Ports: ${portStr}</div>`;
            }

            // ── Rename button ──────────────────────────────
            const renameBtn = (canControl && d.mac && d.mac !== '--')
              ? `<button onclick="openRenameModal('${d.ip}','${d.mac}','${displayName}')"
                   style="padding:3px 8px;border-radius:6px;font-size:11px;border:none;cursor:pointer;
                          background:#f39c12;color:#fff;font-weight:600;margin-bottom:3px;display:block">
                   ✏️ Name
                 </button>` : '';

            const blockBtn = canControl
              ? `<button onclick="openBlockModal('${d.ip}','${d.mac}','${displayName}')"
                   style="padding:3px 10px;border-radius:6px;font-size:11px;border:none;cursor:pointer;
                          background:#c0392b;color:#fff;font-weight:600">
                   🚫 Block
                 </button>`
              : `<span style="font-size:11px;color:var(--text-muted)">—</span>`;

            const limitBtn = canControl
              ? `<button onclick="openLimitModal('${d.ip}','${d.mac}','${displayName}')"
                   style="padding:3px 10px;border-radius:6px;font-size:11px;border:none;cursor:pointer;
                          background:#8b5cf6;color:#fff;font-weight:600">
                   ⚡ Limit
                 </button>`
              : `<span style="font-size:11px;color:var(--text-muted)">—</span>`;

            return `
              <tr style="${isMe ? 'background:rgba(52,152,219,0.08)' : ''}">
                <td style="font-size:12px;color:var(--text-muted)">${i + 1}</td>
                <td style="font-family:monospace;font-size:13px;color:var(--blue);font-weight:600">${d.ip}</td>
                <td style="font-family:monospace;font-size:11px;color:#8892a4">${d.mac}</td>
                <td>${identityHtml}</td>
                <td style="font-size:11px;color:#8892a4">${d.vendor}</td>
                <td style="font-size:12px;font-weight:600;color:var(--green)">${d.role || '--'}</td>
                <td style="text-align:center"><span title="${d.identity_proof || ''}">${confIcon}</span></td>
                <td>${renameBtn}${blockBtn}</td>
                <td>${limitBtn}</td>
              </tr>`;
          }).join('');
    }

    // Vendor Chart
    const vendors = summary.vendors || {};
    if (Object.keys(vendors).length > 0 && typeof Chart !== 'undefined') {
      const vCtx = document.getElementById('chart-vendor')?.getContext('2d');
      if (vCtx) {
        if (window._vendorChart) window._vendorChart.destroy();
        window._vendorChart = new Chart(vCtx, {
          type: 'doughnut',
          data: {
            labels: Object.keys(vendors),
            datasets: [{ data: Object.values(vendors),
              backgroundColor: ['#3b82f6','#10b981','#f59e0b','#ef4444','#8b5cf6','#14b8a6','#94a3b8'],
              borderWidth: 0, hoverOffset: 6 }]
          },
          options: { cutout: '65%', plugins: { legend: { position: 'bottom', labels: { boxWidth: 12 } } } }
        });
      }
    }

    // Types Chart
    const types = summary.types || {};
    if (Object.keys(types).length > 0 && typeof Chart !== 'undefined') {
      const tCtx = document.getElementById('chart-device-types')?.getContext('2d');
      if (tCtx) {
        if (window._typesChart) window._typesChart.destroy();
        window._typesChart = new Chart(tCtx, {
          type: 'bar',
          data: {
            labels: Object.keys(types),
            datasets: [{ data: Object.values(types),
              backgroundColor: ['#3b82f6','#10b981','#f59e0b','#ef4444','#8b5cf6'],
              borderRadius: 6 }]
          },
          options: {
            plugins: { legend: { display: false } },
            scales: { x: { grid: { display: false } }, y: { ticks: { stepSize: 1 } } }
          }
        });
      }
    }

    if (status) {
      status.textContent = `✅ Done — ${devices.length} devices found`;
      setTimeout(() => { if (status) status.textContent = ''; }, 5000);
    }

    // ── حفظ بيانات الأجهزة لأزرار الإيميل ────────────────
    if (typeof _saveLastDeviceScan === 'function') {
      _saveLastDeviceScan(devices, data.data.network_info || {});
    }

  } catch(e) {
    console.error('Device scan error:', e);
    if (status) status.textContent = '❌ ' + e.message;
    if (tbody)  tbody.innerHTML = `<tr><td colspan="8" class="loading-msg">❌ ${e.message}</td></tr>`;
  }

  btn.disabled = false;
  btn.innerHTML = '<i class="bi bi-radar"></i> Scan Device Details';
}

async function sendReport() {
  const btn    = document.getElementById('report-btn');
  const status = document.getElementById('report-status');

  btn.disabled = true;
  btn.innerHTML = '<i class="bi bi-hourglass-split"></i> Sending…';
  if (status) status.textContent = '📧 Preparing report…';

  try {
    const res  = await fetch('/api/send-report', { method: 'POST' });
    const data = await res.json();
    if (data.success) {
      if (status) status.textContent = '✅ ' + data.message;
      btn.innerHTML = '<i class="bi bi-check-lg"></i> Report Sent!';
      setTimeout(() => {
        btn.innerHTML = '<i class="bi bi-envelope-fill"></i> Send Report to Email';
        btn.disabled = false;
        if (status) status.textContent = '';
      }, 4000);
    } else {
      if (status) status.textContent = '❌ ' + data.message;
      btn.disabled = false;
      btn.innerHTML = '<i class="bi bi-envelope-fill"></i> Send Report to Email';
    }
  } catch(e) {
    if (status) status.textContent = '❌ Failed to send';
    btn.disabled = false;
    btn.innerHTML = '<i class="bi bi-envelope-fill"></i> Send Report to Email';
  }
}
/* ══════════════════════════════════════════════════════════
   LEVEL 5 — ADMIN CONTROL
   Feature 13: Device Blocking
   Feature 14: Bandwidth Limiting
   Feature 15: Scheduled Reports
   ══════════════════════════════════════════════════════════ */

/* ── Modal helpers ──────────────────────────────────────── */
function showAdminModal() {
  const overlay = document.getElementById('admin-modal-overlay');
  if (overlay) { overlay.style.display = 'flex'; }
}

function closeAdminModal() {
  const overlay = document.getElementById('admin-modal-overlay');
  if (overlay) { overlay.style.display = 'none'; }
  const result = document.getElementById('modal-result');
  if (result)  { result.style.display = 'none'; result.textContent = ''; }
}

function showModalResult(msg, success) {
  const el = document.getElementById('modal-result');
  if (!el) return;
  el.style.display = 'block';
  el.style.background = success ? 'rgba(39,174,96,0.15)' : 'rgba(192,57,43,0.15)';
  el.style.color = success ? '#27ae60' : '#e74c3c';
  el.innerHTML = (success ? '✅ ' : '❌ ') + msg;
}

/* ── Feature 13: Block Device ───────────────────────────── */
function openBlockModal(ip, mac, vendor) {
  document.getElementById('modal-title').textContent = '⚡ Disconnect Device';
  document.getElementById('modal-device-info').innerHTML =
    `<b>IP:</b> <span style="color:#3498db;font-family:monospace">${ip}</span>
     &nbsp;|&nbsp; <b>MAC:</b> <span style="font-family:monospace">${mac}</span>
     &nbsp;|&nbsp; <b>Vendor:</b> ${vendor}`;
  document.getElementById('modal-body').innerHTML = `
    <p style="color:#e0e6f0;font-size:14px;margin-bottom:16px;line-height:1.6">
      This will send ARP packets to <b style="color:#3498db">${ip}</b> causing it to
      lose internet connection temporarily. The device will reconnect automatically after the duration.
    </p>
    <div style="margin-bottom:14px">
      <label style="font-size:13px;color:#8892a4;display:block;margin-bottom:6px">
        ⏱️ Disconnect Duration
      </label>
      <div style="display:grid;grid-template-columns:1fr 1fr 1fr 1fr;gap:8px" id="duration-btns">
        <button onclick="selectDuration(this,5)"
          style="padding:8px;border-radius:8px;border:2px solid #2a3050;background:#0f1117;color:#e0e6f0;cursor:pointer;font-size:13px;font-weight:600">
          5s
        </button>
        <button onclick="selectDuration(this,10)"
          style="padding:8px;border-radius:8px;border:2px solid #3498db;background:rgba(52,152,219,0.2);color:#3498db;cursor:pointer;font-size:13px;font-weight:600">
          10s ✓
        </button>
        <button onclick="selectDuration(this,30)"
          style="padding:8px;border-radius:8px;border:2px solid #2a3050;background:#0f1117;color:#e0e6f0;cursor:pointer;font-size:13px;font-weight:600">
          30s
        </button>
        <button onclick="selectDuration(this,60)"
          style="padding:8px;border-radius:8px;border:2px solid #2a3050;background:#0f1117;color:#e0e6f0;cursor:pointer;font-size:13px;font-weight:600">
          60s
        </button>
      </div>
      <input type="hidden" id="selected-duration" value="10"/>
    </div>
    <button onclick="disconnectDevice('${ip}','${mac}')"
      style="width:100%;padding:12px;border-radius:10px;border:none;cursor:pointer;
             background:linear-gradient(135deg,#c0392b,#e74c3c);color:#fff;
             font-weight:700;font-size:15px;letter-spacing:0.5px">
      ⚡ Disconnect Now
    </button>
    <div style="margin-top:10px;padding:10px;background:rgba(52,152,219,0.08);border-radius:8px;font-size:12px;color:#8892a4">
      🤖 Router IP is detected automatically — no manual input needed
    </div>`;
  showAdminModal();
}

function selectDuration(btn, seconds) {
  // Reset all buttons
  const btns = document.querySelectorAll('#duration-btns button');
  btns.forEach(b => {
    b.style.border     = '2px solid #2a3050';
    b.style.background = '#0f1117';
    b.style.color      = '#e0e6f0';
    b.textContent      = b.textContent.replace(' ✓','');
  });
  // Highlight selected
  btn.style.border     = '2px solid #3498db';
  btn.style.background = 'rgba(52,152,219,0.2)';
  btn.style.color      = '#3498db';
  btn.textContent      = btn.textContent + ' ✓';
  document.getElementById('selected-duration').value = seconds;
}

async function disconnectDevice(ip, mac) {
  const btn      = document.querySelector('[onclick*="disconnectDevice"]');
  const duration = parseInt(document.getElementById('selected-duration')?.value || 10);

  if (btn) { btn.disabled = true; btn.textContent = `⏳ Disconnecting for ${duration}s…`; }

  try {
    const res  = await fetch('/api/block-device', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ ip, mac, action: 'disconnect', duration })
    });
    const data = await res.json();

    if (data.success) {
      showModalResult(
        `✅ Disconnecting <b>${ip}</b> for <b>${duration} seconds</b><br>
         <small style="color:#8892a4">Router: ${data.router_ip} | Method: ${data.method}</small>`,
        true
      );
      // Countdown timer in result
      let remaining = duration;
      const interval = setInterval(() => {
        remaining--;
        const resultEl = document.getElementById('modal-result');
        if (remaining <= 0) {
          clearInterval(interval);
          if (resultEl) resultEl.innerHTML += '<br><span style="color:#27ae60">✅ Device should be reconnecting now</span>';
        }
      }, 1000);
    } else {
      showModalResult(data.message, false);
    }
  } catch(e) {
    showModalResult('Request failed: ' + e.message, false);
  } finally {
    if (btn) { btn.disabled = false; btn.textContent = '⚡ Disconnect Now'; }
  }
}

async function blockDevice(ip, mac, action) {
  // kept for backward compatibility
  const btn = event?.target;
  if (btn) { btn.disabled = true; btn.textContent = '⏳ Processing…'; }
  try {
    const res  = await fetch('/api/block-device', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ip, mac, action })
    });
    const data = await res.json();
    showModalResult(data.message, data.success);
  } catch(e) {
    showModalResult('Request failed: ' + e.message, false);
  } finally {
    if (btn) { btn.disabled = false; }
  }
}

/* ── Feature 14: Bandwidth Limiting ────────────────────── */
function openLimitModal(ip, mac, vendor) {
  document.getElementById('modal-title').textContent = '⚡ Limit Bandwidth';
  document.getElementById('modal-device-info').innerHTML =
    `<b>IP:</b> ${ip} &nbsp;|&nbsp; <b>MAC:</b> ${mac} &nbsp;|&nbsp; <b>Vendor:</b> ${vendor}`;
  document.getElementById('modal-body').innerHTML = `
    <p style="color:#e0e6f0;font-size:14px;margin-bottom:12px">
      Set a maximum bandwidth limit for this device.
    </p>
    <div class="form-group-s" style="margin-bottom:12px">
      <label style="font-size:13px;color:#8892a4;display:block;margin-bottom:6px">Limit (Mbps)</label>
      <input id="bw-limit-val" type="number" min="0.1" max="1000" step="0.5" value="2"
        style="width:100%;padding:8px 12px;border-radius:8px;background:#0f1117;border:1px solid #2a3050;color:#e0e6f0;font-size:14px"/>
    </div>
    <div style="display:flex;gap:10px">
      <button onclick="limitBandwidth('${ip}','${mac}','limit')"
        style="flex:1;padding:10px;border-radius:8px;border:none;cursor:pointer;background:#f39c12;color:#fff;font-weight:600;font-size:14px">
        ⚡ Apply Limit
      </button>
      <button onclick="limitBandwidth('${ip}','${mac}','remove')"
        style="flex:1;padding:10px;border-radius:8px;border:none;cursor:pointer;background:#27ae60;color:#fff;font-weight:600;font-size:14px">
        ✅ Remove Limit
      </button>
    </div>
    <div style="margin-top:12px;padding:10px;background:rgba(52,152,219,0.1);border-radius:8px;font-size:12px;color:#8892a4">
      💡 <b>Tip:</b> For reliable QoS, use your router's bandwidth control:
      <a href="http://192.168.0.1" target="_blank" style="color:#3498db">192.168.0.1</a>
      → QoS / Bandwidth Control → Add rule for MAC: <b>${mac}</b>
    </div>`;
  showAdminModal();
}

async function limitBandwidth(ip, mac, action) {
  const btn      = event.target;
  const limitVal = parseFloat(document.getElementById('bw-limit-val')?.value || 2);
  btn.disabled   = true;
  btn.textContent = '⏳ Processing…';
  try {
    const res  = await fetch('/api/limit-bandwidth', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ip, mac, action, limit_mbps: limitVal })
    });
    const data = await res.json();
    const msg  = data.message + (data.tip ? '<br><small style="color:#8892a4">' + data.tip + '</small>' : '');
    showModalResult(msg, data.success);
  } catch(e) {
    showModalResult('Request failed: ' + e.message, false);
  } finally {
    btn.disabled = false;
    btn.textContent = action === 'limit' ? '⚡ Apply Limit' : '✅ Remove Limit';
  }
}

/* ── Feature 15: Scheduled Reports ─────────────────────── */
document.addEventListener('DOMContentLoaded', () => {
  loadScheduleStatus();
  const freqEl = document.getElementById('sched-frequency');
  if (freqEl) {
    freqEl.addEventListener('change', () => {
      const wdGroup = document.getElementById('sched-weekday-group');
      if (wdGroup) wdGroup.style.display = freqEl.value === 'weekly' ? 'block' : 'none';
    });
  }
});

async function loadScheduleStatus() {
  try {
    const res  = await fetch('/api/schedule-report', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'status' })
    });
    const data = await res.json();
    const banner = document.getElementById('sched-status-banner');
    const txt    = document.getElementById('sched-status-text');
    if (data.active && banner && txt) {
      const s = data.schedule;
      const freqLabel = s.frequency === 'daily' ? 'Daily' : 'Weekly';
      txt.textContent = `Active — ${freqLabel} at ${String(s.hour).padStart(2,'0')}:00`;
      banner.style.display = 'block';
    }
  } catch(e) {}
}

async function setSchedule() {
  const frequency = document.getElementById('sched-frequency')?.value || 'weekly';
  const hour      = parseInt(document.getElementById('sched-hour')?.value || 8);
  const weekday   = parseInt(document.getElementById('sched-weekday')?.value || 6);
  const msg       = document.getElementById('sched-msg');

  try {
    const res  = await fetch('/api/schedule-report', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'set', frequency, hour, weekday })
    });
    const data = await res.json();
    if (msg) {
      msg.style.color = data.success ? '#27ae60' : '#e74c3c';
      msg.textContent = data.message;
    }
    if (data.success) {
      const banner = document.getElementById('sched-status-banner');
      const txt    = document.getElementById('sched-status-text');
      if (banner && txt) {
        const freqLabel = frequency === 'daily' ? 'Daily' : 'Weekly';
        txt.textContent = `Active — ${freqLabel} at ${String(hour).padStart(2,'0')}:00`;
        banner.style.display = 'block';
      }
    }
  } catch(e) {
    if (msg) { msg.style.color = '#e74c3c'; msg.textContent = '❌ Failed to set schedule'; }
  }
}

async function cancelSchedule() {
  const msg = document.getElementById('sched-msg');
  try {
    const res  = await fetch('/api/schedule-report', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'cancel' })
    });
    const data = await res.json();
    if (msg) {
      msg.style.color = data.success ? '#27ae60' : '#e74c3c';
      msg.textContent = data.message;
    }
    const banner = document.getElementById('sched-status-banner');
    if (banner && data.success) banner.style.display = 'none';
  } catch(e) {
    if (msg) { msg.style.color = '#e74c3c'; msg.textContent = '❌ Failed'; }
  }
}

async function sendReportNow() {
  const msg = document.getElementById('sched-msg');
  if (msg) { msg.style.color = '#3498db'; msg.textContent = '⏳ Sending report…'; }
  try {
    const res  = await fetch('/api/schedule-report', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action: 'send_now' })
    });
    const data = await res.json();
    if (msg) {
      msg.style.color = data.success ? '#27ae60' : '#e74c3c';
      msg.textContent = data.message;
    }
  } catch(e) {
    if (msg) { msg.style.color = '#e74c3c'; msg.textContent = '❌ Failed to send'; }
  }
}

/* ══════════════════════════════════════════════════════════
   ALL LEVELS — SECURITY / TOPOLOGY / AI INSIGHTS / MOBILE
   ══════════════════════════════════════════════════════════ */

/* Auto-load on section open */
const _origShowSection = window.showSection;
document.addEventListener('DOMContentLoaded', () => {
  loadQRCode();
  loadTelegramConfig();
  loadSecurityData();
  loadHeatmap();
});

/* ══ LEVEL 4 — SECURITY ═══════════════════════════════════ */

async function loadSecurityData() {
  try {
    const res  = await fetch('/api/security/intruders');
    const data = await res.json();
    if (data.status !== 'ok') return;

    setText('sec-intruder-count', data.intruder_alerts?.length || 0);
    setText('sec-known-count',    data.known_count || 0);
    setText('sec-whitelist-count',data.whitelist_count || 0);
    setText('sec-protection-status', data.whitelist_enabled ? '🟢 ON' : '🔴 OFF');
    setText('intruder-badge', data.intruder_alerts?.length || 0);

    // Intruder list
    const list = document.getElementById('intruder-list');
    if (list) {
      if (!data.intruder_alerts || data.intruder_alerts.length === 0) {
        list.innerHTML = '<div style="color:#27ae60;text-align:center;padding:20px;font-size:13px">✅ No intruders detected</div>';
      } else {
        list.innerHTML = data.intruder_alerts.slice(-20).reverse().map(a => `
          <div style="background:#1a1f2e;border-radius:8px;padding:10px 12px;margin-bottom:8px;border-left:3px solid #e74c3c">
            <div style="display:flex;justify-content:space-between;margin-bottom:4px">
              <span style="color:#e74c3c;font-weight:600;font-size:13px">${a.reason}</span>
              <span style="font-size:11px;color:#8892a4">${a.timestamp}</span>
            </div>
            <div style="font-family:monospace;font-size:12px;color:#e0e6f0">
              IP: <b>${a.ip}</b> &nbsp;|&nbsp; MAC: <b>${a.mac}</b>
            </div>
          </div>`).join('');
      }
    }

    // Load whitelist
    loadWhitelist();
  } catch(e) { console.error('Security load error:', e); }
}

async function loadWhitelist() {
  try {
    const res  = await fetch('/api/security/whitelist');
    const data = await res.json();
    const wl   = data.whitelist || {};
    const list = document.getElementById('wl-list');
    const btn  = document.getElementById('wl-toggle-btn');

    if (btn) {
      btn.textContent = wl.enabled ? '✅ Enabled' : 'Enable';
      btn.style.background = wl.enabled ? '#27ae60' : '#e74c3c';
    }

    const macs = wl.macs || [];
    if (list) {
      list.innerHTML = macs.length === 0
        ? '<div style="color:#8892a4;font-size:12px;text-align:center;padding:8px">No MACs in whitelist</div>'
        : macs.map(m => {
            const mac   = typeof m === 'object' ? m.mac   : m;
            const label = typeof m === 'object' ? m.label : '';
            return `<div style="display:flex;justify-content:space-between;align-items:center;padding:6px 8px;background:#0f1117;border-radius:6px;margin-bottom:4px">
              <span style="font-family:monospace;font-size:12px;color:#3498db">${mac}</span>
              <span style="font-size:11px;color:#8892a4">${label}</span>
              <button onclick="removeFromWhitelist('${mac}')" style="background:none;border:none;color:#e74c3c;cursor:pointer;font-size:14px">×</button>
            </div>`;
          }).join('');
    }
  } catch(e) {}
}

async function toggleWhitelist() {
  const res  = await fetch('/api/security/whitelist', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action:'toggle'})
  });
  const data = await res.json();
  const msg  = document.getElementById('wl-msg');
  if (msg) { msg.style.color = data.success?'#27ae60':'#e74c3c'; msg.textContent = data.message; }
  loadSecurityData();
}

async function addToWhitelist() {
  const mac   = document.getElementById('wl-mac-input')?.value.trim();
  const label = document.getElementById('wl-label-input')?.value.trim();
  if (!mac) return;
  const res  = await fetch('/api/security/whitelist', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action:'add', mac, label})
  });
  const data = await res.json();
  const msg  = document.getElementById('wl-msg');
  if (msg) { msg.style.color = data.success?'#27ae60':'#e74c3c'; msg.textContent = data.message; }
  if (data.success) {
    document.getElementById('wl-mac-input').value   = '';
    document.getElementById('wl-label-input').value = '';
    loadWhitelist();
  }
}

async function removeFromWhitelist(mac) {
  await fetch('/api/security/whitelist', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action:'remove', mac})
  });
  loadWhitelist();
}

async function importCurrentDevices() {
  const res  = await fetch('/api/security/whitelist', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action:'import_current'})
  });
  const data = await res.json();
  const msg  = document.getElementById('wl-msg');
  if (msg) { msg.style.color = data.success?'#27ae60':'#e74c3c'; msg.textContent = data.message; }
  loadWhitelist();
}

async function clearKnownDevices() {
  if (!confirm('Reset all known devices? Intruder detection will start fresh.')) return;
  await fetch('/api/security/known-devices', {method:'DELETE'});
  loadSecurityData();
}

/* ══ LEVEL 3 — TOPOLOGY + HEATMAP ════════════════════════ */

async function loadTopology() {
  const placeholder = document.getElementById('topology-placeholder');
  const canvas      = document.getElementById('topology-canvas');
  if (placeholder) placeholder.textContent = '⏳ Scanning network…';

  try {
    const res  = await fetch('/api/topology');
    const data = await res.json();
    if (data.status !== 'ok') throw new Error(data.message);

    const { nodes, links, router, my_ip } = data;
    if (placeholder) placeholder.style.display = 'none';
    if (canvas) {
      canvas.style.display = 'block';
      drawTopology(canvas, nodes, links, router, my_ip);
    }
  } catch(e) {
    if (placeholder) { placeholder.style.display='flex'; placeholder.textContent = '❌ ' + e.message; }
  }
}

function drawTopology(canvas, nodes, links, router, my_ip) {
  const container = canvas.parentElement;
  canvas.width    = container.offsetWidth || 600;
  canvas.height   = container.offsetHeight || 450;
  const ctx       = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;

  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = '#0f1117';
  ctx.fillRect(0, 0, W, H);

  if (!nodes || nodes.length === 0) {
    ctx.fillStyle = '#8892a4'; ctx.font = '14px Arial'; ctx.textAlign = 'center';
    ctx.fillText('No devices found', W/2, H/2);
    return;
  }

  // Position nodes in circle around router
  const positions = {};
  const routerNode = nodes.find(n => n.id === router);
  const otherNodes = nodes.filter(n => n.id !== router);

  // Router at center
  const cx = W/2, cy = H/2;
  if (routerNode) positions[router] = {x: cx, y: cy};

  // Others in circle
  const r = Math.min(W, H) * 0.35;
  otherNodes.forEach((n, i) => {
    const angle = (2 * Math.PI * i / otherNodes.length) - Math.PI/2;
    positions[n.id] = {x: cx + r * Math.cos(angle), y: cy + r * Math.sin(angle)};
  });

  // Draw links
  ctx.strokeStyle = 'rgba(52,152,219,0.3)';
  ctx.lineWidth = 1.5;
  links.forEach(l => {
    const s = positions[l.source], t = positions[l.target];
    if (!s || !t) return;
    ctx.beginPath();
    ctx.moveTo(s.x, s.y);
    ctx.lineTo(t.x, t.y);
    ctx.stroke();
  });

  // Draw nodes
  const colors = {router:'#3498db', me:'#27ae60', mobile:'#f39c12', laptop:'#8b5cf6', unknown:'#95a5a6'};
  nodes.forEach(n => {
    const pos = positions[n.id];
    if (!pos) return;
    const color = n.id === router ? colors.router : n.id === my_ip ? colors.me : colors[n.type] || colors.unknown;
    const size  = n.id === router ? 22 : 14;

    // Glow
    const grd = ctx.createRadialGradient(pos.x, pos.y, 0, pos.x, pos.y, size*2);
    grd.addColorStop(0, color + '44');
    grd.addColorStop(1, 'transparent');
    ctx.beginPath(); ctx.arc(pos.x, pos.y, size*2, 0, Math.PI*2);
    ctx.fillStyle = grd; ctx.fill();

    // Node circle
    ctx.beginPath(); ctx.arc(pos.x, pos.y, size, 0, Math.PI*2);
    ctx.fillStyle = color; ctx.fill();
    ctx.strokeStyle = '#fff'; ctx.lineWidth = 2; ctx.stroke();

    // Label
    ctx.fillStyle = '#e0e6f0'; ctx.font = `${n.id===router?'bold ':''}11px monospace`;
    ctx.textAlign = 'center';
    const label = n.id === router ? '📡 Router' : n.id === my_ip ? '🖥️ Me' : n.ip || n.id;
    ctx.fillText(label, pos.x, pos.y + size + 14);
    if (n.id !== router && n.id !== my_ip) {
      ctx.fillStyle = '#8892a4'; ctx.font = '10px monospace';
      ctx.fillText(n.vendor || '', pos.x, pos.y + size + 26);
    }
  });
}

async function loadHeatmap() {
  try {
    const res  = await fetch('/api/heatmap');
    const data = await res.json();
    if (data.status !== 'ok') return;

    const grid   = document.getElementById('heatmap-grid');
    if (!grid) return;

    const cells  = data.data || [];
    const days   = ['Mon','Tue','Wed','Thu','Fri','Sat','Sun'];
    const maxVal = Math.max(...cells.map(c => c.avg_mbps), 1);

    // Build grid: hours as columns, days as rows
    let html = '<div style="display:grid;grid-template-columns:40px repeat(24,18px);gap:2px;font-size:10px">';
    // Header row
    html += '<div></div>';
    for (let h = 0; h < 24; h++) {
      html += `<div style="text-align:center;color:#8892a4;padding:2px 0">${h}</div>`;
    }
    for (let d = 0; d < 7; d++) {
      html += `<div style="color:#8892a4;display:flex;align-items:center">${days[d]}</div>`;
      for (let h = 0; h < 24; h++) {
        const cell = cells.find(c => c.day === d && c.hour === h);
        const val  = cell ? cell.avg_mbps : 0;
        const intensity = Math.round((val / maxVal) * 255);
        const r = Math.round(52 + (231-52)*(val/maxVal));
        const g = Math.round(152 + (76-152)*(val/maxVal));
        const b = Math.round(219 + (60-219)*(val/maxVal));
        const bg = val > 0 ? `rgb(${r},${g},${b})` : '#1a1f2e';
        html += `<div title="${days[d]} ${h}:00 — ${val} Mbps (${cell?.count||0} readings)"
          style="width:18px;height:18px;border-radius:3px;background:${bg};cursor:pointer"></div>`;
      }
    }
    html += '</div>';
    html += '<div style="display:flex;align-items:center;gap:8px;margin-top:8px;font-size:11px;color:#8892a4">';
    html += '<span>Low</span>';
    for (let i = 0; i <= 10; i++) {
      const r = Math.round(52 + (231-52)*(i/10));
      const g = Math.round(152 + (76-152)*(i/10));
      const b = Math.round(219 + (60-219)*(i/10));
      html += `<div style="width:16px;height:16px;border-radius:3px;background:rgb(${r},${g},${b})"></div>`;
    }
    html += '<span>High</span></div>';
    grid.innerHTML = html;
  } catch(e) { console.error('Heatmap error:', e); }
}

/* ══ LEVEL 2 — AI INSIGHTS ═══════════════════════════════ */

async function loadAutoHeal() {
  const scoreEl  = document.getElementById('health-score-val');
  const labelEl  = document.getElementById('health-score-label');
  const barEl    = document.getElementById('health-bar');
  const statsEl  = document.getElementById('health-stats');
  const listEl   = document.getElementById('autoheal-list');

  if (scoreEl) scoreEl.textContent = '…';
  try {
    const res  = await fetch('/api/auto-heal');
    const data = await res.json();
    if (data.status !== 'ok') throw new Error(data.message);

    const score = data.health_score || 0;
    const color = score >= 80 ? '#27ae60' : score >= 50 ? '#f39c12' : '#e74c3c';
    const label = score >= 80 ? 'Excellent' : score >= 60 ? 'Good' : score >= 40 ? 'Fair' : 'Poor';

    if (scoreEl) { scoreEl.textContent = score; scoreEl.style.color = color; }
    if (labelEl) { labelEl.textContent = label; labelEl.style.color = color; }
    if (barEl)   { barEl.style.width = score + '%'; barEl.style.background = `linear-gradient(90deg,${color},${color}88)`; }

    const s = data.stats || {};
    if (statsEl) statsEl.innerHTML = `
      <span>⬇️ Avg DL: ${s.dl_avg} Mbps</span>
      <span>⬆️ Avg UL: ${s.ul_avg} Mbps</span>
      <span>📱 Avg Devices: ${s.dv_avg}</span>
      <span>📶 Avg RSSI: ${s.rs_avg} dBm</span>`;

    if (listEl) {
      listEl.innerHTML = (data.recommendations || []).map(r => `
        <div style="background:#1a1f2e;border-radius:10px;padding:14px 16px;margin-bottom:12px;border-left:4px solid ${r.severity==='critical'?'#e74c3c':r.severity==='warning'?'#f39c12':'#27ae60'}">
          <div style="font-size:15px;font-weight:600;color:#e0e6f0;margin-bottom:8px">${r.icon} ${r.issue}</div>
          <div style="font-size:12px;color:#8892a4;line-height:1.8">${(r.steps||[]).join('<br>')}</div>
        </div>`).join('');
    }
  } catch(e) {
    if (scoreEl) scoreEl.textContent = '!';
    if (listEl) listEl.innerHTML = `<div style="color:#e74c3c;padding:16px">❌ ${e.message}</div>`;
  }
}

async function loadAnomalies() {
  const list = document.getElementById('anomaly-list');
  if (list) list.innerHTML = '<div style="color:#8892a4;padding:16px;text-align:center">⏳ Analysing…</div>';
  try {
    const res  = await fetch('/api/anomaly-detect');
    const data = await res.json();
    if (data.status !== 'ok') throw new Error(data.message);

    if (!list) return;
    const s = data.stats || {};
    let html = `<div style="background:#0f1117;border-radius:8px;padding:10px 14px;margin-bottom:12px;font-size:12px;color:#8892a4;display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px">
      <span>📊 Total readings: <b style="color:#e0e6f0">${s.total_readings||0}</b></span>
      <span>⬇️ Avg DL: <b style="color:#3498db">${s.dl_mean||0} Mbps</b></span>
      <span>📱 Avg Devices: <b style="color:#8b5cf6">${s.dv_mean||0}</b></span>
    </div>`;

    if (!data.anomalies || data.anomalies.length === 0) {
      html += '<div style="color:#27ae60;text-align:center;padding:20px;font-size:13px">✅ No anomalies detected in recent data</div>';
    } else {
      html += data.anomalies.map(a => `
        <div style="background:#1a1f2e;border-radius:8px;padding:10px 14px;margin-bottom:8px;border-left:3px solid ${a.severity==='critical'?'#e74c3c':'#f39c12'}">
          <div style="display:flex;justify-content:space-between;margin-bottom:4px">
            <span style="color:${a.severity==='critical'?'#e74c3c':'#f39c12'};font-weight:600;font-size:13px">⚠️ ${a.type}</span>
            <span style="font-size:11px;color:#8892a4">${a.timestamp}</span>
          </div>
          <div style="font-size:12px;color:#8892a4">
            DL: <b>${a.download_mbps} Mbps</b> (Z=${a.dl_zscore}) &nbsp;|&nbsp;
            Devices: <b>${a.devices}</b> (Z=${a.dv_zscore})
          </div>
        </div>`).join('');
    }
    list.innerHTML = html;
  } catch(e) {
    if (list) list.innerHTML = `<div style="color:#e74c3c;padding:16px">❌ ${e.message}</div>`;
  }
}

/* ══ LEVEL 1 — QR CODE + TELEGRAM ════════════════════════ */

async function loadQRCode() {
  try {
    const res  = await fetch('/api/qr-code');
    const data = await res.json();
    if (data.status !== 'ok') return;

    const urlEl  = document.getElementById('qr-url');
    const imgEl  = document.getElementById('qr-image');
    const phEl   = document.getElementById('qr-placeholder');

    if (urlEl) urlEl.textContent = data.url;

    if (data.qr_b64 && imgEl) {
      imgEl.src = 'data:image/png;base64,' + data.qr_b64;
      imgEl.style.display = 'block';
      if (phEl) phEl.style.display = 'none';
    } else if (data.qr_url && imgEl) {
      imgEl.src = data.qr_url;
      imgEl.style.display = 'block';
      if (phEl) phEl.style.display = 'none';
    }
  } catch(e) { console.error('QR error:', e); }
}

async function loadTelegramConfig() {
  try {
    const res  = await fetch('/api/telegram-config');
    const data = await res.json();
    const cfg  = data.config || {};
    const tokenEl = document.getElementById('tg-token');
    const chatEl  = document.getElementById('tg-chatid');
    const btnEl   = document.getElementById('tg-toggle-btn');
    if (chatEl && cfg.chat_id)   chatEl.value = cfg.chat_id;
    if (btnEl) {
      btnEl.textContent   = cfg.enabled ? '✅ Enabled' : 'Enable';
      btnEl.style.background = cfg.enabled ? '#27ae60' : '#8b5cf6';
    }
  } catch(e) {}
}

async function saveTelegramConfig() {
  const token = document.getElementById('tg-token')?.value.trim();
  const chat  = document.getElementById('tg-chatid')?.value.trim();
  const msg   = document.getElementById('tg-msg');
  const res   = await fetch('/api/telegram-config', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action:'save', bot_token:token, chat_id:chat})
  });
  const data = await res.json();
  if (msg) { msg.style.color = data.success?'#27ae60':'#e74c3c'; msg.textContent = data.message; }
}

async function testTelegram() {
  const token = document.getElementById('tg-token')?.value.trim();
  const chat  = document.getElementById('tg-chatid')?.value.trim();
  const msg   = document.getElementById('tg-msg');
  if (msg) { msg.style.color='#3498db'; msg.textContent='⏳ Sending test…'; }
  const res  = await fetch('/api/telegram-config', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action:'test', bot_token:token, chat_id:chat})
  });
  const data = await res.json();
  if (msg) { msg.style.color = data.success?'#27ae60':'#e74c3c'; msg.textContent = data.message; }
}

async function toggleTelegram() {
  const res  = await fetch('/api/telegram-config', {
    method: 'POST', headers: {'Content-Type':'application/json'},
    body: JSON.stringify({action:'toggle'})
  });
  const data = await res.json();
  const btn  = document.getElementById('tg-toggle-btn');
  const msg  = document.getElementById('tg-msg');
  if (btn) {
    btn.textContent    = data.enabled ? '✅ Enabled' : 'Enable';
    btn.style.background = data.enabled ? '#27ae60' : '#8b5cf6';
  }
  if (msg) { msg.style.color = '#27ae60'; msg.textContent = data.message; }
}

/* ══════════════════════════════════════════════════════════
   SMS ALERTS — Twilio
   ══════════════════════════════════════════════════════════ */

document.addEventListener('DOMContentLoaded', () => {
  loadSMSConfig();
});

async function loadSMSConfig() {
  try {
    const res  = await fetch('/api/sms-config');
    const data = await res.json();
    if (data.status !== 'ok') return;
    const cfg = data.config || {};

    // Fill number
    const numEl = document.getElementById('sms-to-number');
    if (numEl && cfg.to_number) numEl.value = cfg.to_number;

    // Fill checkboxes
    const setChk = (id, val) => {
      const el = document.getElementById(id);
      if (el) el.checked = val !== false;
    };
    setChk('sms-alert-disconnect', cfg.alert_disconnect);
    setChk('sms-alert-scan',       cfg.alert_scan);
    setChk('sms-alert-ai',         cfg.alert_ai);
    setChk('sms-alert-newdevice',  cfg.alert_newdevice);

    // Toggle button
    const btn    = document.getElementById('sms-toggle-btn');
    const badge  = document.getElementById('sms-status-badge');
    const banner = document.getElementById('sms-active-banner');
    const numSpan = document.getElementById('sms-active-number');

    if (cfg.enabled) {
      if (btn)    { btn.textContent = '✅ Enabled'; btn.style.background = '#27ae60'; }
      if (badge)  { badge.style.display = 'inline-block'; }
      if (banner) { banner.style.display = 'block'; }
      if (numSpan && cfg.to_number) numSpan.textContent = cfg.to_number;
    }
  } catch(e) {}
}

async function saveSMSConfig() {
  const toNumber  = document.getElementById('sms-to-number')?.value.trim();
  const msgEl     = document.getElementById('sms-msg');

  if (!toNumber) {
    if (msgEl) { msgEl.style.color='#e74c3c'; msgEl.textContent='❌ Enter your phone number first'; }
    return;
  }
  if (!toNumber.startsWith('+')) {
    if (msgEl) { msgEl.style.color='#e74c3c'; msgEl.textContent='❌ Number must start with + (e.g. +96812345678)'; }
    return;
  }

  if (msgEl) { msgEl.style.color='#3498db'; msgEl.textContent='⏳ Saving…'; }

  try {
    const res  = await fetch('/api/sms-config', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        action:           'save',
        to_number:        toNumber,
        alert_disconnect: document.getElementById('sms-alert-disconnect')?.checked ?? true,
        alert_scan:       document.getElementById('sms-alert-scan')?.checked ?? true,
        alert_ai:         document.getElementById('sms-alert-ai')?.checked ?? true,
        alert_newdevice:  document.getElementById('sms-alert-newdevice')?.checked ?? true,
      })
    });
    const data = await res.json();
    if (msgEl) {
      msgEl.style.color = data.success ? '#27ae60' : '#e74c3c';
      msgEl.textContent = data.message;
    }
    if (data.success) {
      const banner  = document.getElementById('sms-active-banner');
      const numSpan = document.getElementById('sms-active-number');
      if (numSpan) numSpan.textContent = toNumber;
    }
  } catch(e) {
    if (msgEl) { msgEl.style.color='#e74c3c'; msgEl.textContent='❌ Failed to save'; }
  }
}

async function testSMS() {
  const toNumber = document.getElementById('sms-to-number')?.value.trim();
  const msgEl    = document.getElementById('sms-msg');

  if (!toNumber || !toNumber.startsWith('+')) {
    if (msgEl) { msgEl.style.color='#e74c3c'; msgEl.textContent='❌ Enter a valid phone number first (+country code)'; }
    return;
  }

  if (msgEl) { msgEl.style.color='#3498db'; msgEl.textContent='⏳ Sending test SMS…'; }

  try {
    const res  = await fetch('/api/sms-config', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ action: 'test', to_number: toNumber })
    });
    const data = await res.json();
    if (msgEl) {
      msgEl.style.color = data.success ? '#27ae60' : '#e74c3c';
      msgEl.textContent = data.message;
    }
  } catch(e) {
    if (msgEl) { msgEl.style.color='#e74c3c'; msgEl.textContent='❌ Failed to send test'; }
  }
}

async function toggleSMS() {
  const msgEl = document.getElementById('sms-msg');
  try {
    const res  = await fetch('/api/sms-config', {
      method:  'POST',
      headers: { 'Content-Type': 'application/json' },
      body:    JSON.stringify({ action: 'toggle' })
    });
    const data = await res.json();
    const btn    = document.getElementById('sms-toggle-btn');
    const badge  = document.getElementById('sms-status-badge');
    const banner = document.getElementById('sms-active-banner');

    if (data.enabled) {
      if (btn)    { btn.textContent = '✅ Enabled'; btn.style.background = '#27ae60'; }
      if (badge)  { badge.style.display = 'inline-block'; }
      if (banner) { banner.style.display = 'block'; }
    } else {
      if (btn)    { btn.textContent = 'Enable'; btn.style.background = '#8b5cf6'; }
      if (badge)  { badge.style.display = 'none'; }
      if (banner) { banner.style.display = 'none'; }
    }
    if (msgEl) { msgEl.style.color = '#27ae60'; msgEl.textContent = data.message; }
  } catch(e) {
    if (msgEl) { msgEl.style.color='#e74c3c'; msgEl.textContent='❌ Failed'; }
  }
}

/* ══════════════════════════════════════════════════════════
   DEVICE IDENTITY — Rename / Nickname System
   ══════════════════════════════════════════════════════════ */

function openRenameModal(ip, mac, currentName) {
  document.getElementById('modal-title').textContent = '✏️ Name This Device';
  document.getElementById('modal-device-info').innerHTML =
    `<b>IP:</b> <span style="color:#3498db;font-family:monospace">${ip}</span>
     &nbsp;|&nbsp; <b>MAC:</b> <span style="font-family:monospace;font-size:12px">${mac}</span>`;

  document.getElementById('modal-body').innerHTML = `
    <p style="color:#8892a4;font-size:13px;margin-bottom:14px;line-height:1.6">
      Give this device a name so you can identify it easily in every scan.
    </p>
    <div style="margin-bottom:14px">
      <label style="font-size:12px;color:#8892a4;display:block;margin-bottom:6px">Device Name</label>
      <input id="nickname-input" type="text"
        value="${currentName !== mac ? currentName : ''}"
        placeholder="e.g. iPhone Mohsin, Work Laptop, Smart TV..."
        style="width:100%;padding:10px 12px;border-radius:8px;background:#0f1117;
               border:1px solid #3498db;color:#e0e6f0;font-size:14px;outline:none"
        onkeydown="if(event.key==='Enter') saveNickname('${mac}')"/>
    </div>
    <!-- Quick name suggestions -->
    <div style="display:flex;flex-wrap:wrap;gap:6px;margin-bottom:14px">
      ${['📱 My iPhone','💻 My MacBook','📺 Smart TV','🖨️ Printer',
         '🎮 PlayStation','💻 Work Laptop','📱 iPad','🔊 Speaker']
        .map(n => `<button onclick="document.getElementById('nickname-input').value='${n}'"
          style="padding:4px 10px;border-radius:12px;border:1px solid #2a3050;
                 background:#0f1117;color:#8892a4;cursor:pointer;font-size:12px">
          ${n}</button>`).join('')}
    </div>
    <div style="display:flex;gap:8px">
      <button onclick="saveNickname('${mac}')"
        style="flex:1;padding:10px;border-radius:8px;border:none;cursor:pointer;
               background:linear-gradient(135deg,#f39c12,#e67e22);
               color:#fff;font-weight:700;font-size:14px">
        💾 Save Name
      </button>
      <button onclick="deleteNickname('${mac}')"
        style="padding:10px 16px;border-radius:8px;border:none;cursor:pointer;
               background:#2a3050;color:#8892a4;font-size:13px">
        🗑️ Clear
      </button>
    </div>`;

  showAdminModal();
  setTimeout(() => document.getElementById('nickname-input')?.focus(), 100);
}

async function saveNickname(mac) {
  const nickname = document.getElementById('nickname-input')?.value.trim();
  if (!nickname) {
    showModalResult('Please enter a name', false);
    return;
  }
  try {
    const res  = await fetch('/api/device-nickname', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({mac, nickname})
    });
    const data = await res.json();
    showModalResult(data.message, data.success);
    if (data.success) {
      // Refresh device list after 1 second
      setTimeout(() => { closeAdminModal(); scanDeviceDetails(); }, 1200);
    }
  } catch(e) {
    showModalResult('Failed: ' + e.message, false);
  }
}

async function deleteNickname(mac) {
  try {
    const res  = await fetch('/api/device-nickname', {
      method: 'DELETE',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({mac})
    });
    const data = await res.json();
    showModalResult(data.message, data.success);
    if (data.success) {
      setTimeout(() => { closeAdminModal(); scanDeviceDetails(); }, 1000);
    }
  } catch(e) {
    showModalResult('Failed: ' + e.message, false);
  }
}