#!/usr/bin/env python3
"""Regression test for the v12 live-listing cache bypass (r.jina.ai).

r.jina.ai cached the NASA directory listing for a fixed URL, so auto mode stayed
stuck on old files (2026-12-21: plain URL stopped at ..._0030 while NASA already
had ..._0042). v12 appends a unique `_t` query parameter and sends `X-No-Cache: true`.

Checks:
  - index.html defines bustUrlCache() / jinaLiveUrl() and the NASA directory listing
    route + Sungrazer markdown route both go through jinaLiveUrl() with X-No-Cache
  - runtime: jinaLiveUrl(u) keeps the NASA URL intact and adds a fresh `_t` each call
    (two back-to-back calls differ), and handles URLs that already have a query
  - fetchWithTimeout passes route headers through to fetch()
  - README documents the v12 cache-bypass rule

Usage: python3 tests/cache_bust_harness.py
"""
import importlib.util
import re
import sys
from pathlib import Path
from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "index.html"
README = ROOT / "README.md"


def load_prelude() -> str:
    spec = importlib.util.spec_from_file_location(
        "discovery_chime_harness", ROOT / "tests" / "discovery_chime_harness.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.PRELUDE


def inline_script(html: str) -> str:
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        raise RuntimeError("inline script not found")
    return scripts[-1]


def main() -> int:
    results = []

    def check(name, cond, extra=""):
        results.append(("PASS " if cond else "FAIL ") + name + (f" :: {extra}" if extra else ""))

    html = PAGE.read_text(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")

    check("index.html defines bustUrlCache()", "function bustUrlCache(u)" in html)
    check("index.html defines jinaLiveUrl()", "function jinaLiveUrl(u)" in html)
    dir_block = re.search(r"const DIR_SOURCES = \[(.*?)\];", html, re.S)
    report_block = re.search(r"const REPORT_SOURCES = \[(.*?)\];", html, re.S)
    dir_src = dir_block.group(1) if dir_block else ""
    report_src = report_block.group(1) if report_block else ""
    check(
        "DIR_SOURCES jina route uses cache-busted jinaLiveUrl + X-No-Cache",
        "jinaLiveUrl(u)" in dir_src and "X-No-Cache" in dir_src,
        dir_src.strip()[:120],
    )
    check(
        "REPORT_SOURCES jina route uses cache-busted jinaLiveUrl + X-No-Cache",
        "jinaLiveUrl(u)" in report_src and "X-No-Cache" in report_src,
        report_src.strip()[:120],
    )
    check(
        "no bare 'https://r.jina.ai/' + u route remains",
        "'https://r.jina.ai/' + u" not in html,
    )
    check(
        "fetchWithTimeout accepts optional headers and passes them to fetch()",
        "function fetchWithTimeout(url, ms, headers)" in html and "opts.headers = headers" in html,
    )
    check(
        "README documents the v12 r.jina.ai cache bypass",
        "r.jina.ai" in readme and "bustUrlCache" in readme and "X-No-Cache" in readme,
    )

    try:
        ctx = Context()
        ctx.eval("globalThis.__PAGE_MODE = 'site';")
        ctx.eval(load_prelude())
        ctx.eval(inline_script(html))
        for _ in range(200):
            try:
                if not ctx.execute_pending_job():
                    break
            except Exception:
                break
        base = "https://soho.nascom.nasa.gov/data/REPROCESSING/Completed/2026/c3/20261221/"
        out = ctx.eval(
            "(() => { const a = jinaLiveUrl(%r); const b = jinaLiveUrl(%r);"
            " const q = jinaLiveUrl('https://sungrazer.nrl.navy.mil/reports?page=2');"
            " return JSON.stringify({a, b, q}); })()" % (base, base)
        )
        import json
        d = json.loads(out)
        a, b, q = d["a"], d["b"], d["q"]
        check(
            "jinaLiveUrl keeps NASA URL and prefixes r.jina.ai",
            a.startswith("https://r.jina.ai/" + base + "?_t="),
            a,
        )
        check("jinaLiveUrl cache key differs on every call", a != b, f"{a} vs {b}")
        check(
            "jinaLiveUrl appends with & when target already has a query",
            q.startswith("https://r.jina.ai/https://sungrazer.nrl.navy.mil/reports?page=2&_t="),
            q,
        )
    except Exception as e:  # noqa: BLE001
        check("runtime jinaLiveUrl checks run in mocked DOM", False, str(e))

    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith("PASS")]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
