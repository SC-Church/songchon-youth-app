"""저장소 선택. 화면 코드에서는 `from data import store` 로 사용합니다."""
import logging
import threading

import config

log = logging.getLogger(__name__)
_store = None
_lock = threading.Lock()


def get_store():
    global _store
    if _store is None:
        with _lock:
            if _store is None:
                if config.DATA_BACKEND == "gsheets":
                    from .gsheets_store import GSheetStore
                    _store = GSheetStore(config.GOOGLE_SHEET_ID, config.GOOGLE_DRIVE_FOLDER_ID)
                    log.info("구글 시트 저장소 사용")
                else:
                    from .local_store import LocalStore
                    _store = LocalStore(config.LOCAL_DATA_DIR)
                    log.info("로컬 저장소 사용: %s", config.LOCAL_DATA_DIR)
    return _store


class _Proxy:
    def __getattr__(self, name):
        return getattr(get_store(), name)


store = _Proxy()
