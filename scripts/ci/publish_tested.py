"""Validate the first LandPPT device-tested artifact and its official store receipt."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

PACKAGE = "cloud.lazycat.app.landppt"
STATE = Path(".lazycat-action.lock.yml")
MANAGED = ("package.yml", "lzc-manifest.yml")
STATUS = {-4: "deleted", -3: "draft", -2: "canceled", -1: "rejected", 0: "waiting", 1: "approved"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return yaml.safe_load(Path(path).read_bytes())


def verify(directory, sha, head):
    require(re.fullmatch(r"[0-9a-f]{64}", sha), "Enter the SHA-256 of the LPK installed on peterlc.")
    require(re.fullmatch(r"[0-9a-f]{40}", head), "Missing candidate commit.")
    lock = read(directory / "packaged.lock.yml")
    source, app = lock["source"], lock["application"]
    version = app["version"]
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version), "Invalid application version.")
    require(app["package"] == PACKAGE and app["lpk_sha256"] == sha, "Device SHA or package mismatch.")
    require(lock["status"] == "packaged" and not lock.get("reviews"), "Expected unsubmitted first package.")
    current = read(STATE)
    require(current["source"] == source and source["tag"] == "v" + source["version"], "Wrong first upstream release.")
    require(source["ref"] == "refs/tags/" + source["tag"], "Unexpected source reference.")
    subprocess.run(["git", "merge-base", "--is-ancestor", head, "HEAD"], check=True)

    # A failed job can be resumed after it has committed the packaged or submitted
    # state. Only immutable inputs from this same candidate may be reused.
    skip = ["README.md", ".github/**", "tests/**", "scripts/ci/**"]
    if current.get("status"):
        require(current["status"] in ("packaged", "submitted") and
                current["application"]["lpk_sha256"] == sha and current["images"] == lock["images"] and
                current["fingerprint"] == lock["fingerprint"] and
                all(r["lpk_sha256"] == sha for r in current.get("reviews", [])), "Another release already owns this state.")
        require(all(Path(p).read_bytes() == (directory / p).read_bytes() for p in MANAGED),
                "Committed package or manifest differs from the accepted candidate.")
        skip += [*MANAGED, str(STATE)]
    else:
        require(not current.get("reviews") and not current.get("application"), "Unexpected existing publication state.")
    subprocess.run(["git", "diff", "--exit-code", "--quiet", head, "HEAD", "--", ".",
                    *[f":(exclude){p}" for p in skip]], check=True)

    artifact = directory / f"{PACKAGE}-v{version}.lpk"
    with artifact.open("rb") as f:
        require(hashlib.file_digest(f, "sha256").hexdigest() == sha, "Downloaded and device SHA-256 differ.")
    with tarfile.open(artifact) as lpk:
        manifest = yaml.safe_load(lpk.extractfile("manifest.yml"))
        metadata = yaml.safe_load(lpk.extractfile("package.yml"))
    require(metadata == read(directory / "package.yml") and metadata["package"] == PACKAGE and
            metadata["version"] == version and manifest == read(directory / "lzc-manifest.yml"),
            "Artifact metadata does not match its packaged files.")
    images = {i["id"]: i for i in lock["images"]}
    ref_by_service = {n: s["image"] for n, s in manifest["services"].items()}
    expected = read("lazycat-action.yml")["images"]
    require({i["id"] for i in expected} == set(images) and len(images) == len(lock["images"]) and
            {i["service"] for i in expected} == set(ref_by_service), "Unexpected image bindings.")
    for binding in expected:
        image = images[binding["id"]]
        ref = image["runtime_ref"]
        upstream = binding["source"].replace("{source_version}", source["version"])
        require(ref.startswith("registry.lazycat.cloud/") and ref_by_service[binding["service"]] == ref and
                re.fullmatch(r"sha256:[0-9a-f]{64}", image["source_digest"]) and
                image["source_ref"] == (upstream if "@" in upstream else upstream + "@" + image["source_digest"]),
                f"Wrong delivered image for {binding['service']}.")
    if not current.get("status"):
        for p in MANAGED:
            shutil.copyfile(directory / p, p)
        shutil.copyfile(directory / "packaged.lock.yml", STATE)
    return version, artifact


def record_review(response, sha):
    require(response.get("errorCode") == 0, "Developer SDK review lookup failed.")
    lock = read(STATE)
    require(lock["status"] == "submitted" and lock["application"]["lpk_sha256"] == sha,
            "SDK did not record a successful submission for this package.")
    record, = [r for r in lock["reviews"] if r["lpk_sha256"] == sha]
    matches = [r for r in response["data"]["items"]
               if isinstance(r.get("version"), dict) and r["version"].get("name") == record["application_version"] and
               r["version"].get("package") in ("", None, PACKAGE) and
               r["version"].get("pkg_hash", "").lower() == sha and r["id"] > 0 and
               (not record.get("id") or r["id"] == record["id"])]
    require(len(matches) == 1, "Expected one official review for the device-tested LPK SHA-256.")
    review, = matches
    status = STATUS[review["status"]]
    if record.get("id") != review["id"] or record.get("status") != status:
        record.update(id=review["id"], status=status, created_at=review["created_at"],
                      checked_at=datetime.now(timezone.utc))
        if review.get("reason"):
            record["reason"] = review["reason"]
        STATE.write_text(yaml.safe_dump(lock, sort_keys=False, allow_unicode=True))
    return f"Official review #{review['id']} · {status} · SHA-256 `{sha}`"


if __name__ == "__main__":
    if sys.argv[1] == "prepare":
        version, artifact = verify(Path("candidate"), os.environ["DEVICE_SHA"], os.environ["CANDIDATE_HEAD"])
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("version=" + version, "lpk=" + str(artifact), sep="\n", file=out)
            print("already-submitted=" + str(read(STATE)["status"] == "submitted").lower(), file=out)
    elif sys.argv[1] == "review":
        print(record_review(json.load(sys.stdin), os.environ["DEVICE_SHA"]))
    else:
        raise SystemExit("Expected prepare or review.")
