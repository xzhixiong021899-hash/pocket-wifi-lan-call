"""Mu300Modem 测试：假 runner，不碰真机、不拨号。"""
import os
import tempfile
import unittest

from modem import Mu300Modem, ModemError, make_modem


class FakeRunner:
    def __init__(self):
        self.calls = []
        self.clcc = "OK"

    def __call__(self, argv, stdin=None, timeout=15):
        self.calls.append((argv, stdin))
        if argv[0] == "mu300-at":
            if argv[1] == "AT+CLCC":
                return self.clcc
            return "+CDU:1\nOK" if argv[1].startswith("ATD") else "OK"
        if argv[:2] == ["mu300-sms", "list"]:
            return "10086 【测试】短信内容\n"
        if argv[:2] == ["mu300-sms", "send"]:
            return "sent"
        return "OK"


class Mu300Test(unittest.TestCase):
    def setUp(self):
        self.fake = FakeRunner()
        self.tmp = tempfile.TemporaryDirectory()
        self.m = Mu300Modem(runner=self.fake, urc_dir=self.tmp.name)

    def test_dial_answer_hangup(self):
        self.assertEqual(self.m.dial("10086")["state"], "dialing")
        self.assertIn((["mu300-at", "ATD10086;"], None), self.fake.calls)
        self.assertEqual(self.m.answer()["state"], "in_call")
        self.assertEqual(self.m.hangup()["state"], "idle")
        cmds = [c[0][1] for c in self.fake.calls]
        self.assertIn("ATA", cmds); self.assertIn("ATH", cmds)

    def test_bad_number(self):
        with self.assertRaises(ModemError):
            self.m.dial("abc; rm -rf")

    def test_incoming_from_clcc_and_urc(self):
        self.fake.clcc = '+CLCC: 1,1,4,0,0,"13900000000",129\nOK'
        st = self.m.status()
        self.assertEqual((st["state"], st["number"]), ("ringing", "13900000000"))
        # CLCC 无通话 + URC 有 RING/CLIP
        self.m.state, self.m.current_number = "idle", None
        self.fake.clcc = "OK"
        with open(os.path.join(self.tmp.name, "stty_nr0.log"), "w") as f:
            f.write('RING\n+CLIP: "13800000000",129\n')
        st = self.m.status()
        self.assertEqual((st["state"], st["number"]), ("ringing", "13800000000"))

    def test_sms(self):
        self.assertTrue(self.m.send_sms("10086", "hello")["ok"])
        self.assertIn((["mu300-sms", "send", "--stdin", "10086"], "hello"), self.fake.calls)
        inbox = self.m.list_sms()
        self.assertEqual(inbox[0]["from"], "10086")

    def test_make_modem(self):
        self.assertEqual(make_modem("mu300").name, "mu300")
        self.assertEqual(make_modem("mock").name, "mock")


if __name__ == "__main__":
    unittest.main()
