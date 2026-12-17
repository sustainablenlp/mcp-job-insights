#!/usr/bin/env bash
# Publish the tested OCI archive once, or reuse an identical release tag.
set -euo pipefail

archive="$1"
image="$2"
: "${GITHUB_OUTPUT:?GitHub Actions output file is required}"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT

skopeo inspect --raw "oci-archive:$archive" > "$work/expected.json"
expected="$(skopeo manifest-digest "$work/expected.json")"

if skopeo inspect --raw "docker://$image" > "$work/existing.json" 2> "$work/inspect.log"; then
    existing="$(skopeo manifest-digest "$work/existing.json")"
    if [[ "$existing" != "$expected" ]]; then
        echo "Refusing to replace $image ($existing) with a different image ($expected)." >&2
        exit 1
    fi
    echo "$image already points to $expected."
elif grep -Eiq ': (manifest unknown|name unknown)(:|"|$)' "$work/inspect.log"; then
    skopeo copy --all --preserve-digests --digestfile "$work/pushed.digest" \
        "oci-archive:$archive" "docker://$image"
    if [[ "$(<"$work/pushed.digest")" != "$expected" ]]; then
        echo "The uploaded manifest digest does not match the tested archive." >&2
        exit 1
    fi
else
    cat "$work/inspect.log" >&2
    echo "Could not verify whether $image already exists. Image publication stopped." >&2
    exit 1
fi

printf 'digest=%s\n' "$expected" >> "$GITHUB_OUTPUT"
