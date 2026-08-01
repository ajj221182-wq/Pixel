from pixel.support.repo_search import _search_with_python, search_repos


def _make_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "payments.py").write_text(
        "def charge(order):\n"
        "    raise ConnectionTimeoutError('checkout gateway timeout')\n"
    )
    (repo / "src" / "unrelated.py").write_text("def add(a, b):\n    return a + b\n")
    (repo / ".git").mkdir()
    (repo / ".git" / "ignored.py").write_text("ConnectionTimeoutError should not be found here")
    return repo


def test_search_with_python_finds_match(tmp_path):
    repo = _make_repo(tmp_path)
    results = _search_with_python(repo, ["connectiontimeouterror"], max_results=10)
    assert any("payments.py" in r["file"] for r in results)
    assert all(".git" not in r["file"] for r in results)


def test_search_with_python_no_keywords(tmp_path):
    repo = _make_repo(tmp_path)
    assert _search_with_python(repo, [], max_results=10) == []


def test_search_repos_across_multiple_paths(tmp_path):
    repo1 = _make_repo(tmp_path / "one")
    repo2_dir = tmp_path / "two" / "repo"
    repo2_dir.mkdir(parents=True)
    (repo2_dir / "notes.txt").write_text("timeout gateway checkout issue reproduced\n")

    results = search_repos([str(repo1), str(repo2_dir)], ["checkout"])
    repos_hit = {r["repo"] for r in results}
    assert str(repo1) in repos_hit
    assert str(repo2_dir) in repos_hit


def test_search_repos_missing_path_is_skipped(tmp_path):
    results = search_repos([str(tmp_path / "does-not-exist")], ["anything"])
    assert results == []
