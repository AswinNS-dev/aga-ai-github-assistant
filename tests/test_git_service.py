import subprocess
from unittest.mock import MagicMock, patch

from aga.core.git_service import (
    _sanitize_output,
    check_git_installed,
    clone_repository,
    commit_changes,
    configure_remote,
    get_remotes,
    get_status,
    init_repo,
    is_sensitive_file,
    pull_latest,
    push_changes,
    scan_safe_project_files,
    stage_files,
)


def _proc(returncode=0, stdout="", stderr=""):
    m = MagicMock()
    m.returncode = returncode
    m.stdout = stdout
    m.stderr = stderr
    return m


class TestGitService:
    @patch("aga.core.git_service.subprocess.run")
    def test_check_git_installed_success_and_missing(self, mock_run):
        mock_run.return_value = _proc(0, "git version 2.45.0")
        res = check_git_installed()
        assert res.success is True
        assert "2.45.0" in res.message

        mock_run.side_effect = FileNotFoundError()
        res_missing = check_git_installed()
        assert res_missing.success is False
        assert "not installed" in res_missing.message

    @patch("aga.core.git_service.subprocess.run", side_effect=subprocess.TimeoutExpired(cmd="git", timeout=10))
    def test_subprocess_timeout_handled(self, mock_run):
        res = check_git_installed()
        assert res.success is False
        assert "timed out" in res.message

    def test_sanitize_output_scrubs_tokens(self):
        raw = "fatal: https://x-access-token:ghp_secret123@github.com/u/r.git AUTHORIZATION: basic YWJj"
        cleaned = _sanitize_output(raw, token="ghp_secret123")
        assert "ghp_secret123" not in cleaned
        assert "YWJj" not in cleaned
        assert "***" in cleaned

    @patch("aga.core.git_service.subprocess.run")
    def test_clone_success(self, mock_run, tmp_path):
        dest = tmp_path / "my-repo"
        mock_run.return_value = _proc(0, "Cloning into 'my-repo'...")
        res = clone_repository("owner/repo", destination=str(dest), token="ghp_test")
        assert res.success is True
        assert str(dest) in res.message
        cmd_used = mock_run.call_args[0][0]
        assert "clone" in cmd_used
        assert "https://github.com/owner/repo.git" in cmd_used

    def test_clone_existing_destination_rejected(self, tmp_path):
        existing = tmp_path / "already-here"
        existing.mkdir()
        res = clone_repository("https://github.com/owner/repo.git", destination=str(existing))
        assert res.success is False
        assert "already exists" in res.message

    def test_clone_invalid_url_rejected(self):
        res = clone_repository("not a valid url")
        assert res.success is False
        assert "Invalid repository URL" in res.message

    def test_pull_invalid_path_rejected(self, tmp_path):
        res = pull_latest(str(tmp_path / "missing"))
        assert res.success is False
        assert "not a Git repository" in res.message

    @patch("aga.core.git_service.subprocess.run")
    def test_pull_uncommitted_changes_blocked(self, mock_run, tmp_path):
        mock_run.side_effect = [
            _proc(0, "true"),  # is_git_repo (get_status)
            _proc(0, "true"),  # is_git_repo (get_current_branch)
            _proc(0, "main"),  # current branch
            _proc(0, " M app.py\n"),  # status --porcelain
        ]
        res = pull_latest(str(tmp_path))
        assert res.success is False
        assert "Uncommitted changes detected" in res.message

    @patch("aga.core.git_service.subprocess.run")
    def test_pull_merge_conflict_handled(self, mock_run, tmp_path):
        mock_run.side_effect = [
            _proc(0, "true"),  # is_git_repo (pull_latest)
            _proc(0, "true"),  # is_git_repo (get_status)
            _proc(0, "true"),  # is_git_repo (get_current_branch)
            _proc(0, "main"),  # branch
            _proc(0, ""),      # clean status
            _proc(0, "true"),  # is_git_repo (get_remotes)
            _proc(0, "origin\thttps://github.com/u/r.git (fetch)"),
            _proc(1, "CONFLICT (content): Merge conflict in app.py", "Automatic merge failed"),
        ]
        res = pull_latest(str(tmp_path))
        assert res.success is False
        assert res.data.get("conflict") is True
        assert "Merge conflict" in res.message

    @patch("aga.core.git_service.subprocess.run")
    def test_pull_success(self, mock_run, tmp_path):
        mock_run.side_effect = [
            _proc(0, "true"),
            _proc(0, "true"),
            _proc(0, "true"),
            _proc(0, "main"),
            _proc(0, ""),
            _proc(0, "true"),
            _proc(0, "origin\thttps://github.com/u/r.git (fetch)"),
            _proc(0, "Already up to date."),
        ]
        res = pull_latest(str(tmp_path))
        assert res.success is True
        assert res.data["branch"] == "main"
        assert "Already up to date" in res.message

    @patch("aga.core.git_service.subprocess.run")
    def test_init_remote_stage_commit_push_workflow(self, mock_run, tmp_path):
        mock_run.side_effect = [
            _proc(1, "", "not a git repo"),  # is_git_repo in init_repo
            _proc(0, "Initialized empty Git repository"),  # git init -b main
            _proc(0, "true"),  # is_git_repo in configure_remote
            _proc(0, "true"),  # is_git_repo in get_remotes
            _proc(0, ""),      # remote -v (none)
            _proc(0, ""),      # remote add origin
            _proc(0, "true"),  # is_git_repo in stage_files
            _proc(0, ""),      # git add
            _proc(0, "true"),  # is_git_repo in commit_changes
            _proc(0, "[main 1234567] feat: init"),  # git commit
            _proc(0, "true"),  # is_git_repo in push_changes
            _proc(0, "true"),  # is_git_repo in get_current_branch
            _proc(0, "main"),  # rev-parse branch
            _proc(0, "Branch 'main' set up to track 'origin/main'."),  # git push
        ]
        assert init_repo(str(tmp_path)).success is True
        assert configure_remote(str(tmp_path), "owner/repo").success is True
        assert stage_files(str(tmp_path), ["README.md"]).success is True
        assert commit_changes(str(tmp_path), "feat: init").success is True
        assert push_changes(str(tmp_path), token="ghp_test").success is True

    @patch("aga.core.git_service.subprocess.run")
    def test_get_remotes_and_status(self, mock_run, tmp_path):
        mock_run.side_effect = [
            _proc(0, "true"),
            _proc(0, "origin\thttps://github.com/u/r.git (fetch)"),
            _proc(0, "true"),
            _proc(0, "true"),
            _proc(0, "dev"),
            _proc(0, "?? new.py\n"),
        ]
        rem = get_remotes(str(tmp_path))
        assert rem.success is True
        assert rem.data["remotes"]["origin"] == "https://github.com/u/r.git"

        st = get_status(str(tmp_path))
        assert st.success is True
        assert st.data["branch"] == "dev"
        assert st.data["dirty"] is True
        assert st.data["untracked"] == ["new.py"]

    def test_scan_safe_project_files_excludes_secrets_and_respects_gitignore(self, tmp_path):
        (tmp_path / ".gitignore").write_text("*.log\nignored_dir/\n")
        (tmp_path / ".env").write_text("SECRET=123")
        (tmp_path / "private.pem").write_text("KEY")
        (tmp_path / "debug.log").write_text("log")
        (tmp_path / "ignored_dir").mkdir()
        (tmp_path / "ignored_dir" / "temp.txt").write_text("skip")
        (tmp_path / "src").mkdir()
        (tmp_path / "src" / "main.py").write_text("print('ok')")

        assert is_sensitive_file(".env") is True
        assert is_sensitive_file("src/main.py") is False

        scan = scan_safe_project_files(str(tmp_path), large_file_mb=0.000001)
        assert scan["safe_files"] == ["src/main.py"] or ".gitignore" in scan["safe_files"]
        assert "src/main.py" in scan["safe_files"]
        assert ".env" in scan["excluded_secrets"]
        assert "private.pem" in scan["excluded_secrets"]
        assert "debug.log" not in scan["safe_files"]
        assert "ignored_dir/temp.txt" not in scan["safe_files"]
        assert len(scan["large_files"]) >= 1
