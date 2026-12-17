"""Check that the git tag, OCI reference, and Registry metadata agree."""

import argparse
import json
import os
import re
import tomllib
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "sustainablenlp/mcp-job-insights"
SERVER_NAME = "io.github.sustainablenlp/mcp-job-insights"
REGISTRY_URL = "https://registry.modelcontextprotocol.io"
PACKAGE_FIELDS = ("registryType", "identifier", "transport")
README_IMAGE = re.compile(rf"ghcr\.io/{re.escape(REPOSITORY)}:[\w.-]+")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag", nargs="?")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--listing-url", action="store_true")
    mode.add_argument("--verify-listing", type=Path, metavar="JSON")
    args = parser.parse_args()
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    manifest = json.loads((ROOT / "server/server.json").read_text(encoding="utf-8"))
    version = project["project"]["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise SystemExit("Release version must use X.Y.Z.")
    if args.tag is not None and args.tag != f"v{version}":
        raise SystemExit(f"Expected release tag v{version}, got {args.tag}.")
    if manifest["version"] != version or manifest["name"] != SERVER_NAME:
        raise SystemExit("Registry version and server name must match the project.")
    if manifest["repository"]["url"] != f"https://github.com/{REPOSITORY}":
        raise SystemExit("Registry repository URL must match the project's GitHub repository.")
    packages = manifest["packages"]
    image = f"ghcr.io/{REPOSITORY}:{version}"
    if len(packages) != 1 or any(
        packages[0].get(key) != value for key, value in {
            "registryType": "oci",
            "identifier": image,
            "transport": {"type": "stdio"},
        }.items()
    ):
        raise SystemExit(f"Registry manifest must point to the stdio image {image}.")
    readme_images = set(README_IMAGE.findall((ROOT / "README.md").read_text(encoding="utf-8")))
    if readme_images != {image}:
        raise SystemExit(f"README install examples must use {image}.")
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    if f'io.modelcontextprotocol.server.name="{SERVER_NAME}"' not in dockerfile:
        raise SystemExit("Dockerfile ownership label must match the Registry server name.")

    if args.listing_url:
        print(f"{REGISTRY_URL}/v0.1/servers/{quote(SERVER_NAME, safe='')}/versions/{version}")
        return
    if args.verify_listing is not None:
        published = json.loads(args.verify_listing.read_text(encoding="utf-8"))["server"]
        published_packages = published.get("packages", [])
        if (
            published.get("name") != SERVER_NAME
            or published.get("version") != version
            or len(published_packages) != 1
            or any(published_packages[0].get(key) != packages[0][key] for key in PACKAGE_FIELDS)
        ):
            raise SystemExit(f"The published listing does not match {SERVER_NAME} at {image}.")
        print(f"Verified published listing for {SERVER_NAME} at {image}.")
        return

    if output := os.getenv("GITHUB_OUTPUT"):
        with open(output, "a", encoding="utf-8") as handle:
            print(f"image={image}", file=handle)
            print(f"server_name={SERVER_NAME}", file=handle)
    print(f"Validated v{version}: {image} ({SERVER_NAME})")


if __name__ == "__main__":
    main()
