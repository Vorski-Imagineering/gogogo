import copy
import io
import json
import sys
import tempfile
import tomllib
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "gogogo"
sys.path.insert(0, str(PLUGIN / "scripts"))

import profile_check as pc  # noqa: E402

COMPLETE = """+++
profile = 1
observability = "sentry"
notify = "none"
independence = "junior-dev"

[tracker]
kind = "github-project"
issues_repo = "acme/issues"
code_repo = "acme/code"
public = true
ready_marker = "dev ready"
tool = "python3 tools/board.py"
project_owner = "acme"
project_number = 2
queue = "Dev Priority"
columns = { in_progress = "In progress", needs_human = "Human!Help!" }

[hard_stops]
source = "CLAUDE.md#hard-stops"
form = "categories"
items = ["schema", "auth"]

[[hard_stops.two_licence]]
change = "migration"
apply = "migrate on the dev DB"

[design]
placement_rule = "CLAUDE.md#layers"

[technology]
register = "docs/technology-decisions.md"

[roadmap]
file = "docs/roadmap.md"

[review]
coverage = "broad"
attempts = 3

[auto_dev]
builders = 1

[publish]
private_names = ["acme-secret"]

[release]
major = 1

[[lanes]]
name = "automated"
run = "make test"
ci = true

[[lanes]]
name = "browser"
env = "https://dev.example.org"

[[environments]]
name = "dev"
roles = ["pre-merge", "pre-production"]
url = "https://dev.example.org"

[[environments]]
name = "production"
roles = ["production"]
url = "https://app.example.org"
writes = "only through the app's own UI, inside the sandbox"

[[stages]]
code_is = "merged to main"
environment = "dev"
column = "In Dev"

[[stages]]
code_is = "deployed"
environment = "production"
column = "In Production"
tag = "deploy-*"

[[related_repos]]
repo = "example-org/client-repo"
board = "example-org#7"
merged_columns = ["In Dev"]
half = "client's half"

[verify]
agent = ["dev"]
human = "production"
rungs = ["seen-failing", "full-suite", "browser"]

[state]
read = "make shell"
forbidden = ["production-db"]

[report]
staleness_source = "commit hash in the report"

[gates]
always = ["make lint"]

[integration]
strategy = "merge-script"
base = "main"
command = "make merge"
mode_check = "./require_bypass.sh"
ci_before_merge = false
workspace = "checkout"

[handback]
reporter = "trailer"

[preflight]
extra = ["check the dev db"]

[stop]
extra = ["a migrate fails"]

[auto_test]
pass_column = "Done"
fail_column = "New"
fail_label = "test fail"
human_label = "test needs human"
pass_closes = true

[sentry]
org = "my-org"
region_url = "https://sentry.io"
projects = ["my-project"]
release_format = "the full commit SHA"
report_dir = "reports"
evidence_command = "make evidence"

[docs]
dir = "docs"
index = "docs/README.md"
public = "docs/public"
nav = "docs/public/SUMMARY.md"
tags = "docs/public/tags.yml"
+++

# Process profile

## Recon traps
Dead views look live.

## Lane constraints
The test host must be dev.

## superpowers boundary
Tracker work stays in the tracker.

## Test data
### Running build
The settings page prints the deploy tag.
### Finding the change
A trailer in the squash commit.
### Sandbox and fixtures
None.
### Optional lanes
None.
### Extra step rules
None.
### Never call
None.

## Sentry
Failures are the events tagged outcome:failed.
"""


def parse(text=COMPLETE):
    return pc.split_profile(text)


def drop(settings, path):
    out = copy.deepcopy(settings)
    node = out
    parts = path.split(".")
    for part in parts[:-1]:
        node = node[part]
    del node[parts[-1]]
    return out


def run_main(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = pc.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class CompleteProfile(unittest.TestCase):
    def test_passes_for_every_skill(self):
        settings, sections = parse()
        for skill in (None, *pc.SKILLS):
            errors, warnings = pc.check(settings, sections, skill)
            self.assertEqual(errors, [], skill)
            self.assertEqual(warnings, [], skill)

    def test_fixture_sets_every_known_setting(self):
        # Otherwise "removing a field fails" below would skip fields silently.
        settings, _ = parse()
        for path in pc.FIELDS:
            _, present = pc._lookup(settings, path)
            if path == "gates.when" or path == "integration.final_target":
                continue
            self.assertTrue(present, path)


class MissingFields(unittest.TestCase):
    def test_each_required_field_is_named_when_removed(self):
        settings, sections = parse()
        for path, (_, required_by, _) in pc.FIELDS.items():
            if not required_by:
                continue
            errors, _ = pc.check(drop(settings, path), sections)
            self.assertTrue(any(e.startswith(f"{path}: missing") for e in errors),
                            f"{path} removed but not named in {errors}")

    def test_optional_field_removed_is_not_an_error(self):
        settings, sections = parse()
        errors, _ = pc.check(drop(settings, "observability"), sections)
        self.assertEqual(errors, [])

    def test_no_roadmap_file_is_not_an_error_for_any_skill(self):
        # roadmap.file is optional: a repo without a roadmap must still pass the
        # all-skills check that wrap-up and setup run.
        settings, sections = parse()
        self.assertEqual(pc.check(drop(settings, "roadmap.file"), sections)[0], [])

    def test_roadmap_needs_the_tracker_tool(self):
        settings, sections = parse()
        errors, _ = pc.check(drop(settings, "tracker.tool"), sections, pc.ROADMAP)
        self.assertTrue(any(e.startswith("tracker.tool: missing") for e in errors), errors)

    def test_for_skill_ignores_other_skills_fields(self):
        settings, sections = parse()
        trimmed = drop(settings, "integration.strategy")
        self.assertEqual(pc.check(trimmed, sections, pc.SPEC)[0], [])
        self.assertTrue(pc.check(trimmed, sections, pc.LOOP)[0])

    def test_each_required_section_is_named_when_removed(self):
        settings, sections = parse()
        for title in pc.SECTIONS:
            rest = {k: v for k, v in sections.items() if k != title}
            errors, _ = pc.check(settings, rest)
            self.assertIn(f"section '## {title}': missing", errors)

    def test_empty_section_is_an_error(self):
        settings, sections = parse()
        errors, _ = pc.check(settings, {**sections, "Recon traps": ""})
        self.assertIn("section '## Recon traps': empty", errors)


class Columns(unittest.TestCase):
    """tracker.columns: the keys dev and auto-dev move cards to (gogogo#26)."""

    def test_needs_human_missing_is_no_error_for_any_skill(self):
        # gogogo#87: it defaults to the in_progress column, with a warning.
        settings, sections = parse()
        dropped = drop(settings, "tracker.columns.needs_human")
        for skill in (None, *pc.SKILLS):
            errors, _ = pc.check(dropped, sections, skill)
            self.assertEqual(errors, [], skill)

    def test_back_to_queue_warns_but_passes(self):
        settings, sections = parse()
        settings["tracker"]["columns"]["back_to_queue"] = "Dev Ready"
        errors, warnings = pc.check(settings, sections)
        self.assertEqual(errors, [])
        self.assertTrue(any(w.startswith("tracker.columns.back_to_queue: unknown setting") for w in warnings),
                        warnings)

    def test_columns_must_be_a_table_of_names(self):
        settings, sections = parse()
        settings["tracker"]["columns"] = "In progress"
        errors, _ = pc.check(settings, sections, pc.ROADMAP)
        self.assertTrue(any(e.startswith("tracker.columns: expected a table") for e in errors), errors)
        settings, sections = parse()
        settings["tracker"]["columns"]["in_review"] = 5
        errors, _ = pc.check(settings, sections)
        self.assertTrue(any(e.startswith("tracker.columns.in_review: expected a column name") for e in errors),
                        errors)

    def test_a_bad_required_column_is_one_error(self):
        settings, sections = parse()
        settings["tracker"]["columns"]["in_progress"] = 5
        errors, _ = pc.check(settings, sections)
        self.assertEqual([e for e in errors if e.startswith("tracker.columns.in_progress")],
                         ["tracker.columns.in_progress: expected str, found int"])
        settings["tracker"]["columns"] = "In progress"
        _, warnings = pc.check(settings, sections, pc.ROADMAP)
        self.assertEqual([w for w in warnings if w.startswith("tracker.columns")], [])

    def test_a_columns_value_that_is_not_a_table_is_one_error(self):
        settings, sections = parse()
        settings["tracker"]["columns"] = "In progress"
        errors, _ = pc.check(settings, sections, pc.ONE)
        self.assertEqual([e for e in errors if e.startswith("tracker.columns")],
                         ["tracker.columns: expected a table of role = column name, found str"])

    def test_a_blank_required_column_name_is_an_error(self):
        settings, sections = parse()
        settings["tracker"]["columns"]["needs_human"] = "  "
        errors, _ = pc.check(settings, sections, pc.ONE)
        self.assertEqual([e for e in errors if e.startswith("tracker.columns")],
                         ["tracker.columns.needs_human: expected a column name, found '  '"])

    def test_an_empty_column_name_is_an_error_for_every_skill(self):
        settings, sections = parse()
        settings["tracker"]["columns"]["needs_human"] = ""
        for skill in (pc.ONE, pc.ROADMAP):
            errors, _ = pc.check(settings, sections, skill)
            self.assertEqual(len([e for e in errors if e.startswith("tracker.columns.needs_human")]), 1,
                             (skill, errors))

    def test_column_roles_come_from_fields(self):
        self.assertEqual(pc.COLUMN_ROLES, ("in_progress", "needs_human"))

    def test_another_column_role_is_allowed(self):
        settings, sections = parse()
        settings["tracker"]["columns"]["in_review"] = "In review"
        self.assertEqual(pc.check(settings, sections), ([], []))


class WrongValues(unittest.TestCase):
    def test_wrong_type_is_named(self):
        settings, sections = parse()
        settings["tracker"]["public"] = "yes"
        errors, _ = pc.check(settings, sections)
        self.assertIn("tracker.public: expected bool, found str", errors)

    def test_bool_is_not_accepted_as_int(self):
        settings, sections = parse()
        settings["profile"] = True
        errors, _ = pc.check(settings, sections)
        self.assertIn("profile: expected int, found bool", errors)

    def test_release_major_must_be_a_whole_number_of_1_or_more(self):
        settings, sections = parse()
        settings["release"] = {"major": "1"}
        self.assertIn("release.major: expected int, found str", pc.check(settings, sections)[0])
        settings["release"] = {"major": 0}
        self.assertIn("release.major: must be 1 or more", pc.check(settings, sections)[0])
        settings["release"] = {"major": 1}
        self.assertEqual(pc.check(settings, sections), ([], []))

    def test_no_release_table_is_neither_error_nor_warning(self):
        settings, sections = parse()
        settings.pop("release", None)
        self.assertEqual(pc.check(settings, sections), ([], []))

    def test_review_coverage_is_one_of_three(self):
        # gogogo#33: optional; absent means broad.
        settings, sections = parse()
        for skill in (None, *pc.SKILLS):
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)
        settings["review"]["coverage"] = "deep"
        errors, _ = pc.check(settings, sections)
        self.assertIn("review.coverage: 'deep' is not one of broad, exhaustive, precise", errors)
        settings.pop("review")
        for skill in (None, *pc.SKILLS):
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)

    def test_review_attempts_must_be_one_or_more(self):
        # gogogo#294 case 1
        for bad in (0, -2):
            settings, sections = parse()
            settings["review"]["attempts"] = bad
            errors, _ = pc.check(settings, sections)
            self.assertIn("review.attempts: must be 1 or more", errors)

    def test_review_attempts_is_a_whole_number(self):
        # gogogo#294 case 2: a repo cannot remove the stop, and a bool is not a number
        for bad in ("unlimited", True):
            settings, sections = parse()
            settings["review"]["attempts"] = bad
            errors, _ = pc.check(settings, sections)
            self.assertTrue(any(e.startswith("review.attempts: expected int") for e in errors), errors)

    def test_review_attempts_absent_is_quiet(self):
        # gogogo#294 case 3: absent means 3, with no warning
        for value in (None, 1, 5):
            settings, sections = parse()
            if value is None:
                settings["review"].pop("attempts")
            else:
                settings["review"]["attempts"] = value
            for skill in (None, *pc.SKILLS):
                errors, warnings = pc.check(settings, sections, skill)
                self.assertFalse([e for e in errors if "review.attempts" in e], skill)
                self.assertFalse([w for w in warnings if "review.attempts" in w], skill)

    def builders(self, value, skill="auto-dev", workspace="worktree", strategy="pr-squash"):
        """The errors that name auto_dev.builders, for a profile with this value."""
        settings, sections = parse()
        settings["auto_dev"] = {"builders": value}
        settings["integration"].update(workspace=workspace, strategy=strategy)
        if workspace is None:
            del settings["integration"]["workspace"]
        errors, warnings = pc.check(settings, sections, skill)
        self.assertFalse([w for w in warnings if "auto_dev" in w], warnings)
        return [e for e in errors if e.startswith("auto_dev.builders: ")]

    def test_builders_from_1_to_8(self):
        # gogogo#393 case 10
        for skill in (None, *pc.SKILLS):
            for good in (1, 2, 8):
                self.assertEqual(self.builders(good, skill), [], (good, skill))
            for bad in (0, -1, 9):
                self.assertEqual(self.builders(bad, skill), ["auto_dev.builders: must be from 1 to 8"], (bad, skill))
            for bad in (True, "4"):
                self.assertTrue(self.builders(bad, skill)[0].startswith("auto_dev.builders: expected int"), bad)
        self.assertEqual(self.builders(2, strategy="merge-script"), [])

    def test_several_builders_need_worktrees_and_a_strategy(self):
        # gogogo#393 case 10
        for skill in (None, "auto-dev"):
            for workspace in ("checkout", None):
                errors = self.builders(2, skill, workspace=workspace)
                self.assertEqual(len(errors), 1)
                self.assertIn("integration.workspace", errors[0])
            errors = self.builders(2, skill, strategy="run-branch-pr")
            self.assertEqual(len(errors), 1)
            self.assertIn("integration.strategy", errors[0])
        # One builder is today's loop, and a skill that is not the loop does not build several.
        self.assertEqual(self.builders(1, workspace="checkout", strategy="run-branch-pr"), [])
        self.assertEqual(self.builders(2, "dev", workspace="checkout"), [])

    def test_builders_absent_is_quiet(self):
        # gogogo#393 case 10: absent means 1, with no warning
        settings, sections = parse()
        settings.pop("auto_dev")
        for skill in (None, *pc.SKILLS):
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)

    def test_doc_and_checker_describe_builders_the_same(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        row = next(line for line in doc.splitlines() if line.startswith("| `auto_dev.builders` |"))
        self.assertEqual(row.split("|")[4].strip(), pc.FIELDS["auto_dev.builders"][2])

    def test_independence_is_one_of_three(self):
        # gogogo#90: optional; absent means junior-dev.
        settings, sections = parse()
        settings.pop("independence", None)
        for skill in (None, *pc.SKILLS):
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)
        settings["independence"] = "lead"
        errors, _ = pc.check(settings, sections)
        self.assertIn("independence: 'lead' is not one of junior-dev, product-owner, tech-lead", errors)
        for level in ("junior-dev", "tech-lead", "product-owner"):
            settings["independence"] = level
            for skill in (None, *pc.SKILLS):
                self.assertEqual(pc.check(settings, sections, skill), ([], []), (level, skill))

    def test_publish_private_names_is_an_optional_list(self):
        # gogogo#163: absent means []; no DEFAULTS entry, so no warning either way.
        settings, sections = parse()
        settings.pop("publish", None)
        for skill in (None, *pc.SKILLS):
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)
        settings["publish"] = {"private_names": ["Tangerine Billing"]}
        for skill in (None, *pc.SKILLS):
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)
        settings["publish"] = {"private_names": "Tangerine Billing"}
        errors, _ = pc.check(settings, sections)
        self.assertTrue(any(e.startswith("publish.private_names") for e in errors), errors)
        self.assertNotIn("publish.private_names", pc.DEFAULTS)

    def test_workspace_is_checkout_or_worktree_and_optional(self):
        # gogogo#94: optional; absent means checkout. A typo must not silently mean checkout.
        settings, sections = parse()
        for value in ("worktree", "checkout"):
            settings["integration"]["workspace"] = value
            self.assertEqual(pc.check(settings, sections, pc.LOOP), ([], []), value)
        settings["integration"].pop("workspace")
        for skill in (None, *pc.SKILLS):
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)
        settings["integration"]["workspace"] = "wt"
        errors, _ = pc.check(settings, sections, pc.LOOP)
        self.assertIn("integration.workspace: 'wt' is not one of checkout, worktree", errors)

    def test_value_outside_enum_is_named(self):
        settings, sections = parse()
        settings["integration"]["strategy"] = "yolo"
        errors, _ = pc.check(settings, sections)
        self.assertTrue(any(e.startswith("integration.strategy: 'yolo' is not one of") for e in errors))

    def test_label_tracker_is_not_a_kind(self):
        # The queue is a board column; a label-only tracker is not supported.
        settings, sections = parse()
        settings["tracker"]["kind"] = "github-label"
        errors, _ = pc.check(settings, sections)
        self.assertTrue(any(e.startswith("tracker.kind: 'github-label' is not one of") for e in errors))

    def test_unsupported_version(self):
        settings, sections = parse()
        settings["profile"] = 2
        errors, _ = pc.check(settings, sections)
        self.assertTrue(any(e.startswith("profile: version 2") for e in errors))

    def test_empty_required_value(self):
        settings, sections = parse()
        settings["hard_stops"]["items"] = []
        errors, _ = pc.check(settings, sections)
        self.assertTrue(any(e.startswith("hard_stops.items: empty") for e in errors))

    def test_lane_needs_name_and_run_or_env(self):
        settings, sections = parse()
        settings["lanes"] = [{"run": "x"}, {"name": "browser"}]
        errors, _ = pc.check(settings, sections)
        self.assertIn("lanes[0]: each lane needs a name", errors)
        self.assertTrue(any(e.startswith("lanes[1] (browser): needs run") for e in errors))

    def test_lane_mutate_must_name_base(self):
        """A lane's mutate is retired (gogogo#199): any value warns and none is an error."""
        for value in ("x <base>", "x", "", 5):
            settings, sections = parse()
            settings["lanes"][0]["mutate"] = value
            errors, warnings = pc.check(settings, sections)
            self.assertFalse([e for e in errors if "mutate" in e], value)
            mutate = [w for w in warnings if "mutate" in w]
            self.assertEqual(mutate, ["lanes[0] (automated): mutate is no longer read (mutation testing left "
                                      "the plugin); remove it"], value)

    def test_lane_tests_must_be_a_list_of_patterns(self):
        for good in (["tests/*"], None):
            settings, sections = parse()
            if good:
                settings["lanes"][0]["tests"] = good
            errors, _ = pc.check(settings, sections)
            self.assertFalse([e for e in errors if "tests must be" in e], good)
        for bad in ("tests/*", [], [""]):
            settings, sections = parse()
            settings["lanes"][0]["tests"] = bad
            errors, _ = pc.check(settings, sections)
            name = settings["lanes"][0]["name"]
            self.assertIn(f'lanes[0] ({name}): tests must be a list of file patterns, for example ["tests/*"]',
                          errors, bad)

    def test_this_repos_unit_lane_names_its_tests(self):
        settings, sections = pc.split_profile((ROOT / ".agents" / "dev-process.md").read_text(encoding="utf-8"))
        self.assertEqual(pc.check(settings, sections)[0], [])
        unit = next(lane for lane in settings["lanes"] if lane["name"] == "unit")
        self.assertTrue(unit.get("tests"))

    def test_unknown_setting_warns_but_passes(self):
        settings, sections = parse()
        settings["tracker"]["redy_marker"] = "typo"
        errors, warnings = pc.check(settings, sections)
        self.assertEqual(errors, [])
        self.assertTrue(any(w.startswith("tracker.redy_marker: unknown setting") for w in warnings))


class Retired(unittest.TestCase):
    def test_a_mutate_key_warns_and_loads(self):
        """Guards old profiles failing to load once the plugin stops reading mutate (gogogo#199)."""
        text = COMPLETE.replace('name = "automated"\nrun = "make test"\n',
                                'name = "automated"\nrun = "make test"\nmutate = "x"\n', 1)
        self.assertIn('mutate = "x"', text)
        with tempfile.TemporaryDirectory() as tmp:
            path = write_profile(text, tmp)
            code, _, err = run_main("--path", str(path), "--for", "dev", "--show")
        self.assertEqual(code, 0, err)
        self.assertIn("warning: lanes[0] (automated): mutate is no longer read", err)

    def test_a_lane_without_a_name_still_warns_about_mutate(self):
        settings, sections = parse()
        settings["lanes"][0] = {"run": "make test", "mutate": "x"}
        errors, warnings = pc.check(settings, sections)
        self.assertIn("lanes[0]: each lane needs a name", errors)
        self.assertIn("lanes[0]: mutate is no longer read (mutation testing left the plugin); remove it", warnings)


class Environments(unittest.TestCase):
    def check(self, mutate):
        settings, sections = parse()
        mutate(settings)
        return pc.check(settings, sections)[0]

    def test_unknown_role(self):
        errors = self.check(lambda s: s["environments"][0].update(roles=["staging"]))
        self.assertTrue(any("'staging' is not one of pre-merge, pre-production, production" in e for e in errors))

    def test_environment_needs_roles(self):
        errors = self.check(lambda s: s["environments"][0].pop("roles"))
        self.assertTrue(any(e.startswith("environments[0] (dev): needs roles") for e in errors))

    def test_duplicate_name(self):
        errors = self.check(lambda s: s["environments"][1].update(name="dev"))
        self.assertIn("environments[1] (dev): the name is used twice", errors)

    def test_production_and_pre_merge_are_required_roles(self):
        errors = self.check(lambda s: s["environments"].pop(1))
        self.assertIn("environments: none has the role production", errors)
        errors = self.check(lambda s: s["environments"][0].update(roles=["pre-production"]))
        self.assertIn("environments: none has the role pre-merge", errors)

    def test_no_pre_production_environment_is_valid(self):
        def mutate(s):
            s["environments"][0]["roles"] = ["pre-merge"]
        self.assertEqual(self.check(mutate), [])

    def full(self, mutate):
        settings, sections = parse()
        mutate(settings)
        return pc.check(settings, sections)

    def test_other_urls_is_accepted(self):
        # gogogo#290: a second app on the same environment.
        errors, warnings = self.full(lambda s: s["environments"][0].update(
            other_urls=["https://admin.example.org", "http://plain.example.org"]))
        self.assertEqual(errors, [])
        self.assertFalse([w for w in warnings if "other_urls" in w], warnings)

    def test_other_urls_must_be_a_list_of_addresses(self):
        for bad in ("https://admin.example.org", [], ["admin.example.org"]):
            errors, _ = self.full(lambda s, bad=bad: s["environments"][0].update(other_urls=bad))
            self.assertIn("environments[0] (dev): other_urls must be a list of http(s) addresses", errors, bad)

    def test_other_urls_repeating_url_warns(self):
        errors, warnings = self.full(lambda s: s["environments"][0].update(other_urls=["https://dev.example.org/"]))
        self.assertEqual(errors, [])
        self.assertIn("environments[0] (dev): other_urls repeats url", warnings)
        _, warnings = self.full(lambda s: s["environments"][0].update(
            url="https://dev.example.org/X", other_urls=["https://dev.example.org/X/"]))
        self.assertIn("environments[0] (dev): other_urls repeats url", warnings)

    def test_environment_urls_keeps_order_and_drops_slashes_and_repeats(self):
        env = {"url": "https://a.example/", "other_urls": ["https://b.example", "https://a.example"]}
        self.assertEqual(pc.environment_urls(env), ["https://a.example", "https://b.example"])
        self.assertEqual(pc.environment_urls({}), [])
        self.assertEqual(pc.environment_urls({"url": "https://a.example/X", "other_urls": ["https://a.example/X"]}),
                         ["https://a.example/X"])
        self.assertEqual(pc.environment_urls({"url": "https://a.example", "other_urls": "https://b.example"}),
                         ["https://a.example", "https://b.example"])
        self.assertEqual(pc.environment_urls({"url": "https://a.example", "other_urls": 5}), ["https://a.example"])
        self.assertEqual(pc.environment_urls({"url": "https://", "other_urls": ["https://[b.example", "https://c.example"]}),
                         ["https://c.example"])

    def test_stage_must_name_a_known_environment(self):
        errors = self.check(lambda s: s["stages"][0].update(environment="staging"))
        self.assertIn("stages[0] (In Dev): environment 'staging' is not in environments", errors)

    def test_stage_without_an_environment_is_valid(self):
        self.assertEqual(self.check(lambda s: s["stages"][0].pop("environment")), [])

    def test_stage_needs_code_is_and_column(self):
        errors = self.check(lambda s: s["stages"][0].pop("column"))
        self.assertIn("stages[0]: each stage needs code_is and column", errors)

    def test_verify_names_must_be_environments(self):
        errors = self.check(lambda s: s["verify"].update(human="staging", agent=["dev", "preview"]))
        self.assertIn("verify.human: 'staging' is not in environments", errors)
        self.assertIn("verify.agent: 'preview' is not in environments", errors)

    def test_each_bad_stage_tag_is_one_error(self):
        def third_stage(s):
            s["stages"].append({"code_is": "again", "environment": "production",
                                "column": "Again", "tag": "deploy-*"})
        cases = {
            "first stage": lambda s: s["stages"][0].update(tag="dev-*"),
            "empty": lambda s: s["stages"][1].update(tag=""),
            "not a string": lambda s: s["stages"][1].update(tag=3),
            "no environment": lambda s: s["stages"][1].pop("environment"),
            "a slash": lambda s: s["stages"][1].update(tag="deploy/*"),
            "on two stages": third_stage,
        }
        for name, mutate in cases.items():
            with self.subTest(name):
                errors = [e for e in self.check(mutate) if e.startswith("stages[")]
                self.assertEqual(len(errors), 1, errors)
        self.assertIn("stages[0] (In Dev): tag is not allowed on the first stage (a merge puts a card "
                      "there, not a tag)", self.check(cases["first stage"]))

    def test_unknown_stage_key_warns(self):
        settings, sections = parse()
        settings["stages"][1]["tags"] = "deploy-*"
        errors, warnings = pc.check(settings, sections)
        self.assertEqual(errors, [])
        self.assertEqual([w for w in warnings if w.startswith("stages[")],
                         ["stages[1] (In Production): unknown key 'tags' (typo, or not in this profile version)"])

    def test_trailer_reporter_without_a_tagged_stage_warns(self):
        settings, sections = parse()
        del settings["stages"][1]["tag"]
        _, warnings = pc.check(settings, sections)
        self.assertTrue(any(w.startswith("handback.reporter: 'trailer', but no stage has a tag") for w in warnings))
        settings["handback"]["reporter"] = "none"
        self.assertEqual(pc.check(settings, sections), ([], []))

    def test_this_repos_own_profile_is_clean_for_every_skill(self):
        settings, sections = pc.split_profile((ROOT / ".agents" / "dev-process.md").read_text(encoding="utf-8"))
        for skill in (None, *pc.SKILLS):
            if skill in (pc.TEST, pc.GUIDED) and "auto_test" not in settings:
                continue  # auto-test and guided-review are opt-in; this repo has not opted in (gogogo#263)
            if skill == pc.SENTRY and "sentry" not in settings:
                continue  # so is sentry-debug, by a [sentry] table (gogogo#204)
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)


AUTO_TEST_FIELDS = [p for p in pc.FIELDS if p.startswith("auto_test.")]
OTHER_SKILLS = (pc.SPEC, pc.ONE, pc.LOOP, pc.TECH)


RELATED_TABLE = """[[related_repos]]
repo = "example-org/client-repo"
board = "example-org#7"
merged_columns = ["In Dev"]
half = "client's half"

"""
NO_RELATED = COMPLETE.replace(RELATED_TABLE, "")
FULL_ENTRY = {"repo": "example-org/client-repo", "board": "example-org#7",
              "merged_columns": ["In Dev"], "half": "client's half"}
WHERE = "related_repos[0] (example-org/client-repo)"


class RelatedRepos(unittest.TestCase):
    """The optional list of other repos one product is built with (gogogo#235)."""

    def check(self, mutate, text=COMPLETE):
        settings, sections = parse(text)
        mutate(settings)
        return pc.check(settings, sections)

    def test_absent_changes_nothing(self):
        self.assertNotEqual(NO_RELATED, COMPLETE)
        settings, sections = parse(NO_RELATED)
        for skill in (None, *pc.SKILLS):
            self.assertEqual(pc.check(settings, sections, skill), ([], []), skill)

    def test_a_full_entry_passes_and_shows(self):
        errors, warnings = self.check(lambda s: None)
        self.assertEqual([e for e in errors + warnings if "related_repos" in e], [])
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.md"
            good.write_text(COMPLETE)
            code, out, _ = run_main("--path", str(good), "--show")
        self.assertEqual(code, pc.EXIT_OK)
        shown = json.loads(out[out.index("{"):])
        self.assertEqual(shown["settings"]["related_repos"], [FULL_ENTRY])

    def test_repo_alone_passes(self):
        self.assertEqual(self.check(lambda s: s.update(related_repos=[{"repo": "example-org/client-repo"}])),
                         ([], []))

    def test_each_bad_entry_is_named(self):
        def table(**kw):
            keys = dict(repo='"example-org/client-repo"', board='"example-org#7"',
                        merged_columns='["In Dev"]', half='"client\'s half"')
            keys.update(kw)
            return "[[related_repos]]\n" + "".join(f"{k} = {v}\n" for k, v in keys.items() if v is not None) + "\n"
        cases = [
            (table(repo=None), "related_repos[0]: each entry needs repo, as owner/name"),
            (table(repo='"client-repo"'), "related_repos[0]: each entry needs repo, as owner/name"),
            (table(repo='"Acme/Code"'), "related_repos[0] (Acme/Code): repo is this repo itself"),
            (table(repo='"acme/issues"'), "related_repos[0] (acme/issues): repo is this repo itself"),
            (table() + table(repo='"Example-Org/Client-Repo"'),
             "related_repos[1] (Example-Org/Client-Repo): repo is also related_repos[0]"),
            (table(board='"example-org/7"'), f'{WHERE}: board must be owner#number, such as "acme#3"'),
            (table(board='"example-org#0"'), f'{WHERE}: board must be owner#number, such as "acme#3"'),
            (table(merged_columns='"In Dev"'), f"{WHERE}: merged_columns must be a list of column names"),
            (table(merged_columns="[]"), f"{WHERE}: merged_columns must be a list of column names"),
            (table(merged_columns='["In Dev", ""]'), f"{WHERE}: merged_columns must be a list of column names"),
            (table(half='""'), f"{WHERE}: half must be a non-empty phrase"),
        ]
        self.assertEqual(table(), RELATED_TABLE)
        for related, expected in cases:
            text = COMPLETE.replace(RELATED_TABLE, related)
            settings, sections = parse(text)
            self.assertEqual(pc.check(settings, sections)[0], [expected], expected)
            with tempfile.TemporaryDirectory() as tmp:
                bad = Path(tmp) / "bad.md"
                bad.write_text(text)
                code, _, err = run_main("--path", str(bad))
            self.assertEqual(code, pc.EXIT_INVALID, expected)
            self.assertIn(f"error: {expected}", err)

    def test_a_trailing_newline_is_refused(self):
        errors, _ = self.check(lambda s: s.update(related_repos=[
            {"repo": "example-org/client-repo\n"}, dict(FULL_ENTRY, board="example-org#7\n")]))
        self.assertEqual(errors, ["related_repos[0]: each entry needs repo, as owner/name",
                                  'related_repos[1] (example-org/client-repo): board must be owner#number, such as "acme#3"'])

    def test_a_bad_entry_does_not_stop_the_rest(self):
        errors, _ = self.check(lambda s: s.update(related_repos=[
            {"repo": "client-repo"}, dict(FULL_ENTRY, board="example-org/7")]))
        self.assertEqual(errors, ["related_repos[0]: each entry needs repo, as owner/name",
                                  'related_repos[1] (example-org/client-repo): board must be owner#number, such as "acme#3"'])

    def test_the_schema_row_matches_the_checker(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        row = next(line for line in doc.splitlines() if line.startswith("| `related_repos` |"))
        self.assertEqual(row.split(" | ")[3].rstrip(" |"), pc.FIELDS["related_repos"][2])

    def test_shipped_columns_is_checked(self):
        self.assertEqual(self.check(lambda s: s["related_repos"][0].update(shipped_columns=["Released"])), ([], []))
        for bad in ("Released", [], ["Released", ""]):
            errors, _ = self.check(lambda s: s["related_repos"][0].update(shipped_columns=bad))
            self.assertEqual(errors, [f"{WHERE}: shipped_columns must be a list of column names"], bad)

    def test_an_unknown_key_warns(self):
        errors, warnings = self.check(lambda s: s["related_repos"][0].update(role="client"))
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [f"{WHERE}: unknown key 'role' (typo, or not in this profile version)"])

    def test_not_a_list_is_a_type_error(self):
        errors, _ = self.check(lambda s: s.update(related_repos="example-org/client-repo"))
        self.assertEqual(errors, ["related_repos: expected list, found str"])


class AutoTest(unittest.TestCase):
    """What /gogogo:auto-test needs, and that none of it leaks into the other skills."""

    def test_each_auto_test_setting_is_named_for_auto_test_only(self):
        settings, sections = parse()
        self.assertEqual(len(AUTO_TEST_FIELDS), 5, AUTO_TEST_FIELDS)
        for path in AUTO_TEST_FIELDS:
            trimmed = drop(settings, path)
            errors, _ = pc.check(trimmed, sections, pc.TEST)
            self.assertTrue(errors and errors[0].startswith(f"{path}: missing"), (path, errors))
            for skill in OTHER_SKILLS:
                self.assertEqual(pc.check(trimmed, sections, skill)[0], [], (path, skill))

    def test_tracker_tool_is_required_by_auto_test(self):
        settings, sections = parse()
        trimmed = drop(settings, "tracker.tool")
        for skill in (pc.TEST, pc.ONE, pc.LOOP):
            errors, _ = pc.check(trimmed, sections, skill)
            self.assertTrue(any(e.startswith("tracker.tool: missing") for e in errors), skill)
        self.assertEqual(pc.check(trimmed, sections, pc.SPEC)[0], [])

    def test_pass_closes_must_be_a_bool(self):
        settings, sections = parse()
        settings["auto_test"]["pass_closes"] = "yes"
        errors, _ = pc.check(settings, sections, pc.TEST)
        self.assertIn("auto_test.pass_closes: expected bool, found str", errors)

    def test_test_data_section_and_its_headings(self):
        settings, sections = parse()
        rest = {k: v for k, v in sections.items() if k != "Test data"}
        never = sections["Test data"].replace("### Never call\nNone.", "")
        for changed, error in (
            (rest, "section '## Test data': missing"),
            ({**sections, "Test data": ""}, "section '## Test data': empty"),
            ({**sections, "Test data": never}, "section '## Test data': no '### Never call'"),
        ):
            self.assertIn(error, pc.check(settings, changed, pc.TEST)[0])
            for skill in OTHER_SKILLS:
                self.assertEqual(pc.check(settings, changed, skill)[0], [], (error, skill))

    def test_the_human_environment_and_its_one_stage(self):
        def errors_for(mutate):
            settings, sections = parse()
            mutate(settings)
            for skill in OTHER_SKILLS:
                self.assertEqual(pc.check(settings, sections, skill)[0], [], skill)
            return pc.check(settings, sections, pc.TEST)[0]

        self.assertIn("verify.human: environment 'production' has no url",
                      errors_for(lambda s: s["environments"][1].pop("url")))
        self.assertIn("verify.human: environment 'production' has no writes",
                      errors_for(lambda s: s["environments"][1].pop("writes")))
        self.assertIn("stages: no stage has environment 'production', so there is no column to test",
                      errors_for(lambda s: s["stages"].pop(1)))
        self.assertIn("stages: 2 stages have environment 'production'; auto-test needs exactly one",
                      errors_for(lambda s: s["stages"].append(
                          {"code_is": "promoted", "environment": "production", "column": "Live"})))

    def test_no_skill_checks_auto_test_only_when_the_profile_has_auto_test(self):
        settings, sections = parse()
        bare = drop(settings, "auto_test")
        rest = {k: v for k, v in sections.items() if k != "Test data"}
        self.assertEqual(pc.check(bare, rest), ([], []))
        text = COMPLETE.split("[auto_test]")[0].rstrip() + "\n+++\n" + COMPLETE.split("+++", 2)[2]
        text = text.split("## Test data")[0]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dev-process.md"
            path.write_text(text)
            code, _, err = run_main("--path", str(path))
        self.assertEqual(code, pc.EXIT_OK, err)
        errors, _ = pc.check(drop(settings, "auto_test.pass_column"), sections)
        self.assertTrue(any(e.startswith("auto_test.pass_column: missing") for e in errors), errors)


class GuidedReview(unittest.TestCase):
    """/gogogo:guided-review is opted into by auto-test's table and section (gogogo#263)."""

    def test_both_skills_are_opted_into_by_the_auto_test_table(self):
        self.assertEqual((pc.OPT_IN[pc.TEST], pc.OPT_IN[pc.GUIDED]), ("auto_test", "auto_test"))

    def test_without_auto_test_only_its_own_check_refuses(self):
        settings, sections = parse()
        bare = drop(settings, "auto_test")
        rest = {k: v for k, v in sections.items() if k != "Test data"}
        self.assertEqual(pc.check(bare, rest), ([], []))
        errors, _ = pc.check(bare, rest, pc.GUIDED)
        self.assertTrue(any(e.startswith("auto_test.pass_column: missing") for e in errors), errors)
        self.assertIn("section '## Test data': missing", errors)

    def test_the_walk_needs_the_human_environments_url(self):
        settings, sections = parse()
        settings["environments"][1].pop("url")
        self.assertIn("verify.human: environment 'production' has no url",
                      pc.check(settings, sections, pc.GUIDED)[0])


class Docs(unittest.TestCase):
    """/gogogo:docs reads an optional [docs] table and is not an opt-in skill (gogogo#270)."""

    def test_the_table_is_optional_and_its_values_are_not_empty(self):
        self.assertIn(pc.DOCS, pc.SKILLS)
        self.assertTrue((ROOT / "plugins" / "gogogo" / "skills" / pc.DOCS / "SKILL.md").is_file())
        self.assertNotIn(pc.DOCS, pc.OPT_IN)
        settings, sections = parse()
        self.assertEqual(pc.check(drop(settings, "docs"), sections, pc.DOCS), ([], []))
        for path in ("docs.dir", "docs.index", "docs.public", "docs.nav", "docs.tags"):
            with self.subTest(path):
                settings, sections = parse()
                settings["docs"][path.split(".")[1]] = " "
                errors, _ = pc.check(settings, sections, pc.DOCS)
                self.assertTrue(any(e.startswith(f"{path}: empty") for e in errors), errors)
                self.assertFalse([e for e in pc.check(settings, sections, pc.ONE)[0] if e.startswith("docs.")])
        settings, sections = parse()
        settings["docs"]["nav"] = ""
        self.assertTrue(any(e.startswith("docs.nav: empty") for e in pc.check(settings, sections, pc.DOCS)[0]))


class Sentry(unittest.TestCase):
    """/gogogo:sentry-debug's [sentry] table is checked only where a repo has one (gogogo#204)."""

    def bare(self):
        settings, sections = parse()
        return drop(settings, "sentry"), {k: v for k, v in sections.items() if k != "Sentry"}

    def test_no_sentry_table_passes_every_check(self):
        bare, rest = self.bare()
        self.assertEqual(pc.check(bare, rest), ([], []))

    def test_for_sentry_debug_without_the_table_names_sentry_org(self):
        bare, rest = self.bare()
        errors, _ = pc.check(bare, rest, pc.SENTRY)
        self.assertTrue(errors and errors[0].startswith("sentry.org: missing"), errors)

    def test_table_without_section_is_an_error(self):
        settings, sections = parse()
        rest = {k: v for k, v in sections.items() if k != "Sentry"}
        self.assertIn("section '## Sentry': missing", pc.check(settings, rest)[0])
        self.assertIn("section '## Sentry': missing", pc.check(settings, rest, pc.SENTRY)[0])


class FrontMatter(unittest.TestCase):
    def test_no_opening_fence(self):
        with self.assertRaises(pc.ProfileError):
            pc.split_profile("# just markdown\n")

    def test_no_closing_fence(self):
        with self.assertRaises(pc.ProfileError):
            pc.split_profile("+++\nprofile = 1\n")

    def test_bad_toml(self):
        with self.assertRaises(pc.ProfileError):
            pc.split_profile("+++\nprofile = = 1\n+++\n")

    def test_sections_are_split_on_h2_only(self):
        _, sections = pc.split_profile("+++\nprofile = 1\n+++\n## A\ntext\n### sub\nmore\n## B\nb\n")
        self.assertEqual(sections, {"A": "text\n### sub\nmore", "B": "b"})


class ExitCodes(unittest.TestCase):
    def test_missing_file_is_2(self):
        code, _, err = run_main("--path", "/nonexistent/dev-process.md")
        self.assertEqual(code, pc.EXIT_MISSING)
        self.assertIn("no file at", err)

    def test_incomplete_is_3_and_complete_is_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.md"
            good.write_text(COMPLETE)
            bad = Path(tmp) / "bad.md"
            bad.write_text(COMPLETE.replace('ready_marker = "dev ready"\n', ""))
            self.assertEqual(run_main("--path", str(good))[0], pc.EXIT_OK)
            code, _, err = run_main("--path", str(bad), "--for", pc.SPEC)
            self.assertEqual(code, pc.EXIT_INVALID)
            self.assertIn("error: tracker.ready_marker: missing", err)

    def test_unreadable_is_3(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.md"
            bad.write_text("no front matter")
            self.assertEqual(run_main("--path", str(bad))[0], pc.EXIT_INVALID)

    def test_show_prints_settings_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "good.md"
            good.write_text(COMPLETE)
            code, out, _ = run_main("--path", str(good), "--show")
            self.assertEqual(code, pc.EXIT_OK)
            self.assertIn('"issues_repo": "acme/issues"', out)


class FindProfile(unittest.TestCase):
    def test_nearest_profile_above_wins_and_search_stops_at_the_repo_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "outside.agents").mkdir()
            repo = root / "repo"
            app = repo / "apps" / "web" / "src"
            app.mkdir(parents=True)
            (repo / ".git").mkdir()
            # No profile anywhere: falls back to the default relative path.
            self.assertEqual(pc.find_profile(app), Path(pc.DEFAULT_PATH))
            # A profile above the repo root is not this repo's.
            (root / ".agents").mkdir()
            (root / ".agents" / "dev-process.md").write_text(COMPLETE)
            self.assertEqual(pc.find_profile(app), Path(pc.DEFAULT_PATH))
            # The repo's own profile is found from a subfolder.
            (repo / ".agents").mkdir()
            (repo / ".agents" / "dev-process.md").write_text(COMPLETE)
            self.assertEqual(pc.find_profile(app), repo / ".agents" / "dev-process.md")
            # An app's own profile is closer, so it wins.
            (repo / "apps" / "web" / ".agents").mkdir()
            (repo / "apps" / "web" / ".agents" / "dev-process.md").write_text(COMPLETE)
            self.assertEqual(pc.find_profile(app), repo / "apps" / "web" / ".agents" / "dev-process.md")


class SchemaDoc(unittest.TestCase):
    """references/profile-schema.md documents exactly the settings the checker knows."""

    def test_doc_and_checker_list_the_same_settings(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        table = doc.split("| Setting | Type | Required by | Meaning |")[1].split("\n### ")[0]
        documented = {line.split("`")[1] for line in table.splitlines() if line.startswith("| `")}
        self.assertEqual(documented, set(pc.FIELDS))

    def test_doc_and_checker_agree_on_who_requires_each_setting(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        table = doc.split("| Setting | Type | Required by | Meaning |")[1].split("\n### ")[0]
        for line in table.splitlines():
            if not line.startswith("| `"):
                continue
            cells = [c.strip() for c in line.split("|")]
            path, required = cells[1].strip("`"), cells[3]
            documented = (set(pc.SKILLS) if required == "all" else set() if required == "optional"
                          else set(required.replace("`", "").replace(" ", "").split(",")))
            self.assertEqual(documented, set(pc.FIELDS[path][1]), path)

    def test_doc_and_checker_give_ci_before_merge_the_same_meaning(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        row = next(line for line in doc.splitlines() if line.startswith("| `integration.ci_before_merge` |"))
        self.assertEqual(row.split("|")[4].strip(), pc.FIELDS["integration.ci_before_merge"][2])

    def test_doc_and_checker_describe_review_attempts_the_same(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        row = next(line for line in doc.splitlines() if line.startswith("| `review.attempts` |"))
        self.assertEqual(row.split("|")[4].strip(), pc.FIELDS["review.attempts"][2])

    def test_doc_and_checker_describe_lanes_the_same(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        row = next(line for line in doc.splitlines() if line.startswith("| `lanes` |"))
        self.assertEqual(row.split("|")[4].strip(), pc.FIELDS["lanes"][2])

    def test_doc_and_checker_describe_notify_the_same(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        row = next(line for line in doc.splitlines() if line.startswith("| `notify` |"))
        self.assertEqual(row.split("|")[4].strip(), pc.FIELDS["notify"][2])

    def test_doc_and_checker_describe_the_sentry_settings_the_same(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        for path in (p for p in pc.FIELDS if p.startswith("sentry.")):
            row = next(line for line in doc.splitlines() if line.startswith(f"| `{path}` |"))
            self.assertEqual(row.split("|")[4].strip(), pc.FIELDS[path][2], path)

    def test_doc_and_checker_describe_independence_the_same(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        row = next(line for line in doc.splitlines() if line.startswith("| `independence` |"))
        self.assertEqual(row.split("|")[4].strip(), pc.FIELDS["independence"][2])
        self.assertIn("absent means telegram", pc.FIELDS["notify"][2])
        self.assertIn(".claude/gogogo/notify.env", pc.FIELDS["notify"][2])

    def test_workspace_meaning_is_the_one_the_spec_fixes(self):
        # gogogo#94 Design 1.
        self.assertEqual(pc.FIELDS["integration.workspace"][2],
                         "checkout | worktree. Optional; absent means checkout. Where dev and auto-dev do an "
                         "issue's work: in the checkout, or in a git worktree ../<repo>-wt-<n> beside it. "
                         "Worktree support is in development.")

    def test_doc_example_is_valid_toml(self):
        doc = (PLUGIN / "references" / "profile-schema.md").read_text()
        for block in doc.split("```toml\n")[1:]:
            tomllib.loads(block.split("```")[0])



NO_NEEDS_HUMAN = COMPLETE.replace('columns = { in_progress = "In progress", needs_human = "Human!Help!" }',
                                  'columns = { in_progress = "In progress" }')
NO_HANDBACK = COMPLETE.replace('[handback]\nreporter = "trailer"\n', "")


def write_profile(text, folder):
    """`text` as `<folder>/.agents/dev-process.md`; returns its path."""
    path = Path(folder) / ".agents" / "dev-process.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


class Defaults(unittest.TestCase):
    """A setting added to the format ships with a default and a warning (gogogo#87)."""

    def test_fixtures_differ_from_complete(self):
        self.assertNotEqual(NO_NEEDS_HUMAN, COMPLETE)
        self.assertNotEqual(NO_HANDBACK, COMPLETE)

    def test_missing_needs_human_warns_with_the_in_progress_column_and_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run_main("--for", pc.LOOP, "--path", str(write_profile(NO_NEEDS_HUMAN, tmp)))
        self.assertEqual(code, pc.EXIT_OK, err)
        line = [ln for ln in err.splitlines()
                if ln.startswith("warning: tracker.columns.needs_human: missing; using 'In progress'")]
        self.assertEqual(len(line), 1, err)
        self.assertIn("gogogo#32", line[0])

    def test_show_prints_the_default_needs_human_column(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run_main("--for", pc.LOOP, "--show", "--path",
                                      str(write_profile(NO_NEEDS_HUMAN, tmp)))
        self.assertEqual(code, pc.EXIT_OK, err)
        self.assertEqual(json.loads(out)["settings"]["tracker"]["columns"]["needs_human"], "In progress")

    def test_missing_handback_reporter_warns_none_and_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(write_profile(NO_HANDBACK, tmp))
            code, _, err = run_main("--for", pc.ONE, "--path", path)
            self.assertEqual(code, pc.EXIT_OK, err)
            line = [ln for ln in err.splitlines() if ln.startswith("warning: handback.reporter:")]
            self.assertEqual(len(line), 1, err)
            for text in ("'none'", "gogogo#9"):
                self.assertIn(text, line[0])
            code, out, _ = run_main("--for", pc.ONE, "--show", "--path", path)
        self.assertEqual(code, pc.EXIT_OK)
        self.assertEqual(json.loads(out)["settings"]["handback"]["reporter"], "none")

    def test_a_default_that_cannot_resolve_invents_no_column(self):
        text = COMPLETE.replace('columns = { in_progress = "In progress", needs_human = "Human!Help!" }\n', "")
        self.assertNotEqual(text, COMPLETE)
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run_main("--for", pc.ONE, "--path", str(write_profile(text, tmp)))
        self.assertEqual(code, pc.EXIT_INVALID)
        self.assertIn("error: tracker.columns.in_progress: missing", err)
        self.assertFalse([ln for ln in err.splitlines() if "needs_human" in ln and "using" in ln], err)

    def test_required_settings_of_this_version_are_pinned(self):
        required = frozenset((path, required_by) for path, (_, required_by, _) in pc.FIELDS.items() if required_by)
        pinned = getattr(pc, f"REQUIRED_V{pc.PROFILE_VERSION}")
        self.assertEqual(required, pinned,
                         "the settings a skill requires changed within profile version "
                         f"{pc.PROFILE_VERSION}. A new required setting needs a DEFAULTS entry (and stays "
                         "optional), or a bump of PROFILE_VERSION with the previous version kept in "
                         "ACCEPTED_VERSIONS and its own REQUIRED_V<n>; references/profile-schema.md "
                         "§ Versions and defaults")
        self.assertIn(pc.PROFILE_VERSION, pc.ACCEPTED_VERSIONS)

    def test_each_default_is_a_known_optional_setting_naming_its_issue(self):
        self.assertTrue(pc.DEFAULTS)
        for path, (_, issue) in pc.DEFAULTS.items():
            self.assertIn(path, pc.FIELDS)
            self.assertEqual(pc.FIELDS[path][1], (), path)
            self.assertRegex(issue, r"^gogogo#\d+$")

    def test_a_version_this_checker_does_not_know_is_refused(self):
        for version in (2, 0):
            with tempfile.TemporaryDirectory() as tmp:
                text = COMPLETE.replace("profile = 1\n", f"profile = {version}\n")
                code, _, err = run_main("--path", str(write_profile(text, tmp)))
            self.assertEqual(code, pc.EXIT_INVALID, version)
            self.assertIn(f"profile: version {version} is not supported", err)

    def test_a_merge_script_that_does_not_exist_is_an_error(self):
        script = COMPLETE.replace('command = "make merge"', 'command = "deploy/merge.sh <pr>"')
        self.assertNotEqual(script, COMPLETE)
        with tempfile.TemporaryDirectory() as tmp:
            path = str(write_profile(script, tmp))
            code, _, err = run_main("--for", pc.LOOP, "--path", path)
            self.assertEqual(code, pc.EXIT_INVALID)
            self.assertIn("error: integration.command: deploy/merge.sh does not exist", err)
            (Path(tmp) / "deploy").mkdir()
            (Path(tmp) / "deploy" / "merge.sh").write_text("#!/bin/sh\n")
            self.assertEqual(run_main("--for", pc.LOOP, "--path", path)[0], pc.EXIT_OK)
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run_main("--for", pc.LOOP, "--path", str(write_profile(COMPLETE, tmp)))
            self.assertEqual(code, pc.EXIT_OK, err)
            self.assertNotIn("integration.command", err)
            squash = script.replace('strategy = "merge-script"', 'strategy = "pr-squash"')
            self.assertNotEqual(squash, script)
            code, _, err = run_main("--for", pc.LOOP, "--path", str(write_profile(squash, tmp)))
            self.assertEqual(code, pc.EXIT_OK, err)
            self.assertNotIn("integration.command", err)

    def test_no_profile_names_setup(self):
        code, _, err = run_main("--for", pc.ONE, "--path", "/nonexistent/dev-process.md")
        self.assertEqual(code, pc.EXIT_MISSING)
        self.assertEqual(err, "profile: no file at /nonexistent/dev-process.md. Run /gogogo:setup to adopt "
                              "gogogo in this repo (references/profile-schema.md describes the file).\n")

    def test_the_default_warning_says_setup_adds_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, err = run_main("--for", pc.ONE, "--path", str(write_profile(NO_HANDBACK, tmp)))
        self.assertIn("warning: handback.reporter: missing; using 'none' (default since gogogo#9). "
                      "/gogogo:setup adds it to the profile.\n", err)

    def test_show_lists_the_sections(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, err = run_main("--for", pc.ONE, "--show", "--path", str(write_profile(COMPLETE, tmp)))
        self.assertEqual(code, pc.EXIT_OK, err)
        self.assertIn("Recon traps", json.loads(out)["sections"])

    def test_a_merge_script_that_does_not_exist_is_an_error_for_dev_alone(self):
        script = COMPLETE.replace('command = "make merge"', 'command = "deploy/merge.sh <pr>"')
        self.assertNotEqual(script, COMPLETE)
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = run_main("--for", pc.ONE, "--path", str(write_profile(script, tmp)))
        self.assertEqual(code, pc.EXIT_INVALID)
        self.assertIn("error: integration.command: deploy/merge.sh does not exist", err)

    def test_an_in_progress_that_is_not_a_column_name_resolves_no_needs_human(self):
        for value in (5, "  "):
            settings = {"tracker": {"columns": {"in_progress": value}}}
            self.assertNotIn("needs_human", pc.effective(settings)["tracker"]["columns"], value)

    def test_a_default_that_cannot_resolve_does_not_stop_the_next(self):
        self.assertEqual(pc.effective({})["handback"]["reporter"], "none")

    def test_a_default_under_a_value_that_is_not_a_table_is_left_out(self):
        self.assertEqual(pc.effective({"handback": "x"})["handback"], "x")


class SkillsReportWarnings(unittest.TestCase):
    """Every skill that runs the profile check passes its warnings on (gogogo#87)."""

    def test_each_skill_running_the_check_names_its_warnings(self):
        skills = [p for p in sorted((PLUGIN / "skills").glob("*/SKILL.md"))
                  if "profile_check.py" in p.read_text(encoding="utf-8")]
        self.assertGreaterEqual(len(skills), 8, skills)
        for path in skills:
            with self.subTest(skill=path.parent.name):
                self.assertIn("warning:", path.read_text(encoding="utf-8"))


class QueueMeaning(unittest.TestCase):
    """gogogo#359: the queue column is a set a run can build."""

    def test_the_queue_is_a_buildable_set(self):
        for path in (PLUGIN / "skills" / "setup" / "SKILL.md", PLUGIN / "references" / "profile-schema.md"):
            self.assertIn("a set a run can build", " ".join(path.read_text(encoding="utf-8").split()).lower(), path.name)


class SkillNames(unittest.TestCase):
    def test_every_skill_name_is_a_skill_folder(self):
        """Guards a name --for checks that is no skill's own folder (gogogo#350)."""
        for name in pc.SKILLS:
            self.assertTrue((PLUGIN / "skills" / str(name) / "SKILL.md").is_file(), name)


if __name__ == "__main__":
    unittest.main()
