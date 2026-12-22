#!/usr/bin/env python3
"""Generate the profile README widgets as committed SVGs.

Replaces two dead third-party widgets (a disabled Vercel deployment and a
rate-limited public github-readme-stats instance) with self-generated cards,
refreshed daily from Aurelia's VM (GitHub Actions is billing-locked
on the personal account). Stdlib only.
"""

import base64
import json
import os
import subprocess
import textwrap
import urllib.request
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
USER = "muhamadgalihsaputra"
ORGS = ["galyarderlabs", "niyatna", "galihlab"]
PINNED_REPO = "galyarderlabs/forge-anything"
DAYS = 10
RED = "#FF1001"


def token() -> str:
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        if os.environ.get(name):
            return os.environ[name]
    try:
        return subprocess.check_output(
            ["gh", "auth", "token"], text=True, timeout=10
        ).strip()
    except Exception:
        return ""


def api(url: str, payload: dict | None = None) -> dict:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "profile-widgets"}
    if token():
        headers["Authorization"] = f"Bearer {token()}"
    data = json.dumps(payload).encode() if payload is not None else None
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def contributions() -> list[dict]:
    query = """
    query($login: String!) {
      user(login: $login) {
        contributionsCollection {
          contributionCalendar {
            weeks { contributionDays { date contributionCount } }
          }
        }
      }
    }
    """
    result = api(
        "https://api.github.com/graphql",
        {"query": query, "variables": {"login": USER}},
    )
    if result.get("errors"):
        raise RuntimeError(f"GraphQL errors: {result['errors']}")
    weeks = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    days = [day for week in weeks for day in week["contributionDays"]]
    today = date.today().isoformat()
    days = [d for d in days if d["date"] <= today]
    return days[-DAYS:]


def activity_svg(days: list[dict]) -> str:
    width, height = 900, 300
    left, right, top, bottom = 64, 856, 76, 238
    counts = [d["contributionCount"] for d in days]
    peak = max(counts) if counts else 0
    scale_max = max(peak, 10)
    step = (right - left) / max(len(days) - 1, 1)

    def x(i: int) -> float:
        return left + i * step

    def y(count: int) -> float:
        return bottom - (count / scale_max) * (bottom - top)

    points = [(x(i), y(c)) for i, c in enumerate(counts)]
    line = " ".join(f"{px:.1f},{py:.1f}" for px, py in points)
    area = f"{left},{bottom} " + line + f" {right},{bottom}"
    total = sum(counts)

    grid = []
    for frac in (0, 0.5, 1.0):
        gy = bottom - frac * (bottom - top)
        value = round(scale_max * frac)
        grid.append(
            f'<line x1="{left}" y1="{gy:.1f}" x2="{right}" y2="{gy:.1f}" '
            f'stroke="#30363d" stroke-width="1"/>'
            f'<text x="{left - 10}" y="{gy + 4:.1f}" text-anchor="end" '
            f'font-size="12" fill="#8b949e">{value}</text>'
        )

    labels = []
    for i, day in enumerate(days):
        d = date.fromisoformat(day["date"])
        labels.append(
            f'<text x="{x(i):.1f}" y="{bottom + 24}" text-anchor="middle" '
            f'font-size="12" fill="#c9d1d9">{d.strftime("%b %-d")}</text>'
            f'<text x="{x(i):.1f}" y="{y(counts[i]) - 12:.1f}" text-anchor="middle" '
            f'font-size="12" font-weight="600" fill="#ffffff">{counts[i]}</text>'
            f'<circle cx="{x(i):.1f}" cy="{y(counts[i]):.1f}" r="4.5" '
            f'fill="#ffffff" stroke="{RED}" stroke-width="2"/>'
        )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="My Contributions">
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="16" fill="#0d1117" stroke="{RED}" stroke-width="2"/>
  <text x="40" y="44" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-size="21" font-weight="700" fill="#ffffff">My Contributions</text>
  <text x="{width - 40}" y="44" text-anchor="end" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-size="14" fill="#c9d1d9">{total} contributions · last {len(days)} days</text>
  <g font-family="'Segoe UI', Ubuntu, Sans-Serif">
    {''.join(grid)}
    <polygon points="{area}" fill="{RED}" opacity="0.32"/>
    <polyline points="{line}" fill="none" stroke="{RED}" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/>
    {''.join(labels)}
  </g>
</svg>
"""


HEADER_URL = (
    "https://raw.githubusercontent.com/galyarderlabs/forge-anything"
    "/main/docs/assets/social-preview.png"
)


def header_data_uri() -> str:
    # The Forge header image already carries the name, so the card is
    # the header on top and the numbers below. GitHub strips external
    # images from SVGs, so the header rides inside as a data URI,
    # downscaled to card width first.
    cached = ASSETS / "forge-header.jpg"
    try:
        req = urllib.request.Request(HEADER_URL, headers={"User-Agent": "profile-widgets"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
        from PIL import Image
        import io

        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im = im.resize((802, 401), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82, optimize=True)
        cached.write_bytes(buf.getvalue())
    except Exception:
        if not cached.exists():
            raise
    return "data:image/jpeg;base64," + base64.b64encode(cached.read_bytes()).decode()


def pinned_svg(repo: dict) -> str:
    # Header image on top (it already says the name), numbers below.
    # Same width as the streak card under it in the README.
    width, img_h, bar_h = 401, 201, 40
    height = img_h + bar_h
    name = escape(repo.get("full_name") or PINNED_REPO)
    language = escape(repo.get("language") or "")
    stars = repo.get("stargazers_count", 0)
    forks = repo.get("forks_count", 0)
    license_id = escape((repo.get("license") or {}).get("spdx_id") or "")
    meta = f"{language}    ★ {stars}    ⑂ {forks}"
    if license_id and license_id != "NOASSERTION":
        meta += f"    {license_id}"
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{name}">
  <defs><clipPath id="card"><rect width="{width}" height="{height}" rx="8"/></clipPath></defs>
  <g clip-path="url(#card)">
    <image href="{header_data_uri()}" x="0" y="0" width="{width}" height="{img_h}" preserveAspectRatio="xMidYMid slice"/>
    <rect x="0" y="{img_h}" width="{width}" height="{bar_h}" fill="#0d0d0d"/>
  </g>
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="8" fill="none" stroke="#E4E2E2"/>
  <text x="{width / 2}" y="{img_h + 26}" text-anchor="middle" font-family="'Segoe UI', Ubuntu, Sans-Serif" font-size="14" font-weight="700" fill="#ffffff">{escape(meta)}</text>
</svg>
"""

def total_stars() -> int:
    # Personal account plus every org, non-fork repos only. The old
    # third-party star counter only saw the personal account (and now
    # returns 0), so the badge understated the real total.
    total = 0
    for owner in [USER, *ORGS]:
        page = 1
        while True:
            repos = api(
                f"https://api.github.com/users/{owner}/repos"
                f"?per_page=100&page={page}&type=owner"
            )
            if not repos:
                break
            total += sum(
                r.get("stargazers_count", 0) for r in repos if not r.get("fork")
            )
            if len(repos) < 100:
                break
            page += 1
    return total


def stars_badge_svg(stars: int) -> str:
    # Same for-the-badge look as the badge it replaces: red label
    # segment with a white star, black value segment.
    label = "STARS"
    value = str(stars)
    label_w = 78
    value_w = 16 + 9 * len(value)
    width = label_w + value_w
    height = 28
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{label}: {value}">
  <rect width="{label_w}" height="{height}" fill="{RED}"/>
  <rect x="{label_w}" width="{value_w}" height="{height}" fill="#000000"/>
  <path d="M14 6.2l2.1 4.6 5 .6-3.7 3.4 1 4.9-4.4-2.5-4.4 2.5 1-4.9-3.7-3.4 5-.6z" fill="#ffffff"/>
  <g font-family="'Segoe UI', Ubuntu, Sans-Serif" font-size="11" font-weight="700" letter-spacing="1">
    <text x="{label_w - 8}" y="18.5" text-anchor="end" fill="#ffffff">{label}</text>
    <text x="{label_w + value_w / 2}" y="18.5" text-anchor="middle" fill="#ffffff">{value}</text>
  </g>
</svg>
"""


def main() -> None:
    ASSETS.mkdir(exist_ok=True)
    days = contributions()
    (ASSETS / "activity-graph.svg").write_text(activity_svg(days), encoding="utf-8")
    repo = api(f"https://api.github.com/repos/{PINNED_REPO}")
    (ASSETS / "pinned-repo.svg").write_text(pinned_svg(repo), encoding="utf-8")
    stars = total_stars()
    (ASSETS / "stars-badge.svg").write_text(stars_badge_svg(stars), encoding="utf-8")
    print(f"activity: {len(days)} days, total {sum(d['contributionCount'] for d in days)}")
    print(f"pinned: {repo.get('full_name')} ★{repo.get('stargazers_count')}")
    print(f"stars: {stars} (personal + {', '.join(ORGS)})")


if __name__ == "__main__":
    main()
