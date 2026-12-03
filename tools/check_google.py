"""구글 연결 점검: python tools/check_google.py  (.env 또는 환경변수 필요)
시트 탭 생성, 드라이브 업로드/삭제가 되는지 확인합니다."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config  # noqa: E402
from data.gsheets_store import GSheetStore  # noqa: E402

s = GSheetStore(config.GOOGLE_SHEET_ID, config.GOOGLE_DRIVE_FOLDER_ID)
print("시트 연결 OK, 탭:", ", ".join(s.ws))
fid = s.save_file(b"test", "connection_test.txt", "text/plain", "etc")
print("드라이브 업로드 OK:", fid)
s.delete_file(fid)
print("드라이브 삭제 OK — 준비 완료!")
