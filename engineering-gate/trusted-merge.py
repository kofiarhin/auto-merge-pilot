"""Read-only review and separately scoped merge; synthetic fixture only."""
import base64
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

R = "kofiarhin/auto-merge-pilot"
NAMES = {"Verify synthetic fixture", "Sandbox lint", "Sandbox coverage",
         "Sandbox Docker build and smoke", "Verify engineering rules",
         "Verify advisory review"}
PR = os.environ["PILOT_PR"]
HEAD = os.environ["PILOT_HEAD"]
BASE = os.environ["PILOT_BASE"]
assert re.fullmatch(r"[1-9][0-9]{0,8}", PR)
assert all(re.fullmatch(r"[0-9a-f]{40}", x) for x in [HEAD, BASE])
assert os.environ["GITHUB_REPOSITORY"] == R
assert os.environ["GITHUB_REF"] == "refs/heads/main"
assert os.environ["GITHUB_SHA"] == BASE
assert os.environ["GITHUB_ACTOR"] == "kofiarhin"
assert os.environ["GITHUB_TRIGGERING_ACTOR"] == "kofiarhin"
attestation = json.loads(os.environ["PILOT_ATTESTATION"])
assert attestation["repository"] == R and attestation["pr"] == PR
assert attestation["head"] == HEAD and attestation["base"] == BASE
assert attestation["ruleset"] == 29167956 and attestation["bypass_actors"] == []
observed = datetime.fromisoformat(attestation["observed_at"].replace("Z", "+00:00"))
assert 0 <= (datetime.now(timezone.utc) - observed).total_seconds() <= 600

def api(path):
    return json.loads(subprocess.check_output(["gh", "api", path], text=True))

def review():
    prefix = "repos/" + R
    assert api(prefix)["visibility"] == "public"
    assert api(prefix + "/git/ref/heads/main")["object"]["sha"] == BASE
    p = api(prefix + "/pulls/" + PR)
    assert p["state"] == "open" and not p["draft"] and not p["merged"]
    assert p["head"]["sha"] == HEAD and p["base"]["sha"] == BASE
    assert p["head"]["repo"]["full_name"] == R and p["base"]["repo"]["full_name"] == R
    assert p["base"]["ref"] == "main" and p["mergeable"] is True
    assert p["mergeable_state"] == "clean"
    assert p["changed_files"] == 1 and p["commits"] == 1
    files = api(prefix + "/pulls/" + PR + "/files?per_page=100")
    assert len(files) == 1 and files[0]["filename"] == "fixture.txt" and files[0]["status"] == "modified"
    blob = api(prefix + "/contents/fixture.txt?ref=" + HEAD)
    assert blob["type"] == "file"
    assert base64.b64decode(blob["content"]) in [b"one\n", b"two\n"]
    compare = api(prefix + "/compare/" + BASE + "..." + HEAD)
    assert compare["merge_base_commit"]["sha"] == BASE
    rules = api(prefix + "/rules/branches/main")
    assert {"deletion", "non_fast_forward", "pull_request", "required_status_checks"} <= {r["type"] for r in rules}
    checks = [r["parameters"] for r in rules if r["type"] == "required_status_checks"]
    assert len(checks) == 1 and checks[0]["strict_required_status_checks_policy"]
    assert {(x["context"], x["integration_id"]) for x in checks[0]["required_status_checks"]} == {(n, 15368) for n in NAMES}
    # Repository ruleset must match the effective rule; read endpoint is available publicly.
    rule = api(prefix + "/rulesets/29167956")
    assert rule["enforcement"] == "active"
    assert rule["updated_at"] == attestation["ruleset_updated_at"]
    if "bypass_actors" in rule:
        assert rule["bypass_actors"] == []
    rows = api(prefix + "/commits/" + HEAD + "/check-runs?per_page=100&filter=latest")
    assert rows["total_count"] == len(rows["check_runs"]) == len(NAMES)
    assert {c["name"] for c in rows["check_runs"]} == NAMES
    for c in rows["check_runs"]:
        assert c["app"]["id"] == 15368 and c["head_sha"] == HEAD
        assert c["status"] == "completed" and c["conclusion"] == "success"
        m = re.fullmatch("https://github.com/" + R + r"/actions/runs/([0-9]+)/job/([0-9]+)", c["details_url"])
        assert m
        run = api(prefix + "/actions/runs/" + m.group(1))
        assert run["event"] == "pull_request" and run["head_sha"] == HEAD and run["conclusion"] == "success"
        job = api(prefix + "/actions/jobs/" + m.group(2))
        assert job["run_id"] == run["id"] and job["name"] == c["name"] and job["conclusion"] == "success"
    print("Trusted synthetic scope, exact revisions, six CI checks, protection and risk 1 verified")

review()
if sys.argv[1:] == ["merge"]:
    # Runs only in the separately permissioned merge job after read-only review.
    assert os.environ["GITHUB_JOB"] == "merge"
    result = subprocess.check_output(["gh", "api", "--method", "PUT",
        "repos/" + R + "/pulls/" + PR + "/merge", "-f", "sha=" + HEAD,
        "-f", "merge_method=squash"], text=True)
    merged = json.loads(result)
    assert merged["merged"] is True
    p = api("repos/" + R + "/pulls/" + PR)
    assert p["merged"] and p["merge_commit_sha"] == merged["sha"]
    assert p["merged_by"]["login"] == "github-actions[bot]"
    print("Verified bot merge:", merged["sha"])
else:
    assert sys.argv[1:] == ["review"] and os.environ["GITHUB_JOB"] == "review"
