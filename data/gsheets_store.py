"""구글 시트 + 구글 드라이브 저장소.

- 스프레드시트 1개 안에 테이블별 워크시트(탭)를 자동 생성합니다.
- 사진/영수증/자료 파일은 GOOGLE_DRIVE_FOLDER_ID 폴더 아래 하위 폴더에 저장합니다.
- 읽기는 전체 탭을 한 번에(batch) 읽어 메모리에 캐시하고(CACHE_TTL 초), 쓰기는 즉시 반영합니다.
"""
import base64
import io
import json
import logging
import threading
from collections import OrderedDict

import gspread
from gspread.utils import rowcol_to_a1

import config
from .base import BaseStore
from .schema import TABLES

log = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# 드라이브 폴더 안에 정보별 하위 폴더를 만들어 나눠 저장합니다 (앱 시작 시 자동 생성).
FOLDER_NAMES = {
    "data": "01_데이터",        # 앱 데이터 스프레드시트
    "photo": "02_학생사진",
    "staff_photo": "03_교사사진",
    "receipt": "04_영수증",
    "document": "05_자료실",
    "sermon": "06_설교",
    "backup": "07_백업",        # 설정 → 전체 데이터 엑셀 백업
    "team": "08_임원·예배팀",
    "etc": "99_기타",
}


def load_credentials():
    """OAuth(개인 계정) 또는 서비스 계정 자격증명을 환경변수에서 읽습니다."""
    if config.GOOGLE_OAUTH_REFRESH_TOKEN:
        from google.oauth2.credentials import Credentials
        return Credentials(
            None,
            refresh_token=config.GOOGLE_OAUTH_REFRESH_TOKEN,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=config.GOOGLE_OAUTH_CLIENT_ID,
            client_secret=config.GOOGLE_OAUTH_CLIENT_SECRET,
            scopes=SCOPES,
        )
    from google.oauth2 import service_account
    if config.GOOGLE_SERVICE_ACCOUNT_JSON:
        raw = config.GOOGLE_SERVICE_ACCOUNT_JSON
        if not raw.lstrip().startswith("{"):
            raw = base64.b64decode(raw).decode("utf-8")
        return service_account.Credentials.from_service_account_info(json.loads(raw), scopes=SCOPES)
    if config.GOOGLE_SERVICE_ACCOUNT_FILE:
        return service_account.Credentials.from_service_account_file(
            config.GOOGLE_SERVICE_ACCOUNT_FILE, scopes=SCOPES)
    raise RuntimeError(
        "구글 자격증명이 없습니다. GOOGLE_OAUTH_REFRESH_TOKEN 또는 "
        "GOOGLE_SERVICE_ACCOUNT_JSON 환경변수를 설정하세요.")


class GSheetStore(BaseStore):
    def __init__(self, sheet_id, folder_id):
        super().__init__()
        self.ttl = config.CACHE_TTL
        self.creds = load_credentials()
        self.gc = gspread.authorize(self.creds)
        self.sh = self.gc.open_by_key(sheet_id)
        self.folder_id = folder_id
        self._drive = None
        self._drive_lock = threading.Lock()
        self._subfolders = {}
        self._file_cache = OrderedDict()
        self.headers = {}
        self.ws = {}
        self._ensure_sheets()
        if self.folder_id:
            try:
                self.ensure_folders()
            except Exception as e:  # 폴더 준비 실패해도 앱은 뜨게 함 (업로드 때 다시 시도)
                log.warning("드라이브 하위 폴더 준비 실패: %s", e)

    # ---------------- 시트 ----------------
    def _ensure_sheets(self):
        existing = {w.title: w for w in self.sh.worksheets()}
        for table, cols in TABLES.items():
            ws = existing.get(table)
            if ws is None:
                ws = self.sh.add_worksheet(title=table, rows=200, cols=max(len(cols), 5))
                ws.update(values=[cols], range_name="A1", value_input_option="RAW")
                header = list(cols)
            else:
                header = [h.strip() for h in ws.row_values(1)]
                if not header:
                    ws.update(values=[cols], range_name="A1", value_input_option="RAW")
                    header = list(cols)
                missing = [c for c in cols if c not in header]
                if missing:
                    need = len(header) + len(missing)
                    if ws.col_count < need:
                        ws.add_cols(need - ws.col_count)
                    ws.update(values=[missing], range_name=rowcol_to_a1(1, len(header) + 1),
                              value_input_option="RAW")
                    header += missing
            self.ws[table] = ws
            self.headers[table] = header
        # 기본으로 생기는 'Sheet1'/'시트1' 은 그대로 둡니다.

    def _load_all(self):
        tables = list(TABLES)
        res = self.sh.values_batch_get([f"'{t}'" for t in tables])
        data = {}
        for t, vr in zip(tables, res.get("valueRanges", [])):
            values = vr.get("values", [])
            if not values:
                data[t] = []
                continue
            header = [h.strip() for h in values[0]]
            self.headers[t] = header
            rows = []
            for v in values[1:]:
                v = list(v) + [""] * (len(header) - len(v))
                row = {h: str(x) for h, x in zip(header, v) if h}
                if row.get("id"):
                    rows.append({c: row.get(c, "") for c in TABLES[t]})
            data[t] = rows
        return data

    def _row_values(self, table, row):
        return [row.get(h, "") for h in self.headers[table]]

    def _append(self, table, rows):
        self.ws[table].append_rows([self._row_values(table, r) for r in rows],
                                   value_input_option="RAW", insert_data_option="INSERT_ROWS",
                                   table_range="A1")

    def _id_rows(self, table):
        ws = self.ws[table]
        col = self.headers[table].index("id") + 1
        ids = ws.col_values(col)
        return {v: i + 1 for i, v in enumerate(ids) if i > 0 and v}

    def _update_rows(self, table, rows):
        pos = self._id_rows(table)
        last = rowcol_to_a1(1, len(self.headers[table])).rstrip("0123456789")
        body = []
        for r in rows:
            n = pos.get(r["id"])
            if not n:
                continue
            body.append({"range": f"A{n}:{last}{n}", "values": [self._row_values(table, r)]})
        if body:
            self.ws[table].batch_update(body, value_input_option="RAW")

    def _delete_rows(self, table, ids):
        pos = self._id_rows(table)
        nums = sorted({pos[i] for i in ids if i in pos}, reverse=True)
        if not nums:
            return
        sheet_id = self.ws[table].id
        reqs = [{"deleteDimension": {"range": {"sheetId": sheet_id, "dimension": "ROWS",
                                               "startIndex": n - 1, "endIndex": n}}} for n in nums]
        self.sh.batch_update({"requests": reqs})

    # ---------------- 드라이브 ----------------
    @property
    def drive(self):
        if self._drive is None:
            from googleapiclient.discovery import build
            self._drive = build("drive", "v3", credentials=self.creds, cache_discovery=False)
        return self._drive

    def ensure_folders(self):
        """정보별 하위 폴더를 한 번에 확인·생성"""
        q = (f"'{self.folder_id}' in parents and mimeType = 'application/vnd.google-apps.folder' "
             "and trashed = false")
        res = self.drive.files().list(q=q, fields="files(id,name)", pageSize=200, supportsAllDrives=True,
                                      includeItemsFromAllDrives=True).execute()
        have = {f["name"]: f["id"] for f in res.get("files", [])}
        for name in FOLDER_NAMES.values():
            if name not in have:
                have[name] = self.drive.files().create(
                    body={"name": name, "mimeType": "application/vnd.google-apps.folder",
                          "parents": [self.folder_id]}, fields="id", supportsAllDrives=True).execute()["id"]
            self._subfolders[name] = have[name]
        return dict(self._subfolders)

    def _subfolder(self, kind):
        name = FOLDER_NAMES.get(kind, "기타")
        if name in self._subfolders:
            return self._subfolders[name]
        if not self.folder_id:
            raise RuntimeError("GOOGLE_DRIVE_FOLDER_ID 가 설정되지 않았습니다.")
        q = (f"'{self.folder_id}' in parents and name = '{name}' and "
             "mimeType = 'application/vnd.google-apps.folder' and trashed = false")
        res = self.drive.files().list(q=q, fields="files(id,name)", supportsAllDrives=True,
                                      includeItemsFromAllDrives=True).execute()
        files = res.get("files", [])
        if files:
            fid = files[0]["id"]
        else:
            fid = self.drive.files().create(
                body={"name": name, "mimeType": "application/vnd.google-apps.folder",
                      "parents": [self.folder_id]},
                fields="id", supportsAllDrives=True).execute()["id"]
        self._subfolders[name] = fid
        return fid

    def save_file(self, content, filename, mimetype, kind="etc"):
        from googleapiclient.http import MediaIoBaseUpload
        with self._drive_lock:
            parent = self._subfolder(kind)
            media = MediaIoBaseUpload(io.BytesIO(content), mimetype=mimetype or "application/octet-stream",
                                      resumable=False)
            f = self.drive.files().create(body={"name": filename, "parents": [parent]},
                                          media_body=media, fields="id",
                                          supportsAllDrives=True).execute()
        return f["id"]

    def read_file(self, file_id):
        if file_id in self._file_cache:
            self._file_cache.move_to_end(file_id)
            return self._file_cache[file_id]
        with self._drive_lock:
            try:
                meta = self.drive.files().get(fileId=file_id, fields="name,mimeType",
                                              supportsAllDrives=True).execute()
                data = self.drive.files().get_media(fileId=file_id, supportsAllDrives=True).execute()
            except Exception as e:  # noqa
                log.warning("파일 읽기 실패 %s: %s", file_id, e)
                return None
        item = (data, meta.get("mimeType", "application/octet-stream"), meta.get("name", "file"))
        if len(data) < 2_000_000:
            self._file_cache[file_id] = item
            while len(self._file_cache) > 150:
                self._file_cache.popitem(last=False)
        return item

    def delete_file(self, file_id):
        try:
            with self._drive_lock:
                self.drive.files().update(fileId=file_id, body={"trashed": True},
                                          supportsAllDrives=True).execute()
        except Exception as e:  # noqa
            log.warning("파일 삭제 실패 %s: %s", file_id, e)
        self._file_cache.pop(file_id, None)
