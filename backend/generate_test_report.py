#!/usr/bin/env python3
"""
generate_test_report.py

Runs the pytest suite and writes a clean, readable Markdown report to a
file — same structured style as MANUAL_TESTING_LOG.md / TESTING_STRATEGY.md,
generated automatically instead of copy-pasted from a terminal transcript.

Uses pytest's own built-in --junitxml output (part of pytest core, no extra
plugin needed) as the data source, so this never depends on scraping
terminal text formatting that could change between pytest versions.

Usage (from the same directory you'd normally run `pytest tests/` from):
    python generate_test_report.py
    python generate_test_report.py --output docs/TEST_REPORT.md
    python generate_test_report.py -- tests/test_criteria_service.py -k reclassif
        (anything after `--` is passed straight through to pytest, e.g. to
        run a subset or add pytest's own flags)

Writes to TEST_REPORT.md in the current directory by default, and also
prints the same summary to the terminal so you don't need to open the file
just to see whether it passed.
"""

import argparse
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path


def run_pytest(pytest_args: list[str], junit_path: Path) -> int:
    """
    Runs pytest as a subprocess with --junitxml pointed at junit_path.
    Returns pytest's exit code (0 = all passed, 1 = some failed, etc.) —
    this script's own exit code mirrors it, so CI or a pre-commit hook
    can still treat a report-generation run as a real pass/fail signal.
    """
    cmd = [sys.executable, "-m", "pytest", f"--junitxml={junit_path}"] + pytest_args
    print(f"Running: {' '.join(cmd)}\n")
    result = subprocess.run(cmd)
    return result.returncode


def parse_junit(junit_path: Path) -> dict:
    """
    Parses the JUnit XML pytest wrote into a plain dict structure this
    script can format from. JUnit XML is pytest's own built-in output
    format — stable across versions, no extra dependency to install.
    """
    tree = ET.parse(junit_path)
    root = tree.getroot()

    # pytest's junitxml root is <testsuites><testsuite>...</testsuite></testsuites>
    # in modern versions, but a bare <testsuite> in older ones — handle both.
    suite = root if root.tag == "testsuite" else root.find("testsuite")

    summary = {
        "tests": int(suite.get("tests", 0)),
        "failures": int(suite.get("failures", 0)),
        "errors": int(suite.get("errors", 0)),
        "skipped": int(suite.get("skipped", 0)),
        "time": float(suite.get("time", 0.0)),
    }
    summary["passed"] = summary["tests"] - summary["failures"] - summary["errors"] - summary["skipped"]

    by_file = defaultdict(list)
    for case in suite.findall("testcase"):
        # classname is the dotted module path (tests.test_foo); we want the
        # file-like form (test_foo.py) to match how these files are referred
        # to everywhere else in this project's docs.
        classname = case.get("classname", "")
        file_label = classname.rsplit(".", 1)[-1] + ".py" if classname else "unknown"

        status = "passed"
        detail = None
        failure_node = case.find("failure")
        error_node = case.find("error")
        skipped_node = case.find("skipped")
        if failure_node is not None:
            status = "failed"
            detail = (failure_node.get("message") or failure_node.text or "").strip()
        elif error_node is not None:
            status = "error"
            detail = (error_node.get("message") or error_node.text or "").strip()
        elif skipped_node is not None:
            status = "skipped"
            detail = (skipped_node.get("message") or "").strip()

        by_file[file_label].append({
            "name": case.get("name", "?"),
            "time": float(case.get("time", 0.0)),
            "status": status,
            "detail": detail,
        })

    return {"summary": summary, "by_file": dict(by_file)}


def format_markdown(data: dict) -> str:
    """
    Builds the actual report text. Grouped by file (matching how this
    project's own test suite is organised — one file per service), with a
    top-line summary first and full failure detail last, so the most
    useful information is visible without scrolling for a healthy run.
    """
    s = data["summary"]
    by_file = data["by_file"]
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    lines = []
    lines.append("# Test Report")
    lines.append("")
    lines.append(f"Generated {timestamp} — {s['tests']} tests in {s['time']:.2f}s")
    lines.append("")

    status_text = "ALL PASSING" if s["failures"] == 0 and s["errors"] == 0 else "FAILURES PRESENT"
    lines.append(f"**{status_text}**")
    lines.append("")
    lines.append("| Passed | Failed | Errors | Skipped | Total |")
    lines.append("|---|---|---|---|---|")
    lines.append(f"| {s['passed']} | {s['failures']} | {s['errors']} | {s['skipped']} | {s['tests']} |")
    lines.append("")

    lines.append("## By file")
    lines.append("")
    lines.append("| File | Passed | Failed | Errors | Skipped |")
    lines.append("|---|---|---|---|---|")
    for file_label in sorted(by_file):
        cases = by_file[file_label]
        p = sum(1 for c in cases if c["status"] == "passed")
        f = sum(1 for c in cases if c["status"] == "failed")
        e = sum(1 for c in cases if c["status"] == "error")
        sk = sum(1 for c in cases if c["status"] == "skipped")
        marker = "OK" if f == 0 and e == 0 else "FAIL"
        lines.append(f"| [{marker}] {file_label} | {p} | {f} | {e} | {sk} |")
    lines.append("")

    failing = [
        (file_label, case)
        for file_label in sorted(by_file)
        for case in by_file[file_label]
        if case["status"] in ("failed", "error")
    ]
    if failing:
        lines.append("## Failures")
        lines.append("")
        for file_label, case in failing:
            lines.append(f"### `{file_label}::{case['name']}`")
            lines.append("")
            if case["detail"]:
                # First line only in the summary body — full tracebacks are
                # long and this report is meant to be scannable, not a
                # replacement for re-running pytest -v on the one that failed.
                first_line = case["detail"].splitlines()[0] if case["detail"] else ""
                lines.append(f"```\n{first_line}\n```")
            lines.append("")

    skipped = [
        (file_label, case)
        for file_label in sorted(by_file)
        for case in by_file[file_label]
        if case["status"] == "skipped"
    ]
    if skipped:
        lines.append("## Skipped")
        lines.append("")
        for file_label, case in skipped:
            reason = f" — {case['detail']}" if case["detail"] else ""
            lines.append(f"- `{file_label}::{case['name']}`{reason}")
        lines.append("")

    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-o", "--output", default="TEST_REPORT.md", help="Where to write the report (default: TEST_REPORT.md)")
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER, help="Args passed through to pytest, after --")
    args = parser.parse_args()

    pytest_args = args.pytest_args
    if pytest_args and pytest_args[0] == "--":
        pytest_args = pytest_args[1:]
    if not pytest_args:
        pytest_args = ["tests/"]

    with tempfile.TemporaryDirectory() as tmp:
        junit_path = Path(tmp) / "junit.xml"
        exit_code = run_pytest(pytest_args, junit_path)

        if not junit_path.exists():
            print("\npytest did not produce a JUnit XML file — nothing to report "
                  "(likely a collection error; see the output above).")
            sys.exit(exit_code or 1)

        data = parse_junit(junit_path)

    report_text = format_markdown(data)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report_text, encoding="utf-8")

    s = data["summary"]
    print(f"\n{'='*60}")
    print(f"Report written to {output_path.resolve()}")
    print(f"Passed: {s['passed']}  Failed: {s['failures']}  Errors: {s['errors']}  Skipped: {s['skipped']}  Total: {s['tests']}")
    print(f"{'='*60}")

    sys.exit(exit_code)


if __name__ == "__main__":
    main()