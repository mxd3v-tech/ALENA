# API Reference (`/api/v1`)

This reference covers the `main` branch of **АЛЁНА**.
Successful requests return JSON except for HTML reports and PDF exports.
[Руководство по API на русском языке](https://github.com/mxd3v-tech/ALENA/wiki/API).

## Authentication

- **API key.** Send `X-API-Key: <key>`. In **Пользователи → Права и пароль**,
  enable **Пользоваться API по ключу** (`use_api`) and select **Выдать ключ API**.
  Copy the key immediately. Reissuing it invalidates the previous key.
  `AU_API_KEY` is assigned to the first administrator only during bootstrap.
- **Browser session.** Use a valid session cookie after completing any
  required password change. This method does not require `use_api`. For
  `POST`, `PATCH` and `DELETE`, pass the session token from `<meta name="csrf-token">`
  in the `X-CSRF-Token` header or the `csrf_token` form field. A missing or
  invalid token returns HTTP `403` with the following body.

  ```json
  { "error": "Сессия устарела – обновите страницу и повторите действие." }
  ```

A nonempty `X-API-Key` takes precedence over a session cookie and requires no
CSRF token. An invalid key never falls back to the session. A blocked account
cannot use either method.

A password change revokes other browser sessions and refreshes the current
session and CSRF token. An administrator reset or account block revokes all
browser sessions for that account. API keys have a separate lifecycle.

A rejected key or a request without either credential returns HTTP `401`.

```json
{ "error": "Не авторизовано: передайте заголовок X-API-Key или войдите в сессию." }
```

Use the HTTP status code to handle errors. The response includes `error` and
may include a numeric `status` for errors such as a missing route or job.

### Roles and visibility

Every authenticated request acts on behalf of one account. The same visibility
rules apply to both roles, `teacher` and `admin`.

| Operation | Default scope | Effect of `see_all` |
|---|---|---|
| List or read jobs, HTML and PDF | Own jobs | All jobs |
| List fingerprint metadata via `GET /memory` | Own entries and fingerprints shared by group policy | All entries |
| Compare with the whole accessible archive | Own entries and fingerprints shared by group policy | No change |
| Compare within a section | Personal or group entries in the selected section and its assignments | No change |

Administrators manage teacher groups at `/admin/teams`. Group membership
alone grants no access to colleagues' job history. Reviewing a job outside
the caller's scope returns HTTP `403`.

```json
{ "error": "Эта проверка принадлежит другому преподавателю." }
```

- `run_checks` allows starting checks, managing personal sections and moving own jobs. Revoking it leaves read access intact.
- Only a job's owner can cancel it. No deletion permission is required.
- `delete_own` covers the caller's own jobs and bulk cleanup of their own data.
- The `admin` role and `delete_all` together allow deletion of other teachers'
  jobs and global cleanup. `see_all` does not grant deletion rights.
- `manage_base` is required for individual fingerprint deletions. Deleting a
  colleague's fingerprint also requires `admin` and `delete_all`.

## Base URL

```
http://<host>:5000/api/v1
```

## Endpoints

### GET `/health`
Public liveness check. `db` indicates that `DATABASE_URL` is nonempty.
`weasyprint` indicates that WeasyPrint loaded at startup. This endpoint
does not test a database query or a PDF conversion. The separate `/health`
route outside the API returns only `{"ok": true}`.

```json
{ "ok": true, "weasyprint": true, "db": true }
```

### Personal and group sections

`GET /sections` lists the caller's personal sections and those of their groups,
including empty sections. Group sections have an empty `owner` and a nonempty
`team_id`. Their labels include the group name. The teacher who starts a job
always owns the job and its fingerprints.

`GET /section-groups` lists the caller's groups with `team_id`, `name`, `sharing`
and `can_edit`. The `sections` policy shares only fingerprints filed in that
group's sections. The `all` policy shares the members' entire archives,
including other courses. Old groups keep `all`. New groups default to `sections`.
Group grants combine and do not duplicate results.

Personal section edits and job moves require `run_checks`. Administrators can
manage all group structures. Designated group managers need `run_checks`.
Using a group section for a job or move requires membership and `run_checks`.
Send JSON or form fields.

| Method and path | Request and result |
|---|---|
| `POST /sections` | Send `name` and optional `team_id` for a group course. Use `parent_id` for an assignment. If omitted, `team_id` is inherited from the parent or defaults to personal at the top level. Returns the new section with HTTP `201`. |
| `PATCH /sections/<section_id>` | Send `name` to rename the section. Returns the updated section. |
| `DELETE /sections/<section_id>` | Unfiles the jobs and fingerprints, preserving reports. Returns `409` if there are nested sections or running jobs. |
| `PATCH /jobs/<job_id>/section` | Send `section_id` to move a job with its fingerprints. Use an empty string to unfile it. Returns `409` for a running job. |

Section names contain 1–100 printable characters after whitespace normalization.
Names must be unique within the same parent and account or group, ignoring case.
Invalid names, cross-group parents and attempts to change a section's group
return `400`. Unavailable targets return `404`. A member without management
permissions receives `403` on edits.
Moves and deletions return `{"ok": true}`. A section object looks like this.

```json
{
  "section_id": "bc67d22188a848cd9a39eed5a6ed405e",
  "owner": "sokolova",
  "team_id": "",
  "name": "Базы данных",
  "parent_id": "",
  "label": "Базы данных"
}
```

### POST `/jobs`
Send `multipart/form-data`. Repeat the `files` field for multiple files.

| Field | Type | Behaviour |
|---|---|---|
| `files` | file(s) | Required. PDF, DOCX, ODT, DOC or ZIP. LibreOffice converts Office documents to PDF. Unsupported names and nested ZIP files are skipped. A document that fails to convert or open gets its own error in the completed job. |
| `mode` | string | `full` (default) compares text and images and checks the selected criteria. `gost_only` skips both comparisons. |
| `section_id` | string | File the job and any saved fingerprints in a personal or group section. Omit or leave empty to keep it unfiled. An unavailable section returns `400`. |
| `comparison_scope` | string | `section` searches the selected assignment or course and its children. `course` expands an assignment to its parent course. Both require `section_id`. `all` searches the full accessible archive. `batch` skips the archive. The default is `section` for a filed job and `all` otherwise. Invalid combinations return `400`. `use_memory=0` forces `batch`. In `gost_only` there is no comparison. |
| `standard` | string | One standard per batch. Use `7.32-2017` (default) for reports or `7.0.97-2025` for organizational and administrative documents (beta). |
| `document_type` | string | For `7.0.97-2025` choose `generic` (default), `letter`, `order`, `protocol` (minutes), `act` or `certificate`. |
| `long_term` | boolean | For `7.0.97-2025`, set to `1` for documents kept over ten years. Raises the minimum left margin from 20 to 30 mm. Defaults to `0`. Application retention is unchanged. |
| `threshold` | float | Text similarity in `full`, from `0` to `1`. Finite values are clamped to this range. Missing, invalid and nonfinite values use `0.6`. The response expresses this as a percentage, e.g. `60`. |
| `gost` | string | Comma-separated codes, e.g. `S1,S5A,F7` for reports or `D1,D6,D7` for business documents. Unknown and inapplicable codes are ignored. Omit for all applicable criteria. An empty selection disables GOST in `full` and is invalid in `gost_only`. |
| `use_memory` | string | Defaults to `1`. In `full`, use `0`, `false`, `no` or `off` to compare only within the batch. Ignored in `gost_only`. |
| `save_memory` | boolean | Store normalized text and image fingerprints with thumbnails for future comparisons. Defaults to `1` for `7.32-2017` and `0` for `7.0.97-2025`. Independent of `mode` and `use_memory`. The history entry and report are still stored when this is off. |
| `weights` | string | Example `S2:50,F1:100` or `D1:50,D7:100`. Only scored codes applicable to the document type are accepted. Values are rounded and clamped to 0–100. If at least one valid entry is supplied, unlisted codes get 100. Otherwise the administrator's weights apply. If all selected weights are zero, the criteria count equally. |
| `scale` | integer | 2–100. Omit to use the administrator's scale (initially 100). A scale of 100 displays percentages only. Invalid or out-of-range values fall back to 100. |

The default threshold and criteria in **Настройки** prefill the web form.
API clients that want those same values should send them explicitly.
Boolean fields accept `1`, `true`, `yes`, `on` and `0`, `false`, `no`, `off`.

Criterion codes are case-insensitive. Reports use `S1`–`S9`, `S5A` and
`F1`–`F12`. The business document profile supports the following checks.

| Code | Check | Scored |
|---|---|---|
| `D1` | Recognized date format and calendar validity | Yes |
| `D2` | Document heading for `order`, `protocol`, `act`, `certificate` | Yes |
| `D3` | Registration number | No |
| `D4` | Signatory name or electronic signature notice | No |
| `D5` | Addressee for `letter`, wording for `order` and `protocol` | No |
| `D6` | A4 or A5 sheet dimensions. A6 requires manual review for `generic` documents. | Yes |
| `D7` | Minimum margins estimated from visible text | Yes |
| `D8` | Numbering and placement for multi-page documents | Yes |
| `D9` | Recommended font sizes | No |
| `D10` | Estimated first-line indent | No |
| `D11` | Estimated line spacing | No |
| `D12` | Estimated justification | No |
| `D13` | First-page letterhead layout. The preferred layout is upper left for `letter` and across the top for `order`, `protocol`, `act` and `certificate`. Skipped for `generic`. | No |

For `D13`, a different or unclear layout prompts manual review. GOST R
7.0.97-2025 shows both layouts for letters in figures В.2 and В.3.

This request checks a letter without comparing it or adding it to the archive.
Set `AU_API_KEY` to an API key with permission to run checks.

```bash
BASE=http://localhost:5000/api/v1
curl -fsS "$BASE/jobs" -H "X-API-Key: $AU_API_KEY" \
  -F 'files=@letter.docx' -F 'mode=gost_only' \
  -F 'standard=7.0.97-2025' -F 'document_type=letter' -F 'save_memory=0'
```

The entire multipart request must fit **600 MiB**, including form overhead.
Accepted files must also fit `AU_MAX_UPLOAD_MB` (default 5120 MiB). The browser
can send larger batches in chunks. Both paths allow up to **5000 documents**
across loose files and all ZIP archives combined. Their total size after
unpacking must fit twice `AU_MAX_UPLOAD_MB`.

A successful submission returns `201 Created`.

```json
{
  "job_id": "5e480",
  "status": "processing",
  "links": {
    "self":   "/api/v1/jobs/5e480",
    "report": "/api/v1/jobs/5e480/report",
    "export": "/api/v1/jobs/5e480/export"
  }
}
```

New jobs use five lowercase hexadecimal characters for `job_id`. Use the full
ID returned by the API for older jobs too, since their IDs can be longer.

- `400` for an unknown mode, standard or document type, invalid boolean,
  incompatible profile options, empty GOST-only selection, invalid ZIP directory,
  missing files or no supported documents.
- `403` if the account lacks `run_checks`.
- `413` for an oversized request, too many documents, or exceeding either
  batch size limit.

### GET `/jobs`
List visible jobs keyed by `job_id`. Add `?section_id=<id>` to list jobs visible in a personal or group
section and its assignments, or `?section_id=` for unfiled jobs including older
records. A missing or foreign section returns `404`. Filed jobs include
`section_id`, `section_label` and `section_parent_id`. Jobs launched in a
section retain `section_at_run` after a move or rename. New jobs also return
`comparison_scope` as used at launch (`null` for GOST-only jobs).

This example uses a one-page test PDF
with `gost=S2,F1`, `weights=S2:50,F1:100` and `scale=10`. Only `F1` passed.

```json
{
  "5e480": {
    "status": "done",
    "progress": 100,
    "step": "Готово! Прочитано 1 из 1, сохранено в базу: 1.",
    "mode": "full",
    "standard": "7.32-2017",
    "standard_label": "ГОСТ 7.32-2017",
    "document_type": null,
    "long_term": false,
    "save_memory": true,
    "total": 1,
    "done_files": 1,
    "text_pairs": 0,
    "img_pairs": 0,
    "created_at": "12.12.2026 14:54",
    "beat": 1797105249.9649787,
    "owner": "sokolova",
    "owner_fio": "Соколова Елена Викторовна",
    "report_sha256": "9b195f1a75f7ccf06c0eebdad9016501a1ca7222f3fbf6d17c45df8c538c7252",
    "threshold": 60,
    "summary": {
      "group": "ПР-21-01",
      "groups": ["ПР-21-01"],
      "gost": 50,
      "plag": 0,
      "plag_flagged": false,
      "threshold": 60,
      "clean": 0,
      "grade": 67,
      "grade_score": 6.7,
      "scale": 10,
      "weighted": true,
      "no_text": 0,
      "students": [
        {
          "work_id": 1,
          "filename": "Петров Иван Олегович_ПР-21-01.pdf",
          "fio": "Петров Иван Олегович",
          "group": "ПР-21-01",
          "gost": 50,
          "plag": 0,
          "plag_flagged": false,
          "no_text": false,
          "fails": ["S2"],
          "flaws": [
            {
              "code": "S2",
              "text": "Отсутствует лист задания на практику (курсовую работу)",
              "details": "Лист задания не обнаружен"
            }
          ],
          "grade": {
            "pct": 67, "score": 6.7, "scale": 10, "criteria": 2,
            "lost": [{ "code": "S2", "name": "Задание на практику или курсовую", "weight": 33.3 }]
          },
          "error": null
        }
      ],
      "matches": [],
      "matches_total": 0,
      "fail_counts": [["S2", 1]]
    },
    "error": null
  }
}
```

The status starts at `processing`. Wait for `done` before downloading files.
The terminal states `cancelled` and `error` have no report. `summary` is
`null` until a result is published. A successful job may still contain
individual file errors.

Older jobs default to `mode=full` and `standard=7.32-2017` when these fields
are absent. New jobs also return `standard_label` for display, `document_type`,
`long_term` and `save_memory`. For example, the letter above has the label
`ГОСТ Р 7.0.97-2025 (beta) · Письмо`. The **beta** label describes ALENA's
implementation. Always send and compare the identifier `standard=7.0.97-2025`.
Business documents use the filename for identification.

In `gost_only`, the server skips comparisons within the batch and against the
archive, including when `use_memory=1`. The job's `text_pairs`, `img_pairs`
and `threshold` are `null`. The summary's `threshold`, `matches_total`,
`plag` and `plag_flagged` are also `null`, as are the per-student borrowing
fields. `matches` is an empty array. GOST scores, grades and feedback use
the same criteria and weights in both modes.

`summary.groups` lists all identified groups in the uploaded batch. The older
`group` field contains the first group in sorted order, or `–` for an ungrouped
batch. Each submission has a job-local `work_id` and a `filename`. Directory
names are stripped, long names can be shortened and duplicates are renamed.
Use `a_id` and `b_id` to identify a matching pair. Archive versions have
distinct IDs. `b_new` is false for an archive match. Older summaries may
omit IDs, flags and page numbers for file B.

**Text similarity.** `students[].plag` is the highest similarity within
the batch and the comparison pool. In full mode a readable text with no
eligible peer gets `0` and `plag_flagged=false`. A pair with the same
identified name and group is skipped without removing either work from
other comparisons. For unnamed submissions, only an exact repeat from the
archive is skipped, based on the filename and normalized text digest
(or image hashes with page numbers for a textless scan).

Use `students[].plag_flagged` for the threshold decision. It uses the
unrounded similarity. `summary.plag` is the maximum reported percentage
and `summary.plag_flagged` is true if any student was flagged.

**Formatting.** `students[].gost` is the unweighted percentage of criteria
passed. If no criterion was selected for a readable text, `gost` is `null`
and `grade` is an object with `criteria: 0`, `pct: null`, `score: null`
and an empty `lost` list. `summary.gost` averages scored works, including
zeros. `summary.clean` counts works with at least one scored criterion and
no failed scored criteria. These works can still have recommendations.

For `7.0.97-2025`, unscored and inconclusive checks are excluded from both
percentages. `students[].recommendations` lists advisory items requiring
attention with `code`, `text` and `details`. When `advisory_only` is true the
document has advisory results and no scored criteria. Its `gost` and
`grade.pct` are null. The report lists each result. A skipped check produces
no result. For example, selecting only `D8` for a readable one-page letter
returns `advisory_only: false`, `grade.criteria: 0` and `gost: null`.

`students[].no_text` indicates insufficient text to check formatting.
For `7.32-2017` this means fewer than 30 normalized words. For `7.0.97-2025`,
short letters with extractable text still receive formatting checks. In full
mode these rows have `short_text: true`, `no_text: false` and `plag: null`
when they fall below the comparison threshold of 30 words. Images remain
eligible for comparison in full mode. `summary.no_text` counts the rows
requiring manual grading due to insufficient text.

Conversion or PDF read failures populate `students[].error` and produce no
fingerprint. A completed batch can include failed files. In both cases
`students[].gost`, `grade` and `plag` are `null`, and the work is excluded
from the GOST and grade averages and from `clean`. When no work has a text
similarity result, `summary.plag` is `null`.

**Match counts.** `text_pairs` counts text pairs at or above the threshold.
`img_pairs` counts matching page pairs, excluding borderline interface
screenshots. In `summary.matches`, image matches are grouped by file pair with
`pct: null` and distinct page lists `pages` and `b_pages` for files A and B.
Text matches come first, sorted by decreasing percentage. `matches_total`
counts these rows before the list is truncated to 500. The HTML report
includes selected image pairs for manual review.

**Grades.** `students[].grade.pct` is the rounded share of passed criterion
weights. `lost` lists failed criteria by decreasing normalized weight.
`summary.grade` is the rounded mean of scored percentages, or `null` when
there are none. `grade_score` converts that mean to the selected scale and
is `null` for scale 100. `weighted` is true when any configured weight differs
from 100, even if all selected criteria have equal weights.
`students[].flaws` lists failed criteria in GOST order with plain-language
feedback and `details`. Older summaries may omit `grade` and `flaws`.

### GET `/jobs/<job_id>`
The response is a single job object without the outer ID key. Unknown or
malformed IDs return `404`. Stored history survives a restart. In-progress
checks do not resume. The worker refreshes `beat` (Unix time) every 15 seconds.
At startup or on reading a stored job, a `processing` record with no heartbeat
for at least 90 seconds is marked `error`. Poll `status` for the final outcome.

### POST `/jobs/<job_id>/cancel`
Request cancellation of a running check, including during HTML generation. A
successful response means the worker will discard the report and fingerprints,
remove the uploaded files and finish with `status: "cancelled"`. Publication and
cancellation are serialized. If publication finishes first, the server returns
`409` and the saved result is available.

```json
{ "ok": true }
```

### GET `/jobs/<job_id>/report`
The self-contained HTML report (`Content-Type: text/html`). `404` if missing.
New completed jobs include `report_sha256`, the digest of the stored HTML.
Both report endpoints return `409` if the file no longer matches that digest.
Older jobs without this field remain readable.

### GET `/jobs/<job_id>/export`
The report as PDF (`Content-Type: application/pdf`, attachment). `404` if the
report is missing, `501` if WeasyPrint failed to load at startup.

### DELETE `/jobs/<job_id>`
Delete a single history entry and its saved HTML report. Stored fingerprints
remain available. The owner needs `delete_own`. Deleting another teacher's
job requires the `admin` role and `delete_all`. The server returns `409` while
the job is still processing and `404` if nothing was found.

```json
{ "ok": true }
```

### DELETE `/jobs?scope=own|all`
The `scope` query parameter is mandatory. Omitting it or using any other value
returns `400` without deleting anything.

- `scope=own` deletes only the caller's jobs, report files and fingerprints and
  requires `delete_own`. `see_all` never widens this scope. Colleagues' entries
  visible through a teacher group are not touched.
- `scope=all` deletes all jobs, report files and fingerprints. It requires the
  `admin` role, the separate `delete_all` permission, and `confirm_login` equal
  to the current administrator's login.

Either scope returns `409` without deleting anything while a targeted check is
still processing. Stop it or wait for it to finish first. A storage failure
rolls back the history, saved HTML and fingerprint changes together.

```bash
curl -X DELETE -H "X-API-Key: $KEY" "$BASE/jobs?scope=own"
curl -X DELETE -H "X-API-Key: $KEY" \
  "$BASE/jobs?scope=all&confirm_login=admin"
```

```json
{ "ok": true, "scope": "own", "cleared": 4, "cleared_store": 21 }
```

### GET `/memory`
List visible fingerprint metadata, newest first. The response omits normalized
text, image data and the separate text hash. Use the `owner` field to distinguish
teachers. Section details are visible for the caller's own sections, shared
sections of their groups, and all sections with `see_all`. An empty `section_id` means unfiled or unavailable.

```json
[
  {
    "key": "sokolova|петров иван олегович|пр-21-01|v1",
    "version": 1,
    "filename": "Петров Иван Олегович_ПР-21-01.pdf",
    "student": {
      "name": "Петров Иван Олегович", "group": "ПР-21-01",
      "org": "", "work_title": "", "year": ""
    },
    "pages_count": 1,
    "image_count": 0,
    "added_at": "12.12.2026 14:54",
    "job_id": "5e480",
    "owner": "sokolova",
    "section_id": ""
  }
]
```

Treat `key` as opaque. New named entries use `<owner>|<name>|<group>|v<N>`.
New anonymous entries use `<owner>||anon:<digest>|v<N>`. Migrated records
may keep a legacy key. Read the version from `version` directly.

### DELETE `/memory/<key>`
Use the exact `key` returned by `GET /memory`, URL-encoded as a path
component (for example with `urllib.parse.quote(key, safe="")` in Python).
Requires `manage_base`. Another teacher's entry additionally requires
the `admin` role and `delete_all`. Missing permissions return `403` and
an unknown key returns `404`.

```json
{ "ok": true }
```

## Submit a ZIP and download the report

Run this as a Bash script in the directory containing `reports.zip` with
`curl` and Python 3 installed. The script stops on HTTP errors or an
unsuccessful job. It saves HTML and requests PDF when WeasyPrint is available.

```bash
set -euo pipefail
BASE=http://localhost:5000/api/v1
read -rsp "API key: " KEY
echo
auth=(-H "X-API-Key: $KEY")

job=$(curl -fsS "${auth[@]}" "$BASE/jobs" -F 'files=@reports.zip' -F 'threshold=0.6' \
  | python3 -c 'import json,sys; print(json.load(sys.stdin)["job_id"])')
echo "Job $job"

while true; do
  status=$(curl -fsS "${auth[@]}" "$BASE/jobs/$job" \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["status"])')
  case "$status" in
    done) break ;;
    processing) sleep 2 ;;
    *) echo "Job $job ended with $status" >&2; exit 1 ;;
  esac
done

curl -fsS "${auth[@]}" "$BASE/jobs/$job/report" -o "$job.html"
if curl -fsS "$BASE/health" | python3 -c 'import json,sys; sys.exit(not json.load(sys.stdin)["weasyprint"])'; then
  curl -fsS "${auth[@]}" "$BASE/jobs/$job/export" -o "$job.pdf"
fi
```

## CORS

Not enabled by default (the UI is same-origin). To call the API from a browser
on another origin, add `flask-cors` and restrict it to trusted origins.
