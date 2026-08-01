from pathlib import Path


def load_repos(repos_path: Path) -> list[str]:
    if not repos_path.exists():
        return []
    lines = [line.strip() for line in repos_path.read_text().splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def add_repo(repos_path: Path, path: str) -> list[str]:
    repos = load_repos(repos_path)
    if path not in repos:
        repos.append(path)
        _save(repos_path, repos)
    return repos


def remove_repo(repos_path: Path, path: str) -> list[str]:
    repos = [r for r in load_repos(repos_path) if r != path]
    _save(repos_path, repos)
    return repos


def _save(repos_path: Path, repos: list[str]):
    repos_path.parent.mkdir(parents=True, exist_ok=True)
    text = "\n".join(repos)
    repos_path.write_text(text + "\n" if text else "")
