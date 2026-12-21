#!/usr/bin/env python3
"""Deterministic version-sync test for the header version badge.

Guards against the screen badge, `APP_VERSION`, and the PWA service-worker cache version
drifting apart again. Checks, for the GitHub Pages PWA and the Pickle mini-app page:

  - index.html declares `const APP_VERSION = 'vNN';` and its static header badge
    (#appVersionBadge) already shows the same `vNN` text in the HTML
  - running the page's inline script in QuickJS sets #appVersionBadge.textContent to
    APP_VERSION, and overriding APP_VERSION in the source changes the rendered badge
    (proves the badge is bound to the constant, not a separate hard-coded copy)
  - sw.js CACHE_NAME is 'soho-comet-ai-shell-vNN' with the same NN as APP_VERSION
  - the Pickle mini-app page declares the same APP_VERSION and renders the same badge
  - README.md documents the version rule and contains no internal /workspace path

Usage: python3 tests/version_sync_harness.py
"""
import importlib.util
import re
import sys
from pathlib import Path
from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
PWA_PAGE = ROOT / "index.html"
SW = ROOT / "sw.js"
README = ROOT / "README.md"
MINI_PAGE = ROOT.parent.parent / "mini-apps" / "soho-comet-ai" / "index.html"

APP_VERSION_RE = re.compile(r"const\s+APP_VERSION\s*=\s*'(v(\d+))'\s*;")
BADGE_RE = re.compile(r'<span[^>]*id="appVersionBadge"[^>]*>([^<]*)</span>')
CACHE_RE = re.compile(r"const\s+CACHE_NAME\s*=\s*'soho-comet-ai-shell-(v(\d+))'\s*;")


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


def badge_after_script(html: str, mode: str, prelude: str, version_override: str | None = None):
    src = inline_script(html)
    if version_override is not None:
        src, n = re.subn(
            r"const\s+APP_VERSION\s*=\s*'v\d+'\s*;",
            f"const APP_VERSION = '{version_override}';",
            src,
            count=1,
        )
        if n != 1:
            raise RuntimeError("APP_VERSION declaration not found for override")
    ctx = Context()
    ctx.eval(f"globalThis.__PAGE_MODE = '{mode}';")
    ctx.eval(prelude)
    ctx.eval(src)
    for _ in range(200):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception:
            break
    return ctx.eval("globalThis.__els && __els.appVersionBadge ? __els.appVersionBadge.textContent : null")


def main() -> int:
    results = []

    def check(name, cond, extra=""):
        results.append(("PASS " if cond else "FAIL ") + name + (f" :: {extra}" if extra else ""))

    html = PWA_PAGE.read_text(encoding="utf-8")
    sw_js = SW.read_text(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")

    m_ver = APP_VERSION_RE.search(html)
    ver = m_ver.group(1) if m_ver else None
    ver_num = m_ver.group(2) if m_ver else None
    check("PWA index.html declares const APP_VERSION = 'vNN'", ver is not None, str(ver))

    m_badge = BADGE_RE.search(html)
    static_badge = m_badge.group(1).strip() if m_badge else None
    check(
        "PWA header badge (#appVersionBadge) shows the same version in static HTML",
        ver is not None and static_badge == ver,
        f"static={static_badge!r} APP_VERSION={ver!r}",
    )
    check("PWA .ver-badge style is defined", re.search(r"\.ver-badge\s*\{", html) is not None)

    m_cache = CACHE_RE.search(sw_js)
    cache_ver = m_cache.group(1) if m_cache else None
    cache_num = m_cache.group(2) if m_cache else None
    check(
        "sw.js CACHE_NAME is 'soho-comet-ai-shell-vNN' matching APP_VERSION",
        ver_num is not None and cache_num is not None and ver_num == cache_num,
        f"CACHE_NAME={cache_ver!r} APP_VERSION={ver!r}",
    )

    try:
        prelude = load_prelude()
        runtime_badge = badge_after_script(html, "site", prelude)
        check(
            "PWA script sets #appVersionBadge textContent to APP_VERSION",
            runtime_badge == ver,
            f"rendered={runtime_badge!r}",
        )
        tampered = badge_after_script(html, "site", prelude, "v99")
        check(
            "PWA badge is bound to APP_VERSION (override v99 -> badge shows v99)",
            tampered == "v99",
            f"rendered={tampered!r}",
        )
    except Exception as e:  # noqa: BLE001
        check("PWA script runs in the mocked DOM and renders the badge", False, str(e))

    if MINI_PAGE.exists():
        mini_html = MINI_PAGE.read_text(encoding="utf-8")
        m_mini = APP_VERSION_RE.search(mini_html)
        mini_ver = m_mini.group(1) if m_mini else None
        m_mini_badge = BADGE_RE.search(mini_html)
        mini_static = m_mini_badge.group(1).strip() if m_mini_badge else None
        check(
            "Mini-app index.html declares the same APP_VERSION as PWA",
            mini_ver is not None and mini_ver == ver,
            f"mini={mini_ver!r} pwa={ver!r}",
        )
        check(
            "Mini-app header badge shows the same version in static HTML",
            mini_static == mini_ver and mini_static == ver,
            f"static={mini_static!r} APP_VERSION={mini_ver!r}",
        )
        try:
            prelude = prelude if "prelude" in locals() else load_prelude()
            mini_runtime = badge_after_script(mini_html, "mini", prelude)
            check(
                "Mini-app script sets #appVersionBadge textContent to APP_VERSION",
                mini_runtime == mini_ver,
                f"rendered={mini_runtime!r}",
            )
            mini_tampered = badge_after_script(mini_html, "mini", prelude, "v99")
            check(
                "Mini-app badge is bound to APP_VERSION (override v99 -> badge shows v99)",
                mini_tampered == "v99",
                f"rendered={mini_tampered!r}",
            )
        except Exception as e:  # noqa: BLE001
            check("Mini-app script runs in the mocked DOM and renders the badge", False, str(e))
    else:
        check("Mini-app index.html found", False, str(MINI_PAGE))

    readme_rule = (
        "APP_VERSION" in readme
        and "CACHE_NAME" in readme
        and "soho-comet-ai-shell-v" in readme
    )
    check("README documents the APP_VERSION / CACHE_NAME version rule", readme_rule)
    check("README contains no internal /workspace path", "/workspace" not in readme)

    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith("PASS")]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
