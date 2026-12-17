"""Prepare the next release version and its locked dependencies locally."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib

from check_release import ROOT

BUMPS = ("patch", "minor", "major")
RELEASE_FILES = ("pyproject.toml", "server/server.json", "uv.lock", "requirements.txt")


def _project_version() -> str:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return project["project"]["version"]


def _validate(*args: str) -> None:
    subprocess.run(
        [sys.executable, "scripts/check_release.py", *args], cwd=ROOT, check=True
    )


def main() -> None:
    uv = sys.argv[1:] or ["uv"]
    old_version = _project_version()
    try:
        bump = input(f"Current version: {old_version}. Choose patch, minor, or major: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("Release preparation cancelled. Choose patch, minor, or major.") from None
    if bump not in BUMPS:
        raise SystemExit("Release preparation cancelled. Choose patch, minor, or major.")

    try:
        _validate()
    except subprocess.CalledProcessError:
        raise SystemExit("Release metadata must agree before changing the version.") from None
    backups = {ROOT / name: (ROOT / name).read_bytes() for name in RELEASE_FILES}
    try:
        subprocess.run([*uv, "version", "--bump", bump, "--frozen"], cwd=ROOT, check=True)
        version = _project_version()
        manifest_path = ROOT / "server/server.json"
        manifest = json.loads(manifest_path.read_bytes())
        manifest["version"] = version
        package = manifest["packages"][0]
        repository = package["identifier"].rsplit(":", 1)[0]
        package["identifier"] = f"{repository}:{version}"
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

        subprocess.run(["make", "resolve"], cwd=ROOT, check=True)
        _validate(f"v{version}")
    except (OSError, ValueError, subprocess.CalledProcessError, KeyboardInterrupt) as exc:
        for path, data in backups.items():
            if not path.exists() or path.read_bytes() != data:
                path.write_bytes(data)
        raise SystemExit(f"Release preparation failed. Restored the release files. {exc}") from None

    print(f"Prepared v{version}. Review and merge the version changes, then push the tag after CI passes.")


if __name__ == "__main__":
    main()
