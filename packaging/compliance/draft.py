"""Append verified files to a draft. Never replace, delete or publish."""
import argparse
import json
from pathlib import Path
import re
import subprocess

from collect import digest
from prepare import artwork, verify_matrix
from release_assets import read_version


def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)


def plan(files, assets):
    existing = {item["name"]: item for item in assets}
    pending = []
    for path in files:
        asset = existing.get(path.name)
        if asset is None:
            pending.append(path)
        elif (asset["state"] != "uploaded" or asset["size"] != path.stat().st_size
              or asset["digest"] != "sha256:" + digest(path)):
            raise ValueError(f"Existing release asset conflicts: {path.name}. Review manually.")
    return pending


def supplement(folder, version):
    sums = folder / "SOURCE-SHA256SUMS.txt"
    paths = [sums]
    for line in sums.read_text().splitlines():
        checksum, name = line.split("  ")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]+", name) or (folder / name).is_symlink():
            raise ValueError(name)
        path = folder / name
        if digest(path) != checksum:
            raise ValueError(f"Checksum mismatch: {path}")
        paths.append(path)
    prefix = f"ssddr-{version}"
    required = {"COMPLIANCE.md", "SOURCE_DOWNLOADS.md", "DISTRIBUTION_NOTICES.md",
                prefix + "-inventory.json", prefix + "-source-manifest.json", prefix + ".cdx.json",
                prefix + "-licenses.tar.gz", *(prefix + "-" + k + "-sources.tar.gz"
                                               for k in ("runtime", "application", "third-party"))}
    if not required <= {p.name for p in paths}:
        raise ValueError("Incomplete supplement set")
    return paths


def stage(tag, revision, installers, sums, folder):
    version = read_version()
    if tag not in (version, f"v{version}"):
        raise ValueError(tag)
    remote = gh("api", "repos/{owner}/{repo}/commits/" + tag, "--jq", ".sha").strip()
    if remote != revision:
        raise ValueError("Remote tag does not match the reviewed revision")
    verify_matrix(installers, sums, version)
    files = [sums, *sorted(installers.iterdir()), *supplement(folder, version)]
    report = json.loads((folder / f"ssddr-{version}-inventory.json").read_bytes())
    if report["status"] not in ("PASS", "WARNING", "REVIEW_REQUIRED"):
        raise ValueError("Cannot stage a blocked or unrecognized compliance report")
    if report["status"] == "REVIEW_REQUIRED" and any(p.name.endswith("-resources.tar.gz") for p in files):
        raise ValueError("Resource clearance incomplete")
    if any(p.name.endswith("-models.tar.gz") for p in files) != (
            report.get("reviews", {}).get("models", {}).get("status") == "PASS"):
        raise ValueError("Model archive and grant disagree")
    if report["revision"] != revision or report["installer_manifest"] != digest(sums):
        raise ValueError("Review does not match this installer set")
    releases = json.loads(gh("api", "--paginate", "--slurp", "repos/{owner}/{repo}/releases?per_page=100"))
    matches = [r for page in releases for r in page if r["tag_name"] == tag]
    if not matches:
        gh("release", "create", tag, "--verify-tag", "--draft", "--title", f"SSDDR {version}",
           "--notes", f"**{report['status']}** · Draft for maintainer review. See COMPLIANCE.md.\n\n"
           "Standalone binaries are distributed under GPLv3. SSDDR source retains its MIT license. "
           "See DISTRIBUTION_NOTICES.md and SOURCE_DOWNLOADS.md beside the source archives. "
           "Check SHA256SUMS.txt and SOURCE-SHA256SUMS.txt before installation.\n\n"
           + artwork.attribution(markdown=True))
        release_id = gh("release", "view", tag, "--json", "databaseId", "--jq", ".databaseId").strip()
    else:
        [release] = matches
        release_id = release["id"]
    endpoint = f"repos/{{owner}}/{{repo}}/releases/{release_id}"

    def current():
        r = json.loads(gh("api", endpoint))
        if not r["draft"] or r["tag_name"] != tag:
            raise ValueError("Expected the existing unpublished draft")
        return r["assets"]

    pending = plan(files, current())
    if pending:
        gh("release", "upload", tag, *pending)
    if plan(files, current()):
        raise ValueError("Incomplete GitHub upload")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("revision")
    for arg in ("installers", "sums", "folder"):
        parser.add_argument(arg, type=Path)
    stage(**vars(parser.parse_args()))
