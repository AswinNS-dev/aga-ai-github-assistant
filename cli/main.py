import os
import socket
import webbrowser
import click
from dotenv import load_dotenv
from aga.core.github_client import GitHubClient
from aga.core.ai_engine import AIEngine
from aga.core.git_service import (
    check_git_installed,
    clone_repository,
    commit_changes,
    configure_remote,
    get_remotes,
    get_status,
    init_repo,
    is_git_repo,
    pull_latest,
    push_changes,
    scan_safe_project_files,
    stage_files,
)
from aga.modules.analyzer import RepoAnalyzer
from aga.utils.credentials import get_github_token, get_groq_api_key

load_dotenv()

SKIP_DIRS = {".git", "__pycache__", "node_modules", "venv", ".venv", ".DS_Store", "build", "dist"}
SKIP_FILES = {".env", ".pyc", ".DS_Store"}


def collect_files(base_path: str):
    """Recursively collect all files, skipping junk/secret files."""
    file_map = {}
    base_path = os.path.abspath(base_path)

    for root, dirs, files in os.walk(base_path):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for file in files:
            if any(file.endswith(s) or file == s for s in SKIP_FILES):
                continue
            local_path = os.path.join(root, file)
            repo_path = os.path.relpath(local_path, base_path).replace("\\", "/")
            file_map[repo_path] = local_path

    return file_map


def read_file(path: str):
    """Read file content as text or fallback to binary bytes."""
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        with open(path, "rb") as f:
            return f.read()


def push_files(client: GitHubClient, repo_name: str, file_map: dict, commit_message: str, branch: str, repo_prefix: str = ""):
    repo = client.get_repo_details(repo_name)
    target_branch = branch if branch and branch.strip() else (repo.default_branch or "main")
    pushed, failed = [], []

    for repo_path, local_path in file_map.items():
        if repo_prefix and repo_prefix.strip("/"):
            full_repo_path = f"{repo_prefix.strip('/')}/{repo_path}"
        else:
            full_repo_path = repo_path

        content = read_file(local_path)
        try:
            try:
                existing = repo.get_contents(full_repo_path, ref=target_branch)
                repo.update_file(full_repo_path, commit_message, content, existing.sha, branch=target_branch)
            except Exception:
                repo.create_file(full_repo_path, commit_message, content, branch=target_branch)
            pushed.append(full_repo_path)
            click.echo(f"  + {full_repo_path}")
        except Exception as e:
            failed.append(full_repo_path)
            click.echo(f"  x {full_repo_path} - {str(e)}")

    return pushed, failed


@click.group(invoke_without_command=True)
@click.pass_context
def cli(ctx: click.Context):
    """AGA - AI GitHub Assistant CLI Tool"""
    if ctx.invoked_subcommand is None:
        from cli.interactive import run_interactive_menu

        run_interactive_menu(ctx)


@cli.command()
def push():
    """Push a file or folder to GitHub with an AI-generated commit message."""
    click.echo("=== AGA Push ===")

    token = get_github_token() or click.prompt("GitHub Token", hide_input=True)
    groq_key = get_groq_api_key() or click.prompt("Groq API Key", hide_input=True)
    mode = click.prompt("Create new repo or push to existing?", type=click.Choice(["new", "existing"]), default="existing")

    try:
        client = GitHubClient(token)
        ai = AIEngine(groq_key)
    except Exception as e:
        raise click.ClickException(f"Authentication failed: {e}")

    if mode == "new":
        repo_name = click.prompt("New repo name (e.g. my-project)")
        desc = click.prompt("Description", default="")
        private = click.confirm("Private repo?", default=True)
        try:
            repo = client.create_repository(repo_name, desc, private)
            full_name = repo.full_name
            click.echo(f"Created: {repo.html_url}")
        except Exception as e:
            raise click.ClickException(f"Failed to create repository: {e}")
    else:
        full_name = click.prompt("Repo name (username/repo)")

    branch = click.prompt("Branch (leave blank for default branch)", default="")
    push_type = click.prompt("Push single file or entire folder?", type=click.Choice(["file", "folder"]), default="folder")

    if push_type == "file":
        file_path = click.prompt("Local file path")
        if not os.path.exists(file_path):
            raise click.ClickException(f"Local file does not exist: {file_path}")
        file_map = {os.path.basename(file_path): os.path.abspath(file_path)}
    else:
        folder_path = click.prompt("Local folder path (press Enter for current directory)", default=".")
        if not os.path.isdir(folder_path):
            raise click.ClickException(f"Directory does not exist: {folder_path}")
        file_map = collect_files(folder_path)
        click.echo(f"Found {len(file_map)} files to push...")

    if not file_map:
        click.echo("No files found to push.")
        return

    repo_prefix = click.prompt(
        "Target folder in repo (press Enter to push to repo root)",
        default=""
    )
    if repo_prefix:
        click.echo(f"Files will be placed under: {repo_prefix.strip('/')}/")
    else:
        click.echo("Files will be placed at the repo root.")

    sample = ", ".join(list(file_map.keys())[:10])
    commit_msg = ai.generate_commit_message(f"Files: {sample}")
    click.echo(f"\nAI Commit Message: {commit_msg}")

    if not click.confirm("Proceed with push?"):
        click.echo("Aborted.")
        return

    click.echo("\nPushing...")
    pushed, failed = push_files(client, full_name, file_map, commit_msg, branch, repo_prefix)
    click.echo(f"\nDone! {len(pushed)} pushed, {len(failed)} failed.")
    if failed:
        raise click.ClickException(f"{len(failed)} files failed to push.")


@cli.command()
@click.argument("name")
@click.option("--description", default="Created via AGA CLI", help="Repo description")
@click.option("--public", is_flag=True, help="Make repository public")
def create_repo(name: str, description: str, public: bool):
    """Create a new GitHub repository."""
    token = get_github_token()
    if not token:
        raise click.ClickException("GITHUB_TOKEN not found in environment or .env file.")
    try:
        client = GitHubClient(token)
        repo = client.create_repository(name, description, private=not public)
        click.echo(f"Repository created: {repo.html_url}")
    except Exception as e:
        raise click.ClickException(f"Failed to create repository: {e}")


@cli.command()
@click.argument("url")
def analyze(url: str):
    """Deeply analyze a GitHub repository."""
    token = get_github_token()
    groq_key = get_groq_api_key()
    if not token:
        raise click.ClickException("GITHUB_TOKEN not found in environment or .env file.")
    if not groq_key:
        raise click.ClickException("GROQ_API_KEY not found in environment or .env file.")
    try:
        client = GitHubClient(token)
        ai = AIEngine(groq_key)
        analyzer = RepoAnalyzer(client, ai)
        click.echo(f"Analyzing {url}...")
        result = analyzer.analyze(url)
        click.echo("\n--- Health Scores ---")
        for category, score in result["scores"].items():
            click.echo(f"{category.capitalize()}: {score}/100")
        click.echo("\n--- AI Analysis Summary ---")
        report_preview = result["report"][:500]
        click.echo(report_preview + ("..." if len(result["report"]) > 500 else ""))
    except Exception as e:
        raise click.ClickException(f"Analysis failed: {e}")


def get_browser_url(host: str, port: int) -> str:
    """Return a browser-accessible URL for the given bind host and port."""
    browser_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    return f"http://{browser_host}:{port}"


def _is_port_available(host: str, port: int) -> bool:
    """Return True if the TCP port can be bound on host."""
    bind_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind((bind_host, port))
            return True
        except OSError:
            return False


@cli.command()
@click.option("--host", default="127.0.0.1", help="Host to bind the web application on")
@click.option("--port", default=7860, type=int, help="Port to run the web application on")
def launch(host: str, port: int):
    """Launch the AGA web application (FastAPI + React)."""
    import uvicorn
    from backend.main import FRONTEND_DIST_DIR, app

    index_file = FRONTEND_DIST_DIR / "index.html"
    if not index_file.is_file():
        raise click.ClickException(
            "Frontend production build not found at 'frontend/dist/index.html'. "
            "Run 'npm run build' inside 'frontend/' first."
        )

    if not _is_port_available(host, port):
        raise click.ClickException(
            f"Port {port} is already in use. Try a different port with: aga launch --port <PORT>"
        )

    browser_url = get_browser_url(host, port)
    click.echo(f"Launching AGA Web Application at {browser_url}")
    click.echo("Press Ctrl+C to stop the server.")
    webbrowser.open(browser_url)

    try:
        uvicorn.run(app, host=host, port=port)
    except KeyboardInterrupt:
        click.echo("\nServer stopped.")


@cli.command()
@click.argument("repository_url")
@click.argument("destination", required=False, default=None)
def clone(repository_url: str, destination: str):
    """Clone a public or private GitHub repository using system Git."""
    git_check = check_git_installed()
    if not git_check.success:
        raise click.ClickException(git_check.message)

    token = get_github_token()
    click.echo(f"Cloning {repository_url}...")
    result = clone_repository(repository_url, destination=destination, token=token)
    if not result.success:
        raise click.ClickException(result.message)
    click.echo(result.message)


@cli.command()
@click.argument("repository_path", required=False, default=".")
@click.option("--remote", default="origin", help="Remote name to pull from")
@click.option("--branch", default=None, help="Specific branch to pull")
def pull(repository_path: str, remote: str, branch: str):
    """Pull latest changes safely for a local Git repository."""
    git_check = check_git_installed()
    if not git_check.success:
        raise click.ClickException(git_check.message)

    token = get_github_token()
    result = pull_latest(repository_path, remote=remote, branch=branch, token=token)
    if not result.success:
        raise click.ClickException(result.message)

    active_branch = result.data.get("branch", "current")
    click.echo(f"Branch '{active_branch}': {result.message}")


@cli.command("push-local")
@click.argument("project_path", required=False, default=".")
def push_local(project_path: str):
    """Safely initialize, commit, and push a complete local project using system Git."""
    git_check = check_git_installed()
    if not git_check.success:
        raise click.ClickException(git_check.message)

    abs_path = os.path.abspath(project_path or ".")
    if not os.path.isdir(abs_path):
        raise click.ClickException(f"Directory does not exist: {project_path}")

    scan = scan_safe_project_files(abs_path)
    if scan["excluded_secrets"]:
        click.echo(f"Excluded {len(scan['excluded_secrets'])} sensitive file(s) (e.g. .env, keys, secrets).")
    if scan["large_files"]:
        click.echo("Warning: Large files detected:")
        for lf in scan["large_files"]:
            click.echo(f"  ! {lf['path']} ({lf['size_mb']} MB)")
        if not click.confirm("Include large files and continue?", default=False):
            click.echo("Aborted.")
            return

    if not scan["safe_files"]:
        click.echo("No eligible project files found to push.")
        return

    token = get_github_token() or click.prompt("GitHub Token", hide_input=True)
    try:
        client = GitHubClient(token)
    except Exception as e:
        raise click.ClickException(f"GitHub authentication failed: {e}")

    mode = click.prompt(
        "Create new repo or push to existing?",
        type=click.Choice(["new", "existing"]),
        default="existing",
    )
    if mode == "new":
        repo_name = click.prompt("New repo name")
        desc = click.prompt("Description", default="")
        private = click.confirm("Private repo?", default=True)
        try:
            repo = client.create_repository(repo_name, desc, private=private, auto_init=False)
            remote_url = repo.clone_url
            click.echo(f"Created: {repo.html_url}")
        except Exception as e:
            raise click.ClickException(f"Failed to create repository: {e}")
    else:
        full_name = click.prompt("Repo name (owner/repo or URL)")
        try:
            repo = client.get_repo_details(full_name)
            remote_url = repo.clone_url
        except Exception as e:
            raise click.ClickException(f"Repository lookup failed: {e}")

    init_res = init_repo(abs_path)
    if not init_res.success:
        raise click.ClickException(init_res.message)

    remotes_res = get_remotes(abs_path)
    existing_remotes = remotes_res.data.get("remotes", {}) if remotes_res.success else {}
    if "origin" in existing_remotes and existing_remotes["origin"] != remote_url:
        if not click.confirm(
            f"Remote 'origin' already points to {existing_remotes['origin']}. Replace it?",
            default=False,
        ):
            click.echo("Aborted.")
            return

    rem_res = configure_remote(abs_path, remote_url, "origin")
    if not rem_res.success:
        raise click.ClickException(rem_res.message)

    stage_res = stage_files(abs_path, scan["safe_files"])
    if not stage_res.success:
        raise click.ClickException(stage_res.message)

    status_res = get_status(abs_path)
    changes = status_res.data.get("changes", []) if status_res.success else []
    click.echo(f"\nStaged files ({len(scan['safe_files'])}):")
    for fpath in scan["safe_files"][:20]:
        click.echo(f"  + {fpath}")
    if len(scan["safe_files"]) > 20:
        click.echo(f"  ... and {len(scan['safe_files']) - 20} more")

    default_msg = "chore: push local project via AGA"
    groq_key = get_groq_api_key()
    if groq_key:
        try:
            ai = AIEngine(groq_key)
            default_msg = ai.generate_commit_message(", ".join(scan["safe_files"][:10]))
        except Exception:
            pass

    commit_msg = click.prompt("Commit message", default=default_msg)
    if changes:
        if not click.confirm("Proceed with git commit?", default=True):
            click.echo("Aborted.")
            return
        commit_res = commit_changes(abs_path, commit_msg)
        if not commit_res.success:
            raise click.ClickException(commit_res.message)
        click.echo(commit_res.message)
    else:
        click.echo("No new local changes to commit.")

    if not click.confirm("Proceed with git push to GitHub?", default=True):
        click.echo("Push cancelled.")
        return

    push_res = push_changes(abs_path, remote="origin", token=token)
    if not push_res.success:
        raise click.ClickException(push_res.message)
    click.echo(push_res.message)


@cli.command("repos")
def list_repos():
    """List repositories for the authenticated GitHub user."""
    token = get_github_token()
    if not token:
        raise click.ClickException("GITHUB_TOKEN not found in environment, .env, or OS keyring.")
    try:
        client = GitHubClient(token)
        repos = client.list_repositories()
        for r in repos:
            vis = "Private" if r.private else "Public"
            click.echo(f"{r.full_name} [{vis}] - {r.stargazers_count} stars")
    except Exception as e:
        raise click.ClickException(f"Failed to list repositories: {e}")


@cli.command("delete-file")
@click.argument("repo_name")
@click.argument("file_path")
@click.option("--message", default="Delete file via AGA CLI", help="Commit message")
@click.option("--branch", default=None, help="Target branch")
def delete_file_cmd(repo_name: str, file_path: str, message: str, branch: str):
    """Delete a file from a GitHub repository (requires confirmation)."""
    token = get_github_token()
    if not token:
        raise click.ClickException("GITHUB_TOKEN not found in environment, .env, or OS keyring.")
    if not click.confirm(f"Are you sure you want to delete '{file_path}' from '{repo_name}'?", default=False):
        click.echo("Aborted.")
        return
    try:
        client = GitHubClient(token)
        res = client.delete_file(repo_name, file_path, commit_message=message, branch=branch)
        click.echo(res)
    except Exception as e:
        raise click.ClickException(f"Failed to delete file: {e}")


@cli.command("delete-repo")
@click.argument("repo_name")
def delete_repo_cmd(repo_name: str):
    """Permanently delete a GitHub repository (requires confirmation)."""
    token = get_github_token()
    if not token:
        raise click.ClickException("GITHUB_TOKEN not found in environment, .env, or OS keyring.")
    confirmation = click.prompt(f"Type '{repo_name}' to confirm permanent deletion", default="")
    if confirmation.strip() != repo_name.strip():
        raise click.ClickException("Repository deletion cancelled (confirmation did not match).")
    try:
        client = GitHubClient(token)
        client.delete_repository(repo_name)
        click.echo(f"Deleted repository: {repo_name}")
    except Exception as e:
        raise click.ClickException(f"Failed to delete repository: {e}")


if __name__ == "__main__":
    cli()
