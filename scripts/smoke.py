#!/usr/bin/env python3

import argparse
import http.client
import json
import sys
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

ROOT_BODY = b"Open PnP Server\n"
HELLO_BODY = b""
DEFAULT_TIMEOUT = 5.0


@dataclass(frozen=True)
class Target:
    """HTTP origin and per-request timeout for one smoke run."""

    base: str
    timeout: float


@dataclass(frozen=True)
class Check:
    """One read-only GET against the running server."""

    name: str
    path: str


@dataclass(frozen=True)
class Reply:
    """Status, body, or transport error from one GET."""

    status: int
    body: bytes
    error: str


CHECKS = (
    Check("root", "/"),
    Check("hello", "/pnp/HELLO"),
    Check("status", "/status"),
)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """Leave 3xx replies in place so smoke checks the given origin."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # pylint: disable=too-many-arguments,too-many-positional-arguments
        return None


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="smoke",
        description="Read-only HTTP smoke checks against a running Open PnP Server.",
    )
    parser.add_argument(
        "--url",
        required=True,
        help="Server origin, for example http://127.0.0.1:8080",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_float,
        default=DEFAULT_TIMEOUT,
        help="Seconds to wait for each request. Default: 5.",
    )
    return parser.parse_args(argv)


def parse_target(url: str, timeout: float) -> Target:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("url must be an http or https origin")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment or parsed.params:
        raise ValueError("url must be an origin with no path, query, or fragment")
    if parsed.username or parsed.password:
        raise ValueError("url must not include credentials")
    return Target(base=f"{parsed.scheme}://{parsed.netloc}", timeout=timeout)


def fetch(target: Target, path: str) -> Reply:
    result: dict = {}

    def worker() -> None:
        try:
            result["reply"] = _fetch(target, path)
        except (urllib.error.URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            result["reply"] = Reply(0, b"", str(exc))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(target.timeout)
    if thread.is_alive():
        return Reply(0, b"", "timed out")
    return result.get("reply", Reply(0, b"", "request failed"))


def _fetch(target: Target, path: str) -> Reply:
    request = urllib.request.Request(
        target.base + path,
        method="GET",
        headers={"Accept": "*/*", "User-Agent": "open-pnp-smoke"},
    )
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(request, timeout=target.timeout) as response:
            return Reply(response.status, response.read(), "")
    except urllib.error.HTTPError as exc:
        return Reply(exc.code, exc.read(), "")
    except urllib.error.URLError as exc:
        return Reply(0, b"", str(exc.reason))
    except (TimeoutError, OSError, http.client.HTTPException) as exc:
        return Reply(0, b"", str(exc))


def check_root(reply: Reply) -> str:
    if reply.error:
        return reply.error
    if reply.status != 200:
        return f"status {reply.status}"
    if reply.body != ROOT_BODY:
        return f"body {reply.body!r}"
    return ""


def check_hello(reply: Reply) -> str:
    if reply.error:
        return reply.error
    if reply.status != 200:
        return f"status {reply.status}"
    if reply.body != HELLO_BODY:
        return f"body {reply.body!r}"
    return ""


def check_status(reply: Reply) -> str:
    if reply.error:
        return reply.error
    if reply.status != 200:
        return f"status {reply.status}"
    try:
        payload = json.loads(reply.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return f"status body is not JSON: {exc}"
    if not isinstance(payload, list):
        return "status body is not a JSON list"
    return ""


VALIDATORS = {
    "root": check_root,
    "hello": check_hello,
    "status": check_status,
}


def run_checks(target: Target) -> list[str]:
    failures = []
    for check in CHECKS:
        reply = fetch(target, check.path)
        problem = VALIDATORS[check.name](reply)
        if problem:
            failures.append(f"fail {check.name} GET {check.path}: {problem}")
            print(failures[-1])
        else:
            print(f"ok {check.name} GET {check.path}")
    return failures


def main(argv=None) -> int:
    args = parse_args(argv)
    try:
        target = parse_target(args.url, args.timeout)
    except ValueError as exc:
        print(f"smoke fail: {exc}", file=sys.stderr)
        return 2
    failures = run_checks(target)
    if failures:
        print(f"smoke fail {target.base}")
        return 1
    print(f"smoke ok {target.base}")
    return 0


def _positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be > 0")
    return number


if __name__ == "__main__":
    raise SystemExit(main())
