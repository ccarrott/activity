#!/usr/bin/env python3
"""Fast backdated Git commit generator using Git plumbing + working-tree updates."""

import argparse
import datetime as dt
import os
import random
import subprocess
from pathlib import Path

DEFAULT_REPO_PATH = "."
DEFAULT_AUTHOR_NAME = "seth"
DEFAULT_AUTHOR_EMAIL = "sethwhitfield113@gmail.com"
DEFAULT_TZ_OFFSET = dt.timezone(dt.timedelta(hours=2))  # SAST (+02:00)

COMMIT_POOL = [
    ("notes/activity_log.md", "notes: jot down quick thoughts and next steps"),
    ("notes/activity_log.md", "scratch: refine edge-case notes for current task"),
    ("snippets/scratch.py", "snippet: test small helper logic locally"),
    ("snippets/scratch.py", "refactor: clean up temporary test snippet"),
    ("config/settings.json", "config: adjust local dev parameters"),
    ("notes/activity_log.md", "log: summarize today's progress and blockers"),
]


def run_git(args: list[str], cwd: Path, env: dict[str, str] | None = None) -> str:
    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env=merged_env,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed:\n{proc.stderr.strip()}")
    return proc.stdout.strip()


def pick_daily_count(rng: random.Random, min_commits: int, max_commits: int) -> int:
    low_hi = max(min_commits, min(max_commits, 2))
    mid_lo = max(low_hi + 1, min_commits)
    mid_hi = max(mid_lo, min(max_commits, 7))
    high_lo = max(mid_hi + 1, min_commits)
    high_hi = max(high_lo, min(max_commits, 16))
    peak_lo = max(high_hi + 1, min_commits)
    peak_hi = max(peak_lo, max_commits)

    roll = rng.random()
    if roll < 0.22:
        count = rng.randint(min_commits, low_hi)
    elif roll < 0.52:
        count = rng.randint(mid_lo, mid_hi)
    elif roll < 0.80:
        count = rng.randint(high_lo, high_hi)
    else:
        count = rng.randint(peak_lo, peak_hi)

    return max(min_commits, min(max_commits, count))


def pick_timestamps(day: dt.date, count: int, tz: dt.timezone, rng: random.Random) -> list[dt.datetime]:
    if count <= 0:
        return []

    windows = [(8, 12), (13, 18), (19, 23)]
    chosen_windows = rng.sample(windows, k=min(len(windows), 1 if count <= 2 else 2))

    day_start = dt.datetime(day.year, day.month, day.day, 0, 0, 1, tzinfo=tz)
    day_end = dt.datetime(day.year, day.month, day.day, 23, 59, 58, tzinfo=tz)

    times: list[dt.datetime] = []
    for _ in range(count):
        start_h, end_h = rng.choice(chosen_windows)
        hour = rng.randint(start_h, end_h - 1)
        minute = rng.randint(0, 59)
        second = rng.randint(0, 59)
        jitter = dt.timedelta(minutes=rng.randint(-15, 15), seconds=rng.randint(-25, 25))
        candidate = dt.datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=tz) + jitter
        times.append(min(max(candidate, day_start), day_end))

    times.sort()
    return times


def build_payload(rel_path: str, ts: dt.datetime, idx: int, rng: random.Random, log_lines: list[str]) -> str:
    stamp = ts.strftime("%Y-%m-%d %H:%M:%S")
    if rel_path.endswith(".json"):
        return (
            f'{{\n  "last_check": "{stamp}",\n  "step": {idx},\n'
            f'  "seed_tick": {rng.randint(1000, 999999)}\n}}\n'
        )
    if rel_path.endswith(".py"):
        x = rng.randint(1, 250)
        y = rng.randint(1, 250)
        return (
            f"# Scratch note ({stamp} #{idx})\n"
            f"def sample_calc(a: int = {x}, b: int = {y}) -> int:\n"
            f"    return (a * 3 + b) - {rng.randint(0, 25)}\n"
        )
    line = f"- [{stamp} #{idx}] working note #{rng.randint(100, 999)}: check flow and clean up loose ends\n"
    log_lines.append(line)
    return "".join(log_lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Fast backdated Git commit generator.")
    parser.add_argument("--repo", default=DEFAULT_REPO_PATH, help="Path to Git repository")
    parser.add_argument("--start-date", default=None, help="Start date in YYYY-MM-DD (overrides --days)")
    parser.add_argument("--days", type=int, default=379, help="Days ending today if --start-date omitted")
    parser.add_argument("--min-commits", type=int, default=1, help="Minimum commits per day")
    parser.add_argument("--max-commits", type=int, default=21, help="Maximum commits per day")
    parser.add_argument("--name", default=DEFAULT_AUTHOR_NAME, help="Git author/committer name")
    parser.add_argument("--email", default=DEFAULT_AUTHOR_EMAIL, help="Git author/committer email")
    parser.add_argument("--seed", type=int, default=None, help="Optional RNG seed")
    parser.add_argument("--no-push", action="store_true", help="Create commits locally without pushing")
    args = parser.parse_args()

    if args.min_commits < 0 or args.max_commits < args.min_commits:
        raise SystemExit("Invalid --min-commits / --max-commits range.")

    repo_path = Path(args.repo).resolve()
    if not (repo_path / ".git").exists():
        raise SystemExit(f"Not a Git repository: {repo_path}")

    rng = random.Random(args.seed)
    today = dt.datetime.now(DEFAULT_TZ_OFFSET).date()

    if args.start_date:
        start_day = dt.date.fromisoformat(args.start_date)
        if start_day > today:
            raise SystemExit("--start-date cannot be in the future.")
        span = (today - start_day).days + 1
        days_to_process = [start_day + dt.timedelta(days=offset) for offset in range(span)]
    else:
        days_to_process = [today - dt.timedelta(days=offset) for offset in reversed(range(max(1, args.days)))]

    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"], repo_path)
    if branch == "HEAD":
        raise SystemExit("Detached HEAD; checkout a branch before running.")

    parent_commit = run_git(["rev-parse", "--verify", "HEAD"], repo_path)
    log_path = repo_path / "notes" / "activity_log.md"
    log_lines = log_path.read_text(encoding="utf-8").splitlines(keepends=True) if log_path.exists() else []

    latest_blobs: dict[str, tuple[str, str]] = {}
    final_contents: dict[str, str] = {}
    total_commits = 0

    for d_idx, day in enumerate(days_to_process, start=1):
        count = pick_daily_count(rng, args.min_commits, args.max_commits)
        for idx, ts in enumerate(pick_timestamps(day, count, DEFAULT_TZ_OFFSET, rng), start=1):
            rel_file, msg = rng.choice(COMMIT_POOL)
            content = build_payload(rel_file, ts, idx, rng, log_lines)
            final_contents[rel_file] = content

            blob_proc = subprocess.run(
                ["git", "hash-object", "-w", "--stdin"],
                cwd=repo_path,
                input=content,
                text=True,
                capture_output=True,
            )
            if blob_proc.returncode != 0:
                raise RuntimeError(blob_proc.stderr.strip())
            blob_sha = blob_proc.stdout.strip()
            latest_blobs[rel_file] = ("100644", blob_sha)

            index_entries = "\n".join(
                f"{mode} {sha} 0\t{path}" for path, (mode, sha) in sorted(latest_blobs.items())
            ) + "\n"
            idx_proc = subprocess.run(
                ["git", "update-index", "--index-info"],
                cwd=repo_path,
                input=index_entries,
                text=True,
                capture_output=True,
            )
            if idx_proc.returncode != 0:
                raise RuntimeError(idx_proc.stderr.strip())

            tree_sha = run_git(["write-tree"], repo_path)
            iso_ts = ts.isoformat()
            commit_env = {
                "GIT_AUTHOR_NAME": args.name,
                "GIT_AUTHOR_EMAIL": args.email,
                "GIT_AUTHOR_DATE": iso_ts,
                "GIT_COMMITTER_NAME": args.name,
                "GIT_COMMITTER_EMAIL": args.email,
                "GIT_COMMITTER_DATE": iso_ts,
            }
            parent_commit = run_git(["commit-tree", tree_sha, "-p", parent_commit, "-m", msg], repo_path, env=commit_env)
            total_commits += 1

        if d_idx % 50 == 0 or d_idx == len(days_to_process):
            print(f"Processed {d_idx}/{len(days_to_process)} days ({total_commits} commits)...")

    for rel_file, content in final_contents.items():
        target = repo_path / rel_file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    run_git(["update-ref", f"refs/heads/{branch}", parent_commit], repo_path)
    run_git(["reset", "--mixed", "HEAD"], repo_path)
    print(f"Created {total_commits} commit(s) on {branch}.")

    if not args.no_push and total_commits > 0:
        run_git(["push", "origin", branch], repo_path)
        print(f"Pushed to origin/{branch}.")


if __name__ == "__main__":
    main()