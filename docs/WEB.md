# Scheduling Website

## Scheduling sessions and timetable schemes

### Manual timetable adjustments

In timetable preview, drag a lesson to a target start-period cell, or click/focus a lesson and choose a day, start period, and room in **手动调课**. Click **校验并另存调课方案** to commit. The whole consecutive lesson moves together within its original teaching week; course identity, teacher, class, and duration cannot be changed through this control. Dropping only selects a target, not an immediate save.

`POST /api/runs/<id>/adjust` accepts `{event_id, day, period_start, room_id}`. The server edits a copy of the stored result and independently audits the entire timetable against that run's immutable input snapshot, including conflicts, allowed times/rooms, capacity, aggregate hard rules, and existing locks. Invalid moves return 422 with reasons and do not create a scheme. Valid moves atomically create a new run and scheme named **手动调课**, preserving the original session settings and original scheme. The result's `adjustment.parent_run_id` records lineage. Open the original scheme from management to return to the previous result.

Manual moves do not rerun optimization or recompute soft-constraint scores. Stale scores are removed and explicitly marked `soft_evaluation_status=not_recomputed_after_manual_edit`. Changing other weeks, swapping multiple lessons atomically, and moving currently unassigned events are not supported by this initial editor.

### Drag-and-drop file import

#### Optional Jev semantic header mapping

The import page includes an opt-in Jev switch. Exact aliases and system field names are resolved locally. Only unknown column labels are sent to `https://openrouter.ai/api/alpha/decisions`; filenames, data rows, and session contents are not sent. Do not put personal information in column labels. The provider may charge for requests. This is a Python Decisions adapter, not an installation of the Jev Arena comparison application. Protocol reference: https://github.com/NanmiCoder/jev-arena/blob/main/src/backends/jev.mjs.

Set `OPENROUTER_API_KEY` in the server process environment using your preferred secret manager, then restart the website. Optional `JEV_MODEL` defaults to `typesafe/jev-1.13`; availability depends on the account. Do not commit the key or paste it into the browser or chat. This application does not automatically load `.env` files. The key is never returned by the status API or saved in a session. No additional Python package is required.

`GET /api/import/jev-status` exposes only configuration availability, model, data scope, and the confidence gate. Multipart previews accept `use_jev=true` (default false). With Jev enabled, each import accepts one file and at most eight unknown labels, each at most 80 characters. One bounded request classifies those labels into controlled schema fields plus an `unmapped` option; it does not generate records or infer missing values. Selecting the table type explicitly narrows the candidate fields. File-type detection still uses field signatures after mapping.

Mappings below confidence 0.85, missing/invalid responses, and duplicate targets are rejected. The threshold is a conservative initial product setting, **not a measured accuracy guarantee**; users must review even accepted mappings. For uncertain labels, rename the source column to an explicit system field and retry. Preview shows mapping source, confidence, model, and provider-reported request cost when available (otherwise unknown). A failed preview may still incur provider charges. Nothing is persisted until normal session confirmation succeeds.

Requests time out after 25 seconds and are not retried automatically. Redirects are refused to avoid forwarding credentials. No-key and network-error cases leave session data unchanged; turning the switch off retains local-rule import. Tests mock the Decisions service to cover the protocol, privacy boundary, and failures; a real authenticated run remains necessary to verify account/model availability and actual mapping quality on your data.

Open **导入数据** or **导入文件**, then drop or select CSV, TSV, or a full configuration JSON. UTF-8 (with or without BOM) and GB18030 text are supported. Excel workbooks must first be saved as CSV; XLS/XLSX, SQL, PDF, and arbitrary prose are not parsed. Up to 10 files and a total HTTP request of 2 MB are accepted; each file is limited to 1.5 MB and each table to 100 rows.

CSV/TSV rows are appended to the current session's tasks, rooms, forbidden settings, or special rules. The type is detected from headers or selected explicitly. Full JSON replaces the configuration and must be imported alone. The preview shows recognized header mappings, row counts, and the normalized configuration. Confirmation saves through the version-checked session API; preview never writes to MySQL. Existing timetable schemes remain unchanged. Duplicate IDs and unknown columns are rejected, not silently overwritten or discarded.

Use system field names or the Chinese header examples in the import panel. Keep IDs as text; leading zeros are preserved. List cells accept semicolon-separated values or JSON arrays. Nested fields such as `time_constraint` use JSON objects (quote/escape them using standard CSV rules). Task imports require explicit `week_hours` such as `1-2:2`; missing required data is not inferred. For an empty session, import task and room files together so cross-record validation can pass. `POST /api/import/preview` accepts multipart `files`, JSON-string `config`, and optional `target` (`auto`, `tasks`, `rooms`, `forbidden_settings`, or `special_rules`).

Workspace settings belong to a **scheduling session**, not to a timetable scheme. Each session owns its teaching tasks, rooms, constraints, and configuration revisions. Select or copy a session from the workspace selector; select **新会话** to start an empty session. Save the settings before generating a timetable (the run button saves automatically).

Each successful or partial generation is a separate **timetable scheme** with an immutable input snapshot and result. Open **方案管理** within the selected session to rename, favorite, archive, restore, preview, or export schemes. Archiving hides a scheme by default without deleting its data; enable the archived filter to restore it. Infeasible, timed-out, and failed runs remain in run history rather than the scheme list. Editing session settings never rewrites existing schemes.

Session APIs use `/api/sessions`, `/api/sessions/<id>`, and `/api/sessions/<id>/runs`. Scheme management uses `GET /api/sessions/<id>/schemes` and `PUT /api/schemes/<run_id>` with `{name, favorite, archived}`. Existing `/api/plans` configuration endpoints remain compatible aliases. Existing `web_plans` rows are treated as sessions; `web_runs` preserves snapshots and results; the additive `web_scheme_meta` table stores scheme names, favorites, and archive state. No existing data is deleted or renamed during initialization.

The website wraps the personal scheduling component with Python/Flask APIs, MySQL persistence, and a Chinese-language configuration interface. It supports creating, copying, importing, editing, and versioning plans; scheduling; inspecting weekly timetables by class, teacher, or room; locking previous assignments; viewing run history; and exporting JSON.

The original `app/` models, genetic algorithm, LSTM code, routes, and `run.py` are retained. The new `scheduling_module/` implements a **constraint adapter** using OR-Tools CP-SAT. It completes rule execution that was missing from the original implementation. Web results identify the engine as `constraint_adapter_cp_sat`; they are not represented as output from the original genetic/LSTM pipeline. The new website runs separately on port 5050; the original entry point is unchanged.

## Start on this workstation

From the project directory:

```bash
.venv/bin/python scripts/dev.py
```

Open <http://127.0.0.1:5050>. The launcher starts the already initialized project-local MySQL on port 3307 when necessary, and then starts Flask. If the site is already running, it reports that port 5050 is occupied. Ctrl-C stops only processes started by that launcher.

The local MySQL binaries and data are in `.runtime/`, which is ignored by Git. Application and local administrator passwords are randomly generated and saved in `.runtime/web-db.json` and `.runtime/mysql-admin.json` with owner-only permissions. No password needs to be pasted into a browser.

## Set up on another machine

Python 3.12 was used for verification. Create a virtual environment and install:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-web.txt
```

Use an existing MySQL 8 instance, create a dedicated database and account, and set `SCHEDULER_DATABASE_URL`. For example, in a MySQL administrator session:

```sql
CREATE DATABASE scheduler_web CHARACTER SET utf8mb4;
CREATE USER 'scheduler'@'localhost' IDENTIFIED BY 'replace-with-your-password';
GRANT ALL PRIVILEGES ON scheduler_web.* TO 'scheduler'@'localhost';
```

```bash
export SCHEDULER_DATABASE_URL='mysql+pymysql://scheduler:URL_ENCODED_PASSWORD@localhost:3306/scheduler_web'
.venv/bin/python -m webapp.server
```

Alternatively, this workstation was verified using the official MySQL 8.0.46 macOS ARM64 archive. After extracting it under `.runtime/`, the one-time initialization commands are:

```bash
.runtime/mysql-8.0.46-macos15-arm64/bin/mysqld --no-defaults \
  --initialize-insecure --basedir="$PWD/.runtime/mysql-8.0.46-macos15-arm64" \
  --datadir="$PWD/.runtime/mysql-local"
.venv/bin/python scripts/dev.py
```

The launcher calls `scripts/bootstrap_web_db.py` on first setup to create the dedicated application database/user and assign random passwords, including a password for the initially empty local root account. Initialization must only be used with a fresh project-specific data directory. Do not reinitialize an existing database.

The application creates `web_plans` and `web_runs` (InnoDB). Plan configurations and immutable run snapshots/results use native MySQL JSON columns. Existing legacy academic tables are not overwritten or imported automatically.

## Try the sample

1. The initial page contains a six-task, three-room, two-week example.
2. Inspect teaching tasks, room resources, and the constraints tabs.
3. Click **开始排课**. The configuration is validated and saved to MySQL before execution.
4. The result contains **16 of 16 weekly events / 32 of 32 periods**. The result includes a separate hard-constraint audit.
5. Filter by week, class, teacher, or room. Download JSON or load the result as locked assignments for another run.

Example files:

- [`../example/input/web_sample.json`](../example/input/web_sample.json): complete web configuration;
- [`../output/web_sample_result.json`](../output/web_sample_result.json): actual output exported through the HTTP/MySQL workflow.

To reproduce the HTTP run while the website is running:

```bash
.venv/bin/python scripts/web_smoke.py
```

This creates a named demonstration plan, retains its history in MySQL, and refreshes the two example files above. The older 1,365-task SQL example and offline generator remain separate; the web importer accepts the documented JSON contract, not an arbitrary SQL dump.

## Configurable constraints

The input schema is returned by `GET /api/schema`. Unknown fields, unknown rule types, invalid ranges, missing rule targets, duplicate IDs, and inconsistent teaching hours are rejected rather than silently ignored.

### Basic settings

| Legacy field | Website behavior |
|---|---|
| `min_unit` | `class`: prevent class conflicts. `student`: prevent conflicts using explicit `student_ids`; every task must supply them. Teacher/room conflicts are always prohibited. |
| `enforce_capacity` | When enabled, room capacity must be at least the task's class size. |
| `centralize_class_classrooms` | Penalize distinct rooms used by each class. |
| `centralize_teacher_classrooms` | Penalize distinct rooms used by each teacher. |
| `consecutive_settings` | Per-length enable switch and permitted start periods; per-course default block length. The UI provides period checkboxes plus advanced JSON. |
| `consecutive_arrangement` | Consecutive theory/practice blocks of the same course, class composition, week, and weekly meeting index. Theory is first. Applies when both blocks are scheduled. |
| `remainder_handling` | `split`: create a shorter remainder block; `reject`: report non-divisible weekly hours. No hours are silently discarded. |
| `use_fixed_classroom` | Enforce the task's `fixed_classroom` where supplied. |
| `clear_existing_schedule` | When false, retain all positions in `existing_schedule`. Incompatible locks produce an error or infeasible result. |

Consecutive settings accept numeric keys and the original `two_periods` through `eight_periods` aliases. Example:

```json
{
  "2": {"enabled": true, "start_periods": [1, 3, 5, 7]},
  "MATH": {"periods": 2}
}
```

An omitted length has no extra start-period restriction. Blocks may not cross morning/afternoon/evening boundaries. To enable a 9–10 evening block, add evening periods, increase the teacher evening limit, and allow start period 9.

### Tasks and time framework

Task settings include campus, class size, week/hour pattern, consecutive periods, assigned room, room type, building, fixed time, teacher, classes/students/roles, and priority. Assigned location/type conditions are applied together as hard requirements; an impossible combination is not relaxed automatically.

`assigned_time` is structured as `{"day": 2, "period": 3}`. Teacher/room/course IDs are strings to preserve leading zeroes. The adapter uses `class_ids` in place of the legacy comma-separated `class_composition`. Student lists are required only for student-level scheduling or student rules.

`week_hours` accepts `1-2:4` or comma-separated segments. With `open_hours`, omitted portions are supported:

- `:2`: allocate up to two periods per week, with an exact shorter final week if necessary;
- `1-3:` or `:`: distribute the exact total across the specified weeks;
- a complete pattern plus `open_hours`: totals must agree.

This makes the required teaching hours explicit instead of relying on ambiguous or inconsistent legacy `schedule_hours`/`total_hours` values. A full original task/SQL dump is not the website JSON contract.

All `ClassSchedule` fields are editable: morning/afternoon/evening counts and start times, period duration, and break duration. Counts must sum to the total and clock intervals may not overlap or cross midnight. Result timetables display times using the saved run snapshot, even after the current plan changes.

### Forbidden settings

Hard time bans support `school`, `teacher`, `class`, `student`, `course`, `classroom`, and `role`. Empty week/day/period arrays mean all values in that dimension. Populated dimensions are combined with AND. A ban blocks an event if any occupied period intersects it. `reason` is retained for diagnostics.

### Priority settings

Class department, teaching department, major, hour type, and course nature preferences influence which events are kept when partial scheduling is allowed. Task priorities also contribute. Room utilization weight scales capacity-fit penalties; course distribution weight scales each class's weekly max-minus-min daily load, including empty days.

Scheduling first maximizes assigned periods. A second pass holds that count fixed and optimizes priorities and soft costs. Soft preferences cannot reduce the best completion count found by the first pass. Time limits may prevent proof of global optimality; both phase statuses are exported. Equal-quality results are not guaranteed to have identical placements.

### Time constraints

All original load fields are implemented: teacher daily/weekly maxima and morning/afternoon/evening maxima. The sports-only-afternoon, no-class-after-sport, and labs-only-evening switches are implemented using explicit task `category` values, not guesses from course names.

`is_hard_constraint` applies to this group. When false, violations incur the group's `priority` weight. A zero period-group maximum forbids that group when hard, or penalizes each period there when soft.

### Special rules

The original generic `rule_type` did not enumerate executable operations. The adapter provides these explicit operations. All support the original entity fields, description, priority (1–10), and `is_hard_constraint` toggle:

| `rule_type` | Parameters | Behavior |
|---|---|---|
| `prefer_time` | `time_constraint: {weeks, days, periods}` | Require/prefer the whole event inside the selected window. |
| `avoid_time` | `time_constraint: {weeks, days, periods}` | Prohibit/penalize intersection with the selected window. |
| `location` | `location_constraint` | Require/prefer a room ID/name, building, or campus. |
| `max_daily_periods` | `time_constraint: {value: N}` | Cap/penalize the selected entity's total daily periods. |
| `min_day_gap` | `time_constraint: {value: N}` | Require/prefer separation of different weekly events for that entity by at least N days. |

Other rule types are rejected. Arbitrary prose or code is not interpreted as an executable constraint. `entity_name` and `description` are descriptive, while `entity_type` and `entity_id` select the target.

## HTTP API

| Method / route | Purpose |
|---|---|
| `GET /api/health` | Verify real MySQL connection and engine identity |
| `GET /api/schema` | Full input JSON Schema |
| `GET /api/sample` | Small complete example configuration |
| `POST /api/validate` | Validate configuration and expand weekly events |
| `GET /api/plans` | List saved plans |
| `POST /api/plans` | Create a plan from the configuration JSON |
| `GET /api/plans/{id}` | Load a plan and revision |
| `PUT /api/plans/{id}` | Update with `{revision, config}`; stale revision returns 409 |
| `POST /api/plans/{id}/runs` | Run the saved revision and persist its input snapshot/result |
| `GET /api/plans/{id}/runs` | Run history |
| `GET /api/runs/{id}` | Run detail including input snapshot |
| `GET /api/runs/{id}/export` | Download the result JSON |

Configuration errors return 422. A solver result can be `complete`, `partial`, `infeasible`, or `unknown`. Partial means required events remain unassigned. Infeasible is returned only when the solver proves the hard model infeasible; unknown means no solution was found before the limit. Failures are not presented as successful timetables.

## Verification and operational limits

```bash
.venv/bin/python -m pytest tests/test_web_scheduler.py -q
TEST_MYSQL=1 .venv/bin/python -m pytest tests/test_web_scheduler.py -q
```

39 tests cover rule scopes, soft/hard switching, capacity/location/time requirements, student conflicts, teacher limits, sports/lab restrictions, consecutive blocks, hour inference, legacy aliases, lock preservation, independent result audits, input rejection, and the real MySQL API lifecycle. The database test deletes only the test plan/run that it creates.

The interface was also exercised in a browser: save/run/display, infeasible daily limit, then successful scheduling after converting that limit to a soft preference.

This delivery is a **local single-workspace website**. It binds to loopback and has no multi-user authentication. For an Internet-facing deployment, add authentication/authorization and a production WSGI server. The present HTTP run is synchronous with a bounded solver budget (up to 30 seconds, excluding model construction). Interactive runs are limited to 100 tasks, 100 rooms, 600 weekly events, and 100,000 candidate positions. Large institutional datasets need batching or a background-job worker. The original team project's scope statement in the README still applies.
