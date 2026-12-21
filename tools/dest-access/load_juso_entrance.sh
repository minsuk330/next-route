#!/usr/bin/env bash
# 도착 출입구(dest-access-point)용 도로명주소 위치정보요약DB(juso.go.kr)를 V82 테이블 juso_entrance 에 적재한다.
#
#   tools/dest-access/load_juso_entrance.sh <전체분 디렉터리>     # entrc_<시도>.txt 16개(18칸). TRUNCATE + INSERT
#   tools/dest-access/load_juso_entrance.sh <entrc_mod.txt>       # 변동분(19칸, 이동사유 31 생성, 34 변동, 63 삭제)
#
# PSQL 환경 변수에 psql 실행 명령을 준다(표준 입력으로 데이터를 흘려 보낸다). 예:
#   PSQL="docker exec -i st-pg psql -U myuser -d juso_v82"                          # 로컬
#   PSQL="ssh vps docker exec -i nextroute-postgres psql -U <user> -d <db>"        # 운영(사용자 실행)
#   DF_CMD="ssh vps df -Pk /"                                                    # 운영: DB 서버 디스크를 본다
#
# - 테이블은 만들지 않는다. V82 가 앱 기동 때 Flyway 로 만든다. 없으면 "V82 먼저 배포" 로 실패한다.
# - 원천은 CP949, CRLF, '|' 구분. iconv + tr 로 UTF-8 로 바꾸고 필요한 열만 cut 해 UNLOGGED 스테이징에 COPY 한 뒤,
#   한 트랜잭션에서 ST_Transform(5179 → 4326) 으로 넣는다. 앱은 적재 도중에도 옛 데이터 또는 새 데이터 중 하나만 본다.
# - 좌표 없는 행(비공개, 공개제한 건물)은 넣지 않는다. 지하여부는 원값 '1' 만 true(0, 3 은 false).
# - 전체분은 커밋 전까지 옛 행, 새 행, 스테이징, WAL 이 함께 있어 최대 약 7G 를 쓴다. 시작 전 DF_CMD 의 여유가
#   MIN_FREE_GB(기본 8) 미만이면 멈춘다. DF_CMD 기본값은 이 머신의 "df -Pk /" 다.
# - 기준월(base_month)은 BASE_MONTH 환경 변수, 없으면 경로 이름 앞 6자리 숫자(202611_위치정보요약DB_전체분 → 202611).
set -euo pipefail

SRC="${1:?usage: load_juso_entrance.sh <전체분 디렉터리 | entrc_mod.txt>}"
: "${PSQL:?PSQL 환경 변수에 psql 명령을 준다}"
DF_CMD="${DF_CMD:-df -Pk /}"
MIN_FREE_GB="${MIN_FREE_GB:-8}"

psql_c() { $PSQL -v ON_ERROR_STOP=1 -Atq -c "$1"; }

# 0. V82 확인
if [ "$(psql_c "SELECT count(*) FROM information_schema.tables WHERE table_name IN ('juso_entrance','juso_entrance_source')")" != "2" ]; then
  echo "V82 테이블이 없다. V82 포함 앱을 먼저 배포한다." >&2
  exit 3
fi

NAME="$(basename "$SRC")"
BASE_MONTH="${BASE_MONTH:-$(printf '%s' "$NAME" | grep -oE '^[0-9]{6}' || true)}"

# 필요한 열: 3 법정동코드, 4 시도, 5 시군구, 7 도로명코드, 8 도로명, 9 지하여부, 10 본번, 11 부번, 12 건물명, 15 건물군, 17 X, 18 Y (+ 19 이동사유)
COLS="bjd, sido, sgg_nm, road_code, road_nm, ug, bon, bu, bld_nm, grp, x, y"
CUT="3,4,5,7,8,9,10,11,12,15,17,18"

if [ -d "$SRC" ]; then
  MODE=full
  shopt -s nullglob
  FILES=()
  for f in "$SRC"/entrc_*.txt; do
    [ "$(basename "$f")" = "entrc_mod.txt" ] || FILES+=("$f")
  done
  [ ${#FILES[@]} -gt 0 ] || { echo "entrc_*.txt 없음: $SRC" >&2; exit 2; }
  FIELDS=18
elif [ -f "$SRC" ]; then
  MODE=mod
  FILES=("$SRC")
  FIELDS=19
  COLS="$COLS, mv"
  CUT="$CUT,19"
else
  echo "없음: $SRC" >&2
  exit 2
fi

# 칸 수 확인(레이아웃이 바뀌면 열이 밀려 엉뚱한 값이 들어간다)
FIRST_FIELDS="$(head -n 1 "${FILES[0]}" | iconv -f CP949 -t UTF-8 | tr -d '\r' | awk -F'|' '{print NF}')"
if [ "$FIRST_FIELDS" != "$FIELDS" ]; then
  echo "칸 수가 $FIRST_FIELDS 이다(기대 $FIELDS, $MODE). 레이아웃을 확인한다: ${FILES[0]}" >&2
  exit 4
fi

if [ "$MODE" = full ]; then
  FREE_KB="$($DF_CMD | awk 'NR==2 {print $4}')"
  if [ -z "$FREE_KB" ] || [ "$FREE_KB" -lt $((MIN_FREE_GB * 1024 * 1024)) ]; then
    echo "디스크 여유 ${FREE_KB:-?}KB < ${MIN_FREE_GB}G ($DF_CMD). 멈춘다." >&2
    exit 5
  fi
  echo "디스크 여유 $((FREE_KB / 1024 / 1024))G, 파일 ${#FILES[@]} 개" >&2
fi

# 1. 스테이징(UNLOGGED, 적재 뒤 지움). QUOTE 를 본문에 없는 제어 문자로 둬 따옴표를 글자로 읽는다.
psql_c "DROP TABLE IF EXISTS juso_entrance_stage;
        CREATE UNLOGGED TABLE juso_entrance_stage (bjd text, sido text, sgg_nm text, road_code text, road_nm text,
          ug text, bon text, bu text, bld_nm text, grp text, x text, y text, mv text);"
for f in "${FILES[@]}"; do
  iconv -f CP949 -t UTF-8 "$f" | tr -d '\r' | cut -d'|' -f"$CUT"
done | $PSQL -v ON_ERROR_STOP=1 -q -c "\\copy juso_entrance_stage($COLS) FROM STDIN WITH (FORMAT csv, DELIMITER '|', QUOTE e'\\x01')"
echo "스테이징 $(psql_c "SELECT count(*) FROM juso_entrance_stage") 행" >&2

SELECT_ROWS="SELECT road_code, ug = '1', bon::int, bu::int, bjd, sido, nullif(btrim(sgg_nm), ''), road_nm,
       nullif(btrim(bld_nm), ''), grp = '1',
       ST_Transform(ST_SetSRID(ST_MakePoint(x::float8, y::float8), 5179), 4326)
FROM juso_entrance_stage
WHERE coalesce(btrim(x), '') <> '' AND coalesce(btrim(y), '') <> ''"
INSERT_COLS="road_code, ug, bon, bu, bjd, sido, sgg_nm, road_nm, bld_nm, grp, geom"

# 2. 한 트랜잭션에서 반영
if [ "$MODE" = full ]; then
  $PSQL -v ON_ERROR_STOP=1 -q <<SQL
BEGIN;
TRUNCATE juso_entrance;
INSERT INTO juso_entrance ($INSERT_COLS)
$SELECT_ROWS
ON CONFLICT (road_code, ug, bon, bu, bjd) DO NOTHING;
INSERT INTO juso_entrance_source (id, file_name, base_month, row_count, loaded_at)
VALUES (1, '$NAME', nullif('$BASE_MONTH', ''), (SELECT count(*) FROM juso_entrance), now())
ON CONFLICT (id) DO UPDATE SET file_name = EXCLUDED.file_name, base_month = EXCLUDED.base_month,
  row_count = EXCLUDED.row_count, loaded_at = EXCLUDED.loaded_at;
COMMIT;
DROP TABLE juso_entrance_stage;
ANALYZE juso_entrance;
SQL
else
  $PSQL -v ON_ERROR_STOP=1 -q <<SQL
BEGIN;
-- 34 변동은 지우고 다시 넣는다(좌표가 빠진 변동은 지워진 채로 남는다). 63 삭제는 지우기만 한다.
DELETE FROM juso_entrance e USING juso_entrance_stage s
WHERE s.mv IN ('34', '63')
  AND e.road_code = s.road_code AND e.ug = (s.ug = '1') AND e.bon = s.bon::int AND e.bu = s.bu::int AND e.bjd = s.bjd;
INSERT INTO juso_entrance ($INSERT_COLS)
$SELECT_ROWS AND mv IN ('31', '34')
ON CONFLICT (road_code, ug, bon, bu, bjd) DO UPDATE SET sido = EXCLUDED.sido, sgg_nm = EXCLUDED.sgg_nm,
  road_nm = EXCLUDED.road_nm, bld_nm = EXCLUDED.bld_nm, grp = EXCLUDED.grp, geom = EXCLUDED.geom;
INSERT INTO juso_entrance_source (id, file_name, base_month, row_count, loaded_at)
VALUES (1, '$NAME', nullif('$BASE_MONTH', ''), (SELECT count(*) FROM juso_entrance), now())
ON CONFLICT (id) DO UPDATE SET file_name = EXCLUDED.file_name,
  base_month = coalesce(EXCLUDED.base_month, juso_entrance_source.base_month),
  row_count = EXCLUDED.row_count, loaded_at = EXCLUDED.loaded_at;
COMMIT;
DROP TABLE juso_entrance_stage;
ANALYZE juso_entrance;
SQL
fi

psql_c "SELECT 'juso_entrance=' || count(*) FROM juso_entrance" >&2
psql_c "SELECT 'source=' || file_name || ' ' || coalesce(base_month, '-') || ' ' || row_count || ' ' || loaded_at FROM juso_entrance_source" >&2
