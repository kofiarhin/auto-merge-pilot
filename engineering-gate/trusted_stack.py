"""Trusted two-layer sandbox stack pilot; never authorizes production or arbitrary changes."""
import base64
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from uuid import UUID

REPO = "kofiarhin/auto-merge-pilot"
PREFIX = "repos/" + REPO
NAMES = {"Verify synthetic fixture", "Sandbox lint", "Sandbox coverage",
         "Sandbox Docker build and smoke", "Verify engineering rules",
         "Verify advisory review"}
REPO_ID = 1490846727
# One-shot fixture for the second pilot run. GitHub assigns the numbers at publication;
# they are pinned here by a reviewed change, and while unset every dispatch is refused.
STACK = None
PRS = None
BRANCHES = ["stack-pilot-run2/base", "stack-pilot-run2/followup"]
MARKER_FILE = "stack-pilot-run2-layer{}.txt"
MARKER_TEXT = "Local synthetic stack pilot run 2, layer {}\n"
SHA = re.compile(r"[0-9a-f]{40}")
API_VERSION = "2026-03-10"
# 2026-03-10 omits merge_commit_sha from pull requests; used only to read merge results.
RECEIPT_VERSION = "2022-11-28"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def valid_sha(value):
    return isinstance(value, str) and SHA.fullmatch(value) is not None


def verify_rules(api, approval):
    r = api(PREFIX + "/rulesets/29167956")
    require(r["enforcement"] == "active" and r["updated_at"] == approval["ruleset_updated_at"]
            # GitHub hides this field from the workflow token. When hidden, the fresh
            # dispatch attestation and unchanged ruleset revision are the only evidence.
            and ("bypass_actors" not in r or r["bypass_actors"] == []), "ruleset drift or bypass")
    rules = {x["type"]: x for x in api(PREFIX + "/rules/branches/main")}
    require({"deletion", "non_fast_forward", "pull_request", "required_status_checks"}
            <= rules.keys(), "effective rule missing")
    pull = rules["pull_request"]["parameters"]
    require(pull["allowed_merge_methods"] == ["squash"]
            and pull["required_review_thread_resolution"], "merge/review protection drift")
    checks = rules["required_status_checks"]["parameters"]
    require(checks["strict_required_status_checks_policy"]
            and {(x["context"], x["integration_id"]) for x in checks["required_status_checks"]}
            == {(n, 15368) for n in NAMES}, "required checks drift")


def verify_checks(api, head):
    rows = api(PREFIX + f"/commits/{head}/check-runs?per_page=100&filter=latest")
    checks = rows["check_runs"]
    require(rows["total_count"] == len(checks) and {c["name"] for c in checks} == NAMES,
            "incomplete or unexpected CI")
    for c in checks:
        require(c["app"]["id"] == 15368 and c["head_sha"] == head
                and c["status"] == "completed" and c["conclusion"] == "success",
                "untrusted, pending or failed CI")
        m = re.fullmatch("https://github.com/" + REPO + r"/actions/runs/([0-9]+)/job/([0-9]+)",
                         c["details_url"])
        require(m is not None, "invalid CI evidence URL")
        run = api(PREFIX + "/actions/runs/" + m.group(1))
        job = api(PREFIX + "/actions/jobs/" + m.group(2))
        require(run["event"] == "pull_request" and run["head_sha"] == head
                and run["conclusion"] == "success" and job["run_id"] == run["id"]
                and job["name"] == c["name"] and job["conclusion"] == "success",
                "workflow or job mismatch")


def verify_layer(api, number, head, parent, index):
    ref = "main" if index == 0 else BRANCHES[index - 1]
    path = PREFIX + f"/pulls/{number}"
    p = api(path)
    require(p["number"] == number and p["state"] == "open" and not p["draft"]
            and not p["merged"] and p["mergeable"] is True and p["mergeable_state"] == "clean",
            "PR not merge ready")
    require(p["head"]["sha"] == head and p["head"]["ref"] == BRANCHES[index]
            and p["base"]["sha"] == parent and p["base"]["ref"] == ref
            and p["head"]["repo"]["full_name"] == p["base"]["repo"]["full_name"] == REPO,
            "PR lineage drift or foreign repo")
    require(p["changed_files"] == p["commits"] == 1, "unexpected layer scope")
    name = MARKER_FILE.format(index + 1)
    files = api(path + "/files?per_page=100")
    require(len(files) == 1 and files[0]["filename"] == name and files[0]["status"] == "added"
            and files[0]["additions"] == 1 and files[0]["deletions"] == 0, "unexpected file change")
    blob = api(PREFIX + f"/contents/{name}?ref={head}")
    require(blob["type"] == "file" and blob["encoding"] == "base64"
            and base64.b64decode(blob["content"]) == MARKER_TEXT.format(index + 1).encode(),
            "unexpected marker contents")
    cmp = api(PREFIX + f"/compare/{parent}...{head}")
    require(cmp["merge_base_commit"]["sha"] == parent and cmp["ahead_by"] == 1
            and cmp["behind_by"] == 0, "nonlinear stack")
    verify_checks(api, head)


def validate_stack(api, approval, base, now):
    require(type(STACK) is int and type(PRS) is list and len(PRS) == 2, "fixture identities not pinned")
    require(valid_sha(base) and approval["repository"] == REPO
            and approval["repository_id"] == REPO_ID and approval["stack"] == STACK
            and approval["base"] == base and approval["ruleset"] == 29167956
            and approval["bypass_actors"] == [], "approval scope mismatch")
    observed = datetime.fromisoformat(approval["observed_at"].replace("Z", "+00:00"))
    require(observed.tzinfo is not None and 0 <= (now - observed).total_seconds() <= 600,
            "stale or future attestation")
    layers = [(x["pr"], x["head"]) for x in approval["layers"]]
    require([n for n, _ in layers] == PRS and all(valid_sha(h) for _, h in layers)
            and len({base, *(h for _,h in layers)}) == 3, "unexpected approved layers")
    repo = api(PREFIX)
    require(repo["visibility"] == "public" and repo["id"] == REPO_ID, "not the public sandbox")
    require(api(PREFIX + "/git/ref/heads/main")["object"]["sha"] == base, "trunk drift")
    verify_rules(api, approval)
    stack = api(PREFIX + f"/stacks/{STACK}")
    members = stack["pull_requests"]
    require(stack["number"] == STACK and stack["open"] and stack["base"]["ref"] == "main"
            and [(p["number"], p["head"]["sha"]) for p in members] == layers
            and all(p["state"] == "open" and not p["draft"] and not p["merged_at"] for p in members),
            "native stack membership or readiness drift")
    parent = base
    for index, (number, head) in enumerate(layers):
        verify_layer(api, number, head, parent, index)
        parent = head
    return layers



def api(path, version=API_VERSION):
    return json.loads(subprocess.check_output(
        ["gh", "api", "-H", "X-GitHub-Api-Version: " + version, path], text=True, timeout=30))


def verify_merged(api, layers, base):
    """Read-only proof of the merged history. Never merges; returns the verified main SHA."""
    parent = base
    seen = {base}
    for index, (number, head) in enumerate(layers):
        path = PREFIX + f"/pulls/{number}"
        current, receipt = api(path), api(path, RECEIPT_VERSION)
        for p in (current, receipt):
            require(p["number"] == number and p["state"] == "closed" and p["merged"] is True
                    and (p["merged_by"] or {}).get("login") == "github-actions[bot]"
                    and p["head"]["sha"] == head and p["head"]["ref"] == BRANCHES[index]
                    and p["head"]["repo"]["full_name"] == p["base"]["repo"]["full_name"] == REPO,
                    "merged PR mismatch")
        sha = receipt.get("merge_commit_sha")
        require(valid_sha(sha) and sha not in seen
                and current.get("merge_commit_sha", sha) == sha,
                "missing, invalid or conflicting merge commit receipt")
        commit = api(PREFIX + "/git/commits/" + sha)
        require(commit["sha"] == sha and [x["sha"] for x in commit["parents"]] == [parent],
                "unexpected squash history")
        seen.add(sha)
        parent = sha
    expected_tree = api(PREFIX + "/git/commits/" + layers[-1][1])["tree"]["sha"]
    require(valid_sha(expected_tree)
            and api(PREFIX + "/git/commits/" + parent)["tree"]["sha"] == expected_tree
            and api(PREFIX + "/git/ref/heads/main")["object"]["sha"] == parent,
            "combined tree or main drift")
    return parent


def merge_stack(layers, base):
    number, head = layers[-1]
    endpoint = PREFIX + f"/pulls/{number}/merge-async"
    result = json.loads(subprocess.check_output(
        ["gh", "api", "-H", "X-GitHub-Api-Version: 2026-03-10", "--method", "PUT",
         endpoint, "-f", "sha=" + head, "-f", "merge_method=squash",
         "-f", "merge_action=direct_merge"], text=True, timeout=30))
    def pending_token():
        details = result["details"]
        require(details["expected_head_sha"] == head and details["merge_method"] == "squash"
                and details["merge_action"] == "direct_merge" and details["bypass_rules"] is False,
                "unexpected async request; reconcile before retry")
        return str(UUID(details["uuid"]))

    if result["status"] == "pending":
        token = pending_token()
        for _ in range(60):
            time.sleep(2)
            result = api(endpoint + "/" + token)
            if result["status"] != "pending":
                break
            require(pending_token() == token, "async request identity drift")
    require(result["status"] == "merged", "merge not verified; reconcile before retry")
    print("Verified atomic sandbox stack merge:", verify_merged(api, layers, base))


def main():
    base = os.environ["GITHUB_SHA"]
    require(os.environ["GITHUB_REPOSITORY"] == REPO and os.environ["GITHUB_REF"] == "refs/heads/main"
            and os.environ["GITHUB_REPOSITORY_ID"] == str(REPO_ID)
            and os.environ["GITHUB_ACTOR"] == os.environ["GITHUB_TRIGGERING_ACTOR"] == "kofiarhin",
            "untrusted workflow identity")
    mode = sys.argv[1:]
    require(mode in (["review"], ["merge"]) and os.environ["GITHUB_JOB"] == mode[0],
            "untrusted job")
    approval = json.loads(os.environ["PILOT_STACK_ATTESTATION"])
    layers = validate_stack(api, approval, base, datetime.now(timezone.utc))
    print("Verified exact sandbox stack, scope, six trusted CI checks per layer and ruleset")
    if mode == ["merge"]:
        merge_stack(layers, base)


if __name__ == "__main__":
    main()
