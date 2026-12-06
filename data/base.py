"""저장소 공통 인터페이스.

앱의 모든 화면은 이 인터페이스(all/get/find/insert/update/delete/save_file/read_file)만
사용합니다. 나중에 구글 시트 대신 PostgreSQL 등으로 옮길 때는 이 클래스를 상속한
새 저장소만 만들면 됩니다.
"""
import copy
import threading
import time
import uuid
from datetime import datetime

from .schema import TABLES


def new_id():
    return uuid.uuid4().hex[:12]


def now_str():
    from zoneinfo import ZoneInfo
    import config
    return datetime.now(ZoneInfo(config.TIMEZONE)).strftime("%Y-%m-%d %H:%M:%S")


class BaseStore:
    """메모리 캐시를 가진 저장소. 하위 클래스는 _load_all/_append/_update_rows/_delete_rows 구현."""

    ttl = None  # 캐시 유지 시간(초). None 이면 무기한

    def __init__(self):
        self._lock = threading.RLock()
        self._data = None
        self._loaded_at = 0

    # ---------- 하위 클래스 구현 ----------
    def _load_all(self):
        raise NotImplementedError

    def _append(self, table, rows):
        raise NotImplementedError

    def _update_rows(self, table, rows):
        raise NotImplementedError

    def _delete_rows(self, table, ids):
        raise NotImplementedError

    def save_file(self, content, filename, mimetype, kind="etc"):
        """파일 저장 후 file_id 반환"""
        raise NotImplementedError

    def read_file(self, file_id):
        """(bytes, mimetype, filename) 반환"""
        raise NotImplementedError

    def delete_file(self, file_id):
        pass

    def file_url(self, file_id, download=False):
        """파일을 직접 내려받을 수 있는 짧은 URL (없으면 None → 앱이 read_file 로 직접 전송)"""
        return None

    # ---------- 공통 ----------
    def _ensure(self):
        with self._lock:
            expired = self.ttl is not None and time.time() - self._loaded_at > self.ttl
            if self._data is None or expired:
                data = self._load_all()
                for t in TABLES:
                    data.setdefault(t, [])
                self._data = data
                self._loaded_at = time.time()
            return self._data

    def refresh(self):
        with self._lock:
            self._data = None
        self._ensure()

    def all(self, table):
        with self._lock:
            return copy.deepcopy(self._ensure()[table])

    def get(self, table, rid):
        if not rid:
            return None
        with self._lock:
            for r in self._ensure()[table]:
                if r.get("id") == rid:
                    return dict(r)
        return None

    def find(self, table, **filters):
        rows = self.all(table)
        return [r for r in rows if all(str(r.get(k, "")) == str(v) for k, v in filters.items())]

    @staticmethod
    def _normalize(table, row):
        cols = TABLES[table]
        out = {c: "" for c in cols}
        for k, v in row.items():
            if k in out:
                out[k] = "" if v is None else str(v)
        return out

    def insert(self, table, row):
        return self.insert_many(table, [row])[0]

    def insert_many(self, table, rows):
        if not rows:
            return []
        norm = []
        for r in rows:
            r = dict(r)
            r.setdefault("id", new_id())
            if not r.get("id"):
                r["id"] = new_id()
            if "created_at" in TABLES[table] and not r.get("created_at"):
                r["created_at"] = now_str()
            norm.append(self._normalize(table, r))
        with self._lock:
            self._ensure()
            try:
                self._append(table, norm)
            except Exception:
                self._data = None
                raise
            self._data[table].extend(copy.deepcopy(norm))
        return norm

    def update(self, table, rid, changes):
        res = self.update_many(table, [(rid, changes)])
        return res[0] if res else None

    def update_many(self, table, updates):
        """updates: [(id, {col: value}), ...]"""
        if not updates:
            return []
        with self._lock:
            data = self._ensure()[table]
            index = {r["id"]: r for r in data}
            changed = []
            for rid, ch in updates:
                r = index.get(rid)
                if r is None:
                    continue
                for k, v in ch.items():
                    if k in TABLES[table] and k != "id":
                        r[k] = "" if v is None else str(v)
                changed.append(dict(r))
            if changed:
                try:
                    self._update_rows(table, changed)
                except Exception:
                    self._data = None  # 캐시와 원본이 달라졌을 수 있으므로 다시 읽기
                    raise
            return changed

    def delete(self, table, rid):
        self.delete_many(table, [rid])

    def delete_many(self, table, ids):
        ids = [i for i in ids if i]
        if not ids:
            return
        with self._lock:
            self._ensure()
            try:
                self._delete_rows(table, ids)
            except Exception:
                self._data = None
                raise
            s = set(ids)
            self._data[table] = [r for r in self._data[table] if r.get("id") not in s]

    # 설정값
    def setting(self, key, default=None):
        from .schema import DEFAULT_SETTINGS
        for r in self.all("settings"):
            if r.get("key") == key:
                return r.get("value")
        return DEFAULT_SETTINGS.get(key, default)

    def set_setting(self, key, value):
        rows = self.find("settings", key=key)
        if rows:
            self.update("settings", rows[0]["id"], {"value": value})
        else:
            self.insert("settings", {"key": key, "value": value})
