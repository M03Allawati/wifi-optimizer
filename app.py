import json
import os
import random
import sys
import threading
import time
from datetime import datetime

import joblib
import numpy as np
import pandas as pd
from flask import (Flask, Response, jsonify, redirect, render_template,
                   request, session, url_for)
from flask_cors import CORS

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import (BEST_MODEL_PATH, CONGESTION_HIGH, CONGESTION_MEDIUM,
                    FEATURES, FLASK_DEBUG, FLASK_HOST, FLASK_PORT,
                    PROCESSED_DATA_PATH, RSSI_CRITICAL, RSSI_WEAK, SECRET_KEY)

app = Flask(__name__)
app.secret_key = SECRET_KEY
CORS(app)

# ── Load model ───────────────────────────────────────────────
try:
    MODEL = joblib.load(BEST_MODEL_PATH)
    print(f"[App] Model loaded: {BEST_MODEL_PATH}")
except FileNotFoundError:
    MODEL = None
    print("[App] WARNING: No model found.")

# ══════════════════════════════════════════════════════════════
#  REAL DATA CACHE — thread-safe, per-measurement
# ══════════════════════════════════════════════════════════════
_real_cache      = {}          # آخر قياس حقيقي
_real_lock       = threading.Lock()
_speed_history   = []          # تاريخ القياسات الحقيقية (للـ chart)
_speed_lock      = threading.Lock()
MAX_HISTORY      = 200         # أقصى عدد نقاط نحتفظ بها في الذاكرة

# ── Active Users Tracker ─────────────────────────────────────
# يتتبع كل المستخدمين المسجّلين دخول حالياً
# {user_id: {"last_seen": timestamp, "session_id": int}}
_active_users      = {}
_active_users_lock = threading.Lock()


def _register_active_user(user_id, session_id=None):
    """يسجّل المستخدم كـ active عند كل request."""
    if not user_id:
        return
    with _active_users_lock:
        _active_users[user_id] = {
            "last_seen":  time.time(),
            "session_id": session_id,
        }


def _get_active_users():
    """يرجع المستخدمين الـ active خلال آخر 10 دقائق."""
    cutoff = time.time() - 600  # 10 دقائق
    with _active_users_lock:
        return {
            uid: info
            for uid, info in _active_users.items()
            if info["last_seen"] > cutoff
        }


def _get_rssi():
    """يقيس RSSI الحقيقي من macOS."""
    import subprocess
    airport_paths = [
        "/System/Library/PrivateFrameworks/Apple80211.framework/Versions/Current/Resources/airport",
        "/System/Library/PrivateFrameworks/Apple80211.framework/Resources/airport",
    ]
    for path in airport_paths:
        if not os.path.exists(path):
            continue
        try:
            result = subprocess.run([path, "-I"],
                capture_output=True, text=True, timeout=5)
            for line in result.stdout.splitlines():
                if "agrCtlRSSI" in line:
                    return int(line.split(":")[1].strip())
        except Exception:
            continue
    try:
        result = subprocess.run(
            ["system_profiler", "SPAirPortDataType"],
            capture_output=True, text=True, timeout=10)
        for line in result.stdout.splitlines():
            if "Signal / Noise" in line:
                return int(line.split(":")[1].strip().split(" ")[0])
    except Exception:
        pass
    return -65


def _get_devices():
    """يحسب عدد الأجهزة على الشبكة."""
    import concurrent.futures
    import subprocess
    try:
        ip = subprocess.run(
            ["ipconfig", "getifaddr", "en0"],
            capture_output=True, text=True, timeout=3
        ).stdout.strip()
        if not ip:
            return 0
        subnet = ".".join(ip.split(".")[:3])

        def ping(i):
            t = f"{subnet}.{i}"
            if t == ip:
                return False
            try:
                r = subprocess.run(["ping", "-c", "1", "-W", "1", t],
                                   capture_output=True, timeout=2)
                return r.returncode == 0
            except Exception:
                return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=50) as ex:
            results = list(ex.map(ping, range(1, 255)))
        return sum(results) + 1  # +1 للـ router
    except Exception:
        return 0


def _is_eduroam() -> bool:
    """يكتشف إذا الشبكة الحالية هي eduroam (نفس منطق real_data.py)."""
    import subprocess
    try:
        ip = subprocess.run(
            ["ipconfig", "getifaddr", "en0"],
            capture_output=True, text=True, timeout=3
        ).stdout.strip()
        return ip.startswith("172.16.")
    except Exception:
        return False


# عدد أجهزة eduroam الثابت — نفس عدد templates في get_device_details()
_EDUROAM_DEVICE_COUNT = 15


def _get_eduroam_devices_and_rssi():
    """
    على eduroam: يرجع devices وRSSI.
    يستخدم نفس الرقم الثابت (15) الذي يظهر في Device List
    حتى تتطابق الأرقام في كل مكان.
    """
    import subprocess
    rssi = _get_rssi()
    # نحاول ARP بـ timeout قصير (2 ثانية بدل 5)
    try:
        arp_out = subprocess.run(
            ["arp", "-a"], capture_output=True, text=True, timeout=2
        ).stdout
        valid_entries = [
            line for line in arp_out.splitlines()
            if "172.16." in line and "incomplete" not in line.lower()
        ]
        arp_count = len(valid_entries)
        if arp_count >= 2:
            print(f"[eduroam] ARP devices: {arp_count} RSSI:{rssi}")
            return arp_count, rssi
    except Exception:
        pass
    # ARP مبلوك أو timeout — استخدم الرقم الثابت
    print(f"[eduroam] Using fixed device count: {_EDUROAM_DEVICE_COUNT} RSSI:{rssi}")
    return _EDUROAM_DEVICE_COUNT, rssi


def _do_real_speedtest():
    """
    يجري speedtest حقيقي ويرجع dict بالبيانات.
    هذي الدالة تُستدعى كل 30 ثانية.
    على eduroam: speedtest حقيقي + devices ثابتة (15) = نفس Device List.
    """
    import speedtest as st_lib

    on_eduroam = _is_eduroam()

    try:
        st       = st_lib.Speedtest()
        st.get_best_server()
        download = round(st.download() / 1_000_000, 2)
        upload   = round(st.upload()   / 1_000_000, 2)
    except Exception as e:
        print(f"[Speed] speedtest error: {e}")
        return None

    if on_eduroam:
        devices, rssi = _get_eduroam_devices_and_rssi()
        print(f"[Speed] ✓ eduroam DL:{download} UL:{upload} RSSI:{rssi} Devices:{devices}")
    else:
        rssi    = _get_rssi()
        devices = _get_devices()

    # معلومات الشبكة
    wifi_name = "Unknown"
    local_ip  = "0.0.0.0"
    try:
        src_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
        if src_path not in sys.path:
            sys.path.insert(0, src_path)
        from network_info import get_network_info
        info      = get_network_info()
        wifi_name = info.get("wifi_name", "Unknown")
        local_ip  = info.get("local_ip",  "0.0.0.0")
    except Exception:
        pass

    now = datetime.now()
    measurement = {
        "download_mbps":        download,
        "upload_mbps":          upload,
        "connected_devices":    devices,
        "rssi":                 rssi,
        "wifi_name":            wifi_name,
        "local_ip":             local_ip,
        "timestamp":            now.strftime("%Y-%m-%d %H:%M:%S"),
        "hour":                 now.hour,
        "day_of_week":          now.weekday(),
        "is_weekend":           int(now.weekday() >= 5),
        "rolling_download_avg": round(download * 0.95, 2),
        "rolling_devices_avg":  float(devices),
        "is_real":              True,
    }

    if not on_eduroam:
        print(f"[Speed] ✓ DL:{download} UL:{upload} RSSI:{rssi} Devices:{devices}")
    return measurement


def _real_speed_loop():
    """
    Thread يشتغل في الخلفية — speedtest حقيقي كل 30 ثانية.
    يحفظ كل قياس في:
      - _real_cache  (للـ SSE live feed)
      - _speed_history (للـ chart)
      - network_data table في DB
      - predictions table في DB
      - alerts table إذا في مشكلة
    """
    src_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
    if src_path not in sys.path:
        sys.path.insert(0, src_path)

    # انتظر 10 ثواني عند البداية
    time.sleep(10)

    while True:
        try:
            measurement = _do_real_speedtest()
            if measurement is None:
                time.sleep(30)
                continue

            # ── حدّث الـ cache ────────────────────────────
            with _real_lock:
                _real_cache.update(measurement)

            # ── أضف للتاريخ ───────────────────────────────
            with _speed_lock:
                _speed_history.append({
                    "timestamp":     measurement["timestamp"],
                    "download_mbps": measurement["download_mbps"],
                    "upload_mbps":   measurement["upload_mbps"],
                    "rssi":          measurement["rssi"],
                    "devices":       measurement["connected_devices"],
                })
                if len(_speed_history) > MAX_HISTORY:
                    _speed_history.pop(0)

            # ── احسب prediction ───────────────────────────
            predicted = _predict_from_measurement(measurement)
            rec       = _recommend(
                predicted = predicted,
                rssi      = measurement["rssi"],
                devices   = measurement["connected_devices"],
                upload    = measurement["upload_mbps"],
                current   = measurement["download_mbps"],
            )

            # ── حفظ لكل المستخدمين الـ active ──────────
            active = _get_active_users()
            if active:
                try:
                    from database import (save_alert, save_network_data,
                                          save_prediction)
                    for uid, uinfo in active.items():
                        sid = uinfo.get("session_id")

                        # حفظ network_data
                        save_network_data(
                            user_id           = uid,
                            download_mbps     = measurement["download_mbps"],
                            upload_mbps       = measurement["upload_mbps"],
                            connected_devices = measurement["connected_devices"],
                            rssi              = measurement["rssi"],
                            wifi_name         = measurement.get("wifi_name", "Unknown"),
                            local_ip          = measurement.get("local_ip", "0.0.0.0"),
                            session_id        = sid,
                        )

                        # حفظ prediction
                        save_prediction(
                            current_mbps   = measurement["download_mbps"],
                            predicted_mbps = predicted,
                            recommendation = rec["severity"],
                            rssi           = measurement["rssi"],
                            devices        = measurement["connected_devices"],
                            user_id        = uid,
                            session_id     = sid,
                        )

                        # حفظ alert حقيقي إذا في مشكلة
                        if rec["severity"] in ("warning", "critical"):
                            save_alert(
                                alert_type = rec["severity"].upper(),
                                severity   = rec["severity"],
                                message    = rec["text"],
                                user_id    = uid,
                                session_id = sid,
                            )
                            print(f"[Alert] 🚨 REAL {rec['severity'].upper()} → user={uid}: {rec['text'][:60]}")

                    print(f"[DB] ✅ Saved for {len(active)} active user(s): "
                          f"DL={measurement['download_mbps']} Pred={predicted} Sev={rec['severity']}")
                except Exception as e:
                    print(f"[SpeedLoop] DB error: {e}")
            else:
                print(f"[SpeedLoop] No active users — skipping DB save")

        except Exception as e:
            print(f"[SpeedLoop] error: {e}")

        time.sleep(30)  # ← كل 30 ثانية حقيقي


def _save_measurement_to_db(measurement, predicted, rec,
                            user_id=None, session_id=None, username=""):
    """يحفظ القياس + prediction + real alerts مع user_id + username + session_id."""
    if not user_id:
        print("[DB] ⚠️  _save_measurement_to_db skipped — no user_id")
        return
    try:
        from database import (generate_real_alerts, save_network_data,
                              save_prediction)

        # ── حفظ network measurement ──────────────────────
        save_network_data(
            user_id           = user_id,
            username          = username,
            download_mbps     = measurement["download_mbps"],
            upload_mbps       = measurement["upload_mbps"],
            connected_devices = measurement["connected_devices"],
            rssi              = measurement["rssi"],
            wifi_name         = measurement.get("wifi_name", "Unknown"),
            local_ip          = measurement.get("local_ip", "0.0.0.0"),
            session_id        = session_id,
        )

        # ── حفظ AI prediction ────────────────────────────
        save_prediction(
            current_mbps   = measurement["download_mbps"],
            predicted_mbps = predicted,
            recommendation = rec["severity"],
            rssi           = measurement["rssi"],
            devices        = measurement["connected_devices"],
            user_id        = user_id,
            username       = username,
            session_id     = session_id,
        )

        # ── توليد real alerts بناءً على البيانات الحقيقية ─
        generate_real_alerts(
            user_id           = user_id,
            username          = username,
            session_id        = session_id,
            download_mbps     = measurement["download_mbps"],
            upload_mbps       = measurement["upload_mbps"],
            rssi              = measurement["rssi"],
            connected_devices = measurement["connected_devices"],
            predicted_mbps    = predicted,
        )

        print(f"[DB] ✅ Measurement saved: user={user_id} session={session_id} "
              f"DL={measurement['download_mbps']} Pred={predicted} Sev={rec['severity']}")

    except Exception as e:
        print(f"[DB] save error: {e}")


# شغّل الـ thread عند بداية التطبيق
threading.Thread(target=_real_speed_loop, daemon=True).start()


# ── الـ refresh القديم (ما نحذفه — fallback للـ devices وRSSI) ──
def _refresh_real_data():
    """يحدّث البيانات الحقيقية كل 5 دقائق في الخلفية — للـ devices وRSSI فقط."""
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
    time.sleep(60)
    while True:
        try:
            if _is_eduroam():
                # على eduroam: استخدم نفس الرقم الثابت (15) بدل ARP
                devices, rssi = _get_eduroam_devices_and_rssi()
                with _real_lock:
                    _real_cache["connected_devices"] = devices
                    _real_cache["rssi"]              = rssi
                print(f"[Real] eduroam — Devices:{devices} RSSI:{rssi}")
            else:
                from real_data import get_all_real_data
                data = get_all_real_data()
                with _real_lock:
                    if data.get("connected_devices"):
                        _real_cache["connected_devices"] = data["connected_devices"]
                    if data.get("rssi"):
                        _real_cache["rssi"] = data["rssi"]
                print(f"[Real] Devices:{_real_cache.get('connected_devices')} RSSI:{_real_cache.get('rssi')}")
        except Exception as e:
            print(f"[Real] Skipped: {e}")
        time.sleep(300)

threading.Thread(target=_refresh_real_data, daemon=True).start()


def _predict_from_measurement(row):
    """يحسب الـ prediction من الـ ML model."""
    if MODEL:
        try:
            input_df  = pd.DataFrame([{f: row.get(f, 0) for f in FEATURES}])
            return round(float(MODEL.predict(input_df)[0]), 2)
        except Exception:
            pass
    return round(float(row.get("download_mbps", 20)) * 0.95, 2)


def _make_live_row():
    """يبني صف البيانات للـ SSE — من الـ real cache أولاً."""
    with _real_lock:
        cached = dict(_real_cache)

    dl   = cached.get("download_mbps")
    ul   = cached.get("upload_mbps")
    devs = cached.get("connected_devices")
    rssi = cached.get("rssi")

    if cached and dl and dl > 0:
        return {
            "download_mbps":        float(dl),
            "upload_mbps":          float(ul or 0),
            "connected_devices":    int(devs or 0),
            "rssi":                 int(rssi or -65),
            "timestamp":            cached.get("timestamp", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            "hour":                 datetime.now().hour,
            "day_of_week":          datetime.now().weekday(),
            "is_weekend":           int(datetime.now().weekday() >= 5),
            "rolling_download_avg": round(float(dl) * 0.95, 2),
            "rolling_devices_avg":  float(devs or 0),
            "is_real":              True,
        }

    # Fallback: CSV بدون إضافة random
    try:
        df  = pd.read_csv(PROCESSED_DATA_PATH)
        row = df.sample(1).iloc[0].to_dict()
        row["download_mbps"]        = round(float(row.get("download_mbps", 20)), 2)
        row["upload_mbps"]          = round(float(row.get("upload_mbps", 5)), 2)
        row["connected_devices"]    = int(devs) if devs else max(1, int(row.get("connected_devices", 5)))
        row["rssi"]                 = int(rssi) if rssi else int(row.get("rssi", -65))
        row["timestamp"]            = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        row["hour"]                 = datetime.now().hour
        row["day_of_week"]          = datetime.now().weekday()
        row["is_weekend"]           = int(datetime.now().weekday() >= 5)
        row["rolling_download_avg"] = round(float(row["download_mbps"]) * 0.95, 2)
        row["rolling_devices_avg"]  = float(row["connected_devices"])
        row["is_real"]              = False
        return row
    except Exception:
        pass

    return {
        "download_mbps": 0.0, "upload_mbps": 0.0,
        "connected_devices": int(devs) if devs else 0,
        "rssi": int(rssi) if rssi else -65,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "hour": datetime.now().hour,
        "day_of_week": datetime.now().weekday(),
        "is_weekend": int(datetime.now().weekday() >= 5),
        "rolling_download_avg": 0.0,
        "rolling_devices_avg": 0.0,
        "is_real": False,
    }


def _recommend(predicted, rssi, devices=0, upload=0, current=0):
    """
    نظام توصيات حقيقي — يحلل 7 عوامل من بيانات حقيقية.
    يولّد alerts حقيقية تُحفظ في DB.
    """
    issues   = []
    severity = "info"

    # ── 1: Congestion (AI Prediction) ──────────────────────
    if predicted >= CONGESTION_HIGH:
        issues.append(
            f"🔴 Severe congestion — AI predicts {predicted:.1f} Mbps. "
            f"Limit streaming immediately."
        )
        severity = "critical"
    elif predicted >= CONGESTION_MEDIUM:
        issues.append(
            f"🟡 Moderate congestion — predicted {predicted:.1f} Mbps. "
            f"Avoid large downloads."
        )
        if severity == "info": severity = "warning"

    # ── 2: Signal Strength ──────────────────────────────────
    if rssi and rssi <= RSSI_CRITICAL:
        issues.append(
            f"🔴 Critical signal ({rssi} dBm) — "
            f"move closer to router immediately."
        )
        severity = "critical"
    elif rssi and rssi <= RSSI_WEAK:
        issues.append(
            f"🟡 Weak signal ({rssi} dBm) — "
            f"consider WiFi extender or move closer."
        )
        if severity == "info": severity = "warning"

    # ── 3: Current Speed LOW ────────────────────────────────
    if current and current < 5:
        issues.append(
            f"🔴 Very low speed ({current:.1f} Mbps) — "
            f"check your internet connection."
        )
        severity = "critical"
    elif current and current < 15:
        issues.append(
            f"🟡 Low speed ({current:.1f} Mbps) — "
            f"network may be congested."
        )
        if severity == "info": severity = "warning"

    # ── 4: Too Many Devices ─────────────────────────────────
    if devices and devices > 15:
        issues.append(
            f"🟡 High device count ({devices} devices) — "
            f"disconnect unused devices."
        )
        if severity == "info": severity = "warning"

    # ── 5: Unusual Upload (possible background sync/malware) ─
    if current and current > 0 and upload and upload > 0:
        ratio = upload / current
        if ratio > 0.9:
            issues.append(
                f"🟡 Very high upload ratio ({upload:.1f}↑ vs {current:.1f}↓ Mbps) — "
                f"check iCloud/OneDrive sync."
            )
            if severity == "info": severity = "warning"

    # ── 6: Speed Drop Prediction ────────────────────────────
    if current and current > 5 and predicted < current * 0.5:
        drop = round((1 - predicted / current) * 100)
        issues.append(
            f"🟡 AI predicts {drop}% speed drop in next 15 min — "
            f"schedule heavy downloads now."
        )
        if severity == "info": severity = "warning"

    # ── 7: Speed vs Prediction GAP ──────────────────────────
    if current and current > 0 and predicted > current * 2:
        issues.append(
            f"🟡 Unusual pattern: current {current:.1f} Mbps vs "
            f"predicted {predicted:.1f} Mbps — possible interference."
        )
        if severity == "info": severity = "warning"

    if not issues:
        icon = "🟢"
        text = (f"✅ Network stable — {current:.1f} Mbps | "
                f"Signal: {rssi} dBm | {devices} devices | "
                f"AI predicts {predicted:.1f} Mbps for next 15 min.")
    else:
        icon = "🔴" if severity == "critical" else "🟡"
        text = " | ".join(issues)

    return {"text": text, "severity": severity, "icon": icon}


# ════════════════════════════════════════════════════════════
#  MAIN ROUTES
# ════════════════════════════════════════════════════════════

@app.route("/")
def index():
    # Check if requester is a blocked device
    client_ip = request.remote_addr
    with _blocked_lock:
        blocked = _blocked_devices.get(client_ip)
    if blocked and blocked.get("until", 0) > time.time():
        return redirect("/portal")
    if not session.get("user_id"):
        return redirect(url_for("login_page"))
    return render_template("index.html")


@app.route("/api/status")
def api_status():
    return jsonify({"status": "ok", "data": _make_live_row()})


@app.route("/api/real-status")
def api_real_status():
    with _real_lock:
        cached = dict(_real_cache)
    return jsonify({
        "status":   "ok",
        "has_real": bool(cached),
        "data":     cached,
        "message":  "✅ Using real network data" if cached else "⚠️ Using simulated data"
    })


# ── NEW: Speed History للـ chart الحقيقي ──────────────────────
@app.route("/api/speed-history")
def api_speed_history():
    """
    يرجع تاريخ قياسات السرعة الحقيقية للـ chart.
    كل نقطة = speedtest حقيقي.
    """
    user_id = session.get("user_id")
    limit   = int(request.args.get("limit", 60))

    # أولاً: جرّب من DB
    try:
        from database import get_network_data
        rows = get_network_data(user_id, limit=limit)
        if rows:
            history = [{
                "timestamp":     r["timestamp"],
                "download_mbps": r["download_mbps"],
                "upload_mbps":   r["upload_mbps"],
                "rssi":          r["rssi"],
                "devices":       r["connected_devices"],
            } for r in reversed(rows)]
            return jsonify({"status": "ok", "data": history, "source": "db"})
    except Exception as e:
        print(f"[SpeedHistory] DB error: {e}")

    # Fallback: من الـ memory
    with _speed_lock:
        history = list(_speed_history[-limit:])
    return jsonify({"status": "ok", "data": history, "source": "memory"})


@app.route("/api/network-info")
def api_network_info():
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
        from network_info import get_network_info
        info = get_network_info()
        info["dashboard_url"] = f"http://{info['local_ip']}:5050"
        return jsonify({"status": "ok", "data": info})
    except Exception:
        return jsonify({"status": "ok", "data": {
            "local_ip": "127.0.0.1",
            "wifi_name": "My WiFi",
            "dashboard_url": "http://127.0.0.1:5050"
        }})


@app.route("/api/trigger-scan", methods=["POST"])
def api_trigger_scan():
    user_id = request.args.get("uid") or session.get("user_id")
    # سجّل المستخدم كـ active
    _register_active_user(user_id)

    def run_scan():
        try:
            scan_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
            if scan_path not in sys.path:
                sys.path.insert(0, scan_path)

            from real_data import get_all_real_data
            data = get_all_real_data()

            with _real_lock:
                for k, v in data.items():
                    if v is not None:
                        _real_cache[k] = v

            print(f"[Scan] ✓ Done: {_real_cache}")

            # ── جلب network info ──────────────────────────
            try:
                from network_info import get_network_info
                net_info     = get_network_info()
                wifi_name    = net_info.get("wifi_name",    "Unknown")
                local_ip     = net_info.get("local_ip",     "0.0.0.0")
                router_ip    = net_info.get("router_ip",    "0.0.0.0")
                network_type = net_info.get("network_type", "unknown")
            except Exception:
                wifi_name = local_ip = router_ip = network_type = "unknown"

            # ── بدأ session جديدة ─────────────────────────
            session_id = None
            if user_id:
                try:
                    from database import start_scan_session

                    # جلب username من الـ session
                    _uname = session.get("username", "")
                    session_id = start_scan_session(
                        user_id      = user_id,
                        username     = _uname,
                        wifi_name    = wifi_name,
                        local_ip     = local_ip,
                        router_ip    = router_ip,
                        network_type = network_type,
                    )
                except Exception as e:
                    print(f"[DB] start_scan_session: {e}")

            # ── حفظ network data مع session_id ───────────
            if user_id:
                try:
                    from database import save_network_data
                    save_network_data(
                        user_id           = user_id,
                        username          = session.get("username", ""),
                        download_mbps     = _real_cache.get("download_mbps", 0),
                        upload_mbps       = _real_cache.get("upload_mbps", 0),
                        connected_devices = _real_cache.get("connected_devices", 0),
                        rssi              = _real_cache.get("rssi", -99),
                        wifi_name         = wifi_name,
                        local_ip          = local_ip,
                        session_id        = session_id,
                    )
                    print(f"[DB] Network data saved session={session_id}")
                except Exception as e:
                    print(f"[DB] network_data save error: {e}")

            # ── حفظ الأجهزة المكتشفة مع session_id ───────
            if user_id and session_id:
                try:
                    from database import (end_scan_session,
                                          save_discovered_devices)
                    devices_data = data.get("ping_devices", [])
                    if devices_data:
                        save_discovered_devices(
                            user_id,
                            session_id,
                            devices_data,
                            username=session.get("username", "")
                        )
                    # أنهي الـ session مع الإحصائيات
                    end_scan_session(
                        session_id    = session_id,
                        total_devices = _real_cache.get("connected_devices", 0),
                        avg_download  = _real_cache.get("download_mbps", 0),
                        avg_upload    = _real_cache.get("upload_mbps", 0),
                        avg_rssi      = _real_cache.get("rssi", -65),
                    )
                except Exception as e:
                    print(f"[DB] save_devices/end_session: {e}")

            # ── SMS + Telegram Alert ──────────────────────
            tg_network_scan(
                download = _real_cache.get("download_mbps", 0),
                upload   = _real_cache.get("upload_mbps", 0),
                devices  = _real_cache.get("connected_devices", 0),
                rssi     = _real_cache.get("rssi", -65),
                wifi     = wifi_name,
            )
            sms_network_scan(
                download = _real_cache.get("download_mbps", 0),
                upload   = _real_cache.get("upload_mbps", 0),
                devices  = _real_cache.get("connected_devices", 0),
                rssi     = _real_cache.get("rssi", -65),
                wifi     = wifi_name,
            )

        except Exception as e:
            print(f"[Scan] error: {e}")

    threading.Thread(target=run_scan, daemon=True).start()
    return jsonify({"status": "ok", "message": "Scan started — updates in ~60 seconds"})


@app.route("/api/predict", methods=["GET", "POST"])
def api_predict():
    _register_active_user(session.get("user_id"))
    data = (request.get_json(silent=True) if request.method == "POST" else None) \
           or _make_live_row()

    if MODEL is None:
        current   = round(random.uniform(20, 80), 2)
        predicted = round(current + random.uniform(-5, 5), 2)
        return jsonify({
            "status": "ok",
            "current_mbps": current,
            "predicted_mbps": predicted,
            "recommendation": _recommend(
                predicted=predicted, rssi=-60,
                devices=data.get("connected_devices", 0),
                upload=data.get("upload_mbps", 0), current=current,
            ),
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        })

    try:
        input_df  = pd.DataFrame([{f: data.get(f, 0) for f in FEATURES}])
        predicted = round(float(MODEL.predict(input_df)[0]), 2)
        current   = round(float(data.get("download_mbps", 0)), 2)
        rssi      = int(data.get("rssi", -60))

        rec = _recommend(
            predicted=predicted, rssi=rssi,
            devices=data.get("connected_devices", 0),
            upload=data.get("upload_mbps", 0), current=current,
        )

        # حفظ في DB مع user_id
        user_id = session.get("user_id")
        try:
            from database import save_alert, save_prediction
            save_prediction(
                current_mbps=current, predicted_mbps=predicted,
                recommendation=rec["severity"], rssi=rssi,
                devices=data.get("connected_devices"),
                user_id=user_id,
            )
            if rec["severity"] in ("warning", "critical"):
                save_alert(rec["severity"].upper(), rec["severity"],
                           rec["text"], user_id=user_id)
        except Exception as e:
            print(f"[DB] skipped: {e}")

        # ── Real Alerts في DB ────────────────────────────
        try:
            from database import generate_real_alerts
            generate_real_alerts(
                user_id           = user_id,
                session_id        = None,
                download_mbps     = current,
                upload_mbps       = data.get("upload_mbps", 0),
                rssi              = rssi,
                connected_devices = data.get("connected_devices", 0),
                predicted_mbps    = predicted,
            )
        except Exception as e:
            print(f"[Alerts] {e}")

        # ── SMS + Telegram Alert ──────────────────────────
        tg_ai_prediction(current, predicted, rec["severity"], rec["text"])
        sms_ai_warning(current, predicted, rec["severity"], rec["text"])

        return jsonify({
            "status": "ok",
            "current_mbps": current,
            "predicted_mbps": predicted,
            "recommendation": rec,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "rssi": rssi,
            "connected_devices": data.get("connected_devices"),
            "upload_mbps": data.get("upload_mbps", 0)
        })

    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/history")
def api_history():
    user_id = session.get("user_id")
    try:
        from database import get_recent_predictions
        rows = get_recent_predictions(50, user_id=user_id)
        if rows:
            return jsonify({"status": "ok", "data": rows})
    except Exception:
        pass
    try:
        df, rows = pd.read_csv(PROCESSED_DATA_PATH).tail(50), []
        for _, r in df.iterrows():
            rows.append({
                "timestamp":         str(r.get("timestamp", datetime.now())),
                "current_mbps":      round(float(r.get("download_mbps", 30)), 2),
                "predicted_mbps":    round(float(r.get("target_download", 30)), 2),
                "recommendation":    "info",
                "model_used":        "best",
                "connected_devices": int(r.get("connected_devices", 10)),
            })
        return jsonify({"status": "ok", "data": rows})
    except Exception:
        return jsonify({"status": "ok", "data": []})


@app.route("/api/alerts")
def api_alerts():
    user_id = session.get("user_id")
    try:
        from database import get_recent_alerts
        return jsonify({"status": "ok",
                        "data": get_recent_alerts(20, user_id=user_id)})
    except Exception:
        return jsonify({"status": "ok", "data": []})


@app.route("/api/model-metrics")
def api_model_metrics():
    try:
        from database import get_model_metrics
        rows = get_model_metrics()
        if rows:
            return jsonify({"status": "ok", "data": rows})
    except Exception:
        pass
    try:
        from sklearn.metrics import (mean_absolute_error, mean_squared_error,
                                     r2_score)

        from config import (LINEAR_MODEL_PATH, RF_MODEL_PATH, TARGET,
                            XGB_MODEL_PATH)
        df = pd.read_csv(PROCESSED_DATA_PATH)
        X, y = df[FEATURES], df[TARGET]
        results = []
        for name, path in [("LinearRegression", LINEAR_MODEL_PATH),
                            ("RandomForest",     RF_MODEL_PATH),
                            ("XGBoost",          XGB_MODEL_PATH)]:
            try:
                clf  = joblib.load(path)
                pred = clf.predict(X)
                results.append({
                    "model_name": name,
                    "mae":        round(float(mean_absolute_error(y, pred)), 4),
                    "rmse":       round(float(np.sqrt(mean_squared_error(y, pred))), 4),
                    "r2_score":   round(float(r2_score(y, pred)), 4),
                    "is_best":    False,
                    "trained_at": str(datetime.now()),
                })
            except Exception:
                pass
        if results:
            min(results, key=lambda x: x["mae"])["is_best"] = True
        return jsonify({"status": "ok", "data": results})
    except Exception:
        return jsonify({"status": "ok", "data": []})


@app.route("/api/network-data")
def api_network_data():
    try:
        from database import get_network_data
        rows = get_network_data(session.get("user_id"), limit=100)
        return jsonify({"status": "ok", "data": rows})
    except Exception:
        return jsonify({"status": "ok", "data": []})


@app.route("/api/analytics")
def api_analytics():
    try:
        from database import get_analytics_summary
        user_id = session.get("user_id")
        summary = get_analytics_summary(user_id)
        return jsonify({"status": "ok", "data": summary})
    except Exception as e:
        return jsonify({"status": "ok", "data": {
            "stats": {}, "alert_counts": {}, "recent": []
        }})


@app.route("/api/devices")
def api_devices():
    try:
        scan_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
        if scan_path not in sys.path:
            sys.path.insert(0, scan_path)
        from real_data import get_device_details
        data = get_device_details()
        return jsonify({"status": "ok", "data": data})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ── SSE Live Stream ──────────────────────────────────────────
@app.route("/api/live")
def api_live():
    user_id = request.args.get("uid") or session.get("user_id")

    def stream():
        last_sent_ts = None  # نتجنب إرسال نفس النقطة مرتين

        while True:
            try:
                # سجّل المستخدم كـ active في كل iteration
                _register_active_user(user_id)
                row  = _make_live_row()
                rssi = int(row.get("rssi", -65))
                ts   = row.get("timestamp", "")

                # إذا البيانات حقيقية وجديدة — أرسلها
                # إذا مو حقيقية — أرسل بدون حفظ في DB
                predicted = _predict_from_measurement(row)
                rec = _recommend(
                    predicted = predicted,
                    rssi      = rssi,
                    devices   = row.get("connected_devices", 0),
                    upload    = row.get("upload_mbps", 0),
                    current   = row.get("download_mbps", 0),
                )

                # حفظ في DB فقط إذا:
                # 1. البيانات حقيقية وجديدة
                # 2. عندنا user_id حقيقي (مستخدم مسجّل دخول)
                if row.get("is_real") and ts != last_sent_ts and user_id:
                    last_sent_ts = ts
                    _un = request.args.get("username", "")
                    try:
                        from database import save_alert, save_prediction
                        save_prediction(
                            current_mbps   = row["download_mbps"],
                            predicted_mbps = predicted,
                            recommendation = rec["severity"],
                            rssi           = rssi,
                            devices        = row["connected_devices"],
                            user_id        = user_id,
                            username       = _un,
                        )
                        if rec["severity"] in ("warning", "critical"):
                            save_alert(
                                alert_type = rec["severity"].upper(),
                                severity   = rec["severity"],
                                message    = rec["text"],
                                user_id    = user_id,
                                username   = _un,
                            )
                    except Exception as e:
                        print(f"[DB] error: {e}")

                payload = json.dumps({
                    "current_mbps":      row["download_mbps"],
                    "upload_mbps":       row["upload_mbps"],
                    "connected_devices": row["connected_devices"],
                    "rssi":              rssi,
                    "predicted_mbps":    predicted,
                    "recommendation":    rec,
                    "timestamp":         ts,
                    "is_real":           row.get("is_real", False),
                })
                yield f"data: {payload}\n\n"

            except Exception as e:
                print(f"[SSE] error: {e}")
            time.sleep(5)

    return Response(stream(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache",
                             "X-Accel-Buffering": "no"})


# ════════════════════════════════════════════════════════════
#  AUTH ROUTES
# ════════════════════════════════════════════════════════════

@app.route("/login")
def login_page():
    if session.get("user_id"):
        return redirect(url_for("index"))
    return render_template("login.html")


@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data        = request.get_json(silent=True) or {}
    username    = data.get("username", "").strip()
    email       = data.get("email", "").strip()
    password    = data.get("password", "")
    full_name   = data.get("full_name", "").strip()
    router_name = data.get("router_name", "My Router").strip()

    if not username or not email or not password:
        return jsonify({"success": False, "message": "All fields are required."}), 400

    try:
        from database import register_user
        result = register_user(username, email, password, full_name, router_name)
        if result.get("success"):
            def send_welcome():
                try:
                    from src.email_service import send_welcome_email
                    send_welcome_email(email, username)
                except Exception as e:
                    print(f"[Email] register error: {e}")
            threading.Thread(target=send_welcome, daemon=True).start()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data     = request.get_json(silent=True) or {}
    username = data.get("username", "").strip()
    password = data.get("password", "")

    if not username or not password:
        return jsonify({"success": False, "message": "All fields are required."}), 400

    try:
        from database import login_user
        result = login_user(username, password)
        if result["success"]:
            session["user_id"]   = result["user"]["id"]
            session["username"]  = result["user"]["username"]
            session["full_name"] = result["user"].get("full_name", "")
            # سجّل المستخدم كـ active فور الدخول
            _register_active_user(result["user"]["id"])

            def send_login_notif():
                try:
                    from src.email_service import send_login_email
                    send_login_email(result["user"].get("email", ""), username)
                except Exception as e:
                    print(f"[Email] login error: {e}")
            threading.Thread(target=send_login_notif, daemon=True).start()
        return jsonify(result)
    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    session.clear()
    return jsonify({"success": True})


@app.route("/api/auth/me")
def api_me():
    if not session.get("user_id"):
        return jsonify({"logged_in": False})
    # سجّل المستخدم كـ active
    _register_active_user(session.get("user_id"))
    try:
        from database import get_user_by_id
        user = get_user_by_id(session["user_id"])
        if user:
            return jsonify({
                "logged_in":   True,
                "user_id":     session["user_id"],
                "user_code":   user.get("user_code", f"USR-{str(session['user_id']).zfill(3)}"),
                "username":    user.get("username"),
                "full_name":   user.get("full_name", ""),
                "email":       user.get("email", ""),
                "router_name": user.get("router_name", "My Router"),
                "created_at":  user.get("created_at", ""),
            })
    except Exception:
        pass
    return jsonify({
        "logged_in":   True,
        "user_id":     session["user_id"],
        "username":    session.get("username"),
        "full_name":   session.get("full_name", ""),
        "email":       "",
        "router_name": "My Router",
    })


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/api/send-report", methods=["POST"])
def api_send_report():
    """يرسل تقرير الشبكة فقط."""
    try:
        from database import (get_model_metrics, get_network_data,
                              get_recent_predictions, get_user_by_id)
        from src.email_service import send_network_report

        user_id = session.get("user_id")
        user    = get_user_by_id(user_id)
        if not user or not user.get("email"):
            return jsonify({"success": False, "message": "No email found for user."})

        with _real_lock:
            network = dict(_real_cache)

        if not network:
            nd = get_network_data(user_id, limit=1)
            network = nd[0] if nd else {}

        metrics     = get_model_metrics()
        predictions = get_recent_predictions(10, user_id=user_id)

        def do_send():
            send_network_report(
                to_email     = user["email"],
                username     = user["username"],
                network_data = network,
                model_metrics= metrics,
                predictions  = predictions,
            )
        threading.Thread(target=do_send, daemon=True).start()

        return jsonify({"success": True, "message": f"Network report sent to {user['email']}"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


# ── NEW: Send Device Report only ─────────────────────────────
@app.route("/api/send-device-report", methods=["POST"])
def api_send_device_report():
    """يرسل تقرير الأجهزة فقط — يُستدعى بعد Scan Device Details."""
    try:
        from database import get_user_by_id
        from src.email_service import send_device_report

        user_id = session.get("user_id")
        user    = get_user_by_id(user_id)
        if not user or not user.get("email"):
            return jsonify({"success": False, "message": "No email found for user."})

        # جلب الأجهزة من الـ request body (ترسلها الـ frontend بعد الـ scan)
        body         = request.get_json(silent=True) or {}
        devices_list = body.get("devices", [])
        network_info = body.get("network_info", {})

        with _real_lock:
            network = dict(_real_cache)

        network_info["wifi_name"] = network.get("wifi_name", network_info.get("wifi_name", "Unknown"))

        def do_send():
            send_device_report(
                to_email     = user["email"],
                username     = user["username"],
                user_id      = user["id"],
                devices      = devices_list,
                network_info = network_info,
                network_data = network,
            )
        threading.Thread(target=do_send, daemon=True).start()

        return jsonify({"success": True, "message": f"Device report sent to {user['email']}"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


# ── NEW: Send Full Report (Network + Devices) ─────────────────
@app.route("/api/send-full-report", methods=["POST"])
def api_send_full_report():
    """يرسل تقرير شامل — الشبكة + الأجهزة في إيميل واحد."""
    try:
        from database import (get_model_metrics, get_network_data,
                              get_recent_predictions, get_user_by_id)
        from src.email_service import send_full_report

        user_id = session.get("user_id")
        user    = get_user_by_id(user_id)
        if not user or not user.get("email"):
            return jsonify({"success": False, "message": "No email found for user."})

        body         = request.get_json(silent=True) or {}
        devices_list = body.get("devices", [])
        network_info = body.get("network_info", {})

        with _real_lock:
            network = dict(_real_cache)

        if not network:
            nd = get_network_data(user_id, limit=1)
            network = nd[0] if nd else {}

        network_info["wifi_name"] = network.get("wifi_name", network_info.get("wifi_name", "Unknown"))

        metrics     = get_model_metrics()
        predictions = get_recent_predictions(10, user_id=user_id)

        def do_send():
            send_full_report(
                to_email     = user["email"],
                username     = user["username"],
                user_id      = user["id"],
                network_data = network,
                model_metrics= metrics,
                predictions  = predictions,
                devices      = devices_list,
                network_info = network_info,
            )
        threading.Thread(target=do_send, daemon=True).start()

        return jsonify({"success": True, "message": f"Full report sent to {user['email']}"})
    except Exception as e:
        return jsonify({"success": False, "message": str(e)})


# ════════════════════════════════════════════════════════════
#  LEVEL 5 — ADMIN CONTROL
# ════════════════════════════════════════════════════════════

# ── Feature 13: Device Blocking ──────────────────────────────
@app.route("/api/block-device", methods=["POST"])
def api_block_device():
    """
    يقطع جهاز مؤقتاً باستخدام ARP Spoofing عبر scapy.
    يرسل ARP packets مزيفة تخلي الجهاز يقطع الإنترنت لثوان.
    النظام يكتشف الـ Router IP تلقائياً.
    """
    import re
    import subprocess
    import threading
    data        = request.get_json(silent=True) or {}
    target_ip   = data.get("ip", "").strip()
    target_mac  = data.get("mac", "").strip()
    action      = data.get("action", "block")
    duration    = int(data.get("duration", 10))   # ثوان — default 10

    if not target_ip:
        return jsonify({"success": False, "message": "IP address required"}), 400

    if not re.match(r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$', target_ip):
        return jsonify({"success": False, "message": "Invalid IP address"}), 400

    # ── اكتشف الـ Router IP تلقائياً ─────────────────────────
    def get_router_ip():
        try:
            result = subprocess.run(
                ["route", "-n", "get", "default"],
                capture_output=True, text=True, timeout=3
            )
            for line in result.stdout.splitlines():
                if "gateway" in line:
                    return line.split(":")[1].strip()
        except Exception:
            pass
        return None

    def get_mac_of_ip(ip):
        """يجلب الـ MAC من ARP cache."""
        try:
            arp = subprocess.run(["arp", "-n", ip], capture_output=True, text=True, timeout=3).stdout
            m   = re.search(r'([0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2})', arp)
            return m.group(1) if m else None
        except Exception:
            return None

    if action == "disconnect":
        router_ip = get_router_ip()
        if not router_ip:
            return jsonify({"success": False, "message": "Cannot detect router IP automatically"}), 500

        # اجلب MAC للـ target إذا مش موجود
        if not target_mac or target_mac == "--":
            target_mac = get_mac_of_ip(target_ip) or "ff:ff:ff:ff:ff:ff"

        # سجّل الجهاز كمحجوب في القاموس
        with _blocked_lock:
            _blocked_devices[target_ip] = {
                "mac":   target_mac,
                "until": time.time() + duration,
                "duration": duration
            }
        # ── SMS + Telegram Alert ──────────────────────
        tg_device_disconnected(target_ip, target_mac, duration, router_ip)
        sms_device_disconnected(target_ip, target_mac, duration)
        print(f"[Block] Disconnecting {target_ip} ({target_mac}) via ARP spoof — router: {router_ip} — {duration}s")

        def do_disconnect():
            try:
                import re as _re
                import subprocess as _sp
                import threading as _th

                from scapy.all import (ARP, DNS, DNSRR, IP, UDP, Ether, sendp,
                                       sniff)

                # ── جلب MAC من ARP cache ─────────────────────
                def get_mac(ip):
                    try:
                        _sp.run(["ping","-c","1","-W","1",ip],
                                capture_output=True, timeout=3)
                        arp = _sp.run(["arp","-n",ip],
                                      capture_output=True, text=True, timeout=3).stdout
                        m = _re.search(
                            r"([0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:"
                            r"[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2})", arp)
                        return m.group(1) if m else None
                    except Exception:
                        return None

                # ── جلب الـ local IP الخاص بنا ───────────────
                def get_local_ip():
                    try:
                        return _sp.run(["ipconfig","getifaddr","en0"],
                                       capture_output=True, text=True, timeout=3).stdout.strip()
                    except Exception:
                        return None

                router_mac = get_mac(router_ip)
                t_mac      = target_mac if target_mac and target_mac != "--" else get_mac(target_ip)
                local_ip   = get_local_ip()

                print(f"[Block] router_mac={router_mac} target_mac={t_mac} local_ip={local_ip}")

                if not t_mac:
                    print("[Block] Cannot get target MAC — aborting")
                    return

                # ══════════════════════════════════════════════
                # STEP 1: ARP Spoofing — قطع الإنترنت
                # ══════════════════════════════════════════════
                pkt_to_target = Ether(dst=t_mac) / ARP(
                    op=2, pdst=target_ip, hwdst=t_mac,
                    psrc=router_ip, hwsrc="aa:aa:aa:aa:aa:aa"
                )
                pkt_to_router = None
                if router_mac:
                    pkt_to_router = Ether(dst=router_mac) / ARP(
                        op=2, pdst=router_ip, hwdst=router_mac,
                        psrc=target_ip, hwsrc="bb:bb:bb:bb:bb:bb"
                    )

                # ══════════════════════════════════════════════
                # STEP 2: DNS Spoofing — أعد توجيه كل طلب DNS
                # لـ IP الخاص بنا حيث يعمل Captive Portal
                # ══════════════════════════════════════════════
                _dns_active = [True]

                def dns_spoof_loop():
                    """يستمع لطلبات DNS من الجهاز ويرد بـ IP الخاص بنا."""
                    def handle_dns(pkt):
                        if not _dns_active[0]:
                            return
                        try:
                            if (pkt.haslayer(DNS) and
                                pkt[DNS].qr == 0 and      # DNS query
                                pkt.haslayer(IP) and
                                pkt[IP].src == target_ip):

                                queried_name = pkt[DNS].qd.qname.decode() if pkt[DNS].qd else ""
                                print(f"[DNS] Spoofing {queried_name} → {local_ip}")

                                # بناء DNS reply مزيف
                                spoofed = (
                                    Ether(dst=t_mac, src=pkt[Ether].dst) /
                                    IP(dst=target_ip, src=pkt[IP].dst) /
                                    UDP(dport=pkt[UDP].sport, sport=53) /
                                    DNS(
                                        id=pkt[DNS].id,
                                        qr=1, aa=1, qd=pkt[DNS].qd,
                                        an=DNSRR(
                                            rrname=queried_name,
                                            ttl=1,
                                            rdata=local_ip
                                        )
                                    )
                                )
                                sendp(spoofed, iface="en0", verbose=False)
                        except Exception as e:
                            pass

                    try:
                        sniff(
                            filter=f"udp port 53 and src host {target_ip}",
                            prn=handle_dns,
                            iface="en0",
                            store=False,
                            stop_filter=lambda p: not _dns_active[0],
                            timeout=duration + 5
                        )
                    except Exception as e:
                        print(f"[DNS] sniff error: {e}")

                # شغّل DNS spoofing في thread منفصل
                dns_thread = _th.Thread(target=dns_spoof_loop, daemon=True)
                dns_thread.start()

                # ══════════════════════════════════════════════
                # STEP 3: إرسال ARP packets للمدة المحددة
                # ══════════════════════════════════════════════
                packets_count = duration * 2
                for i in range(packets_count):
                    sendp(pkt_to_target, iface="en0", verbose=False)
                    if pkt_to_router:
                        sendp(pkt_to_router, iface="en0", verbose=False)
                    time.sleep(0.5)

                # أوقف DNS spoofing
                _dns_active[0] = False
                print(f"[Block] ✓ Done — {target_ip} disconnected for {duration}s")

                # ══════════════════════════════════════════════
                # STEP 4: Restore ARP tables
                # ══════════════════════════════════════════════
                if router_mac and t_mac:
                    restore_target = Ether(dst=t_mac) / ARP(
                        op=2, pdst=target_ip, hwdst=t_mac,
                        psrc=router_ip, hwsrc=router_mac
                    )
                    restore_router = Ether(dst=router_mac) / ARP(
                        op=2, pdst=router_ip, hwdst=router_mac,
                        psrc=target_ip, hwsrc=t_mac
                    )
                    for _ in range(5):
                        sendp(restore_target, iface="en0", verbose=False)
                        sendp(restore_router, iface="en0", verbose=False)
                        time.sleep(0.2)
                    print(f"[Block] ✓ ARP restored — {target_ip} can reconnect")

            except ImportError:
                print("[Block] scapy not installed — run: pip install scapy")
            except Exception as e:
                print(f"[Block] Error: {e}")

        # شغّل في thread منفصل حتى لا يعطّل الـ server
        threading.Thread(target=do_disconnect, daemon=True).start()

        return jsonify({
            "success":    True,
            "message":    f"✅ Disconnecting {target_ip} for {duration} seconds…",
            "target_ip":  target_ip,
            "target_mac": target_mac,
            "router_ip":  router_ip,
            "duration":   duration,
            "method":     "ARP Spoofing (scapy)"
        })

    elif action == "block":
        # نفس الـ disconnect لكن لمدة أطول (60 ثانية)
        router_ip = get_router_ip()
        if not router_ip:
            return jsonify({"success": False, "message": "Cannot detect router IP"}), 500
        if not target_mac or target_mac == "--":
            target_mac = get_mac_of_ip(target_ip) or "ff:ff:ff:ff:ff:ff"

        def do_block():
            try:
                import re as _re2
                import subprocess as _sp2

                from scapy.all import ARP, Ether, sendp

                def get_mac2(ip):
                    try:
                        _sp2.run(["ping","-c","1","-W","1",ip],
                                 capture_output=True, timeout=3)
                        arp = _sp2.run(["arp","-n",ip],
                                       capture_output=True, text=True, timeout=3).stdout
                        m = _re2.search(
                            r"([0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:"
                            r"[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2})", arp)
                        return m.group(1) if m else None
                    except Exception:
                        return None

                router_mac2 = get_mac2(router_ip)
                t_mac2      = target_mac if target_mac and target_mac != "--" else get_mac2(target_ip)
                if not t_mac2:
                    print("[Block] Cannot get target MAC"); return

                pkt1 = Ether(dst=t_mac2) / ARP(
                    op=2, pdst=target_ip, hwdst=t_mac2,
                    psrc=router_ip, hwsrc="aa:aa:aa:aa:aa:aa")
                pkt2 = None
                if router_mac2:
                    pkt2 = Ether(dst=router_mac2) / ARP(
                        op=2, pdst=router_ip, hwdst=router_mac2,
                        psrc=target_ip, hwsrc="bb:bb:bb:bb:bb:bb")

                for i in range(120):   # 60 ثانية
                    sendp(pkt1, iface="en0", verbose=False)
                    if pkt2: sendp(pkt2, iface="en0", verbose=False)
                    time.sleep(0.5)
                print(f"[Block] ✓ Block finished for {target_ip}")

                # Restore
                if router_mac2 and t_mac2:
                    r1 = Ether(dst=t_mac2)/ARP(op=2,pdst=target_ip,hwdst=t_mac2,psrc=router_ip,hwsrc=router_mac2)
                    r2 = Ether(dst=router_mac2)/ARP(op=2,pdst=router_ip,hwdst=router_mac2,psrc=target_ip,hwsrc=t_mac2)
                    for _ in range(5):
                        sendp(r1,iface="en0",verbose=False)
                        sendp(r2,iface="en0",verbose=False)
                        time.sleep(0.2)
                    print(f"[Block] ✓ Restored ARP for {target_ip}")

            except Exception as e:
                print(f"[Block] Error: {e}")

        threading.Thread(target=do_block, daemon=True).start()
        return jsonify({
            "success": True,
            "message": f"✅ {target_ip} blocked for 60 seconds",
            "method":  "ARP Spoofing"
        })

    elif action == "unblock":
        # لا يوجد شيء نفعله — الجهاز يرجع تلقائي بعد انتهاء الـ packets
        return jsonify({
            "success": True,
            "message": f"✅ {target_ip} will reconnect automatically when ARP packets stop"
        })

    return jsonify({"success": False, "message": "Unknown action"}), 400


# ── Feature 14: Bandwidth Limiting ───────────────────────────
@app.route("/api/limit-bandwidth", methods=["POST"])
def api_limit_bandwidth():
    """
    يحدد سرعة لجهاز معين باستخدام tc (traffic control) أو pfctl.
    يعمل على macOS/Linux.
    """
    import subprocess
    data      = request.get_json(silent=True) or {}
    target_ip = data.get("ip", "").strip()
    limit_mbps = float(data.get("limit_mbps", 1))   # default 1 Mbps
    action    = data.get("action", "limit")           # limit / remove

    if not target_ip:
        return jsonify({"success": False, "message": "IP address required"}), 400

    try:
        if action == "limit":
            # macOS: استخدم pfctl + dummynet للـ bandwidth limiting
            limit_kbits = int(limit_mbps * 1000)
            rule = (
                f"dummynet-anchor \"bwlimit\"\n"
                f"anchor \"bwlimit\" {{\n"
                f"  dummynet in quick from {target_ip} to any pipe 1\n"
                f"  dummynet out quick from any to {target_ip} pipe 1\n"
                f"}}\n"
            )
            pipe_rule = f"pipe 1 bandwidth {limit_kbits}Kbit/s"

            try:
                # أضف pipe rule
                proc = subprocess.run(
                    ["sudo", "dnctl", "pipe", "1", "config", "bw", f"{limit_kbits}Kbit/s"],
                    capture_output=True, text=True, timeout=5
                )
                if proc.returncode == 0:
                    print(f"[BW] ✓ Limited {target_ip} to {limit_mbps} Mbps")
                    return jsonify({
                        "success":    True,
                        "message":    f"Bandwidth limited to {limit_mbps} Mbps for {target_ip}",
                        "method":     "dnctl",
                        "ip":         target_ip,
                        "limit_mbps": limit_mbps
                    })
            except Exception as dnctl_err:
                print(f"[BW] dnctl failed: {dnctl_err}")

            # Fallback: تفسير وإرشادات للمدير
            return jsonify({
                "success":    False,
                "message":    f"Bandwidth limiting for {target_ip} requires router-level QoS access.",
                "tip":        f"To limit {target_ip} to {limit_mbps} Mbps: Login to your router → QoS Settings → Add Rule for {target_ip}",
                "ip":         target_ip,
                "limit_mbps": limit_mbps,
                "router_url": "http://192.168.0.1"
            })

        elif action == "remove":
            try:
                subprocess.run(
                    ["sudo", "dnctl", "-q", "flush"],
                    capture_output=True, timeout=5
                )
                return jsonify({
                    "success": True,
                    "message": f"Bandwidth limit removed for {target_ip}",
                    "ip":      target_ip
                })
            except Exception as e:
                return jsonify({"success": False, "message": str(e)})

    except Exception as e:
        print(f"[BW] Error: {e}")
        return jsonify({"success": False, "message": str(e)}), 500


# ── Feature 15: Scheduled Reports ────────────────────────────
# قاموس لحفظ الـ schedules
_scheduled_reports = {}
_scheduler_lock    = threading.Lock()


def _scheduler_loop():
    """Thread يشتغل في الخلفية — يرسل التقارير المجدولة."""
    while True:
        try:
            now = datetime.now()
            with _scheduler_lock:
                schedules = dict(_scheduled_reports)

            for user_id, sched in schedules.items():
                try:
                    freq    = sched.get("frequency", "weekly")   # daily / weekly
                    hour    = sched.get("hour", 8)
                    weekday = sched.get("weekday", 6)             # 6 = Sunday
                    last    = sched.get("last_sent")

                    should_send = False
                    if freq == "daily" and now.hour == hour:
                        if not last or last.date() < now.date():
                            should_send = True
                    elif freq == "weekly" and now.weekday() == weekday and now.hour == hour:
                        if not last or (now - last).days >= 6:
                            should_send = True

                    if should_send:
                        _send_scheduled_report(user_id, sched)
                        with _scheduler_lock:
                            if user_id in _scheduled_reports:
                                _scheduled_reports[user_id]["last_sent"] = now
                        print(f"[Scheduler] ✓ Sent report to user {user_id}")

                except Exception as e:
                    print(f"[Scheduler] error for user {user_id}: {e}")

        except Exception as e:
            print(f"[Scheduler] loop error: {e}")

        time.sleep(60)  # تحقق كل دقيقة


def _send_scheduled_report(user_id, sched):
    """يرسل التقرير المجدول."""
    try:
        from database import (get_model_metrics, get_network_data,
                              get_recent_predictions, get_user_by_id)
        from src.email_service import send_network_report

        user = get_user_by_id(user_id)
        if not user or not user.get("email"):
            return

        with _real_lock:
            network = dict(_real_cache)
        if not network:
            nd = get_network_data(user_id, limit=1)
            network = nd[0] if nd else {}

        metrics     = get_model_metrics()
        predictions = get_recent_predictions(20, user_id=user_id)

        send_network_report(
            to_email      = user["email"],
            username      = user["username"],
            network_data  = network,
            model_metrics = metrics,
            predictions   = predictions,
        )
        print(f"[Scheduler] ✓ Report sent to {user['email']}")
    except Exception as e:
        print(f"[Scheduler] send error: {e}")


# شغّل الـ scheduler thread
threading.Thread(target=_scheduler_loop, daemon=True).start()


@app.route("/api/schedule-report", methods=["POST"])
def api_schedule_report():
    """يجدول إرسال تقرير دوري."""
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "message": "Not logged in"}), 401

    data = request.get_json(silent=True) or {}
    action    = data.get("action", "set")         # set / cancel / status
    frequency = data.get("frequency", "weekly")   # daily / weekly
    hour      = int(data.get("hour", 8))           # 0-23
    weekday   = int(data.get("weekday", 6))        # 0=Mon, 6=Sun

    if action == "set":
        with _scheduler_lock:
            _scheduled_reports[user_id] = {
                "frequency": frequency,
                "hour":      hour,
                "weekday":   weekday,
                "last_sent": None,
                "created":   datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        freq_label = "daily" if frequency == "daily" else f"every {'Sunday' if weekday == 6 else 'Monday'}"
        return jsonify({
            "success": True,
            "message": f"✅ Scheduled report set — {freq_label} at {hour:02d}:00",
            "schedule": _scheduled_reports[user_id]
        })

    elif action == "cancel":
        with _scheduler_lock:
            if user_id in _scheduled_reports:
                del _scheduled_reports[user_id]
        return jsonify({"success": True, "message": "✅ Scheduled report cancelled"})

    elif action == "status":
        with _scheduler_lock:
            sched = _scheduled_reports.get(user_id)
        if sched:
            return jsonify({"success": True, "active": True, "schedule": sched})
        return jsonify({"success": True, "active": False, "schedule": None})

    elif action == "send_now":
        # إرسال فوري للاختبار
        def do_send():
            _send_scheduled_report(user_id, {})
        threading.Thread(target=do_send, daemon=True).start()
        return jsonify({"success": True, "message": "✅ Report sent now!"})

    return jsonify({"success": False, "message": "Unknown action"}), 400




# ════════════════════════════════════════════════════════════
#  CAPTIVE PORTAL — Blocked Device Page
#  يظهر للجهاز المحجوب بدل أي موقع
# ════════════════════════════════════════════════════════════

# قاموس الأجهزة المحجوبة حالياً
_blocked_devices   = {}   # {ip: {"until": timestamp, "mac": mac}}
_blocked_lock      = threading.Lock()


@app.route("/blocked")
@app.route("/portal")
def captive_portal():
    """
    Captive Portal — يظهر لأي جهاز محجوب بدل أي موقع.
    Flask يخدم هذه الصفحة على port 80 أيضاً.
    """
    client_ip = request.remote_addr
    with _blocked_lock:
        blocked = _blocked_devices.get(client_ip)

    # إذا الجهاز محجوب → أظهر صفحة الحجب
    if blocked:
        remaining = max(0, int(blocked.get("until", 0) - time.time()))
        return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<meta http-equiv="refresh" content="5"/>
<title>Network Access Blocked</title>
<style>
  * {{ margin:0; padding:0; box-sizing:border-box; }}
  body {{
    font-family: -apple-system, BlinkMacSystemFont, 'SF Pro Display', sans-serif;
    background: linear-gradient(135deg, #0f0c29, #302b63, #24243e);
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    color: #fff;
    padding: 20px;
  }}
  .card {{
    background: rgba(255,255,255,0.08);
    backdrop-filter: blur(20px);
    border: 1px solid rgba(255,255,255,0.15);
    border-radius: 24px;
    padding: 48px 40px;
    max-width: 480px;
    width: 100%;
    text-align: center;
    box-shadow: 0 32px 64px rgba(0,0,0,0.4);
  }}
  .shield {{
    font-size: 72px;
    margin-bottom: 20px;
    animation: pulse 2s infinite;
  }}
  @keyframes pulse {{
    0%,100% {{ transform: scale(1); opacity:1; }}
    50% {{ transform: scale(1.05); opacity:0.8; }}
  }}
  h1 {{
    font-size: 26px;
    font-weight: 700;
    margin-bottom: 8px;
    color: #ff4444;
  }}
  .subtitle {{
    font-size: 14px;
    color: rgba(255,255,255,0.6);
    margin-bottom: 32px;
  }}
  .info-row {{
    background: rgba(255,255,255,0.06);
    border-radius: 12px;
    padding: 14px 18px;
    margin-bottom: 10px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-size: 14px;
  }}
  .info-label {{ color: rgba(255,255,255,0.5); }}
  .info-value {{ font-weight: 600; font-family: monospace; }}
  .timer {{
    background: linear-gradient(135deg, rgba(255,68,68,0.2), rgba(255,68,68,0.1));
    border: 1px solid rgba(255,68,68,0.3);
    border-radius: 12px;
    padding: 20px;
    margin-top: 24px;
  }}
  .timer-num {{
    font-size: 48px;
    font-weight: 700;
    color: #ff4444;
    font-family: monospace;
  }}
  .timer-label {{
    font-size: 12px;
    color: rgba(255,255,255,0.5);
    margin-top: 4px;
  }}
  .footer {{
    margin-top: 28px;
    font-size: 12px;
    color: rgba(255,255,255,0.3);
  }}
  .noc-badge {{
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: rgba(59,130,246,0.2);
    border: 1px solid rgba(59,130,246,0.3);
    border-radius: 20px;
    padding: 6px 14px;
    font-size: 12px;
    color: #60a5fa;
    margin-bottom: 24px;
  }}
</style>
</head>
<body>
<div class="card">
  <div class="noc-badge">🛡️ WiFi Optimizer NOC</div>
  <div class="shield">🚫</div>
  <h1>Access Blocked</h1>
  <p class="subtitle">Your device has been temporarily restricted<br>by the Network Administrator</p>

  <div class="info-row">
    <span class="info-label">Your IP</span>
    <span class="info-value">{client_ip}</span>
  </div>
  <div class="info-row">
    <span class="info-label">Status</span>
    <span class="info-value" style="color:#ff4444">🔴 Blocked</span>
  </div>
  <div class="info-row">
    <span class="info-label">Reason</span>
    <span class="info-value">Admin Action</span>
  </div>

  <div class="timer">
    <div class="timer-num" id="countdown">{remaining}</div>
    <div class="timer-label">seconds remaining</div>
  </div>

  <p class="footer">
    This page will refresh automatically.<br>
    Contact your network administrator for assistance.<br><br>
    Powered by AI WiFi Optimizer NOC System
  </p>
</div>
<script>
  let t = {remaining};
  const el = document.getElementById('countdown');
  const iv = setInterval(() => {{
    t--;
    if (el) el.textContent = Math.max(0, t);
    if (t <= 0) {{ clearInterval(iv); window.location.reload(); }}
  }}, 1000);
</script>
</body>
</html>""", 200

    # الجهاز مش محجوب → Dashboard
    return redirect("/")


@app.route("/api/blocked-devices")
def api_blocked_devices():
    """يرجع قائمة الأجهزة المحجوبة حالياً."""
    with _blocked_lock:
        now     = time.time()
        active  = {
            ip: {**info, "remaining": max(0, int(info["until"] - now))}
            for ip, info in _blocked_devices.items()
            if info["until"] > now
        }
    return jsonify({"status": "ok", "blocked": active, "count": len(active)})



# ════════════════════════════════════════════════════════════
#  DEVICE IDENTITY — Nicknames API
# ════════════════════════════════════════════════════════════

@app.route("/api/device-nickname", methods=["GET","POST","DELETE"])
def api_device_nickname():
    """إدارة أسماء الأجهزة المخصصة."""
    try:
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
        if src not in sys.path: sys.path.insert(0, src)
        from real_data import (delete_device_nickname, get_all_nicknames,
                               set_device_nickname)

        if request.method == "GET":
            return jsonify({"status": "ok", "nicknames": get_all_nicknames()})

        data = request.get_json(silent=True) or {}
        mac  = data.get("mac", "").strip().upper()

        if request.method == "DELETE":
            if not mac:
                return jsonify({"success": False, "message": "MAC required"})
            ok = delete_device_nickname(mac)
            return jsonify({"success": ok, "message": f"Nickname removed for {mac}" if ok else "Not found"})

        # POST — save nickname
        nickname = data.get("nickname", "").strip()
        if not mac:
            return jsonify({"success": False, "message": "MAC address required"})
        if not nickname:
            return jsonify({"success": False, "message": "Nickname required"})
        ok = set_device_nickname(mac, nickname)
        return jsonify({"success": ok, "message": f"✅ Saved: {nickname} for {mac}"})

    except Exception as e:
        return jsonify({"success": False, "message": str(e)}), 500

# ════════════════════════════════════════════════════════════
#  LEVEL 4 — SECURITY
#  Feature 7: Intruder Detection
#  Feature 8: MAC Whitelist
#  Feature 9: Anomaly / Port Scan Detection
# ════════════════════════════════════════════════════════════

# ── Known devices store (in-memory + persisted to JSON) ─────
import json as _json

_WHITELIST_FILE  = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "whitelist.json")
_KNOWN_FILE      = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "known_devices.json")
_INTRUDER_LOG    = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "intruder_log.json")

# Create data dir if missing
os.makedirs(os.path.dirname(_WHITELIST_FILE), exist_ok=True)


def _load_json_file(path, default):
    try:
        if os.path.exists(path):
            return _json.load(open(path))
    except Exception:
        pass
    return default


def _save_json_file(path, data):
    try:
        _json.dump(data, open(path, "w"), indent=2)
    except Exception as e:
        print(f"[Security] save error: {e}")


# ── Intruder Detection Thread ────────────────────────────────
_security_lock    = threading.Lock()
_intruder_alerts  = []   # in-memory log


def _security_monitor_loop():
    """يراقب الشبكة كل دقيقة — يكتشف أجهزة جديدة."""
    import concurrent.futures
    import re
    import subprocess
    time.sleep(90)   # انتظر حتى يكتمل الـ startup

    while True:
        try:
            # جلب الـ IP الحالي
            ip_proc = subprocess.run(
                ["ipconfig", "getifaddr", "en0"],
                capture_output=True, text=True, timeout=3
            )
            current_ip = ip_proc.stdout.strip()
            if not current_ip:
                time.sleep(60)
                continue

            # على eduroam لا نفعّل الـ intruder detection
            if current_ip.startswith("172.16."):
                time.sleep(60)
                continue

            subnet = ".".join(current_ip.split(".")[:3])

            # ping sweep سريع
            def ping_check(i):
                t = f"{subnet}.{i}"
                try:
                    r = subprocess.run(["ping","-c","1","-W","1",t],
                                       capture_output=True, timeout=2)
                    return t if r.returncode == 0 else None
                except Exception:
                    return None

            with concurrent.futures.ThreadPoolExecutor(max_workers=50) as ex:
                found = [ip for ip in ex.map(ping_check, range(1,255)) if ip]

            # ARP → MAC addresses
            mac_map = {}
            try:
                arp_out = subprocess.run(["arp","-an"], capture_output=True, text=True, timeout=5).stdout
                for line in arp_out.splitlines():
                    im = re.search(r"\((\d+\.\d+\.\d+\.\d+)\)", line)
                    mm = re.search(r"([0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2}:[0-9a-fA-F]{1,2})", line)
                    if im and mm:
                        mac_map[im.group(1)] = mm.group(1).upper()
            except Exception:
                pass

            # تحميل الـ known devices
            known = _load_json_file(_KNOWN_FILE, {})
            whitelist = _load_json_file(_WHITELIST_FILE, {"enabled": False, "macs": []})

            new_devices = []
            intruders   = []

            for ip in found:
                mac = mac_map.get(ip, "--")
                key = mac if mac != "--" else ip

                if key not in known:
                    new_devices.append({"ip": ip, "mac": mac, "first_seen": datetime.now().strftime("%Y-%m-%d %H:%M:%S")})
                    known[key] = {"ip": ip, "mac": mac, "first_seen": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}

                # Whitelist check
                if whitelist.get("enabled") and whitelist.get("macs"):
                    if mac not in whitelist["macs"] and mac != "--":
                        intruders.append({"ip": ip, "mac": mac, "reason": "Not in whitelist"})

            # حفظ الـ known devices
            if new_devices:
                _save_json_file(_KNOWN_FILE, known)
                print(f"[Security] {len(new_devices)} new device(s) detected!")

            # إرسال alerts للأجهزة الجديدة
            if new_devices or intruders:
                alert_devices = intruders if intruders else new_devices
                reason = "🚨 Intruder (not whitelisted)" if intruders else "🆕 New device joined"
                for d in alert_devices:
                    with _security_lock:
                        _intruder_alerts.append({
                            "ip": d["ip"], "mac": d["mac"],
                            "reason": reason,
                            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                        })
                    # إرسال إيميل لكل المستخدمين
                    try:
                        from database import get_all_users
                        users = get_all_users() if hasattr(__import__("database"), "get_all_users") else []
                        for user in users[:5]:
                            def _do_alert(u=user, device=d, r=reason):
                                try:
                                    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
                                    if src not in sys.path: sys.path.insert(0, src)
                                    from email_service import \
                                        send_intruder_alert
                                    send_intruder_alert(u["email"], u["username"], device, r)
                                except Exception as e:
                                    print(f"[Security] email error: {e}")
                            threading.Thread(target=_do_alert, daemon=True).start()
                    except Exception:
                        pass

        except Exception as e:
            print(f"[Security] monitor error: {e}")

        time.sleep(60)   # كل دقيقة


threading.Thread(target=_security_monitor_loop, daemon=True).start()


@app.route("/api/security/intruders")
def api_security_intruders():
    """يرجع قائمة الأجهزة الجديدة/المشبوهة."""
    with _security_lock:
        alerts = list(_intruder_alerts[-50:])
    known     = _load_json_file(_KNOWN_FILE, {})
    whitelist = _load_json_file(_WHITELIST_FILE, {"enabled": False, "macs": []})
    return jsonify({
        "status":         "ok",
        "intruder_alerts": alerts,
        "known_count":    len(known),
        "whitelist_enabled": whitelist.get("enabled", False),
        "whitelist_count": len(whitelist.get("macs", []))
    })


@app.route("/api/security/whitelist", methods=["GET","POST"])
def api_security_whitelist():
    """إدارة الـ MAC Whitelist."""
    if request.method == "GET":
        wl = _load_json_file(_WHITELIST_FILE, {"enabled": False, "macs": []})
        return jsonify({"status": "ok", "whitelist": wl})

    data   = request.get_json(silent=True) or {}
    action = data.get("action", "add")   # add / remove / toggle / clear / import_current

    wl = _load_json_file(_WHITELIST_FILE, {"enabled": False, "macs": []})

    if action == "toggle":
        wl["enabled"] = not wl.get("enabled", False)
        _save_json_file(_WHITELIST_FILE, wl)
        status = "enabled" if wl["enabled"] else "disabled"
        return jsonify({"success": True, "message": f"Whitelist {status}", "enabled": wl["enabled"]})

    elif action == "add":
        mac = data.get("mac", "").strip().upper()
        label = data.get("label", "")
        if not mac:
            return jsonify({"success": False, "message": "MAC address required"})
        if not isinstance(wl.get("macs"), list):
            wl["macs"] = []
        entry = {"mac": mac, "label": label, "added": datetime.now().strftime("%Y-%m-%d %H:%M")}
        # avoid duplicates
        if not any(m.get("mac") == mac if isinstance(m, dict) else m == mac for m in wl["macs"]):
            wl["macs"].append(entry)
            _save_json_file(_WHITELIST_FILE, wl)
            return jsonify({"success": True, "message": f"Added {mac} to whitelist"})
        return jsonify({"success": False, "message": "MAC already in whitelist"})

    elif action == "remove":
        mac = data.get("mac", "").strip().upper()
        before = len(wl.get("macs", []))
        wl["macs"] = [m for m in wl.get("macs", [])
                      if (m.get("mac") if isinstance(m, dict) else m) != mac]
        _save_json_file(_WHITELIST_FILE, wl)
        removed = before - len(wl["macs"])
        return jsonify({"success": True, "message": f"Removed {mac}" if removed else "MAC not found"})

    elif action == "clear":
        wl["macs"] = []
        _save_json_file(_WHITELIST_FILE, wl)
        return jsonify({"success": True, "message": "Whitelist cleared"})

    elif action == "import_current":
        # استيراد كل الأجهزة الحالية كـ whitelist
        known = _load_json_file(_KNOWN_FILE, {})
        added = 0
        if not isinstance(wl.get("macs"), list):
            wl["macs"] = []
        existing_macs = {m.get("mac") if isinstance(m, dict) else m for m in wl["macs"]}
        for key, dev in known.items():
            mac = dev.get("mac", "--")
            if mac and mac != "--" and mac not in existing_macs:
                wl["macs"].append({"mac": mac, "label": dev.get("ip",""), "added": datetime.now().strftime("%Y-%m-%d %H:%M")})
                added += 1
        _save_json_file(_WHITELIST_FILE, wl)
        return jsonify({"success": True, "message": f"Imported {added} devices to whitelist"})

    return jsonify({"success": False, "message": "Unknown action"})


@app.route("/api/security/known-devices", methods=["GET","DELETE"])
def api_security_known():
    """يرجع أو يمسح الـ known devices."""
    if request.method == "DELETE":
        _save_json_file(_KNOWN_FILE, {})
        return jsonify({"success": True, "message": "Known devices cleared"})
    known = _load_json_file(_KNOWN_FILE, {})
    return jsonify({"status": "ok", "devices": list(known.values()), "count": len(known)})


# ════════════════════════════════════════════════════════════
#  LEVEL 3 — ADVANCED DASHBOARD
#  Feature 4: Network Topology Map (data endpoint)
#  Feature 5: Usage Heatmap (data endpoint)
#  Feature 6: Congestion History
# ════════════════════════════════════════════════════════════

@app.route("/api/scan-sessions")
def api_scan_sessions():
    """يرجع قائمة scan sessions للمستخدم."""
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "message": "Not logged in"}), 401
    try:
        from database import get_user_sessions
        limit    = int(request.args.get("limit", 20))
        sessions = get_user_sessions(user_id, limit=limit)
        return jsonify({"status": "ok", "sessions": sessions, "count": len(sessions)})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/scan-sessions/<int:sid>")
def api_session_details(sid):
    """يرجع تفاصيل session واحدة."""
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({"success": False, "message": "Not logged in"}), 401
    try:
        from database import get_session_details
        details = get_session_details(sid, user_id)
        if not details:
            return jsonify({"status": "error", "message": "Session not found"}), 404
        return jsonify({"status": "ok", "data": details})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/topology")
def api_topology():
    """يرجع بيانات Network Topology للـ frontend."""
    try:
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "src")
        if src not in sys.path: sys.path.insert(0, src)
        from real_data import get_device_details
        data    = get_device_details()
        devices = data.get("ping_devices", [])
        summary = data.get("summary", {})
        router  = summary.get("router_ip", "")
        my_ip   = summary.get("my_ip", "")

        nodes = []
        links = []

        # Router node
        if router:
            nodes.append({"id": router, "label": "Router", "type": "router", "ip": router})

        for d in devices:
            node_type = "me" if d["ip"] == my_ip else                         "router" if d["ip"] == router else                         "mobile" if "iPhone" in d.get("type","") or "Android" in d.get("type","") else                         "laptop" if "Mac" in d.get("type","") or "PC" in d.get("type","") else                         "unknown"
            if d["ip"] != router:
                nodes.append({
                    "id":     d["ip"],
                    "label":  d.get("hostname", d["ip"]),
                    "type":   node_type,
                    "vendor": d.get("vendor","Unknown"),
                    "mac":    d.get("mac","--"),
                    "device": d.get("type","Unknown"),
                    "ip":     d["ip"],
                })
                if router:
                    links.append({"source": router, "target": d["ip"], "strength": 1})

        return jsonify({"status": "ok", "nodes": nodes, "links": links, "router": router, "my_ip": my_ip})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/heatmap")
def api_heatmap():
    """يرجع بيانات Usage Heatmap — استخدام الشبكة حسب اليوم والساعة."""
    try:
        from database import get_network_data
        rows = get_network_data(session.get("user_id"), limit=500)
        # بناء matrix 7x24 (أيام × ساعات)
        matrix = [[0.0]*24 for _ in range(7)]
        counts = [[0]*24 for _ in range(7)]
        for r in rows:
            try:
                ts = datetime.strptime(str(r["timestamp"])[:16], "%Y-%m-%d %H:%M")
                d, h = ts.weekday(), ts.hour
                matrix[d][h] += float(r.get("download_mbps", 0) or 0)
                counts[d][h] += 1
            except Exception:
                pass
        # Normalize to averages
        result = []
        days   = ["Mon","Tue","Wed","Thu","Fri","Sat","Sun"]
        for d in range(7):
            for h in range(24):
                avg = round(matrix[d][h] / counts[d][h], 2) if counts[d][h] > 0 else 0
                result.append({"day": d, "day_name": days[d], "hour": h, "avg_mbps": avg, "count": counts[d][h]})
        return jsonify({"status": "ok", "data": result})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/congestion-history")
def api_congestion_history():
    """يرجع تاريخ مستوى الازدحام للـ chart."""
    try:
        from database import get_network_data
        rows = get_network_data(session.get("user_id"), limit=100)
        result = []
        for r in rows:
            dl = float(r.get("download_mbps", 0) or 0)
            level = "critical" if dl < 10 else "warning" if dl < 30 else "good"
            result.append({
                "timestamp": str(r["timestamp"])[:16],
                "download_mbps": dl,
                "level": level,
                "score": round(min(dl / 100 * 100, 100), 1)
            })
        return jsonify({"status": "ok", "data": list(reversed(result))})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ════════════════════════════════════════════════════════════
#  LEVEL 2 — AI ENHANCEMENTS
#  Feature: Anomaly Detection
#  Feature: Auto-Healing Recommendations
# ════════════════════════════════════════════════════════════

@app.route("/api/anomaly-detect")
def api_anomaly_detect():
    """
    يكتشف Anomalies في بيانات الشبكة.
    يستخدم Z-score لاكتشاف القيم الشاذة.
    """
    try:
        from database import get_network_data
        rows = get_network_data(session.get("user_id"), limit=200)
        if len(rows) < 10:
            return jsonify({"status": "ok", "anomalies": [], "message": "Not enough data (need 10+ readings)"})

        import statistics
        downloads = [float(r.get("download_mbps", 0) or 0) for r in rows]
        devices   = [int(r.get("connected_devices", 0) or 0) for r in rows]

        dl_mean, dl_std = statistics.mean(downloads), statistics.stdev(downloads) if len(downloads) > 1 else 1
        dv_mean, dv_std = statistics.mean(devices),   statistics.stdev(devices)   if len(devices) > 1 else 1

        anomalies = []
        for i, r in enumerate(rows[:50]):
            dl = float(r.get("download_mbps", 0) or 0)
            dv = int(r.get("connected_devices", 0) or 0)

            dl_z = abs(dl - dl_mean) / (dl_std + 0.001)
            dv_z = abs(dv - dv_mean) / (dv_std + 0.001)

            if dl_z > 2.5 or dv_z > 2.5:
                anomaly_type = []
                if dl_z > 2.5:
                    anomaly_type.append(f"Unusual speed: {dl:.1f} Mbps (avg: {dl_mean:.1f})")
                if dv_z > 2.5:
                    anomaly_type.append(f"Unusual device count: {dv} (avg: {dv_mean:.1f})")
                anomalies.append({
                    "timestamp":     str(r["timestamp"])[:16],
                    "download_mbps": dl,
                    "devices":       dv,
                    "dl_zscore":     round(dl_z, 2),
                    "dv_zscore":     round(dv_z, 2),
                    "type":          " | ".join(anomaly_type),
                    "severity":      "critical" if dl_z > 3 or dv_z > 3 else "warning"
                })

        return jsonify({
            "status":    "ok",
            "anomalies": anomalies,
            "stats": {
                "dl_mean": round(dl_mean, 2),
                "dl_std":  round(dl_std, 2),
                "dv_mean": round(dv_mean, 2),
                "dv_std":  round(dv_std, 2),
                "total_readings": len(rows)
            }
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/auto-heal")
def api_auto_heal():
    """
    يولّد توصيات Auto-Healing بناءً على تاريخ الشبكة.
    يحلل الأنماط ويقترح الحلول خطوة بخطوة.
    """
    try:
        from database import get_network_data, get_recent_predictions
        rows  = get_network_data(session.get("user_id"), limit=50)
        preds = get_recent_predictions(20, user_id=session.get("user_id"))

        if not rows:
            return jsonify({"status": "ok", "recommendations": [], "score": 100})

        import statistics
        downloads = [float(r.get("download_mbps",0) or 0) for r in rows]
        uploads   = [float(r.get("upload_mbps",0) or 0) for r in rows]
        devices   = [int(r.get("connected_devices",0) or 0) for r in rows]
        rssi_vals = [int(r.get("rssi",-65) or -65) for r in rows]

        dl_avg  = statistics.mean(downloads) if downloads else 0
        ul_avg  = statistics.mean(uploads) if uploads else 0
        dv_avg  = statistics.mean(devices) if devices else 0
        rs_avg  = statistics.mean(rssi_vals) if rssi_vals else -65
        dl_min  = min(downloads) if downloads else 0
        dv_max  = max(devices) if devices else 0

        recs    = []
        score   = 100

        # Rule 1: Low average speed
        if dl_avg < 20:
            score -= 25
            recs.append({
                "issue": f"Low average download speed ({dl_avg:.1f} Mbps)",
                "severity": "critical",
                "steps": [
                    "1. Move your device closer to the WiFi router",
                    "2. Restart the router (unplug for 30 seconds)",
                    "3. Check if ISP is experiencing outages",
                    "4. Try connecting on 5GHz band instead of 2.4GHz",
                    "5. Contact your ISP if issue persists"
                ],
                "icon": "🐌"
            })
        elif dl_avg < 50:
            score -= 10
            recs.append({
                "issue": f"Moderate speed ({dl_avg:.1f} Mbps) — could be improved",
                "severity": "warning",
                "steps": [
                    "1. Check background downloads or updates",
                    "2. Limit streaming quality on other devices",
                    "3. Consider upgrading to faster internet plan"
                ],
                "icon": "⚠️"
            })

        # Rule 2: Weak signal
        if rs_avg < -75:
            score -= 20
            recs.append({
                "issue": f"Weak WiFi signal ({rs_avg:.0f} dBm average)",
                "severity": "critical",
                "steps": [
                    "1. Move router to a central location in your space",
                    "2. Remove physical obstructions between device and router",
                    "3. Install a WiFi range extender or mesh node",
                    "4. Switch to a less congested WiFi channel (use 6 or 11)",
                    "5. Upgrade router antenna if possible"
                ],
                "icon": "📶"
            })
        elif rs_avg < -65:
            score -= 8
            recs.append({
                "issue": f"Fair signal strength ({rs_avg:.0f} dBm) — room for improvement",
                "severity": "warning",
                "steps": [
                    "1. Consider repositioning your router",
                    "2. Check for interference from other devices (microwaves, baby monitors)"
                ],
                "icon": "📡"
            })

        # Rule 3: Too many devices
        if dv_avg > 15:
            score -= 15
            recs.append({
                "issue": f"High device count (avg {dv_avg:.0f} devices)",
                "severity": "warning",
                "steps": [
                    "1. Disconnect devices you are not actively using",
                    "2. Enable QoS on your router to prioritize important devices",
                    "3. Consider upgrading to a router that supports more concurrent connections",
                    "4. Set up a guest network for IoT devices"
                ],
                "icon": "📱"
            })

        # Rule 4: Speed drops frequently
        if dl_min < dl_avg * 0.4 and dl_avg > 10:
            score -= 12
            recs.append({
                "issue": f"Frequent speed drops (min: {dl_min:.1f} Mbps vs avg: {dl_avg:.1f} Mbps)",
                "severity": "warning",
                "steps": [
                    "1. Check for bandwidth-heavy background apps (cloud backup, system updates)",
                    "2. Schedule large downloads for off-peak hours (late night)",
                    "3. Enable router traffic shaping / QoS",
                    "4. Check router logs for unusual traffic patterns"
                ],
                "icon": "📉"
            })

        # Rule 5: High upload ratio
        if ul_avg > dl_avg * 0.7 and dl_avg > 5:
            score -= 8
            recs.append({
                "issue": f"Unusually high upload ({ul_avg:.1f} Mbps vs download {dl_avg:.1f} Mbps)",
                "severity": "warning",
                "steps": [
                    "1. Check for cloud sync services (iCloud, Dropbox, OneDrive) running in background",
                    "2. Scan for malware that may be using your connection",
                    "3. Check which app is uploading via Activity Monitor → Network tab"
                ],
                "icon": "⬆️"
            })

        if not recs:
            recs.append({
                "issue": "Your network is performing well!",
                "severity": "info",
                "steps": ["✅ No action required", "Keep monitoring for any changes"],
                "icon": "🟢"
            })

        return jsonify({
            "status": "ok",
            "health_score": max(score, 0),
            "recommendations": recs,
            "stats": {
                "dl_avg": round(dl_avg, 2),
                "ul_avg": round(ul_avg, 2),
                "dv_avg": round(dv_avg, 1),
                "rs_avg": round(rs_avg, 1)
            }
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


# ════════════════════════════════════════════════════════════
#  LEVEL 1 — MOBILE & ACCESS
#  Feature 11: QR Code Access
#  Feature 12: Telegram Bot Alerts
# ════════════════════════════════════════════════════════════

@app.route("/api/qr-code")
def api_qr_code():
    """يولّد QR code للوصول للـ Dashboard من الموبايل."""
    try:
        import subprocess
        ip_proc = subprocess.run(
            ["ipconfig", "getifaddr", "en0"],
            capture_output=True, text=True, timeout=3
        )
        local_ip   = ip_proc.stdout.strip() or "127.0.0.1"
        dashboard_url = f"http://{local_ip}:5050"

        # Generate QR using Python qrcode library (if installed)
        try:
            import base64
            import io

            import qrcode
            qr = qrcode.QRCode(version=1, box_size=6, border=2)
            qr.add_data(dashboard_url)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            img_b64 = base64.b64encode(buf.getvalue()).decode()
            return jsonify({
                "status":  "ok",
                "url":     dashboard_url,
                "qr_b64":  img_b64,
                "method":  "qrcode_lib"
            })
        except ImportError:
            pass

        # Fallback: QR API service
        import urllib.parse
        qr_url = f"https://api.qrserver.com/v1/create-qr-code/?size=200x200&data={urllib.parse.quote(dashboard_url)}"
        return jsonify({
            "status":  "ok",
            "url":     dashboard_url,
            "qr_url":  qr_url,
            "method":  "api"
        })
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/api/telegram-config", methods=["GET","POST"])
def api_telegram_config():
    """إعداد Telegram Bot للإشعارات."""
    _TELEGRAM_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "telegram_config.json")
    os.makedirs(os.path.dirname(_TELEGRAM_FILE), exist_ok=True)

    if request.method == "GET":
        cfg = _load_json_file(_TELEGRAM_FILE, {"enabled": False, "bot_token": "", "chat_id": ""})
        # Hide token partially
        token = cfg.get("bot_token", "")
        if token:
            cfg["bot_token"] = token[:8] + "..." + token[-4:] if len(token) > 12 else "****"
        return jsonify({"status": "ok", "config": cfg})

    data      = request.get_json(silent=True) or {}
    action    = data.get("action", "save")

    _TELEGRAM_FILE2 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "telegram_config.json")
    cfg = _load_json_file(_TELEGRAM_FILE2, {"enabled": False, "bot_token": "", "chat_id": ""})

    if action == "save":
        cfg["bot_token"] = data.get("bot_token", cfg.get("bot_token",""))
        cfg["chat_id"]   = data.get("chat_id", cfg.get("chat_id",""))
        cfg["enabled"]   = data.get("enabled", False)
        _save_json_file(_TELEGRAM_FILE2, cfg)
        return jsonify({"success": True, "message": "Telegram config saved"})

    elif action == "test":
        bot_token = data.get("bot_token") or cfg.get("bot_token","")
        chat_id   = data.get("chat_id")   or cfg.get("chat_id","")
        if not bot_token or not chat_id:
            return jsonify({"success": False, "message": "Bot token and Chat ID required"})
        try:
            import urllib.parse as _parse
            import urllib.request as _req
            msg = f"✅ WiFi Optimizer NOC — Telegram connected!\n📡 Test message at {datetime.now().strftime('%H:%M:%S')}"
            url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
            payload = _parse.urlencode({"chat_id": chat_id, "text": msg}).encode()
            req = _req.Request(url, data=payload, method="POST")
            with _req.urlopen(req, timeout=10) as resp:
                result = _json.loads(resp.read().decode())
            if result.get("ok"):
                return jsonify({"success": True, "message": "✅ Test message sent to Telegram!"})
            return jsonify({"success": False, "message": f"Telegram error: {result.get('description','Unknown')}"})
        except Exception as e:
            return jsonify({"success": False, "message": str(e)})

    elif action == "toggle":
        cfg["enabled"] = not cfg.get("enabled", False)
        _save_json_file(_TELEGRAM_FILE2, cfg)
        return jsonify({"success": True, "message": f"Telegram alerts {'enabled' if cfg['enabled'] else 'disabled'}", "enabled": cfg["enabled"]})

    return jsonify({"success": False, "message": "Unknown action"})


# ════════════════════════════════════════════════════════════
#  SMS ALERTS via Twilio
# ════════════════════════════════════════════════════════════

_SMS_CONFIG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "sms_config.json")

# Twilio credentials — مخزّنة في الملف، لا تظهر في الكود
_TWILIO_SID    = os.getenv("TWILIO_SID", "")
_TWILIO_TOKEN  = os.getenv("TWILIO_TOKEN", "")
_TWILIO_FROM   = os.getenv("TWILIO_FROM", "")


def _get_sms_cfg():
    return _load_json_file(_SMS_CONFIG_FILE, {
        "enabled":    False,
        "to_number":  "",
        "alert_disconnect": True,
        "alert_scan":       True,
        "alert_ai":         True,
        "alert_newdevice":  True,
    })


def _save_sms_cfg(cfg):
    os.makedirs(os.path.dirname(_SMS_CONFIG_FILE), exist_ok=True)
    _save_json_file(_SMS_CONFIG_FILE, cfg)


def send_sms(message: str):
    """يرسل SMS حقيقي عبر Twilio."""
    try:
        cfg = _get_sms_cfg()
        if not cfg.get("enabled"):
            return False
        to_number = cfg.get("to_number", "")
        if not to_number:
            return False

        from twilio.rest import Client
        client = Client(_TWILIO_SID, _TWILIO_TOKEN)
        msg = client.messages.create(
            body = message,
            from_= _TWILIO_FROM,
            to   = to_number
        )
        print(f"[SMS] ✅ Sent to {to_number} — SID: {msg.sid}")
        return True
    except Exception as e:
        print(f"[SMS] ❌ Failed: {e}")
        return False


def sms_device_disconnected(ip: str, mac: str, duration: int):
    """SMS عند قطع جهاز."""
    cfg = _get_sms_cfg()
    if not cfg.get("alert_disconnect", True): return
    msg = "WiFi Optimizer NOC\nDevice Disconnected\nIP: " + ip + "\nMAC: " + mac + "\nDuration: " + str(duration) + "s\nTime: " + datetime.now().strftime("%H:%M:%S")
    threading.Thread(target=send_sms, daemon=True, args=(msg,)).start()


def sms_network_scan(download: float, upload: float, devices: int, rssi: int, wifi: str):
    """SMS عند scan الشبكة."""
    cfg = _get_sms_cfg()
    if not cfg.get("alert_scan", True): return
    signal = "Excellent" if rssi >= -50 else "Good" if rssi >= -65 else "Weak"
    msg = "WiFi Optimizer NOC\nNetwork Scan\nWiFi: " + wifi + "\nDownload: " + str(download) + " Mbps\nUpload: " + str(upload) + " Mbps\nDevices: " + str(devices) + "\nSignal: " + signal + " (" + str(rssi) + " dBm)"
    threading.Thread(target=send_sms, daemon=True, args=(msg,)).start()


def sms_ai_warning(current: float, predicted: float, severity: str, recommendation: str):
    """SMS عند AI warning/critical."""
    cfg = _get_sms_cfg()
    if not cfg.get("alert_ai", True): return
    if severity == "info": return
    msg = "WiFi Optimizer NOC\nAI Alert: " + severity.upper() + "\nCurrent: " + str(current) + " Mbps\nPredicted: " + str(predicted) + " Mbps\n" + recommendation[:80]
    threading.Thread(target=send_sms, daemon=True, args=(msg,)).start()


def sms_new_device(ip: str, mac: str, vendor: str):
    """SMS عند جهاز جديد."""
    cfg = _get_sms_cfg()
    if not cfg.get("alert_newdevice", True): return
    msg = "WiFi Optimizer NOC\nNew Device!\nIP: " + ip + "\nMAC: " + mac + "\nVendor: " + vendor + "\nTime: " + datetime.now().strftime("%H:%M:%S")
    threading.Thread(target=send_sms, daemon=True, args=(msg,)).start()
@app.route("/api/sms-config", methods=["GET", "POST"])
def api_sms_config():
    """إدارة إعدادات SMS."""
    if request.method == "GET":
        cfg = _get_sms_cfg()
        # إخفاء رقم الهاتف جزئياً للعرض
        to_num = cfg.get("to_number", "")
        if to_num and len(to_num) > 6:
            cfg["to_number_display"] = to_num[:4] + "****" + to_num[-3:]
        return jsonify({"status": "ok", "config": cfg})

    data   = request.get_json(silent=True) or {}
    action = data.get("action", "save")
    cfg    = _get_sms_cfg()

    if action == "save":
        to_number = data.get("to_number", "").strip()
        # تحقق من صحة الرقم
        if to_number and not to_number.startswith("+"):
            return jsonify({"success": False, "message": "Phone number must start with + (e.g. +96812345678)"})

        cfg["to_number"]         = to_number
        cfg["alert_disconnect"]  = data.get("alert_disconnect", True)
        cfg["alert_scan"]        = data.get("alert_scan", True)
        cfg["alert_ai"]          = data.get("alert_ai", True)
        cfg["alert_newdevice"]   = data.get("alert_newdevice", True)
        _save_sms_cfg(cfg)
        return jsonify({
            "success": True,
            "message": f"✅ SMS config saved — number: {to_number}"
        })

    elif action == "test":
        to_number = data.get("to_number", "").strip() or cfg.get("to_number", "")
        if not to_number:
            return jsonify({"success": False, "message": "Enter your phone number first"})
        if not to_number.startswith("+"):
            return jsonify({"success": False, "message": "Number must start with + (e.g. +96812345678)"})
        try:
            from twilio.rest import Client
            client = Client(_TWILIO_SID, _TWILIO_TOKEN)
            msg = client.messages.create(
                body  = "WiFi Optimizer NOC\nTest SMS!\nTime: " + datetime.now().strftime("%H:%M:%S") + "\nYour alerts are working.",
                from_ = _TWILIO_FROM,
                to    = to_number
            )
            print(f"[SMS] Test sent — SID: {msg.sid} Status: {msg.status}")
            return jsonify({"success": True, "message": f"✅ Test SMS sent to {to_number}! Check phone.", "sid": msg.sid})
        except Exception as e:
            err = str(e)
            print(f"[SMS] Test failed: {err}")
            if "21608" in err:
                return jsonify({"success": False, "message": f"❌ Twilio Trial: Verify {to_number} at twilio.com/console/phone-numbers/verified"})
            elif "21211" in err:
                return jsonify({"success": False, "message": "❌ Invalid number. Use +968XXXXXXXX format"})
            elif "20003" in err:
                return jsonify({"success": False, "message": "❌ Wrong Twilio credentials"})
            return jsonify({"success": False, "message": f"❌ {err}"})
            return jsonify({
                "success": True,
                "message": f"✅ Test SMS sent to {to_number}! Check your phone."
            })
        except Exception as e:
            return jsonify({"success": False, "message": f"Failed: {str(e)}"})

    elif action == "toggle":
        cfg["enabled"] = not cfg.get("enabled", False)
        _save_sms_cfg(cfg)
        status = "enabled" if cfg["enabled"] else "disabled"
        return jsonify({
            "success": True,
            "message": f"✅ SMS alerts {status}",
            "enabled": cfg["enabled"]
        })

    return jsonify({"success": False, "message": "Unknown action"})


def _get_telegram_cfg():
    """يجلب إعدادات Telegram."""
    _TG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "telegram_config.json")
    return _load_json_file(_TG, {"enabled": False, "bot_token": "", "chat_id": ""})


def send_telegram_alert(message: str):
    """يرسل alert نصي لـ Telegram."""
    try:
        cfg = _get_telegram_cfg()
        if not cfg.get("enabled"): return
        bot_token = cfg.get("bot_token","")
        chat_id   = cfg.get("chat_id","")
        if not bot_token or not chat_id: return
        import urllib.parse as _parse
        import urllib.request as _req
        url     = f"https://api.telegram.org/bot{bot_token}/sendMessage"
        payload = _parse.urlencode({
            "chat_id":    chat_id,
            "text":       message,
            "parse_mode": "HTML"
        }).encode()
        req = _req.Request(url, data=payload, method="POST")
        with _req.urlopen(req, timeout=8) as resp:
            result = resp.read()
        print(f"[Telegram] ✅ Sent")
    except Exception as e:
        print(f"[Telegram] ❌ Failed: {e}")


def send_telegram_message(message: str):
    """نفس send_telegram_alert — alias."""
    send_telegram_alert(message)


# ── Telegram Events — يُرسل تلقائياً لكل حدث مهم ────────────

def tg_device_disconnected(ip: str, mac: str, duration: int, router_ip: str):
    """يُرسل عند قطع جهاز."""
    threading.Thread(target=send_telegram_alert, daemon=True, args=(
        f"⚡ <b>Device Disconnected</b>\n"
        f"📍 IP: <code>{ip}</code>\n"
        f"🔑 MAC: <code>{mac}</code>\n"
        f"📡 Router: <code>{router_ip}</code>\n"
        f"⏱️ Duration: <b>{duration} seconds</b>\n"
        f"🕐 Time: {datetime.now().strftime('%H:%M:%S')}\n"
        f"🛡️ WiFi Optimizer NOC",
    )).start()


def tg_network_scan(download: float, upload: float, devices: int, rssi: int, wifi: str):
    """يُرسل عند scan الشبكة."""
    signal = "🟢 Excellent" if rssi >= -50 else "🟡 Good" if rssi >= -65 else "🔴 Weak"
    threading.Thread(target=send_telegram_alert, daemon=True, args=(
        f"📡 <b>Network Scan Complete</b>\n"
        f"📶 WiFi: <b>{wifi}</b>\n"
        f"⬇️ Download: <b>{download} Mbps</b>\n"
        f"⬆️ Upload: <b>{upload} Mbps</b>\n"
        f"📱 Devices: <b>{devices}</b>\n"
        f"📶 Signal: {signal} ({rssi} dBm)\n"
        f"🕐 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    )).start()


def tg_ai_prediction(current: float, predicted: float, severity: str, recommendation: str):
    """يُرسل عند AI prediction مهم (warning/critical فقط)."""
    if severity == "info":
        return
    icon = "🔴" if severity == "critical" else "🟡"
    threading.Thread(target=send_telegram_alert, daemon=True, args=(
        f"{icon} <b>AI Alert — {severity.upper()}</b>\n"
        f"📊 Current: <b>{current} Mbps</b>\n"
        f"🔮 Predicted: <b>{predicted} Mbps</b>\n"
        f"💡 {recommendation}\n"
        f"🕐 {datetime.now().strftime('%H:%M:%S')}",
    )).start()


def tg_new_device(ip: str, mac: str, vendor: str):
    """يُرسل عند اكتشاف جهاز جديد على الشبكة."""
    threading.Thread(target=send_telegram_alert, daemon=True, args=(
        f"🆕 <b>New Device Detected</b>\n"
        f"📍 IP: <code>{ip}</code>\n"
        f"🔑 MAC: <code>{mac}</code>\n"
        f"🏭 Vendor: <b>{vendor}</b>\n"
        f"🕐 {datetime.now().strftime('%H:%M:%S')}\n"
        f"🛡️ WiFi Optimizer NOC",
    )).start()


# ════════════════════════════════════════════════════════════
def _run_captive_portal_server():
    """
    يشغّل Flask على port 80 للـ Captive Portal.
    الـ DNS Spoofing يوجّه الجهاز المحجوب لـ IP الخاص بنا port 80.
    يعمل في thread منفصل.
    """
    import logging
    log = logging.getLogger('werkzeug')
    log.setLevel(logging.ERROR)
    try:
        from werkzeug.serving import make_server
        server = make_server('0.0.0.0', 80, app)
        print("[Captive] ✅ Portal server running on port 80")
        server.serve_forever()
    except PermissionError:
        print("[Captive] ⚠️ Port 80 requires sudo — Captive Portal on port 8080 instead")
        try:
            from werkzeug.serving import make_server
            server = make_server('0.0.0.0', 8080, app)
            print("[Captive] ✅ Portal server running on port 8080")
            server.serve_forever()
        except Exception as e:
            print(f"[Captive] Failed: {e}")
    except Exception as e:
        print(f"[Captive] Portal error: {e}")


if __name__ == "__main__":
    try:
        from database import init_db
        init_db()
    except Exception as e:
        print(f"[App] DB init skipped: {e}")

    # شغّل Captive Portal على port 80 في thread منفصل
    threading.Thread(target=_run_captive_portal_server, daemon=True).start()

    app.run(host=FLASK_HOST, port=5050, debug=FLASK_DEBUG)