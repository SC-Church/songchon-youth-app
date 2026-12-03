"""구글 드라이브·시트 첫 설정 (내 PC에서 한 번만 실행).

1) 드라이브 폴더(GOOGLE_DRIVE_FOLDER_ID) 안에 정보별 하위 폴더를 만듭니다.
   01_데이터 · 02_학생사진 · 03_교사사진 · 04_영수증 · 05_자료실 · 06_설교 · 07_백업 · 99_기타
2) GOOGLE_SHEET_ID 가 비어 있으면 '01_데이터' 폴더에 데이터 스프레드시트를 새로 만듭니다.
3) 지금 PC의 local_data 에 있는 청소년부 데이터(부서·반·학생·교사·설정)를 시트로 옮깁니다.
   (시트에 학생이나 교사가 이미 있으면 옮기지 않습니다. --all 을 주면 출석·일정 등 모든 표를 옮깁니다.)

사용법 (.env 에 GOOGLE_OAUTH_* 와 GOOGLE_DRIVE_FOLDER_ID 를 먼저 넣으세요):
    python tools/setup_google.py
    python tools/setup_google.py --all
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from data.schema import TABLES  # noqa: E402

SHEET_NAME = "송촌장로교회_청소년부_앱데이터"
CORE = ["departments", "classes", "students", "staff", "settings"]


def main():
    copy_all = "--all" in sys.argv
    if not config.GOOGLE_DRIVE_FOLDER_ID:
        sys.exit(".env 에 GOOGLE_DRIVE_FOLDER_ID 를 넣으세요 (드라이브 폴더 주소의 folders/ 뒤 부분).")
    from googleapiclient.discovery import build
    from data.gsheets_store import FOLDER_NAMES, GSheetStore, load_credentials

    creds = load_credentials()
    drive = build("drive", "v3", credentials=creds, cache_discovery=False)
    root = drive.files().get(fileId=config.GOOGLE_DRIVE_FOLDER_ID, fields="id,name",
                             supportsAllDrives=True).execute()
    print(f"드라이브 폴더: {root['name']}")

    sheet_id = config.GOOGLE_SHEET_ID
    if not sheet_id:
        q = (f"'{root['id']}' in parents and name = '{FOLDER_NAMES['data']}' and "
             "mimeType = 'application/vnd.google-apps.folder' and trashed = false")
        found = drive.files().list(q=q, fields="files(id)", supportsAllDrives=True,
                                   includeItemsFromAllDrives=True).execute().get("files", [])
        data_folder = found[0]["id"] if found else drive.files().create(
            body={"name": FOLDER_NAMES["data"], "mimeType": "application/vnd.google-apps.folder",
                  "parents": [root["id"]]}, fields="id", supportsAllDrives=True).execute()["id"]
        sheet_id = drive.files().create(
            body={"name": SHEET_NAME, "mimeType": "application/vnd.google-apps.spreadsheet",
                  "parents": [data_folder]}, fields="id", supportsAllDrives=True).execute()["id"]
        print(f"스프레드시트를 만들었습니다: {SHEET_NAME}")

    store = GSheetStore(sheet_id, config.GOOGLE_DRIVE_FOLDER_ID)  # 탭·하위 폴더 자동 생성
    print("하위 폴더:", ", ".join(sorted(store.ensure_folders())))

    local_path = os.path.join(config.LOCAL_DATA_DIR, "db.json")
    if os.path.exists(local_path):
        if store.all("students") or store.all("staff"):
            print("시트에 이미 학생·교사 데이터가 있어 옮기지 않았습니다.")
        else:
            local = json.load(open(local_path, encoding="utf-8"))
            youth = [d for d in local.get("departments", []) if d["name"] == "청소년부"]
            keep_dept = {d["id"] for d in youth}
            for t in (TABLES if copy_all else CORE):
                rows = local.get(t, [])
                if t == "departments" and not copy_all:
                    rows = youth
                elif t == "classes" and not copy_all:
                    rows = [c for c in rows if c["dept_id"] in keep_dept]
                elif t == "settings":
                    have = {s["key"] for s in store.all("settings")}
                    rows = [s for s in rows if s["key"] not in have]
                if t == "audit_log" or not rows:
                    continue
                store.insert_many(t, rows)
                print(f"  {t}: {len(rows)}건 옮김")
            photos = [s for s in local.get("students", []) if s.get("photo_file_id")]
            if photos:
                print(f"  (참고) 학생 사진 {len(photos)}장은 옮기지 않았습니다. 앱에서 다시 올려주세요.")

    print("\n완료! Render 환경변수에 아래 값을 넣으세요:")
    print(f"GOOGLE_SHEET_ID={sheet_id}")
    print(f"GOOGLE_DRIVE_FOLDER_ID={config.GOOGLE_DRIVE_FOLDER_ID}")


if __name__ == "__main__":
    main()
