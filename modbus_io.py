"""UI 안에 내장한 Modbus TCP 서버 + 기록용 클라이언트.

Holding Register 주소 (외부 Modbus 툴로 읽을 수 있음)
  0 총 처리 수     1 EDTA 분류     2 SST 분류      3 Citrate 분류
  4 반려 수        5 응급 처리 수  6 마지막 결과(0 없음, 1 EDTA, 2 SST, 3 CIT, 4 반려)
  7 마지막 반려 사유 코드 (rules.REASON_CODE)
  8 대기 튜브 수   9 로봇 상태(0 대기, 1 작업 중, 2 손 감지 정지, 3 오류)
  10 마지막 캡 Z x10   11 마지막 채혈량 % x10
  12 사람 확인 대기 수 13 응급 전달 칸에 튜브 있음(1)
"""

import asyncio
import threading
import time

from pymodbus.client import ModbusTcpClient
from pymodbus.server import StartAsyncTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

REGISTERS = 14


class ModbusIO:
    def __init__(self, port):
        self.port = port
        self.error = None
        self.values = [0] * REGISTERS
        self.client = ModbusTcpClient("127.0.0.1", port=port, timeout=1, retries=0)
        self.lock = threading.Lock()
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        device = SimDevice(id=1, simdata=[SimData(address=0, values=[0] * REGISTERS, datatype=DataType.REGISTERS)])
        try:
            asyncio.run(StartAsyncTcpServer(context=[device], address=("0.0.0.0", self.port)))
        except Exception as error:  # 포트 사용 중 등
            self.error = f"Modbus 서버 시작 실패: {error}"

    def write(self, **changes):
        """예: write(total=3, edta=1) — 이름은 FIELDS 참고"""
        with self.lock:
            for name, value in changes.items():
                v = round(value) if value is not None else 0
                self.values[FIELDS[name]] = v & 0xFFFF
            for _ in range(2):  # 서버가 막 켜진 직후를 위해 한 번 재시도
                try:
                    if not self.client.connected:
                        self.client.connect()
                    result = self.client.write_registers(address=0, values=self.values, device_id=1)
                    if not result.isError():
                        return True
                except Exception:
                    self.client.close()
                time.sleep(0.2)
            return False


FIELDS = {"total": 0, "edta": 1, "sst": 2, "cit": 3, "reject": 4, "stat": 5,
          "last_result": 6, "last_reason": 7, "queue": 8, "robot_state": 9,
          "cap_z": 10, "fill": 11, "review": 12, "stat_waiting": 13}
