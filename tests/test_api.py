"""零依赖测试：python3 -m unittest discover -s tests -v"""
import json
import os
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

os.environ["LAN_CALL_TOKEN"] = "test-token"
import server  # noqa: E402


def req(path, method="GET", body=None, token="test-token"):
    r = urllib.request.Request("http://127.0.0.1:18765" + path, method=method,
                                 data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json", "X-Token": token})
    try:
        with urllib.request.urlopen(r, timeout=5) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class ApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 18765), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def test_auth(self):
        self.assertEqual(req("/api/status", token="wrong")[0], 401)

    def test_dial_flow(self):
        code, r = req("/api/dial", "POST", {"number": "10086"})
        self.assertEqual((code, r["state"]), (200, "dialing"))
        code, r = req("/api/hangup", "POST", {})
        self.assertEqual(r["state"], "idle")
        code, log = req("/api/log")
        self.assertTrue(any(c["number"] == "10086" for c in log))

    def test_incoming_answer(self):
        req("/api/simulate_incoming", "POST", {"number": "13900000000"})
        code, r = req("/api/answer", "POST", {})
        self.assertEqual(r["state"], "in_call")
        req("/api/hangup", "POST", {})

    def test_sms(self):
        code, r = req("/api/sms", "POST", {"number": "10086", "text": "hello"})
        self.assertTrue(r["ok"])
        code, inbox = req("/api/sms")
        self.assertTrue(len(inbox) >= 1)

    def test_audio_not_implemented(self):
        code, r = req("/api/audio")
        self.assertEqual(code, 501)
        self.assertFalse(r["implemented"])


if __name__ == "__main__":
    unittest.main()
