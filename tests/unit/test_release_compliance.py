"""Small offline fixtures for the release tools. No Qt or GitHub credentials needed."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tarfile

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "packaging/compliance"
sys.path.insert(0, str(TOOLS))
import collect
import draft
import materials
import prepare
import review
import sources
import wheels

POLICY = json.loads((TOOLS / "policy.json").read_bytes())


def fixture_install(tmp_path):
    base = tmp_path / "opt/ssddr/_internal"
    lib = base / "demo/library.so"
    lib.parent.mkdir(parents=True)
    lib.write_bytes(b"\x7fELF demo")
    (base / "logo.png").write_bytes(b"abc")
    notices = base / "licenses"
    notices.mkdir()
    (notices / "LICENSE").write_text("MIT")
    item = dict(version="2", notices=["LICENSE"])
    info = dict(POLICY["conditions"], ssddr="1.2", platform="linux", architecture="x86_64",
                distributions={"Demo": item}, native_paths=["demo/library.so"])
    (notices / "bundle-inventory.json").write_bytes(collect.encode(info))
    package = tmp_path / "package.deb"
    package.write_bytes(b"DEB")
    out = tmp_path / "evidence"
    return collect.collect(tmp_path, "ubuntu22.04", out, package), out / "ubuntu22.04/licenses"


def test_installed_payload_and_license_changes(tmp_path):
    info, notices = fixture_install(tmp_path)
    assert not info["unmatched"]
    assert len(info["binaries"]) == len(info["assets"]) == 1
    assert (notices / "LICENSE").read_text() == "MIT"
    lock = {("demo", "2"): {"source": {"registry": "pypi"}}}
    policy = dict(POLICY, licenses={"demo": "MIT"})
    issues, initial = review.inspect(info, lock, policy, notices)
    assert not issues
    policy["licenses"]["demo"] = "GPL-3.0-only"
    assert review.inspect(info, lock, policy, notices)[1] != initial
    (notices / "LICENSE").unlink()
    assert review.inspect(info, lock, policy, notices)[0][0][0] == "BLOCKED"
    info["distributions"]["Demo"]["version"] = "3"
    assert any("uv.lock" in m for _, m in review.inspect(info, lock, policy, notices)[0])


def test_native_reconciliation_and_assets(tmp_path):
    info, notices = fixture_install(tmp_path)
    info["unmatched"] = ["other.dll"]
    result, old = review.inspect(info, {}, POLICY, notices)
    assert any("other.dll" in m for _, m in result)
    info["assets"]["logo.png"] = "changed"
    info["binaries"]["other.so"] = {"owner": "new"}
    issues, new = review.inspect(info, {}, POLICY, notices)
    assert any("origin" in m for _, m in issues)
    assert all(new[k] != old[k] for k in old)
    assert review.native_component("libquadmath-828275a7.so", POLICY)["source"].endswith(".src.rpm")


def test_decisions_are_scoped_and_reusable():
    record = {"version": "2", "license": "MIT", "origin": "abc"}
    status, token = review.decision(POLICY, "demo", record)
    assert status == "REVIEW_REQUIRED"
    entry = dict(fingerprint=token, reviewer="fixture", evidence="test", decision="approved")
    policy = {"decisions": {"demo": entry}}
    assert review.decision(policy, "demo", record)[0] == "PASS"
    for k in record:
        assert review.decision(policy, "demo", {**record, k: "new"})[0] == "REVIEW_REQUIRED"
    entry["decision"] = "rejected"
    assert review.decision(policy, "demo", record)[0] == "BLOCKED"


def test_exact_git_input_and_deterministic_archives(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", tmp_path, *args], text=True).strip()
    git("init", "-q")
    (tmp_path / "pyproject.toml").write_text('[project]\nversion="1.2"')
    (tmp_path / "uv.lock").write_text('[[package]]\nname="simpleSingleDishDataReductor"\nversion="1.2"')
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/data").write_bytes(b"omit")
    git("add", ".")
    git("-c", "user.name=Builder", "-c", "user.email=test@example.invalid", "commit", "-qm", "source")
    rev = git("rev-parse", "HEAD")
    (tmp_path / "pyproject.toml").write_text("modified")
    version, files, _ = materials.resolve(tmp_path, rev)
    assert version == "1.2" and "tests/data" not in files
    a, b = tmp_path / "a.tar.gz", tmp_path / "b.tar.gz"
    sources.archive(a, files)
    sources.archive(b, dict(reversed(list(files.items()))))
    assert a.read_bytes() == b.read_bytes()
    with tarfile.open(a) as tar:
        assert b"1.2" in tar.extractfile("pyproject.toml").read()
    with pytest.raises(ValueError):
        sources.tree(tmp_path, "HEAD", ["src"])


def test_checksums_and_missing_sources(tmp_path):
    expected = sha256(b"original").hexdigest()
    url = "https://example.invalid/a"
    (tmp_path / expected).write_bytes(b"changed")
    for value in (expected, "", "xyz"):
        with pytest.raises(ValueError):
            sources.fetch(tmp_path, url, value)
    (tmp_path / expected).write_bytes(b"original")
    assert sources.fetch(tmp_path, url, expected).is_file()
    policy = {"sdists": ["demo"], "git": {}, "sources": {}}
    manifest = dict(errors=[], archives={}, sources={}, resources={})
    errors = review.validate_sources(manifest, tmp_path, policy, {("demo", "1"): {}})
    assert any("sdist" in e for e in errors)
    assert any("application" in e for e in errors)


def test_installer_membership_and_repeat_upload(tmp_path):
    packages = tmp_path / "packages"
    packages.mkdir()
    sums = tmp_path / "SHA256SUMS.txt"
    for target in prepare.TARGETS:
        path = packages / prepare.installer_name(target, "1.2")
        path.write_bytes(target.encode())
    prepare.generate_checksums(packages, sums, "1.2")
    prepare.verify_matrix(packages, sums, "1.2")
    asset = dict(name=path.name, digest="sha256:" + collect.digest(path),
                 size=path.stat().st_size, state="uploaded")
    assert draft.plan([path], []) == [path]
    assert draft.plan([path], [asset]) == []
    path.write_bytes(b"changed")
    with pytest.raises(ValueError):
        draft.plan([path], [asset])
    with pytest.raises(ValueError):
        prepare.verify_matrix(packages, sums, "1.2")
    path.unlink()
    with pytest.raises(ValueError):
        prepare.verify_matrix(packages, sums, "1.2")


def test_manifest_and_bom_are_deterministic(tmp_path):
    info, notices = fixture_install(tmp_path)
    review.inspect(info, {("demo", "2"): {"source": {}}}, POLICY, notices)
    result = review.bom("1.2", {"demo": info})
    assert result["bomFormat"] == "CycloneDX"
    assert [c["type"] for c in result["components"]] == ["library", "file"]
    assert collect.encode(result) == collect.encode(dict(reversed(list(result.items()))))
    prepare.checksums(notices, [notices / "LICENSE"])
    with pytest.raises(ValueError):
        draft.supplement(notices, "1.2")


def test_wheel_selection_and_non_native_data():
    urls = [{"url": "demo-1-cp312-cp312-" + target + ".whl"} for target in
            ["macosx_14_0_arm64", "win_amd64", "manylinux_2_28_x86_64"]]
    info = dict(platform="win32", architecture="AMD64", python="3.12.13")
    assert wheels.select(urls, info) == [urls[1]]
    assert wheels.macho_text(b"other", "x86_64") is None


def test_mandatory_input_changes(tmp_path):
    info, notices = fixture_install(tmp_path)
    info["distributions"] = {"PyQt6-Qt6": {"version": "99.1", "notices": ["LICENSE"]}}
    problems, _ = review.inspect(info, {("pyqt6-qt6", "99.1"): {"source": {}}}, POLICY, notices)
    assert ("BLOCKED", "Pin matching Qt module sources and notices") in problems
    info["notice_hashes"]["LICENSE"] = "broken"
    problems, _ = review.inspect(info, {}, POLICY, notices)
    assert any("modified notice" in error for _, error in problems)


def test_draft_guard_preserves_assets_and_editorial_text(monkeypatch, tmp_path):
    tag = "v1.2"
    revision = "a" * 40
    folder = tmp_path / "assets"
    folder.mkdir()
    sums = tmp_path / "SHA256SUMS.txt"
    for target in prepare.TARGETS:
        (folder / prepare.installer_name(target, "1.2")).write_bytes(target.encode())
    prepare.generate_checksums(folder, sums, "1.2")
    inventory = tmp_path / "ssddr-1.2-inventory.json"
    inventory.write_bytes(collect.encode(dict(revision=revision, installer_manifest=collect.digest(sums), status="REVIEW_REQUIRED")))
    monkeypatch.setattr(draft, "read_version", lambda: "1.2")
    monkeypatch.setattr(draft, "supplement", lambda *_: [inventory])
    release = dict(id=1, tag_name=tag, draft=True, assets=[], body="approved copy")
    writes = []

    def gh(*args):
        if args[:2] == ("release", "upload"):
            writes.append(args)
            for path in args[3:]:
                release["assets"].append(dict(name=path.name, digest="sha256:" + collect.digest(path),
                                              size=path.stat().st_size, state="uploaded"))
            return ""
        assert args[0] == "api"
        if "/commits/" in args[1]:
            return revision
        return json.dumps([[release]] if "--paginate" in args else release)

    monkeypatch.setattr(draft, "gh", gh)
    for _ in range(2):
        draft.stage(tag, revision, folder, sums, tmp_path)
    assert len(writes) == 1 and len(release["assets"]) == 10
    release["draft"] = False
    with pytest.raises(ValueError, match="unpublished"):
        draft.stage(tag, revision, folder, sums, tmp_path)
    assert len(writes) == 1 and release["body"] == "approved copy"


def test_warning_is_advisory_and_blocked_wins():
    issues = [("WARNING", "removed dependency")]
    assert prepare.release_status(issues) == "WARNING"
    issues += [("BLOCKED", "missing source"), ("REVIEW_REQUIRED", "grant")]
    assert prepare.release_status(issues) == "BLOCKED"
    assert prepare.release_status([]) == "PASS"


def test_artwork_credit_and_independent_permissions():
    credit = prepare.artwork
    assert credit.ARTIST == "Oliwia Binkowska-Durjasz"
    for name in ("README.md", "THIRD_PARTY_NOTICES.md"):
        assert credit.attribution(markdown=True) in (TOOLS.parents[1] / name).read_text(encoding="utf-8")
    assert credit.PORTFOLIO in credit.attribution(markdown=False).splitlines()
    manifest = {"resources": {"deathstardeleter.svg": "icon", "logo-umk-en.png": "logo"}}

    def inputs(name):
        return prepare.approval_inputs(name, manifest, {}, POLICY)

    icon, ncu = inputs("artwork"), inputs("branding")
    policy = dict(POLICY, decisions={})
    assert review.decision(policy, "artwork", [policy["reviews"]["artwork"], icon])[0] == "REVIEW_REQUIRED"
    manifest["resources"]["logo-umk-en.png"] = "changed"
    assert inputs("artwork") == icon and inputs("branding") != ncu
    manifest["resources"]["deathstardeleter.svg"] = "changed"
    assert inputs("artwork") != icon


def test_factory_grant_tracks_only_the_two_approved_weights(tmp_path):
    grant = POLICY["decisions"]["models"]
    record = (prepare.PROJECT / grant["evidence"]).read_text(encoding="utf-8")
    assert grant["fingerprint"] in record
    assert len(grant["sha256"]) == 2
    for name, digest in grant["sha256"].items():
        assert name in record and digest in record
    resources = {"ssddr-next/" + k: v for k, v in grant["sha256"].items()}
    resources["logo.png"] = "unrelated"

    def status():
        models = prepare.approval_inputs("models", {"resources": resources}, {}, POLICY)
        return review.decision(POLICY, "models", [POLICY["reviews"]["models"], models])

    assert status() == ("PASS", grant["fingerprint"])
    resources["ssddr-next/scan_annotator.onnx"] = "changed"
    assert status()[0] == "REVIEW_REQUIRED"

    path = tmp_path / "models.tar.gz"
    expected = {"a.onnx": sha256(b"approved").hexdigest()}
    files = {"a.onnx": (b"approved", False)}
    sources.archive(path, files)
    prepare.verify_model_archive(path, expected)
    for wrong in ({}, {"a.onnx": (b"changed", False)}, {**files, "logo.png": (b"held", False)}):
        sources.archive(path, wrong)
        with pytest.raises(ValueError):
            prepare.verify_model_archive(path, expected)
