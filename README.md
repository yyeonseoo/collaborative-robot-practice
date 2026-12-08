# PreLab QC — 검체 접수 자동 검수 협동로봇 스테이션

> 대학병원 진단검사의학과의 **검체 접수 구간**에서, 사람 옆에서 모든 채혈 튜브를 같은 기준으로 1차 검수하는 협동로봇 셀입니다.
> 빠르게 처리하는 로봇이 아닙니다. 검사실 직원이 놓치기 쉬운 **잘못된 튜브를 분석기에 들어가기 전에 걸러내는** 로봇입니다.

![대시보드](screenshots/dashboard.png)

▶ [시뮬레이션 영상 (37초)](screenshots/simulation.mp4)
가짜 로봇과 합성 카메라로 튜브 7개를 처리하는 실제 UI 녹화입니다. 응급 우선 처리, 튜브 오선택, 캡 없음, 채혈량 부족, 라벨 없음 반려가 나옵니다.

---

## 1. 문제 정의

### 1-1. 검사 결과가 늦는 이유는 대부분 분석기 *앞*에 있다
- 서울아산병원 외래 화학검사의 평균 TAT는 43.6분입니다. 그중 **68%(29.7분)가 분석기에 들어가기 전 단계**에서 쓰였습니다. 60~90분씩 지연된 검체는 분석 전 단계가 13.5분 더 길었습니다. (Chung et al., 2009)
  - TAT(Turnaround Time): 검사를 의뢰한 뒤 결과가 보고되기까지 걸리는 시간
- 미국 대학병원 검사실에서는 **검체 접수에만 평균 1시간 가까이** 걸렸습니다. 새벽 채혈 시간대(오전 6~7시)에는 응급(STAT) 검체가 일반 검체와 섞여 처리 시간 차이가 21분까지 벌어졌습니다. (Meyer et al., 2012)
- 삼성서울병원은 응급 검체의 **운반·접수 단계만 개선**했습니다. 그 결과 평균 TAT가 91분에서 32분으로 줄었고, 1시간 내 보고율이 74.7%에서 96.7%로 올랐습니다. (유화종 외, 2008)

### 1-2. 오류도 분석기 *앞*에서 생긴다
- 검사실 오류의 **46~68%가 분석 전 단계**(채혈, 라벨, 튜브 선택, 접수)에서 발생합니다. (Plebani, 2006)
- 미국 검사실 147곳의 라벨 330만 건을 조사한 결과, 라벨 오류는 1,000건당 약 0.9건이었습니다. (Wagar et al., 2008) 환자 식별 오류 약 18건 중 1건은 실제 환자 위해로 이어졌습니다. (Valenstein et al., 2006)

### 1-3. 잘못된 검체는 늦게 발견될수록 비싸다
- 응급실에서 부적합(용혈) 검체가 나온 환자는 **평균 62분 더** 응급실에 머물렀습니다. (Phelan et al., 2020)
- 응급실 체류시간은 평균 TAT보다 **TAT 이상치(유난히 늦은 검체)의 비율**과 더 강하게 연관됩니다(R² 0.75 vs 0.66). (Holland et al., 2005)
- 따라서 목표는 평균 속도가 아닙니다. **응급 검체가 묻히는 것**과 **부적합 검체가 늦게 발견되는 것** 같은 이상치를 줄이는 것입니다.

### 1-4. 대학병원은 자동화되어 있어도, 접수 구간에는 사람이 남는다
- 국내 상급종합병원의 **77%(47곳 중 36곳)**가 검사 자동화 라인(TLA)을 운영합니다. 그러나 3차 병원은 튜브 종류와 채혈 관행이 다양해 **튜브 분류 자동화가 특히 어렵습니다.** 소아 튜브나 특수 취급 튜브는 자동화 장비에서 잘 처리되지 않습니다. (Nam & Park, 2025)
- 세브란스병원은 TLA 도입 후 수작업 터치가 77.6% 줄었습니다. 하지만 분석 전 단계의 수작업은 21.0에서 8.0으로 **줄었을 뿐 남아 있습니다.** (Kim et al., 2022)
- 자동화 검사실에서도 불규칙 검체, 예외 처리, 라인 구조 밖의 작업은 여전히 사람이 합니다. (Mukherjee et al., 2026) 고도로 자동화된 미국 대형 검사기관에서도 검체의 15~18%는 사람이 직접 관리했습니다. (ARUP, 2017)
- 이 남은 작업은 **반복적이고 감염 위험이 있는 손작업**입니다. 스웨덴 Karolinska 병원은 같은 동작을 몇 시간씩 반복하던 직원의 손목·어깨 통증 때문에 협동로봇을 도입했습니다. 사람이 손으로 함께 다루는 작업은 검사실 오염 전파의 주요 지점으로 확인되었습니다. (Clin Chem, 2020)

### ▶ 문제 정의
> **대학병원 검사실은 분석은 자동화되었지만, 그 앞의 접수 구간은 여전히 사람의 눈과 손에 의존한다.**
> 이 구간에서 생기는 세 가지가 결과 지연과 재채혈의 원인이 된다.
> 1. 응급 검체가 일반 검체에 묻힌다.
> 2. 라벨 누락, 튜브 오선택, 채혈량 부족이 늦게 발견된다.
> 3. 직원의 반복 손작업 부담이 크다.

---

## 2. 왜 고속 로봇이 아니라 협동로봇인가

**먼저 인정합니다: 협동로봇은 느립니다.** 협동로봇 분류기는 시간당 450개로, 전용 분류기(시간당 1,200개)보다 2.7배 느리고 숙련된 사람보다도 느립니다. (Komarov et al., 2026) 그래서 이 프로젝트는 처리량으로 경쟁하지 않습니다.

| | 고속 분류기·TLA | 사람 | **협동로봇 (이 프로젝트)** |
|---|---|---|---|
| 처리 속도 | 매우 빠름 | 빠름 | 느림 |
| 비용 | 분류기 1대 $209k~376k | 인건비 | **로봇 1대 약 $43k** (Komarov et al., 2026) |
| 설치 | 넓은 공간, 펜스·전용 라인 | — | **펜스 없이 기존 작업대에** |
| 예외·비정형 튜브 | 처리 못 함 → 사람에게 | 판단 가능 | 1차 검수 후 사람에게 넘김 |
| 검수 일관성 | 높음 | 피로·시간대에 따라 흔들림 | **모든 튜브에 같은 기준** |
| 기록 | 시스템 로그 | 수기·누락 가능 | **모든 판정을 자동 기록** |

**협동로봇이어야 하는 이유**
1. **사람과 같은 작업대를 쓴다.** 접수대는 직원이 계속 튜브를 올리는 공간입니다. 덴마크 Gentofte 병원은 검체가 들어오는 자리에 펜스를 세울 공간이 없어서 협동로봇을 골랐습니다. 그 로봇은 바코드를 읽고 캡 색으로 튜브를 분류하는데, 이 프로젝트와 거의 같은 작업입니다. (Universal Robots 사례)
2. **TLA를 대체하지 않고, TLA 앞단을 보완한다.** TLA는 대형 병원에서 4.75년이면 투자비를 회수할 만큼 경제적입니다. (Kim et al., 2022) 이 로봇은 TLA가 받지 못하는 접수·예외 구간을 맡습니다. 협동로봇을 "TLA와 수작업 사이의 중간 해법"으로 보는 논문도 있습니다. (Komarov et al., 2026)
3. **로봇은 반복 검수를 하고, 사람은 판단한다.** 병원 약국의 "로봇 조제 → 약사 최종 확인"처럼 사람의 감독과 추적성을 유지하는 하이브리드 구조입니다. (Mukherjee et al., 2026)
4. **직원을 반복·감염 위험 작업에서 덜어 준다.** 사람의 일자리를 대체하는 것이 목적이 아닙니다. 반복 손작업과 튜브 직접 접촉을 줄이는 것이 목적입니다.

### 2-1. 협업 설계 원칙과 근거
| 설계 원칙 | 근거 |
|---|---|
| **반복 검사는 로봇, 최종 판단은 사람.** 기능별로 자동화 수준을 다르게 둡니다. 정보 수집·분석과 정상 튜브 분류는 자동이고, 이상 튜브의 최종 결정은 사람이 합니다. | 자동화를 정보 획득·분석·결정·실행 4단계로 나누고, 단계마다 자동화 수준을 따로 정하는 모델 (Parasuraman et al., 2000) |
| **플래그가 붙은 것만 사람이 검토한다.** | 대학병원 검사실은 이미 "정상 결과는 자동 통과, 플래그가 붙은 결과만 사람이 검토"하는 자동검증 방식으로 운영되며, 자동검증률이 40%에서 99.5%로 올랐습니다. (Krasowski et al., 2014) |
| **판정 근거를 함께 보여 주고 책임은 사람에게 둔다.** 측정값과 사진을 같이 제시합니다. | 의료 의사결정 지원에서 시스템 조언이 틀렸을 때 잘못된 결정 위험이 26% 증가했습니다(자동화 편향). 사용자의 결정 책임을 높이면 이 편향이 완화됩니다. (Goddard et al., 2012) |
| **사람이 있으면 전부 멈추지 않고 피해 간다.** | 사람의 작업 영역을 피해 움직이는 로봇은 로봇 대기시간이 17.3% 줄고, 이격거리가 15.1% 늘었으며, 사람이 더 안전하다고 느꼈습니다. (Lasota & Shah, 2015) 작업공간을 동적으로 나눠 공유하면 로봇 대기시간이 57~64% 줄었습니다. (Hietanen et al., 2020) |
| **카메라 손 감지는 안전 기능이 아니라 보조 기능이다.** | 비전 기반 안전 시스템은 저렴하고 유연하지만 아직 안전 인증과 표준화가 부족합니다. (Halme et al., 2018) 안전은 협동로봇 자체의 힘·속도 제한 기능으로 확보합니다. |

> 위 생산성 수치는 조립 작업 실험 결과이므로, 검체 처리에 그대로 적용된다고 단정하지 않습니다. 시연에서 로봇의 정지 횟수와 대기시간을 측정해 직접 확인할 계획입니다.

**구현된 협업 동작**
- **확인 대기 바구니**: 로봇은 이상 튜브를 버리지 않고 사람 바로 앞 바구니에 둡니다. 최종 결정은 사람이 대시보드에서 [재채혈 요청 / 재라벨·재투입 / 정상 처리] 버튼으로 합니다. 결정은 `decisions.csv`와 오더 상태에 기록됩니다.
- **칸별 회피**: 손이 보이는 칸과 그 양옆 칸만 피하고, 다른 칸 작업은 계속합니다. 내려가기 직전에 그 칸에 손이 있으면 위에서 기다리고, 10초가 넘으면 그 칸은 나중에 처리합니다.
- **응급 전달 칸**: 응급 검체가 검수를 통과하면 거치대 대신 사람 앞 전달 칸에 꽂고 알림을 띄웁니다. 사람이 '가져감'을 누르면 다음 응급 검체를 받을 수 있습니다. 전달 칸이 차 있으면 일반 거치대로 보냅니다.

---

## 3. 시스템이 하는 일

```
[사람] 접수대에 아무 때나 튜브를 올림
   ↓  접수대 카메라: 칸별 캡 색 감지(학습한 색이 있는 칸만 집음) · 바코드 미리 읽기(응급 확인) · 손 감지
처리 순서 결정: 응급(STAT) 먼저 → 먼저 들어온 순 (손이 있는 칸은 잠시 건너뜀)
① 캡 검사    순응제어로 캡 윗면을 눌러 높이 측정 → 캡 없음·덜 닫힘 검출
② 집기       그리퍼로 튜브 몸통을 잡음
③ 검수       부스 카메라: 바코드 판독 · 캡 색(초록/노랑/파랑) · 채혈량
              → 가상 병원 전산(LIS) 오더와 대조
④ 분류       통과            → 종류별 거치대 (EDTA / SST / Citrate)
              응급 + 통과     → 응급 전달 칸 + 알림 → [사람] 바로 분석기로
              이상            → 확인 대기 바구니 → [사람] 재채혈 / 재투입 / 정상 처리
기록         history.csv · decisions.csv · Modbus 레지스터 · 대시보드
```

### 판정 규칙 ([rules.py](rules.py))
| 순서 | 검사 | 반려 사유 |
|---|---|---|
| 1 | 바코드가 있고 읽히는가 | 라벨 누락/판독 불가 |
| 2 | 오더가 존재하는가 | 오더 없음 |
| 3 | 캡 높이가 기준과 맞는가 | 캡 없음/체결 불량 |
| 4 | 캡 색을 인식했는가 | 튜브 종류 판별 불가 |
| 5 | 캡 색 = 오더 검사에 필요한 튜브인가 | **튜브 오선택** (예: 응고검사인데 초록 캡) |
| 6 | Citrate 튜브가 90% 이상 찼는가 | 채혈량 부족 (혈액:항응고제 = 9:1 유지) |

### 화면
| 대시보드 | 오더·라벨 | 처리 이력 | 현장 셋업 |
|---|---|---|---|
| ![](screenshots/dashboard.png) | ![](screenshots/orders.png) | ![](screenshots/history.png) | ![](screenshots/setup_teach.png) |

---

## 4. 구조와 통신 흐름

```mermaid
flowchart LR
    subgraph PC["노트북 (app.py)"]
        UI["PyQt6 대시보드"]
        CTRL["controller<br/>스케줄러·시퀀스"]
        VIS["vision<br/>바코드·캡 색·채혈량·손"]
        RULE["rules<br/>판정 규칙"]
        LIS[("orders.csv<br/>가상 LIS")]
        MB["내장 Modbus 서버<br/>:502"]
    end
    CAM1["접수대 웹캠"] --> VIS
    CAM2["검수 부스 웹캠"] --> VIS
    VIS --> CTRL
    LIS --> RULE --> CTRL
    CTRL -->|"TCP :20000<br/>MOVEJ·MOVEL·GRIP·PROBE·POS"| ROBOT["두산 협동로봇<br/>robot.drl"]
    ROBOT -->|"OK · PROBE,z · POS,..."| CTRL
    CTRL --> MB
    CTRL --> UI
```

- **로봇 프로그램에는 좌표가 없습니다.** PC가 명령마다 좌표를 보내고, 로봇은 실행만 합니다. 현장에서 좌표를 다시 따도 로봇 코드는 고치지 않습니다.
- Modbus 레지스터 표는 [modbus_io.py](modbus_io.py) 맨 위에 있습니다. 총 처리 수, 종류별 분류 수, 사람 확인 요청 수, 응급 수, 마지막 결과와 사유, 대기 수, 로봇 상태, 캡 Z, 채혈량, 확인 대기 수, 응급 전달 칸 상태.

---

## 5. 실행

```
실행.bat 더블클릭
(또는) ..\.vevn\Scripts\python.exe app.py
```
- 필요한 패키지: `PyQt6 pymodbus==3.13.1 opencv-python numpy pillow mediapipe`
- 로봇 없이 테스트: 앱을 켠 뒤 `python fake_robot.py`
- 자동 검사: `python test_core.py`

## 6. 배치와 현장 2시간 체크리스트

### 책상 배치 (로봇이 위쪽 가운데, 사람은 아래쪽)
```
 ┌──────────────────[ 로봇 ]──────────────────┐
 │  분류 랙                        흰 배경판    │
 │  초록 줄 ○ ○ ○ ○                  ▮          │
 │  노랑 줄 ○ ○ ○ ○              ● 검수 지점    │
 │  파랑 줄 ○ ○ ○ ○                  ▲          │
 │                               웹캠 1 (거치대) │
 │      검정 배경판 (낮게)                       │
 │      접수 홀판 6×4 (A1~D6)                    │
 │            응급 칸                            │
 │                         확인 바구니           │
 │  웹캠 2 (상자 위)                             │
 └─────────────────[ 사람 ]────────────────────┘
```
| 물건 | 쓰임 |
|---|---|
| 24홀 홀판 (6×4) | 접수대. 칸 이름은 줄 A~D, 번호 1~6 (A1~D6). 24칸 모두 위치·캡 색을 인식하고 로봇 좌표를 계산함. 로봇이 집는 칸은 설정의 '집는 칸 간격'으로 정함 (기본 2: 1·3·5번 구멍) |
| 코니컬 랙 | 분류 랙. 첫 줄 초록, 둘째 줄 노랑, 셋째 줄 파랑 |
| 바구니 | 확인 바구니. 문제 있는 튜브를 사람이 보고 판단하는 곳 |
| 웹캠 1 (거치대) | 검수 지점(로봇이 튜브를 들고 멈추는 공중 위치)을 정면 수평으로 봄. 뒤에 흰 배경판 |
| 웹캠 2 (상자 위) | 홀판을 **거의 위에서** 내려다봄. 앞줄 튜브에 뒷줄 캡이 가리지 않아야 함. 칸마다 튜브 유무, 캡 색, 손 위치 확인 (바코드 미리 읽기는 라벨이 보일 때만) |

### 튜브 준비
- 14ml 둥근 바닥 시험관 (몸통 17mm, 캡 19mm, 높이 98mm)
- 바코드 라벨: 튜브 길이 방향(세로)으로, 캡 바로 아래부터. 인쇄는 `labels_demo.pdf`를 실제 크기(100%)로
- 색 스티커: **캡을 닫은 뒤 캡 옆면**, 바코드 바로 위에 (초록, 노랑, 파랑)
- 홀판에 꽂을 때 바코드가 **웹캠 2 쪽**을 보게

### 웹캠 연결
- 노트북 USB에 두 대를 꽂고, 현장 셋업 > 연결 > 카메라에서 번호 입력 후 적용 (내장 카메라가 보통 0번이라 웹캠은 1, 2번)
- 화면이 바뀌어 나오면 '서로 바꾸기'. 안 나오면 웹캠을 쓰는 다른 프로그램을 끄고 번호를 바꿔 봄

### 시간표
| 시간 | 할 일 |
|---|---|
| 0:00–0:15 | 배치, 웹캠 연결, 화면의 노트북 IP를 `robot.drl`의 `PC_IP`에 입력, 로봇 실행, "연결됨" 확인 |
| 0:15–0:50 | 티칭 10곳 저장, 테스트 버튼으로 칸마다 확인, 정상 튜브로 '캡 기준 측정' |
| 0:50–1:20 | 비전 보정: 네 모서리 칸(A1·A6·D6·D1)에 튜브를 꽂고 '화면 클릭으로 맞추기'로 캡 중심 4곳 클릭 (캡 높이 기준이라 구멍이 아니라 캡을 찍음), 초록·노랑·파랑 학습(부스 화면과 접수대 화면 각각) |
| 1:20–2:00 | 자동 운전, 시나리오 녹화, 튜브 1개 처리 시간 기록 |

### 티칭 10곳 (저장 버튼을 누르면 posx와 posj가 함께 저장됨)
1. 대기 위치
2. 접수 A1 칸 (튜브를 끝까지 꽂은 상태에서 캡 바로 아래를 잡는 높이)
3. 접수 A6 칸 (A줄 끝, 같은 높이)
4. 접수 D1 칸 (마지막 줄 첫 칸, 같은 높이) → 나머지 21칸은 자동 계산
5. 검수 부스 (튜브를 들고 바코드와 스티커가 웹캠 1을 보게 손목을 돌린 자세)
6. 랙 초록 줄 첫 칸 (꽂힌 높이)
7. 랙 초록 줄 끝 칸
8. 랙 파랑 줄 첫 칸 (노랑 줄은 가운데로 자동 계산)
9. 확인 바구니 위 (놓는 높이)
10. 응급 전달 칸 (선택)

티칭 탭 테스트에서 칸 이름(A1~D6)을 골라 '위치로'를 누르면 계산된 좌표가 로그에 찍히고 그 칸으로 이동합니다. 대시보드 대기열에는 튜브가 있는 칸마다 칸 이름, 캡 색, 로봇 좌표가 표시됩니다.

들어 올리는 높이는 저장한 높이 + 90mm로 자동 계산됩니다. 랙이 깊으면 설정에서 올립니다.

### 라벨 찾아 회전
부스에서 바코드가 안 읽히면 손목(6번 관절)을 천천히 돌려 가며 찾습니다 (0 → +최대각, 0으로 복귀 → -최대각). 읽히면 그 자리에서 멈추고 판정한 뒤 손목을 원래 각도로 되돌립니다. 끝까지 못 찾으면 확인 바구니로 보냅니다. 설정 탭에서 회전 속도·회전 단위·최대 회전각(기본 180°)을 바꿀 수 있습니다. 로봇 프로그램은 바꿀 필요 없습니다 (기존 MOVEJ 사용).

### 끌 수 있는 기능
손 감지, 캡 검사, 라벨 찾아 회전, 음성 안내는 현장 셋업 > 연결 > 설정에서 끌 수 있습니다. 채혈량 검사는 기본으로 꺼져 있습니다.

## 7. 파일
| 파일 | 역할 |
|---|---|
| [app.py](app.py) | UI (대시보드 / 오더·라벨 / 처리 이력 / 현장 셋업) |
| [controller.py](controller.py) | 카메라 스레드, 자동 운전 순서, 기록 |
| [vision.py](vision.py) | 바코드·QR, 캡 색, 채혈량, 접수대 칸별 캡 색, 손 감지 |
| [rules.py](rules.py) | 판정 규칙, 응급 우선 순서 |
| [lis.py](lis.py) | 가상 오더 DB (`orders.csv`) |
| [labels.py](labels.py) | 라벨 인쇄 이미지 (300dpi A4) |
| [robot_link.py](robot_link.py) | 로봇 소켓 서버 |
| [modbus_io.py](modbus_io.py) | 내장 Modbus 서버 |
| [robot.drl](robot.drl) | 로봇 프로그램 (명령 실행기, 좌표 없음) |
| [fake_robot.py](fake_robot.py) | 가짜 로봇 |
| [test_core.py](test_core.py) | 핵심 로직 자동 검사 |

## 8. 한계 (과장하지 않는 것)
- **처리량**: 고속 분류기나 TLA보다 느립니다. 대형 검사실의 본 라인을 대체하지 않습니다.
- **손 감지**: 일반 웹캠으로 손을 감지하는 기능은 공인된 안전 장치(안전정격 장치)가 아닙니다. 협동로봇 자체의 충돌 감지·힘 제한 기능 위에 얹은 **추가 대기 기능**입니다.
- **검출 범위**: 검체 거부 사유 중 흔한 용혈과 응고는 이 시스템으로 검출하지 못합니다. 대상은 라벨, 튜브 종류, 캡입니다.
- **시연 조건**: 실제 채혈관 대신 14ml 시험관에 색 스티커와 바코드 라벨을 붙인 모형을 씁니다. 채혈량 검사는 코드에 있지만 이번 시연에서는 끕니다.
- **랙 간격과 그리퍼**: 구매한 24홀 홀판은 구멍 간격(약 20mm)이 튜브 지름(17mm)에 비해 좁아, 보유한 2지 그리퍼의 손가락이 이웃 튜브 사이로 들어가지 못합니다. 그래서 한 칸씩 건너 배치했습니다. 그리퍼를 줄과 직각 방향으로 돌려 잡으면 한 줄은 연달아 쓸 수 있을 가능성이 있고, 실제 적용 시에는 얇은 손가락(3D 프린팅) 또는 캡 윗면을 빨아들이는 진공 흡착 그리퍼로 촘촘한 랙에서도 집을 수 있습니다. 진공 흡착은 캡이 없는 튜브는 집지 못하므로 캡 검사와 함께 쓰려면 손가락 그리퍼가 필요합니다.
- **근거 자료**: 일부(벤더 사례, 학회 초록)는 동료심사 논문이 아닙니다. 아래 출처에 표시했습니다.

## 9. 참고문헌
**분석 전 단계와 TAT**
- Chung HJ, Lee W, Chun S, Park HI, Min WK. Analysis of turnaround time by subdividing three phases for outpatient chemistry specimens. *Ann Clin Lab Sci* 2009;39(2):144-149.
- Meyer AE, Broz K, Wilson L, Mayo MM. Sample receipt is a turnaround time bottleneck. *Am J Clin Pathol* 2012;138(suppl_1):A053. *(학회 초록)*
- 유화종, 김의곤, 배재춘, 유광현. 응급실 검체운반 개선을 통한 응급검사 TAT 관리. 임상검사정보학회 초록집 2008. *(학회 초록)*
- Hawkins RC. Laboratory turnaround time. *Clin Biochem Rev* 2007;28(4):179-194.

**분석 전 오류**
- Plebani M. Errors in clinical laboratories or errors in laboratory medicine? *Clin Chem Lab Med* 2006;44(6):750-759.
- Wagar EA et al. Specimen labeling errors: a Q-Probes analysis of 147 clinical laboratories. *Arch Pathol Lab Med* 2008;132(10):1617-1622.
- Valenstein PN, Raab SS, Walsh MK. Identification errors involving clinical laboratories. *Arch Pathol Lab Med* 2006;130(8):1106-1113.

**지연·부적합 검체의 영향**
- Phelan MP et al. Seeing red: blood sample hemolysis is associated with prolonged emergency department throughput. *J Appl Lab Med* 2020;5(4):732-737.
- Holland LL, Smith LL, Blick KE. Reducing laboratory turnaround time outliers can reduce emergency department patient length of stay. *Am J Clin Pathol* 2005;124(5):672-674.
- Kaushik N et al. Reduction in laboratory turnaround time decreases emergency room length of stay. *Open Access Emerg Med* 2018;10:37-45.

**검사 자동화와 협동로봇**
- Kim K, Lee SG, Kim TH, Lee SG. Economic evaluation of total laboratory automation in the clinical laboratory of a tertiary care hospital. *Ann Lab Med* 2022;42(1):89-95.
- Nam Y, Park HD. Revolutionizing laboratory practices: pioneering trends in total laboratory automation. *Ann Lab Med* 2025;45(5):472-483.
- Komarov AG et al. Collaborative robotic systems for pre-analytical processing of biological specimens in a medical laboratory. *Diagnostics* 2026;16(7):1093.
- Mukherjee S et al. Collaborative robotics, mobile platforms, and total laboratory automation in clinical diagnostics. *Diagnostics* 2026;16(4):518.
- ARUP Laboratories. Attaining Six Sigma levels in the laboratory. 2017. *(기관 뉴스)*
- Universal Robots. Gentofte Hospital case story. *(벤더 자료)*
- ABB. Collaborative robot at Karolinska University Laboratory. 2019. *(벤더 자료)*

**작업자 안전**
- Hand washing weak link in preventing microbial contamination in labs. *Clin Chem* 2020 (ADLM CLN 요약).

**인간-로봇 협업 설계**
- Parasuraman R, Sheridan TB, Wickens CD. A model for types and levels of human interaction with automation. *IEEE Trans Syst Man Cybern A* 2000;30(3):286-297. https://doi.org/10.1109/3468.844354
- Krasowski MD et al. Autoverification in a core clinical chemistry laboratory at an academic medical center. *J Pathol Inform* 2014;5:13. https://doi.org/10.4103/2153-3539.129450
- Goddard K, Roudsari A, Wyatt JC. Automation bias: a systematic review of frequency, effect mediators, and mitigators. *JAMIA* 2012;19(1):121-127. https://doi.org/10.1136/amiajnl-2011-000089
- Lasota PA, Shah JA. Analyzing the effects of human-aware motion planning on close-proximity human-robot collaboration. *Hum Factors* 2015;57(1):21-33. https://doi.org/10.1177/0018720814565188
- Hietanen A et al. AR-based interaction for safe human-robot collaborative manufacturing. *Robot Comput Integr Manuf* 2020;63:101891. https://arxiv.org/abs/1909.02933
- Halme RJ et al. Review of vision-based safety systems for human-robot collaboration. *Procedia CIRP* 2018;72:111-116.
