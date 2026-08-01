import datetime
import subprocess
import sys

import click

from pixel.config import load_config
from pixel.daemon import Daemon
from pixel.support.cli import support


@click.group()
def main():
    """Pixel — computer activity monitor and reporter."""


main.add_command(support)


@main.command()
@click.option("--no-daemon", is_flag=True, help="Run in foreground (for debugging)")
@click.option("--config", "config_path", default=None, help="Path to pixel.toml")
def start(no_daemon, config_path):
    """Start the Pixel monitoring daemon."""
    config = load_config()
    Daemon(config).start(foreground=no_daemon)


@main.command()
@click.option("--timeout", default=10, show_default=True, help="Seconds to wait for clean exit")
def stop(timeout):
    """Stop the Pixel daemon."""
    config = load_config()
    Daemon(config).stop(timeout=timeout)


@main.command()
def status():
    """Show daemon status."""
    config = load_config()
    running = Daemon(config).status()
    sys.exit(0 if running else 1)


@main.command()
@click.option("--date", "report_date", default=None,
              help="Date to report (YYYY-MM-DD, default: today)")
@click.option("--open", "open_browser", is_flag=True, help="Open report in browser after generating")
@click.option("--output", "output_path", default=None, help="Custom output path for the HTML file")
def report(report_date, open_browser, output_path):
    """Generate an HTML activity report."""
    from pathlib import Path
    from pixel.reports.generator import generate_report

    config = load_config()

    if report_date:
        try:
            d = datetime.date.fromisoformat(report_date)
        except ValueError:
            click.echo("Invalid date format. Use YYYY-MM-DD.", err=True)
            sys.exit(2)
    else:
        d = datetime.date.today()

    out = Path(output_path) if output_path else None

    try:
        path = generate_report(d, config, output_path=out)
        click.echo(f"Report saved: {path}")
        if open_browser:
            subprocess.run(["xdg-open", str(path)], check=False)
    except FileNotFoundError as e:
        click.echo(f"Error: {e}", err=True)
        sys.exit(1)


@main.command()
@click.option("--show", is_flag=True, help="Print current configuration")
@click.option("--edit", is_flag=True, help="Open config file in $EDITOR")
def config(show, edit):
    """View or edit Pixel configuration."""
    import os
    from dataclasses import fields, asdict

    cfg = load_config()

    if show or (not show and not edit):
        for f in fields(cfg):
            if f.init:
                click.echo(f"  {f.name} = {getattr(cfg, f.name)}")

    if edit:
        editor = os.environ.get("EDITOR", "nano")
        cfg.config_dir.mkdir(parents=True, exist_ok=True)
        toml_path = cfg.config_dir / "pixel.toml"
        if not toml_path.exists():
            toml_path.write_text("# Pixel configuration\n# Uncomment and edit values below\n\n"
                                  "# window_poll_interval = 1.0\n"
                                  "# screenshot_interval = 300.0\n"
                                  "# eod_report_time = \"23:00\"\n")
        subprocess.run([editor, str(toml_path)])


@main.command()
@click.option("--before", "before_date", default=None, help="Delete data before YYYY-MM-DD")
@click.option("--screenshots", is_flag=True, help="Delete old screenshots")
@click.option("--reports", is_flag=True, help="Delete old reports")
@click.option("--yes", is_flag=True, help="Skip confirmation prompt")
def clean(before_date, screenshots, reports, yes):
    """Remove old screenshots and reports."""
    import shutil
    from pathlib import Path

    cfg = load_config()

    if before_date:
        try:
            cutoff = datetime.date.fromisoformat(before_date)
        except ValueError:
            click.echo("Invalid date format. Use YYYY-MM-DD.", err=True)
            sys.exit(2)
    else:
        cutoff = datetime.date.today() - datetime.timedelta(days=30)

    targets = []
    if screenshots and cfg.screenshots_dir.exists():
        for d in cfg.screenshots_dir.iterdir():
            if d.is_dir():
                try:
                    dir_date = datetime.date.fromisoformat(d.name)
                    if dir_date < cutoff:
                        targets.append(d)
                except ValueError:
                    pass

    if reports and cfg.reports_dir.exists():
        for f in cfg.reports_dir.glob("report_*.html"):
            try:
                date_str = f.stem.replace("report_", "")
                file_date = datetime.date.fromisoformat(date_str)
                if file_date < cutoff:
                    targets.append(f)
            except ValueError:
                pass

    if not targets:
        click.echo("Nothing to clean.")
        return

    click.echo(f"Will delete {len(targets)} item(s) before {cutoff}:")
    for t in targets:
        click.echo(f"  {t}")

    if not yes:
        click.confirm("Proceed?", abort=True)

    for t in targets:
        if t.is_dir():
            shutil.rmtree(t)
        else:
            t.unlink()
    click.echo(f"Deleted {len(targets)} item(s).")


if __name__ == "__main__":
    main()
