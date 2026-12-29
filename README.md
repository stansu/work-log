# work-log

[![tests](https://github.com/stansu/work-log/actions/workflows/ci.yml/badge.svg)](https://github.com/stansu/work-log/actions/workflows/ci.yml)

> 🌐 English | [繁體中文](README.zh-TW.md)

A Python tool for clocking in/out and reporting work hours in a company attendance system. It has a local web UI, a CLI, schedulable clock-in/clock-out, and CSV import/export. Everything uses the standard library — no `pip install`.

> **Unofficial tool.** It was built for one particular SSO + attendance system. API paths and response shapes live in `tools/wl.py`; adapt them before using it with another system. Check your company's policy on automation before scheduling punches.

![Web UI](screenshot.png)

## Features

| Feature | Details |
| --- | --- |
| Misclick protection | hold the punch button for 1.2 seconds; already-punched buttons are locked |
| End-of-day reminder | countdown to zero, a desktop notification, and a small standalone popup window; optional auto clock-out |
| Project timer | filter projects by typing (most recently used first) → start/stop → hours computed automatically (lunch break subtracted); start/end times remain editable and recompute |
| Today's work log | every entry plus total for the day; edit project/stage/hours, delete, or add manually |
| Leave marker | the 備註 column in the records views shows 請假 / 早退; days without hours still get a row |
| Monthly hours | daily subtotals and monthly total, collapsible |
| Monthly punches | collapsible list |
| Leave | remaining annual leave, pending approvals, link to a missed-punch request |
| Appearance | follow system / light / dark; custom primary and accent colours |

![Project picker](screenshot-pick.png)

![Theme settings](screenshot-theme.png)

## How it works

```
browser ──► 127.0.0.1:8787 (serve.py) ──► attendance system
```

The browser only talks to localhost; Python logs in and calls the API on your behalf, so there is no CORS problem and credentials stay on this computer.

## Quick start

```bash
python3 tools/wl.py status
python3 tools/wl.py in --yes        # for schedulers
python3 tools/wl.py out --yes
```

### Install

1. Check Python: `python3 --version` (Windows: `py --version`); 3.8+.
2. Copy `tools/wl.py` anywhere (**one file is enough**; the rest of the repo is optional).
3. Create a config file in any of these locations (search order):

   ```
   ./config.json
   ./_local/config.json
   config.json next to the script
   _local/config.json one level above the script
   ~/.config/work-log/config.json
   ```

   ```json
   {
     "username": "account",
     "password": "password",
     "ssoOrigin": "https://<SSO host>",
     "appOrigin": "https://<attendance host>",
     "loginPath": "/<login path>"
   }
   ```

4. `python3 tools/wl.py status` should show the current punch status.

The first login takes about 10 seconds; later calls reuse the cached session in about 2 seconds.

Linux/macOS schedule:

```cron
0 8  * * 1-5 cd ~/work-log && python3 tools/wl.py in  --yes >> /tmp/wl.log 2>&1
0 18 * * 1-5 cd ~/work-log && python3 tools/wl.py out --yes >> /tmp/wl.log 2>&1
```

On Windows use Task Scheduler with program `python` and arguments `tools\wl.py in --yes`. The computer must be on and connected (including VPN) at that time.

### Web UI

```bash
python3 tools/serve.py        # → http://127.0.0.1:8787
```

The page reflects the current state immediately. It also binds to `127.0.0.1` only and stops when the terminal closes. After clocking in, the page shows a countdown under the clock-out button (`17:33 · 3:06:46 left`), then changes to "you can leave". The server computes the out time with the same rules; the browser only counts down.

At the bottom, **History (local database)** lets you pick a month and sync it, then shows daily in/out times, hours, notes, totals, and per-project totals. It reads the local database, so it works offline.

## Reminders and auto clock-out

| Method | Condition | Details |
| --- | --- | --- |
| Page countdown | page open | remaining time under the clock-out button; changes to "you can leave" |
| Desktop notification | page open | notification at the out time (grant permission first) |
| Desktop popup window | `serve.py` running | an actual OS window (Tk) with "clock out" and "close" buttons |
| `doctor` | — | prints whether tkinter works and when the reminder will fire |
| Auto punch-out | page open + checked | clicks clock-out at the out time |
| `auto-out` schedule | no page needed | server-side periodic check; most reliable |

The desktop popup is a real Tk window (standard library `tkinter`) opened by `serve.py` once the
out time arrives — one per day, while `serve.py` is running. You can also open it by hand:

```bash
python3 tools/wl.py popup
```

Windows' official Python includes tkinter; on Linux install it separately (e.g. `python3-tk`).

**Checking it will fire**

```bash
python3 tools/wl.py doctor   # tkinter? clocked in? what time will it fire?
python3 tools/wl.py popup    # show the window immediately
```

`serve.py` must be running for the automatic one; it prints a line on start and again when the
window opens. Errors from the popup process go to `popup.log`, and the watcher's own activity to
`watch.log`, both next to the database.

The in-page dialog and the OS window are separate: the dialog is part of the web page's countdown,
the window is opened by `serve.py`. If you only see the dialog, `serve.py` is not running, could
not reach the system, or its session expired — the server now re-logs in automatically.
To test without waiting: temporarily set `"workHours": 0.1` in config, delete `.popup-shown`
next to the database, restart `serve.py`, and the window should appear within a minute.

The in-page auto clock-out only fires when you are actually watching it cross the scheduled time. Opening the page at 22:00 shows "you can leave" but does **not** submit a late punch — avoiding a surprise record in the middle of the night.

For a browser-free setup, use `auto-out`:

```bash
python3 tools/wl.py auto-out            # only if the time has arrived
python3 tools/wl.py auto-out --dry-run  # show what it would do
```

Run it every 5 minutes; it is state-driven and catches up after sleep/reboot:

```cron
*/5 * * * * cd ~/work-log && python3 tools/wl.py auto-out >> /tmp/wl-out.log 2>&1
```

It does nothing when there is no clock-in, when already clocked out, or before the time; after the allowed out window (`out_end`, usually 19:00) it does not punch and you should use a missed-punch request. Machines without cron can install the provided user-level systemd timers:

```bash
bash deploy/install.sh
systemctl --user list-timers wl-out.timer
journalctl --user -u wl-out.service -n 20
```

### How project hours are calculated

The stopwatch subtracts any overlap with lunch. For a 09:12–13:37 session:

```
raw 4.42 h − lunch 1.50 h = 2.92 h → rounded to 3 h
```

You can edit start/end times afterwards (for example, if you forgot to start), and the hours and lunch deduction are recalculated; you can also overwrite the hours to submit. Lunch settings are shared with `compute_out` (`lunchStart` / `lunchEnd`).

### How the out time is calculated

Lunch is not counted, and arriving early does not count (the day starts at 08:00):

| Clock-in | Out time |
| --- | --- |
| 07:30 (early) | 17:30 |
| 08:00 | 17:30 |
| 08:45 | 18:15 |
| 11:00 | 20:30 (crosses lunch) |
| 13:30 | 21:30 |

Adjustable in config:

```json
{
  "workHours": 8,
  "earliestIn": "08:00",
  "lunchStart": "12:00",
  "lunchEnd": "13:30"
}
```

## Local database

Punches and work logs are stored locally in SQLite (built into Python):

```bash
python3 tools/wl.py sync --month 2026-11   # fetch one month
python3 tools/wl.py history                # offline query
python3 tools/wl.py db                     # database summary
python3 tools/wl.py export --from-db --month 2026-11 --out ./export
```

`history` works offline, so records remain available when the system is unreachable. Punching, importing, and web-UI actions write to the database automatically.

Run your own SQL:

```bash
python3 tools/wl.py query "SELECT date, in_time, out_time FROM punch ORDER BY date DESC LIMIT 5"
```

It pretty-prints a table and accepts only `SELECT` / `WITH` / `PRAGMA`, so it will not modify data. Tables:

| Table | Columns |
| --- | --- |
| `punch` | `date`, `in_time`, `out_time`, `in_place`, `out_place`, `status` |
| `worklog` | `id`, `date`, `project_no`, `project_name`, `accounting_no`, `work`, `hours` |

Database location: `~/.local/share/work-log/wl.sqlite3` (falls back to `.wl.sqlite3` next to the script if the home directory is not writable).

## Export / import

```bash
python3 tools/wl.py export --month 2026-11 --out ./export
# → punch-2026-11.csv (date / in / out / note)
# → hours-2026-11.csv (date / project / stage / hours)

python3 tools/wl.py import --file hours.csv --dry-run
python3 tools/wl.py import --file hours.csv --yes
```

| | Read | Write |
| --- | --- | --- |
| Punch records | yes | no — use the missed-punch request |
| Work logs | yes | yes — **replaces the whole day** |

Import replaces all rows for each date, so a CSV must contain every row for that day.

## API endpoints used

| Action | API |
| --- | --- |
| Today's status | `GET /check/status?date=YYYY-MM-DD` |
| Clock in/out | `POST /check/punch-in` · `POST /check/punch-out` |
| Punch records | `GET /check/records?start=&end=` |
| Work logs | `GET` / `POST /check/breakdown/records` |
| Project list | `GET /check/breakdown/autocomplete?q=&c=project_no` |
| Hours overview | `GET /check/breakdown/overview?start=&end=` |
| Missed punch | `POST /api/attendance/apply-punch` |

## Notes / gotchas

- `serve.py` and `wl.py` share `Client`; change login/API logic in one place.
- Python cookie jars are not thread-safe, so after login the cookies are snapshotted and sent per request; this allows concurrent fetches (19 days: 46 s → 9 s).
- `/check/records` ignores `start`/`end` and returns a long fixed range (including future "absence" rows), so dates must be filtered locally.
- `/check/breakdown/overview` only returns dates with data and no hours; totals require per-day `records` calls.
- Work-log writes replace the whole day; always send every row for the day.
- Two cookies with the same `XSRF-TOKEN` name exist (SSO and attendance system); picking the wrong one returns 419.
- Each API call takes 1.5–2 s and login needs six round trips; first start is ~10 s, cached session ~2 s.
- Modifying `tools/ui.html` requires restarting `serve.py` (it is read at startup).

## Windows

Use `py` or `python` and backslashes:

```bat
py tools\wl.py status
py tools\wl.py in --yes
py tools\serve.py
```

Or double-click `deploy\serve.bat`. Config lives at `%USERPROFILE%\.config\work-log\config.json`; the database at `%USERPROFILE%\.local\share\work-log\wl.sqlite3`. Use Task Scheduler for auto clock-out (start 08:00, repeat every 5 minutes for 12 hours, action `py` + `C:\path\to\tools\wl.py auto-out`) and daily sync at 20:00. The `deploy\win-*.vbs` scripts run hidden and log to `%LOCALAPPDATA%\work-log\`.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

10 unit tests cover month boundaries (including leap years and year rollover), time parsing, `fmt_ts`, and the `compute_out` lunch/early-arrival rules; no network or company account is required. CI runs on Python 3.12 in `.github/workflows/ci.yml`.

## Project structure

```
tools/wl.py        CLI: punches, auto-out, records, sync, export, import
tools/serve.py     local web UI server
tools/ui.html      web UI
tests/test_wl.py   unit tests
deploy/            systemd units, Windows Task Scheduler helpers, update script
```

The local database lives outside the repository.

## License

MIT — see [LICENSE](LICENSE).
