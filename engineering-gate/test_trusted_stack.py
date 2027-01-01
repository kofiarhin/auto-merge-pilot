"""Synthetic fail-closed checks for the stack verifier; no network or writes."""
import copy
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

import trusted_stack
from trusted_stack import validate_stack, NAMES, REPO

BASE, LOWER, UPPER = "a" * 40, "b" * 40, "c" * 40
NOW = datetime(2026, 12, 30, 23, 0, tzinfo=timezone.utc)
RULE_UPDATED = "2026-12-10T05:48:22.711+00:00"
PREFIX = "repos/" + REPO
HEADS = [LOWER, UPPER]
BRANCHES = ["stack-pilot-run2/base", "stack-pilot-run2/followup"]
REPO_ID = 1490846727
SHIPPED = (trusted_stack.STACK, trusted_stack.PRS)
# Synthetic pins for the scenarios below; ShippedPinTests covers the shipped values.
PINS = patch.multiple(trusted_stack, STACK=11, PRS=[9, 10], create=True)


def setUpModule():
    PINS.start()


def tearDownModule():
    PINS.stop()


def fixture():
    approval = {"repository": REPO, "repository_id": REPO_ID, "stack": 11, "base": BASE,
                "layers": [{"pr": n, "head": h} for n, h in zip([9, 10], HEADS)],
                "ruleset": 29167956, "bypass_actors": [],
                "ruleset_updated_at": RULE_UPDATED,
                "observed_at": NOW.isoformat()}
    checks_rule = {"type": "required_status_checks", "parameters": {
        "strict_required_status_checks_policy": True, "required_status_checks": [
            {"context": n, "integration_id": 15368} for n in NAMES]}}
    pr_rule = {"type": "pull_request", "parameters": {
        "allowed_merge_methods": ["squash"], "required_review_thread_resolution": True}}
    rules = [{"type": "deletion"}, {"type": "non_fast_forward"}, pr_rule, checks_rule]
    data = {PREFIX: {"visibility": "public", "id": REPO_ID},
            PREFIX + "/git/ref/heads/main": {"object": {"sha": BASE}},
            PREFIX + "/rules/branches/main": rules,
            PREFIX + "/rulesets/29167956": {
                "enforcement": "active", "updated_at": RULE_UPDATED, "bypass_actors": [],
                "rules": rules},
            PREFIX + "/stacks/11": {"number": 11, "open": True, "base": {"ref": "main"},
                                   "pull_requests": []}}
    for i, (number, head) in enumerate(zip([9, 10], HEADS)):
        parent = BASE if i == 0 else LOWER
        parent_ref = "main" if i == 0 else BRANCHES[0]
        p = {"number": number, "state": "open", "draft": False, "merged": False,
             "merged_at": None, "mergeable": True, "mergeable_state": "clean",
             "changed_files": 1, "commits": 1,
             "head": {"sha": head, "ref": BRANCHES[i], "repo": {"full_name": REPO}},
             "base": {"sha": parent, "ref": parent_ref, "repo": {"full_name": REPO}}}
        data[PREFIX + "/stacks/11"]["pull_requests"].append(copy.deepcopy(p))
        key = PREFIX + "/pulls/" + str(number)
        data[key] = p
        filename = f"stack-pilot-run2-layer{i+1}.txt"
        data[key + "/files?per_page=100"] = [
            {"filename": filename, "status": "added", "additions": 1, "deletions": 0}]
        import base64
        data[PREFIX + f"/contents/{filename}?ref={head}"] = {
            "type": "file", "encoding": "base64",
            "content": base64.b64encode(f"Local synthetic stack pilot run 2, layer {i+1}\n".encode()).decode()}
        data[PREFIX + f"/compare/{parent}...{head}"] = {
            "merge_base_commit": {"sha": parent}, "ahead_by": 1, "behind_by": 0}
        rows = []
        for k, name in enumerate(sorted(NAMES)):
            run_id = 100 + i * 20 + k
            job_id = 200 + i * 20 + k
            url = f"https://github.com/{REPO}/actions/runs/{run_id}/job/{job_id}"
            rows.append({"name": name, "app": {"id": 15368}, "head_sha": head,
                         "status": "completed", "conclusion": "success", "details_url": url})
            data[PREFIX + f"/actions/runs/{run_id}"] = {
                "id": run_id, "event": "pull_request", "head_sha": head, "conclusion": "success"}
            data[PREFIX + f"/actions/jobs/{job_id}"] = {
                "run_id": run_id, "name": name, "conclusion": "success"}
        # A second successful instance of every check is valid, not an extra permission.
        if i == 1:
            rows += copy.deepcopy(rows)
        data[PREFIX + f"/commits/{head}/check-runs?per_page=100&filter=latest"] = {
            "total_count": len(rows), "check_runs": rows}
    return data, approval


class StackGateTests(unittest.TestCase):
    def validate(self, change=lambda d, a: None):
        data, approval = fixture()
        change(data, approval)
        return validate_stack(lambda p: data[p], approval, BASE, NOW)

    def test_valid_exact_stack(self):
        self.assertEqual(self.validate(), [(9, LOWER), (10, UPPER)])

    def test_reject_invalid(self):
        changes = {
            "drifted main": lambda d,a: d[PREFIX+"/git/ref/heads/main"]["object"].update(sha="d"*40),
            "wrong head": lambda d,a: d[PREFIX+"/pulls/10"]["head"].update(sha="d"*40),
            "wrong base": lambda d,a: d[PREFIX+"/pulls/10"]["base"].update(sha=BASE),
            "draft": lambda d,a: d[PREFIX+"/pulls/9"].update(draft=True),
            "not mergeable": lambda d,a: d[PREFIX+"/pulls/9"].update(mergeable=False),
            "unexpected file": lambda d,a: d[PREFIX+"/pulls/9/files?per_page=100"][0].update(filename="README.md"),
            "changed scope": lambda d,a: d[PREFIX+"/pulls/9"].update(changed_files=2),
            "wrong content": lambda d,a: d[PREFIX+f"/contents/stack-pilot-run2-layer1.txt?ref={LOWER}"].update(content="YQ=="),
            "bad membership": lambda d,a: d[PREFIX+"/stacks/11"]["pull_requests"].reverse(),
            "extra layer": lambda d,a: d[PREFIX+"/stacks/11"]["pull_requests"].append({"number":12}),
            "failed CI duplicate": lambda d,a: d[PREFIX+f"/commits/{UPPER}/check-runs?per_page=100&filter=latest"]["check_runs"][-1].update(conclusion="failure"),
            "untrusted app": lambda d,a: d[PREFIX+f"/commits/{LOWER}/check-runs?per_page=100&filter=latest"]["check_runs"][0]["app"].update(id=999),
            "missing CI": lambda d,a: d[PREFIX+f"/commits/{LOWER}/check-runs?per_page=100&filter=latest"].update(check_runs=[],total_count=0),
            "bypass": lambda d,a: d[PREFIX+"/rulesets/29167956"].update(bypass_actors=[{"actor_id":1}]),
            "stale attestation": lambda d,a: a.update(observed_at="2026-12-30T22:00:00+00:00"),
            "wrong PR identity": lambda d,a: a["layers"][0].update(pr=89),
            "fork": lambda d,a: d[PREFIX+"/pulls/10"]["head"]["repo"].update(full_name="other/fork"),
        }
        for name, change in changes.items():
            with self.subTest(name=name), self.assertRaises((ValueError, KeyError)):
                self.validate(change)


class HiddenBypassFieldTests(unittest.TestCase):
    """The workflow token is not shown bypass_actors; the dispatch attestation carries it."""
    RULESET = PREFIX + "/rulesets/29167956"
    EFFECTIVE = PREFIX + "/rules/branches/main"

    def validate(self, change=lambda d, a: None):
        data, approval = fixture()
        del data[self.RULESET]["bypass_actors"]
        change(data, approval)
        return validate_stack(lambda p: data[p], approval, BASE, NOW)

    def test_omitted_field_with_exact_attestation(self):
        self.assertEqual(self.validate(), [(9, LOWER), (10, UPPER)])

    def test_omitted_field_keeps_every_guard(self):
        scope, fresh, ruleset = "approval scope", "stale or future", "ruleset drift or bypass"
        changes = {
            "no attested bypass": (KeyError, "bypass_actors", lambda d,a: a.pop("bypass_actors")),
            "nonempty attested bypass": (ValueError, scope, lambda d,a: a.update(bypass_actors=[{"actor_id":1}])),
            "null attested bypass": (ValueError, scope, lambda d,a: a.update(bypass_actors=None)),
            "malformed attested bypass": (ValueError, scope, lambda d,a: a.update(bypass_actors="[]")),
            "other repo": (ValueError, scope, lambda d,a: a.update(repository="other/repo")),
            "other stack": (ValueError, scope, lambda d,a: a.update(stack=12)),
            "other ruleset": (ValueError, scope, lambda d,a: a.update(ruleset=1)),
            "other base": (ValueError, scope, lambda d,a: a.update(base="d"*40)),
            "other attested head": (ValueError, "native stack", lambda d,a: a["layers"][0].update(head="d"*40)),
            "no observed time": (KeyError, "observed_at", lambda d,a: a.pop("observed_at")),
            "stale": (ValueError, fresh, lambda d,a: a.update(observed_at="2026-12-30T22:49:59+00:00")),
            "future": (ValueError, fresh, lambda d,a: a.update(observed_at="2026-12-30T23:00:01+00:00")),
            "naive time": (ValueError, fresh, lambda d,a: a.update(observed_at="2026-12-30T23:00:00")),
            "malformed time": (ValueError, "isoformat", lambda d,a: a.update(observed_at="now")),
            "no revision": (KeyError, "ruleset_updated_at", lambda d,a: a.pop("ruleset_updated_at")),
            "changed revision": (ValueError, ruleset, lambda d,a: d[self.RULESET].update(updated_at="2026-12-31T00:00:00+00:00")),
            "inactive ruleset": (ValueError, ruleset, lambda d,a: d[self.RULESET].update(enforcement="disabled")),
            "effective rule missing": (ValueError, "effective rule", lambda d,a: d[self.EFFECTIVE].pop(0)),
        }
        for name, (error, message, change) in changes.items():
            with self.subTest(name=name), self.assertRaisesRegex(error, message):
                self.validate(change)

    def test_visible_field_must_be_empty_list(self):
        for value in ([{"actor_id": 1}], None, {}, "", "[]", 0, False):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "ruleset drift or bypass"):
                self.validate(lambda d,a: d[self.RULESET].update(bypass_actors=value))


M1, M2, TREE = "d"*40, "e"*40, "f"*40
CURRENT, RECEIPT = "2026-03-10", "2022-11-28"


def merged_fixture():
    """Reads after a stack merge. Current-version PRs carry no merge_commit_sha."""
    data = {}
    for i, (number, head, merge) in enumerate(zip([9, 10], HEADS, [M1, M2])):
        p = {"number": number, "state": "closed", "merged": True,
             "merged_by": {"login": "github-actions[bot]"},
             "head": {"sha": head, "ref": BRANCHES[i], "repo": {"full_name": REPO}},
             "base": {"ref": ["main", BRANCHES[0]][i], "repo": {"full_name": REPO}}}
        path = PREFIX + "/pulls/" + str(number)
        data[(path, CURRENT)] = p
        data[(path, RECEIPT)] = dict(copy.deepcopy(p), merge_commit_sha=merge)
        data[(PREFIX + "/git/commits/" + merge, CURRENT)] = {
            "sha": merge, "parents": [{"sha": [BASE, M1][i]}], "tree": {"sha": TREE}}
    data[(PREFIX + "/git/commits/" + UPPER, CURRENT)] = {"tree": {"sha": TREE}}
    data[(PREFIX + "/git/ref/heads/main", CURRENT)] = {"object": {"sha": M2}}
    return data


class PostMergeVerificationTests(unittest.TestCase):
    PR9, PR10 = PREFIX + "/pulls/9", PREFIX + "/pulls/10"

    def verify(self, change=lambda d: None):
        from trusted_stack import verify_merged
        data = merged_fixture()
        change(data)
        return verify_merged(lambda p, v=CURRENT: data[(p, v)], [(9, LOWER), (10, UPPER)], BASE)

    def test_receipt_when_current_version_omits_merge_sha(self):
        self.assertEqual(self.verify(), M2)

    def test_reject_bad_receipt(self):
        def both(path, change):
            return lambda d: [change(d[(path, v)]) for v in (CURRENT, RECEIPT)]
        def receipt(path, **values):
            return lambda d: d[(path, RECEIPT)].update(values)
        def commit(merge, **values):
            return lambda d: d[(PREFIX+"/git/commits/"+merge, CURRENT)].update(values)
        pr, sha = "merged PR mismatch", "merge commit receipt"
        changes = {
            "no fallback sha": (sha, lambda d: d[(self.PR9, RECEIPT)].pop("merge_commit_sha")),
            "null sha": (sha, receipt(self.PR9, merge_commit_sha=None)),
            "short sha": (sha, receipt(self.PR9, merge_commit_sha="d"*7)),
            "reused sha": (sha, receipt(self.PR10, merge_commit_sha=M1)),
            "sha is base": (sha, receipt(self.PR9, merge_commit_sha=BASE)),
            "versions disagree on sha": (sha, lambda d: d[(self.PR9, CURRENT)].update(merge_commit_sha=M2)),
            "versions disagree on merged": (pr, receipt(self.PR10, merged=False)),
            "not merged": (pr, both(self.PR10, lambda p: p.update(merged=False))),
            "open": (pr, both(self.PR9, lambda p: p.update(state="open"))),
            "wrong identity": (pr, both(self.PR9, lambda p: p.update(merged_by={"login":"kofiarhin"}))),
            "no identity": (pr, both(self.PR9, lambda p: p.update(merged_by=None))),
            "wrong PR": (pr, both(self.PR9, lambda p: p.update(number=89))),
            "wrong head": (pr, both(self.PR10, lambda p: p["head"].update(sha="a"*40))),
            "wrong branch": (pr, both(self.PR10, lambda p: p["head"].update(ref="other"))),
            "fork": (pr, both(self.PR10, lambda p: p["head"].update(repo={"full_name":"other/fork"}))),
            "other commit": ("squash history", commit(M1, sha="a"*40)),
            "wrong parent": ("squash history", commit(M2, parents=[{"sha":BASE}])),
            "merge commit": ("squash history", commit(M2, parents=[{"sha":M1},{"sha":UPPER}])),
            "wrong tree": ("tree or main", commit(M2, tree={"sha":"a"*40})),
            "missing trees": ("tree or main", lambda d: [d[(PREFIX+"/git/commits/"+s, CURRENT)].update(tree={"sha":None}) for s in (UPPER, M2)]),
            "main moved": ("tree or main", lambda d: d[(PREFIX+"/git/ref/heads/main", CURRENT)]["object"].update(sha="a"*40)),
        }
        for name, (message, change) in changes.items():
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, message):
                self.verify(change)

    def test_unavailable_receipt_fails(self):
        with self.assertRaises(KeyError):
            self.verify(lambda d: d.pop((self.PR9, RECEIPT)))

    def test_verification_only_reads_with_explicit_versions(self):
        from unittest.mock import patch
        from trusted_stack import api, verify_merged
        import json
        data = merged_fixture()
        calls = []
        def run(args, **kwargs):
            calls.append(args)
            self.assertEqual(args[:3], ["gh", "api", "-H"])
            self.assertEqual(len(args), 5)  # a bare GET: no method or fields
            return json.dumps(data[(args[4], args[3].split(": ")[1])])
        with patch("trusted_stack.subprocess.check_output", side_effect=run):
            verify_merged(api, [(9, LOWER), (10, UPPER)], BASE)
        self.assertEqual([c[4] for c in calls if RECEIPT in c[3]], [self.PR9, self.PR10])


class FreshFixtureScopeTests(unittest.TestCase):
    def validate(self, change=lambda d, a: None):
        data, approval = fixture()
        change(data, approval)
        return validate_stack(lambda p: data[p], approval, BASE, NOW)

    def test_unpinned_identities_refuse_every_attestation(self):
        for stack, prs in ((None, None), (None, [9, 10]), (11, None)):
            with self.subTest(stack=stack, prs=prs), patch.multiple(trusted_stack, STACK=stack, PRS=prs), \
                 self.assertRaisesRegex(ValueError, "not pinned"):
                self.validate(lambda d,a: a.update(stack=stack))

    def test_pinned_numbers_are_the_only_ones_accepted(self):
        with patch.multiple(trusted_stack, STACK=18, PRS=[16, 17]), \
             self.assertRaisesRegex(ValueError, "approval scope"):
            self.validate()
        with patch.multiple(trusted_stack, PRS=[16, 17]), \
             self.assertRaisesRegex(ValueError, "approved layers"):
            self.validate()

    def test_reject_consumed_or_foreign_scope(self):
        pr = PREFIX + "/pulls/9"
        changes = {
            "no repository id": (KeyError, "repository_id", lambda d,a: a.pop("repository_id")),
            "attested other repository id": (ValueError, "approval scope", lambda d,a: a.update(repository_id=1)),
            "live other repository id": (ValueError, "public sandbox", lambda d,a: d[PREFIX].update(id=1)),
            "consumed branch": (ValueError, "lineage", lambda d,a: d[pr]["head"].update(ref="compass-stack-pilot/base")),
            "consumed marker": (ValueError, "file change", lambda d,a: d[pr+"/files?per_page=100"][0].update(filename="compass-stack-pilot-layer1.txt")),
            "marker already on base": (ValueError, "file change", lambda d,a: d[pr+"/files?per_page=100"][0].update(status="modified")),
        }
        for name, (error, message, change) in changes.items():
            with self.subTest(name=name), self.assertRaisesRegex(error, message):
                self.validate(change)


class ShippedPinTests(unittest.TestCase):
    def published(self):
        """The synthetic fixture renumbered to the published stack 18, PRs 16 and 17."""
        data, approval = fixture()
        for old, new in ((9, 16), (10, 17)):
            for suffix in ("", "/files?per_page=100"):
                data[PREFIX + f"/pulls/{new}{suffix}"] = data.pop(PREFIX + f"/pulls/{old}{suffix}")
            data[PREFIX + f"/pulls/{new}"]["number"] = new
        stack = data[PREFIX + "/stacks/18"] = data.pop(PREFIX + "/stacks/11")
        stack["number"] = approval["stack"] = 18
        for member, layer, number in zip(stack["pull_requests"], approval["layers"], (16, 17)):
            member["number"] = layer["pr"] = number
        return data, approval

    def test_shipped_pins_accept_only_the_published_stack(self):
        self.assertEqual(SHIPPED, (18, [16, 17]))
        with patch.multiple(trusted_stack, STACK=SHIPPED[0], PRS=SHIPPED[1]):
            data, approval = self.published()
            self.assertEqual(validate_stack(lambda p: data[p], approval, BASE, NOW),
                             [(16, LOWER), (17, UPPER)])
            old_data, old_approval = fixture()
            with self.assertRaisesRegex(ValueError, "approval scope"):
                validate_stack(lambda p: old_data[p], old_approval, BASE, NOW)


class DispatchIdentityTests(unittest.TestCase):
    ENV = {"GITHUB_SHA": BASE, "GITHUB_REPOSITORY": REPO, "GITHUB_REPOSITORY_ID": str(REPO_ID),
           "GITHUB_REF": "refs/heads/main", "GITHUB_ACTOR": "kofiarhin",
           "GITHUB_TRIGGERING_ACTOR": "kofiarhin", "GITHUB_JOB": "review",
           "PILOT_STACK_ATTESTATION": "{}"}

    def test_wrong_identity_stops_before_any_read(self):
        for key in ("GITHUB_REPOSITORY_ID", "GITHUB_ACTOR", "GITHUB_TRIGGERING_ACTOR",
                    "GITHUB_REPOSITORY", "GITHUB_REF"):
            with self.subTest(key=key), patch.dict("os.environ", dict(self.ENV, **{key: "1"}), clear=True), \
                 patch("sys.argv", ["x", "review"]), patch("trusted_stack.validate_stack") as validate, \
                 self.assertRaisesRegex(ValueError, "workflow identity"):
                trusted_stack.main()
            validate.assert_not_called()


class AsyncMergeTests(unittest.TestCase):
    def test_wrong_pending_scope_never_polls(self):
        from unittest.mock import patch
        from trusted_stack import merge_stack
        import json
        bad = {"status": "pending", "details": {
            "uuid": "630b9d5e-3f2a-4f7e-8b0c-2d5f9a8c1e42",
            "expected_head_sha": "d"*40, "merge_method": "squash",
            "merge_action": "direct_merge", "bypass_rules": False}}
        with patch("trusted_stack.subprocess.check_output", return_value=json.dumps(bad)) as submit, \
             patch("trusted_stack.api", return_value={"status": "failed"}) as read, \
             patch("trusted_stack.time.sleep"):
            with self.assertRaises(ValueError):
                merge_stack([(9, LOWER), (10, UPPER)], BASE)
            submit.assert_called_once()
            read.assert_not_called()

    def test_success_is_one_native_request_and_exact_history(self):
        from unittest.mock import patch
        from trusted_stack import merge_stack
        import json
        pending = {"status":"pending", "details": {
            "uuid":"630b9d5e-3f2a-4f7e-8b0c-2d5f9a8c1e42",
            "expected_head_sha": UPPER, "merge_method":"squash",
            "merge_action":"direct_merge", "bypass_rules":False}}
        data = merged_fixture()
        def read(path, version="2026-03-10"):
            return {"status":"merged"} if "merge-async" in path else data[(path, version)]
        with patch("trusted_stack.subprocess.check_output", return_value=json.dumps(pending)) as submit, \
             patch("trusted_stack.api", side_effect=read), patch("trusted_stack.time.sleep"):
            merge_stack([(9, LOWER), (10, UPPER)], BASE)
            submit.assert_called_once()
            args = submit.call_args.args[0]
            self.assertIn("repos/"+REPO+"/pulls/10/merge-async", args)
            self.assertIn("X-GitHub-Api-Version: 2026-03-10", args)
            self.assertIn("sha="+UPPER, args)
            self.assertIn("merge_method=squash", args)

    def test_failed_request_is_not_retried(self):
        from unittest.mock import patch
        from trusted_stack import merge_stack
        import json
        with patch("trusted_stack.subprocess.check_output", return_value=json.dumps({"status":"failed"})) as submit, \
             patch("trusted_stack.api") as read:
            with self.assertRaises(ValueError):
                merge_stack([(9, LOWER), (10, UPPER)], BASE)
            submit.assert_called_once()
            read.assert_not_called()


if __name__ == "__main__":
    unittest.main()
