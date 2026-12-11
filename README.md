# myAISky ☁️

**AI Weather & Agent Monitoring Dashboard**

실시간 기상 데이터를 받아와 감성적이고 모던한 대시보드로 보여주는 FastAPI 미니 백엔드입니다.

## 주요 기능

- **실시간 기상 데이터**: 서울의 현재 기온, 습도, 풍속, 하늘 상태를 보여줍니다.
  - 기상청 초단기실황 API (`KMA_SERVICE_KEY` 환경변수가 있을 때)
  - Open-Meteo API (키 불필요, 기상청 호출이 안 될 때 자동 대체)
- **온도 트렌드 차트**: 오늘의 시간별 기온 추이와 현재 시각을 표시합니다.
- **AI 에이전트 실시간 로그**: 서버에서 일어난 일을 다크 패널에 5초마다 갱신합니다.
- **SQLite 적재 허브**: 기상 데이터를 `backend/weather_logs.db`에 쌓고 조회합니다. DB 파일은 서버 시작 시 자동 생성됩니다.
- **수동 제어 패널**: 버튼으로 데이터 동기화(조회 + DB 저장), DB 저장, 텍스트 리포트 생성을 실행합니다.

## 화면 구성

| 영역 | 내용 |
|---|---|
| 헤더 | `myAISky` 타이틀, 부제, `24/7 Sandbox Active` 상태 배지 |
| 통계 카드 | 현재 기온 · 습도 · 풍속 · 하늘 상태 |
| 좌측 | 실시간 기상 데이터 분석, 온도 트렌드 차트 |
| 우측 | AI 에이전트 실시간 로그 (다크 차콜) |
| DB 기록 | SQLite 적재 기록 테이블 (최근 50건) |
| 하단 | Manual Control Panel (데이터 동기화, DB 저장, 리포트 생성) |

배경은 `frontend/images/sky.jpg`를 화면 전체에 깔고, 그 위에 크림색(#F8F5EE) 반투명 컨테이너를 올렸습니다.

## 프로젝트 구조

```
myAISky/
├── backend/
│   ├── main.py           # FastAPI 앱: 라우트, 정적 파일 연결
│   ├── config.py         # 경로, 위치, API 키 설정
│   ├── weather.py        # 기상청 / Open-Meteo 데이터 수집
│   ├── database.py       # SQLite 생성·저장·조회
│   ├── schemas.py        # Pydantic 모델
│   ├── agent_log.py      # AI 에이전트 로그 (메모리)
│   └── weather_logs.db   # 실행 시 자동 생성 (git 제외)
├── frontend/
│   ├── index.html        # 대시보드 화면
│   ├── static/
│   │   ├── css/style.css
│   │   └── js/app.js
│   └── images/sky.jpg    # 배경 이미지
├── run.bat               # Windows 실행 스크립트
├── requirements.txt
└── README.md
```

## 시작하기

### 1. 설치

```bash
pip install -r requirements.txt
```

### 2. 실행

Windows에서는 프로젝트 루트의 `run.bat`을 실행합니다. 더블클릭해도 됩니다.

```powershell
.\run.bat            # 로컬 (자동 재시작)
.\run.bat sandbox    # 샌드박스 / 외부 접속 허용 (0.0.0.0)
```

직접 실행할 때는 프로젝트 루트에서 다음 명령을 씁니다.

```bash
# 로컬
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# 샌드박스 / 외부 접속 허용
uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

> Windows에서 `python` 명령이 Microsoft Store로 연결되면 `py -m uvicorn backend.main:app --reload` 처럼 `py`를 사용하세요.

실행 후 브라우저에서 http://127.0.0.1:8000 을 엽니다.

### 3. (선택) 기상청 API 사용

[공공데이터포털](https://www.data.go.kr/)에서 **기상청 단기예보 조회서비스** 서비스키를 발급받은 뒤 환경변수로 설정합니다.

```powershell
# PowerShell
$env:KMA_SERVICE_KEY="발급받은_서비스키"
```

```bash
# macOS / Linux
export KMA_SERVICE_KEY="발급받은_서비스키"
```

키가 없으면 Open-Meteo 데이터를 사용하므로 설정하지 않아도 동작합니다.

## API

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/` | 대시보드 화면 |
| GET | `/api/weather` | 현재 기상 데이터 (JSON) |
| POST | `/api/weather/logs` | 현재 기상 데이터를 SQLite에 1건 적재 |
| GET | `/api/weather/logs?limit=20` | 적재 기록 최신순 조회 (limit 1~500) |
| GET | `/api/weather/logs/{id}` | 적재 기록 1건 조회 |
| GET | `/api/logs` | AI 에이전트 로그 (최신순) |
| POST | `/api/sync` | 수동 데이터 동기화 (조회 + DB 적재) |
| POST | `/api/report` | 기상 리포트 생성 |
| GET | `/health` | 서버 상태 확인 |
| GET | `/docs` | Swagger API 문서 |

`/api/weather` 응답 예시:

```json
{
  "location": "서울",
  "temperature": 3.1,
  "humidity": 94.0,
  "wind_speed": 0.64,
  "condition": "구름 조금",
  "source": "Open-Meteo",
  "observed_at": "2026-12-11 10:00",
  "hourly_trend": [{ "time": "00:00", "temp": 3.0 }]
}
```

## SQLite 테이블

`weather_logs` 테이블 구조는 다음과 같습니다.

| 컬럼 | 타입 | 설명 |
|---|---|---|
| `id` | INTEGER PK AUTOINCREMENT | 기록 번호 |
| `temperature` | REAL | 기온 (℃) |
| `condition` | TEXT | 하늘 상태 |
| `timestamp` | TEXT | 저장 시각 (ISO 8601, KST) |

모든 쿼리는 파라미터 바인딩(`?`)을 사용하고, 연결마다 커밋/롤백을 보장합니다. DB 위치는 환경변수 `MYAISKY_DB_PATH`로 바꿀 수 있습니다.

## 기술 스택

- Python, FastAPI, Uvicorn, Pydantic, Requests, SQLite
- HTML / CSS / Vanilla JS (SVG 차트)

## 로드맵

- [x] 1교시: FastAPI 백엔드, 대시보드 UI, 날씨 API 연동
- [x] 2교시: 백엔드/프론트엔드 분리, SQLite 적재 허브, run.bat
- [ ] AI 에이전트 기반 기상 리포트 생성
- [ ] 24/7 자동 모니터링 및 알림
