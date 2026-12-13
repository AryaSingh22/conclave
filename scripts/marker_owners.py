"""Check explicit task ownership in source comments (PHASE3_PLAN F-18)."""
import re
from pathlib import Path

TASK = r"[0-9]+\.[0-9]+[ab]?"
LEDGER = re.compile(r"^- \[([x ])\] (?:\*\*)?(" + TASK + r")\b", re.M)
PHASE_PLAN = re.compile(r"^### (" + TASK + r") —", re.M)
MARKER = "CONCLAVE-TODO("
COMMENT = re.compile(r"^\s*(?://|#)\s*(.*)")
OWNER = re.compile(
    r"\b(?:owned by|re-pointed\b[^.]*?from task " + TASK + r" to) task (" + TASK + r")\b",
    re.I,
)


def marker_owners(lines):
    """A marker stops at code, a blank comment, or the next marker."""
    for i, line in enumerate(lines):
        if MARKER not in line:
            continue
        block = [line.split(MARKER, 1)[1]]
        for j in range(i + 1, len(lines)):
            match = COMMENT.match(lines[j])
            if not match or not match[1] or MARKER in lines[j]:
                break
            block.append(match[1])
        text = " ".join(" ".join(block).replace("*", "").split())
        yield i + 1, OWNER.findall(text)


def task_status(ledger, plan):
    status = {task: "open" for task in PHASE_PLAN.findall(plan)}
    for checked, task in LEDGER.findall(ledger):
        status[task] = "closed" if checked == "x" else "open"
    # An umbrella section ceases to be assignable after a task split.
    for task in list(status):
        if task + "a" in status and task + "b" in status:
            status[task] = "split"
    return status


def main():
    tasks = task_status(Path("CLAUDE.md").read_text(), Path("docs/PHASE3_PLAN.md").read_text())
    count = failures = 0
    for root in ("x", "app", "crypto", "solver", "scripts", "proto", "demo", "cmd", "fillback", "simutil", "simcoverage"):
        for path in sorted(Path(root).rglob("*")):
            if path.suffix not in {".go", ".rs", ".sh", ".proto"} or not path.is_file():
                continue
            for line, refs in marker_owners(path.read_text().splitlines()):
                count += 1
                state = tasks.get(refs[0], "unknown") if len(refs) == 1 else "missing or ambiguous"
                if state != "open":
                    failures += 1
                print(f"    {state} owner {path}:{line} -> {', '.join(refs) or 'none'}")
    print(f"    {count} markers, {failures} ownership errors")
    return int(count == 0 or failures > 0)


if __name__ == "__main__":
    raise SystemExit(main())
