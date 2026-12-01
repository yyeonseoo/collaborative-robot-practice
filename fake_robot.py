"""로봇 없이 집에서 테스트하는 가짜 로봇 (robot.drl과 같은 프로토콜).

사용법: app.py를 켠 뒤 다른 터미널에서
    ..\.vevn\Scripts\python.exe fake_robot.py            # 모든 튜브 캡 정상
    ..\.vevn\Scripts\python.exe fake_robot.py --no-cap 2 # 접수대 2번 칸 튜브는 캡 없음
"""

import argparse
import socket
import time

parser = argparse.ArgumentParser()
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=20000)
parser.add_argument("--speed", type=float, default=0.3, help="동작 1개당 걸리는 초")
parser.add_argument("--cap-z", type=float, default=150.0, help="정상 캡 윗면 Z")
parser.add_argument("--no-cap", type=int, nargs="*", default=[], help="캡이 없는 접수대 칸 번호(1부터)")
args = parser.parse_args()

pose = [0.0, 400.0, 300.0, 0.0, 180.0, 0.0]
joints = [0.0, 0.0, 90.0, 0.0, 90.0, 0.0]
slot_x = []   # PROBE 직전 위치로 몇 번 칸인지 추정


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
                slot = round(pose[0] / 60) + 1  # 테스트 좌표: 칸 간격 60mm, 1번 칸 x=0
                reply = f"PROBE,NONE,{args.cap_z - 30:.2f}" if slot in args.no_cap else f"PROBE,{args.cap_z:.2f}"
            elif name == "POS":
                reply = "POS," + ",".join(f"{v:.2f}" for v in pose + joints)
            else:
                reply = "ERR,UNKNOWN"
            sock.sendall((reply + "\n").encode())


if __name__ == "__main__":
    main()
