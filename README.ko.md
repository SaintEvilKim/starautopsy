# StarAutopsy

[English](README.md) | 한국어

StarAutopsy는 GitHub 저장소가 받은 별의 공개 기록을 살펴보고, 통계 신호 다섯 가지를 불확실성 범위와 함께 보여 줍니다. 숫자가 무엇을 뜻하는지는 판단하지 않습니다.

![가상 저장소 example/demo-repo의 터미널 실행 화면과 카드](assets/demo.gif)

*위 GIF와 아래 카드는 가상 저장소 `example/demo-repo`의 합성 데이터(synthetic demo data)로 만들었습니다. 실제 저장소나 계정은 나오지 않습니다.*

## 왜 만들었나

별 수는 숫자 하나일 뿐이라 별이 언제 들어왔는지, 어떤 계정이 눌렀는지는 알려 주지 않습니다. StarAutopsy는 날짜별 별 기록, 별을 누른 시점의 계정 나이, 비어 있는 프로필, 같은 날 만들어진 계정, 별 대비 포크·이슈 수를 한자리에 모아 숫자 뒤의 모양을 먼저 볼 수 있게 합니다.

결과는 측정값입니다. 신호가 켜졌더라도 흔한 이유가 얼마든지 있습니다. 출시 글, 발표, 뉴스레터 소개만으로도 새 계정이 한꺼번에 몰릴 수 있습니다.

## 설치

```
pip install starautopsy
```

소스에서 설치하려면 다음과 같이 합니다.

```
git clone https://github.com/SaintEvilKim/starautopsy
cd starautopsy
python -m venv .venv
.venv/Scripts/python -m pip install .      # Windows
.venv/bin/python -m pip install .          # macOS / Linux
```

Python 3.10 이상이 필요하고, 의존 패키지는 `requests`와 `Pillow`입니다.

## 사용법

```
starautopsy owner/repo
starautopsy https://github.com/owner/repo --sample 100 --out report
```

| 옵션 | 뜻 |
|---|---|
| `--sample N` | GitHub에서 조회할 계정 수(기본 200, 최대 1000). 첫 별을 누른 달별로 나눠 그 비율대로 뽑습니다(층화 표본). |
| `--out DIR` | 결과 폴더(기본 `starautopsy-report`) |
| `--cache-dir DIR` | 캐시 폴더(기본 `~/.cache/starautopsy`) |
| `--source gharchive --since D --until D` | ClickHouse 미러 대신 GH Archive 시간별 원본 파일을 읽습니다. 날짜는 UTC 기준 `YYYY-MM-DD` 또는 `YYYY-MM-DDTHH`입니다. |
| `--max-hours N` | `--source gharchive`에서 받을 시간별 파일 수 상한(기본 48, 파일 하나가 몇 MB) |

실행하면 같은 요약을 화면에 찍고 결과 폴더에 파일 세 개를 만듭니다.

- `owner-repo.txt`: 터미널 요약
- `owner-repo.png`: 공유용 1200x630 카드
- `owner-repo.html`: 날짜별 그래프가 들어간 한 파일 보고서(외부 스크립트·글꼴 없음)

![가상 저장소 example/demo-repo의 카드](assets/demo-card.png)

*합성 데이터로 만든 카드입니다.*

## 자료원과 한계

- **별 기록**은 GH Archive를 공개 ClickHouse 미러(`play.clickhouse.com`, 표 `github_events`, `WatchEvent`)로 읽습니다. `--source gharchive`를 주면 `data.gharchive.org`의 시간별 원본 파일을 읽습니다.
- **계정 정보**(만든 날, 팔로워, 공개 저장소, 프로필 칸)는 표본으로 뽑힌 계정만 GitHub REST API로 조회합니다.

알아 둘 점은 다음과 같습니다.

- **아카이브 지연.** 아카이브는 실시간이 아닙니다. 보고서마다 아카이브 전체의 가장 최근 별 기록 시각과 이 저장소의 마지막 기록 시각을 따로 보여 주며, 둘은 며칠에서 몇 주까지 차이 날 수 있습니다.
- **수집량 변동.** 아카이브가 하루에 모으는 이벤트 수는 시기에 따라 크게 달라지고, 한 주 사이에 100배 넘게 바뀐 적도 있습니다. 급증 신호는 날마다 그날 아카이브 전체 건수에 맞춰 비교하므로, 아카이브가 그날 더 많이 모았다는 이유만으로는 켜지지 않습니다. 다만 수집 누락이 모든 저장소에 고르게 일어난다고 가정한 것입니다.
- **별 취소는 기록되지 않습니다.** 아카이브에는 별을 누른 기록만 남고 취소한 기록은 남지 않아서, 아카이브 건수와 현재 별 수가 다릅니다.
- **이름을 바꾼 저장소.** 이름을 바꾸기 전의 별 기록은 옛 이름으로 남아 있어 세지 않습니다.
- **삭제된 계정**은 조회할 수 없으므로 계정 신호에서 빼고, 몇 개였는지만 메모로 보여 줍니다.
- **표본.** 계정 신호는 표본에서 나오므로 비율마다 95% 범위(Wilson 구간)를 함께 표시합니다. 표본 계정이 10개보다 적으면 계정 신호는 계산하지 않습니다.

## 신호 다섯 가지

| 신호 | 재는 것 | 켜지는 조건 |
|---|---|---|
| 별 급증 | 직전 28일보다 첫 별이 훨씬 많은 날. 그날 아카이브 전체 건수에 맞춰 비교 | 하루 20개 이상이면서 기대치의 8배 이상인 날이 있고, 그런 날의 별이 전체의 30% 이상 |
| 어린 계정 | 별을 누른 시점의 계정 나이(오늘 기준이 아님) | 표본 계정의 20% 이상이 30일 미만 |
| 빈 계정 | 팔로워 0, 공개 저장소 0, 프로필 칸이 모두 비어 있음 | 표본 계정의 25% 이상 |
| 같은 날 만든 계정 | 표본 안에서 3개 이상이 같은 날 만들어진 계정 | 표본 계정의 10% 이상 |
| 별 대비 포크·이슈 | (포크 + 열린 이슈·풀 리퀘스트) / 별 | 별 50개 이상인 저장소에서 0.02 미만 |

계산할 수 없는 신호는 이유와 함께 "not computed"로 표시하며, 0으로 내지 않습니다. 임계값은 시작값이고, 더 많은 저장소를 재 보면서 바뀔 수 있습니다.

## 결과를 쓸 때 지켜 주실 것

- **계정 이름은 남기지 않습니다.** 별을 누른 계정의 이름은 공개 정보를 조회할 때 메모리에서만 쓰고, 어떤 결과 파일이나 캐시에도 적지 않습니다. 캐시에는 솔트를 넣은 해시만 저장하며, 항목은 30일이 지나면 다시 조회합니다.
- **신호일 뿐 판정이 아닙니다.** 켜진 신호는 공개 자료에 나타난 패턴이며, 누가 무엇을 왜 했는지 알려 주지 않습니다.
- **누군가를 겨냥하는 데 쓰지 마십시오.** 보고서를 근거로 관리자나 기여자, 별을 누른 사람을 비난하거나 망신 주지 말아 주십시오.

모든 결과물의 끝에는 다음 문장이 들어갑니다(결과물은 영어로 나옵니다).

> These are statistical signals from public archive data, not a verdict about any repository or person; do not use them to accuse or blame anyone.

같은 뜻의 한국어 문장은 다음과 같습니다.

> 이 결과는 공개 아카이브 자료에서 뽑은 통계 신호일 뿐 어떤 저장소나 사람에 대한 판정이 아니므로, 누군가를 비난하거나 탓하는 데 쓰지 마십시오.

## 개인정보와 토큰

- GitHub CLI에 로그인되어 있으면 `gh auth token`으로 토큰을 받고, 아니면 환경변수 `GITHUB_TOKEN` 또는 `GH_TOKEN`에서 읽습니다.
- 토큰은 메모리에만 두며 파일, 로그, 출력 어디에도 쓰지 않고 `api.github.com`에만 보냅니다.
- 토큰이 없으면 GitHub가 시간당 60회만 허용하므로 표본이 작아집니다. 남은 한도가 표본보다 적으면 표본을 줄이고 그 사실을 보고서에 적습니다.
- ClickHouse 쿼리에는 저장소 이름을 SQL 본문이 아니라 쿼리 매개변수로 넘깁니다.

## 테스트

```
.venv/Scripts/python -m pip install -e .[test]
.venv/Scripts/python -m pytest
```

테스트는 저장해 둔 fixture만 쓰고 네트워크에 접속하지 않습니다. `python tests/fixtures/make_fixtures.py`로 fixture를 다시 만들고, `python scripts/make_demo.py`로 합성 데이터에서 데모 GIF, 데모 카드, `assets/social-preview.png`를 다시 만듭니다.

## 라이선스

MIT. [LICENSE](LICENSE)를 보십시오.
