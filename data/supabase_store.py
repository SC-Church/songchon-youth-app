"""Supabase 저장소: 데이터는 Postgres, 파일은 Supabase Storage.

- 테이블은 `app` 스키마에 TABLES 와 같은 이름으로 만듭니다. 모든 컬럼은 text 입니다.
  `app` 스키마는 Supabase 공개 API(anon 키)로 노출되지 않고, RLS 도 켜 두므로
  서버(DB 접속 문자열/secret 키)만 읽고 쓸 수 있습니다.
- 앱 시작 시 없는 테이블·컬럼·트리거를 자동으로 만듭니다 (TABLES 에 컬럼만 추가하면 됨).
- 읽기는 전체 테이블을 쿼리 한 번으로 읽어 메모리에 캐시합니다. Vercel 처럼 서버
  인스턴스가 여러 개일 수 있으므로, 요청마다 `app._meta.version`(쓰기마다 트리거가 1씩 올림)
  한 값만 확인해서 다른 곳에서 바뀌었으면 다시 읽습니다.
- 파일은 비공개 버킷에 `<종류>/<file_id><확장자>` 로 저장하고, 원래 이름·형식은
  `app._files` 에 기록합니다. 내려받기는 권한 확인 뒤 짧은 서명 URL 로 넘겨줍니다.
"""
import logging
import mimetypes
import os
import threading
import time
from urllib.parse import quote

import psycopg
import requests
from psycopg.types.json import Jsonb

import config
from .base import BaseStore, new_id, now_str
from .schema import TABLES

log = logging.getLogger(__name__)

SCHEMA = "app"
KIND_FOLDERS = {"photo": "photo", "staff_photo": "staff_photo", "receipt": "receipt",
                "document": "document", "sermon": "sermon", "team": "team", "backup": "backup", "etc": "etc"}
SIGNED_URL_SECONDS = 3600


def _q(name):
    return f'{SCHEMA}."{name}"'


class SupabaseStore(BaseStore):
    ttl = None  # 시간 대신 버전 번호로 캐시를 확인

    def __init__(self, db_url, api_url, service_key, bucket="files"):
        super().__init__()
        if not db_url:
            raise RuntimeError("SUPABASE_DB_URL 환경변수가 없습니다.")
        self.db_url = db_url
        self.api_url = (api_url or "").rstrip("/")
        self.service_key = service_key or ""
        self.bucket = bucket
        self._conn = None
        self._db_lock = threading.RLock()
        self._version = None
        self._reload = False
        self._checked_at = 0.0
        self._bucket_ok = False
        self._http = requests.Session()
        self.ensure_schema()

    # ---------------- DB 접속 ----------------
    def _connect(self):
        # Supabase 풀러(transaction 모드, 6543 포트)에서도 동작하도록 prepared statement 를 끕니다.
        return psycopg.connect(self.db_url, autocommit=True, prepare_threshold=None,
                               connect_timeout=10)

    def _run(self, fn):
        """fn(conn) 실행. 서버리스 환경에서 끊긴 연결이면 한 번 다시 접속해서 재시도."""
        with self._db_lock:
            for attempt in (1, 2):
                if self._conn is None or self._conn.closed or self._conn.broken:
                    self._conn = self._connect()
                try:
                    return fn(self._conn)
                except (psycopg.OperationalError, psycopg.InterfaceError):
                    try:
                        self._conn.close()
                    except Exception:
                        pass
                    self._conn = None
                    if attempt == 2:
                        raise

    # ---------------- 스키마 ----------------
    def ensure_schema(self):
        def work(conn):
            with conn.cursor() as cur:
                cur.execute("select table_name, column_name from information_schema.columns "
                            "where table_schema = %s", (SCHEMA,))
                have = {}
                for t, c in cur.fetchall():
                    have.setdefault(t, set()).add(c)
                cur.execute("select c.relname from pg_trigger g join pg_class c on c.oid = g.tgrelid "
                            "join pg_namespace n on n.oid = c.relnamespace "
                            "where n.nspname = %s and g.tgname = 'bump_version'", (SCHEMA,))
                triggers = {r[0] for r in cur.fetchall()}
                sql = []
                if "_meta" not in have:
                    sql.append(f"""
                        create schema if not exists {SCHEMA};
                        create table if not exists {SCHEMA}._meta (id int primary key, version bigint not null);
                        insert into {SCHEMA}._meta values (1, 0) on conflict do nothing;
                        alter table {SCHEMA}._meta enable row level security;
                        create or replace function {SCHEMA}._bump_version() returns trigger
                          language plpgsql as $$
                          begin update {SCHEMA}._meta set version = version + 1 where id = 1; return null; end $$;
                    """)
                if "_files" not in have:
                    sql.append(f"""
                        create table if not exists {SCHEMA}._files (
                          id text primary key, path text not null, name text not null default '',
                          mimetype text not null default '', size bigint not null default 0,
                          kind text not null default '', created_at text not null default '');
                        alter table {SCHEMA}._files enable row level security;
                    """)
                for t, cols in TABLES.items():
                    if t not in have:
                        defs = ", ".join(['"id" text primary key'] +
                                         [f'"{c}" text not null default \'\'' for c in cols if c != "id"] +
                                         ['"_seq" bigint generated always as identity'])
                        sql.append(f"create table if not exists {_q(t)} ({defs});"
                                   f"alter table {_q(t)} enable row level security;")
                    else:
                        for c in cols:
                            if c not in have[t]:
                                sql.append(f'alter table {_q(t)} add column if not exists "{c}" '
                                           f"text not null default '';")
                    if t not in triggers:
                        sql.append(f"create or replace trigger bump_version after insert or update or delete "
                                   f"or truncate on {_q(t)} for each statement "
                                   f"execute function {SCHEMA}._bump_version();")
                if sql:
                    log.info("Supabase 스키마 준비: %d개 변경", len(sql))
                    with conn.transaction():
                        cur.execute("\n".join(sql))
        self._run(work)

    # ---------------- 캐시 ----------------
    def _fetch_version(self):
        def work(conn):
            with conn.cursor() as cur:
                cur.execute(f"select version from {SCHEMA}._meta where id = 1")
                return cur.fetchone()[0]
        return self._run(work)

    @staticmethod
    def _request_flag(set_it=False):
        """이번 HTTP 요청에서 이미 버전을 확인했는지 (요청 밖이면 None)"""
        try:
            import flask
            if not flask.has_request_context():
                return None
            done = bool(flask.g.get("_store_checked"))
            if set_it:
                flask.g._store_checked = True
            return done
        except Exception:
            return None

    def _need_check(self):
        """요청(HTTP)마다 한 번, 요청 밖(스크립트)에서는 2초마다 버전을 확인"""
        done = self._request_flag(set_it=True)
        if done is not None:
            return not done
        if time.time() - self._checked_at > 2:
            self._checked_at = time.time()
            return True
        return False

    def _ensure(self):
        with self._lock:
            if self._data is not None:
                if self._reload:
                    self._data = None
                elif self._need_check():
                    try:
                        if self._fetch_version() != self._version:
                            self._data = None
                    except Exception as e:  # 확인 실패 시 다시 읽기 시도
                        log.warning("버전 확인 실패: %s", e)
                        self._data = None
            return super()._ensure()

    def refresh(self):
        with self._lock:
            self._reload = True
        self._ensure()

    def _load_all(self):
        parts = []
        for t in TABLES:
            parts.append(f"'{t}', (select coalesce(jsonb_agg(to_jsonb(x) - '_seq' order by x._seq), "
                         f"'[]'::jsonb) from {_q(t)} x)")
        parts.append(f"'_version', (select version from {SCHEMA}._meta where id = 1)")
        # jsonb_build_object 는 인자 100개까지 → 테이블이 많아지면 나눠서 합침
        chunks = [parts[i:i + 40] for i in range(0, len(parts), 40)]
        sql = "select " + " || ".join(f"jsonb_build_object({', '.join(c)})" for c in chunks)

        def work(conn):
            with conn.cursor() as cur:
                cur.execute(sql)
                return cur.fetchone()[0]
        res = self._run(work)
        self._version = res.pop("_version")
        self._reload = False
        self._checked_at = time.time()
        self._request_flag(set_it=True)
        data = {}
        for t, cols in TABLES.items():
            data[t] = [{c: ("" if r.get(c) is None else str(r.get(c))) for c in cols}
                       for r in res.get(t, [])]
        return data

    def _write(self, sql, params):
        """쓰기 1문장 + 버전 확인. 그 사이 다른 곳에서 쓴 것이 있으면 다음 읽기 때 전체를 다시 읽음."""
        def work(conn):
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(sql, params)
                    cur.execute(f"select version from {SCHEMA}._meta where id = 1")
                    return cur.fetchone()[0]
        expected = self._version
        v = self._run(work)
        if expected is not None and v == expected + 1:
            self._version = v
        else:
            self._reload = True

    def _append(self, table, rows):
        cols = ", ".join(f'"{c}"' for c in TABLES[table])
        self._write(f"insert into {_q(table)} ({cols}) select {cols} "
                    f"from jsonb_populate_recordset(null::{_q(table)}, %s)", (Jsonb(rows),))

    def _update_rows(self, table, rows):
        sets = ", ".join(f'"{c}" = s."{c}"' for c in TABLES[table] if c != "id")
        self._write(f"update {_q(table)} t set {sets} "
                    f"from jsonb_populate_recordset(null::{_q(table)}, %s) s where t.id = s.id",
                    (Jsonb(rows),))

    def _delete_rows(self, table, ids):
        self._write(f"delete from {_q(table)} where id = any(%s)", (list(ids),))

    # ---------------- 파일 (Supabase Storage) ----------------
    def _headers(self, extra=None):
        h = {"apikey": self.service_key}
        if self.service_key.startswith("eyJ"):  # 예전 service_role JWT 키
            h["Authorization"] = f"Bearer {self.service_key}"
        h.update(extra or {})
        return h

    def _storage(self, method, path, **kw):
        if not self.api_url or not self.service_key:
            raise RuntimeError("SUPABASE_URL / SUPABASE_SERVICE_KEY 환경변수가 없습니다.")
        r = self._http.request(method, f"{self.api_url}/storage/v1/{path}",
                               headers=self._headers(kw.pop("headers", None)), timeout=60, **kw)
        return r

    def ensure_bucket(self):
        if self._bucket_ok:
            return
        r = self._storage("GET", f"bucket/{self.bucket}")
        if r.status_code != 200:
            r = self._storage("POST", "bucket", json={"id": self.bucket, "name": self.bucket,
                                                      "public": False})
            if r.status_code not in (200, 201) and "already exists" not in r.text.lower():
                raise RuntimeError(f"Storage 버킷 생성 실패: {r.status_code} {r.text[:200]}")
        self._bucket_ok = True

    def _file_meta(self, file_id):
        def work(conn):
            with conn.cursor() as cur:
                cur.execute(f"select path, name, mimetype from {SCHEMA}._files where id = %s", (file_id,))
                return cur.fetchone()
        return self._run(work)

    def save_file(self, content, filename, mimetype, kind="etc", file_id=None):
        self.ensure_bucket()
        fid = file_id or new_id()
        mimetype = mimetype or mimetypes.guess_type(filename)[0] or "application/octet-stream"
        ext = os.path.splitext(filename)[1].lower()
        ext = ext if ext[1:].isalnum() and len(ext) <= 8 else ""
        path = f"{KIND_FOLDERS.get(kind, 'etc')}/{fid}{ext}"
        r = self._storage("POST", f"object/{self.bucket}/{path}", data=content,
                          headers={"Content-Type": mimetype, "x-upsert": "true"})
        if r.status_code not in (200, 201):
            raise RuntimeError(f"파일 업로드 실패: {r.status_code} {r.text[:200]}")

        def work(conn):
            with conn.cursor() as cur:
                cur.execute(f"insert into {SCHEMA}._files (id, path, name, mimetype, size, kind, created_at) "
                            "values (%s, %s, %s, %s, %s, %s, %s) on conflict (id) do update set "
                            "path = excluded.path, name = excluded.name, mimetype = excluded.mimetype, "
                            "size = excluded.size, kind = excluded.kind",
                            (fid, path, filename, mimetype, len(content), kind, now_str()))
        self._run(work)
        return fid

    def read_file(self, file_id):
        meta = self._file_meta(file_id)
        if not meta:
            return None
        path, name, mime = meta
        r = self._storage("GET", f"object/{self.bucket}/{path}")
        if r.status_code != 200:
            log.warning("파일 읽기 실패 %s: %s", file_id, r.status_code)
            return None
        return r.content, mime or "application/octet-stream", name

    def file_url(self, file_id, download=False):
        """권한 확인을 마친 사용자에게 줄 짧은 서명 URL (Vercel 응답 크기 제한 회피)"""
        meta = self._file_meta(file_id)
        if not meta:
            return None
        path, name, _ = meta
        r = self._storage("POST", f"object/sign/{self.bucket}/{path}",
                          json={"expiresIn": SIGNED_URL_SECONDS})
        if r.status_code != 200:
            log.warning("서명 URL 실패 %s: %s %s", file_id, r.status_code, r.text[:200])
            return None
        url = f"{self.api_url}/storage/v1{r.json()['signedURL']}"
        if download:
            url += "&download=" + quote(name)
        return url

    def delete_file(self, file_id):
        try:
            meta = self._file_meta(file_id)
            if not meta:
                return
            self._storage("DELETE", f"object/{self.bucket}", json={"prefixes": [meta[0]]})

            def work(conn):
                with conn.cursor() as cur:
                    cur.execute(f"delete from {SCHEMA}._files where id = %s", (file_id,))
            self._run(work)
        except Exception as e:  # noqa
            log.warning("파일 삭제 실패 %s: %s", file_id, e)
