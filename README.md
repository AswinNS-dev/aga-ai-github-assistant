# AGA — AI GitHub Assistant

[![PyPI version](https://img.shields.io/pypi/v/aga-ai-github-assistant.svg)](https://pypi.org/project/aga-ai-github-assistant/)
[![Python Versions](https://img.shields.io/pypi/pyversions/aga-ai-github-assistant.svg)](https://pypi.org/project/aga-ai-github-assistant/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](https://opensource.org/licenses/MIT)

**AGA (AI GitHub Assistant)** is an AI-powered GitHub automation suite available as a **Rich interactive CLI**, a **React + FastAPI web application**, and a **reusable Python library**. It combines GitHub REST automation (`PyGithub`), safe system Git workflows (`git` via `subprocess`), and Groq-powered LLM intelligence (`LangChain` + Llama 3.3) in one package.

---

## Key Features

- **Interactive Terminal Dashboard (`aga`)** — Launch a Rich-powered terminal menu to authenticate, list repositories, create repositories, clone, pull, push local projects, analyze repositories, generate READMEs, and launch the web app.
- **System Git Workflows (`clone`, `pull`, `push-local`)** — Safe subprocess-based Git operations that respect `.gitignore`, exclude `.env` and secret/key files, warn on large files, guard against uncommitted changes, and never embed tokens in `.git/config`.
- **React + FastAPI Web Application (`aga launch`)** — Modern standalone web UI served directly by FastAPI on `http://127.0.0.1:7860` with standardized `/api/*` endpoints.
- **OS Keyring Credential Storage** — Securely stores credentials via the OS keyring (`keyring`) with `GITHUB_TOKEN` / `GROQ_API_KEY` environment-variable precedence.
- **Deep Repository Analyzer** — Evaluates repository metrics (stars, forks, open issues, README, license) alongside a qualitative AI architectural report.
- **Multi-Style README Generator** — Generates structured Markdown READMEs in 5 styles: `professional`, `open_source`, `startup`, `hackathon`, and `minimal`.
- **Reusable Python Library** — Import `GitHubClient`, `AIEngine`, `RepoAnalyzer`, `ReadmeGenerator`, and `ProjectScanner` directly in Python.

---

## Screenshots

- *Interactive CLI Dashboard (`aga`)* — Screenshot placeholder (run `aga` locally to preview the Rich terminal menu).
- *React + FastAPI Web UI (`aga launch`)* — Screenshot placeholder (run `aga launch` locally to preview the web dashboard at `http://127.0.0.1:7860`).

---

## Technology Stack

- **CLI:** [Click](https://click.palletsprojects.com) + [Rich](https://rich.readthedocs.io)
- **Web Backend:** [FastAPI](https://fastapi.tiangolo.com) + [Uvicorn](https://www.uvicorn.org)
- **Web Frontend:** [React](https://react.dev) + [TypeScript](https://www.typescriptlang.org) + [Vite](https://vite.dev) + [Tailwind CSS](https://tailwindcss.com)
- **AI Engine:** [Groq](https://groq.com) + [LangChain](https://www.langchain.com) (default `llama-3.3-70b-versatile`)
- **GitHub & Git:** [PyGithub](https://pygithub.readthedocs.io) + system `git` (`subprocess`)
- **Credentials:** [keyring](https://pypi.org/project/keyring/) + `python-dotenv`

---

## Installation

### Prerequisites
- **Python 3.9+**
- **Git** installed and available in your system `PATH` (required for `aga clone`, `aga pull`, and `aga push-local`).

```bash
pip install aga-ai-github-assistant
```

---

## Quick Start

### 1. Interactive CLI

Run `aga` with no arguments to open the interactive terminal menu:

```bash
aga
```

Menu options:
1. Authenticate with GitHub
2. List my repositories
3. Create a repository
4. Clone a repository
5. Push a local project
6. Pull latest changes
7. Analyze a repository
8. Generate README
9. Launch AGA Web Application
0. Exit

### 2. React + FastAPI Web Application

Start the web application from anywhere:

```bash
aga launch --port 7860
```

AGA starts the FastAPI server on `127.0.0.1:7860`, serves the bundled React frontend, and opens `http://127.0.0.1:7860` in your default browser. Press `Ctrl+C` to stop the server cleanly.

If running from a source checkout, build the frontend first:

```bash
cd frontend && npm ci && npm run build && cd ..
```

---

## Authentication & Credential Configuration

AGA checks credentials in the following order:

1. **Environment variables / `.env` file** (`GITHUB_TOKEN`, `GROQ_API_KEY`) — always takes precedence.
2. **OS Keyring** (`aga-ai-github-assistant` service) — managed interactively via `aga` -> `1. Authenticate with GitHub`.

Example `.env` (see [.env.example](.env.example)):

```env
GITHUB_TOKEN=ghp_your_personal_access_token_here
GROQ_API_KEY=gsk_your_groq_api_key_here
GROQ_MODEL=llama-3.3-70b-versatile
PORT=7860
HOST=127.0.0.1
```

---

## Available CLI Commands

```bash
# Show all commands
aga --help

# Clone a public or private repository
aga clone https://github.com/owner/repo
aga clone owner/repo ./local-folder

# Pull latest changes safely (blocks if uncommitted changes exist)
aga pull .

# Safely initialize, stage, commit, and push a complete local project via system Git
aga push-local .

# Interactive file/folder push via GitHub REST API with AI commit message
aga push

# List your repositories
aga repos

# Create a new repository (private by default)
aga create-repo my-new-project --description "Built with AGA" --public

# Analyze a repository
aga analyze https://github.com/owner/repo

# Delete a file or repository (requires explicit confirmation)
aga delete-file owner/repo path/to/file.py
aga delete-repo owner/repo

# Launch the React + FastAPI web application
aga launch --host 127.0.0.1 --port 7860
```

---

## Python Library Usage

```python
from aga import GitHubClient, AIEngine, RepoAnalyzer, ReadmeGenerator, ProjectScanner

gh = GitHubClient("ghp_your_token")
ai = AIEngine("gsk_your_groq_key")

# Push a file (defaults to the repository's default branch)
status = gh.push_file(
    repo_name="owner/repo",
    path="src/index.py",
    content="print('Hello from AGA')",
    commit_message="feat: initialize project",
)
print(status)

# Analyze a repository
analyzer = RepoAnalyzer(gh, ai)
analysis = analyzer.analyze("https://github.com/owner/repo")
print("Scores:", analysis["scores"])
print("Report:", analysis["report"])

# Generate a README
readme_gen = ReadmeGenerator(ai)
markdown = readme_gen.generate(
    project_summary="FastAPI backend with a React dashboard for repository automation",
    style="startup",
)
print(markdown)

# Scan a local directory for languages and frameworks
scanner = ProjectScanner()
stats = scanner.scan_path("./my-project")
print("Languages:", stats["languages"])
print("Frameworks:", stats["frameworks"])
```

### Public Python API Reference

| Symbol | Module | Description |
| :--- | :--- | :--- |
| `GitHubClient(token)` | `aga.core.github_client` | GitHub REST wrapper (create, list, browse, fetch file, push, delete). |
| `AIEngine(api_key, model=None)` | `aga.core.ai_engine` | Groq + LangChain LLM engine for commit messages, READMEs, and audits. |
| `RepoAnalyzer(github_client, ai_engine)` | `aga.modules.analyzer` | Combines repository metrics with AI architectural reports. |
| `ReadmeGenerator(ai_engine)` | `aga.modules.readme_gen` | Generates Markdown READMEs in 5 styles. |
| `ProjectScanner()` | `aga.modules.uploader` | Scans local directories for languages, frameworks, and MIME types. |

---

## Project Architecture

```text
aga/            # Core library (GitHubClient, AIEngine, git_service, analyzer, readme_gen, credentials)
cli/            # Click CLI entrypoint (cli/main.py) + Rich interactive menu (cli/interactive.py)
backend/        # FastAPI server (/health, /api/*) + packaged React static assets (backend/static/)
frontend/       # React + TypeScript + Vite + Tailwind web application source
tests/          # Pytest unit and integration test suite
```

---

## Troubleshooting

- **`Git is not installed or not available in PATH`:** Install Git and ensure `git --version` works in your terminal.
- **`Port 7860 is already in use`:** Run `aga launch --port 8080` to use another port.
- **`Frontend production build not found`:** When running from source, run `cd frontend && npm ci && npm run build`.
- **Groq model errors:** Set `GROQ_MODEL` in `.env` or environment to a model enabled on your Groq account (default: `llama-3.3-70b-versatile`).

---

## Security Considerations

- **Never commit `.env` or tokens.** `aga push-local` automatically excludes `.env`, `.env.*`, `*.pem`, `*.key`, `id_rsa`, `id_ed25519`, `credentials.json`, and `secrets.*`.
- **No tokens in `.git/config`:** System Git HTTPS authentication uses per-command HTTP authorization headers and scrubs tokens from output/errors.
- **OS Keyring:** Interactive authentication stores tokens in your OS credential manager rather than plaintext config files.

---

## Changelog

### v2.0.0
- **Interactive CLI (`aga`):** Added Rich terminal dashboard when running `aga` without a subcommand.
- **System Git Operations:** Added `aga/core/git_service.py` with `aga clone`, `aga pull`, and `aga push-local` (with `.gitignore` + secret exclusion and large-file warnings).
- **OS Keyring Credentials:** Added `aga/utils/credentials.py` with `keyring` storage and environment-variable precedence.
- **React + FastAPI Web App:** Replaced the legacy Gradio UI with a React + Vite frontend served by FastAPI under `/api/*` and `/health`, launched via `aga launch`.
- **Packaging:** Removed `gradio` and `pandas` dependencies; bundled `backend/static/` into the Python distribution so `aga launch` works from any directory after `pip install`.

### v1.3.5
- Exported public API from `aga` root namespace, improved URL parsing, dynamic default branch resolution, and added automated test coverage.

---

## Contributing & License

Contributions are welcome via pull requests on [GitHub](https://github.com/AswinNS-dev/aga-ai-github-assistant).  
Licensed under the **MIT License**.
