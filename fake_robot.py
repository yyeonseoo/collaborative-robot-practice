"""로봇 없이 집에서 테스트하는 가짜 로봇 (robot.drl과 같은 프로토콜).

사용법: app.py를 켠 뒤 다른 터미널에서
    ..\.vevn\Scripts\python.exe fake_robot.py            # 모든 튜브 캡 정상
    ..\.vevn\Scripts\python.exe fake_robot.py --no-cap B3 # 접수대 B3 칸 튜브는 캡 없음

캡이 없는 칸은 로봇 위치로 추정합니다: A1 칸이 (--x0, --y0), 칸 간격 --pitch mm,
번호(1~6)는 +x 방향, 줄(A~D)은 +y 방향이라고 가정합니다.
"""

import argparse
import socket
import time

parser = argparse.ArgumentParser()
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=20000)
parser.add_argument("--speed", type=float, default=0.3, help="동작 1개당 걸리는 초")
parser.add_argument("--cap-z", type=float, default=150.0, help="정상 캡 윗면 Z")
parser.add_argument("--no-cap", nargs="*", default=[], help="캡이 없는 접수대 칸 이름 (예: A1 B3)")
parser.add_argument("--x0", type=float, default=0.0, help="A1 칸 x")
parser.add_argument("--y0", type=float, default=400.0, help="A1 칸 y")
parser.add_argument("--pitch", type=float, default=20.0, help="칸 간격 mm")
args = parser.parse_args()

pose = [0.0, 400.0, 300.0, 0.0, 180.0, 0.0]
joints = [0.0, 0.0, 90.0, 0.0, 90.0, 0.0]


def cell_at(x, y):
    """로봇 위치 → 칸 이름 (PROBE 직전 위치로 어느 칸인지 추정)"""
    col = round((x - args.x0) / args.pitch)
    row = round((y - args.y0) / args.pitch)
    return f"{chr(ord('A') + row)}{col + 1}"


def main():
    global pose, joints
    sock = socket.create_connection((args.host, args.port))
    print("[가짜 로봇] 연결됨")
    sock.sendall(b"READY\n")
    buffer = ""
    while True:
        data = sock.recv(1024)
        if not data:
            break
        buffer += data.decode()
        while "\n" in buffer:
            cmd, buffer = buffer.split("\n", 1)
            cmd = cmd.strip()
            if not cmd:
                continue
            if cmd == "end":
                return
            print("[가짜 로봇]", cmd)
            parts = cmd.split(",")
            name = parts[0]
            if name in ("MOVEJ", "MOVEL", "GRIP", "RELEASE", "JOG"):
                time.sleep(args.speed)
                if name == "MOVEL":
                    pose = [float(v) for v in parts[3:9]]
                elif name == "MOVEJ":
                    joints = [float(v) for v in parts[3:9]]
                elif name == "JOG":
                    pose = [p + float(d) for p, d in zip(pose, parts[1:4])] + pose[3:]
                reply = "OK"
            elif name == "PROBE":
                time.sleep(args.speed * 2)
                no_cap = cell_at(pose[0], pose[1]) in {c.upper() for c in args.no_cap}
                reply = f"PROBE,NONE,{args.cap_z - 30:.2f}" if no_cap else f"PROBE,{args.cap_z:.2f}"
            elif name == "POS":
                reply = "POS," + ",".join(f"{v:.2f}" for v in pose + joints)
            else:
                reply = "ERR,UNKNOWN"
            sock.sendall((reply + "\n").encode())


if __name__ == "__main__":
    main()
