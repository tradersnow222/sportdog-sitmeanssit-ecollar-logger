# Dashboard

A read-only live view of presses, served by the Raspberry Pi on port 8080. The code lives in `src/` next to the logger
(the installer copies `dashboard.py` and `dashboard.html` there). This folder is the documentation for that UI.

## What it does

The logger and the calibrate tool are the only processes that touch the radio. They publish small JSON events (signal
level, each press, a status heartbeat, and calibration prompts) over a local Unix datagram socket
([ecl_pub.py](../src/ecl_pub.py)). If the dashboard is down, those events are dropped and logging is not delayed.

`dashboard.py` is a standard-library HTTP server. It does not open the radio. It:

* serves the single-page UI ([dashboard.html](../src/dashboard.html)) at `/`
* streams events to the browser with Server-Sent Events at `/events`
* offers a JSON snapshot at `/api/state` and a liveness check at `/healthz`
* preloads existing CSV rows so a refresh does not empty the feed
* polls power (`vcgencmd`) and the upload-status file

The page shows a live signal meter and a 60-second sparkline with press markers, a noise floor, a press feed (including
unknown frames), per-button counters, a dial-level histogram, and a calibration banner. Times are Pacific.

## How to run it

On the Pi, after `pi/setup.sh`, the `ecl-dashboard` systemd unit starts it at boot. Then, from any browser on the same
network:

```
http://ecollar-pi.local:8080
```

(`ecollar-pi.local` is a placeholder hostname; use whatever hostname you gave the Pi.) `ecl dash` prints the address,
and `ecl status` includes it. To run it by hand, with no systemd:

```
cd src
python3 dashboard.py
```

Optional environment variables: `ECL_DASH_PORT` (default 8080), `ECL_CSV` (the logger CSV), `ECL_SOCK` (event socket,
default `/run/ecl/events.sock`), `ECL_UPLOAD_STATUS`, `ECL_TZ`.

The dashboard listens on `0.0.0.0` ([dashboard.py L237](../src/dashboard.py#L237)) with no login, so anyone on the home
network can open it. There is no host flag or environment variable. To bind it to localhost instead, change that
`"0.0.0.0"` to `"127.0.0.1"`.

## What is verified

On **synthetic** (fake) radio signals, `python3 src/test_dash.py` checks that the page loads, the event stream greets
the browser, synthetic presses and level samples arrive, the logger publishes every press with button, level and who,
and calibration publishes 24 prompts and 24 presses that are not added to today's counters
([test_dash.py L69-L122](../src/test_dash.py#L69-L122)).

On the real Pi, the page has returned HTTP 200 and the event stream has carried hello, level, status, sys and a
self-test (calibration-flagged) press ([BUILD-LOG, Dec 7 8:36 AM and 8:44 AM](../docs/BUILD-LOG.md)). **A real remote
press has not been seen on the dashboard.** Power, gain and the live radio path remain **unverified** for real presses.
