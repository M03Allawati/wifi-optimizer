"""
email_service.py
يرسل إيميلات للمستخدمين — Welcome, Login, Report
"""
import os
import smtplib
import sys
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import EMAIL_HOST, EMAIL_PASSWORD, EMAIL_PORT, EMAIL_SENDER


def _send(to_email: str, subject: str, html: str):
    """الدالة الأساسية للإرسال."""
    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = f"WiFi Optimizer NOC <{EMAIL_SENDER}>"
        msg["To"]      = to_email
        msg.attach(MIMEText(html, "html"))

        with smtplib.SMTP(EMAIL_HOST, EMAIL_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, to_email, msg.as_string())
        print(f"[Email] ✅ Sent to {to_email}: {subject}")
        return True
    except Exception as e:
        print(f"[Email] ❌ Failed: {e}")
        return False


def send_welcome_email(to_email: str, username: str):
    """إيميل ترحيب عند التسجيل."""
    html = f"""
    <div style="font-family:Inter,sans-serif;max-width:600px;margin:auto;background:#f8fafc;border-radius:12px;overflow:hidden">
      <div style="background:linear-gradient(135deg,#3b82f6,#8b5cf6);padding:32px;text-align:center">
        <h1 style="color:#fff;margin:0;font-size:24px">🛜 WiFi Optimizer NOC</h1>
        <p style="color:#e0e7ff;margin:8px 0 0">AI-Powered Network Operations Center</p>
      </div>
      <div style="padding:32px;background:#fff">
        <h2 style="color:#1e293b">Welcome, {username}! 👋</h2>
        <p style="color:#64748b;line-height:1.7">
          Your account has been created successfully. You now have access to:
        </p>
        <ul style="color:#64748b;line-height:2">
          <li>📡 Real-time network monitoring</li>
          <li>🤖 AI-powered bandwidth prediction</li>
          <li>📊 3-model AI comparison (Linear, Random Forest, XGBoost)</li>
          <li>🔔 Automated network alerts</li>
          <li>📧 Email network reports</li>
        </ul>
        <div style="background:#f1f5f9;border-radius:8px;padding:16px;margin-top:24px">
          <p style="margin:0;color:#475569;font-size:14px">
            <b>Account:</b> {username}<br>
            <b>Email:</b> {to_email}<br>
            <b>Registered:</b> {datetime.now().strftime('%Y-%m-%d %H:%M')}
          </p>
        </div>
        <p style="color:#94a3b8;font-size:12px;margin-top:24px">
          This is an automated message from WiFi Optimizer NOC System.
        </p>
      </div>
    </div>
    """
    return _send(to_email, "🛜 Welcome to WiFi Optimizer NOC!", html)


def send_login_email(to_email: str, username: str):
    """إيميل تنبيه عند الدخول."""
    html = f"""
    <div style="font-family:Inter,sans-serif;max-width:600px;margin:auto;background:#f8fafc;border-radius:12px;overflow:hidden">
      <div style="background:linear-gradient(135deg,#10b981,#3b82f6);padding:32px;text-align:center">
        <h1 style="color:#fff;margin:0;font-size:24px">🔐 Login Notification</h1>
        <p style="color:#d1fae5;margin:8px 0 0">WiFi Optimizer NOC</p>
      </div>
      <div style="padding:32px;background:#fff">
        <h2 style="color:#1e293b">New Login Detected</h2>
        <p style="color:#64748b;line-height:1.7">
          Hi <b>{username}</b>, a new login to your WiFi Optimizer account was detected.
        </p>
        <div style="background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;padding:16px;margin-top:16px">
          <p style="margin:0;color:#166534;font-size:14px">
            <b>👤 User:</b> {username}<br>
            <b>🕐 Time:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}<br>
            <b>✅ Status:</b> Login successful
          </p>
        </div>
        <p style="color:#ef4444;font-size:13px;margin-top:16px">
          If this wasn't you, please change your password immediately.
        </p>
      </div>
    </div>
    """
    return _send(to_email, "🔐 New Login — WiFi Optimizer NOC", html)


def send_network_report(to_email: str, username: str,
                        network_data: dict, model_metrics: list,
                        predictions: list):
    """إرسال تقرير شامل للمستخدم."""

    # Network summary
    dl   = network_data.get("download_mbps", 0)
    ul   = network_data.get("upload_mbps", 0)
    dev  = network_data.get("connected_devices", 0)
    rssi = network_data.get("rssi", -99)
    wifi = network_data.get("wifi_name", "Unknown")

    rssi_label = "Excellent" if rssi >= -50 else "Good" if rssi >= -60 else "Fair" if rssi >= -70 else "Weak"

    # Best model
    best = next((m for m in model_metrics if m.get("is_best")), model_metrics[0] if model_metrics else {})

    # Models table rows
    models_rows = "".join([f"""
        <tr style="border-bottom:1px solid #e2e8f0">
          <td style="padding:10px;font-weight:{'700' if m.get('is_best') else '400'};color:{'#3b82f6' if m.get('is_best') else '#374151'}">
            {'★ ' if m.get('is_best') else ''}{m.get('model_name','--')}
          </td>
          <td style="padding:10px;text-align:center;color:#374151">{m.get('mae', 0):.4f}</td>
          <td style="padding:10px;text-align:center;color:#374151">{m.get('rmse', 0):.4f}</td>
          <td style="padding:10px;text-align:center;color:#374151">{m.get('r2_score', 0):.4f}</td>
        </tr>
    """ for m in model_metrics])

    # Recent predictions (last 5)
    recent = predictions[:5] if predictions else []
    pred_rows = "".join([f"""
        <tr style="border-bottom:1px solid #e2e8f0">
          <td style="padding:8px;font-size:12px;color:#64748b">{str(p.get('timestamp',''))[:16]}</td>
          <td style="padding:8px;text-align:center;color:#374151">{p.get('current_mbps',0):.1f}</td>
          <td style="padding:8px;text-align:center;color:#3b82f6">{p.get('predicted_mbps',0):.1f}</td>
          <td style="padding:8px;text-align:center">
            <span style="padding:2px 8px;border-radius:4px;font-size:11px;
              background:{'#fee2e2' if p.get('recommendation')=='critical' else '#fef3c7' if p.get('recommendation')=='warning' else '#d1fae5'};
              color:{'#dc2626' if p.get('recommendation')=='critical' else '#d97706' if p.get('recommendation')=='warning' else '#059669'}">
              {p.get('recommendation','info')}
            </span>
          </td>
        </tr>
    """ for p in recent])

    html = f"""
    <div style="font-family:Inter,sans-serif;max-width:650px;margin:auto;background:#f8fafc;border-radius:12px;overflow:hidden">

      <!-- Header -->
      <div style="background:linear-gradient(135deg,#1e40af,#7c3aed);padding:32px;text-align:center">
        <h1 style="color:#fff;margin:0;font-size:22px">📊 Network Intelligence Report</h1>
        <p style="color:#c7d2fe;margin:8px 0 0">WiFi Optimizer NOC — {datetime.now().strftime('%Y-%m-%d %H:%M')}</p>
      </div>

      <div style="padding:24px;background:#fff">
        <p style="color:#64748b">Hi <b>{username}</b>, here is your latest network analysis report.</p>

        <!-- Network Data -->
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:8px">📡 Real Network Scan Results</h3>
        <div style="display:grid;grid-template-columns:1fr 1fr 1fr;gap:12px;margin-bottom:24px">
          <div style="background:#eff6ff;border-radius:8px;padding:16px;text-align:center">
            <div style="font-size:22px;font-weight:700;color:#1d4ed8">{dl:.1f}</div>
            <div style="font-size:12px;color:#64748b">Download Mbps</div>
          </div>
          <div style="background:#f0fdf4;border-radius:8px;padding:16px;text-align:center">
            <div style="font-size:22px;font-weight:700;color:#15803d">{ul:.1f}</div>
            <div style="font-size:12px;color:#64748b">Upload Mbps</div>
          </div>
          <div style="background:#faf5ff;border-radius:8px;padding:16px;text-align:center">
            <div style="font-size:22px;font-weight:700;color:#7c3aed">{dev}</div>
            <div style="font-size:12px;color:#64748b">Devices</div>
          </div>
        </div>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:24px">
          <div style="background:#fff7ed;border-radius:8px;padding:16px;text-align:center">
            <div style="font-size:20px;font-weight:700;color:#c2410c">{rssi} dBm</div>
            <div style="font-size:12px;color:#64748b">Signal ({rssi_label})</div>
          </div>
          <div style="background:#f0f9ff;border-radius:8px;padding:16px;text-align:center">
            <div style="font-size:16px;font-weight:700;color:#0369a1">{wifi}</div>
            <div style="font-size:12px;color:#64748b">Network Name</div>
          </div>
        </div>

        <!-- AI Models -->
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:8px">🤖 AI Model Comparison</h3>
        <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
          <thead>
            <tr style="background:#f1f5f9">
              <th style="padding:10px;text-align:left;color:#475569;font-size:13px">Model</th>
              <th style="padding:10px;text-align:center;color:#475569;font-size:13px">MAE</th>
              <th style="padding:10px;text-align:center;color:#475569;font-size:13px">RMSE</th>
              <th style="padding:10px;text-align:center;color:#475569;font-size:13px">R²</th>
            </tr>
          </thead>
          <tbody>{models_rows}</tbody>
        </table>

        <!-- Best Model -->
        <div style="background:#eff6ff;border:1px solid #bfdbfe;border-radius:8px;padding:16px;margin-bottom:24px">
          <p style="margin:0;color:#1e40af;font-size:14px">
            <b>🏆 Best Model:</b> {best.get('model_name','--')} |
            <b>MAE:</b> {best.get('mae',0):.4f} |
            <b>R²:</b> {best.get('r2_score',0):.4f}
          </p>
        </div>

        <!-- Recent Predictions -->
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:8px">📈 Recent AI Predictions</h3>
        <table style="width:100%;border-collapse:collapse;margin-bottom:24px">
          <thead>
            <tr style="background:#f1f5f9">
              <th style="padding:8px;text-align:left;color:#475569;font-size:12px">Time</th>
              <th style="padding:8px;text-align:center;color:#475569;font-size:12px">Current</th>
              <th style="padding:8px;text-align:center;color:#475569;font-size:12px">Predicted</th>
              <th style="padding:8px;text-align:center;color:#475569;font-size:12px">Status</th>
            </tr>
          </thead>
          <tbody>{pred_rows}</tbody>
        </table>

        <!-- Footer -->
        <div style="background:#f1f5f9;border-radius:8px;padding:16px;text-align:center">
          <p style="margin:0;color:#94a3b8;font-size:12px">
            Generated by WiFi Optimizer NOC System<br>
            {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
          </p>
        </div>
      </div>
    </div>
    """
    return _send(to_email, f"📊 Network Report — {datetime.now().strftime('%Y-%m-%d %H:%M')}", html)


def send_scan_report(to_email: str, username: str, user_id: int,
                     network_data: dict, devices: list, network_info: dict):
    """
    يرسل تقرير scan تلقائي بعد كل عملية مسح للشبكة.
    يحتوي على:
    - بيانات الشبكة الحقيقية (سرعة، إشارة، أجهزة)
    - قائمة الأجهزة المكتشفة (IP, MAC, Vendor, Type, Role)
    - نوع الشبكة (Home / Hotspot / Enterprise)
    - تحذيرات إذا وجدت
    """
    dl       = network_data.get("download_mbps", 0) or 0
    ul       = network_data.get("upload_mbps", 0) or 0
    dev_count= network_data.get("connected_devices", 0) or len(devices)
    rssi     = network_data.get("rssi", -99) or -99
    wifi     = network_data.get("wifi_name", "Unknown")
    net_type = network_info.get("network_type", "unknown").upper()
    ssid     = network_info.get("ssid", wifi) or wifi
    hidden   = network_info.get("is_hidden_ssid", False)
    warnings = network_info.get("warnings", [])
    scan_m   = network_info.get("scan_method", "full")
    user_code= f"USR-{str(user_id).zfill(3)}"

    rssi_color = "#15803d" if rssi >= -50 else "#d97706" if rssi >= -70 else "#dc2626"
    rssi_label = "Excellent" if rssi >= -50 else "Good" if rssi >= -60 else "Fair" if rssi >= -70 else "Weak"

    net_type_colors = {
        "HOME":       ("#d1fae5", "#065f46", "🏠"),
        "HOTSPOT":    ("#dbeafe", "#1e40af", "📱"),
        "ENTERPRISE": ("#fef3c7", "#92400e", "🏢"),
        "BLOCKED":    ("#fee2e2", "#991b1b", "🔒"),
    }
    nt_bg, nt_color, nt_icon = net_type_colors.get(net_type, ("#f1f5f9", "#475569", "📡"))

    # ── جدول الأجهزة ──────────────────────────────────────────
    device_rows = ""
    for i, d in enumerate(devices[:20], 1):  # أقصى 20 جهاز في الإيميل
        role_color = "#1d4ed8" if "Router" in str(d.get("role","")) else \
                     "#7c3aed" if "This device" in str(d.get("role","")) else "#374151"
        conf = d.get("confidence", "low")
        conf_color = "#15803d" if conf == "high" else "#d97706" if conf == "medium" else "#94a3b8"
        rand_badge = '<span style="background:#fef3c7;color:#d97706;padding:1px 5px;border-radius:3px;font-size:10px">🔀 Private</span>' \
                     if d.get("is_randomized") else ""
        device_rows += f"""
        <tr style="border-bottom:1px solid #f1f5f9;{'background:#f8fafc' if i%2==0 else ''}">
          <td style="padding:8px 6px;font-size:12px;color:#94a3b8;text-align:center">{i}</td>
          <td style="padding:8px 6px;font-family:monospace;font-size:12px;color:#1d4ed8;font-weight:600">{d.get('ip','--')}</td>
          <td style="padding:8px 6px;font-family:monospace;font-size:11px;color:#64748b">{d.get('mac','--')} {rand_badge}</td>
          <td style="padding:8px 6px;font-size:12px;color:#374151">{d.get('vendor','Unknown')}</td>
          <td style="padding:8px 6px;font-size:12px">{d.get('type','--')}</td>
          <td style="padding:8px 6px;font-size:12px;color:{role_color};font-weight:600">{d.get('role','--') or '--'}</td>
          <td style="padding:8px 6px;font-size:11px;color:{conf_color};text-align:center">{conf}</td>
        </tr>"""

    if not device_rows:
        device_rows = '<tr><td colspan="7" style="padding:16px;text-align:center;color:#94a3b8">No devices detected</td></tr>'

    # ── تحذيرات ───────────────────────────────────────────────
    warnings_html = ""
    if warnings:
        warnings_html = "".join([
            f'<div style="background:#fef3c7;border-left:3px solid #f59e0b;padding:8px 12px;margin:4px 0;border-radius:0 6px 6px 0;font-size:13px;color:#92400e">{w}</div>'
            for w in warnings
        ])
        warnings_html = f'<h3 style="color:#92400e;margin-top:20px">⚠️ Network Warnings</h3>{warnings_html}'

    html = f"""
    <div style="font-family:Inter,sans-serif;max-width:700px;margin:auto;background:#f8fafc;border-radius:12px;overflow:hidden">

      <!-- Header -->
      <div style="background:linear-gradient(135deg,#0f172a,#1e40af);padding:28px;text-align:center">
        <h1 style="color:#fff;margin:0;font-size:20px">🛜 WiFi Optimizer NOC</h1>
        <p style="color:#93c5fd;margin:6px 0 0;font-size:13px">Network Scan Report — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
      </div>

      <div style="padding:24px;background:#fff">

        <!-- User Info -->
        <div style="background:#f1f5f9;border-radius:8px;padding:12px 16px;margin-bottom:20px;display:flex;justify-content:space-between">
          <span style="color:#475569;font-size:13px">👤 <b>{username}</b> &nbsp;|&nbsp; 🪪 <b>{user_code}</b></span>
          <span style="color:#94a3b8;font-size:12px">{datetime.now().strftime('%A, %d %B %Y')}</span>
        </div>

        <!-- Network Type Badge -->
        <div style="background:{nt_bg};border-radius:8px;padding:12px 16px;margin-bottom:20px;text-align:center">
          <span style="color:{nt_color};font-size:15px;font-weight:700">{nt_icon} Network Type: {net_type}</span>
          <span style="color:{nt_color};font-size:12px;margin-left:12px">SSID: <b>{ssid}</b>
          {'&nbsp;🔒 Hidden' if hidden else ''}</span>
          <span style="color:{nt_color};font-size:12px;margin-left:12px">Scan: <b>{scan_m}</b></span>
        </div>

        <!-- Speed + Signal KPIs -->
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:8px;margin-bottom:16px">
          📡 Live Network Measurements
        </h3>
        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-bottom:24px">
          <div style="background:#eff6ff;border-radius:8px;padding:14px;text-align:center">
            <div style="font-size:20px;font-weight:700;color:#1d4ed8">{dl:.1f}</div>
            <div style="font-size:11px;color:#64748b;margin-top:2px">⬇️ Download Mbps</div>
          </div>
          <div style="background:#f0fdf4;border-radius:8px;padding:14px;text-align:center">
            <div style="font-size:20px;font-weight:700;color:#15803d">{ul:.1f}</div>
            <div style="font-size:11px;color:#64748b;margin-top:2px">⬆️ Upload Mbps</div>
          </div>
          <div style="background:#faf5ff;border-radius:8px;padding:14px;text-align:center">
            <div style="font-size:20px;font-weight:700;color:#7c3aed">{dev_count}</div>
            <div style="font-size:11px;color:#64748b;margin-top:2px">📱 Devices</div>
          </div>
          <div style="background:#fff7ed;border-radius:8px;padding:14px;text-align:center">
            <div style="font-size:20px;font-weight:700;color:{rssi_color}">{rssi}</div>
            <div style="font-size:11px;color:#64748b;margin-top:2px">📶 RSSI ({rssi_label})</div>
          </div>
        </div>

        {warnings_html}

        <!-- Devices Table -->
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:8px;margin-bottom:12px">
          🔍 Detected Devices ({len(devices)})
        </h3>
        <div style="overflow-x:auto">
        <table style="width:100%;border-collapse:collapse;font-size:12px">
          <thead>
            <tr style="background:#f1f5f9">
              <th style="padding:8px 6px;text-align:center;color:#475569">#</th>
              <th style="padding:8px 6px;text-align:left;color:#475569">IP Address</th>
              <th style="padding:8px 6px;text-align:left;color:#475569">MAC Address</th>
              <th style="padding:8px 6px;text-align:left;color:#475569">Vendor</th>
              <th style="padding:8px 6px;text-align:left;color:#475569">Type</th>
              <th style="padding:8px 6px;text-align:left;color:#475569">Role</th>
              <th style="padding:8px 6px;text-align:center;color:#475569">Confidence</th>
            </tr>
          </thead>
          <tbody>{device_rows}</tbody>
        </table>
        </div>

        <!-- Footer -->
        <div style="background:#f1f5f9;border-radius:8px;padding:14px;text-align:center;margin-top:24px">
          <p style="margin:0;color:#94a3b8;font-size:11px">
            Auto-generated by WiFi Optimizer NOC &nbsp;|&nbsp;
            User ID: {user_code} &nbsp;|&nbsp;
            {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
          </p>
        </div>
      </div>
    </div>
    """
    subject = f"🛜 Network Scan Report — {ssid} — {datetime.now().strftime('%H:%M')}"
    return _send(to_email, subject, html)


if __name__ == "__main__":
    # اختبار سريع
    print("Testing email service...")
    send_welcome_email("test@gmail.com", "TestUser")

def send_device_report(to_email: str, username: str, user_id: int,
                       devices: list, network_info: dict, network_data: dict = None):
    """يرسل تقرير الأجهزة فقط."""
    user_code = f"USR-{str(user_id).zfill(3)}"
    net_type  = network_info.get("network_type", "unknown").upper()
    ssid      = network_info.get("ssid", network_info.get("wifi_name", "Unknown"))
    warnings  = network_info.get("warnings", [])
    scan_m    = network_info.get("scan_method", "full")
    net_type_colors = {
        "HOME": ("#d1fae5","#065f46","🏠"), "HOTSPOT": ("#dbeafe","#1e40af","📱"),
        "ENTERPRISE": ("#fef3c7","#92400e","🏢"), "BLOCKED": ("#fee2e2","#991b1b","🔒"),
    }
    nt_bg, nt_color, nt_icon = net_type_colors.get(net_type, ("#f1f5f9","#475569","📡"))
    device_rows = ""
    for i, d in enumerate(devices[:20], 1):
        role_color = "#1d4ed8" if "Router" in str(d.get("role","")) else \
                     "#7c3aed" if "This device" in str(d.get("role","")) else "#374151"
        conf = d.get("confidence","low")
        conf_color = "#15803d" if conf=="high" else "#d97706" if conf=="medium" else "#94a3b8"
        rand_badge = "🔀" if d.get("is_randomized") else ""
        device_rows += f'<tr style="border-bottom:1px solid #f1f5f9"><td style="padding:7px 5px;font-size:11px;color:#94a3b8;text-align:center">{i}</td><td style="padding:7px 5px;font-family:monospace;font-size:11px;color:#1d4ed8;font-weight:600">{d.get("ip","--")}</td><td style="padding:7px 5px;font-family:monospace;font-size:10px">{d.get("mac","--")} {rand_badge}</td><td style="padding:7px 5px;font-size:11px">{d.get("vendor","--")}</td><td style="padding:7px 5px;font-size:11px">{d.get("type","--")}</td><td style="padding:7px 5px;font-size:11px;color:{role_color};font-weight:600">{d.get("role","--") or "--"}</td><td style="padding:7px 5px;font-size:10px;color:{conf_color};text-align:center">{conf}</td></tr>'
    if not device_rows:
        device_rows = '<tr><td colspan="7" style="padding:12px;text-align:center;color:#94a3b8">No devices detected</td></tr>'
    warnings_html = "".join([f'<div style="background:#fef3c7;border-left:3px solid #f59e0b;padding:8px 12px;margin:4px 0;font-size:13px;color:#92400e">{w}</div>' for w in warnings])
    if warnings_html: warnings_html = f'<h3 style="color:#92400e;margin-top:16px">⚠️ Warnings</h3>{warnings_html}'
    html = f"""
    <div style="font-family:Inter,sans-serif;max-width:700px;margin:auto;background:#f8fafc;border-radius:12px;overflow:hidden">
      <div style="background:linear-gradient(135deg,#0f172a,#10b981);padding:28px;text-align:center">
        <h1 style="color:#fff;margin:0;font-size:20px">📡 Device Scan Report</h1>
        <p style="color:#a7f3d0;margin:6px 0 0;font-size:13px">{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} — {user_code}</p>
      </div>
      <div style="padding:24px;background:#fff">
        <div style="background:#f1f5f9;border-radius:8px;padding:12px 16px;margin-bottom:16px">
          <span style="color:#475569;font-size:13px">👤 <b>{username}</b> &nbsp;|&nbsp; 🪪 <b>{user_code}</b></span>
        </div>
        <div style="background:{nt_bg};border-radius:8px;padding:10px 16px;margin-bottom:16px;text-align:center">
          <span style="color:{nt_color};font-size:14px;font-weight:700">{nt_icon} {net_type} — SSID: {ssid} — Method: {scan_m}</span>
        </div>
        {warnings_html}
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:8px;margin-bottom:12px">🔍 Detected Devices ({len(devices)})</h3>
        <div style="overflow-x:auto">
        <table style="width:100%;border-collapse:collapse;font-size:11px">
          <thead><tr style="background:#f1f5f9">
            <th style="padding:7px 5px;color:#475569">#</th><th style="padding:7px 5px;text-align:left;color:#475569">IP</th>
            <th style="padding:7px 5px;text-align:left;color:#475569">MAC</th><th style="padding:7px 5px;text-align:left;color:#475569">Vendor</th>
            <th style="padding:7px 5px;text-align:left;color:#475569">Type</th><th style="padding:7px 5px;text-align:left;color:#475569">Role</th>
            <th style="padding:7px 5px;text-align:center;color:#475569">Conf.</th>
          </tr></thead>
          <tbody>{device_rows}</tbody>
        </table></div>
        <div style="background:#f1f5f9;border-radius:8px;padding:12px;text-align:center;margin-top:20px">
          <p style="margin:0;color:#94a3b8;font-size:11px">WiFi Optimizer NOC — {user_code} — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
        </div>
      </div>
    </div>"""
    return _send(to_email, f"📡 Device Report — {ssid} — {len(devices)} devices", html)


def send_full_report(to_email: str, username: str, user_id: int,
                     network_data: dict, model_metrics: list,
                     predictions: list, devices: list, network_info: dict):
    """يرسل تقرير شامل — الشبكة + الأجهزة معاً."""
    user_code = f"USR-{str(user_id).zfill(3)}"
    dl   = network_data.get("download_mbps", 0) or 0
    ul   = network_data.get("upload_mbps", 0) or 0
    dev  = network_data.get("connected_devices", len(devices))
    rssi = network_data.get("rssi", -99) or -99
    wifi = network_data.get("wifi_name", network_info.get("ssid", "Unknown"))
    rssi_color = "#15803d" if rssi >= -50 else "#d97706" if rssi >= -70 else "#dc2626"
    rssi_label = "Excellent" if rssi >= -50 else "Good" if rssi >= -60 else "Fair" if rssi >= -70 else "Weak"
    net_type = network_info.get("network_type", "unknown").upper()
    net_type_colors = {"HOME": ("#d1fae5","#065f46","🏠"), "HOTSPOT": ("#dbeafe","#1e40af","📱"), "ENTERPRISE": ("#fef3c7","#92400e","🏢"), "BLOCKED": ("#fee2e2","#991b1b","🔒")}
    nt_bg, nt_color, nt_icon = net_type_colors.get(net_type, ("#f1f5f9","#475569","📡"))
    best = next((m for m in model_metrics if m.get("is_best")), model_metrics[0] if model_metrics else {})
    models_rows = "".join([f'<tr style="border-bottom:1px solid #e2e8f0"><td style="padding:8px;font-weight:{"700" if m.get("is_best") else "400"};color:{"#3b82f6" if m.get("is_best") else "#374151"}">{"★ " if m.get("is_best") else ""}{m.get("model_name","--")}</td><td style="padding:8px;text-align:center">{m.get("mae",0):.4f}</td><td style="padding:8px;text-align:center">{m.get("rmse",0):.4f}</td><td style="padding:8px;text-align:center">{m.get("r2_score",0):.4f}</td></tr>' for m in model_metrics])
    recent = predictions[:5] if predictions else []
    pred_rows = "".join([f'<tr style="border-bottom:1px solid #e2e8f0"><td style="padding:8px;font-size:12px;color:#64748b">{str(p.get("timestamp",""))[:16]}</td><td style="padding:8px;text-align:center">{p.get("current_mbps",0):.1f}</td><td style="padding:8px;text-align:center;color:#3b82f6">{p.get("predicted_mbps",0):.1f}</td><td style="padding:8px;text-align:center"><span style="padding:2px 8px;border-radius:4px;font-size:11px;background:{"#fee2e2" if p.get("recommendation")=="critical" else "#fef3c7" if p.get("recommendation")=="warning" else "#d1fae5"};color:{"#dc2626" if p.get("recommendation")=="critical" else "#d97706" if p.get("recommendation")=="warning" else "#059669"}">{p.get("recommendation","info")}</span></td></tr>' for p in recent])
    device_rows = ""
    for i, d in enumerate(devices[:20], 1):
        rc = "#1d4ed8" if "Router" in str(d.get("role","")) else "#7c3aed" if "This device" in str(d.get("role","")) else "#374151"
        device_rows += f'<tr style="border-bottom:1px solid #f1f5f9;{"background:#f8fafc" if i%2==0 else ""}"><td style="padding:6px 5px;font-size:11px;color:#94a3b8;text-align:center">{i}</td><td style="padding:6px 5px;font-family:monospace;font-size:11px;color:#1d4ed8;font-weight:600">{d.get("ip","--")}</td><td style="padding:6px 5px;font-family:monospace;font-size:10px;color:#64748b">{d.get("mac","--")}{"🔀" if d.get("is_randomized") else ""}</td><td style="padding:6px 5px;font-size:11px">{d.get("vendor","--")}</td><td style="padding:6px 5px;font-size:11px">{d.get("type","--")}</td><td style="padding:6px 5px;font-size:11px;color:{rc};font-weight:600">{d.get("role","--") or "--"}</td></tr>'
    if not device_rows: device_rows = '<tr><td colspan="6" style="padding:12px;text-align:center;color:#94a3b8">No devices</td></tr>'
    html = f"""
    <div style="font-family:Inter,sans-serif;max-width:700px;margin:auto;background:#f8fafc;border-radius:12px;overflow:hidden">
      <div style="background:linear-gradient(135deg,#0f172a,#1e40af,#7c3aed);padding:28px;text-align:center">
        <h1 style="color:#fff;margin:0;font-size:20px">📊 Full Network Intelligence Report</h1>
        <p style="color:#c7d2fe;margin:6px 0 0;font-size:13px">WiFi Optimizer NOC — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p>
      </div>
      <div style="padding:24px;background:#fff">
        <div style="background:#f1f5f9;border-radius:8px;padding:12px 16px;margin-bottom:16px">
          <span style="color:#475569;font-size:13px">👤 <b>{username}</b> &nbsp;|&nbsp; 🪪 <b>{user_code}</b> &nbsp;|&nbsp; 📶 {wifi}</span>
        </div>
        <div style="background:{nt_bg};border-radius:8px;padding:10px;margin-bottom:16px;text-align:center">
          <span style="color:{nt_color};font-size:14px;font-weight:700">{nt_icon} {net_type}</span>
        </div>
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:6px;margin-bottom:12px">📡 Network Measurements</h3>
        <div style="display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin-bottom:20px">
          <div style="background:#eff6ff;border-radius:8px;padding:12px;text-align:center"><div style="font-size:18px;font-weight:700;color:#1d4ed8">{dl:.1f}</div><div style="font-size:11px;color:#64748b">⬇️ Download</div></div>
          <div style="background:#f0fdf4;border-radius:8px;padding:12px;text-align:center"><div style="font-size:18px;font-weight:700;color:#15803d">{ul:.1f}</div><div style="font-size:11px;color:#64748b">⬆️ Upload</div></div>
          <div style="background:#faf5ff;border-radius:8px;padding:12px;text-align:center"><div style="font-size:18px;font-weight:700;color:#7c3aed">{dev}</div><div style="font-size:11px;color:#64748b">📱 Devices</div></div>
          <div style="background:#fff7ed;border-radius:8px;padding:12px;text-align:center"><div style="font-size:18px;font-weight:700;color:{rssi_color}">{rssi}</div><div style="font-size:11px;color:#64748b">📶 {rssi_label}</div></div>
        </div>
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:6px;margin-bottom:10px">🤖 AI Models</h3>
        <table style="width:100%;border-collapse:collapse;font-size:12px;margin-bottom:10px"><thead><tr style="background:#f1f5f9"><th style="padding:8px;text-align:left;color:#475569">Model</th><th style="padding:8px;text-align:center;color:#475569">MAE</th><th style="padding:8px;text-align:center;color:#475569">RMSE</th><th style="padding:8px;text-align:center;color:#475569">R²</th></tr></thead><tbody>{models_rows}</tbody></table>
        <div style="background:#eff6ff;border-radius:6px;padding:10px;margin-bottom:16px"><p style="margin:0;color:#1e40af;font-size:13px">🏆 Best: {best.get("model_name","--")} | MAE: {best.get("mae",0):.4f} | R²: {best.get("r2_score",0):.4f}</p></div>
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:6px;margin-bottom:10px">📈 Recent Predictions</h3>
        <table style="width:100%;border-collapse:collapse;font-size:12px;margin-bottom:20px"><thead><tr style="background:#f1f5f9"><th style="padding:7px;text-align:left;color:#475569">Time</th><th style="padding:7px;text-align:center;color:#475569">Current</th><th style="padding:7px;text-align:center;color:#475569">Predicted</th><th style="padding:7px;text-align:center;color:#475569">Status</th></tr></thead><tbody>{pred_rows}</tbody></table>
        <h3 style="color:#1e293b;border-bottom:2px solid #e2e8f0;padding-bottom:6px;margin-bottom:10px">🔍 Connected Devices ({len(devices)})</h3>
        <div style="overflow-x:auto;margin-bottom:20px"><table style="width:100%;border-collapse:collapse;font-size:11px"><thead><tr style="background:#f1f5f9"><th style="padding:6px 5px;color:#475569">#</th><th style="padding:6px 5px;text-align:left;color:#475569">IP</th><th style="padding:6px 5px;text-align:left;color:#475569">MAC</th><th style="padding:6px 5px;text-align:left;color:#475569">Vendor</th><th style="padding:6px 5px;text-align:left;color:#475569">Type</th><th style="padding:6px 5px;text-align:left;color:#475569">Role</th></tr></thead><tbody>{device_rows}</tbody></table></div>
        <div style="background:#f1f5f9;border-radius:8px;padding:12px;text-align:center"><p style="margin:0;color:#94a3b8;font-size:11px">WiFi Optimizer NOC — {user_code} — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</p></div>
      </div>
    </div>"""
    return _send(to_email, f"📊 Full Report — {wifi} — {datetime.now().strftime('%H:%M')}", html)

def send_intruder_alert(to_email: str, username: str, device: dict, reason: str):
    """يرسل alert فوري لجهاز جديد أو مشبوه."""
    ip  = device.get("ip", "--")
    mac = device.get("mac", "--")
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    color  = "#dc2626" if "Intruder" in reason else "#d97706"
    icon   = "🚨" if "Intruder" in reason else "🆕"
    html = f"""
    <div style="font-family:Inter,sans-serif;max-width:600px;margin:auto;background:#f8fafc;border-radius:12px;overflow:hidden">
      <div style="background:linear-gradient(135deg,#7f1d1d,#dc2626);padding:28px;text-align:center">
        <h1 style="color:#fff;margin:0;font-size:22px">{icon} Security Alert</h1>
        <p style="color:#fecaca;margin:8px 0 0">WiFi Optimizer NOC — {now}</p>
      </div>
      <div style="padding:28px;background:#fff">
        <h2 style="color:#1e293b">Hi {username},</h2>
        <div style="background:#fef2f2;border:2px solid #fca5a5;border-radius:10px;padding:16px;margin:16px 0">
          <p style="margin:0;color:{color};font-size:15px;font-weight:700">{icon} {reason}</p>
        </div>
        <div style="background:#f1f5f9;border-radius:8px;padding:16px;margin-top:12px">
          <p style="margin:0;color:#475569;font-size:14px;line-height:2">
            <b>📍 IP Address:</b> {ip}<br>
            <b>🔑 MAC Address:</b> {mac}<br>
            <b>🕐 Time:</b> {now}
          </p>
        </div>
        <p style="color:#64748b;font-size:13px;margin-top:16px">
          Check your dashboard → Security section for details and to manage your whitelist.
        </p>
        <div style="background:#f1f5f9;border-radius:8px;padding:12px;text-align:center;margin-top:20px">
          <p style="margin:0;color:#94a3b8;font-size:11px">WiFi Optimizer NOC Security Monitor — {now}</p>
        </div>
      </div>
    </div>"""
    return _send(to_email, f"{icon} Security Alert — {reason} — {ip}", html)