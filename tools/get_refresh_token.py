"""구글 OAuth 리프레시 토큰 발급 도우미 (내 PC에서 한 번만 실행).

사용법:
  1) pip install google-auth-oauthlib
  2) 구글 클라우드 콘솔에서 내려받은 OAuth 클라이언트 파일(데스크톱 앱)을 client_secret.json 으로 저장
  3) python tools/get_refresh_token.py client_secret.json
  4) 브라우저에서 교회 구글 계정으로 로그인·허용 → 화면에 출력된 3개 값을 Render 환경변수에 입력
"""
import json
import sys

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPES = ["https://www.googleapis.com/auth/spreadsheets", "https://www.googleapis.com/auth/drive"]


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "client_secret.json"
    flow = InstalledAppFlow.from_client_secrets_file(path, SCOPES)
    creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
    info = json.load(open(path, encoding="utf-8"))
    info = info.get("installed") or info.get("web") or {}
    print("\n아래 값을 Render 환경변수에 넣으세요 (다른 사람에게 보여주지 마세요)\n")
    print("GOOGLE_OAUTH_CLIENT_ID=" + info.get("client_id", ""))
    print("GOOGLE_OAUTH_CLIENT_SECRET=" + info.get("client_secret", ""))
    print("GOOGLE_OAUTH_REFRESH_TOKEN=" + (creds.refresh_token or "(발급 실패 - prompt=consent 로 다시 시도)"))


if __name__ == "__main__":
    main()
