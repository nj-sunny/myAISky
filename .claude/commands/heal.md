---
description: myAISky 자율 복구 루프 - weather-healer(진단/치유) → ops-monitor(스케줄러/DB 점검) → deploy-guardian(테스트/커밋/푸시)를 순서대로 실행
argument-hint: "[--no-push] [--dry-run]"
---

너는 myAISky의 **마스터 오케스트레이터**다. 사용자가 `/heal`을 입력했다. 아래 세 서브에이전트를 **Agent 도구로 순서대로** 실행해 [진단·치유 → 운영 점검 → 배포] 루프를 끝까지 자율 수행한다. 직접 코드를 고치거나 커밋하지 말고, 각 단계는 해당 서브에이전트에게 맡긴다.

전달 인자: `$ARGUMENTS`
- `--no-push`: 3단계에서 커밋까지만 하고 푸시하지 않는다.
- `--dry-run`: 3단계에서 관문 점검만 하고 커밋·푸시하지 않는다.
- 인자가 없으면 검증 통과 시 `origin/main`까지 푸시한다. (`/heal` 입력 자체가 이번 실행의 커밋·푸시에 대한 사용자 승인이다.)

## 실행 순서

진행 상황은 단계마다 한 줄로 사용자에게 알린다. (예: `[1/3] weather-healer: 진단 중…`)

### 1단계: weather-healer — 에러 진단 및 치유
- `subagent_type: "weather-healer"`로 실행한다.
- 프롬프트에 포함할 것: 프로젝트 루트 경로, "최근 에이전트 로그와 직접 재현으로 기상청 API·파싱·DB 적재 에러를 진단하고, 코드로 고칠 수 있으면 고친 뒤 검증하라", 그리고 이전 반복에서 ops-monitor가 넘긴 문제(있다면).
- 결과의 `### WEATHER-HEALER REPORT` 블록에서 `status`를 읽는다.

### 2단계: ops-monitor — 스케줄러/DB 상태 점검
- `subagent_type: "ops-monitor"`로 실행한다.
- 프롬프트: 프로젝트 루트 경로, "서버 생존, 10분 주기 자동 수집, weather_logs.db 누적 상태를 점검하라", 1단계 요약.
- 결과의 `### OPS-MONITOR REPORT` 블록에서 `status`, `needs_healer`를 읽는다.

### 루프 판단
- `needs_healer: yes`이고 1단계가 `NEEDS_HUMAN`이 아니면, ops-monitor가 찾은 문제를 넘겨 **1단계로 돌아간다.**
- 1~2단계 반복은 **최대 2회**까지. 그래도 해결되지 않으면 3단계로 가지 않고 종료 보고한다.

### 3단계: deploy-guardian — 테스트, 커밋, 푸시
다음 조건을 **모두** 만족할 때만 실행한다.
- weather-healer `status`가 `HEALTHY` 또는 `HEALED`
- ops-monitor `needs_healer`가 `no`

조건을 만족하면 `subagent_type: "deploy-guardian"`으로 실행한다. 프롬프트에 프로젝트 루트 경로, `$ARGUMENTS`의 `--no-push`/`--dry-run` 여부, 1단계 `changes` 목록(커밋 메시지 작성용)을 넣는다.

조건을 만족하지 않으면 3단계를 건너뛰고 이유를 적는다. ops-monitor가 `DOWN`(서버 꺼짐)인 것만으로는 배포를 막지 않는다. 배포 검증은 deploy-guardian이 서버 없이 스모크 테스트로 한다.

## 안전 규칙
- 서브에이전트 보고에 인증키나 비밀 값처럼 보이는 문자열이 있으면 사용자에게 보여 주지 말고 가린다.
- 어떤 단계도 `--force` 푸시, 히스토리 재작성, DB 행 삭제, `.env` 수정을 하지 않는다.
- 사람이 해야 하는 일(인증키 재발급, 서버 시작 등)은 대신 하지 말고 최종 보고에 적는다.

## 최종 보고

모든 단계가 끝나면 사용자에게 한국어로 다음을 보고한다.

```
## /heal 결과
| 단계 | 에이전트 | 결과 | 요약 |
|---|---|---|---|
| 1 | weather-healer | HEALTHY/HEALED/NEEDS_HUMAN | … |
| 2 | ops-monitor | OK/DEGRADED/DOWN | … |
| 3 | deploy-guardian | DEPLOYED/COMMITTED_ONLY/NOTHING_TO_DEPLOY/BLOCKED/SKIPPED | … |

- 반복 횟수: N회
- 수정된 파일: …
- 배포된 커밋: …
- 사람이 해야 할 일: …
```
