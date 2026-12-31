"""Every corner in the web app comes from one of the shared sizes in web/src/index.css, so buttons keep one shape."""

import re
from pathlib import Path

WEB = Path(__file__).parents[1] / "web" / "src"
# 50% is a circle, 0 a square row inside an already rounded list
ALLOWED = {f"var(--radius-{name})" for name in ("card", "box", "control", "tag", "pill", "ask")} | {"50%", "0"}


def test_corners_use_the_shared_sizes() -> None:
    wrong = [
        f"{path.relative_to(WEB)}: {value}"
        for path in sorted(WEB.rglob("*.css"))
        for value in re.findall(r"border[a-z-]*radius:\s*([^;}]+)", path.read_text(encoding="utf-8"))
        if not set(value.split()) <= ALLOWED
    ]
    assert not wrong, "Use a shared --radius-* size:\n" + "\n".join(wrong)
