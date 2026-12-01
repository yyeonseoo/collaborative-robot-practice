"""로봇 소켓 서버. 로봇(DRL)이 클라이언트로 접속하면 명령을 보내고 응답을 기다립니다."""

import queue
import socket
import threading


class RobotError(Exception):
    pass


class RobotLink:
    def __init__(self, port, on_event=print):
        self.port = port
        self.on_event = on_event      # (종류, 메시지) 콜백: "connected"/"disconnected"/"log"
        self.conn = None
        self.replies = queue.Queue()
        self.lock = threading.Lock()
        threading.Thread(target=self._accept_loop, daemon=True).start()

    @property
    def connected(self):
        return self.conn is not None

    def _accept_loop(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("0.0.0.0", self.port))
        server.listen(1)
        while True:
            conn, addr = server.accept()
            if self.conn is not None:   # 로봇은 한 대만
                conn.close()
                continue
            self.conn = conn
            self.on_event("connected", f"로봇 연결: {addr[0]}")
            self._read_loop(conn)
            self.conn = None
            self.replies.put(None)      # 기다리던 명령을 깨움
            self.on_event("disconnected", "로봇 연결 종료")

    def _read_loop(self, conn):
        buffer = ""
        try:
            while True:
                data = conn.recv(1024)
                if not data:
                    return
                buffer += data.decode("utf-8", errors="replace")
                while "\n" in buffer:
                    line, buffer = buffer.split("\n", 1)
                    line = line.strip()
                    if line == "READY":
                        self.on_event("log", "로봇 프로그램 준비 완료")
                    elif line:
                        self.replies.put(line)
        except OSError:
            return

    def command(self, text, timeout=30):
        """명령 1개를 보내고 응답 1줄을 반환. 실패하면 RobotError."""
        with self.lock:
            if self.conn is None:
                raise RobotError("로봇이 연결되어 있지 않습니다")
            while not self.replies.empty():
                self.replies.get_nowait()
            try:
                self.conn.sendall((text + "\n").encode("utf-8"))
            except OSError as error:
                raise RobotError(f"전송 실패: {error}") from error
            try:
                reply = self.replies.get(timeout=timeout)
            except queue.Empty:
                raise RobotError(f"응답 없음({timeout}초): {text.split(',')[0]}") from None
            if reply is None:
                raise RobotError("로봇 연결이 끊어졌습니다")
            if reply.startswith("ERR"):
                raise RobotError(f"로봇 오류: {reply}")
            return reply

    # ── 편의 함수 ──
    @staticmethod
    def _nums(values):
        return ",".join(f"{v:.2f}" for v in values)

    def movej(self, joints, vel, acc):
        self.command(f"MOVEJ,{vel},{acc},{self._nums(joints)}")

    def movel(self, pose, vel, acc):
        self.command(f"MOVEL,{vel},{acc},{self._nums(pose)}")

    def grip(self):
        self.command("GRIP")

    def release(self):
        self.command("RELEASE")

    def probe(self, depth):
        """접촉한 Z 또는 None(닿지 않음)"""
        parts = self.command(f"PROBE,{depth:.1f}", timeout=60).split(",")
        return None if parts[1] == "NONE" else float(parts[1])

    def position(self):
        values = [float(v) for v in self.command("POS").split(",")[1:]]
        return {"x": values[:6], "j": values[6:12]}

    def jog(self, dx, dy, dz):
        self.command(f"JOG,{dx},{dy},{dz}")

    def close(self):
        if self.conn is not None:
            try:
                self.conn.sendall(b"end\n")
                self.conn.close()
            except OSError:
                pass
