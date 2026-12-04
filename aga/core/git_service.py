"""Reusable system Git operations built on Python's subprocess module."""

import base64
from dataclasses import dataclass, field
import fnmatch
import os
import re
import subprocess
from typing import Dict, List, Optional

SENSITIVE_FILENAMES = {
    ".env",
    "id_rsa",
    "id_ed25519",
    "id_dsa",
    "credentials.json",
    "secrets.json",
    "secrets.yaml",
    "secrets.yml",
    ".npmrc",
    ".pypirc",
}

SENSITIVE_PATTERNS = (
    ".env.*",
    "*.pem",
    "*.key",
    "*.p12",
    "*.pfx",
    "*.jks",
    "*.keystore",
    "*secret*",
    "*token*",
)

SKIP_DIRS = {".git", "__pycache__", "node_modules", "venv", ".venv", ".tox", "build", "dist"}


@dataclass
class GitResult:
    """Structured result returned by all Git service operations."""

    success: bool
    message: str
    stdout: str = ""
    stderr: str = ""
    data: Dict = field(default_factory=dict)


def _sanitize_output(text: str, token: Optional[str] = None, extra_secret: Optional[str] = None) -> str:
    """Strip credentials and access tokens from command output."""
    if not text:
        return ""
    cleaned = text
    for secret in (token, extra_secret):
        if secret and secret.strip():
            cleaned = cleaned.replace(secret.strip(), "***")
    cleaned = re.sub(r"x-access-token:[^@\s]+@", "x-access-token:***@", cleaned)
    cleaned = re.sub(r"AUTHORIZATION:\s*basic\s+[A-Za-z0-9+/=]+", "AUTHORIZATION: basic ***", cleaned, flags=re.IGNORECASE)
    return cleaned


def _build_auth_header(token: Optional[str]) -> Optional[str]:
    """Build an HTTP Basic Authorization header value for GitHub HTTPS."""
    if not token or not token.strip():
        return None
    raw = f"x-access-token:{token.strip()}".encode("utf-8")
    encoded = base64.b64encode(raw).decode("ascii")
    return f"AUTHORIZATION: basic {encoded}"


def _normalize_repo_url(repo_url: str) -> str:
    """Normalize 'owner/repo' shorthand or GitHub URLs into a clonable URL."""
    if not repo_url or not str(repo_url).strip():
        raise ValueError("Repository URL cannot be empty.")

    cleaned = str(repo_url).strip()
    if re.match(r"^(https?://|git@|ssh://|file://)", cleaned, flags=re.IGNORECASE):
        return cleaned

    if re.match(r"^github\.com/", cleaned, flags=re.IGNORECASE):
        return f"https://{cleaned}"

    parts = [p for p in cleaned.strip("/").split("/") if p]
    if len(parts) == 2:
        return f"https://github.com/{parts[0]}/{parts[1]}.git"

    raise ValueError(
        f"Invalid repository URL or identifier: '{repo_url}'. "
        "Expected a full Git URL or 'owner/repo'."
    )


def _classify_git_error(stderr: str, stdout: str) -> str:
    """Return a user-friendly hint for common Git failures."""
    combined = f"{stderr}\n{stdout}".lower()
    if "authentication failed" in combined or "could not read username" in combined or "403" in combined:
        return "Authentication failed. Check your GitHub token or Git credentials."
    if "repository not found" in combined or "404" in combined:
        return "Repository not found or access denied."
    if "could not resolve host" in combined or "unable to access" in combined or "network" in combined:
        return "Network error while contacting the remote repository."
    if "conflict" in combined or "merge conflict" in combined:
        return "Merge conflict detected. Resolve conflicts manually before continuing."
    if "no such remote" in combined or "does not appear to be a git repository" in combined:
        return "Remote configuration is missing or invalid."
    return (stderr or stdout or "Git command failed.").strip()


def _run_git(
    args: List[str],
    cwd: Optional[str] = None,
    timeout: int = 120,
    token: Optional[str] = None,
) -> GitResult:
    """Execute a git command safely via subprocess.run with argument lists."""
    auth_header = _build_auth_header(token)
    cmd = ["git"]
    if auth_header:
        cmd.extend(["-c", f"http.https://github.com/.extraheader={auth_header}"])
    cmd.extend(args)

    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"

    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        )
    except FileNotFoundError:
        return GitResult(
            success=False,
            message="Git is not installed or not available in PATH.",
        )
    except subprocess.TimeoutExpired:
        return GitResult(
            success=False,
            message=f"Git operation timed out after {timeout} seconds.",
        )
    except OSError as exc:
        return GitResult(
            success=False,
            message=f"Failed to execute Git: {_sanitize_output(str(exc), token, auth_header)}",
        )

    stdout = _sanitize_output(proc.stdout or "", token, auth_header)
    stderr = _sanitize_output(proc.stderr or "", token, auth_header)

    if proc.returncode != 0:
        return GitResult(
            success=False,
            message=_classify_git_error(stderr, stdout),
            stdout=stdout.strip(),
            stderr=stderr.strip(),
            data={"returncode": proc.returncode},
        )

    return GitResult(
        success=True,
        message="OK",
        stdout=stdout.strip(),
        stderr=stderr.strip(),
        data={"returncode": 0},
    )


def check_git_installed() -> GitResult:
    """Check whether the system Git executable is installed and runnable."""
    res = _run_git(["--version"], timeout=10)
    if res.success:
        return GitResult(success=True, message=res.stdout, stdout=res.stdout)
    return res


def is_git_repo(repo_path: str = ".") -> bool:
    """Return True if repo_path is an existing directory inside a Git work tree."""
    if not repo_path or not os.path.isdir(repo_path):
        return False
    res = _run_git(["rev-parse", "--is-inside-work-tree"], cwd=repo_path, timeout=10)
    return res.success and res.stdout.strip().lower() == "true"


def get_current_branch(repo_path: str = ".") -> GitResult:
    """Return the active branch name for a Git repository."""
    if not is_git_repo(repo_path):
        return GitResult(success=False, message=f"Not a Git repository: {repo_path}")
    res = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_path, timeout=10)
    if res.success:
        branch = res.stdout.strip() or "HEAD"
        return GitResult(success=True, message=branch, stdout=branch, data={"branch": branch})
    return res


def get_status(repo_path: str = ".") -> GitResult:
    """Inspect working tree status and branch information."""
    if not is_git_repo(repo_path):
        return GitResult(success=False, message=f"Not a Git repository: {repo_path}")

    branch_res = get_current_branch(repo_path)
    branch = branch_res.data.get("branch", "unknown") if branch_res.success else "unknown"

    status_res = _run_git(["status", "--porcelain"], cwd=repo_path, timeout=15)
    if not status_res.success:
        return status_res

    lines = [line for line in status_res.stdout.splitlines() if line.strip()]
    untracked = [line[3:] for line in lines if line.startswith("?? ")]
    modified = [line[3:] for line in lines if not line.startswith("?? ")]

    return GitResult(
        success=True,
        message="Clean working tree" if not lines else f"{len(lines)} uncommitted change(s)",
        stdout=status_res.stdout,
        data={
            "branch": branch,
            "dirty": bool(lines),
            "changes": lines,
            "modified": modified,
            "untracked": untracked,
        },
    )


def init_repo(repo_path: str = ".", default_branch: str = "main") -> GitResult:
    """Initialize a local Git repository if not already initialized."""
    if not repo_path or not os.path.isdir(repo_path):
        return GitResult(success=False, message=f"Directory does not exist: {repo_path}")
    if is_git_repo(repo_path):
        branch_res = get_current_branch(repo_path)
        return GitResult(
            success=True,
            message="Git repository already initialized.",
            data={"branch": branch_res.data.get("branch", default_branch)},
        )

    res = _run_git(["init", "-b", default_branch], cwd=repo_path, timeout=15)
    if not res.success:
        res = _run_git(["init"], cwd=repo_path, timeout=15)
    if res.success:
        return GitResult(
            success=True,
            message=f"Initialized Git repository in {os.path.abspath(repo_path)}",
            stdout=res.stdout,
            data={"branch": default_branch},
        )
    return res


def get_remotes(repo_path: str = ".") -> GitResult:
    """List configured Git remotes for repo_path."""
    if not is_git_repo(repo_path):
        return GitResult(success=False, message=f"Not a Git repository: {repo_path}")
    res = _run_git(["remote", "-v"], cwd=repo_path, timeout=10)
    if not res.success:
        return res

    remotes: Dict[str, str] = {}
    for line in res.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            remotes[parts[0]] = _sanitize_output(parts[1])
    return GitResult(success=True, message="OK", stdout=res.stdout, data={"remotes": remotes})


def configure_remote(repo_path: str, remote_url: str, remote_name: str = "origin") -> GitResult:
    """Add or update a Git remote URL."""
    if not is_git_repo(repo_path):
        return GitResult(success=False, message=f"Not a Git repository: {repo_path}")
    try:
        normalized_url = _normalize_repo_url(remote_url)
    except ValueError as exc:
        return GitResult(success=False, message=str(exc))

    remotes_res = get_remotes(repo_path)
    existing = remotes_res.data.get("remotes", {}) if remotes_res.success else {}

    if remote_name in existing:
        res = _run_git(["remote", "set-url", remote_name, normalized_url], cwd=repo_path, timeout=10)
    else:
        res = _run_git(["remote", "add", remote_name, normalized_url], cwd=repo_path, timeout=10)

    if res.success:
        return GitResult(
            success=True,
            message=f"Remote '{remote_name}' configured to {normalized_url}",
            data={"remote": remote_name, "url": normalized_url},
        )
    return res


def clone_repository(
    repo_url: str,
    destination: Optional[str] = None,
    token: Optional[str] = None,
    timeout: int = 300,
) -> GitResult:
    """Clone a public or private Git repository without overwriting existing folders."""
    try:
        normalized_url = _normalize_repo_url(repo_url)
    except ValueError as exc:
        return GitResult(success=False, message=str(exc))

    if destination and destination.strip():
        dest_path = os.path.abspath(destination.strip())
    else:
        repo_slug = normalized_url.rstrip("/").split("/")[-1]
        if repo_slug.endswith(".git"):
            repo_slug = repo_slug[:-4]
        if not repo_slug:
            return GitResult(success=False, message="Could not determine destination folder from repository URL.")
        dest_path = os.path.abspath(repo_slug)

    if os.path.exists(dest_path):
        return GitResult(
            success=False,
            message=f"Destination already exists and will not be overwritten: {dest_path}",
        )

    parent_dir = os.path.dirname(dest_path)
    if parent_dir and not os.path.exists(parent_dir):
        return GitResult(
            success=False,
            message=f"Parent directory does not exist: {parent_dir}",
        )

    res = _run_git(["clone", normalized_url, dest_path], timeout=timeout, token=token)
    if res.success:
        return GitResult(
            success=True,
            message=f"Cloned repository into {dest_path}",
            stdout=res.stdout,
            stderr=res.stderr,
            data={"destination": dest_path, "url": normalized_url},
        )
    return res


def pull_latest(
    repo_path: str = ".",
    remote: str = "origin",
    branch: Optional[str] = None,
    token: Optional[str] = None,
    timeout: int = 120,
) -> GitResult:
    """Pull latest changes safely after checking for uncommitted local work."""
    abs_path = os.path.abspath(repo_path or ".")
    if not is_git_repo(abs_path):
        return GitResult(success=False, message=f"Target directory is not a Git repository: {abs_path}")

    status_res = get_status(abs_path)
    if not status_res.success:
        return status_res

    current_branch = status_res.data.get("branch", "unknown")
    if status_res.data.get("dirty"):
        return GitResult(
            success=False,
            message=(
                f"Uncommitted changes detected on branch '{current_branch}'. "
                "Commit or stash your changes before pulling."
            ),
            data=status_res.data,
        )

    remotes_res = get_remotes(abs_path)
    remotes = remotes_res.data.get("remotes", {}) if remotes_res.success else {}
    if remote not in remotes:
        return GitResult(
            success=False,
            message=f"Remote '{remote}' is not configured for this repository.",
            data={"branch": current_branch},
        )

    args = ["pull", remote]
    if branch and branch.strip():
        args.append(branch.strip())

    res = _run_git(args, cwd=abs_path, timeout=timeout, token=token)
    if res.success:
        summary = res.stdout or res.stderr or "Already up to date."
        return GitResult(
            success=True,
            message=summary,
            stdout=res.stdout,
            stderr=res.stderr,
            data={"branch": current_branch, "remote": remote},
        )

    if "conflict" in res.message.lower() or "conflict" in res.stdout.lower():
        return GitResult(
            success=False,
            message="Merge conflict occurred during pull. Resolve conflicts manually before continuing.",
            stdout=res.stdout,
            stderr=res.stderr,
            data={"branch": current_branch, "conflict": True},
        )
    return res


def stage_files(repo_path: str, files: Optional[List[str]] = None) -> GitResult:
    """Stage specific files or all non-ignored files in repo_path."""
    if not is_git_repo(repo_path):
        return GitResult(success=False, message=f"Not a Git repository: {repo_path}")

    if files:
        args = ["add", "--", *files]
    else:
        args = ["add", "."]

    res = _run_git(args, cwd=repo_path, timeout=30)
    if res.success:
        return GitResult(success=True, message="Files staged.", stdout=res.stdout)
    return res


def commit_changes(repo_path: str, message: str) -> GitResult:
    """Commit staged changes with the provided commit message."""
    if not is_git_repo(repo_path):
        return GitResult(success=False, message=f"Not a Git repository: {repo_path}")
    if not message or not str(message).strip():
        return GitResult(success=False, message="Commit message cannot be empty.")

    res = _run_git(["commit", "-m", str(message).strip()], cwd=repo_path, timeout=30)
    if res.success:
        return GitResult(success=True, message=res.stdout or "Changes committed.", stdout=res.stdout)
    return res


def push_changes(
    repo_path: str,
    remote: str = "origin",
    branch: Optional[str] = None,
    set_upstream: bool = True,
    token: Optional[str] = None,
    timeout: int = 180,
) -> GitResult:
    """Push local commits to a remote repository."""
    if not is_git_repo(repo_path):
        return GitResult(success=False, message=f"Not a Git repository: {repo_path}")

    target_branch = branch.strip() if branch and branch.strip() else None
    if not target_branch:
        branch_res = get_current_branch(repo_path)
        target_branch = branch_res.data.get("branch", "main") if branch_res.success else "main"

    args = ["push"]
    if set_upstream:
        args.append("-u")
    args.extend([remote, target_branch])

    res = _run_git(args, cwd=repo_path, timeout=timeout, token=token)
    if res.success:
        return GitResult(
            success=True,
            message=f"Pushed branch '{target_branch}' to '{remote}'.",
            stdout=res.stdout,
            stderr=res.stderr,
            data={"branch": target_branch, "remote": remote},
        )
    return res


def is_sensitive_file(rel_path: str) -> bool:
    """Return True if a relative file path looks like a secret or key file."""
    norm = rel_path.replace("\\", "/")
    basename = os.path.basename(norm).lower()
    if basename in SENSITIVE_FILENAMES:
        return True
    return any(fnmatch.fnmatch(basename, pat) for pat in SENSITIVE_PATTERNS)


def _load_gitignore_patterns(project_path: str) -> List[str]:
    """Read basic patterns from .gitignore if present."""
    gitignore_path = os.path.join(project_path, ".gitignore")
    if not os.path.isfile(gitignore_path):
        return []
    patterns: List[str] = []
    try:
        with open(gitignore_path, "r", encoding="utf-8", errors="ignore") as f:
            for line in f:
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    patterns.append(stripped.rstrip("/"))
    except OSError:
        pass
    return patterns


def scan_safe_project_files(project_path: str, large_file_mb: float = 10.0) -> Dict:
    """
    Recursively scan a local project directory, respecting .gitignore,
    excluding secrets, and flagging large files.
    """
    abs_path = os.path.abspath(project_path)
    if not os.path.isdir(abs_path):
        raise FileNotFoundError(f"Directory does not exist: {project_path}")

    gitignore_patterns = _load_gitignore_patterns(abs_path)
    threshold_bytes = int(large_file_mb * 1024 * 1024)

    safe_files: List[str] = []
    excluded_secrets: List[str] = []
    large_files: List[Dict] = []

    for root, dirs, files in os.walk(abs_path):
        dirs[:] = [
            d
            for d in dirs
            if d not in SKIP_DIRS and not any(fnmatch.fnmatch(d, pat) for pat in gitignore_patterns)
        ]
        for fname in files:
            full_path = os.path.join(root, fname)
            rel_path = os.path.relpath(full_path, abs_path).replace("\\", "/")

            if is_sensitive_file(rel_path):
                excluded_secrets.append(rel_path)
                continue

            if any(
                fnmatch.fnmatch(fname, pat) or fnmatch.fnmatch(rel_path, pat)
                for pat in gitignore_patterns
            ):
                continue

            try:
                size = os.path.getsize(full_path)
            except OSError:
                size = 0

            if size >= threshold_bytes:
                large_files.append({"path": rel_path, "size_mb": round(size / (1024 * 1024), 2)})

            safe_files.append(rel_path)

    return {
        "safe_files": sorted(safe_files),
        "excluded_secrets": sorted(excluded_secrets),
        "large_files": large_files,
    }
