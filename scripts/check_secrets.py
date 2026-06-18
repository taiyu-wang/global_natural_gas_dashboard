from __future__ import annotations

import re
import subprocess
import sys
import tomllib
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOCAL_SECRETS = ROOT / ".streamlit" / "secrets.toml"
ASSIGNMENT_PATTERN = re.compile(
    r"""(?ix)
    \b([A-Z0-9_]*(?:API_KEY|TOKEN|SECRET|PASSWORD)[A-Z0-9_]*)\b
    \s*[:=]\s*
    ["']([^"']+)["']
    """
)
PLACEHOLDER_MARKERS = {
    "example",
    "optional",
    "paste",
    "placeholder",
    "put_your",
    "your_",
}


def publishable_files() -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files", "-co", "--exclude-standard", "-z"],
        cwd=ROOT,
        check=True,
        capture_output=True,
    )
    return [
        ROOT / value.decode("utf-8")
        for value in result.stdout.split(b"\0")
        if value
    ]


def configured_secrets() -> dict[str, str]:
    if not LOCAL_SECRETS.exists():
        return {}
    with LOCAL_SECRETS.open("rb") as handle:
        values = tomllib.load(handle)
    return {
        key: value
        for key, value in values.items()
        if isinstance(value, str) and value
    }


def is_placeholder(value: str) -> bool:
    normalized = value.strip().lower()
    return not normalized or any(marker in normalized for marker in PLACEHOLDER_MARKERS)


def main() -> int:
    findings: list[str] = []
    secrets = configured_secrets()

    for path in publishable_files():
        if not path.is_file() or path.stat().st_size > 5_000_000:
            continue
        try:
            content = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        relative = path.relative_to(ROOT)

        for name, secret in secrets.items():
            if secret in content:
                findings.append(f"{relative}: contains configured value for {name}")

        for match in ASSIGNMENT_PATTERN.finditer(content):
            name, value = match.groups()
            if not is_placeholder(value):
                findings.append(f"{relative}: suspicious non-placeholder assignment to {name}")

    if findings:
        print("Potential secrets found:")
        for finding in sorted(set(findings)):
            print(f"- {finding}")
        return 1

    print("Secret scan passed: no configured values or suspicious assignments found.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
