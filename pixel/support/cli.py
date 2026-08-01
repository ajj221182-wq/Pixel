import datetime
import json
import sys
from pathlib import Path

import click

from pixel.config import load_config
from pixel.support.diagnose import diagnose as run_diagnosis
from pixel.support.knowledge_base import KnowledgeBase
from pixel.support.repos import add_repo, load_repos, remove_repo


@click.group()
def support():
    """Production-support triage: diagnose issues using past incidents and code search."""


@support.command(name="diagnose")
@click.argument("issue", required=False)
@click.option("--file", "issue_file", type=click.Path(exists=True, dir_okay=False),
              help="Read the issue text from a file")
@click.option("--json", "as_json", is_flag=True, help="Output machine-readable JSON")
def diagnose_command(issue, issue_file, as_json):
    """Diagnose a production issue and suggest a fix.

    ISSUE can be free text, a pasted stack trace/log snippet, or ticket text.
    If omitted, reads from --file or stdin.
    """
    if issue_file:
        issue_text = Path(issue_file).read_text()
    elif issue:
        issue_text = issue
    elif not sys.stdin.isatty():
        issue_text = sys.stdin.read()
    else:
        click.echo("Provide an issue as an argument, --file, or via stdin.", err=True)
        sys.exit(2)

    issue_text = issue_text.strip()
    if not issue_text:
        click.echo("Issue text is empty.", err=True)
        sys.exit(2)

    config = load_config()
    result = run_diagnosis(issue_text, config)

    if as_json:
        click.echo(json.dumps({
            "issue": result.issue,
            "keywords": result.keywords,
            "kb_matches": result.kb_matches,
            "code_matches": result.code_matches,
            "summary": result.summary,
            "source": result.source,
        }, indent=2))
        return

    click.echo(result.summary)
    click.echo()
    click.echo(f"[diagnosis source: {result.source}]")


@support.command(name="learn")
@click.argument("issue")
@click.argument("solution")
@click.option("--tags", default="", help="Comma-separated tags")
def learn_command(issue, solution, tags):
    """Record a resolved issue and its solution for future diagnoses."""
    config = load_config()
    kb = KnowledgeBase(config.support_db_path)
    try:
        tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        incident_id = kb.add(issue, solution, tag_list)
    finally:
        kb.close()
    click.echo(f"Recorded incident #{incident_id}.")


@support.command(name="history")
@click.option("--limit", default=20, show_default=True)
def history_command(limit):
    """List recorded incidents."""
    config = load_config()
    kb = KnowledgeBase(config.support_db_path)
    try:
        rows = kb.list_recent(limit)
    finally:
        kb.close()

    if not rows:
        click.echo("No incidents recorded yet. Use `pixel support learn` to add one.")
        return

    for r in rows:
        ts = datetime.datetime.fromtimestamp(r["created_at"]).strftime("%Y-%m-%d %H:%M")
        click.echo(f"#{r['id']} [{ts}] {r['issue'][:80]}")


@support.group(name="repos")
def repos_group():
    """Manage the local repositories searched during diagnosis."""


@repos_group.command(name="add")
@click.argument("path", type=click.Path(exists=True, file_okay=False))
def repos_add_command(path):
    """Add a local repo directory to search during diagnosis."""
    config = load_config()
    resolved = str(Path(path).resolve())
    add_repo(config.support_repos_path, resolved)
    click.echo(f"Added repo: {resolved}")


@repos_group.command(name="remove")
@click.argument("path")
def repos_remove_command(path):
    """Remove a repo from the search list."""
    config = load_config()
    resolved = str(Path(path).resolve())
    remove_repo(config.support_repos_path, resolved)
    click.echo(f"Removed repo: {resolved}")


@repos_group.command(name="list")
def repos_list_command():
    """List configured repos."""
    config = load_config()
    repos = load_repos(config.support_repos_path)
    if not repos:
        click.echo("No repos configured. Use `pixel support repos add <path>`.")
        return
    for r in repos:
        click.echo(r)
