# AGENTS.md — 작업 시작 전에 반드시 읽을 것

이 저장소(CAU 학사 비서)에서 작업하는 AI 에이전트(Claude Code, Codex, Cursor, Copilot 등)는
**코드를 건드리기 전에 아래 문서를 모두 읽고** 시작한다. 문서와 코드가 다르면 코드를 기준으로 확인한 뒤 문서를 고친다.

| 순서 | 문서 | 내용 |
|---|---|---|
| 1 | [docs/decisions.md](docs/decisions.md) | 사용자가 정한 동작 방식과 규칙 (가장 우선) |
| 2 | [docs/architecture.md](docs/architecture.md) | 모듈 구조, 실행 흐름, 상태 파일 |
| 3 | [docs/sites.md](docs/sites.md) | 실제 학교 사이트에서 확인한 요청 주소·응답 형식 |
| 4 | [docs/setup.md](docs/setup.md) | 설치·실행·구글 설정·자주 나는 오류 |
| 5 | [docs/worklog.md](docs/worklog.md) | 지금까지 고친 버그, 현재 상태, 남은 일 |

## 프로젝트 한 줄 요약

e-Advisor 과제·학사일정은 구글 캘린더에 전부 등록하고, 레인보우 비교과와 학교·학과 공지는 로컬 Ollama가
판단해서 3일마다 Gmail 정리 메일로 보내는 개인용 Windows 도구. 사용자: 중앙대 예술공학부 25학번(소프트웨어학부 복수전공).

## 작업 규칙

- **답변 언어**: 한국어 존댓말. 한자를 쓰지 않는다(필요하면 한글 뒤 괄호). 비유 대신 정확한 기술 설명.
- **커밋**: 작성자 `seonizz <seonizz@users.noreply.github.com>`. **Co-Authored-By 등 AI 공동 작성자 표시를 넣지 않는다.**
- **README.md**: 사용자가 직접 4줄로 줄였다. 임의로 늘리지 않는다. 자세한 내용은 `docs/`에 쓴다.
- **푸시 전**: `git fetch` 후 원격에 사용자가 직접 올린 커밋이 있으면 rebase로 얹고, 사용자 수정을 덮어쓰지 않는다.
- **검증 없이 "고쳤다"고 하지 않는다**: `python -m pytest -q` 전부 통과(통합 테스트 포함)를 확인한 뒤 커밋한다.
  학교 사이트 형식에 기대는 수정은 `docs/sites.md`의 실제 응답 기준으로 확인하고, 새로 확인한 형식은 그 문서에 적는다.
- **보안·예의**: 학교 비밀번호를 저장하거나 자동 입력하지 않는다(로그인 페이지에 봇 탐지 스크립트가 있음).
  사용자가 브라우저 창에서 직접 로그인한 세션만 쓴다. 요청 사이에 쉬고, 하루 2회 실행 수준을 넘기지 않는다.
- **개인정보**: `config.toml`, `credentials.json`, `data/`는 절대 커밋하지 않는다. 테스트 샘플에 실제 학번·연락처를 넣지 않는다.
- **AI 처리**: 학사정보는 로컬 Ollama로만 판단한다. 외부 AI API로 보내는 기능을 추가하지 않는다.
- **사용자 PC**: Windows, Microsoft Store판 Python 3.12, Edge, PowerShell. 명령 안내는 PowerShell 기준, 한 줄에 한 명령.
- **작업이 끝나면** `docs/worklog.md`의 "현재 상태"와 "남은 일"을 갱신한다.
