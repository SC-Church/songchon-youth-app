"""로컬(데모) 저장소: JSON 파일 하나와 파일 폴더에 저장.

구글 계정 없이 PC에서 바로 체험할 때 사용합니다.
주의: Render 무료 서버는 디스크가 재시작 때마다 초기화되므로 운영에는 구글 시트 모드를 쓰세요.
"""
import json
import mimetypes
import os

from .base import BaseStore, new_id
from .schema import TABLES


class LocalStore(BaseStore):
    ttl = None

    def __init__(self, folder):
        super().__init__()
        self.folder = folder
        self.files_dir = os.path.join(folder, "files")
        os.makedirs(self.files_dir, exist_ok=True)
        self.path = os.path.join(folder, "db.json")

    def _load_all(self):
        if os.path.exists(self.path):
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        return {t: [] for t in TABLES}

    def _flush(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    # 데이터는 BaseStore 가 메모리에서 갱신한 뒤 저장해야 하므로 후처리로 flush
    def _append(self, table, rows):
        pass

    def _update_rows(self, table, rows):
        self._flush()

    def _delete_rows(self, table, ids):
        pass

    def insert_many(self, table, rows):
        res = super().insert_many(table, rows)
        with self._lock:
            self._flush()
        return res

    def delete_many(self, table, ids):
        super().delete_many(table, ids)
        with self._lock:
            self._flush()

    def save_file(self, content, filename, mimetype, kind="etc"):
        fid = new_id()
        safe = "".join(c for c in filename if c.isalnum() or c in "._-") or "file"
        path = os.path.join(self.files_dir, f"{fid}__{safe}")
        with open(path, "wb") as f:
            f.write(content)
        return fid

    def _path(self, file_id):
        for name in os.listdir(self.files_dir):
            if name.startswith(file_id + "__"):
                return os.path.join(self.files_dir, name)
        return None

    def read_file(self, file_id):
        p = self._path(file_id)
        if not p:
            return None
        with open(p, "rb") as f:
            data = f.read()
        name = os.path.basename(p).split("__", 1)[1]
        return data, (mimetypes.guess_type(name)[0] or "application/octet-stream"), name

    def delete_file(self, file_id):
        p = self._path(file_id)
        if p:
            os.remove(p)
