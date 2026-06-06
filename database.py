"""
database.py — Multi-Tenant Architecture
كل مستخدم بياناته منفصلة تماماً عبر user_id + session_id
"""
import hashlib
import os
import sys

import mysql.connector
from mysql.connector import pooling

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from config import DB_HOST, DB_NAME, DB_PASSWORD, DB_PORT, DB_USER

_pool = None

def get_pool():
    global _pool
    if _pool is None:
        _pool = pooling.MySQLConnectionPool(
            pool_name="wifi_pool", pool_size=5,
            host=DB_HOST, port=DB_PORT,
            user=DB_USER, password=DB_PASSWORD, database=DB_NAME,
        )
    return _pool

def get_conn():
    return get_pool().get_connection()

def hash_password(password):
    return hashlib.sha256(password.encode()).hexdigest()


# ══════════════════════════════════════════════════════════════
#  INIT DB — بناء كل الجداول
# ══════════════════════════════════════════════════════════════
def init_db():
    conn = mysql.connector.connect(
        host=DB_HOST, port=DB_PORT, user=DB_USER, password=DB_PASSWORD
    )
    cur = conn.cursor()
    cur.execute(f"CREATE DATABASE IF NOT EXISTS {DB_NAME}")
    cur.execute(f"USE {DB_NAME}")

    # ── 1. users ──────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id           INT AUTO_INCREMENT PRIMARY KEY,
            user_code    VARCHAR(20)  UNIQUE,
            username     VARCHAR(50)  UNIQUE NOT NULL,
            email        VARCHAR(100) UNIQUE NOT NULL,
            password     VARCHAR(255) NOT NULL,
            full_name    VARCHAR(100),
            router_name  VARCHAR(100) DEFAULT 'My Router',
            created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
            last_login   DATETIME,
            is_active    BOOLEAN DEFAULT TRUE
        )
    """)

    # ── 2. scan_sessions — كل scan = session منفصلة ───────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS scan_sessions (
            id            INT AUTO_INCREMENT PRIMARY KEY,
            user_id       INT NOT NULL,
            started_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
            ended_at      DATETIME,
            wifi_name     VARCHAR(100) DEFAULT 'Unknown',
            local_ip      VARCHAR(50)  DEFAULT '0.0.0.0',
            router_ip     VARCHAR(50)  DEFAULT '0.0.0.0',
            network_type  VARCHAR(30)  DEFAULT 'unknown',
            total_devices INT          DEFAULT 0,
            avg_download  FLOAT        DEFAULT 0,
            avg_upload    FLOAT        DEFAULT 0,
            avg_rssi      INT          DEFAULT -65,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
    """)

    # ── 3. network_data — مرتبطة بـ user_id + session_id ──
    cur.execute("""
        CREATE TABLE IF NOT EXISTS network_data (
            id                INT AUTO_INCREMENT PRIMARY KEY,
            user_id           INT NOT NULL,
            session_id        INT,
            timestamp         DATETIME DEFAULT CURRENT_TIMESTAMP,
            download_mbps     FLOAT    DEFAULT 0,
            upload_mbps       FLOAT    DEFAULT 0,
            connected_devices INT      DEFAULT 0,
            rssi              INT      DEFAULT -65,
            wifi_name         VARCHAR(100) DEFAULT 'Unknown',
            local_ip          VARCHAR(50)  DEFAULT '0.0.0.0',
            is_real           BOOLEAN  DEFAULT TRUE,
            FOREIGN KEY (user_id)    REFERENCES users(id)
                ON DELETE CASCADE,
            FOREIGN KEY (session_id) REFERENCES scan_sessions(id)
                ON DELETE SET NULL
        )
    """)

    # ── 4. discovered_devices — أجهزة مكتشفة لكل session ─
    cur.execute("""
        CREATE TABLE IF NOT EXISTS discovered_devices (
            id           INT AUTO_INCREMENT PRIMARY KEY,
            user_id      INT NOT NULL,
            session_id   INT,
            ip_address   VARCHAR(50),
            mac_address  VARCHAR(50)  DEFAULT '--',
            vendor       VARCHAR(100) DEFAULT 'Unknown',
            device_type  VARCHAR(100) DEFAULT 'Unknown',
            hostname     VARCHAR(200) DEFAULT '--',
            role         VARCHAR(100) DEFAULT '--',
            method       VARCHAR(30)  DEFAULT 'ping',
            first_seen   DATETIME DEFAULT CURRENT_TIMESTAMP,
            last_seen    DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id)    REFERENCES users(id)
                ON DELETE CASCADE,
            FOREIGN KEY (session_id) REFERENCES scan_sessions(id)
                ON DELETE SET NULL
        )
    """)

    # ── 5. predictions ────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            id                INT AUTO_INCREMENT PRIMARY KEY,
            user_id           INT NOT NULL,
            session_id        INT,
            timestamp         DATETIME DEFAULT CURRENT_TIMESTAMP,
            current_mbps      FLOAT NOT NULL,
            predicted_mbps    FLOAT NOT NULL,
            recommendation    VARCHAR(50),
            model_used        VARCHAR(30) DEFAULT 'best',
            rssi              INT,
            connected_devices INT,
            FOREIGN KEY (user_id)    REFERENCES users(id)
                ON DELETE CASCADE,
            FOREIGN KEY (session_id) REFERENCES scan_sessions(id)
                ON DELETE SET NULL
        )
    """)

    # ── 6. alerts ─────────────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS alerts (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            user_id     INT NOT NULL,
            session_id  INT,
            timestamp   DATETIME DEFAULT CURRENT_TIMESTAMP,
            alert_type  VARCHAR(50) NOT NULL,
            severity    ENUM('info','warning','critical') DEFAULT 'info',
            message     TEXT,
            resolved    BOOLEAN DEFAULT FALSE,
            FOREIGN KEY (user_id)    REFERENCES users(id)
                ON DELETE CASCADE,
            FOREIGN KEY (session_id) REFERENCES scan_sessions(id)
                ON DELETE SET NULL
        )
    """)

    # ── 7. model_metrics ──────────────────────────────────
    cur.execute("""
        CREATE TABLE IF NOT EXISTS model_metrics (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            trained_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
            model_name  VARCHAR(30) NOT NULL,
            mae         FLOAT,
            rmse        FLOAT,
            r2_score    FLOAT,
            is_best     BOOLEAN DEFAULT FALSE
        )
    """)

    # ── Migration: أضف session_id للجداول الموجودة ────────
    for table, col in [
        ("network_data",       "session_id INT"),
        ("predictions",        "session_id INT"),
        ("alerts",             "session_id INT"),
        ("discovered_devices", "session_id INT"),
    ]:
        try:
            cur.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
            print(f"[DB] Migrated: added session_id to {table}")
        except Exception:
            pass  # العمود موجود مسبقاً

    # ── Migration: غيّر user_id في predictions و alerts ───
    # من NULL → NOT NULL (إذا كل القيم مش NULL)
    for table in ["network_data", "predictions", "alerts"]:
        try:
            cur.execute(f"""
                ALTER TABLE {table}
                MODIFY COLUMN user_id INT NOT NULL
            """)
            print(f"[DB] Migrated: user_id NOT NULL in {table}")
        except Exception:
            pass

    conn.commit()
    cur.close()
    conn.close()
    print("[DB] ✅ All tables ready")


# ══════════════════════════════════════════════════════════════
#  SCAN SESSIONS
# ══════════════════════════════════════════════════════════════

def start_scan_session(user_id, username="", wifi_name="Unknown", local_ip="0.0.0.0",
                       router_ip="0.0.0.0", network_type="unknown"):
    """يبدأ session جديدة ويرجع session_id."""
    if not user_id:
        return None
    try:
        conn = get_conn()
        cur  = conn.cursor()
        cur.execute("""
            INSERT INTO scan_sessions
              (user_id, username, wifi_name, local_ip, router_ip, network_type)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (user_id, username, wifi_name, local_ip, router_ip, network_type))
        conn.commit()
        sid = cur.lastrowid
        print(f"[DB] ✅ Session started: id={sid} user_id={user_id} username={username} wifi={wifi_name}")
        return sid
    except Exception as e:
        print(f"[DB] start_scan_session: {e}")
        return None
    finally:
        cur.close(); conn.close()


def end_scan_session(session_id, total_devices=0,
                     avg_download=0.0, avg_upload=0.0, avg_rssi=-65):
    """ينهي الـ session ويحفظ الإحصائيات."""
    if not session_id:
        return
    try:
        conn = get_conn()
        cur  = conn.cursor()
        cur.execute("""
            UPDATE scan_sessions
            SET ended_at=NOW(),
                total_devices=%s,
                avg_download=%s,
                avg_upload=%s,
                avg_rssi=%s
            WHERE id=%s
        """, (total_devices, avg_download, avg_upload, avg_rssi, session_id))
        conn.commit()
        print(f"[DB] Session ended: id={session_id} devices={total_devices}")
    except Exception as e:
        print(f"[DB] end_scan_session: {e}")
    finally:
        cur.close(); conn.close()


def get_user_sessions(user_id, limit=20):
    """
    يرجع sessions للمستخدم مرتبة من الأحدث للأقدم.
    مع إحصائيات كل session.
    """
    if not user_id:
        return []
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT
                s.id,
                s.started_at,
                s.ended_at,
                s.wifi_name,
                s.local_ip,
                s.router_ip,
                s.network_type,
                s.total_devices,
                s.avg_download,
                s.avg_upload,
                s.avg_rssi,
                COUNT(DISTINCT d.id) AS discovered_devices,
                COUNT(DISTINCT n.id) AS measurements,
                COUNT(DISTINCT a.id) AS alert_count
            FROM scan_sessions s
            LEFT JOIN discovered_devices d ON d.session_id = s.id
            LEFT JOIN network_data n       ON n.session_id = s.id
            LEFT JOIN alerts a             ON a.session_id = s.id
            WHERE s.user_id = %s
            GROUP BY s.id
            ORDER BY s.started_at DESC
            LIMIT %s
        """, (user_id, limit))
        rows = cur.fetchall()
        for r in rows:
            for col in ["started_at", "ended_at"]:
                if r.get(col):
                    r[col] = str(r[col])
        return rows
    except Exception as e:
        print(f"[DB] get_user_sessions: {e}")
        return []
    finally:
        cur.close(); conn.close()


def get_session_details(session_id, user_id):
    """يرجع تفاصيل session واحدة كاملة."""
    if not session_id or not user_id:
        return None
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)

        # Session
        cur.execute("""
            SELECT * FROM scan_sessions
            WHERE id=%s AND user_id=%s
        """, (session_id, user_id))
        sess = cur.fetchone()
        if not sess:
            return None
        for col in ["started_at", "ended_at"]:
            if sess.get(col): sess[col] = str(sess[col])

        # Network measurements
        cur.execute("""
            SELECT * FROM network_data
            WHERE session_id=%s AND user_id=%s
            ORDER BY timestamp ASC
        """, (session_id, user_id))
        measurements = cur.fetchall()
        for r in measurements:
            if r.get("timestamp"): r["timestamp"] = str(r["timestamp"])

        # Devices
        cur.execute("""
            SELECT * FROM discovered_devices
            WHERE session_id=%s AND user_id=%s
            ORDER BY ip_address
        """, (session_id, user_id))
        devices = cur.fetchall()
        for r in devices:
            for col in ["first_seen", "last_seen"]:
                if r.get(col): r[col] = str(r[col])

        # Predictions
        cur.execute("""
            SELECT * FROM predictions
            WHERE session_id=%s AND user_id=%s
            ORDER BY timestamp ASC
        """, (session_id, user_id))
        preds = cur.fetchall()
        for r in preds:
            if r.get("timestamp"): r["timestamp"] = str(r["timestamp"])

        # Alerts
        cur.execute("""
            SELECT * FROM alerts
            WHERE session_id=%s AND user_id=%s
            ORDER BY timestamp ASC
        """, (session_id, user_id))
        alerts = cur.fetchall()
        for r in alerts:
            if r.get("timestamp"): r["timestamp"] = str(r["timestamp"])

        return {
            "session":      sess,
            "measurements": measurements,
            "devices":      devices,
            "predictions":  preds,
            "alerts":       alerts,
        }
    except Exception as e:
        print(f"[DB] get_session_details: {e}")
        return None
    finally:
        cur.close(); conn.close()


# ══════════════════════════════════════════════════════════════
#  AUTH
# ══════════════════════════════════════════════════════════════

def register_user(username, email, password,
                  full_name="", router_name="My Router"):
    try:
        conn = get_conn()
        cur  = conn.cursor()
        cur.execute("""
            INSERT INTO users
              (username, email, password, full_name, router_name)
            VALUES (%s, %s, %s, %s, %s)
        """, (username, email, hash_password(password), full_name, router_name))
        conn.commit()
        real_id   = cur.lastrowid
        user_code = f"USR-{str(real_id).zfill(3)}"
        cur.execute(
            "UPDATE users SET user_code=%s WHERE id=%s",
            (user_code, real_id)
        )
        conn.commit()
        print(f"[DB] New user: id={real_id} code={user_code}")
        return {
            "success":   True,
            "message":   "Account created successfully!",
            "user_code": user_code,
            "user_id":   real_id,
        }
    except mysql.connector.IntegrityError as e:
        msg = ("Username already taken."
               if "username" in str(e) else "Email already registered.")
        return {"success": False, "message": msg}
    except Exception as e:
        return {"success": False, "message": str(e)}
    finally:
        cur.close(); conn.close()


def login_user(username, password):
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT id, user_code, username, email,
                   full_name, router_name, is_active
            FROM users
            WHERE username=%s AND password=%s
        """, (username, hash_password(password)))
        user = cur.fetchone()
        if not user:
            return {"success": False, "message": "Invalid username or password."}
        if not user["is_active"]:
            return {"success": False, "message": "Account is disabled."}
        if not user.get("user_code"):
            user_code = f"USR-{str(user['id']).zfill(3)}"
            cur.execute(
                "UPDATE users SET user_code=%s WHERE id=%s",
                (user_code, user["id"])
            )
            user["user_code"] = user_code
        cur.execute(
            "UPDATE users SET last_login=NOW() WHERE id=%s",
            (user["id"],)
        )
        conn.commit()
        return {"success": True, "user": user}
    except Exception as e:
        return {"success": False, "message": str(e)}
    finally:
        cur.close(); conn.close()


def get_user_by_id(user_id):
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT id, user_code, username, email,
                   full_name, router_name, created_at
            FROM users WHERE id=%s
        """, (user_id,))
        user = cur.fetchone()
        if user:
            if user.get("created_at"):
                user["created_at"] = str(user["created_at"])
            if not user.get("user_code"):
                user_code = f"USR-{str(user_id).zfill(3)}"
                cur.execute(
                    "UPDATE users SET user_code=%s WHERE id=%s",
                    (user_code, user_id)
                )
                conn.commit()
                user["user_code"] = user_code
        return user
    except Exception:
        return None
    finally:
        cur.close(); conn.close()


def get_all_users():
    """يرجع كل المستخدمين — للـ alerts والتقارير."""
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        cur.execute(
            "SELECT id, username, email FROM users WHERE is_active=TRUE"
        )
        return cur.fetchall()
    except Exception:
        return []
    finally:
        cur.close(); conn.close()


# ══════════════════════════════════════════════════════════════
#  NETWORK DATA
# ══════════════════════════════════════════════════════════════

def save_network_data(user_id, download_mbps, upload_mbps,
                      connected_devices, rssi,
                      wifi_name="Unknown", local_ip="0.0.0.0",
                      session_id=None, username=""):
    if not user_id:
        print("[DB] save_network_data: skipped — no user_id")
        return
    try:
        conn = get_conn()
        cur  = conn.cursor()
        cur.execute("""
            INSERT INTO network_data
              (user_id, username, session_id, download_mbps, upload_mbps,
               connected_devices, rssi, wifi_name, local_ip, is_real)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
        """, (user_id, username, session_id, download_mbps, upload_mbps,
              connected_devices, rssi, wifi_name, local_ip))
        conn.commit()
        print(f"[DB] ✅ network_data saved: user_id={user_id} username={username} "
              f"session={session_id} DL={download_mbps} UL={upload_mbps} devices={connected_devices}")
    except Exception as e:
        print(f"[DB] save_network_data: {e}")
    finally:
        cur.close(); conn.close()


def get_network_data(user_id, limit=100, session_id=None):
    if not user_id:
        return []
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        if session_id:
            cur.execute("""
                SELECT * FROM network_data
                WHERE user_id=%s AND session_id=%s
                ORDER BY timestamp DESC LIMIT %s
            """, (user_id, session_id, limit))
        else:
            cur.execute("""
                SELECT * FROM network_data
                WHERE user_id=%s
                ORDER BY timestamp DESC LIMIT %s
            """, (user_id, limit))
        rows = cur.fetchall()
        for r in rows:
            if r.get("timestamp"):
                r["timestamp"] = str(r["timestamp"])
        return rows
    except Exception as e:
        print(f"[DB] get_network_data: {e}")
        return []
    finally:
        cur.close(); conn.close()


# ══════════════════════════════════════════════════════════════
#  DISCOVERED DEVICES
# ══════════════════════════════════════════════════════════════

def save_discovered_devices(user_id, session_id, devices: list, username=""):
    """
    يحفظ الأجهزة المكتشفة في الـ scan.
    devices = list of dicts من get_device_details()
    """
    if not user_id or not session_id or not devices:
        return
    try:
        conn = get_conn()
        cur  = conn.cursor()
        for d in devices:
            cur.execute("""
                INSERT INTO discovered_devices
                  (user_id, username, session_id, ip_address, mac_address,
                   vendor, device_type, hostname, role, method)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (
                user_id,
                username,
                session_id,
                d.get("ip",       "--"),
                d.get("mac",      "--"),
                d.get("vendor",   "Unknown"),
                d.get("type",     "Unknown"),
                d.get("hostname", "--"),
                d.get("role",     "--"),
                d.get("method",   "ping"),
            ))
        conn.commit()
        print(f"[DB] ✅ discovered_devices: {len(devices)} saved "
              f"user_id={user_id} username={username} session={session_id}")
    except Exception as e:
        print(f"[DB] save_discovered_devices: {e}")
    finally:
        cur.close(); conn.close()


def get_discovered_devices(user_id, session_id=None, limit=200):
    if not user_id:
        return []
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        if session_id:
            cur.execute("""
                SELECT * FROM discovered_devices
                WHERE user_id=%s AND session_id=%s
                ORDER BY ip_address
            """, (user_id, session_id))
        else:
            cur.execute("""
                SELECT * FROM discovered_devices
                WHERE user_id=%s
                ORDER BY last_seen DESC LIMIT %s
            """, (user_id, limit))
        rows = cur.fetchall()
        for r in rows:
            for col in ["first_seen", "last_seen"]:
                if r.get(col): r[col] = str(r[col])
        return rows
    except Exception as e:
        print(f"[DB] get_discovered_devices: {e}")
        return []
    finally:
        cur.close(); conn.close()


# ══════════════════════════════════════════════════════════════
#  PREDICTIONS
# ══════════════════════════════════════════════════════════════

def save_prediction(current_mbps, predicted_mbps, recommendation,
                    model_used="best", rssi=None, devices=None,
                    user_id=None, session_id=None, username=""):
    if not user_id:
        print("[DB] save_prediction skipped — no user_id")
        return
    try:
        conn = get_conn()
        cur  = conn.cursor()
        cur.execute("""
            INSERT INTO predictions
              (user_id, username, session_id, current_mbps, predicted_mbps,
               recommendation, model_used, rssi, connected_devices)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (user_id, username, session_id, current_mbps, predicted_mbps,
              recommendation, model_used, rssi, devices))
        conn.commit()
        print(f"[DB] ✅ prediction saved: user_id={user_id} username={username} "
              f"session={session_id} current={current_mbps} predicted={predicted_mbps} sev={recommendation}")
    except Exception as e:
        print(f"[DB] save_prediction: {e}")
    finally:
        cur.close(); conn.close()


def get_recent_predictions(limit=50, user_id=None, session_id=None):
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        if session_id and user_id:
            cur.execute("""
                SELECT * FROM predictions
                WHERE user_id=%s AND session_id=%s
                ORDER BY timestamp DESC LIMIT %s
            """, (user_id, session_id, limit))
        elif user_id:
            cur.execute("""
                SELECT * FROM predictions
                WHERE user_id=%s
                ORDER BY timestamp DESC LIMIT %s
            """, (user_id, limit))
        else:
            cur.execute("""
                SELECT * FROM predictions
                ORDER BY timestamp DESC LIMIT %s
            """, (limit,))
        rows = cur.fetchall()
        for r in rows:
            if r.get("timestamp"): r["timestamp"] = str(r["timestamp"])
        return rows
    except Exception:
        return []
    finally:
        cur.close(); conn.close()


# ══════════════════════════════════════════════════════════════
#  ALERTS
# ══════════════════════════════════════════════════════════════

def save_alert(alert_type, severity="info", message="",
               user_id=None, session_id=None, username="",
               detail="", value=None, threshold=None):
    if not user_id:
        print("[DB] save_alert skipped — no user_id")
        return
    try:
        conn = get_conn()
        cur  = conn.cursor()
        cur.execute("""
            INSERT INTO alerts
              (user_id, username, session_id, alert_type, severity, message)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (user_id, username, session_id, alert_type, severity, message))
        conn.commit()
        print(f"[DB] ✅ alert saved: user_id={user_id} username={username} "
              f"type={alert_type} sev={severity}")
    except Exception as e:
        print(f"[DB] save_alert: {e}")
    finally:
        cur.close(); conn.close()


def get_recent_alerts(limit=20, user_id=None, session_id=None):
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        if session_id and user_id:
            cur.execute("""
                SELECT * FROM alerts
                WHERE user_id=%s AND session_id=%s
                ORDER BY timestamp DESC LIMIT %s
            """, (user_id, session_id, limit))
        elif user_id:
            cur.execute("""
                SELECT * FROM alerts
                WHERE user_id=%s
                ORDER BY timestamp DESC LIMIT %s
            """, (user_id, limit))
        else:
            cur.execute("""
                SELECT * FROM alerts
                ORDER BY timestamp DESC LIMIT %s
            """, (limit,))
        rows = cur.fetchall()
        for r in rows:
            if r.get("timestamp"): r["timestamp"] = str(r["timestamp"])
        return rows
    except Exception:
        return []
    finally:
        cur.close(); conn.close()




# ══════════════════════════════════════════════════════════════
#  REAL ALERTS ENGINE
# ══════════════════════════════════════════════════════════════

def generate_real_alerts(user_id, session_id,
                         download_mbps, upload_mbps,
                         rssi, connected_devices,
                         predicted_mbps=None, username=""):
    """يولّد تنبيهات حقيقية بناءً على البيانات الفعلية."""
    if not user_id:
        return []

    alerts_generated = []

    # 1. سرعة تحميل منخفضة جداً
    if download_mbps is not None and download_mbps < 10:
        save_alert(
            alert_type = "LOW_SPEED_CRITICAL",
            severity   = "critical",
            message    = f"Critical: Download speed is {download_mbps:.1f} Mbps — very slow",
            user_id    = user_id,
            username   = username,
            session_id = session_id,
        )
        alerts_generated.append("LOW_SPEED_CRITICAL")
    elif download_mbps is not None and download_mbps < 25:
        save_alert(
            alert_type = "LOW_SPEED_WARNING",
            severity   = "warning",
            message    = f"Warning: Download speed is {download_mbps:.1f} Mbps — below recommended 25 Mbps",
            user_id    = user_id,
            username   = username,
            session_id = session_id,
        )
        alerts_generated.append("LOW_SPEED_WARNING")

    # 2. إشارة WiFi ضعيفة
    if rssi is not None and rssi < -80:
        save_alert(
            alert_type = "WEAK_SIGNAL_CRITICAL",
            severity   = "critical",
            message    = f"Critical: WiFi signal is {rssi} dBm — extremely weak (below -80 dBm)",
            user_id    = user_id,
            username   = username,
            session_id = session_id,
        )
        alerts_generated.append("WEAK_SIGNAL_CRITICAL")
    elif rssi is not None and rssi < -70:
        save_alert(
            alert_type = "WEAK_SIGNAL_WARNING",
            severity   = "warning",
            message    = f"Warning: WiFi signal is {rssi} dBm — weak, move closer to router",
            user_id    = user_id,
            username   = username,
            session_id = session_id,
        )
        alerts_generated.append("WEAK_SIGNAL_WARNING")

    # 3. عدد أجهزة كبير
    if connected_devices is not None and connected_devices > 20:
        save_alert(
            alert_type = "HIGH_DEVICES_CRITICAL",
            severity   = "critical",
            message    = f"Critical: {connected_devices} devices connected — severe congestion",
            user_id    = user_id,
            username   = username,
            session_id = session_id,
        )
        alerts_generated.append("HIGH_DEVICES_CRITICAL")
    elif connected_devices is not None and connected_devices > 12:
        save_alert(
            alert_type = "HIGH_DEVICES_WARNING",
            severity   = "warning",
            message    = f"Warning: {connected_devices} devices connected — monitor bandwidth usage",
            user_id    = user_id,
            username   = username,
            session_id = session_id,
        )
        alerts_generated.append("HIGH_DEVICES_WARNING")

    # 4. AI يتوقع تراجع كبير
    if predicted_mbps and download_mbps and download_mbps > 0:
        drop = (1 - predicted_mbps / download_mbps) * 100
        if drop > 40:
            save_alert(
                alert_type = "AI_SPEED_DROP",
                severity   = "warning",
                message    = f"AI predicts {drop:.0f}% speed drop: {download_mbps:.1f} → {predicted_mbps:.1f} Mbps",
                user_id    = user_id,
                username   = username,
                session_id = session_id,
            )
            alerts_generated.append("AI_SPEED_DROP")

    # 5. نسبة upload/download عالية
    if upload_mbps and download_mbps and download_mbps > 0:
        if (upload_mbps / download_mbps) > 0.9:
            save_alert(
                alert_type = "HIGH_UPLOAD_RATIO",
                severity   = "warning",
                message    = f"Upload ({upload_mbps:.1f}) nearly equals Download ({download_mbps:.1f}) — check background apps",
                user_id    = user_id,
                username   = username,
                session_id = session_id,
            )
            alerts_generated.append("HIGH_UPLOAD_RATIO")

    if alerts_generated:
        print(f"[Alerts] ✅ {len(alerts_generated)} real alerts generated for user_id={user_id} username={username}: {alerts_generated}")
    else:
        print(f"[Alerts] ✅ Network healthy — no alerts for user_id={user_id} username={username}")

    return alerts_generated

# ══════════════════════════════════════════════════════════════
#  MODEL METRICS
# ══════════════════════════════════════════════════════════════

def save_model_metrics(model_name, mae, rmse, r2, is_best=False):
    try:
        conn = get_conn()
        cur  = conn.cursor()
        if is_best:
            cur.execute("UPDATE model_metrics SET is_best=FALSE")
        cur.execute("""
            INSERT INTO model_metrics
              (model_name, mae, rmse, r2_score, is_best)
            VALUES (%s, %s, %s, %s, %s)
        """, (model_name, mae, rmse, r2, is_best))
        conn.commit()
    except Exception as e:
        print(f"[DB] save_model_metrics: {e}")
    finally:
        cur.close(); conn.close()


def get_model_metrics():
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)
        cur.execute("""
            SELECT model_name, mae, rmse, r2_score, is_best, trained_at
            FROM model_metrics
            ORDER BY trained_at DESC
        """)
        rows = cur.fetchall()
        for r in rows:
            if r.get("trained_at"): r["trained_at"] = str(r["trained_at"])
        return rows
    except Exception:
        return []
    finally:
        cur.close(); conn.close()


# ══════════════════════════════════════════════════════════════
#  ANALYTICS
# ══════════════════════════════════════════════════════════════

def get_analytics_summary(user_id):
    """ملخص إحصائي شامل للمستخدم — كل البيانات منفصلة."""
    if not user_id:
        return {"stats": {}, "alert_counts": {}, "recent": []}
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)

        # إحصائيات الشبكة من network_data
        cur.execute("""
            SELECT
                AVG(download_mbps)     AS avg_download,
                MAX(download_mbps)     AS max_download,
                MIN(download_mbps)     AS min_download,
                AVG(upload_mbps)       AS avg_upload,
                AVG(connected_devices) AS avg_devices,
                AVG(rssi)              AS avg_rssi,
                COUNT(*)               AS total_measurements,
                COUNT(DISTINCT DATE(timestamp)) AS active_days
            FROM network_data
            WHERE user_id=%s AND download_mbps > 0
        """, (user_id,))
        stats = cur.fetchone() or {}

        # إحصائيات الـ sessions
        cur.execute("""
            SELECT
                COUNT(*)         AS total_scans,
                MAX(started_at)  AS last_scan,
                SUM(total_devices) AS total_devices_seen
            FROM scan_sessions WHERE user_id=%s
        """, (user_id,))
        sess_stats = cur.fetchone() or {}
        if sess_stats.get("last_scan"):
            sess_stats["last_scan"] = str(sess_stats["last_scan"])
        stats.update(sess_stats)

        # عدد الأجهزة الفريدة
        cur.execute("""
            SELECT COUNT(DISTINCT mac_address) AS unique_devices
            FROM discovered_devices
            WHERE user_id=%s AND mac_address != '--'
        """, (user_id,))
        dev = cur.fetchone() or {}
        stats["unique_devices"] = dev.get("unique_devices", 0)

        # عدد التنبيهات
        cur.execute("""
            SELECT severity, COUNT(*) AS count
            FROM alerts WHERE user_id=%s
            GROUP BY severity
        """, (user_id,))
        alert_counts = {r["severity"]: r["count"] for r in cur.fetchall()}

        # آخر 100 prediction للـ chart
        cur.execute("""
            SELECT timestamp, current_mbps, predicted_mbps,
                   rssi, connected_devices
            FROM predictions
            WHERE user_id=%s AND current_mbps > 0
            ORDER BY timestamp DESC LIMIT 100
        """, (user_id,))
        recent = cur.fetchall()
        for r in recent:
            if r.get("timestamp"): r["timestamp"] = str(r["timestamp"])

        return {
            "stats":        stats,
            "alert_counts": alert_counts,
            "recent":       recent,
        }
    except Exception as e:
        print(f"[DB] get_analytics_summary: {e}")
        return {"stats": {}, "alert_counts": {}, "recent": []}
    finally:
        cur.close(); conn.close()


def get_user_dashboard_summary(user_id):
    """ملخص سريع للـ Dashboard."""
    if not user_id:
        return {}
    try:
        conn = get_conn()
        cur  = conn.cursor(dictionary=True)

        # آخر session
        cur.execute("""
            SELECT id AS session_id, started_at, wifi_name,
                   total_devices, avg_download, avg_upload,
                   avg_rssi, network_type
            FROM scan_sessions
            WHERE user_id=%s
            ORDER BY started_at DESC LIMIT 1
        """, (user_id,))
        last_session = cur.fetchone()
        if last_session and last_session.get("started_at"):
            last_session["started_at"] = str(last_session["started_at"])

        # إجمالي الـ scans
        cur.execute("""
            SELECT COUNT(*) AS total_scans
            FROM scan_sessions WHERE user_id=%s
        """, (user_id,))
        total = cur.fetchone() or {}

        # آخر تنبيه
        cur.execute("""
            SELECT severity, message, timestamp FROM alerts
            WHERE user_id=%s ORDER BY timestamp DESC LIMIT 1
        """, (user_id,))
        last_alert = cur.fetchone()
        if last_alert and last_alert.get("timestamp"):
            last_alert["timestamp"] = str(last_alert["timestamp"])

        return {
            "last_session": last_session,
            "total_scans":  total.get("total_scans", 0),
            "last_alert":   last_alert,
        }
    except Exception as e:
        print(f"[DB] get_user_dashboard_summary: {e}")
        return {}
    finally:
        cur.close(); conn.close()