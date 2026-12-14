#!/usr/bin/env python3
"""Generate realistic daily Git commits and push to origin."""

import argparse
import datetime as dt
import os
import random
import subprocess
from pathlib import Path

# --- Default Config ---
DEFAULT_REPO_PATH = "."
DEFAULT_AUTHOR_NAME = "seth"
DEFAULT_AUTHOR_EMAIL = "sethwhitfield113@gmail.com"
DEFAULT_LOG_FILE = "notes/activity_log.md"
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


def pick_daily_count(day: dt.date, rng: random.Random) -> int:
    is_weekend = day.weekday() >= 5
    roll = rng.random()
    if is_weekend:
        # Occasional rest (0) or light day (1-2), rare burst
        if roll < 0.25:
            return 0
        if roll < 0.85:
            return rng.randint(1, 2)
        return rng.randint(3, 5)

    # Weekday: mostly 1-5, occasional quiet day or burst up to 8
    if roll < 0.08:
        return rng.randint(0, 1)
    if roll < 0.86:
        return rng.randint(1, 5)
    return rng.randint(6, 8)


def pick_timestamps(day: dt.date, count: int, tz: dt.timezone, rng: random.Random) -> list[dt.datetime]:
    if count <= 0:
        return []

    # Choose 1-2 realistic activity windows (late morning/afternoon, or evening)
    windows = [
        (9, 13),
        (14, 18),
        (19, 23),
    ]
    chosen_windows = rng.sample(windows, k=min(len(windows), 1 if count <= 2 else 2))

    times: list[dt.datetime] = []
    for _ in range(count):
        start_h, end_h = rng.choice(chosen_windows)
        hour = rng.randint(start_h, end_h - 1)
        minute = rng.randint(0, 59)
        second = rng.randint(0, 59)
        # Small jitter so commits aren't mechanically spaced
        jitter = dt.timedelta(minutes=rng.randint(-12, 12), seconds=rng.randint(-20, 20))
        candidate = dt.datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=tz) + jitter
        # Keep inside the same calendar day
        day_start = dt.datetime(day.year, day.month, day.day, 0, 0, 1, tzinfo=tz)
        day_end = dt.datetime(day.year, day.month, day.day, 23, 59, 58, tzinfo=tz)
        candidate = min(max(candidate, day_start), day_end)
        times.append(candidate)

    times.sort()
    return times


def mutate_file(repo_path: Path, rel_path: str, ts: dt.datetime, rng: random.Random) -> None:
    target = repo_path / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)
    stamp = ts.strftime("%Y-%m-%d %H:%M:%S")

    if rel_path.endswith(".json"):
        val = rng.randint(1, 9999)
        target.write_text(f'{{\n  "last_check": "{stamp}",\n  "seed_tick": {val}\n}}\n', encoding="utf-8")
    elif rel_path.endswith(".py"):
        x = rng.randint(1, 100)
        y = rng.randint(1, 100)
        content = (
            f"# Scratch note ({stamp})\n"
            f"def sample_calc(a: int = {x}, b: int = {y}) -> int:\n"
            f"    return (a * 3 + b) - {rng.randint(0, 15)}\n"
        )
        target.write_text(content, encoding="utf-8")
    else:
        line = f"- [{stamp}] working note #{rng.randint(100, 999)}: check flow and clean up loose ends\n"
        with target.open("a", encoding="utf-8") as f:
            f.write(line)


def generate_for_day(
    repo_path: Path,
    day: dt.date,
    author_name: str,
    author_email: str,
    tz: dt.timezone,
    rng: random.Random,
    dry_run: bool,
) -> int:
    count = pick_daily_count(day, rng)
    timestamps = pick_timestamps(day, count, tz, rng)
    created = 0

    for ts in timestamps:
        rel_file, msg = rng.choice(COMMIT_POOL)
        mutate_file(repo_path, rel_file, ts, rng)
        iso_ts = ts.isoformat()

        if dry_run:
            print(f"[dry-run] {iso_ts} | {rel_file} | {msg}")
            created += 1
            continue

        run_git(["add", rel_file], repo_path)
        env = {
            "GIT_AUTHOR_NAME": author_name,
            "GIT_AUTHOR_EMAIL": author_email,
            "GIT_AUTHOR_DATE": iso_ts,
            "GIT_COMMITTER_NAME": author_name,
            "GIT_COMMITTER_EMAIL": author_email,
            "GIT_COMMITTER_DATE": iso_ts,
        }
        # Skip gracefully if nothing actually changed
        status = run_git(["status", "--porcelain"], repo_path, env=env)
        if not status:
            continue

        run_git(["commit", "-m", msg], repo_path, env=env)
        created += 1

    return created


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate realistic daily Git commits.")
    parser.add_argument("--repo", default=DEFAULT_REPO_PATH, help="Path to Git repository")
    parser.add_argument("--days", type=int, default=1, help="Number of days to run (1 = today only, N = last N days)")
    parser.add_argument("--name", default=DEFAULT_AUTHOR_NAME, help="Git author/committer name")
    parser.add_argument("--email", default=DEFAULT_AUTHOR_EMAIL, help="Git author/committer email")
    parser.add_argument("--seed", type=int, default=None, help="Optional RNG seed for reproducible runs")
    parser.add_argument("--no-push", action="store_true", help="Create commits locally without pushing")
    parser.add_argument("--dry-run", action="store_true", help="Preview planned commits without modifying repo")
    args = parser.parse_args()

    repo_path = Path(args.repo).resolve()
    if not (repo_path / ".git").exists():
        raise SystemExit(f"Not a Git repository: {repo_path}")

    rng = random.Random(args.seed)
    today = dt.datetime.now(DEFAULT_TZ_OFFSET).date()
    days_to_process = [today - dt.timedelta(days=offset) for offset in reversed(range(max(1, args.days)))]

    total_commits = 0
    for d in days_to_process:
        total_commits += generate_for_day(
            repo_path=repo_path,
            day=d,
            author_name=args.name,
            author_email=args.email,
            tz=DEFAULT_TZ_OFFSET,
            rng=rng,
            dry_run=args.dry_run,
        )

    print(f"Generated {total_commits} commit(s) across {len(days_to_process)} day(s).")

    if args.dry_run or args.no_push or total_commits == 0:
        return

    branch = run_git(["rev-parse", "--abbrev-ref", "HEAD"], repo_path)
    if branch == "HEAD":
        raise SystemExit("Detached HEAD; checkout a branch before pushing.")

    run_git(["push", "origin", branch], repo_path)
    print(f"Pushed to origin/{branch}.")


if __name__ == "__main__":
    main()
    