"""Interactive terminal menu for AGA 2.0 using Rich."""

from typing import Optional
import click
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Confirm, Prompt
from rich.table import Table

from aga.core.ai_engine import AIEngine
from aga.core.git_service import check_git_installed, clone_repository, pull_latest
from aga.core.github_client import GitHubClient
from aga.modules.analyzer import RepoAnalyzer
from aga.modules.readme_gen import ReadmeGenerator
from aga.utils.credentials import (
    CredentialError,
    GITHUB_TOKEN_KEY,
    GROQ_API_KEY_KEY,
    delete_github_token,
    delete_groq_api_key,
    get_credential_source,
    get_github_token,
    get_groq_api_key,
    save_github_token,
    save_groq_api_key,
)

console = Console()

MENU_OPTIONS = [
    ("1", "Authenticate with GitHub"),
    ("2", "List my repositories"),
    ("3", "Create a repository"),
    ("4", "Clone a repository"),
    ("5", "Push a local project"),
    ("6", "Pull latest changes"),
    ("7", "Analyze a repository"),
    ("8", "Generate README"),
    ("9", "Launch AGA Web Application"),
    ("0", "Exit"),
]


def _render_menu() -> None:
    """Display the AGA 2.0 interactive dashboard."""
    gh_src = get_credential_source("GITHUB_TOKEN", GITHUB_TOKEN_KEY)
    groq_src = get_credential_source("GROQ_API_KEY", GROQ_API_KEY_KEY)

    lines = [
        "[bold cyan]AGA — AI GITHUB ASSISTANT[/bold cyan]",
        "[dim]Version 2.0[/dim]",
        "",
    ]
    for key, label in MENU_OPTIONS:
        lines.append(f"  [bold yellow]{key}.[/bold yellow] {label}")

    lines.append("")
    lines.append(
        f"[dim]Credentials: GitHub=[/dim][bold]{gh_src}[/bold]"
        f"[dim] | Groq=[/dim][bold]{groq_src}[/bold]"
    )

    console.print(Panel("\n".join(lines), border_style="cyan", padding=(1, 2)))


def _require_github_token() -> Optional[str]:
    """Retrieve GitHub token from env/keyring or prompt the user safely."""
    token = get_github_token()
    if token:
        return token
    entered = Prompt.ask("Enter GitHub Personal Access Token", password=True).strip()
    return entered or None


def _require_groq_key() -> Optional[str]:
    """Retrieve Groq API key from env/keyring or prompt the user safely."""
    key = get_groq_api_key()
    if key:
        return key
    entered = Prompt.ask("Enter Groq API Key", password=True).strip()
    return entered or None


def _handle_authenticate() -> None:
    """Authenticate with GitHub and optionally manage OS keyring credentials."""
    gh_src = get_credential_source("GITHUB_TOKEN", GITHUB_TOKEN_KEY)
    groq_src = get_credential_source("GROQ_API_KEY", GROQ_API_KEY_KEY)
    console.print(f"\n[bold]Current credential sources:[/bold] GitHub={gh_src}, Groq={groq_src}")

    action = Prompt.ask(
        "Choose action",
        choices=["save", "clear", "back"],
        default="save",
    )
    if action == "back":
        return

    if action == "clear":
        try:
            gh_deleted = delete_github_token()
            groq_deleted = delete_groq_api_key()
            if gh_deleted or groq_deleted:
                console.print("[green]Stored keyring credentials removed.[/green]")
            else:
                console.print("[yellow]No credentials were stored in the OS keyring.[/yellow]")
        except CredentialError as exc:
            console.print(f"[red]Error:[/red] {exc}")
        return

    token = Prompt.ask("GitHub Personal Access Token", password=True).strip()
    if not token:
        console.print("[yellow]No token entered. Cancelled.[/yellow]")
        return

    try:
        client = GitHubClient(token)
        username = getattr(client.user, "login", "authenticated user")
        console.print(f"[green]Authenticated as:[/green] [bold]{username}[/bold]")
    except Exception as exc:
        console.print(f"[red]GitHub authentication failed:[/red] {exc}")
        return

    if Confirm.ask("Save GitHub token securely in OS keyring?", default=True):
        try:
            save_github_token(token)
            console.print("[green]GitHub token saved to OS keyring.[/green]")
        except CredentialError as exc:
            console.print(f"[red]Warning:[/red] {exc}")

    if Confirm.ask("Also save a Groq API key in OS keyring?", default=False):
        groq_key = Prompt.ask("Groq API Key", password=True).strip()
        if groq_key:
            try:
                save_groq_api_key(groq_key)
                console.print("[green]Groq API key saved to OS keyring.[/green]")
            except CredentialError as exc:
                console.print(f"[red]Warning:[/red] {exc}")


def _handle_list_repos() -> None:
    """List repositories for the authenticated GitHub user."""
    token = _require_github_token()
    if not token:
        console.print("[yellow]GitHub token is required.[/yellow]")
        return

    client = GitHubClient(token)
    repos = client.list_repositories()
    if not repos:
        console.print("[yellow]No repositories found.[/yellow]")
        return

    table = Table(title="Your GitHub Repositories", border_style="cyan")
    table.add_column("Full Name", style="bold")
    table.add_column("Visibility")
    table.add_column("Stars", justify="right")
    table.add_column("Updated")

    for repo in repos:
        visibility = "Private" if repo.private else "Public"
        updated = repo.updated_at.strftime("%Y-%m-%d") if repo.updated_at else "Unknown"
        table.add_row(repo.full_name, visibility, str(repo.stargazers_count or 0), updated)

    console.print(table)


def _handle_create_repo() -> None:
    """Create a new GitHub repository."""
    token = _require_github_token()
    if not token:
        console.print("[yellow]GitHub token is required.[/yellow]")
        return

    name = Prompt.ask("Repository name").strip()
    if not name:
        console.print("[yellow]Repository name cannot be empty.[/yellow]")
        return

    description = Prompt.ask("Description", default="")
    public = Confirm.ask("Make repository public?", default=False)

    client = GitHubClient(token)
    repo = client.create_repository(name, description, private=not public)
    console.print(f"[green]Repository created:[/green] {repo.html_url}")


def _handle_analyze() -> None:
    """Analyze a GitHub repository using RepoAnalyzer."""
    url = Prompt.ask("GitHub repository URL or owner/repo").strip()
    if not url:
        console.print("[yellow]Repository identifier cannot be empty.[/yellow]")
        return

    token = _require_github_token()
    groq_key = _require_groq_key()
    if not token or not groq_key:
        console.print("[yellow]Both GitHub token and Groq API key are required.[/yellow]")
        return

    client = GitHubClient(token)
    ai = AIEngine(groq_key)
    analyzer = RepoAnalyzer(client, ai)
    console.print(f"[cyan]Analyzing {url}...[/cyan]")
    result = analyzer.analyze(url)

    table = Table(title=f"Health Scores: {result['name']}", border_style="green")
    table.add_column("Category", style="bold")
    table.add_column("Score", justify="right")
    for category, score in result["scores"].items():
        table.add_row(category.capitalize(), f"{score}/100")

    console.print(table)
    console.print(Panel(result["report"], title="AI Architectural Report", border_style="cyan"))


def _handle_generate_readme() -> None:
    """Generate a README using ReadmeGenerator."""
    groq_key = _require_groq_key()
    if not groq_key:
        console.print("[yellow]Groq API key is required.[/yellow]")
        return

    summary = Prompt.ask("Project summary or structure").strip()
    if not summary:
        console.print("[yellow]Project summary cannot be empty.[/yellow]")
        return

    style = Prompt.ask(
        "README style",
        choices=list(ReadmeGenerator.STYLES.keys()),
        default="professional",
    )

    ai = AIEngine(groq_key)
    generator = ReadmeGenerator(ai)
    markdown = generator.generate(summary, style=style)
    console.print(Panel(markdown, title=f"Generated README ({style})", border_style="green"))


def _handle_launch(ctx: click.Context) -> None:
    """Launch the AGA web application (FastAPI + React) via the launch command."""
    from cli.main import launch

    port_str = Prompt.ask("Port", default="7860").strip()
    try:
        port = int(port_str)
    except ValueError:
        console.print("[yellow]Invalid port number; using default 7860.[/yellow]")
        port = 7860

    ctx.invoke(launch, host="127.0.0.1", port=port)


def _handle_clone() -> None:
    """Clone a public or private repository using system Git."""
    git_check = check_git_installed()
    if not git_check.success:
        console.print(f"[red]Error:[/red] {git_check.message}")
        return

    repo_url = Prompt.ask("Repository URL or owner/repo").strip()
    if not repo_url:
        console.print("[yellow]Repository URL cannot be empty.[/yellow]")
        return

    destination = Prompt.ask("Destination folder (leave blank for default)", default="").strip()
    token = get_github_token()

    console.print(f"[cyan]Cloning {repo_url}...[/cyan]")
    result = clone_repository(repo_url, destination=destination or None, token=token)
    if result.success:
        console.print(f"[green]{result.message}[/green]")
    else:
        console.print(f"[red]Clone failed:[/red] {result.message}")


def _handle_pull() -> None:
    """Pull latest changes safely for a local Git repository."""
    git_check = check_git_installed()
    if not git_check.success:
        console.print(f"[red]Error:[/red] {git_check.message}")
        return

    repo_path = Prompt.ask("Local repository path", default=".").strip() or "."
    token = get_github_token()

    console.print(f"[cyan]Pulling latest changes in {repo_path}...[/cyan]")
    result = pull_latest(repo_path, token=token)
    if result.success:
        branch = result.data.get("branch", "current")
        console.print(f"[green]Branch '{branch}':[/green] {result.message}")
    else:
        console.print(f"[red]Pull failed:[/red] {result.message}")


def _handle_push(ctx: click.Context) -> None:
    """Run local project Git push or API file push."""
    from cli.main import push, push_local

    mode = Prompt.ask(
        "Push method",
        choices=["git", "api"],
        default="git",
    )
    if mode == "git":
        project_path = Prompt.ask("Local project path", default=".").strip() or "."
        ctx.invoke(push_local, project_path=project_path)
    else:
        ctx.invoke(push)


def run_interactive_menu(ctx: click.Context) -> None:
    """Run the AGA 2.0 interactive terminal menu loop."""
    while True:
        _render_menu()
        try:
            choice = Prompt.ask("Select an option", default="0").strip()
        except (KeyboardInterrupt, EOFError):
            console.print("\n[cyan]Goodbye![/cyan]")
            return

        if choice == "0":
            console.print("[cyan]Goodbye![/cyan]")
            return

        try:
            if choice == "1":
                _handle_authenticate()
            elif choice == "2":
                _handle_list_repos()
            elif choice == "3":
                _handle_create_repo()
            elif choice == "4":
                _handle_clone()
            elif choice == "5":
                _handle_push(ctx)
            elif choice == "6":
                _handle_pull()
            elif choice == "7":
                _handle_analyze()
            elif choice == "8":
                _handle_generate_readme()
            elif choice == "9":
                _handle_launch(ctx)
            else:
                console.print(
                    f"[red]Invalid choice '{choice}'.[/red] Please select a number from 0 to 9."
                )
        except (KeyboardInterrupt, EOFError, click.Abort):
            console.print("\n[yellow]Operation cancelled. Returning to menu...[/yellow]")
        except Exception as exc:
            console.print(f"[red]Error:[/red] {exc}")
