#!/usr/bin/env python3
"""Download the matching HERA release through HaRD's shared verifier."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import hard_data


def install(repo_id, revision, output, *, distribution="public", token=None):
    """Use the common downloader; only HERA's release identity is specialised."""
    if not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("Specify an immutable Hugging Face commit SHA")
    if distribution not in {"public", "private"}:
        raise ValueError("Expected public or private distribution")
    if distribution == "private" and token is None:
        token = True  # Explicit private-distribution selection opts into cached credentials.
    result = hard_data.download_release(repo_id, revision, output, root="", token=token,
        expected_archive_name="HERA", expected_distribution=distribution)
    return result.path


def release_pin():
    path = Path(__file__).with_name("data-release.json")
    if not path.is_file():
        return {}
    return json.loads(path.read_text())


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo-id", help="Hugging Face dataset repository")
    p.add_argument("--revision", help="Immutable dataset commit SHA (defaults to the release pin)")
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--distribution", choices=["public", "private"], default="public")
    args = p.parse_args(argv)
    pin = release_pin()
    repo = args.repo_id or (pin.get("repository") if args.distribution == "public" else None)
    revision = args.revision
    if revision is None and args.distribution == "public" and repo == pin.get("repository"):
        revision = pin.get("revision")
    if repo is None or revision is None:
        p.error("A matching dataset repository and immutable revision are required; pass --repo-id and --revision.")
    print(install(repo, revision, args.output, distribution=args.distribution))


if __name__ == "__main__":
    main()
