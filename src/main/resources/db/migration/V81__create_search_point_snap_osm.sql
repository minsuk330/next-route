-- 검색 좌표 보정(search-point-snap)용 OSM 길과 역 구역.
-- 엔진 그래프와 같은 OSM 파일에서 tools/search-point-snap/load_osm_snap_data.sh 로 적재한다. 앱은 읽기만 한다.
-- 비어 있으면(osm_snap_source 행 없음) 보정은 아무것도 하지 않는다.

CREATE TABLE osm_walk_way (
    osm_id   bigint PRIMARY KEY,
    highway  text   NOT NULL,
    service  text,
    access   text,
    foot     text,
    bridge   text,
    tunnel   text,
    layer    text,
    covered  text,
    indoor   text,
    geom     geometry(LineString, 4326) NOT NULL
);
CREATE INDEX osm_walk_way_gix ON osm_walk_way USING gist (geom);

CREATE TABLE osm_station_area (
    osm_type char(1) NOT NULL,              -- w | r
    osm_id   bigint  NOT NULL,
    name     text    NOT NULL,              -- 이름 없는 역 구역은 적재하지 않는다
    tags     text    NOT NULL,              -- public_transport, railway, building 원문 요약
    geom     geometry(MultiPolygon, 4326) NOT NULL,
    PRIMARY KEY (osm_type, osm_id)
);
CREATE INDEX osm_station_area_gix ON osm_station_area USING gist (geom);

CREATE TABLE osm_snap_source (
    id         smallint PRIMARY KEY DEFAULT 1 CHECK (id = 1),
    pbf_name   text        NOT NULL,
    pbf_sha256 text        NOT NULL,
    loaded_at  timestamptz NOT NULL
);
