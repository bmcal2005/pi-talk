"""Let Nova hand coding jobs to Claude Code ("Hey Jarvis, ask Claude to ...").

Claude Code runs on the Pi with your Claude Pro login. Your repos live in
~/code (change with NOVA_CODE_DIR). For each job Nova:

  1. finds the repo in ~/code (cloning it from your GitHub the first time)
  2. runs Claude Code on main: it may edit files and commit, nothing else
  3. pushes main to GitHub (a normal push, never forced)
Set NOVA_CODE_DIRECT_REPOS to an empty value (or a list of repo names) to have
other repos use a new nova/... branch instead, for you to review and merge.

Jobs run in the background (they can take a few minutes). Nova chimes when one
finishes; ask "what did Claude do?" to hear the result.

Test it by itself:  python claude_code.py "add a line about Nova to the README"
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

CODE_DIR = Path(os.path.expanduser(os.getenv("NOVA_CODE_DIR", "~/code")))
DEFAULT_REPO = os.getenv("NOVA_CODE_REPO", "")
# Repos where Nova commits straight to main and pushes main (no side branch), e.g. a sandbox repo.
# Comma-separated folder names in ~/code. Every other repo keeps the safe new-branch flow.
# "*" (the default) means every repo. Set NOVA_CODE_DIRECT_REPOS= (empty) to always use side branches.
DIRECT_REPOS = {r.strip().lower() for r in os.getenv("NOVA_CODE_DIRECT_REPOS", "*").split(",") if r.strip()}


def _direct(name: str) -> bool:
    return "*" in DIRECT_REPOS or name.lower() in DIRECT_REPOS
TIMEOUT = int(float(os.getenv("NOVA_CLAUDE_MINUTES", "15")) * 60)
JOBS_FILE = Path(__file__).parent / "data" / "claude_jobs.json"

# Claude may edit files (acceptEdits) and run these git commands, nothing else.
# It cannot push: Nova pushes the new branch itself after Claude is done.
ALLOWED = ["Bash(git add *)", "Bash(git commit *)", "Bash(git status *)", "Bash(git diff *)",
           "Bash(git log *)", "Bash(python3 -m py_compile *)"]
SPOKEN = ("You were asked by voice through a smart speaker. Make the change in this repo and commit it "
          "with a clear message. Do not push and do not switch branches. If the request is unclear or "
          "risky, don't guess: change nothing and say what you need. Your final answer is read out loud: "
          "at most two short sentences, plain words, no markdown, no file paths unless needed.")

_lock = threading.Lock()
_running = threading.Event()
# Nova must read the job back and hear "yes" before it runs. While waiting, nova.py listens for
# the answer without needing the wake word.
pending = {"task": None, "at": 0.0}
CONFIRM_SECONDS = 60


def _git(repo: Path, *args, check=True) -> str:
    out = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=120)
    if check and out.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {(out.stderr or out.stdout).strip()[:300]}")
    return out.stdout.strip()


def repos() -> list[str]:
    if not CODE_DIR.is_dir():
        return []
    return sorted(p.name for p in CODE_DIR.iterdir() if (p / ".git").exists())


def _clone(name: str) -> Path | None:
    """Clone one of the user's GitHub repos into ~/code by (fuzzy) name, using the gh login."""
    if not shutil.which("gh"):
        return None
    out = subprocess.run(["gh", "repo", "list", "--limit", "200", "--json", "name", "-q", ".[].name"],
                         capture_output=True, text=True, timeout=60)
    want = name.lower().replace(" ", "").replace("-", "").replace("_", "")
    for repo in out.stdout.split():
        if want and want in repo.lower().replace("-", "").replace("_", ""):
            CODE_DIR.mkdir(parents=True, exist_ok=True)
            subprocess.run(["gh", "repo", "clone", repo, str(CODE_DIR / repo)], capture_output=True, timeout=300)
            return CODE_DIR / repo if (CODE_DIR / repo / ".git").exists() else None
    return None


def _find_repo(name: str | None) -> Path:
    found = repos()
    if name and not any(name.lower().replace(" ", "").replace("-", "") in r.lower().replace("-", "").replace("_", "")
                        for r in found):
        cloned = _clone(name)
        if cloned:
            return cloned
    if not found:
        raise RuntimeError(f"No repos in {CODE_DIR}, and I couldn't find '{name}' on your GitHub.")
    wanted = (name or DEFAULT_REPO or "").lower().replace(" ", "").replace("-", "")
    if not wanted:
        if len(found) == 1:
            return CODE_DIR / found[0]
        raise RuntimeError(f"Which repo? I have: {', '.join(found)}")
    for r in found:
        if wanted in r.lower().replace("-", "").replace("_", ""):
            return CODE_DIR / r
    raise RuntimeError(f"No repo called {name}. I have: {', '.join(found)}")


def _load() -> list:
    try:
        return json.loads(JOBS_FILE.read_text())
    except (OSError, ValueError):
        return []


def _save_job(job: dict) -> None:
    with _lock:
        jobs = [j for j in _load() if j["id"] != job["id"]] + [job]
        JOBS_FILE.parent.mkdir(exist_ok=True)
        tmp = JOBS_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(jobs[-20:], indent=1))
        tmp.replace(JOBS_FILE)


def _github_url(repo: Path, branch: str) -> str:
    remote = _git(repo, "remote", "get-url", "origin", check=False)
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", remote)
    return f"https://github.com/{m.group(1)}/compare/{branch}?expand=1" if m else ""


def _run_job(job: dict, repo: Path) -> None:
    base = None
    try:
        _git(repo, "fetch", "origin")
        if _git(repo, "status", "--porcelain"):
            raise RuntimeError(f"{repo.name} has unsaved changes on the Pi. Commit or discard them first.")
        base = _git(repo, "symbolic-ref", "--short", "refs/remotes/origin/HEAD", check=False).replace("origin/", "") or "main"
        _git(repo, "checkout", base)
        _git(repo, "pull", "--ff-only")
        branch = job.get("branch")
        direct = _direct(repo.name)
        if direct:   # sandbox repo: work right on main
            branch, base_ref = base, _git(repo, "rev-parse", "HEAD")
        elif branch:   # keep adding to an earlier job's branch
            _git(repo, "checkout", branch)
            _git(repo, "pull", "--ff-only", "origin", branch, check=False)
            base_ref = _git(repo, "rev-parse", "HEAD")
        else:
            words = "-".join(re.findall(r"[a-z0-9]+", job["task"].lower())[:5]) or "change"
            branch = f"nova/{datetime.now():%m%d-%H%M}-{words}"
            _git(repo, "checkout", "-b", branch)
            base_ref = base

        cmd = ["claude", "-p", job["task"], "--output-format", "json",
               "--permission-mode", "acceptEdits", "--permission-prompts", "none",
               "--append-system-prompt", SPOKEN, "--allowedTools", *ALLOWED]
        out = subprocess.run(cmd, cwd=repo, capture_output=True, text=True, timeout=TIMEOUT,
                             stdin=subprocess.DEVNULL)
        try:
            result = json.loads(out.stdout)
            answer, failed = result.get("result", ""), result.get("is_error", False)
        except ValueError:
            answer, failed = (out.stdout or out.stderr).strip()[-400:], True
        if failed:
            raise RuntimeError(f"Claude Code had a problem: {answer[:300]}")

        commits = _git(repo, "log", "--oneline", f"{base_ref}..HEAD")
        _git(repo, "reset", "--hard", "-q")  # drop anything Claude left uncommitted
        if commits and direct:
            _git(repo, "push", "origin", base)   # a normal push: never forced
            job.update(status="done", answer=answer, branch=base, commits=commits.splitlines())
        elif commits:
            _git(repo, "push", "-u", "origin", branch)
            job.update(status="done", answer=answer, branch=branch, commits=commits.splitlines(),
                       link=_github_url(repo, branch))
        elif direct:
            job.update(status="done", answer=answer or "Claude made no changes.", commits=[], branch=base)
        elif base_ref == base:   # new branch with nothing on it: tidy up
            _git(repo, "checkout", base)
            _git(repo, "branch", "-D", branch, check=False)
            job.update(status="done", answer=answer or "Claude made no changes.", commits=[], branch=None)
        else:
            job.update(status="done", answer=answer or "Claude made no changes.", commits=[])
    except subprocess.TimeoutExpired:
        job.update(status="failed", answer=f"Claude Code took longer than {TIMEOUT // 60} minutes, so I stopped it.")
    except Exception as err:
        job.update(status="failed", answer=str(err))
    finally:
        if base:
            _git(repo, "checkout", "-q", base, check=False)
        job["finished"] = time.time()
        _save_job(job)
        _running.clear()
        _chime()


def _chime() -> None:
    try:
        from nova import beep
        beep(660, 0.12)
        beep(990, 0.18)
    except Exception:
        pass


def awaiting_confirmation() -> bool:
    return pending["task"] is not None and time.time() - pending["at"] < CONFIRM_SECONDS


def ask_claude_code(task: str, repo: str | None = None, continue_previous: bool = False,
                    confirmed: bool = False) -> dict:
    """Voice tool: start a Claude Code job in one of the user's repos.
    continue_previous: add to the branch of the last job in that repo instead of starting a new one.
    confirmed: only true after Nova read the job back and the user said yes."""
    if not confirmed or not awaiting_confirmation():
        pending.update(task=task, at=time.time())
        where = repo or ("the same repo as last time" if continue_previous else "your repo")
        return {"needs_confirmation": True,
                "say": f"Read this back and ask the user to confirm: Claude will {task}, in {where}, "
                       f"and push it to GitHub. Only call ask_claude_code again with confirmed=true "
                       f"if they clearly say yes; if they say no or change it, don't."}
    pending.update(task=None, at=0.0)
    if not shutil.which("claude"):
        return {"error": "Claude Code isn't installed on the Pi yet."}
    if _running.is_set():
        return {"error": "Claude is still working on the last job. Ask me for its status."}
    if continue_previous and not repo:   # "same one as yesterday": the last job's repo
        last = [j for j in _load() if j.get("branch")]
        repo = last[-1]["repo"] if last else None
    path = _find_repo(repo)
    job = {"id": int(time.time()), "repo": path.name, "task": task, "status": "working",
           "started": time.time()}
    if continue_previous and not _direct(path.name):
        earlier = [j for j in _load() if j["repo"] == path.name and j.get("branch")]
        if not earlier:
            return {"error": f"There's no earlier Nova branch in {path.name} to add to."}
        job["branch"] = earlier[-1]["branch"]
    _save_job(job)
    _running.set()
    threading.Thread(target=_run_job, args=(job, path), daemon=True).start()
    return {"started": True, "repo": path.name,
            "note": ("Runs in the background and pushes straight to main" if _direct(path.name)
                     else "Runs in the background on a new branch") + "; Nova chimes when it's done."}


def claude_code_status() -> dict:
    """Voice tool: what the latest Claude Code job is doing or did, plus the few before it."""
    jobs = _load()
    if not jobs:
        return {"status": "no jobs yet", "repos": repos()}
    job = jobs[-1]
    info = {k: job.get(k) for k in ("repo", "task", "status", "answer", "branch", "commits")}
    info["earlier_jobs"] = [{"when": datetime.fromtimestamp(j["started"]).strftime("%a %b %d %I:%M %p"),
                             "repo": j["repo"], "task": j["task"][:120], "branch": j.get("branch")}
                            for j in jobs[-6:-1]]
    if job["status"] == "working":
        info["minutes_so_far"] = round((time.time() - job["started"]) / 60, 1)
    if job.get("branch"):
        info["how_to_merge"] = "The change is on its own branch on GitHub; open the repo to review and merge it."
    return info


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Repos:", repos() or f"none in {CODE_DIR}")
        print(json.dumps(claude_code_status(), indent=2))
        sys.exit()
    print(ask_claude_code(" ".join(sys.argv[1:])))
    while _running.is_set():
        time.sleep(2)
    print(json.dumps(claude_code_status(), indent=2))
