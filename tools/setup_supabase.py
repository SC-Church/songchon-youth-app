"""Supabase 첫 설정·점검·데이터 이전 (내 PC에서 실행).

1) `app` 스키마에 테이블·트리거를 만들고, Storage 에 비공개 버킷을 만듭니다.
2) 파일 업로드·서명 URL·삭제가 되는지 시험합니다.
3) --migrate 를 주면 지금 데이터(local_data 또는 --from gsheets 면 구글 시트)를
   Supabase 로 옮깁니다. --from supabase 는 .env 의 SOURCE_SUPABASE_* (다른 Supabase 프로젝트,
   예: 리전 이전)에서 옮깁니다. Supabase 에 학생이나 교사가 이미 있으면 옮기지 않습니다
   (--force 를 주면 Supabase 쪽 표를 비우고 다시 옮깁니다).
   업로드된 파일(학생 사진·영수증·자료·설교 파일)도 같은 file_id 로 옮깁니다.

사용법 (.env 에 SUPABASE_URL, SUPABASE_SERVICE_KEY, SUPABASE_DB_URL 을 먼저 넣으세요):
    python tools/setup_supabase.py                 # 스키마·버킷 준비 + 연결 점검
    python tools/setup_supabase.py --migrate       # + local_data 이전
    python tools/setup_supabase.py --migrate --from gsheets
    python tools/setup_supabase.py --migrate --from supabase
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from data.schema import TABLES  # noqa: E402
from data.supabase_store import SCHEMA, SupabaseStore, _q  # noqa: E402

# 파일 id 가 들어 있는 컬럼과 Storage 폴더 종류
FILE_COLUMNS = [("students", "photo_file_id", "photo"), ("expenses", "receipt_file_id", "receipt"),
                ("documents", "file_id", "document"), ("reports", "sermon_file_id", "sermon"),
                ("feedback", "image_ids", "feedback")]


def source_store(kind):
    if kind == "supabase":
        env = {k: os.environ.get("SOURCE_" + k, "").strip()
               for k in ("SUPABASE_DB_URL", "SUPABASE_URL", "SUPABASE_SERVICE_KEY")}
        if not all(env.values()):
            sys.exit(".env 에 SOURCE_SUPABASE_URL / SOURCE_SUPABASE_SERVICE_KEY / SOURCE_SUPABASE_DB_URL 이 필요합니다.")
        if env["SUPABASE_DB_URL"] == config.SUPABASE_DB_URL:
            sys.exit("원본과 대상 Supabase 가 같습니다.")
        return SupabaseStore(env["SUPABASE_DB_URL"], env["SUPABASE_URL"], env["SUPABASE_SERVICE_KEY"],
                             config.SUPABASE_BUCKET)
    if kind == "gsheets":
        from data.gsheets_store import GSheetStore
        return GSheetStore(config.GOOGLE_SHEET_ID, config.GOOGLE_DRIVE_FOLDER_ID)
    from data.local_store import LocalStore
    if not os.path.exists(os.path.join(config.LOCAL_DATA_DIR, "db.json")):
        sys.exit(f"{config.LOCAL_DATA_DIR}/db.json 이 없습니다.")
    return LocalStore(config.LOCAL_DATA_DIR)


def migrate(dst, src_kind, force):
    src = source_store(src_kind)
    if (dst.all("students") or dst.all("staff")) and not force:
        sys.exit("Supabase 에 학생/교사 데이터가 이미 있어 옮기지 않았습니다. "
                 "덮어쓰려면 --force 를 붙이세요.")
    if force:
        dst._run(lambda conn: conn.execute(
            "truncate " + ", ".join(_q(t) for t in TABLES) + f", {SCHEMA}._files"))
        dst.refresh()
    for t in TABLES:
        rows = src.all(t)
        for i in range(0, len(rows), 500):
            dst.insert_many(t, rows[i:i + 500])
        print(f"  {t}: {len(rows)}건")
    moved = missing = 0
    for table, col, kind in FILE_COLUMNS:
        for fid in [i for r in src.all(table) for i in (r.get(col) or "").split(",") if i]:
            item = src.read_file(fid)
            if not item:
                missing += 1
                print(f"  ! 파일 없음: {table}.{col}={fid}")
                continue
            data, mime, name = item
            dst.save_file(data, name, mime, kind, file_id=fid)
            moved += 1
    print(f"  파일: {moved}개 옮김" + (f", {missing}개 원본 없음" if missing else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--migrate", action="store_true", help="기존 데이터를 Supabase 로 옮기기")
    ap.add_argument("--from", dest="src", choices=["local", "gsheets", "supabase"], default="local")
    ap.add_argument("--force", action="store_true", help="Supabase 쪽 데이터를 지우고 다시 옮기기")
    a = ap.parse_args()
    for k in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "SUPABASE_DB_URL"):
        if not getattr(config, k):
            sys.exit(f".env 에 {k} 가 없습니다.")

    s = SupabaseStore(config.SUPABASE_DB_URL, config.SUPABASE_URL, config.SUPABASE_SERVICE_KEY,
                      config.SUPABASE_BUCKET)
    print(f"DB 연결·스키마 OK ({SCHEMA} 스키마, 테이블 {len(TABLES)}개)")
    s.ensure_bucket()
    fid = s.save_file(b"test", "connection_test.txt", "text/plain", "etc")
    assert s.read_file(fid)[0] == b"test"
    assert s.file_url(fid)
    s.delete_file(fid)
    print(f"Storage OK (비공개 버킷 '{config.SUPABASE_BUCKET}': 업로드·읽기·서명 URL·삭제)")
    if a.migrate:
        print(f"데이터 이전: {a.src} → Supabase")
        migrate(s, a.src, a.force)
        s.refresh()
        print(f"완료: 학생 {len(s.all('students'))}명, 교사 {len(s.all('staff'))}명")


if __name__ == "__main__":
    main()
