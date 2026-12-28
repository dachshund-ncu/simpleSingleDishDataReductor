"""Reconcile observed files, source records and explicitly recorded reviews."""
from hashlib import sha256
from pathlib import Path
import re

from collect import digest, encode, key


def fingerprint(record):
    return sha256(encode(record)).hexdigest()


def decision(policy, name, evidence, default="REVIEW_REQUIRED"):
    token = fingerprint(evidence)
    entry = policy["decisions"].get(name, {})
    if entry.get("fingerprint") == token and entry.get("evidence") and entry.get("reviewer"):
        if entry.get("decision") == "approved":
            return "PASS", token
        if entry.get("decision") == "rejected":
            return "BLOCKED", token
    return default, token


def validate_sources(manifest, directory, policy, locked):
    errors = list(manifest["errors"])
    for group in ("application", "third-party", "runtime", "resources", "models"):
        item = manifest["archives"].get(group)
        if not item and group == "resources" and not manifest["resources"]:
            continue
        if not item or not (directory / item["name"]).is_file() or digest(directory / item["name"]) != item["sha256"]:
            errors.append(f"Missing or corrupt source group {group}")
    sources = manifest["sources"]
    for name in policy["sdists"]:
        [p] = [p for (n, _), p in locked.items() if n == name]
        sdist = p.get("sdist", {})
        if not sdist or not any(s.get("url") == sdist["url"] and
                                "sha256:" + s.get("sha256", "") == sdist["hash"] for s in sources.values()):
            errors.append(f"Missing verified sdist for {name}")
    for name, spec in policy["sources"].items():
        if not spec.items() <= sources.get(name, {}).items():
            errors.append(f"Missing pinned upstream source {name}")
    for name in policy["git"]:
        [p] = [p for (n, _), p in locked.items() if n == name]
        if sources.get(name, {}).get("origin") != p["source"]["git"]:
            errors.append(f"Missing revision for {name}")
    return errors


def native_component(path, policy):
    basename = Path(path).name
    for rule in policy["native"]:
        if re.fullmatch(rule["pattern"], basename, re.I):
            return {k: v for k, v in rule.items() if k != "pattern"}
    return None


def inspect(info, locked, policy, notices):
    issues, decisions, packages = [], {}, {}
    conditions = policy["conditions"]
    for field in ("python", "python_build", "python_openssl", "python_zlib"):
        k = "darwin_zlib" if field == "python_zlib" and info["platform"] == "darwin" else field
        if conditions[k] != info[field]:
            issues.append(("REVIEW_REQUIRED", f"Refresh runtime sources and credits for {field} {info[field]}"))
    if info["unmatched"]:
        issues.append(("REVIEW_REQUIRED", "Check unmapped native files " + ", ".join(info["unmatched"])))
    for path, checksum in info["notice_hashes"].items():
        file = notices / path
        if not file.is_file() or digest(file) != checksum:
            issues.append(("BLOCKED", f"Recover missing or modified notice {path}"))
    for name, item in info["distributions"].items():
        n = key(name)
        p = locked.get((n, item["version"]))
        if not p:
            issues.append(("BLOCKED", f"Reconcile {name} {item['version']} with uv.lock"))
            continue
        if not item["notices"] or set(item["notices"]) - info["notice_hashes"].keys():
            issues.append(("BLOCKED", f"Supply missing notices for {name}"))
        record = dict(version=item["version"], license=policy["licenses"].get(n),
                      notices={s: info["notice_hashes"].get(s) for s in item["notices"]},
                      origin=p["source"], sdist=p.get("sdist"), wheels=[w["hash"] for w in p.get("wheels", [])])
        if n == "pyqt6-qt6" and record["version"] != conditions["qt"]:
            issues.append(("BLOCKED", "Pin matching Qt module sources and notices"))
        if n in policy["sdists"] or n in policy["git"] or n == "pyqt6-qt6":
            record["requirement"] = "Source and notices"
        else:
            record["requirement"] = "Retain notices and check nested components"
        if not record["license"]:
            issues.append(("REVIEW_REQUIRED", f"Classify {name} and check source requirements"))
        for path in record["notices"]:
            if (notices / path).is_file():
                text = (notices / path).read_text(encoding="utf-8", errors="replace")
                credit = next((line.strip() for line in text.splitlines()
                               if re.search(r"copyright.*[12][0-9]{3}", line, re.I)), None)
                if credit and "Free Software Foundation" not in credit:
                    record["attribution_excerpt"] = credit[:240]
                    break
        packages[n] = record
    for path, row in info["binaries"].items():
        nested = native_component(path, policy)
        if nested:
            if row.get("product_version"):
                nested["version"] = row["product_version"]
            row["component"] = nested
        elif row["owner"] not in packages and row["owner"] not in ("ssddr", "cpython"):
            issues.append(("REVIEW_REQUIRED", f"Identify origin of {path}"))
    for n, record in packages.items():
        name = f"{info['platform']}/package/{n}/{record['version']}"
        status, token = decision(policy, name, record)
        decisions[name] = dict(status=status, fingerprint=token)
    for group, items in (("native", info["binaries"]), ("assets", info["assets"])):
        # Exclude only the versioned entry executable from reusable runtime decisions.
        values = {k: v for k, v in items.items() if group != "native" or v["owner"] != "ssddr"}
        name = f"{info['target']}/{group}"
        status, token = decision(policy, name, values)
        decisions[name] = dict(status=status, fingerprint=token)
    info["components"] = packages
    return issues, decisions


def bom(version, inventories):
    components = []
    for target, info in sorted(inventories.items()):
        for name, rec in sorted(info["components"].items()):
            item = {"type": "library", "name": name, "version": rec["version"],
                    "bom-ref": f"{target}/{name}", "properties": [
                        {"name": "ssddr:target", "value": target},
                        {"name": "ssddr:origin", "value": str(rec["origin"].get("git", "PyPI"))}]}
            if rec["license"]:
                item["licenses"] = [{"license": {"name": rec["license"]}}]
            components.append(item)
        for path, row in sorted(info["binaries"].items()):
            item = {"type": "file", "name": path, "bom-ref": f"{target}/files/{path}",
                    "hashes": [{"alg": "SHA-256", "content": row["sha256"]}],
                    "properties": [{"name": "ssddr:target", "value": target},
                                   {"name": "ssddr:container", "value": row["owner"]}]}
            if nested := row.get("component"):
                item["licenses"] = [{"license": {"name": nested["license"]}}]
                if nested.get("version"):
                    item["version"] = nested["version"]
            components.append(item)
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": {"type": "application", "name": "SSDDR", "version": version}},
            "components": components}
