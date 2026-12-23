"""调制解调器抽象层：mock 模拟 + AT 指令串口两种实现。

真机模式通过 AT 指令控制 SIM 卡通话/短信：
  ATD<number>;  拨号    ATA  接听    ATH  挂断
  AT+CMGF=1     短信文本模式
  AT+CMGS="n"   发短信（随后发送正文 + Ctrl-Z）
  AT+CMGL="ALL" 读短信列表
pyserial 为可选依赖：没装时导入不报错，真机模式启动时才提示。
"""
import threading
import time


class ModemError(Exception):
    pass


class MockModem:
    """模拟调制解调器：不连真机，演示/测试用。"""

    name = "mock"

    def __init__(self):
        self.state = "idle"  # idle | dialing | ringing | in_call
        self.current_number = None
        self._lock = threading.Lock()
        self._timer = None
        self.sms_inbox = [
            {"from": "10086", "text": "【模拟短信】欢迎使用随身WiFi局域网电话原型", "time": time.time()},
        ]

    def _set(self, state):
        with self._lock:
            self.state = state

    def dial(self, number):
        with self._lock:
            if self.state != "idle":
                raise ModemError(f"当前状态 {self.state}，不能拨号")
            self.state = "dialing"
            self.current_number = number
        # 模拟 2 秒后对方接听
        self._timer = threading.Timer(2.0, lambda: self._set("in_call") if self.state == "dialing" else None)
        self._timer.daemon = True
        self._timer.start()
        return {"ok": True, "state": self.state, "number": number}

    def simulate_incoming(self, number="13800000000"):
        with self._lock:
            if self.state != "idle":
                raise ModemError("忙线中")
            self.state = "ringing"
            self.current_number = number
        return {"ok": True, "state": self.state, "number": number}

    def answer(self):
        with self._lock:
            if self.state != "ringing":
                raise ModemError("没有来电可接听")
            self.state = "in_call"
        return {"ok": True, "state": self.state}

    def hangup(self):
        if self._timer:
            self._timer.cancel()
        with self._lock:
            prev, self.state, self.current_number = self.state, "idle", None
        return {"ok": True, "state": "idle", "was": prev}

    def send_sms(self, number, text):
        return {"ok": True, "to": number, "text": text, "note": "mock 模式未真发"}

    def list_sms(self):
        return list(self.sms_inbox)

    def status(self):
        return {"modem": self.name, "state": self.state, "number": self.current_number,
                "signal": "模拟 -75 dBm", "operator": "模拟运营商"}


class ATModem:
    """AT 指令串口调制解调器（真机）。需要 pyserial：pip install pyserial"""

    name = "at"

    def __init__(self, port="/dev/ttyUSB2", baudrate=115200):
        try:
            import serial  # pyserial，可选依赖
        except ImportError as e:
            raise ModemError("真机模式需要 pyserial：pip install pyserial") from e
        self.ser = serial.Serial(port, baudrate, timeout=2)
        self.state = "idle"
        self.current_number = None
        self._lock = threading.Lock()
        self.cmd("AT")            # 探活
        self.cmd("AT+CMGF=1")     # 短信文本模式
        self.cmd("AT+CLIP=1")     # 来电显示

    def cmd(self, at, wait=1.0):
        with self._lock:
            self.ser.reset_input_buffer()
            self.ser.write((at + "\r\n").encode())
            time.sleep(wait)
            return self.ser.read_all().decode(errors="ignore")

    def dial(self, number):
        resp = self.cmd(f"ATD{number};", wait=2)
        if "ERROR" in resp:
            raise ModemError(f"拨号失败：{resp.strip()}")
        self.state, self.current_number = "dialing", number
        return {"ok": True, "state": self.state, "number": number}

    def answer(self):
        resp = self.cmd("ATA", wait=2)
        if "ERROR" in resp:
            raise ModemError(f"接听失败：{resp.strip()}")
        self.state = "in_call"
        return {"ok": True, "state": self.state}

    def hangup(self):
        self.cmd("ATH")
        prev, self.state, self.current_number = self.state, "idle", None
        return {"ok": True, "state": "idle", "was": prev}

    def send_sms(self, number, text):
        with self._lock:
            self.ser.write(f'AT+CMGS="{number}"\r\n'.encode())
            time.sleep(0.5)
            self.ser.write(text.encode() + b"\x1a")  # Ctrl-Z 发送
            time.sleep(2)
            resp = self.ser.read_all().decode(errors="ignore")
        if "ERROR" in resp:
            raise ModemError(f"短信发送失败：{resp.strip()}")
        return {"ok": True, "to": number, "text": text}

    def list_sms(self):
        raw = self.cmd('AT+CMGL="ALL"', wait=2)
        msgs, lines = [], raw.splitlines()
        for i, line in enumerate(lines):
            if line.startswith("+CMGL:"):
                parts = [p.strip(' "') for p in line.split(",")]
                text = lines[i + 1] if i + 1 < len(lines) else ""
                msgs.append({"from": parts[2] if len(parts) > 2 else "?", "text": text})
        return msgs

    def status(self):
        csq = self.cmd("AT+CSQ", wait=0.5)
        cops = self.cmd("AT+COPS?", wait=0.5)
        return {"modem": self.name, "state": self.state, "number": self.current_number,
                "signal_raw": csq.strip(), "operator_raw": cops.strip()}


def make_modem(mode="mock", port="/dev/ttyUSB2"):
    if mode == "at":
        return ATModem(port=port)
    return MockModem()
