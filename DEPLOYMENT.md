# Deployment Guide for AGA (AI GitHub Assistant)

This guide provides step-by-step instructions to deploy the AGA 2.0 platform (FastAPI backend + React frontend) to production environments.

## Prerequisites
- A GitHub account.
- A Groq API Key (from console.groq.com).
- A GitHub Personal Access Token (PAT) with `repo` scopes.
- Node.js 18+ (to build `frontend/dist/`) and Python 3.11+.

---

## Option 1: Docker / Azure Container Apps
1. **Build the React Frontend**:
   ```bash
   cd frontend && npm ci && npm run build && cd ..
   ```
2. **Build & Run the Docker Image**:
   ```bash
   docker build -t aga-platform .
   docker run -p 7860:7860 aga-platform
   ```
   `Dockerfile` runs `uvicorn backend.main:app --host 0.0.0.0 --port 7860`, serving both `/api/*` and the React SPA.

---

## Option 2: Render (via `render.yaml`)
`render.yaml` deploys `backend.main:app` with `uvicorn`. Build `frontend/dist/` before deploying or add `npm --prefix frontend ci && npm --prefix frontend run build` to the build command.

---

## Option 3: Local Deployment
1. **Install Python Requirements**:
   ```bash
   pip install -r requirements.txt
   ```
2. **Build React Frontend**:
   ```bash
   cd frontend && npm ci && npm run build && cd ..
   ```
3. **Start the Server**:
   ```bash
   aga launch --port 7860
   ```
