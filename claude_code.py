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

import difflib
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
          "with a clear message. Do not push and do not switch branches: the speaker pushes your commits to "
          "GitHub for you right after you finish, so don't tell the user anything wasn't pushed. If the request is unclear or "
          "risky, don't guess: change nothing and say what you need. Your final answer is read out loud: "
          "at most two short sentences, plain words, no markdown, no file paths unless needed.")

_lock = threading.Lock()
_running = threading.Event()
# Nova must read the job back and hear "yes" before it runs. While waiting, nova.py listens for
# the answer without needing the wake word.
pending = {"task": None, "repo": None, "at": 0.0}
CONFIRM_SECONDS = 60
notifications = []   # finished-job messages for the home screen to pop up


def _git(repo: Path, *args, check=True) -> str:
    out = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, timeout=120)
    if check and out.returncode != 0:
        raise RuntimeError(f"git {args[0]} failed: {(out.stderr or out.stdout).strip()[:300]}")
    return out.stdout.strip()


def repos() -> list[str]:
    if not CODE_DIR.is_dir():
        return []
    return sorted(p.name for p in CODE_DIR.iterdir() if (p / ".git").exists())


_FILLER = {"my", "the", "a", "repo", "repository", "project", "called", "named"}
_gh_cache = {"names": [], "at": 0.0}


def _norm(name: str) -> str:
    """'my Achievement Sandbox repo' -> 'achievementsandbox'"""
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in _FILLER]
    return "".join(words)


def _github_repos() -> list[str]:
    """The user's GitHub repo names (cached for 10 minutes)."""
    if shutil.which("gh") and time.time() - _gh_cache["at"] > 600:
        out = subprocess.run(["gh", "repo", "list", "--limit", "300", "--json", "name", "-q", ".[].name"],
                             capture_output=True, text=True, timeout=60)
        if out.returncode == 0:
            _gh_cache.update(names=out.stdout.split(), at=time.time())
    return _gh_cache["names"]


def match_repo(name: str | None) -> dict:
    """Find the repo the user meant, even if they said it loosely or it was misheard.
    Returns {"repo": name, "exact": bool} or {"repo": None, "close": [...], "all": [...]}."""
    names = sorted(set(repos()) | set(_github_repos()), key=str.lower)
    if not name:
        name = DEFAULT_REPO
        if not name:
            if len(names) == 1:
                return {"repo": names[0], "exact": True}
            return {"repo": None, "close": [], "all": names[:30]}
    want = _norm(name)
    by_norm = {_norm(n): n for n in names}
    if want in by_norm:
        return {"repo": by_norm[want], "exact": True}
    contains = [n for k, n in by_norm.items() if want and (want in k or k in want)]
    if len(contains) == 1:
        return {"repo": contains[0], "exact": False}
    close = difflib.get_close_matches(want, list(by_norm), n=3, cutoff=0.6)
    close = [by_norm[c] for c in close] or contains[:3]
    if len(close) == 1 or (close and difflib.SequenceMatcher(None, want, _norm(close[0])).ratio() > 0.85):
        return {"repo": close[0], "exact": False}
    return {"repo": None, "close": close, "all": names[:30]}


def _find_repo(name: str) -> Path:
    """Path to the repo in ~/code, cloning it from GitHub the first time."""
    path = CODE_DIR / name
    if not (path / ".git").exists():
        if not shutil.which("gh"):
            raise RuntimeError(f"{name} isn't on the Pi and gh isn't set up to download it.")
        CODE_DIR.mkdir(parents=True, exist_ok=True)
        subprocess.run(["gh", "repo", "clone", name, str(path)], capture_output=True, timeout=300)
        if not (path / ".git").exists():
            raise RuntimeError(f"Couldn't download {name} from GitHub.")
    return path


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


def _ensure_identity(repo: Path) -> None:
    """Commits need a name and email. If git has none, use the GitHub account's private
    noreply address, so the commits still count on the user's contribution graph."""
    if _git(repo, "config", "user.email", check=False):
        return
    out = subprocess.run(["gh", "api", "user", "--jq", '.login + " " + (.id|tostring)'],
                         capture_output=True, text=True, timeout=30) if shutil.which("gh") else None
    if not out or out.returncode != 0 or len(out.stdout.split()) != 2:
        raise RuntimeError("git doesn't know your name and email yet. Run: git config --global user.name YOURNAME "
                           "and git config --global user.email YOUR_GITHUB_EMAIL")
    login, uid = out.stdout.split()
    subprocess.run(["git", "config", "--global", "user.name", login])
    subprocess.run(["git", "config", "--global", "user.email", f"{uid}+{login}@users.noreply.github.com"])


def _github_url(repo: Path, branch: str) -> str:
    remote = _git(repo, "remote", "get-url", "origin", check=False)
    m = re.search(r"github\.com[:/](.+?)(?:\.git)?$", remote)
    return f"https://github.com/{m.group(1)}/compare/{branch}?expand=1" if m else ""


def _run_job(job: dict, repo: Path) -> None:
    base = None
    try:
        _git(repo, "fetch", "origin")
        _ensure_identity(repo)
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
            n = len(commits.splitlines())
            answer = f"Pushed {n} commit{'s' if n != 1 else ''} to {base} on GitHub. {answer}"
            job.update(status="done", answer=answer, branch=base, commits=commits.splitlines())
        elif commits:
            _git(repo, "push", "-u", "origin", branch)
            answer = f"Pushed to the branch {branch} on GitHub. {answer}"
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
        n = len(job.get("commits") or [])
        if job["status"] == "failed":
            title, body = f"Claude job failed: {job['repo']}", job.get("answer", "")
        elif n:
            where = "main" if job.get("branch") == base else job.get("branch")
            title = f"Pushed {n} commit{'s' if n != 1 else ''} to {job['repo']}"
            body = f"on {where}. {job.get('answer', '')}"
        else:
            title, body = f"Claude finished: {job['repo']}", job.get("answer", "")
        notifications.append({"title": title, "body": body.strip()[:160]})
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
    if continue_previous and not repo:   # "same one as yesterday": the last job's repo
        last = [j for j in _load() if j.get("branch")]
        repo = last[-1]["repo"] if last else None
    found = match_repo(repo)
    if not found["repo"]:
        pending.update(task=task, repo=None, at=time.time())   # so Nova listens for their answer
        return {"repo_not_found": repo, "maybe_you_meant": found["close"], "their_repos": found["all"],
                "say": "Tell the user you couldn't find that repo. If maybe_you_meant has names, ask if they "
                       "meant one of those; otherwise read a few of their_repos. Then try again with the "
                       "exact name they pick."}
    said, repo = repo, found["repo"]
    if not confirmed or not awaiting_confirmation() or pending.get("repo") != repo:
        pending.update(task=task, repo=repo, at=time.time())
        heard = ("" if found["exact"] else
                 f"(The user said '{said}', which isn't an exact repo name; the closest one is {repo}. Say that, "
                 f"e.g. 'I don't see that exact name, but you have {repo}, is that the one?') ")
        return {"needs_confirmation": True, "repo": repo,
                "say": f"{heard}Read this back and ask the user to confirm: Claude will {task}, in {repo}, "
                       f"and push it to GitHub. Only call ask_claude_code again with confirmed=true and "
                       f"repo='{repo}' if they clearly say yes; if they say no or change it, don't."}
    pending.update(task=None, repo=None, at=0.0)
    if not shutil.which("claude"):
        return {"error": "Claude Code isn't installed on the Pi yet."}
    if _running.is_set():
        return {"error": "Claude is still working on the last job. Ask me for its status."}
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
    if job.get("link"):   # only side branches need merging
        info["how_to_merge"] = "The change is on its own branch on GitHub; open the repo to review and merge it."
    return info


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Repos:", repos() or f"none in {CODE_DIR}")
        print(json.dumps(claude_code_status(), indent=2))
        sys.exit()
    first = ask_claude_code(" ".join(sys.argv[1:]))
    print(first)
    if first.get("needs_confirmation"):
        print(ask_claude_code(" ".join(sys.argv[1:]), first["repo"], confirmed=True))
    while _running.is_set():
        time.sleep(2)
    print(json.dumps(claude_code_status(), indent=2))
