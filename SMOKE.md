# Smoke checks

These checks talk to a running Open PnP Server over HTTP. They do not import the Flask app and they do not write device state.

The repository has no production URL and no deploy workflow. Point the same script at any running instance.

## Run against a server you already started

```shell
python3 scripts/smoke.py --url http://127.0.0.1:8080
```

A pass prints one `ok` line per check and ends with `smoke ok`. A fail prints `smoke fail` and exits non-zero.

## What it checks

1. `GET /` returns `200` and the body `Open PnP Server` plus a newline.
2. `GET /pnp/HELLO` returns `200` and an empty body.
3. `GET /status` returns `200` and a JSON list.

The script sends only GET requests. It does not post a work request, download a config, or change `state.json`.

## CI

`.github/workflows/smoke.yml` installs `requirements.txt`, starts `python3 main.py` on `127.0.0.1:8080` with state and file directories under the runner temp directory, then runs the same script. `tests/test_smoke.py` fails if that workflow stops calling the script.

## Manual proof that the checks fail

```shell
python3 scripts/smoke.py --url http://127.0.0.1:1
```

That command must exit non-zero when nothing is listening.
