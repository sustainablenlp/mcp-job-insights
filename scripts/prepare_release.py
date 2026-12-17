"""Prepare and commit the next release version locally."""

from __future__ import annotations

import json
import subprocess
import sys
import tomllib
from pathlib import Path

from check_release import README_IMAGE, ROOT

BUMPS = ("patch", "minor", "major")
RELEASE_FILES = ("pyproject.toml", "server/server.json", "README.md", "uv.lock", "requirements.txt")


def _project_version() -> str:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    return project["project"]["version"]


def _validate(*args: str) -> None:
    subprocess.run(
        [sys.executable, "scripts/check_release.py", *args], cwd=ROOT, check=True
    )


def _git(*args: str, capture_output: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, text=True, capture_output=capture_output
    )


def _require_clean_release_files() -> None:
    try:
        _git("ls-files", "--error-unmatch", "--", *RELEASE_FILES, capture_output=True)
        status = _git("status", "--porcelain", "--", *RELEASE_FILES, capture_output=True)
    except subprocess.CalledProcessError:
        raise SystemExit("Release preparation requires all release files to be tracked by Git.") from None
    if status.stdout:
        raise SystemExit(f"Commit or restore existing release-file edits first:\n{status.stdout}")


def main() -> None:
    auto_patch = sys.argv[1:2] == ["--auto-patch"]
    uv = sys.argv[2 if auto_patch else 1:] or ["uv"]
    _require_clean_release_files()
    old_version = _project_version()
    try:
        bump = "patch" if auto_patch else input(
            f"Current version: {old_version}. Choose patch, minor, or major: "
        ).strip().lower()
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
        readme_path = ROOT / "README.md"
        readme = readme_path.read_text(encoding="utf-8")
        readme_path.write_text(README_IMAGE.sub(package["identifier"], readme), encoding="utf-8")

        subprocess.run(["make", "resolve"], cwd=ROOT, check=True)
        _validate(f"v{version}")
        _git("diff", "--stat", "--", *RELEASE_FILES)
        default_message = f"chore(release): prepare v{version}"
        message = default_message if auto_patch else (
            input(f"Commit message [{default_message}]: ").strip() or default_message
        )
    except (EOFError, KeyboardInterrupt):
        _restore(backups)
        raise SystemExit("Release preparation cancelled. Restored the release files.") from None
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        _restore(backups)
        raise SystemExit(f"Release preparation failed. Restored the release files. {exc}") from None

    try:
        _git("commit", "--only", "-m", message, "--", *RELEASE_FILES)
    except (OSError, subprocess.CalledProcessError):
        raise SystemExit(
            "Git could not commit the release. The validated version changes remain for review."
        ) from None
    print(f"Committed v{version} locally. Review and merge the commit, then push the tag after CI passes.")


def _restore(backups: dict[Path, bytes]) -> None:
    for path, data in backups.items():
        if not path.exists() or path.read_bytes() != data:
            path.write_bytes(data)


if __name__ == "__main__":
    main()
