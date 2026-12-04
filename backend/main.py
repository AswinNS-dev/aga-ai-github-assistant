import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from aga.core.ai_engine import AIEngine
from aga.core.github_client import GitHubClient
from aga.modules.analyzer import RepoAnalyzer
from aga.modules.readme_gen import ReadmeGenerator

BASE_DIR = Path(__file__).resolve().parent.parent
PACKAGE_STATIC_DIR = Path(__file__).resolve().parent / "static"
SOURCE_DIST_DIR = BASE_DIR / "frontend" / "dist"
FRONTEND_DIST_DIR = PACKAGE_STATIC_DIR if (PACKAGE_STATIC_DIR / "index.html").is_file() else SOURCE_DIST_DIR

app = FastAPI(title="AGA API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


@app.get("/health")
def health():
    return {"status": "healthy"}


# --- Models ---
class AuthRequest(BaseModel):
    github_token: str
    groq_key: str


class RepoListRequest(BaseModel):
    github_token: str
    groq_key: Optional[str] = None


class RepoContentsRequest(BaseModel):
    github_token: str
    repo_name: str
    path: str = ""


class RepoFileRequest(BaseModel):
    github_token: str
    repo_name: str
    file_path: str
    branch: Optional[str] = None


class PushRequest(BaseModel):
    github_token: str
    groq_key: str
    repo_name: str
    file_path: str
    content: str
    commit_message: Optional[str] = ""


class AnalyzeRequest(BaseModel):
    github_token: str
    groq_key: str
    repo_url: str
    model: str = "llama-3.3-70b-versatile"


class ReadmeRequest(BaseModel):
    groq_key: str
    context: str
    style: str = "professional"


class CreateRepoRequest(BaseModel):
    github_token: str
    name: str
    description: str = ""
    private: bool = True


class DeleteFileRequest(BaseModel):
    github_token: str
    repo_name: str
    file_path: str
    message: str = ""


class DeleteRepoRequest(BaseModel):
    github_token: str
    repo_name: str


# --- Standardized /api Router ---
api_router = APIRouter(prefix="/api")


@api_router.get("/health")
def api_health():
    return {"status": "healthy"}


@api_router.post("/auth")
def authenticate(req: AuthRequest):
    try:
        gh = GitHubClient(req.github_token)
        AIEngine(req.groq_key)
        user = gh.user
        return {
            "username": user.login,
            "avatar": user.avatar_url,
            "name": user.name or user.login,
            "public_repos": user.public_repos,
        }
    except Exception as e:
        raise HTTPException(status_code=401, detail=str(e))


@api_router.post("/repos")
def list_repos(req: RepoListRequest):
    try:
        gh = GitHubClient(req.github_token)
        repos = gh.list_repositories()
        return [
            {
                "full_name": r.full_name,
                "private": r.private,
                "stars": r.stargazers_count,
                "updated_at": r.updated_at.strftime("%Y-%m-%d"),
                "description": r.description or "",
                "url": r.html_url,
            }
            for r in repos
        ]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@api_router.post("/repos/contents")
def get_contents(req: RepoContentsRequest):
    try:
        gh = GitHubClient(req.github_token)
        contents = gh.get_contents(req.repo_name, req.path)
        return [
            {
                "name": c.name,
                "path": c.path,
                "type": c.type,
                "size": c.size,
                "url": c.html_url,
            }
            for c in contents
        ]
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@api_router.post("/repos/file")
def get_file(req: RepoFileRequest):
    try:
        gh = GitHubClient(req.github_token)
        return gh.get_file_content(req.repo_name, req.file_path, branch=req.branch)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@api_router.post("/push")
def push_file(req: PushRequest):
    try:
        gh = GitHubClient(req.github_token)
        ai = AIEngine(req.groq_key)
        commit_msg = req.commit_message or ai.generate_commit_message(f"File: {req.file_path}")
        result = gh.push_file(req.repo_name, req.file_path, req.content, commit_msg)
        return {"message": result, "commit_message": commit_msg}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@api_router.post("/analyze")
def analyze_repo(req: AnalyzeRequest):
    try:
        gh = GitHubClient(req.github_token)
        ai = AIEngine(req.groq_key, model=req.model)
        analyzer = RepoAnalyzer(gh, ai)
        return analyzer.analyze(req.repo_url)
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@api_router.post("/readme")
def generate_readme(req: ReadmeRequest):
    try:
        ai = AIEngine(req.groq_key)
        gen = ReadmeGenerator(ai)
        return {"readme": gen.generate(req.context, req.style)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@api_router.post("/delete-file")
def delete_file(req: DeleteFileRequest):
    try:
        gh = GitHubClient(req.github_token)
        repo = gh.client.get_repo(req.repo_name)
        contents = repo.get_contents(req.file_path)
        if isinstance(contents, list):
            def delete_folder(path: str):
                items = repo.get_contents(path)
                for item in items:
                    if item.type == "dir":
                        delete_folder(item.path)
                    else:
                        repo.delete_file(item.path, req.message or f"Delete {item.path}", item.sha)

            delete_folder(req.file_path)
            return {"message": f"Deleted folder: {req.file_path}"}
        repo.delete_file(contents.path, req.message or f"Delete {req.file_path}", contents.sha)
        return {"message": f"Deleted file: {req.file_path}"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@api_router.post("/delete-repo")
def delete_repo(req: DeleteRepoRequest):
    try:
        gh = GitHubClient(req.github_token)
        gh.delete_repository(req.repo_name)
        return {"message": f"Deleted repository: {req.repo_name}"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@api_router.post("/create-repo")
def create_repo(req: CreateRepoRequest):
    try:
        gh = GitHubClient(req.github_token)
        repo = gh.create_repository(req.name, req.description, req.private)
        return {"url": repo.html_url, "full_name": repo.full_name}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# Register API routes BEFORE SPA fallback
app.include_router(api_router)


# --- Frontend Static Serving & SPA Fallback ---
assets_dir = FRONTEND_DIST_DIR / "assets"
if assets_dir.is_dir():
    app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")


@app.get("/{full_path:path}")
def serve_spa(full_path: str = ""):
    if full_path == "api" or full_path.startswith("api/"):
        raise HTTPException(status_code=404, detail="API endpoint not found")

    dist_root = FRONTEND_DIST_DIR.resolve()
    index_file = dist_root / "index.html"

    if full_path and dist_root.is_dir():
        candidate = (dist_root / full_path).resolve()
        if os.path.commonpath([str(dist_root), str(candidate)]) == str(dist_root) and candidate.is_file():
            return FileResponse(str(candidate))

    if index_file.is_file():
        return FileResponse(str(index_file))

    if not full_path:
        return {"status": "ok", "message": "AGA API is online"}

    raise HTTPException(status_code=404, detail="Frontend build not found")
