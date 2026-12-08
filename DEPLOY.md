# Deploy the Sovereign AI Workbench

The React/Vite client is built into `frontend/dist` and served by the FastAPI
application. In production, the UI and API share one origin and one port.

## Local development

1. Install Python requirements into `.venv`:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```

2. Install/build the frontend:

   ```powershell
   cd frontend
   npm install
   npm run build
   cd ..
   ```

3. Start the API and open `http://127.0.0.1:8000`:

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn api_server:app --host 127.0.0.1 --port 8000
   ```

4. For frontend hot reload, run Vite separately with the API available on port
   8000:

   ```powershell
   cd frontend
   npm run dev
   ```

## Deployment modes and secrets

`DEPLOYMENT_MODE` defaults to `on_premise`. Hugging Face Spaces is automatically
detected through `SPACE_ID`; set `DEPLOYMENT_MODE=cloud_showcase` explicitly on
Render or other cloud platforms. On-premise inference permits only `localhost`,
`127.0.0.1`, `::1`, `ollama-sovereign`, and `host.docker.internal`.

Cloud Showcase runs every feature in deterministic simulation when no live model
API is configured. To enable an optional OpenAI-compatible open-weight provider,
set all three environment secrets:

```text
OPEN_WEIGHT_API_BASE=https://api.groq.com/openai/v1
OPEN_WEIGHT_API_KEY=<provider key>
OPEN_WEIGHT_MODEL=llama-3.3-70b-versatile
```

For production, also set a persistent random cookie signing secret:

```text
SESSION_SECRET=<at-least-32-random-bytes>
```

Never commit provider keys or `SESSION_SECRET` to the repository. Groq and
Hugging Face Inference availability and free-tier limits are provider-managed.
Without API secrets, the app continues to run without external model requests.

## Hugging Face Spaces (free Docker Space)

1. Create a Space at <https://huggingface.co/new-space>.
2. Choose **Docker** as the Space SDK and select the free CPU tier.
3. Push this repository to the Space Git remote or connect its repository.
4. The Dockerfile builds the React app and starts FastAPI on the Space-provided
   `PORT` (normally `7860`). The single-origin app serves at the Space URL.
5. In **Settings → Variables and secrets**, add `DEPLOYMENT_MODE` with value
   `cloud_showcase`. Optionally add `OPEN_WEIGHT_API_BASE`,
   `OPEN_WEIGHT_API_KEY`, `OPEN_WEIGHT_MODEL`, and `SESSION_SECRET`.
6. Wait for the build to become healthy. The container health check calls
   `/api/v1/system/status`.

No model API key is needed for the fully interactive simulation experience.

## Render (free Docker web service)

1. Create a new **Web Service** in the Render dashboard and connect this repo.
2. Select the **Docker** runtime. Leave the Dockerfile path as `./Dockerfile`.
3. Select the free instance tier if offered for your account/region.
4. Add environment variables in the service settings:

   ```text
   DEPLOYMENT_MODE=cloud_showcase
   SESSION_SECRET=<at-least-32-random-bytes>
   ```

5. Optionally add the provider's `OPEN_WEIGHT_API_BASE`,
   `OPEN_WEIGHT_API_KEY`, and `OPEN_WEIGHT_MODEL` secrets.
6. Deploy. The container binds to Render's `PORT` environment setting and the
   FastAPI health check is served at `/api/v1/system/status`.

If configuring Render as a strict on-premise/private-network service, set
`DEPLOYMENT_MODE=on_premise` instead; external Ollama endpoints are then refused.

## Hardened on-premise Docker Compose

```bash
docker compose up --build -d
```

Open `http://localhost:8501`. Compose runs the API/UI container as a non-root
user, routes Ollama traffic to the private Compose service
`ollama-sovereign:11434`, and stores SQLite in the persistent
`workbench_storage` named volume. Ollama weights are persisted separately in
`ollama_weights`.

Stop the services without deleting user data:

```bash
docker compose down
```

## CI and local verification

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m compileall -q -f *.py
.\.venv\Scripts\python.exe -m pytest -v
cd frontend
npm ci
npm run build
```

The GitHub Actions workflow runs Python compilation and pytest for every push
and pull request.
