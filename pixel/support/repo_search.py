import os
import re
import shutil
import subprocess
from pathlib import Path

_SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".tox"}
_MAX_FILE_SIZE = 2_000_000
_MAX_RESULTS_PER_REPO = 10


def search_repos(repo_paths: list[str], keywords: list[str],
                  max_results_per_repo: int = _MAX_RESULTS_PER_REPO) -> list[dict]:
    results = []
    for raw_path in repo_paths:
        results.extend(_search_repo(Path(raw_path), keywords, max_results_per_repo))
    return results


def _search_repo(repo_path: Path, keywords: list[str], max_results: int) -> list[dict]:
    if not keywords or not repo_path.is_dir():
        return []
    if shutil.which("rg"):
        results = _search_with_ripgrep(repo_path, keywords, max_results)
        if results is not None:
            return results
    return _search_with_python(repo_path, keywords, max_results)


def _search_with_ripgrep(repo_path: Path, keywords: list[str], max_results: int) -> list[dict] | None:
    pattern = "|".join(re.escape(k) for k in keywords)
    try:
        proc = subprocess.run(
            ["rg", "--line-number", "--no-heading", "-i", "-m", str(max_results), pattern, "."],
            cwd=str(repo_path), capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if proc.returncode not in (0, 1):
        return None

    results = []
    for line in proc.stdout.splitlines():
        fpath, sep1, rest = line.partition(":")
        lineno, sep2, text = rest.partition(":")
        if not sep1 or not sep2:
            continue
        results.append({
            "repo": str(repo_path),
            "file": fpath[2:] if fpath.startswith("./") else fpath,
            "line": int(lineno) if lineno.isdigit() else 0,
            "text": text.strip()[:200],
        })
        if len(results) >= max_results:
            break
    return results


def _search_with_python(repo_path: Path, keywords: list[str], max_results: int) -> list[dict]:
    needles = [kw.lower() for kw in keywords]
    results = []
    for root, dirs, files in os.walk(repo_path):
        dirs[:] = [d for d in dirs if d not in _SKIP_DIRS and not d.startswith(".")]
        for fname in files:
            fpath = Path(root) / fname
            try:
                if fpath.stat().st_size > _MAX_FILE_SIZE:
                    continue
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    for lineno, line in enumerate(f, start=1):
                        low = line.lower()
                        if any(n in low for n in needles):
                            results.append({
                                "repo": str(repo_path),
                                "file": str(fpath.relative_to(repo_path)),
                                "line": lineno,
                                "text": line.strip()[:200],
                            })
                            if len(results) >= max_results:
                                return results
            except (OSError, UnicodeDecodeError):
                continue
    return results
