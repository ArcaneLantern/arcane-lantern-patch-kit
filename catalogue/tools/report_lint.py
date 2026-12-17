# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Arcane Lantern <https://github.com/ArcaneLantern>

"""report_lint.py: a first look at a test report that came in as a GitHub issue.

    python catalogue/tools/report_lint.py                     (the issue's text in ISSUE_BODY, its link in ISSUE_URL)
    python catalogue/tools/report_lint.py --file ISSUE.md --url URL
    python catalogue/tools/report_lint.py --apply             (also label the issue and leave one comment; GitHub Actions only)

It reads the report exactly as `catalogue.py import-report --dry-run` would and says what it found: the camera, the firmware,
the route, the result, the items the catalogue has, and anything the owner should look at. When the report's block is
missing, damaged or from a demo run it says so, so the tester can fix it while they still have the camera at hand.

It writes nothing to the catalogue and decides nothing: a report still counts only after the owner has read it and committed
its run record. The labels only sort the issues. A report of the start-up loader's RAM-only try counts for the loader on that
body only (the owner's rule): the comment says so and lists what the camera did with each item, with no result for any feature.

The issue's text is DATA. It is never run, never put on a command line, and what is quoted back from it is short, on one
line and has no mention, link or markup left in it. With --apply the labels and the comment go through the `gh` program
that GitHub's runners carry, with the issue's number from the event and the run's own token.
Standard library only (Python 3.11+)."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import catalogue as K  # noqa: E402
from catalib import Refused  # noqa: E402

MARK = "<!-- report-check bc3eb9b29b9c2c27 -->"      # the one comment this tool leaves is found again by this line
LABEL = re.compile(r"^[a-z]+: [A-Za-z0-9][A-Za-z0-9 ._-]{0,39}$")     # "camera: ILCE-7M4": a kind, then a plain name
RESULT_WORD = {"works": "works", "partly": "partly works", "fails": "doesn't work"}


def quote(text, most=160):
    """Something from the issue, safe to show in a comment: one line, short, with nothing that mentions a person, makes a
    link or starts markup."""
    text = " ".join(K.clean_text(str(text)).split())
    text = re.sub(r"[`<>\[\]|*~#]", "", text).replace("@", "(at)").replace("://", ": ")
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def lint(body, url):
    """What a report says, as import-report reads it: {ok, labels, lines}. Nothing is written anywhere."""
    try:
        block = K.report_block(body)
    except Refused as e:
        return {"ok": False, "labels": ["report: no block"],
                "lines": ["The app's report could not be read: %s." % quote(e),
                          "Please paste the report the app made into the box **The app's report**: in the app, open "
                          "*Send a report* and choose *Copy*. Leave the block that starts with `alreport` as it is."]}
    if block.get("demo") is not False:
        return {"ok": False, "labels": ["report: demo run"],
                "lines": ["This report is from a demo run: nothing was sent to a camera, so it can't count as a test.",
                          "If something in the app itself went wrong, the *Problem* form is the place for it."]}
    if K.loader_try(block):
        return lint_loader_try(body, url)
    try:
        drafts, notes = K.draft_runs(body, ref=url)
    except Refused as e:
        return {"ok": False, "labels": ["report: needs a look"],
                "lines": ["The report was read, but no run record can be made from it yet: %s." % quote(e, 300)]}
    model, firmware = block.get("model"), block.get("firmware")
    first = drafts[0][1]
    labels = ["camera: %s" % model, "firmware: %s" % firmware, "route: %s" % first["route"]]
    labels += sorted({"result: %s" % r["result"] for _, r in drafts})
    lines = ["The report reads as: **%s**, firmware **%s**, %s." % (quote(model, 40), quote(firmware, 20), K.ROUTE_SEEN[first["route"]]),
             "", "| Item | Design | The camera | Result |", "|---|---|---|---|"]
    for _, r in drafts:
        did = {True: "put in place", False: "not put in place"}.get(r.get("applied"), "not said")
        lines.append("| %s | %s | %s | %s |" % (quote(r["feature"], 40), quote(r["design"], 64), did, RESULT_WORD[r["result"]]))
    lines += conditions(first)
    if notes:
        lines += ["", "For the maintainer:"] + ["- %s" % quote(n, 400) for n in notes]
    return {"ok": True, "labels": labels, "lines": lines}


def conditions(run):
    """The conditions a run names, as one line, or none."""
    said = [k for k in ("video", "start", "app", "loader") if run.get(k)]
    if not said:
        return []
    words = {"video": lambda v: v.upper(), "start": lambda v: "dial on %s at the start" % v.upper(),
             "app": lambda v: "app %s" % v, "loader": lambda v: "loader %s" % v}
    return ["", "Conditions: %s." % ", ".join(quote(words[k](run[k]), 60) for k in said)]


def lint_loader_try(body, url):
    """A report of the loader's RAM-only try, as import-report reads it: the loader's result for the body, no feature's."""
    try:
        _, _, run, notes = K.draft_loader_run(body, ref=url)
    except Refused as e:
        return {"ok": False, "labels": ["report: needs a look"],
                "lines": ["The report was read, but no run record can be made from it yet: %s." % quote(e, 300)]}
    labels = ["camera: %s" % run["model"], "firmware: %s" % run["firmware"], "route: ram", "loader: %s" % run["loader"],
              "result: %s" % run["result"]]
    lines = ["The report reads as: **%s**, firmware **%s**, the start-up loader's RAM-only try (loader %s), which %s." % (
                 quote(run["model"], 40), quote(run["firmware"], 20), quote(run["loader"], 32), K.RESULT_SEEN[run["result"]]),
             "", "It counts for the loader on this camera. The items on its card get no result from it: a RAM-only try shows "
             "that the loader put them in place and the camera stayed up, not what each one does.",
             "", "| Item | Module | Design | The camera |", "|---|---|---|---|"]
    for feature, design, outcome, module in run["items"]:
        lines.append("| %s | %s | %s | %s |" % (quote(feature, 40), quote(module or "not said", 64), quote(design or "not said", 64),
                                                K.OUTCOME_SEEN[outcome]))
    lines += conditions(run)
    if notes:
        lines += ["", "For the maintainer:"] + ["- %s" % quote(n, 400) for n in notes]
    return {"ok": True, "labels": labels, "lines": lines}


def comment(found):
    head = "Thank you for testing." if found["ok"] else "Thank you. One thing first:"
    tail = "A maintainer reads every report before it counts. This comment was made by a script from the report's own text."
    return "\n".join([MARK, head, ""] + found["lines"] + ["", tail]) + "\n"


def labels_of(found):
    """Only names that are plainly a label: what came from the report must look like one, or it is left out."""
    return [name for name in found["labels"] if LABEL.match(name)]


def gh(*args, text=None):
    """One call of the gh program, with every argument as its own word (no shell). Returns what it printed."""
    done = subprocess.run(["gh", *args], input=text, capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode != 0:
        raise Refused("gh %s: %s" % (args[0], done.stderr.strip()[:300]))
    return done.stdout


def apply(found, repo, number):
    """Label the issue and leave, or bring up to date, this tool's one comment."""
    if not re.fullmatch(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+", repo) or not re.fullmatch(r"\d{1,9}", number):
        raise Refused("the repository and the issue number come from the event, as owner/name and digits")
    issue = "repos/%s/issues/%s" % (repo, number)
    names = labels_of(found)
    if names:
        gh("api", "--method", "POST", issue + "/labels", "--input", "-", text=json.dumps({"labels": names}))
    # The ids of this tool's own comments, by its mark: the filter is this file's, nothing of the issue is in it.
    mine = [n for n in gh("api", "--paginate", issue + "/comments", "--jq",
                          '.[] | select((.body // "") | startswith("%s")) | .id' % MARK).split() if n.isdigit()]
    body = json.dumps({"body": comment(found)})
    if mine:
        gh("api", "--method", "PATCH", "repos/%s/issues/comments/%s" % (repo, mine[-1]), "--input", "-", text=body)
    else:
        gh("api", "--method", "POST", issue + "/comments", "--input", "-", text=body)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="report_lint.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--file", help="the issue's text in a file (default: the ISSUE_BODY environment variable)")
    ap.add_argument("--url", help="the issue's link (default: the ISSUE_URL environment variable)")
    ap.add_argument("--apply", action="store_true", help="label the issue and comment on it (needs gh, GH_TOKEN, GITHUB_REPOSITORY, ISSUE_NUMBER)")
    a = ap.parse_args(argv)
    body = Path(a.file).read_text(encoding="utf-8") if a.file else os.environ.get("ISSUE_BODY", "")
    url = a.url or os.environ.get("ISSUE_URL") or "https://github.com/ArcaneLantern/arcane-lantern-patch-kit/issues/0"
    found = lint(body, url)
    print("labels: %s" % ", ".join(labels_of(found)))
    sys.stdout.write(comment(found))
    if a.apply:
        try:
            apply(found, os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("ISSUE_NUMBER", ""))
        except Refused as e:
            print("REFUSED: %s" % e, file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
