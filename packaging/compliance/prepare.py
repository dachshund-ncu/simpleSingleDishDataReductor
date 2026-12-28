"""Generate offline review evidence and release supplements. Never publish."""
import argparse
from hashlib import file_digest
import json
from pathlib import Path
import sys
import tarfile
import tempfile

from collect import digest, encode
from materials import HERE, PROJECT, prepare, resolve
from review import bom, decision, inspect, validate_sources
from sources import archive, fetch
from wheels import compare, compare_runtime

sys.path.insert(0, str(HERE.parent))
from release_assets import TARGETS, generate_checksums, installer_name  # noqa: E402


sys.path.insert(0, str(PROJECT / "src"))
from simpleSingleDishDataReductor import artwork  # noqa: E402


def verify_matrix(directory, sums, version):
    with tempfile.TemporaryDirectory() as work:
        actual = Path(work) / "sums"
        generate_checksums(directory, actual, version)
        if actual.read_bytes() != sums.read_bytes():
            raise ValueError("Installer checksum manifest mismatch")


def supplemental_notices(policy, cache):
    texts = {"SSDDR-artwork.txt": ((artwork.attribution(markdown=False) + "\n").encode(), False)}
    for name in ("Inno.txt", "llvm.txt", "openssl.txt", "zlib.txt", "standalone.tar.gz", "mesa.tar.xz"):
        spec = policy["sources"][name]
        path = fetch(cache, spec["url"], spec["sha256"])
        if name.endswith(".txt"):
            texts[name] = (path, False)
            continue
        with tarfile.open(path) as tar:
            for member in tar:
                base = Path(member.name).name
                if member.isfile() and (base.startswith("LICENSE.") or base == "license.html"):
                    texts[name + "/" + base] = (tar.extractfile(member).read(), False)
    # Include the upstream attribution catalog and referenced license texts.
    # The PDF/Chromium collection is already carried inside each installer.
    for name, spec in policy["sources"].items():
        if spec["group"] != "qt" or name.startswith("qtwebengine-"):
            continue
        with tarfile.open(fetch(cache, spec["url"], spec["sha256"])) as tar:
            for member in tar:
                base = Path(member.name).name.lower()
                if member.isfile() and (base.startswith(("license", "copying", "copyright", "notice"))
                                        or base == "qt_attribution.json" or "/LICENSES/" in member.name):
                    texts["Qt/" + member.name] = (tar.extractfile(member).read(), False)
    return texts


def checksums(directory, paths):
    lines = []
    for path in sorted(paths, key=lambda p: p.name):
        if not path.is_file() or path.is_symlink() or not 0 < path.stat().st_size < 2**31:
            raise ValueError(f"Bad release asset: {path}")
        lines.append(f"{digest(path)}  {path.name}\n")
    (directory / "SOURCE-SHA256SUMS.txt").write_bytes("".join(lines).encode())


def release_status(problems):
    return max(["PASS", *(s for s, _ in problems)],
               key=["PASS", "WARNING", "REVIEW_REQUIRED", "BLOCKED"].index)


def verify_model_archive(path, expected):
    remaining = dict(expected)
    with tarfile.open(path) as tar:
        for member in tar:
            checksum = remaining.pop(member.name, None)
            if not checksum or not member.isfile() or file_digest(tar.extractfile(member), "sha256").hexdigest() != checksum:
                raise ValueError(f"Unverified model archive member: {member.name}")
    if remaining:
        raise ValueError("Missing factory weights")


def review(revision, installers, sums, evidence, out, cache, reuse=False):
    policy = json.loads((HERE / "policy.json").read_bytes())
    version, _, locked = resolve(PROJECT, revision)
    prefix = f"ssddr-{version}"
    verify_matrix(installers, sums, version)
    manifest_path = out / f"{prefix}-source-manifest.json"
    manifest = json.loads(manifest_path.read_bytes()) if reuse else prepare(revision, out, cache, policy)
    if manifest["revision"] != revision or manifest["version"] != version:
        raise ValueError("Wrong source revision")
    problems = [("BLOCKED", e) for e in validate_sources(manifest, out, policy, locked)]
    inventories, reviews = {}, {}
    notices = supplemental_notices(policy, cache)
    for target, (_, system, _) in TARGETS.items():
        folder = evidence / target
        info = json.loads((folder / "inventory.json").read_bytes())
        expected = installer_name(target, version)
        if (info["target"] != target or info["ssddr"] != version or info["installer"] != expected
                or info["platform"] != {"windows": "win32", "macos": "darwin", "linux": "linux"}[system]
                or info["architecture"].lower().replace("amd64", "x86_64") !=
                ("arm64" if target.endswith("arm64") else "x86_64")
                or info["installer_sha256"] != digest(installers / expected)):
            raise ValueError(f"Evidence does not match {target}")
        issues, tokens = inspect(info, locked, policy, folder / "licenses")
        issues += compare(info, locked, cache, policy["verify_wheels"])
        runtime = policy["runtime"][info["platform"] + "-" + info["architecture"].lower()]
        unmatched = compare_runtime(info, cache, runtime)
        if unmatched:
            info["unmatched_runtime"] = unmatched
            for row in info["binaries"].values():
                if row["sha256"] in policy["runtime_evidence"]:
                    row["matching_runner_files"] = policy["runtime_evidence"][row["sha256"]]
            # System DLLs have a separate redistribution review.
            unknown = [n for n in unmatched if not n.startswith(("api-ms-", "ucrtbase", "msvcp", "vcruntime"))]
            confirmed = {r["name"] for r in info["binaries"].values() if "matching_runner_files" in r}
            unknown = sorted(set(unknown) - confirmed)
            if unknown:
                name = f"{target}/external"
                record = {k: v for k, v in info["binaries"].items() if Path(k).name.lower() in unknown}
                status, token = decision(policy, name, record)
                tokens[name] = dict(status=status, fingerprint=token)
                if status != "PASS":
                    issues.append((status, "Check external runtime files " + ", ".join(unknown)))
        problems.extend((status, f"{target} {message}") for status, message in issues)
        for k, token in tokens.items():
            if k in reviews and reviews[k] != token:
                problems.append(("REVIEW_REQUIRED", f"{target} differs for {k}"))
            reviews[k] = token
        for path, checksum in info["notice_hashes"].items():
            file = folder / "licenses" / path
            if file.is_file():
                notices[f"{target}/{path}"] = (file, False)
        if system == "windows":
            inno = (folder / "licenses/Inno-Setup.txt").read_text(encoding="utf-8").splitlines()[0]
            if policy["conditions"]["inno"] not in inno:
                problems.append(("WARNING", "Compare Inno Setup credit with the compiler log in the revision record"))
        inventories[target] = info
    baseline = json.loads((HERE / "baseline.json").read_bytes())
    for name, row in reviews.items():
        if name.endswith("/external"):
            continue
        if row["status"] == "PASS":
            continue
        if row["status"] == "BLOCKED" or baseline.get(name) != row["fingerprint"]:
            problems.append((row["status"], f"Review new or changed {name}"))
        else:
            row["status"] = "UNCHANGED"
    for name in baseline.keys() - reviews.keys():
        problems.append(("WARNING", f"No longer present: {name}"))
    for name, message in policy["reviews"].items():
        evidence_key = approval_inputs(name, manifest, inventories, policy)
        status, token = decision(policy, name, [message, evidence_key])
        reviews[name] = dict(status=status, fingerprint=token)
        if status != "PASS":
            problems.append((status, message))
    models = approval_inputs("models", manifest, inventories, policy)
    for target, info in inventories.items():
        installed = {Path(k).name: v for k, v in info["assets"].items() if k.endswith(".onnx")}
        if installed != models:
            problems.append(("BLOCKED", f"Factory model mismatch on {target}"))
    approved = reviews["models"]["status"] == "PASS"
    model_notice = "Factory model redistribution requires review."
    if approved:
        grant = policy["decisions"]["models"]
        if models != grant["sha256"]:
            raise ValueError("Model decision does not match the recorded digests")
        expected = {f"{prefix}/src/simpleSingleDishDataReductor/ml/factory/{k}": v for k, v in models.items()}
        verify_model_archive(out / f"{prefix}-models.tar.gz", expected)
        notices["RT32-run-001.md"] = (PROJECT / grant["evidence"], False)
        model_notice = """The factory ONNX model weights originating from RT32 Spectral Classifier,
`run_001`, are distributed with the explicit permission of their owner,
Jamnik zagłady, as part of SSDDR and its official distribution materials.
The grant excludes training data and annotations. See RT32-run-001.md in
the license archive for the two covered digests. This grant supersedes
earlier requests for permission for these weights in the tagged notices."""
    status = release_status(problems)
    report = {"status": status, "issues": sorted(problems), "reviews": reviews, "targets": inventories,
              "revision": revision, "installer_manifest": digest(sums)}
    files = {f"{prefix}-inventory.json": encode(report), f"{prefix}.cdx.json": encode(bom(version, inventories))}
    notices_path = out / f"{prefix}-licenses.tar.gz"
    archive(notices_path, notices)
    for name in ("SOURCE_DOWNLOADS.md", "DISTRIBUTION_NOTICES.md"):
        files[name] = (HERE / name).read_text(encoding="utf-8").replace("@VERSION@", version).replace(
            "@MODELS@", model_notice).replace("@ARTWORK@", artwork.attribution(markdown=True)).replace(
            "@REVISION@", revision).replace("@EPOCH@", str(manifest["timestamp"])).encode()
    summary = [f"# SSDDR {version} · {status}", "", f"Revision `{revision}`", "",
               "| Target | Distributions | Native files | Notice files | Unmatched |",
               "| --- | ---: | ---: | ---: | ---: |"]
    for target, data in inventories.items():
        summary.append(f"| {target} | {len(data['components'])} | {len(data['binaries'])} | "
                       f"{len(data['notice_hashes'])} | {len(data['unmatched'])} |")
    summary += ["", "## Action items", ""] + [f"- **{s}** {msg}" for s, msg in sorted(problems)]
    record = HERE / "records" / f"{revision}.md"
    if record.is_file():
        summary += ["", record.read_text(encoding="utf-8")]
    summary += ["", "The inventory includes review fingerprints. A baseline match records unchanged inputs only.",
                "Check the source manifest and approvals before public distribution."]
    files["COMPLIANCE.md"] = ("\n".join(summary) + "\n").encode()
    for name, data in files.items():
        (out / name).write_bytes(data)
    assets = [manifest_path, notices_path, *(out / n for n in files)]
    for group, row in manifest["archives"].items():
        if group == "models" and not approved:
            continue
        if group != "resources" or status in ("PASS", "WARNING"):
            assets.append(out / row["name"])
    checksums(out, assets)
    print("\n".join(summary))
    return status


def approval_inputs(name, manifest, inventories, policy):
    if name == "artwork":
        return [artwork.attribution(markdown=True),
                {k: v for k, v in manifest["resources"].items() if k.endswith(".svg")}]
    if name in ("models", "branding", "catalogue"):
        suffixes = {"models": (".onnx",), "branding": (".png",), "catalogue": (".dat",)}
        return {Path(k).name: v for k, v in manifest["resources"].items() if k.endswith(suffixes[name])}
    if name == "windows":
        return {k: v for k, v in inventories["windows-x86_64"]["binaries"].items()
                if v["owner"] == "microsoft-runtime"}
    if name == "native":
        return [policy["native"], policy["runtime"], policy["sources"], {t: {p: v for p, v in d["binaries"].items()
                if v["owner"] != "ssddr"} for t, d in inventories.items()}]
    return [policy["licenses"], policy["conditions"], policy["git"], policy["sdists"],
            artwork.attribution(markdown=True),
            digest(HERE / "DISTRIBUTION_NOTICES.md"), digest(HERE / "SOURCE_DOWNLOADS.md")]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("revision")
    for arg in ("installers", "sums", "evidence", "out", "cache"):
        parser.add_argument(arg, type=Path)
    parser.add_argument("--reuse", action="store_true", help="Recheck previously generated local sources")
    if review(**vars(parser.parse_args())) == "BLOCKED":
        raise SystemExit("Resolve blocking distribution findings before staging.")
