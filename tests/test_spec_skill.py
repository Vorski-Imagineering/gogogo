#!/usr/bin/env python3
"""Tests for the shared /gogogo:spec skill's structure.

The skill is prose, so these pin what a reader of it depends on: the
declined-question subsection and its four choices, the Posting step that
moves the card, that every setting it names is one the checker
knows, that the move adds no profile requirement, and that no project's
facts leak into it. Whether it behaves is a trigger run, not a phrase match.

    python3 -m unittest tests.test_spec_skill
"""

import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "gogogo"
SKILL = PLUGIN / "skills" / "spec" / "SKILL.md"
SETUP = PLUGIN / "skills" / "setup" / "SKILL.md"
SEVERAL = SKILL.parent / "references" / "several-issues.md"
VERIFY_BY_HAND = SKILL.parent / "references" / "verify-by-hand.md"
POSTING = SKILL.parent / "references" / "posting.md"
sys.path.insert(0, str(PLUGIN / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import profile_check as pc  # noqa: E402
from test_dev_skill import moved  # noqa: E402
from test_profile_check import COMPLETE  # noqa: E402

# The project-name grep in CLAUDE.md, as a regex.
PROJECT_NAMES = r"manage\.py|npm |firebase|django|htmx|sentry"
DECLINED = "### When the user declines a question"


def skill_text():
    return SKILL.read_text(encoding="utf-8")


def with_moved():
    """SKILL.md, then the three sections it moved to references (gogogo#130)."""
    return "\n".join([skill_text()] + [moved(p) for p in (SEVERAL, VERIFY_BY_HAND, POSTING)])


def several_lines():
    return moved(SEVERAL).splitlines()


def posting_lines():
    return moved(POSTING).splitlines()


def section(text, prefix, level="## "):
    """The lines from the heading starting `prefix` to the next heading of the same level."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(prefix))
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].startswith(level) and not lines[i].startswith(level + "#")), len(lines))
    return lines[start:end]


class RelatedRepoHalf(unittest.TestCase):
    """gogogo#234: the spec files the part of the work in a related repo, and cites it."""

    def test_related_repos_reference_is_named_and_shaped(self):
        self.assertEqual(skill_text().count("references/related-repos.md"), 1)
        ref = (SKILL.parent / "references" / "related-repos.md").read_text(encoding="utf-8")
        for name in ("related_repos", "half", "gh issue create", "**Blocked by:**", "isPrivate"):
            self.assertIn(name, ref)
        self.assertNotIn("related-repos.md", POSTING.read_text(encoding="utf-8"))


class DeclinedQuestion(unittest.TestCase):
    def test_declined_question_subsection(self):
        lines = skill_text().splitlines()
        heads = [i for i, line in enumerate(lines) if line.startswith(DECLINED)]
        self.assertEqual(len(heads), 1)
        ask = next(i for i, line in enumerate(lines) if line.startswith("## Ask in rounds"))
        verdict = next(i for i, line in enumerate(lines) if line.startswith("## Hard-stop verdict"))
        self.assertLess(ask, heads[0])
        self.assertLess(heads[0], verdict)

    def test_four_choices_listed(self):
        sub = section(skill_text(), DECLINED, "### ")
        self.assertEqual(len([line for line in sub if re.match(r"\d+\. ", line)]), 4)

    def test_delegation_names_the_record(self):
        self.assertIn("Chosen: delegated", "\n".join(section(skill_text(), DECLINED, "### ")))

    def test_setup_untouched(self):
        self.assertFalse(any(line.startswith("### When the user declines")
                             for line in SETUP.read_text(encoding="utf-8").splitlines()))


class Skill(unittest.TestCase):
    def test_no_project_names(self):
        self.assertIsNone(re.search(PROJECT_NAMES, skill_text(), re.I))

    def test_name_and_profile_command(self):
        text = skill_text()
        self.assertRegex(text.split("---")[1], r"(?m)^name: spec$")
        self.assertIn('profile_check.py" --for spec --show', text)

    def test_move_step_in_posting(self):
        posting = posting_lines()
        steps = {int(m.group(1)): i for i, line in enumerate(posting) if (m := re.match(r"(\d+)\. ", line))}
        self.assertIn(8, steps)
        self.assertIn(9, steps)
        seven = "\n".join(posting[steps[8]:steps[9]])
        eight = "\n".join(posting[steps[9]:])
        self.assertIn("ready_marker", seven)
        self.assertIn("move", eight)
        self.assertIn("`tracker.queue`", eight)
        for name in ("`tracker.columns.in_progress`", "`tracker.columns.needs_human`", "`stages`", "--add-missing"):
            self.assertIn(name, eight)
        for setting in ("tracker.tool", "tracker.queue", "tracker.ready_marker"):
            self.assertIn(setting, pc.FIELDS, setting)
        queue_moves = [ln for ln in eight.splitlines()
                       if re.search(r"move <N> .*--to \"<tracker\.queue>\"", ln) and "--add-missing" not in ln]
        self.assertTrue(queue_moves, eight)
        for line in queue_moves:
            self.assertIn("--from", line)
        named = set(re.findall(r"`(tracker\.[a-z_]+(?:\.[a-z_]+)*)`", with_moved()))
        for setting in named:
            self.assertIn(setting, pc.FIELDS, setting)

    def several_rules(self):
        several = "\n".join(several_lines())
        return re.findall(r"^(\d+)\. (.*?)(?=^\d+\. |\Z)", several, re.M | re.S)

    def test_no_end_of_run_move_rule(self):
        rules = self.several_rules()
        self.assertEqual([int(n) for n, _ in rules], list(range(1, 8)))
        self.assertFalse([n for n, text in rules if "tracker.queue" in text])

    def test_rule_references_resolve(self):
        count = len(self.several_rules())
        refs = [int(n) for n in re.findall(r"\brule (\d+)\b", with_moved())]
        self.assertTrue(refs)
        self.assertFalse([n for n in refs if not 1 <= n <= count], refs)

    def test_profile_still_does_not_require_queue(self):
        settings, sections = pc.split_profile(COMPLETE)
        del settings["tracker"]["tool"]
        del settings["tracker"]["queue"]
        errors, _ = pc.check(settings, sections, pc.SPEC)
        self.assertFalse([e for e in errors if e.startswith(("tracker.tool", "tracker.queue"))], errors)


RUN = "## Several issues in one run"


class ChangedMeanwhile(unittest.TestCase):
    """Posting compares the issue with a snapshot taken when it started (gogogo#91)."""

    def test_before_you_write_takes_the_start_snapshot(self):
        before = "\n".join(section(skill_text(), "## Before you write"))
        self.assertIn("issue-<N>-start.json", before)
        self.assertIn("--json body,labels", before)

    def test_posting_step_one_compares_and_asks(self):
        posting = posting_lines()
        steps = {int(m.group(1)): i for i, line in enumerate(posting) if (m := re.match(r"(\d+)\. ", line))}
        one = "\n".join(posting[steps[1]:steps[2]])
        for text in ("issue-<N>-start.json", "issue-<N>-now.json", "keep", "replace"):
            self.assertIn(text, one)

    def test_new_comments_stop_posting(self):
        before = "\n".join(section(skill_text(), "## Before you write"))
        self.assertIn("body,labels,comments", before)
        posting = posting_lines()
        steps = {int(m.group(1)): i for i, line in enumerate(posting) if (m := re.match(r"(\d+)\. ", line))}
        one = " ".join(" ".join(posting[steps[1]:steps[2]]).split())
        for text in ("post anyway", "comments added since"):
            self.assertIn(text, one)
        self.assertIn("commented on meanwhile", " ".join(several_lines()))

    def test_the_final_report_names_a_changed_issue(self):
        rules = "\n".join(several_lines())
        self.assertIn("changed by someone else meanwhile", rules)

    def test_red_flags_name_the_start_snapshot(self):
        flags = [l for l in section(skill_text(), "## Red flags") if l.startswith("|")]
        self.assertTrue(any("start snapshot" in l for l in flags))


class Dependents(unittest.TestCase):
    """Posting step 4 checks the open specs that read this issue's body (gogogo#93)."""

    def posting(self):
        return posting_lines()

    def step(self, number):
        posting = self.posting()
        steps = {int(m.group(1)): i for i, line in enumerate(posting) if (m := re.match(r"(\d+)\. ", line))}
        return "\n".join(posting[steps[number]:steps[number + 1]])

    def test_step_four_lists_the_open_specs(self):
        four = self.step(4)
        for text in ("gh issue list", "--state open", "tracker.issues_repo"):
            self.assertIn(text, four)

    def test_the_check_comes_before_the_post(self):
        posting = self.posting()
        listing = next(i for i, line in enumerate(posting) if "gh issue list" in line)
        post = next(i for i, line in enumerate(posting) if "gh issue edit <N> --body-file" in line)
        self.assertLess(listing, post)

    def test_test_rules_has_five_rules(self):
        rules = (SKILL.parent / "references" / "test-rules.md").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"(?m)^## ", rules)), 5)

    def test_the_pattern_matches_commands_not_mentions(self):
        found = re.search(r'test\("([^"]+)"\)', self.step(4))
        self.assertIsNotNone(found)
        pattern = found.group(1).replace("\\\\", "\\").replace("<N>", "57")
        self.assertRegex("gh issue view 57 --json body", pattern)
        self.assertNotRegex("such as #57", pattern)
        self.assertNotRegex("gh issue view 157", pattern)


class SeveralIssues(unittest.TestCase):
    """A list or a column is specced one issue at a time (gogogo#70)."""

    def test_several_issues_section_placed(self):
        lines = skill_text().splitlines()
        heads = [i for i, line in enumerate(lines) if line.startswith(RUN)]
        self.assertEqual(len(heads), 1)
        profile = next(i for i, line in enumerate(lines) if line.startswith("## First: read this repo's profile"))
        body = next(i for i, line in enumerate(lines) if line.startswith("## The issue body IS"))
        self.assertLess(profile, heads[0])
        self.assertLess(heads[0], body)

    def test_several_issues_rules(self):
        sub = "\n".join(several_lines())
        self.assertEqual([int(m) for m in re.findall(r"^(\d+)\. ", sub, re.M)], list(range(1, 8)))
        for name in ("list --status", "--issues-only", "--open-only", "spec_lint.py", "tracker.ready_marker"):
            self.assertIn(name, sub)
        for setting in re.findall(r"`(tracker\.[a-z_.]+)`", sub):
            self.assertIn(setting, pc.FIELDS, setting)

    def test_rule_4_takes_two_passes(self):
        sub = "\n".join(several_lines())
        rule4 = sub.split("\n4. ")[1].split("\n5. ")[0]
        for word in ("**First pass", "**Second pass", "held"):
            self.assertIn(word, rule4)

    def test_the_final_report_names_a_held_issue(self):
        sub = " ".join(" ".join(several_lines()).split())
        self.assertIn("held: no person to ask", sub.split(" 7. ")[1])

    def test_a_ready_skip_still_moves_its_card(self):
        sub = " ".join(" ".join(several_lines()).split())
        rule3 = sub.split("3. ")[1].split(" 4. ")[0]
        self.assertIn("Posting step 9", rule3)
        self.assertIn("skipped: already ready", sub.split("7. ")[1])
        step9 = " ".join(posting_lines()).split("9. **Move the card")[1][:400]
        self.assertIn("ready already", " ".join(step9.split()))

    def test_choice_four_points_at_run_rule(self):
        sub = section(skill_text(), DECLINED, "### ")
        start = next(i for i, line in enumerate(sub) if line.startswith("4. "))
        end = next((i for i in range(start + 1, len(sub)) if not sub[i].startswith("   ")), len(sub))
        self.assertIn("Several issues in one run", " ".join(sub[start:end]))
        self.assertIn(RUN, skill_text().splitlines(), "the section it points at is gone")

    def test_step_eight_deferred_in_run(self):
        lines = posting_lines()
        start = next(i for i, line in enumerate(lines) if line.startswith("9. "))
        end = next((i for i in range(start + 1, len(lines)) if re.match(r"\S", lines[i])), len(lines))
        self.assertIn("Several issues in one run", "\n".join(lines[start:end]))
        self.assertIn(RUN, skill_text().splitlines(), "the section it points at is gone")

    def test_claude_specific_names_fork(self):
        sub = "\n".join(section(skill_text(), "## Claude-specific"))
        self.assertIn("subagent_type", sub)
        self.assertIn('"fork"', sub)

    def test_readme_shows_list_example(self):
        self.assertRegex((ROOT / "README.md").read_text(encoding="utf-8"), r"`/gogogo:spec #\d+ #\d+")


WHO = "## Who decides"


class WhoDecides(unittest.TestCase):
    """The repo's `independence` level says which decisions are asked (gogogo#90)."""

    def test_who_decides_names_the_levels(self):
        lines = skill_text().splitlines()
        heads = [i for i, line in enumerate(lines) if line.startswith(WHO)]
        self.assertEqual(len(heads), 1)
        profile = next(i for i, line in enumerate(lines) if line.startswith("## First: read this repo's profile"))
        between = [line for line in lines[profile + 1:heads[0]] if line.startswith("## ")]
        self.assertEqual(between, [], "## Who decides must come directly after the profile section")
        sub = "\n".join(section(skill_text(), WHO))
        for name in ("`independence`", "junior-dev", "tech-lead", "product-owner", "Decided without asking"):
            self.assertIn(name, sub)
        self.assertIn("independence", pc.FIELDS)
        named = set(re.findall(r"`([a-z_]+(?:\.[a-z_]+)+)`", skill_text()))
        named = {n for n in named if n.rsplit(".", 1)[1] not in ("py", "sh", "md", "json")}
        for setting in named:
            self.assertIn(setting, pc.FIELDS, setting)

    def test_decided_without_asking_is_outside_the_table(self):
        approvals = "\n".join(section(skill_text(), "## `## Approvals`"))
        self.assertIn("Not approved", approvals)
        self.assertIn("Decided without asking", approvals)
        self.assertLess(approvals.index("Not approved"), approvals.index("Decided without asking"))
        self.assertIn("Who decides", approvals)
        self.assertIn(WHO, skill_text().splitlines(), "the section it points at is gone")


BUILDING = "## Is someone building it already?"
BEFORE = "## Before you write"


class BeforeYouWrite(unittest.TestCase):
    """In-flight check, the today check and prior work (gogogo#97)."""

    def before_steps(self):
        before = "\n".join(section(skill_text(), BEFORE))
        return re.findall(r"^(\d+)\. (.*?)(?=^\d+\. |^\*\*REQUIRED|\Z)", before, re.M | re.S)

    def test_step_five_names_the_trace(self):
        # gogogo#304: a requirement traces to a person's words or an Approvals row.
        steps = dict(self.before_steps())
        self.assertIn("trace each requirement", steps["5"])
        recon = (SKILL.parent / "references" / "recon.md").read_text(encoding="utf-8")
        trace = recon.split("## Trace each requirement")[1].split("\n## ")[0]
        for word in ("Not asked for:", "Approvals row"):
            self.assertIn(word, trace)

    def test_the_reversal_search_names_constants_and_is_not_left_to_the_build(self):
        recon = (SKILL.parent / "references" / "recon.md").read_text(encoding="utf-8")
        reversed_ = recon.split("## Tests a Design reverses")[1].split("\n## ")[0]
        step1 = reversed_.split("\n1. ")[1].split("\n2. ")[0]
        step5 = reversed_.split("\n5. ")[1]
        self.assertIn("constant", step1)
        self.assertIn("the build re-runs the search", step5)

    def page_wide_step(self):
        recon = (SKILL.parent / "references" / "recon.md").read_text(encoding="utf-8")
        reversed_ = recon.split("## Tests a Design reverses")[1].split("\n## ")[0]
        self.assertIn("\n6. ", reversed_)
        return " ".join(reversed_.split("\n6. ")[1].split())

    def test_a_page_wide_design_searches_absence_checks_and_budgets(self):
        """gogogo#375: step 6 widens the search for a Design that reaches every page."""
        step6 = self.page_wide_step()
        self.assertIn("every page", step6)
        self.assertIn("**not** contain", step6)
        self.assertRegex(step6, r"budget|bound")
        self.assertIn("## Recon traps", step6)
        self.assertIn("license", step6)

    def test_the_page_wide_step_names_no_framework(self):
        self.assertIsNone(re.search(PROJECT_NAMES, self.page_wide_step(), re.I))

    def test_building_section_directly_before_before_you_write(self):
        lines = skill_text().splitlines()
        heads = [i for i, line in enumerate(lines) if line.startswith(BUILDING)]
        self.assertEqual(len(heads), 1)
        nxt = next(line for line in lines[heads[0] + 1:] if line.startswith("## "))
        self.assertTrue(nxt.startswith(BEFORE), nxt)
        sub = "\n".join(section(skill_text(), BUILDING))
        for name in ("tracker.columns.in_progress", "tracker.columns.needs_human", "gh pr list"):
            self.assertIn(name, sub)

    def test_building_check_uses_status_branch_rule(self):
        """Guards: the branch rule drifting from /gogogo:status's (gogogo#143)."""
        import stranded_work as sw
        sub = "\n".join(section(skill_text(), BUILDING))
        self.assertIn(sw.ISSUE_AFTER_SLASH, sub)
        self.assertIn(sw.ISSUE_AT_START, sub)

    def test_building_check_lists_past_thirty_prs(self):
        """Guards: the 30-PR default cap of `gh pr list` (gogogo#143)."""
        sub = "\n".join(section(skill_text(), BUILDING))
        found = re.search(r"gh pr list[^\n]*--limit (\d+)", sub)
        self.assertTrue(found, "no --limit on the pull request list")
        self.assertGreaterEqual(int(found.group(1)), 1000)

    def test_building_check_names_claim_keywords(self):
        """Guards: a bare mention counting as a claim (gogogo#143)."""
        sub = "\n".join(section(skill_text(), BUILDING)).lower()
        for word in ("refs", "fixes", "closes", "resolves"):
            self.assertIn(word, sub)

    def test_posting_dependent_check_shares_the_claim_rule(self):
        """Guards: the dependent's in-flight check matching a mention (gogogo#143)."""
        text = POSTING.read_text(encoding="utf-8")
        self.assertNotIn('--search "<D>"', text)
        self.assertIn("Is someone building it already?", text)

    def test_before_you_write_steps_zero_to_eight(self):
        steps = self.before_steps()
        self.assertEqual([int(n) for n, _ in steps], list(range(0, 9)))
        self.assertIn("today", steps[6][1])
        self.assertIn("Prior work", steps[7][1])
        self.assertIn("Rewrite licensed", steps[8][1])

    def test_step_eight_names_the_licence_form_and_the_lanes(self):
        """Guards step 8 losing the form test_guard.py reads (gogogo#118)."""
        eight = self.before_steps()[8][1]
        for part in ("**Rewrite licensed**", "::", "tests"):
            self.assertIn(part, eight)

    def test_the_skill_example_licenses_under_the_real_parser(self):
        """Guards an example line that test_guard.py would not read (gogogo#118)."""
        import test_guard
        eight = self.before_steps()[8][1]
        example = next((ln.strip() for ln in eight.splitlines()
                        if ln.strip().startswith("**Rewrite licensed**")), None)
        self.assertIsNotNone(example, "no example line in step 8")
        for placeholder, value in (("<path>", "tests/test_x.py"), ("<name>", "test_y"),
                                   ("<N>", "1"), ("<k>", "1")):
            example = example.replace(placeholder, value)
        body = "## Test cases\n\n1. " + example + "\n\n## Files\n"
        self.assertEqual(test_guard.licences(body), ["tests/test_x.py::test_y"])
        self.assertEqual(example.count("`"), 2, "a second backticked token could license a whole file")

    def test_red_flags_name_the_rewrite_licence(self):
        """Guards the red-flag row for a Design that reverses a test (gogogo#118)."""
        flags = "\n".join(section(skill_text(), "## Red flags in your draft"))
        self.assertIn("Rewrite licensed", flags)

    def test_close_command_has_reopen_comment(self):
        six = self.before_steps()[6][1]
        close = re.search(r"gh issue close[^`]*`", six)
        self.assertIsNotNone(close, "no close command in step 6")
        self.assertIn('--reason "not planned"', close.group(0))
        self.assertIn("--comment", close.group(0))

    def test_step_six_names_the_park_reference(self):
        """Guards the pointer to the park rules being dropped, so they are never read (gogogo#203)."""
        self.assertIn("references/park.md", self.before_steps()[6][1])

    def test_park_reference_moves_comments_and_labels_nothing(self):
        """Guards park losing its card move or its comment, or applying the ready label (gogogo#203)."""
        park = (SKILL.parent / "references" / "park.md").read_text(encoding="utf-8")
        for part in ("move <N> --from", "gh issue comment <N>", "Unpark when:"):
            self.assertIn(part, park)
        self.assertNotIn("--add-label", park)

    def test_park_offers_measure_first(self):
        """Guards the third choice being dropped from the park question (gogogo#311 case 1)."""
        park = (SKILL.parent / "references" / "park.md").read_text(encoding="utf-8")
        rule = park[park.index("4. **The question**"):park.index("5. **The three lines**")]
        self.assertIn("**spec a measure-first step**", rule)

    def test_measure_first_rule_files_the_follow_up(self):
        """Guards what a measure-first spec must hold (gogogo#311 case 2)."""
        park = (SKILL.parent / "references" / "park.md").read_text(encoding="utf-8")
        self.assertIn("11. **On measure first:**", park)
        rule = park[park.index("11. **On measure first:**"):]
        for part in ("time box", "comment", "follow-up issue"):
            self.assertIn(part, rule)

    def test_claude_specific_names_web_search(self):
        self.assertIn("WebSearch", "\n".join(section(skill_text(), "## Claude-specific")))


GIVEN_NOTHING = "## Given nothing to spec"


class GivenNothing(unittest.TestCase):
    """With no argument, spec offers the standard New column (gogogo#136)."""

    def test_section_placed(self):
        lines = skill_text().splitlines()
        heads = [i for i, line in enumerate(lines) if line.startswith(GIVEN_NOTHING)]
        self.assertEqual(len(heads), 1)
        profile = next(i for i, line in enumerate(lines) if line.startswith("## First: read this repo's profile"))
        run = next(i for i, line in enumerate(lines) if line.startswith(RUN))
        self.assertLess(profile, heads[0])
        between = [line for line in lines[heads[0] + 1:run] if line.startswith("## ")]
        self.assertLess(heads[0], run)
        self.assertEqual(between, [])

    def test_names_the_standard_column(self):
        import tracker
        self.assertIn(tracker.NEW_COLUMN, "\n".join(section(skill_text(), GIVEN_NOTHING)))

    def test_uses_the_run_rules(self):
        sub = "\n".join(section(skill_text(), GIVEN_NOTHING))
        for name in ("references/several-issues.md", "rule 2", "rule 3", "AskUserQuestion"):
            self.assertIn(name, sub)
        for setting in re.findall(r"`(tracker\.[a-z_.]+)`", sub):
            self.assertIn(setting, pc.FIELDS, setting)

    def test_description_names_no_argument(self):
        description = next(line for line in skill_text().splitlines() if line.startswith("description:"))
        self.assertIn("no argument", description)



class SignOff(unittest.TestCase):
    """gogogo#247: a person who has decided gets a sign-off, not a go/no-go."""

    def setUp(self):
        self.text = (SKILL.parent / "references" / "approval-questions.md").read_text(encoding="utf-8")

    def test_the_reference_holds_both_forms(self):
        numbers = [int(n) for n in re.findall(r"^(\d+)\. \*\*", self.text, re.M)]
        self.assertEqual(numbers, list(range(1, 11)))
        for words in ("Formal sign-off", "Post the spec first", "don't approve", "run time", "/gogogo:spec <N>"):
            self.assertIn(words, self.text)

    def test_the_sentence_still_names_the_reference(self):
        rounds = "\n".join(section(skill_text(), "## Ask in rounds"))
        self.assertIn("references/approval-questions.md", rounds)
        self.assertIn("sign-off", rounds)

    def test_the_rule_names_no_other_reference(self):
        self.assertNotIn("references/", self.text)


class EarlierDecision(unittest.TestCase):
    """gogogo#400: a dated answer already on record is used, not asked for again."""

    HEADING = "## Before asking: a decision already made"

    def setUp(self):
        self.text = (SKILL.parent / "references" / "approval-questions.md").read_text(encoding="utf-8")

    def test_the_search_comes_before_the_question(self):
        self.assertIn(self.HEADING, self.text)
        self.assertLess(self.text.index(self.HEADING), self.text.index("\n## Asking\n"))
        self.assertLess(self.text.index("\n## Asking\n"), self.text.index("\n1. **"))
        part = "\n".join(section(self.text, self.HEADING))
        for name in ("git grep", "gh search issues", "git log --since", "Decided earlier:"):
            self.assertIn(name, part)

    def test_an_agent_never_approves_for_a_person(self):
        self.assertIn(self.HEADING, self.text)
        part = "\n".join(section(self.text, self.HEADING))
        self.assertIn("Decided without asking", part)
        self.assertIn("two-licence", part)


class ShipWait(unittest.TestCase):
    """gogogo#238: "must not merge before X ships" is a marked Blocked-by ref, never a gate."""

    def test_posting_step_7_says_a_ship_wait_is_a_link(self):
        step = POSTING.read_text(encoding="utf-8").split("\n7. **", 1)[1].split("\n8. **", 1)[0]
        self.assertIn("(shipped)", step)
        self.assertIn("never", step)
        sentence = " ".join(skill_text().split("A chain across issues", 1)[1].split("Posting sets", 1)[0].split())
        self.assertIn("`references/posting.md` step 7", sentence)

    def test_posting_step_7_names_the_reason_line(self):
        """gogogo#250: the template of the line a marked ref carries, and the mark where a spec is written."""
        step = POSTING.read_text(encoding="utf-8").split("\n7. **", 1)[1].split("\n8. **", 1)[0]
        self.assertIn("**Why <ref> must ship first:**", step)
        sentence = " ".join(skill_text().split("A chain across issues", 1)[1].split("Posting sets", 1)[0].split())
        self.assertIn("(shipped)", sentence)
        self.assertIn("`references/posting.md` step 7", sentence)


class LayoutRule(unittest.TestCase):
    def test_a_layout_case_checks_overflow_and_a_screenshot_is_no_assertion(self):
        # gogogo#258
        rules = (SKILL.parent / "references" / "test-rules.md").read_text(encoding="utf-8")
        for name in ("overflow", "A screenshot is never an assertion"):
            self.assertIn(name, rules)


class MergedMark(unittest.TestCase):
    """gogogo#348: a tracking-issue ref waiting only for a merge is marked, and the mark comes off for block."""

    def test_step_7_marks_and_strips(self):
        step = " ".join(POSTING.read_text(encoding="utf-8").split("\n7. **", 1)[1].split("\n8. **", 1)[0].split())
        self.assertIn("(merged:", step)
        self.assertIn("never both marks", step)
        self.assertIn("without its mark", step)


class QueueIsABuildableSet(unittest.TestCase):
    """gogogo#359: a card with an open blocker outside the queue is kept out of it."""

    def test_step_9_reads_blockers(self):
        step = POSTING.read_text(encoding="utf-8").split("\n9. **", 1)[1].split("\nWhich report to keep", 1)[0]
        item = " ".join(step.split("4a.", 1)[1].split("\n   5. ", 1)[0].split())
        for words in ("blocked by:", "(shipped)", "backlog"):
            self.assertIn(words, item)
        self.assertIn("kept out of", step)
        self.assertIn("ready already", step[:400])
        rule7 = " ".join((POSTING.parent / "several-issues.md").read_text(encoding="utf-8").split())
        self.assertIn("kept out of the queue", rule7)


class ItemConflicts(unittest.TestCase):
    REF = SKILL.parent / "references" / "item-conflicts.md"

    def test_the_reference_is_named_from_skill_md_only(self):
        """Guards the pointer, and CLAUDE.md's rule that a reference is named from its own SKILL.md only (gogogo#295 case 1)."""
        self.assertIn("references/item-conflicts.md", SKILL.read_text(encoding="utf-8"))
        for other in SKILL.parent.glob("references/*.md"):
            if other != self.REF:
                self.assertNotIn("item-conflicts.md", other.read_text(encoding="utf-8"), other.name)

    def test_the_reference_holds_the_pair_format(self):
        """Guards the pair format, the item ids and that a fork is ruled out (gogogo#295 case 2)."""
        text = self.REF.read_text(encoding="utf-8")
        for part in ("<idA> | <idB> | <certain|possible> | <why> | <question>", 'spec_check.py" items', "fork"):
            self.assertIn(part, text)


class CommittedLink(unittest.TestCase):
    def test_posting_keeps_a_path_through_a_committed_link(self):
        # gogogo#262 case 2: the same rule as idea's step 3
        text = POSTING.read_text(encoding="utf-8")
        step = text[text.index("\n2. **Write the spec to the scratchpad**"):text.index("\n3. **Compose the body file**")]
        for name in ("--literal-pathspecs ls-files -s -z --", "120000"):
            self.assertIn(name, step)


class ChosenMock(unittest.TestCase):
    """A difference from a chosen mock is asked at every level (gogogo#323)."""

    REF = SKILL.parent / "references" / "chosen-mock.md"

    def test_who_decides_names_the_chosen_mock_reference(self):
        sub = "\n".join(section(skill_text(), "## Who decides"))
        for name in ("references/chosen-mock.md", "REQUIRED REFERENCE"):
            self.assertIn(name, sub)

    def test_the_reference_exists_and_writes_two_sections(self):
        text = self.REF.read_text(encoding="utf-8")
        numbers = [int(n) for n in re.findall(r"^(\d+)\. \*\*", text, re.M)]
        self.assertEqual(numbers, list(range(1, 10)))
        for name in ("Decided without asking", "## Context", "Verify by hand"):
            self.assertIn(name, text)

    def test_claude_specific_names_the_drawing_tool(self):
        sub = "\n".join(section(skill_text(), "## Claude-specific"))
        for name in ("Artifact", "as built"):
            self.assertIn(name, sub)

    def test_verify_by_hand_compares_with_the_mock(self):
        text = VERIFY_BY_HAND.read_text(encoding="utf-8")
        self.assertIn("chose a mock", text)
        self.assertNotIn("chosen-mock.md", text)


class PublicSource(unittest.TestCase):
    def test_posting_step_2_keeps_a_cited_public_source(self):
        # gogogo#313: a page read without signing in, cited in Context, is kept
        text = POSTING.read_text(encoding="utf-8")
        step = text[text.index("\n2. **Write the spec to the scratchpad**"):text.index("\n3. **Compose the body file**")]
        for name in ("## Context", "§ 7"):
            self.assertIn(name, step)


if __name__ == "__main__":
    unittest.main()
