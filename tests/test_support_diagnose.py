from pixel.config import Config
from pixel.support import diagnose as diagnose_module
from pixel.support.diagnose import diagnose
from pixel.support.knowledge_base import KnowledgeBase


def _config(tmp_path):
    cfg = Config(data_dir=tmp_path / "data", config_dir=tmp_path / "config")
    return cfg


def test_diagnose_heuristic_no_matches(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cfg = _config(tmp_path)

    result = diagnose("something exploded in the widget-service", cfg)

    assert result.source == "heuristic"
    assert "No matching past incident" in result.summary
    assert "No matching code found" in result.summary


def test_diagnose_surfaces_kb_match(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cfg = _config(tmp_path)

    kb = KnowledgeBase(cfg.support_db_path)
    kb.add("checkout API returning 500 errors", "restarted the payment worker pool")
    kb.close()

    result = diagnose("checkout API is throwing 500 errors again", cfg)

    assert result.source == "heuristic"
    assert len(result.kb_matches) == 1
    assert "restarted the payment worker pool" in result.summary


def test_diagnose_searches_configured_repos(tmp_path, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    cfg = _config(tmp_path)

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "gateway.py").write_text("raise TimeoutError('checkout gateway timeout')\n")
    cfg.support_repos_path.parent.mkdir(parents=True, exist_ok=True)
    cfg.support_repos_path.write_text(str(repo) + "\n")

    result = diagnose("checkout gateway keeps timing out", cfg)

    assert result.code_matches
    assert any("gateway.py" in m["file"] for m in result.code_matches)


def test_diagnose_uses_llm_when_key_present(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(diagnose_module, "_summarize_with_llm",
                         lambda issue, kb, code, key: "AI-generated root cause and fix")
    cfg = _config(tmp_path)

    result = diagnose("checkout API returning 500s", cfg)

    assert result.source == "llm"
    assert result.summary == "AI-generated root cause and fix"


def test_diagnose_falls_back_when_llm_unavailable(tmp_path, monkeypatch):
    # anthropic isn't installed in this environment, so the real
    # _summarize_with_llm should raise and diagnose() should fall back cleanly.
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    cfg = _config(tmp_path)

    result = diagnose("checkout API returning 500s", cfg)

    assert result.source == "heuristic"
