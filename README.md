# myAISky ☁️

**AI Weather & Agent Monitoring Dashboard**

실시간 기상 데이터를 받아와 감성적이고 모던한 대시보드로 보여주는 FastAPI 미니 백엔드입니다.

## 주요 기능

- **실시간 기상 데이터**: 서울의 현재 기온, 습도, 풍속, 하늘 상태를 보여줍니다.
  - 기상청 초단기실황 API (`KMA_SERVICE_KEY` 환경변수가 있을 때)
  - Open-Meteo API (키 불필요, 기상청 호출이 안 될 때 자동 대체)
- **온도 트렌드 차트**: 오늘의 시간별 기온 추이와 현재 시각을 표시합니다.
- **AI 에이전트 실시간 로그**: 서버에서 일어난 일을 다크 패널에 5초마다 갱신합니다.
- **수동 제어 패널**: 버튼으로 데이터를 다시 동기화하거나 텍스트 리포트를 생성합니다.

## 화면 구성

| 영역 | 내용 |
|---|---|
| 헤더 | `myAISky` 타이틀, 부제, `24/7 Sandbox Active` 상태 배지 |
| 통계 카드 | 현재 기온 · 습도 · 풍속 · 하늘 상태 |
| 좌측 | 실시간 기상 데이터 분석, 온도 트렌드 차트 |
| 우측 | AI 에이전트 실시간 로그 (다크 차콜) |
| 하단 | Manual Control Panel (데이터 동기화, 리포트 생성) |

배경은 `images/sky.jpg`를 화면 전체에 깔고, 그 위에 크림색(#F8F5EE) 반투명 컨테이너를 올렸습니다.

## 프로젝트 구조

```
myAISky/
├── app.py            # FastAPI 백엔드 + 대시보드 HTML
├── requirements.txt  # 의존성 목록
├── images/
│   └── sky.jpg       # 배경 이미지
└── README.md
```

## 시작하기

### 1. 설치

```bash
pip install -r requirements.txt
```

### 2. 실행

```bash
# 로컬
uvicorn app:app --reload --host 127.0.0.1 --port 8000

# 샌드박스 / 외부 접속 허용
uvicorn app:app --host 0.0.0.0 --port 8000

# 실행 안내 문구와 함께 실행
python app.py
```

> Windows에서 `python` 명령이 Microsoft Store로 연결되면 `py -m uvicorn app:app --reload` 처럼 `py`를 사용하세요.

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
| GET | `/api/logs` | AI 에이전트 로그 (최신순) |
| POST | `/api/sync` | 수동 데이터 동기화 |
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

## 기술 스택

- Python, FastAPI, Uvicorn, Pydantic, Requests
- HTML / CSS / Vanilla JS (SVG 차트)

## 로드맵

- [x] 1교시: FastAPI 백엔드, 대시보드 UI, 날씨 API 연동
- [ ] AI 에이전트 기반 기상 리포트 생성
- [ ] 24/7 자동 모니터링 및 알림
