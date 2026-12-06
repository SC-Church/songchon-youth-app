"""환경 변수 기반 설정."""
import os

try:  # 로컬 개발 시 .env 파일 지원 (없어도 동작)
    from dotenv import load_dotenv
    load_dotenv()
except Exception:
    pass


def _bool(name, default=False):
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "y", "on")


APP_TITLE = os.environ.get("APP_TITLE", "교회학교 출석·학생관리")
SECRET_KEY = os.environ.get("SECRET_KEY", "change-this-secret-key-in-production")

# Supabase (운영): 데이터는 Postgres, 파일은 Storage
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
SUPABASE_SERVICE_KEY = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()   # secret(service_role) 키
SUPABASE_DB_URL = os.environ.get("SUPABASE_DB_URL", "").strip()             # Postgres 접속 문자열
SUPABASE_BUCKET = os.environ.get("SUPABASE_BUCKET", "files").strip()

# 데이터 저장 방식: "supabase", "gsheets" 또는 "local".
# 비워두면 SUPABASE_DB_URL → GOOGLE_SHEET_ID 순서로 있는 것을 사용하고, 둘 다 없으면 local
GOOGLE_SHEET_ID = os.environ.get("GOOGLE_SHEET_ID", "").strip()
DATA_BACKEND = os.environ.get(
    "DATA_BACKEND",
    "supabase" if SUPABASE_DB_URL else "gsheets" if GOOGLE_SHEET_ID else "local").strip()

# 구글 드라이브 루트 폴더 (사진/영수증/자료 업로드 위치)
GOOGLE_DRIVE_FOLDER_ID = os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "").strip()

# 서비스 계정 (JSON 내용 그대로 또는 base64) / 파일 경로
GOOGLE_SERVICE_ACCOUNT_JSON = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
GOOGLE_SERVICE_ACCOUNT_FILE = os.environ.get("GOOGLE_SERVICE_ACCOUNT_FILE", "").strip()

# OAuth (개인 Gmail 계정 드라이브에 업로드할 때 권장)
GOOGLE_OAUTH_CLIENT_ID = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
GOOGLE_OAUTH_CLIENT_SECRET = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
GOOGLE_OAUTH_REFRESH_TOKEN = os.environ.get("GOOGLE_OAUTH_REFRESH_TOKEN", "").strip()

# 구글 시트 캐시 유지 시간(초). 시트를 직접 수정한 내용은 이 시간 뒤 앱에 반영됨
CACHE_TTL = int(os.environ.get("CACHE_TTL", "60"))

# 로컬(데모) 모드 데이터 폴더와 샘플 데이터 생성 여부
LOCAL_DATA_DIR = os.environ.get("LOCAL_DATA_DIR", os.path.join(os.path.dirname(__file__), "local_data"))
DEMO_SEED = _bool("DEMO_SEED", DATA_BACKEND == "local")

# 최초 관리자 계정 (관리자 계정이 하나도 없을 때 자동 생성)
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

# 교사 계정을 만들 때 비밀번호를 비워두면 쓰는 초기 비밀번호 (아이디를 비워두면 전화번호 숫자)
INITIAL_PASSWORD = os.environ.get("INITIAL_PASSWORD", "1225")

TIMEZONE = os.environ.get("TZ_NAME", "Asia/Seoul")
SESSION_DAYS = int(os.environ.get("SESSION_DAYS", "14"))
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "10"))
