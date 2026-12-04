import os
from unittest.mock import MagicMock, patch
from click.testing import CliRunner

from cli.main import cli, collect_files, read_file


class TestCLI:
    def test_cli_help(self):
        runner = CliRunner()
        result = runner.invoke(cli, ["--help"])
        assert result.exit_code == 0
        assert "AGA - AI GitHub Assistant CLI Tool" in result.output
        assert "create-repo" in result.output
        assert "analyze" in result.output
        assert "push" in result.output
        assert "launch" in result.output

    def test_create_repo_missing_token_fails(self):
        runner = CliRunner()
        with patch.dict(os.environ, {}, clear=True):
            result = runner.invoke(cli, ["create-repo", "my-repo"])
            assert result.exit_code != 0
            assert "GITHUB_TOKEN not found" in result.output

    @patch("cli.main.GitHubClient")
    def test_create_repo_success(self, mock_client_class):
        mock_client = MagicMock()
        mock_repo = MagicMock()
        mock_repo.html_url = "https://github.com/user/my-repo"
        mock_client.create_repository.return_value = mock_repo
        mock_client_class.return_value = mock_client

        runner = CliRunner()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_mock"}):
            result = runner.invoke(cli, ["create-repo", "my-repo", "--description", "Desc", "--public"])
            assert result.exit_code == 0
            assert "Repository created: https://github.com/user/my-repo" in result.output
            mock_client.create_repository.assert_called_once_with("my-repo", "Desc", private=False)

    def test_analyze_missing_credentials_fails(self):
        runner = CliRunner()
        with patch.dict(os.environ, {}, clear=True):
            result = runner.invoke(cli, ["analyze", "https://github.com/owner/repo"])
            assert result.exit_code != 0
            assert "GITHUB_TOKEN or GROQ_API_KEY" in result.output or "GITHUB_TOKEN not found" in result.output

    @patch("cli.main.RepoAnalyzer")
    @patch("cli.main.AIEngine")
    @patch("cli.main.GitHubClient")
    def test_analyze_success(self, mock_gh, mock_ai, mock_analyzer_class):
        mock_analyzer = MagicMock()
        mock_analyzer.analyze.return_value = {
            "scores": {"health": 85, "security": 75, "maintainability": 80, "documentation": 95},
            "report": "Overall great architecture.",
        }
        mock_analyzer_class.return_value = mock_analyzer

        runner = CliRunner()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_mock", "GROQ_API_KEY": "gsk_mock"}):
            result = runner.invoke(cli, ["analyze", "owner/repo"])
            assert result.exit_code == 0
            assert "Health: 85/100" in result.output
            assert "Overall great architecture" in result.output

    def test_collect_files_and_read(self, tmp_path):
        sub = tmp_path / "src"
        sub.mkdir()
        f1 = sub / "app.py"
        f1.write_text("print('test')")

        git_dir = tmp_path / ".git"
        git_dir.mkdir()
        (git_dir / "secret.txt").write_text("ignored")

        file_map = collect_files(str(tmp_path))
        assert "src/app.py" in file_map
        assert ".git/secret.txt" not in file_map

        content = read_file(str(f1))
        assert content == "print('test')"

    def test_push_files(self, tmp_path):
        from cli.main import push_files
        mock_client = MagicMock()
        mock_repo = MagicMock()
        mock_repo.default_branch = "main"
        mock_client.get_repo_details.return_value = mock_repo
        # Simulate 404 so create_file is called
        mock_repo.get_contents.side_effect = Exception("Not found")

        f = tmp_path / "hello.py"
        f.write_text("print('hello')")
        file_map = {"hello.py": str(f)}

        pushed, failed = push_files(mock_client, "owner/repo", file_map, "feat: init", "main", repo_prefix="src")
        assert len(pushed) == 1
        assert pushed[0] == "src/hello.py"
        assert len(failed) == 0
        mock_repo.create_file.assert_called_once()

    @patch("cli.interactive.Prompt.ask", side_effect=["0"])
    def test_no_subcommand_opens_interactive_menu_and_exits(self, mock_ask):
        runner = CliRunner()
        result = runner.invoke(cli, [])
        assert result.exit_code == 0
        assert "AGA — AI GITHUB ASSISTANT" in result.output
        assert "1. Authenticate with GitHub" in result.output
        assert "0. Exit" in result.output
        assert "Goodbye!" in result.output

    @patch("cli.interactive.Prompt.ask", side_effect=["99", "0"])
    def test_interactive_menu_invalid_input_handled(self, mock_ask):
        runner = CliRunner()
        result = runner.invoke(cli, [])
        assert result.exit_code == 0
        assert "Invalid choice '99'" in result.output
        assert "Goodbye!" in result.output

    @patch("cli.interactive.clone_repository")
    @patch("cli.interactive.check_git_installed")
    @patch("cli.interactive.Prompt.ask", side_effect=["4", "owner/repo", "", "0"])
    def test_interactive_menu_clone_option(self, mock_ask, mock_git_check, mock_clone):
        mock_git_check.return_value = MagicMock(success=True)
        mock_clone.return_value = MagicMock(success=True, message="Cloned repository into repo")
        runner = CliRunner()
        result = runner.invoke(cli, [])
        assert result.exit_code == 0
        mock_clone.assert_called_once()
        assert "Cloned repository" in result.output

    @patch("cli.interactive.pull_latest")
    @patch("cli.interactive.check_git_installed")
    @patch("cli.interactive.Prompt.ask", side_effect=["6", ".", "0"])
    def test_interactive_menu_pull_option(self, mock_ask, mock_git_check, mock_pull):
        mock_git_check.return_value = MagicMock(success=True)
        mock_pull.return_value = MagicMock(success=True, message="Already up to date.", data={"branch": "main"})
        runner = CliRunner()
        result = runner.invoke(cli, [])
        assert result.exit_code == 0
        mock_pull.assert_called_once()
        assert "Already up to date." in result.output

    @patch("cli.main.clone_repository")
    @patch("cli.main.check_git_installed")
    def test_cli_clone_command(self, mock_git_check, mock_clone):
        mock_git_check.return_value = MagicMock(success=True)
        mock_clone.return_value = MagicMock(success=True, message="Cloned repository into dest")
        runner = CliRunner()
        result = runner.invoke(cli, ["clone", "https://github.com/owner/repo.git", "dest"])
        assert result.exit_code == 0
        assert "Cloned repository into dest" in result.output

    @patch("cli.main.pull_latest")
    @patch("cli.main.check_git_installed")
    def test_cli_pull_command(self, mock_git_check, mock_pull):
        mock_git_check.return_value = MagicMock(success=True)
        mock_pull.return_value = MagicMock(success=True, message="Already up to date.", data={"branch": "main"})
        runner = CliRunner()
        result = runner.invoke(cli, ["pull", "."])
        assert result.exit_code == 0
        assert "Branch 'main': Already up to date." in result.output

    @patch("cli.main.GitHubClient")
    def test_cli_delete_file_requires_confirmation(self, mock_gh_class):
        runner = CliRunner()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_mock"}):
            result = runner.invoke(cli, ["delete-file", "owner/repo", "test.py"], input="n\n")
            assert result.exit_code == 0
            assert "Aborted." in result.output
            mock_gh_class.return_value.delete_file.assert_not_called()

    @patch("cli.main.GitHubClient")
    def test_cli_delete_repo_confirmation_mismatch_cancels(self, mock_gh_class):
        runner = CliRunner()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_mock"}):
            result = runner.invoke(cli, ["delete-repo", "owner/repo"], input="wrong-name\n")
            assert result.exit_code != 0
            assert "cancelled" in result.output.lower()
            mock_gh_class.return_value.delete_repository.assert_not_called()

    @patch("cli.main.push_changes")
    @patch("cli.main.commit_changes")
    @patch("cli.main.get_status")
    @patch("cli.main.stage_files")
    @patch("cli.main.configure_remote")
    @patch("cli.main.get_remotes")
    @patch("cli.main.init_repo")
    @patch("cli.main.GitHubClient")
    @patch("cli.main.check_git_installed")
    def test_cli_push_local_command(
        self,
        mock_git_check,
        mock_gh_class,
        mock_init,
        mock_remotes,
        mock_cfg_remote,
        mock_stage,
        mock_status,
        mock_commit,
        mock_push,
        tmp_path,
    ):
        (tmp_path / "app.py").write_text("print('hi')")
        (tmp_path / ".env").write_text("SECRET=xyz")

        mock_git_check.return_value = MagicMock(success=True)
        mock_repo = MagicMock()
        mock_repo.clone_url = "https://github.com/owner/repo.git"
        mock_gh_class.return_value.get_repo_details.return_value = mock_repo
        mock_init.return_value = MagicMock(success=True)
        mock_remotes.return_value = MagicMock(success=True, data={"remotes": {}})
        mock_cfg_remote.return_value = MagicMock(success=True)
        mock_stage.return_value = MagicMock(success=True)
        mock_status.return_value = MagicMock(success=True, data={"changes": ["A  app.py"]})
        mock_commit.return_value = MagicMock(success=True, message="Committed.")
        mock_push.return_value = MagicMock(success=True, message="Pushed branch 'main' to 'origin'.")

        runner = CliRunner()
        with patch.dict(os.environ, {"GITHUB_TOKEN": "ghp_mock"}, clear=True):
            result = runner.invoke(
                cli,
                ["push-local", str(tmp_path)],
                input="existing\nowner/repo\nfeat: add app\ny\ny\n",
            )
        assert result.exit_code == 0
        assert "Excluded 1 sensitive file(s)" in result.output
        assert "Pushed branch 'main' to 'origin'." in result.output
        mock_stage.assert_called_once()
        staged_arg = mock_stage.call_args[0][1]
        assert "app.py" in staged_arg
        assert ".env" not in staged_arg

    @patch("cli.interactive.Prompt.ask", side_effect=KeyboardInterrupt)
    def test_interactive_menu_ctrl_c_exits_gracefully(self, mock_ask):
        runner = CliRunner()
        result = runner.invoke(cli, [])
        assert result.exit_code == 0
        assert "Goodbye!" in result.output

    def test_get_browser_url(self):
        from cli.main import get_browser_url

        assert get_browser_url("0.0.0.0", 7860) == "http://127.0.0.1:7860"
        assert get_browser_url("::", 8080) == "http://127.0.0.1:8080"
        assert get_browser_url("127.0.0.1", 9000) == "http://127.0.0.1:9000"
        assert get_browser_url("localhost", 7860) == "http://localhost:7860"

    @patch("cli.main._is_port_available", return_value=True)
    @patch("cli.main.webbrowser.open")
    @patch("uvicorn.run")
    def test_cli_launch_uses_browser_friendly_url(self, mock_uvicorn_run, mock_web_open, mock_port_ok, tmp_path, monkeypatch):
        dist_dir = tmp_path / "dist"
        dist_dir.mkdir()
        (dist_dir / "index.html").write_text("<html></html>")
        monkeypatch.setattr("backend.main.FRONTEND_DIST_DIR", dist_dir)

        runner = CliRunner()
        result = runner.invoke(cli, ["launch", "--port", "7865"])
        assert result.exit_code == 0
        assert "http://127.0.0.1:7865" in result.output
        assert "0.0.0.0" not in result.output
        mock_web_open.assert_called_once_with("http://127.0.0.1:7865")
        mock_uvicorn_run.assert_called_once()
        kwargs = mock_uvicorn_run.call_args.kwargs
        assert kwargs["host"] == "127.0.0.1"
        assert kwargs["port"] == 7865

    def test_cli_launch_missing_frontend_build_fails_cleanly(self, tmp_path, monkeypatch):
        monkeypatch.setattr("backend.main.FRONTEND_DIST_DIR", tmp_path / "missing_dist")
        runner = CliRunner()
        result = runner.invoke(cli, ["launch"])
        assert result.exit_code != 0
        assert "npm run build" in result.output

    @patch("cli.main._is_port_available", return_value=False)
    def test_cli_launch_port_conflict_fails_cleanly(self, mock_port_ok, tmp_path, monkeypatch):
        dist_dir = tmp_path / "dist"
        dist_dir.mkdir()
        (dist_dir / "index.html").write_text("<html></html>")
        monkeypatch.setattr("backend.main.FRONTEND_DIST_DIR", dist_dir)

        runner = CliRunner()
        result = runner.invoke(cli, ["launch", "--port", "7860"])
        assert result.exit_code != 0
        assert "already in use" in result.output

    @patch("cli.main._is_port_available", return_value=True)
    @patch("cli.main.webbrowser.open")
    @patch("uvicorn.run", side_effect=KeyboardInterrupt)
    def test_cli_launch_ctrl_c_shuts_down_cleanly(self, mock_uvicorn_run, mock_web_open, mock_port_ok, tmp_path, monkeypatch):
        dist_dir = tmp_path / "dist"
        dist_dir.mkdir()
        (dist_dir / "index.html").write_text("<html></html>")
        monkeypatch.setattr("backend.main.FRONTEND_DIST_DIR", dist_dir)

        runner = CliRunner()
        result = runner.invoke(cli, ["launch"])
        assert result.exit_code == 0
        assert "Server stopped." in result.output

    @patch("cli.main._is_port_available", return_value=True)
    @patch("cli.main.webbrowser.open")
    @patch("uvicorn.run")
    @patch("cli.interactive.Prompt.ask", side_effect=["9", "7862", "0"])
    def test_interactive_menu_launch_option(self, mock_ask, mock_uvicorn_run, mock_web_open, mock_port_ok, tmp_path, monkeypatch):
        dist_dir = tmp_path / "dist"
        dist_dir.mkdir()
        (dist_dir / "index.html").write_text("<html></html>")
        monkeypatch.setattr("backend.main.FRONTEND_DIST_DIR", dist_dir)

        runner = CliRunner()
        result = runner.invoke(cli, [])
        assert result.exit_code == 0
        mock_web_open.assert_called_once_with("http://127.0.0.1:7862")
        mock_uvicorn_run.assert_called_once()
        assert mock_uvicorn_run.call_args.kwargs["port"] == 7862
