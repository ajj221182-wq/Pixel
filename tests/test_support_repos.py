from pixel.support.repos import add_repo, load_repos, remove_repo


def test_load_repos_missing_file(tmp_path):
    assert load_repos(tmp_path / "support_repos.txt") == []


def test_add_repo_persists(tmp_path):
    repos_path = tmp_path / "support_repos.txt"
    add_repo(repos_path, "/srv/service-a")
    add_repo(repos_path, "/srv/service-b")
    assert load_repos(repos_path) == ["/srv/service-a", "/srv/service-b"]


def test_add_repo_is_idempotent(tmp_path):
    repos_path = tmp_path / "support_repos.txt"
    add_repo(repos_path, "/srv/service-a")
    add_repo(repos_path, "/srv/service-a")
    assert load_repos(repos_path) == ["/srv/service-a"]


def test_remove_repo(tmp_path):
    repos_path = tmp_path / "support_repos.txt"
    add_repo(repos_path, "/srv/service-a")
    add_repo(repos_path, "/srv/service-b")
    remove_repo(repos_path, "/srv/service-a")
    assert load_repos(repos_path) == ["/srv/service-b"]
