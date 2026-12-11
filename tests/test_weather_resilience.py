"""기상청(KMA) 호출 회복력 테스트 - 네트워크·외부 패키지 없이 실행.

    py tests/test_weather_resilience.py

requests.get 을 가짜 응답으로 바꿔 끼우고, 임시 DB(MYAISKY_DB_PATH)만 사용한다.
실제 backend/weather_logs.db 와 .env 의 인증키는 사용하지 않는다.
"""

import io
import os
import sys
import tempfile
import traceback
from datetime import datetime, timedelta
from pathlib import Path

# --- backend import 전에 환경 변수 고정 (config가 import 시점에 읽음) -----------------
FAKE_KEY = "FAKE+SECRET/KEY=="  # URL 인코딩 시 모양이 달라지는 문자 포함
_TMP_DIR = Path(os.environ.get("MYAISKY_TEST_TMP") or tempfile.mkdtemp(prefix="myaisky_test_"))
_TMP_DIR.mkdir(parents=True, exist_ok=True)
TEST_DB = _TMP_DIR / "test_weather_resilience.db"
os.environ["MYAISKY_DB_PATH"] = str(TEST_DB)
os.environ["KMA_SERVICE_KEY"] = FAKE_KEY  # .env 값보다 우선 (load_env_file은 setdefault)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
if hasattr(sys.stdout, "buffer"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

import requests  # noqa: E402
from fastapi import HTTPException, Response  # noqa: E402

from backend import agent_log, config, database, main, weather  # noqa: E402
from backend.config import KST  # noqa: E402

assert config.DB_PATH == TEST_DB, "임시 DB가 아닌 경로를 사용하려 함 - 중단"
assert config.KMA_SERVICE_KEY == FAKE_KEY
weather.KMA_RETRY_BACKOFF_SEC = 0  # 테스트에서는 백오프 대기 없음


# ---------------------------------------------------------------------------
# 가짜 기상청 응답
# ---------------------------------------------------------------------------
class FakeResponse:
    def __init__(self, status: int = 200, payload=None, text: str = "", url: str = ""):
        self.status_code = status
        self._payload = payload
        self.text = text
        self.url = url

    def json(self):
        if self._payload is None:
            raise ValueError("No JSON")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            # 실제 requests처럼 키가 담긴 URL을 메시지에 포함
            raise requests.HTTPError(f"{self.status_code} Error for url: {self.url}", response=self)


def ok(items):
    return {"response": {"header": {"resultCode": "00", "resultMsg": "NORMAL_SERVICE"},
                         "body": {"items": {"item": items}}}}


def result_code(code, msg):
    return {"response": {"header": {"resultCode": code, "resultMsg": msg}}}


def ncst_items(t1h="5.8"):
    return [
        {"category": "T1H", "obsrValue": t1h},
        {"category": "REH", "obsrValue": "67"},
        {"category": "WSD", "obsrValue": "2.4"},
        {"category": "RN1", "obsrValue": "강수없음"},
        {"category": "PTY", "obsrValue": "0"},
    ]


def today():
    return datetime.now(KST).strftime("%Y%m%d")


def ufcst_items():
    return [{"category": "SKY", "fcstDate": today(), "fcstTime": "1400", "fcstValue": "4"}]


def vilage_items():
    return [{"category": "TMP", "fcstDate": today(), "fcstTime": f"{h:02d}00", "fcstValue": str(2 + h % 6)}
            for h in range(24)]


class FakeKma:
    """operation 별 핸들러를 받아 requests.get 대체. 호출 기록 보관."""

    def __init__(self, ncst):
        self.ncst = ncst  # callable(params, call_no) -> FakeResponse | raise
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, params=None, timeout=None):
        op = url.rsplit("/", 1)[-1]
        self.calls.append((op, dict(params)))
        full_url = f"{url}?serviceKey={requests.utils.quote(params['serviceKey'], safe='')}&base_time={params['base_time']}"
        if op == "getUltraSrtNcst":
            n = sum(1 for o, _ in self.calls if o == op)
            r = self.ncst(params, n)
        elif op == "getUltraSrtFcst":
            r = FakeResponse(payload=ok(ufcst_items()))
        else:
            r = FakeResponse(payload=ok(vilage_items()))
        r.url = full_url
        return r

    def ncst_calls(self):
        return [p for o, p in self.calls if o == "getUltraSrtNcst"]


def always(resp_factory):
    return lambda params, n: resp_factory()


OK_NCST = always(lambda: FakeResponse(payload=ok(ncst_items())))
FORBIDDEN = always(lambda: FakeResponse(status=403, text="Forbidden"))


def install(fake):
    requests.get = fake
    weather.requests.get = fake
    return fake


def reset(fresh_db=True):
    """테스트마다 모듈 캐시·last-known-good·로그·임시 DB 초기화."""
    weather.clear_cache()
    weather._last_good = None
    agent_log.AGENT_LOGS.clear()
    if fresh_db:
        for suffix in ("", "-wal", "-shm", "-journal"):
            p = Path(str(TEST_DB) + suffix)
            if p.exists():
                p.unlink()
        database.init_db()


def logs_text():
    return "\n".join(f"{l.level} {l.message}" for l in agent_log.AGENT_LOGS)


# ---------------------------------------------------------------------------
# 테스트
# ---------------------------------------------------------------------------
def test_a_normal_response_is_stored():
    reset()
    install(FakeKma(OK_NCST))
    w, saved = main.collect_and_store()
    assert w.temperature == 5.8 and w.stale is False and w.error is None
    assert w.source == "Korea Meteorological Administration (KMA)"
    assert w.condition == "흐림" and w.precipitation == 0.0
    assert saved is not None and saved.created
    assert database.count_weather() == 1


def test_b_403_after_success_returns_last_known_good():
    reset()
    install(FakeKma(OK_NCST))
    good, _ = main.collect_and_store()
    assert database.count_weather() == 1

    weather.clear_cache()  # 다음 호출이 실제로 기상청을 다시 부르도록
    fake = install(FakeKma(FORBIDDEN))
    w, saved = main.collect_and_store()
    assert w.stale is True
    assert w.temperature == good.temperature and w.timestamp == good.timestamp
    assert w.cached_at and "403" in (w.error or "")
    assert w.source == "Korea Meteorological Administration (KMA)"
    assert saved is None, "stale 데이터는 적재하지 않아야 함"
    assert database.count_weather() == 1
    assert len(fake.ncst_calls()) == 1, "403은 재시도하지 않아야 함"
    # POST 경로도 stale이면 저장하지 않음
    weather.clear_cache()
    try:
        main.api_weather_log_create(Response())
        raise AssertionError("502가 나야 함")
    except HTTPException as e:
        assert e.status_code == 502
    assert database.count_weather() == 1
    assert "ERROR" in logs_text() and "캐시 폴백" in logs_text()


def test_c_403_without_cache_fails_cleanly():
    reset()
    install(FakeKma(FORBIDDEN))
    w, saved = main.collect_and_store()
    assert w.temperature is None and w.condition == "데이터 수신 실패"
    assert w.stale is False and "403" in (w.error or "")
    assert saved is None and database.count_weather() == 0
    try:
        main.api_weather_log_create(Response())
        raise AssertionError("502가 나야 함")
    except HTTPException as e:
        assert e.status_code == 502
    assert database.count_weather() == 0


def test_d_timeout_then_success_retries():
    reset()

    def ncst(params, n):
        if n == 1:
            raise requests.Timeout(f"Read timed out. url=...serviceKey={params['serviceKey']}")
        return FakeResponse(payload=ok(ncst_items("7.1")))

    fake = install(FakeKma(ncst))
    w = weather.get_current_weather()
    assert w.temperature == 7.1 and w.stale is False
    assert len(fake.ncst_calls()) == 2
    assert "재시도" in logs_text()


def test_d2_5xx_retries_and_connection_error_exhausts():
    reset()
    fake = install(FakeKma(lambda p, n: FakeResponse(status=503) if n == 1 else FakeResponse(payload=ok(ncst_items()))))
    assert weather.get_current_weather().temperature == 5.8
    assert len(fake.ncst_calls()) == 2

    reset()

    def down(params, n):
        raise requests.ConnectionError("Max retries exceeded")

    fake = install(FakeKma(down))
    w = weather.get_current_weather()
    assert w.temperature is None and len(fake.ncst_calls()) == 2  # 원래 1회 + 재시도 1회


def test_e_result_code_03_retries_previous_hour():
    reset()

    def ncst(params, n):
        if n == 1:
            return FakeResponse(payload=result_code("03", "NO_DATA"))
        return FakeResponse(payload=ok(ncst_items()))

    fake = install(FakeKma(ncst))
    w = weather.get_current_weather()
    calls = fake.ncst_calls()
    assert len(calls) == 2 and w.temperature == 5.8 and not w.stale
    first = datetime.strptime(calls[0]["base_date"] + calls[0]["base_time"], "%Y%m%d%H%M")
    second = datetime.strptime(calls[1]["base_date"] + calls[1]["base_time"], "%Y%m%d%H%M")
    assert first - second == timedelta(hours=1)
    assert w.observed_at == second.strftime("%Y-%m-%d %H:%M")


def test_e2_auth_result_code_not_retried():
    for code in ("30", "31"):
        reset()
        fake = install(FakeKma(always(lambda c=code: FakeResponse(payload=result_code(c, "SERVICE_KEY_IS_NOT_REGISTERED_ERROR")))))
        w = weather.get_current_weather()
        assert w.temperature is None and code in (w.error or "")
        assert len(fake.ncst_calls()) == 1


def test_f_parse_error_falls_back():
    reset()
    install(FakeKma(OK_NCST))
    good = weather.get_current_weather()

    for broken in (
        ok([i for i in ncst_items() if i["category"] != "T1H"]),        # T1H 누락 → KeyError
        ok([{"category": "T1H"}]),                                      # obsrValue 누락
        ok(ncst_items("N/A")),                                          # 숫자 아님 → ValueError
        {"response": {"header": {"resultCode": "00"}}},                 # body 누락
        {"unexpected": True},                                           # response 누락
    ):
        weather.clear_cache()
        install(FakeKma(always(lambda b=broken: FakeResponse(payload=b))))
        w = weather.get_current_weather()
        assert w.stale is True and w.temperature == good.temperature, broken
        assert w.error

    # XML(비 JSON) 응답도 폴백
    weather.clear_cache()
    install(FakeKma(always(lambda: FakeResponse(text=f"<OpenAPI_ServiceResponse>key={FAKE_KEY}</OpenAPI_ServiceResponse>"))))
    w = weather.get_current_weather()
    assert w.stale is True and "응답 해석 실패" in w.error


def test_g_service_key_never_leaks():
    reset()
    quoted = requests.utils.quote(FAKE_KEY, safe="")
    messages = []

    scenarios = [
        always(lambda: FakeResponse(status=403, text=f"denied {FAKE_KEY}")),
        always(lambda: FakeResponse(status=401)),
        always(lambda: FakeResponse(text=f"<xml>serviceKey={FAKE_KEY} {quoted}</xml>")),
        always(lambda: FakeResponse(payload=result_code("30", f"bad key {FAKE_KEY}"))),
        lambda p, n: (_ for _ in ()).throw(requests.Timeout(f"timeout serviceKey={p['serviceKey']}")),
        lambda p, n: (_ for _ in ()).throw(requests.ConnectionError(f"conn serviceKey={quoted}")),
    ]
    for scenario in scenarios:
        weather.clear_cache()
        install(FakeKma(scenario))
        try:
            weather._kma_request("getUltraSrtNcst", datetime.now(KST), "1200", 10)
        except weather.KmaApiError as e:
            messages.append(str(e))
            # 서버 로그에 찍힐 전체 traceback (from None 으로 원 예외·URL이 숨겨져야 함)
            messages.append("".join(traceback.format_exception(e)))
        w = weather.get_current_weather()
        messages.append(w.model_dump_json())

    # 폴백 경로(메모리·DB)도 확인
    install(FakeKma(OK_NCST))
    weather.clear_cache()
    main.collect_and_store()
    weather.clear_cache()
    install(FakeKma(always(lambda: FakeResponse(status=403))))
    messages.append(weather.get_current_weather().model_dump_json())

    blob = "\n".join(messages) + "\n" + logs_text()
    assert FAKE_KEY not in blob and quoted not in blob, "serviceKey 값이 노출됨"
    import re
    assert not re.search(r"serviceKey=(?!\*\*\*)", blob), "가려지지 않은 serviceKey 파라미터가 있음"


def test_h_db_fallback_after_restart():
    reset()
    install(FakeKma(OK_NCST))
    good, _ = main.collect_and_store()
    # 서버 재시작 흉내: 메모리 캐시·last-known-good 소실, DB는 유지
    reset(fresh_db=False)
    install(FakeKma(FORBIDDEN))
    w, saved = main.collect_and_store()
    assert w.stale is True and w.temperature == good.temperature and w.condition == good.condition
    assert w.timestamp == good.timestamp and saved is None
    assert database.count_weather() == 1


# ---------------------------------------------------------------------------
def run() -> int:
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    original_get = requests.get
    failed = 0
    try:
        for name, fn in tests:
            try:
                fn()
                print(f"PASS {name}")
            except Exception:  # noqa: BLE001
                failed += 1
                print(f"FAIL {name}")
                traceback.print_exc(file=sys.stdout)
    finally:
        requests.get = original_get
        weather.requests.get = original_get
        for suffix in ("", "-wal", "-shm", "-journal"):
            p = Path(str(TEST_DB) + suffix)
            if p.exists():
                p.unlink()
        if not os.environ.get("MYAISKY_TEST_TMP"):
            try:
                _TMP_DIR.rmdir()  # mkdtemp로 만든 빈 폴더 정리
            except OSError:
                pass
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run())
