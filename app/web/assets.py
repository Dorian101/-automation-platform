from functools import cache
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TEMPLATES_DIR = ROOT / "templates"
FONTS_DIR = ROOT / "fonts"
SCRIPTS = {
    "/" + name: (ROOT / name.replace("-", "_")).read_bytes()
    for name in (
        "about-hero.js", "about-page.js", "project-page.js", "feedback.js",
        "contact.js", "push.js", "passkey.js", "live-page.js", "events.js", "sw.js",
    )
}
SCRIPT_URLS = {
    path: f"{path}?v={sha256(body).hexdigest()[:16]}"
    for path, body in SCRIPTS.items() if path != "/sw.js"
}


@cache
def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@cache
def load_template(name: str) -> str:
    source = (TEMPLATES_DIR / name).read_text(encoding="utf-8")
    for path, url in SCRIPT_URLS.items():
        source = source.replace(f'src="{path}"', f'src="{url}"')
    return source
