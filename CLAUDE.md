# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

Mobile-first church school (교회학교) attendance and student management web app built with **Dash + dash-bootstrap-components** on Flask. Production data lives in **Supabase** (Seoul project `ozavebjrytyfbvzljhko`: Postgres schema `app`, one text-only table per table, files in the private Storage bucket `files`); it deploys to **Vercel** (project `luke-choi/songchon-youth-app`, region `icn1`). The older Google Sheets/Drive backend still works. All UI text, comments and the README are in Korean. Keep new UI strings in Korean.

## Commands

```bash
pip install -r requirements.txt          # app deps (what Vercel installs); add requirements-google.txt for the gsheets backend/tools
python app.py                            # local dev on http://localhost:8050 (PORT, DEBUG=1 for Dash debug)
python tools/setup_supabase.py           # create schema/bucket + test Storage; --migrate [--from local|gsheets|supabase] [--force] copies data in
npx vercel deploy --prod                 # production deploy (project is linked in .vercel/; env vars live in Vercel)
python tools/check_google.py             # verify Google Sheets/Drive credentials (gsheets backend only)
```

There is no test suite, linter or build step.

**Backend selection:** `DATA_BACKEND` defaults to `supabase` if `SUPABASE_DB_URL` is set, else `gsheets` if `GOOGLE_SHEET_ID` is set, else `local`. The local `.env` points at the production Supabase project, so `python app.py` edits real data.

**Local demo mode:** with neither set, `DATA_BACKEND` is `local` and sample data is seeded into `local_data/db.json`. The current `local_data/` holds the real 2027 청소년부 roster imported with `tools/import_students_xlsx.py <year> <xlsx>` and `tools/import_staff_xlsx.py <year> <xlsx>` (source files live under `부서/<부서>/<year>/`): usernames are staff phone numbers (digits only) and the initial password is `1225`. Deleting `local_data/` reseeds demo data instead (`admin`, `head`, `teacher1`, `account`, `officer`, `worship`, password `1234`).

## Architecture

**Request flow.** `app.py` creates the Flask `server` and Dash `dash_app` (`use_pages=True`); `app = server` at the bottom is the WSGI entry Vercel runs (it cannot run the Dash object). It calls `bootstrap.init()` at import time to create the first admin and seed demo data. A `before_request` hook enforces login on every path except `PUBLIC_PREFIXES`. Login, logout, department switching (`/dept/<id>`), `/healthz` and file serving (`/file/<id>`) and the printable weekly report (`/report/print?date=`, built by `report_print.py`; users save it as PDF from the browser's print dialog because the server has no Korean fonts) and the settlement report (`/budget/print?year=`, `settlement_print.py`, same approach) are plain Flask routes, not Dash pages. The session stores only `uid`, `dept_id` and `year`; `/year/<y>` switches the school year.

**Pages.** Each file in `pages/` calls `dash.register_page(...)` and defines `layout(**kwargs)`, which runs per request. Each layout starts by checking permissions itself: `u = auth.current_user()`, then `auth.has(u, perm)`, otherwise it returns `ui.denied()`. Callbacks use `@callback` and must also recheck permissions, because the login hook only guarantees that a user is logged in. Menu entries and their required permission are listed in `NAV` in `app.py`. `suppress_callback_exceptions=True` is set because components exist only on some pages.

**Authorization (`auth.py`).** Roles are fixed (`admin`, `head`, `teacher`, `assistant`, `accountant`, `officer`, `worship`, `viewer`), and `PERMS` maps permission names to role sets. Authorization has two scopes:
- **Department:** `staff.dept_ids` is a comma-separated list. If it is empty, `admin`, `head` and `viewer` see all departments; other roles see none.
- **Class:** `teacher` and `assistant` are limited to the classes in `staff.class_ids` (see `visible_classes`, `can_view_student`, `can_attend_class`).

File access (`bootstrap.file_allowed`) works out who may see a file from where it is referenced: a student photo, an expense receipt, or a document (`officer`/`worship` accounts see only `share_officer=Y`), or a team file (`auth.can_view_group`).

**Data layer (`data/`).** All code goes through `from data import store`, a lazy proxy to one store instance. Use only the `BaseStore` interface: `all/get/find/insert(_many)/update(_many)/delete(_many)/setting/set_setting/save_file/read_file/refresh`.
- `schema.py` `TABLES` is the single source of truth for tables and columns, plus `DEFAULT_SETTINGS` and the enum lists (status values are Korean strings such as `출석`, `재적`). **Every value is stored as a string**, including numbers (`sort`, `amount`) and flags (`active`/`share_officer` are `"Y"`/`"N"`). Convert with `services.to_int` and similar helpers.
- Adding a column to `TABLES` is enough: `SupabaseStore` adds missing columns and `GSheetStore` appends missing header columns on startup. Unknown keys passed to insert/update are dropped silently.
- `BaseStore` keeps the whole dataset in memory behind an `RLock`. The Google Sheets cache expires after `CACHE_TTL` seconds; the local store never expires. Writes go to the backend immediately. A failed write invalidates the cache.
- `SupabaseStore` (`data/supabase_store.py`, psycopg via the transaction pooler with prepared statements off) loads all tables in one query. Statement-level triggers bump `app._meta.version` on every write; the store checks that version once per HTTP request (via `flask.g`) and reloads only if it changed, so multiple Vercel instances stay consistent. It creates missing tables/columns/triggers on startup and enables RLS. Files go to Storage at `<kind>/<file_id><ext>` with name/mimetype in `app._files`; `file_url()` returns a 1-hour signed URL and `/file/<id>` redirects to it (Vercel caps response bodies at 4.5 MB).
- `GSheetStore` reads every tab in one `values_batch_get` call and finds rows by their `id` column. Google Sheets write quotas are tight, so prefer `insert_many`/`update_many` over loops. `save_attendance` writes one class per call for this reason.
- Ids are 12-character hex strings (`new_id()`). `created_at` is filled in automatically when the table has that column.

**School year (학년도).** The navbar year menu sets `session["year"]` via `/year/<y>`; `auth.current_year()` falls back to `auth.default_year()` (latest year with classes, up to next year). `classes` and `students` carry `year`; each school year has its own class rows and its own copy of each student row (`students.prev_id` links to last year's row, see `services.linked_students`). `staff.years` lists the years someone serves (empty = all years). Always read classes via `auth.year_classes`/`visible_classes` and students via `services.year_students`/`visible_students`, and set `year` on every new class or student. Attendance, visits, newcomers and reports are scoped through those year-specific class/student rows, not by date. `services.start_year` copies classes/students/teacher assignments into a new year (부서·반 page). Everything in `services.SHARED_FIELDS` (photo, contacts, birth, school, consent, note …) must be identical on all of a student's year rows; only year, class, grade, status, dept and `left_at` are per-year. So edit students with `services.update_student` (it writes shared changes to every linked row), and call `services.link_students(dept_id)` after inserting students (it links the same person across years by name + birth/phone, or by a unique name exactly one grade up when those are blank, and merges their data). `tools/sync_students.py` previews/applies this to all existing rows. Photos are shared across a student's year rows, so delete them only with `services.delete_photo_if_unused`.

**Teams (임원팀·예배팀).** `/officers` and `/worship` are thin pages over the shared `team_ui.py`. Both show rows of `groups`; `auth.group_team(g)` maps `kind == "임원"` to `officers` and every other kind to `worship`. Meetings (`team_meetings`), files (`team_files`) and attendance (`team_attendance`) are keyed by `group_id` + `date`, separate from Sunday `attendance`. Check `auth.can_view_group` to read and `auth.can_run_group` to write (full roles, the matching account role, staff whose `ministry` names the team, or staff in `group_members`). Adding/removing members and creating student logins need `auth.can_manage_members` (full roles, teachers whose `ministry` names the team, and that group's 회장/부회장). Managing groups needs `groups_edit`. Accounts auto-stopped on leaving a team carry `services.AUTO_STOP` in `note`; only full roles can re-enable manually stopped ones. Student logins are `staff` rows with `student_id` set (role `officer`/`worship`, username = phone digits), created by `services.create_team_accounts`; their team access comes from `group_members` (`auth.member_teams`), contact fields sync with the student record, and `auth.account_open` blocks them once the student graduates or moves. Skip rows with `student_id` wherever `staff` means teachers.

**Plans.** Every role may add plans; editing/deleting goes through `auth.can_edit_plan` (owner by `owner_id`, or full roles).

**Budget approval.** `expenses.status` goes `요청` → `1차승인` (accountant) → `승인` (부장집사, `auth.is_head`); `반려` at either step. Only `승인` counts as spent. Use `auth.can_approve_expense` and `auth.owns_expense` (by `requested_id`), not names or roles.

**Business logic (`services.py`).** Attendance save and query; absence streaks and alerts (`absence_info`, thresholds come from settings); class move, merge and promotion (each records `class_history`, and can optionally rewrite past `attendance.class_id` so per-class stats follow the move); statistics; newcomer settlement progress; purging personal data after the retention period; image shrinking and upload saving; and `audit()`, which writes to `audit_log`. Call `sv.audit(...)` when you add a feature that views, changes or exports student personal data.

**UI helpers (`ui.py`).** Shared building blocks: `page`, `field`, `opts`, `table`, `stat_card`, `avatar`, `upload`. Bootstrap CSS and icons are bundled in `assets/` with no CDN. Asset filenames are numbered so they load in order.

## Deployment constraints

- Vercel is serverless: no persistent disk, so **never run production with the `local` backend**. All persistent state must go through `store`. Several instances may run at once, so module-level state (`_fails` login lockout) is per instance.
- Vercel limits request bodies to 4.5 MB, so production sets `MAX_UPLOAD_MB=3` (Dash uploads arrive base64-encoded).
- Keep Google libraries out of `requirements.txt` (bundle size); they live in `requirements-google.txt`.
- `.vercelignore` must keep personal data (`local_data/`, `부서/`, spreadsheets, `.env*`) out of CLI uploads.
- A Google service account cannot upload to a personal Gmail Drive (`storageQuotaExceeded`). Use OAuth refresh-token credentials in that case. `load_credentials()` tries OAuth first.
- Secrets (`.env`, `.env.local`, `client_secret*.json`, `service_account*.json`), `.vercel/` and `local_data/` are gitignored.
