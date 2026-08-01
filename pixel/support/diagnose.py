import os
from dataclasses import dataclass, field

from pixel.support.keywords import extract_keywords
from pixel.support.knowledge_base import KnowledgeBase
from pixel.support.repo_search import search_repos
from pixel.support.repos import load_repos

_LLM_MODEL = "claude-sonnet-5"


@dataclass
class Diagnosis:
    issue: str
    keywords: list[str]
    kb_matches: list[dict] = field(default_factory=list)
    code_matches: list[dict] = field(default_factory=list)
    summary: str = ""
    source: str = "heuristic"  # "llm" or "heuristic"


def diagnose(issue_text: str, config) -> Diagnosis:
    """Given a free-form issue description (error text, log snippet, ticket
    body — anything), search the local incident history and any configured
    repos for relevant context, then produce a diagnosis and suggested fix."""
    keywords = extract_keywords(issue_text)

    kb = KnowledgeBase(config.support_db_path)
    try:
        kb_matches = kb.search(issue_text, limit=5)
    finally:
        kb.close()

    repo_paths = load_repos(config.support_repos_path)
    code_matches = search_repos(repo_paths, keywords)

    summary, source = _summarize(issue_text, kb_matches, code_matches)

    return Diagnosis(
        issue=issue_text,
        keywords=keywords,
        kb_matches=kb_matches,
        code_matches=code_matches,
        summary=summary,
        source=source,
    )


def _summarize(issue_text: str, kb_matches: list[dict], code_matches: list[dict]) -> tuple[str, str]:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if api_key:
        try:
            return _summarize_with_llm(issue_text, kb_matches, code_matches, api_key), "llm"
        except Exception:
            pass  # fall through to the heuristic summary
    return _summarize_heuristic(kb_matches, code_matches), "heuristic"


def _summarize_with_llm(issue_text: str, kb_matches: list[dict], code_matches: list[dict],
                         api_key: str) -> str:
    import anthropic

    context_parts = []
    if kb_matches:
        history = "\n".join(
            f"- Issue: {m['issue']}\n  Resolution: {m['solution']}" for m in kb_matches
        )
        context_parts.append(f"Similar past incidents:\n{history}")
    if code_matches:
        locations = "\n".join(
            f"- {m['repo']}/{m['file']}:{m['line']}: {m['text']}" for m in code_matches
        )
        context_parts.append(f"Relevant code locations found:\n{locations}")
    context = "\n\n".join(context_parts) if context_parts else "No matching history or code found."

    prompt = (
        "You are a production support assistant. Given the issue report and the "
        "context below (past incidents and matching code locations), diagnose the "
        "likely root cause and propose a concrete fix or next diagnostic step. "
        "Be concise and actionable.\n\n"
        f"Issue:\n{issue_text}\n\nContext:\n{context}"
    )

    client = anthropic.Anthropic(api_key=api_key)
    response = client.messages.create(
        model=_LLM_MODEL,
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(block.text for block in response.content if hasattr(block, "text")).strip()


def _summarize_heuristic(kb_matches: list[dict], code_matches: list[dict]) -> str:
    lines = []
    if kb_matches:
        best = kb_matches[0]
        lines.append(f'Closest known incident: "{best["issue"]}"')
        lines.append(f"Previous resolution: {best['solution']}")
        if len(kb_matches) > 1:
            lines.append(f"({len(kb_matches) - 1} other similar incident(s) found — see `pixel support history`)")
    else:
        lines.append("No matching past incident found in the knowledge base.")

    lines.append("")
    if code_matches:
        lines.append(f"Found {len(code_matches)} matching code location(s):")
        for m in code_matches[:5]:
            lines.append(f"  - {m['repo']}/{m['file']}:{m['line']}: {m['text']}")
    else:
        lines.append("No matching code found in configured repos.")

    lines.append("")
    lines.append(
        "Tip: set ANTHROPIC_API_KEY for an AI-generated root-cause analysis, and run "
        "`pixel support learn` once resolved to improve future diagnoses."
    )
    return "\n".join(lines)
