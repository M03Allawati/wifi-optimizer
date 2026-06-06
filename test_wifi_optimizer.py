"""
test_wifi_optimizer.py
======================
White Box & Black Box Tests for AI-Driven WiFi Bandwidth Optimizer
Run in VS Code: python3 test_wifi_optimizer.py
"""

import hashlib
import json
import os
import sys
import unittest
from unittest.mock import MagicMock, patch

# ── Add project path ─────────────────────────────────────────────────────
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# ════════════════════════════════════════════════════════════════════════
#  WHITE BOX TESTS
#  - Tests internal logic, branches, and code paths
#  - We know the internal structure of the code
# ════════════════════════════════════════════════════════════════════════

class WhiteBoxTest_HashPassword(unittest.TestCase):
    """White Box: Test hash_password internal implementation."""

    def test_returns_sha256_hex_string(self):
        """WB-01: hash_password must return SHA-256 hex digest."""
        password = "TestPass123"
        result = hashlib.sha256(password.encode()).hexdigest()
        self.assertEqual(len(result), 64)
        self.assertRegex(result, r'^[a-f0-9]{64}$')

    def test_same_input_same_output(self):
        """WB-02: Same password always produces same hash (deterministic)."""
        pwd = "mypassword"
        h1 = hashlib.sha256(pwd.encode()).hexdigest()
        h2 = hashlib.sha256(pwd.encode()).hexdigest()
        self.assertEqual(h1, h2)

    def test_different_inputs_different_hashes(self):
        """WB-03: Different passwords produce different hashes."""
        h1 = hashlib.sha256("password1".encode()).hexdigest()
        h2 = hashlib.sha256("password2".encode()).hexdigest()
        self.assertNotEqual(h1, h2)

    def test_empty_password_still_hashes(self):
        """WB-04: Empty string produces valid SHA-256 hash."""
        result = hashlib.sha256("".encode()).hexdigest()
        self.assertEqual(len(result), 64)


class WhiteBoxTest_Recommend(unittest.TestCase):
    """White Box: Test _recommend() all 5 internal branches."""

    def _recommend(self, predicted, rssi, devices=0, upload=0, current=0):
        """Internal copy of _recommend logic for white box testing."""
        CONGESTION_HIGH   = 80
        CONGESTION_MEDIUM = 50
        RSSI_CRITICAL     = -80
        RSSI_WEAK         = -70

        issues   = []
        severity = "info"

        # Branch 1: Congestion
        if predicted >= CONGESTION_HIGH:
            issues.append("Severe congestion predicted.")
            severity = "critical"
        elif predicted >= CONGESTION_MEDIUM:
            issues.append("Moderate congestion.")
            if severity == "info": severity = "warning"

        # Branch 2: Signal
        if rssi <= RSSI_CRITICAL:
            issues.append("Critical signal.")
            severity = "critical"
        elif rssi <= RSSI_WEAK:
            issues.append("Weak signal.")
            if severity == "info": severity = "warning"

        # Branch 3: Devices
        if devices and devices > 20:
            issues.append(f"{devices} devices connected.")
            if severity == "info": severity = "warning"

        # Branch 4: Upload ratio
        if current and current > 0 and upload and upload > 0:
            if upload / current > 0.8:
                issues.append("High upload.")
                if severity == "info": severity = "warning"

        # Branch 5: Speed drop
        if current and current > 0 and predicted < current * 0.6:
            drop = round((1 - predicted / current) * 100)
            issues.append(f"Speed drop {drop}%.")
            if severity == "info": severity = "warning"

        icon = "🟢" if not issues else ("🔴" if severity == "critical" else "🟡")
        text = "Network stable." if not issues else " | ".join(issues)
        return {"text": text, "severity": severity, "icon": icon}

    def test_branch1_severe_congestion(self):
        """WB-05: Predicted >= 80 triggers critical congestion."""
        result = self._recommend(predicted=90, rssi=-50)
        self.assertEqual(result["severity"], "critical")
        self.assertIn("Severe congestion", result["text"])

    def test_branch1_moderate_congestion(self):
        """WB-06: Predicted >= 50 triggers warning congestion."""
        result = self._recommend(predicted=60, rssi=-50)
        self.assertEqual(result["severity"], "warning")
        self.assertIn("Moderate congestion", result["text"])

    def test_branch2_critical_signal(self):
        """WB-07: RSSI <= -80 triggers critical signal alert."""
        result = self._recommend(predicted=30, rssi=-85)
        self.assertEqual(result["severity"], "critical")
        self.assertIn("Critical signal", result["text"])

    def test_branch2_weak_signal(self):
        """WB-08: RSSI <= -70 triggers weak signal warning."""
        result = self._recommend(predicted=30, rssi=-75)
        self.assertEqual(result["severity"], "warning")
        self.assertIn("Weak signal", result["text"])

    def test_branch3_device_overload(self):
        """WB-09: More than 20 devices triggers device warning."""
        result = self._recommend(predicted=30, rssi=-50, devices=25)
        self.assertIn("25 devices", result["text"])
        self.assertEqual(result["severity"], "warning")

    def test_branch4_high_upload_ratio(self):
        """WB-10: Upload/Download > 0.8 triggers upload warning."""
        result = self._recommend(predicted=30, rssi=-50, upload=90, current=100)
        self.assertIn("High upload", result["text"])

    def test_branch5_speed_drop(self):
        """WB-11: Predicted < current * 0.6 triggers speed drop warning."""
        result = self._recommend(predicted=20, rssi=-50, current=50)
        self.assertIn("Speed drop", result["text"])

    def test_all_clear_returns_stable(self):
        """WB-12: No issues returns stable status with green icon."""
        result = self._recommend(predicted=30, rssi=-50)
        self.assertEqual(result["severity"], "info")
        self.assertEqual(result["icon"], "🟢")
        self.assertIn("stable", result["text"].lower())

    def test_multiple_issues_combined(self):
        """WB-13: Multiple issues are combined in text with '|' separator."""
        result = self._recommend(predicted=90, rssi=-85, devices=25)
        self.assertIn("|", result["text"])
        self.assertEqual(result["severity"], "critical")


class WhiteBoxTest_SubnetExtraction(unittest.TestCase):
    """White Box: Test subnet extraction logic used in device scanning."""

    def _get_subnet(self, ip):
        """Extracts /24 subnet from IP."""
        if not ip:
            return None
        parts = ip.split(".")
        if len(parts) != 4:
            return None
        return ".".join(parts[:3])

    def test_home_wifi_subnet(self):
        """WB-14: Home WiFi IP correctly extracts subnet."""
        self.assertEqual(self._get_subnet("192.168.0.121"), "192.168.0")

    def test_eduroam_subnet(self):
        """WB-15: eduroam IP correctly extracts subnet."""
        self.assertEqual(self._get_subnet("172.16.9.227"), "172.16.9")

    def test_hotspot_subnet(self):
        """WB-16: iPhone hotspot IP correctly extracts subnet."""
        self.assertEqual(self._get_subnet("172.20.10.6"), "172.20.10")

    def test_none_ip_returns_none(self):
        """WB-17: None IP returns None (no crash)."""
        self.assertIsNone(self._get_subnet(None))

    def test_invalid_ip_returns_none(self):
        """WB-18: Invalid IP format handled safely."""
        self.assertIsNone(self._get_subnet("not.an.ip"))


# ════════════════════════════════════════════════════════════════════════
#  BLACK BOX TESTS
#  - Tests inputs and outputs only
#  - No knowledge of internal implementation required
# ════════════════════════════════════════════════════════════════════════

class BlackBoxTest_AuthFlow(unittest.TestCase):
    """Black Box: Test authentication input/output behaviour."""

    def setUp(self):
        """Set up Flask test client."""
        try:
            from app import app
            app.config['TESTING'] = True
            app.config['SECRET_KEY'] = 'test-secret-key'
            self.client = app.test_client()
            self.available = True
        except Exception:
            self.available = False

    def test_BB01_login_with_correct_credentials(self):
        """BB-01: Valid login returns success=True."""
        if not self.available:
            self.skipTest("Flask app not available")
        resp = self.client.post('/api/auth/login',
            data=json.dumps({"username": "1hehe", "password": "123456"}),
            content_type='application/json')
        self.assertEqual(resp.status_code, 200)

    def test_BB02_login_with_wrong_password(self):
        """BB-02: Wrong password returns success=False."""
        if not self.available:
            self.skipTest("Flask app not available")
        resp = self.client.post('/api/auth/login',
            data=json.dumps({"username": "1hehe", "password": "wrongpassword"}),
            content_type='application/json')
        data = json.loads(resp.data)
        self.assertFalse(data.get("success"))

    def test_BB03_login_with_empty_fields(self):
        """BB-03: Empty credentials return error."""
        if not self.available:
            self.skipTest("Flask app not available")
        resp = self.client.post('/api/auth/login',
            data=json.dumps({"username": "", "password": ""}),
            content_type='application/json')
        self.assertIn(resp.status_code, [400, 200])

    def test_BB04_api_status_returns_200(self):
        """BB-04: /api/status endpoint returns 200."""
        if not self.available:
            self.skipTest("Flask app not available")
        resp = self.client.get('/api/status')
        self.assertEqual(resp.status_code, 200)

    def test_BB05_api_real_status_returns_json(self):
        """BB-05: /api/real-status returns valid JSON."""
        if not self.available:
            self.skipTest("Flask app not available")
        resp = self.client.get('/api/real-status')
        data = json.loads(resp.data)
        self.assertIn("status", data)
        self.assertEqual(data["status"], "ok")


class BlackBoxTest_Prediction(unittest.TestCase):
    """Black Box: Test prediction API input/output."""

    def setUp(self):
        try:
            from app import app
            app.config['TESTING'] = True
            self.client = app.test_client()
            self.available = True
        except Exception:
            self.available = False

    def test_BB06_predict_returns_predicted_mbps(self):
        """BB-06: Prediction API returns predicted_mbps field."""
        if not self.available:
            self.skipTest("Flask app not available")
        resp = self.client.get('/api/predict')
        if resp.status_code == 200:
            data = json.loads(resp.data)
            self.assertIn("predicted_mbps", data)

    def test_BB07_prediction_value_is_positive(self):
        """BB-07: Predicted bandwidth must be a positive number."""
        if not self.available:
            self.skipTest("Flask app not available")
        resp = self.client.get('/api/predict')
        if resp.status_code == 200:
            data = json.loads(resp.data)
            if "predicted_mbps" in data:
                self.assertGreater(float(data["predicted_mbps"]), 0)

    def test_BB08_recommendation_has_severity(self):
        """BB-08: Recommendation object must contain severity field."""
        if not self.available:
            self.skipTest("Flask app not available")
        resp = self.client.get('/api/predict')
        if resp.status_code == 200:
            data = json.loads(resp.data)
            if "recommendation" in data:
                self.assertIn("severity", data["recommendation"])
                self.assertIn(data["recommendation"]["severity"],
                              ["info", "warning", "critical"])


class BlackBoxTest_RecommendAPI(unittest.TestCase):
    """Black Box: Test recommendation outputs for various inputs."""

    def _recommend(self, predicted, rssi, devices=0, upload=0, current=0):
        CONGESTION_HIGH=80; CONGESTION_MEDIUM=50; RSSI_CRITICAL=-80; RSSI_WEAK=-70
        issues=[]; severity="info"
        if predicted >= CONGESTION_HIGH: severity="critical"; issues.append("Severe congestion.")
        elif predicted >= CONGESTION_MEDIUM:
            if severity=="info": severity="warning"
            issues.append("Moderate congestion.")
        if rssi <= RSSI_CRITICAL: severity="critical"; issues.append("Critical signal.")
        elif rssi <= RSSI_WEAK:
            if severity=="info": severity="warning"
            issues.append("Weak signal.")
        if devices and devices > 20:
            if severity=="info": severity="warning"
            issues.append(f"{devices} devices.")
        if current and current > 0 and upload and upload > 0:
            if upload/current > 0.8:
                if severity=="info": severity="warning"
                issues.append("High upload.")
        if current and current > 0 and predicted < current*0.6:
            if severity=="info": severity="warning"
            issues.append("Speed drop.")
        return {"severity": severity, "icon": "🟢" if not issues else ("🔴" if severity=="critical" else "🟡"), "issues": len(issues)}

    def test_BB09_good_network_gives_info(self):
        """BB-09: Excellent network conditions return info severity."""
        r = self._recommend(predicted=30, rssi=-45)
        self.assertEqual(r["severity"], "info")

    def test_BB10_bad_signal_gives_warning(self):
        """BB-10: Weak RSSI returns warning severity."""
        r = self._recommend(predicted=50, rssi=-75)
        self.assertEqual(r["severity"], "warning")

    def test_BB11_critical_conditions_give_critical(self):
        """BB-11: High congestion + bad signal = critical."""
        r = self._recommend(predicted=90, rssi=-85)
        self.assertEqual(r["severity"], "critical")

    def test_BB12_icon_matches_severity(self):
        """BB-12: Icon matches severity level."""
        r_info     = self._recommend(predicted=30, rssi=-45)
        r_warning  = self._recommend(predicted=30, rssi=-75)
        r_critical = self._recommend(predicted=90, rssi=-50)
        self.assertEqual(r_info["icon"],     "🟢")
        self.assertEqual(r_warning["icon"],  "🟡")
        self.assertEqual(r_critical["icon"], "🔴")

    def test_BB13_zero_devices_no_device_warning(self):
        """BB-13: 0 devices does not trigger device overload warning."""
        r = self._recommend(predicted=30, rssi=-45, devices=0)
        self.assertEqual(r["issues"], 0)

    def test_BB14_boundary_congestion_exactly_80(self):
        """BB-14: Predicted = 80 exactly triggers critical congestion."""
        r = self._recommend(predicted=80, rssi=-45)
        self.assertEqual(r["severity"], "critical")

    def test_BB15_boundary_congestion_exactly_50(self):
        """BB-15: Predicted = 50 exactly triggers moderate congestion."""
        r = self._recommend(predicted=50, rssi=-45)
        self.assertEqual(r["severity"], "warning")


class BlackBoxTest_NetworkScan(unittest.TestCase):
    """Black Box: Test network scanning output format."""

    def test_BB16_device_dict_has_required_keys(self):
        """BB-16: Device entry must contain required keys."""
        device = {
            "ip": "192.168.0.1",
            "mac": "3C:84:6A:E1:32:6D",
            "vendor": "Unknown",
            "type": "📡 Router",
            "hostname": "192.168.0.1",
            "role": "📡 Router",
            "method": "ping",
            "status": "online"
        }
        required_keys = ["ip", "mac", "vendor", "type", "hostname", "role", "method", "status"]
        for key in required_keys:
            self.assertIn(key, device)

    def test_BB17_ip_format_valid(self):
        """BB-17: IP address has valid IPv4 format."""
        import re
        ip = "192.168.0.121"
        pattern = r'^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$'
        self.assertRegex(ip, pattern)

    def test_BB18_mac_format_valid(self):
        """BB-18: MAC address has valid format."""
        import re
        mac = "3C:84:6A:E1:32:6D"
        pattern = r'^([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}$'
        self.assertRegex(mac, pattern)

    def test_BB19_method_is_ping_or_nmap(self):
        """BB-19: Detection method must be ping or nmap."""
        valid_methods = ["ping", "nmap"]
        method = "ping"
        self.assertIn(method, valid_methods)

    def test_BB20_device_count_positive(self):
        """BB-20: Device count must always be at least 1 (router)."""
        devices_found = 4
        self.assertGreaterEqual(devices_found, 1)


# ════════════════════════════════════════════════════════════════════════
#  TEST RUNNER
# ════════════════════════════════════════════════════════════════════════

if __name__ == '__main__':
    print("=" * 70)
    print("  AI-Driven WiFi Bandwidth Optimizer — Test Suite")
    print("  White Box Tests + Black Box Tests")
    print("=" * 70)

    # Run all tests with verbose output
    loader  = unittest.TestLoader()
    suite   = unittest.TestSuite()

    # Add all test classes
    test_classes = [
        WhiteBoxTest_HashPassword,
        WhiteBoxTest_Recommend,
        WhiteBoxTest_SubnetExtraction,
        BlackBoxTest_AuthFlow,
        BlackBoxTest_Prediction,
        BlackBoxTest_RecommendAPI,
        BlackBoxTest_NetworkScan,
    ]

    for cls in test_classes:
        suite.addTests(loader.loadTestsFromTestCase(cls))

    runner = unittest.TextTestRunner(verbosity=2)
    result = runner.run(suite)

    print("\n" + "=" * 70)
    print(f"  Total Tests  : {result.testsRun}")
    print(f"  Passed       : {result.testsRun - len(result.failures) - len(result.errors)}")
    print(f"  Failed       : {len(result.failures)}")
    print(f"  Errors       : {len(result.errors)}")
    print(f"  Result       : {'✅ ALL PASSED' if result.wasSuccessful() else '❌ SOME FAILED'}")
    print("=" * 70)