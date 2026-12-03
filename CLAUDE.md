# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Mobile-first church school (교회학교) attendance and student management web app built with **Dash + dash-bootstrap-components** on Flask. Production data lives in a **Google Spreadsheet** (one worksheet tab per table) with uploaded files in **Google Drive**; it deploys to the **Render free plan**. All UI text, comments and the README are in Korean. Keep new UI strings in Korean.

## Commands

```bash
pip install -r requirements.txt
python app.py                      # local dev on http://localhost:8050 (DEBUG=1 enables Dash debug mode)
python tools/check_google.py       # verify Google Sheets/Drive credentials from .env
python tools/get_refresh_token.py client_secret.json   # one-time OAuth refresh-token issuance
gunicorn app:server --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT   # production (render.yaml)
```

There is no test suite, linter or build step.

**Local demo mode:** if `GOOGLE_SHEET_ID` is unset, `DATA_BACKEND` defaults to `local` and sample data is seeded into `local_data/db.json`. The current `local_data/` holds the real 2027 청소년부 roster imported with `tools/import_students_xlsx.py` and `tools/import_staff_xlsx.py`: usernames are staff phone numbers (digits only) and the initial password is `1225`. Deleting `local_data/` reseeds demo data instead (`admin`, `head`, `teacher1`, `account`, `officer`, password `1234`).

## Architecture

**Request flow.** `app.py` creates the Flask `server` and Dash `app` (`use_pages=True`), and calls `bootstrap.init()` at import time to create the first admin and seed demo data. A `before_request` hook enforces login on every path except `PUBLIC_PREFIXES`. Login, logout, department switching (`/dept/<id>`), `/healthz` and file serving (`/file/<id>`) and the printable weekly report (`/report/print?date=`, built by `report_print.py`; users save it as PDF from the browser's print dialog because the server has no Korean fonts) are plain Flask routes, not Dash pages. The session stores only `uid` and `dept_id`.

**Pages.** Each file in `pages/` calls `dash.register_page(...)` and defines `layout(**kwargs)`, which runs per request. Each layout starts by checking permissions itself: `u = auth.current_user()`, then `auth.has(u, perm)`, otherwise it returns `ui.denied()`. Callbacks use `@callback` and must also recheck permissions, because the login hook only guarantees that a user is logged in. Menu entries and their required permission are listed in `NAV` in `app.py`. `suppress_callback_exceptions=True` is set because components exist only on some pages.

**Authorization (`auth.py`).** Roles are fixed (`admin`, `head`, `teacher`, `assistant`, `accountant`, `officer`, `viewer`), and `PERMS` maps permission names to role sets. Authorization has two scopes:
- **Department:** `staff.dept_ids` is a comma-separated list. If it is empty, `admin`, `head` and `viewer` see all departments; other roles see none.
- **Class:** `teacher` and `assistant` are limited to the classes in `staff.class_ids` (see `visible_classes`, `can_view_student`, `can_attend_class`).

File access (`bootstrap.file_allowed`) works out who may see a file from where it is referenced: a student photo, an expense receipt, or a document (`officer` sees only `share_officer=Y`).

**Data layer (`data/`).** All code goes through `from data import store`, a lazy proxy to one store instance. Use only the `BaseStore` interface: `all/get/find/insert(_many)/update(_many)/delete(_many)/setting/set_setting/save_file/read_file/refresh`.
- `schema.py` `TABLES` is the single source of truth for tables and columns, plus `DEFAULT_SETTINGS` and the enum lists (status values are Korean strings such as `출석`, `재적`). **Every value is stored as a string**, including numbers (`sort`, `amount`) and flags (`active`/`share_officer` are `"Y"`/`"N"`). Convert with `services.to_int` and similar helpers.
- Adding a column to `TABLES` is enough: `GSheetStore` appends missing header columns to the sheet on startup. Unknown keys passed to insert/update are dropped silently.
- `BaseStore` keeps the whole dataset in memory behind an `RLock`. The Google Sheets cache expires after `CACHE_TTL` seconds; the local store never expires. Writes go to the backend immediately. A failed write invalidates the cache.
- `GSheetStore` reads every tab in one `values_batch_get` call and finds rows by their `id` column. Google Sheets write quotas are tight, so prefer `insert_many`/`update_many` over loops. `save_attendance` writes one class per call for this reason.
- Ids are 12-character hex strings (`new_id()`). `created_at` is filled in automatically when the table has that column.

**Business logic (`services.py`).** Attendance save and query; absence streaks and alerts (`absence_info`, thresholds come from settings); class move, merge and promotion (each records `class_history`, and can optionally rewrite past `attendance.class_id` so per-class stats follow the move); statistics; newcomer settlement progress; purging personal data after the retention period; image shrinking and upload saving; and `audit()`, which writes to `audit_log`. Call `sv.audit(...)` when you add a feature that views, changes or exports student personal data.

**UI helpers (`ui.py`).** Shared building blocks: `page`, `field`, `opts`, `table`, `stat_card`, `avatar`, `upload`. Bootstrap CSS and icons are bundled in `assets/` with no CDN. Asset filenames are numbered so they load in order.

## Deployment constraints

- Render's free-plan disk is wiped on every restart, so **never run production with the `local` backend**. All persistent state must go through `store`.
- The app runs with a single gunicorn worker (512 MB memory limit), so the module-level in-memory state (store cache, `_fails` login lockout) assumes one process.
- A Google service account cannot upload to a personal Gmail Drive (`storageQuotaExceeded`). Use OAuth refresh-token credentials in that case. `load_credentials()` tries OAuth first.
- Secrets (`.env`, `client_secret*.json`, `service_account*.json`) and `local_data/` are gitignored.
