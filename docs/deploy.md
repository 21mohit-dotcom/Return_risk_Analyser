# Put ReturnGuard online (Phase 5)

This guide gives you a live link like `https://returnguard.vercel.app` that you can put
on your resume. Everything is **free**. No credit card is needed.

You do it once. It takes about **1 hour**, most of it waiting.

## The big picture

```
 Browser ──> Vercel (dashboard, React)  ──calls──>  Render (API, FastAPI + model)
                                                       │            │
                                                       ▼            ▼
                                               Neon (Postgres)  Upstash (Redis)

 GitHub Actions:  CI (tests) ──green──> Deploy (Render + Vercel) ──> Smoke test (is the live site OK?)
                  "Bootstrap live demo" (by hand): train model, fill Neon, publish model file
```

| Piece | Service | Free limit that matters |
|---|---|---|
| API | Render web service | 512 MB RAM (we use about 300 MB). **Sleeps after 15 min idle**, wakes in about 1 min. |
| Dashboard | Vercel | Plenty for a demo. |
| Database | Neon Postgres | 1 GB (we use about 80 MB). Sleeps after 5 min idle, wakes in about 1 second. |
| Cache and rate limits | Upstash Redis | 500,000 commands a month. Enough for a demo, but **never run the Locust load test against the live site**: it would use up the month in minutes. |
| Model file | GitHub Release `model-latest` | about 2 MB. The API downloads it when it starts. |

Why the model is a release file and not in git: model files are binary and change
on every training run. Git is for code. The release works like a small "model registry".

**Use the same region everywhere: Singapore.** Then the API, database and cache sit
close to each other (and close to India), so every request is fast.

Keep a Notepad file open. You will copy 6 values into it on the way:
`DATABASE_URL`, `REDIS_URL`, `API URL`, `RENDER HOOK`, `DASHBOARD URL`, `VERCEL HOOK`.
Never put these in git or in a screenshot. They are passwords.

---

## Step 1. Merge the Phase 5 PR and pull

In VS Code: merge the PR on GitHub, then in PowerShell:

```powershell
cd C:\Users\mohit\Desktop\ReturnGaurd\Return_risk_Analyser
git checkout main
git pull
```

## Step 2. Neon (database), 5 minutes

1. Open <https://neon.com> and click **Sign up**. Choose **Continue with GitHub**.
2. Create a project:
   - Project name: `returnguard`
   - Postgres version: the default is fine
   - Region: **AWS Asia Pacific (Singapore)**
3. On the project dashboard click **Connect**.
4. Turn **Connection pooling OFF** (simpler for this project).
5. Copy the connection string. It looks like
   `postgresql://neondb_owner:abc123@ep-cool-name-123456.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require`
6. Paste it in Notepad as `DATABASE_URL`.

You can paste it exactly as Neon shows it. The API changes `postgresql://` to the
driver it needs by itself.

## Step 3. Upstash (Redis cache), 5 minutes

1. Open <https://upstash.com>, click **Login**, choose **Continue with GitHub**.
2. Click **Create Database** (Redis).
   - Name: `returnguard`
   - Primary region: **ap-southeast-1 (Singapore)**
   - Plan: **Free**
3. On the database page find **Connect** / the **TCP** tab and copy the URL that starts
   with `rediss://` (two "s": the second "s" means encrypted).
   It looks like `rediss://default:AbCd123...@apt-fish-12345.upstash.io:6379`
4. Paste it in Notepad as `REDIS_URL`.

## Step 4. Fill the database and publish the model (GitHub Actions), 20 minutes

1. Open your repo on GitHub: **Settings** > **Secrets and variables** > **Actions**.
2. Click **New repository secret**.
   - Name: `DATABASE_URL`
   - Secret: the Neon string from Notepad
   - Click **Add secret**.
3. Go to the **Actions** tab. On the left click **Bootstrap live demo**.
   Click **Run workflow** > keep `10` trials > green **Run workflow** button.
4. Wait about 15 to 20 minutes until it shows a green tick. It:
   downloads the data, trains the models, fills Neon, creates the demo logins,
   and uploads `models.tar.gz` to the release **model-latest**.
5. Check: the repo page now shows **Releases: model-latest** on the right side.

If it fails, click the red step and read the last lines. The most common reason is a
wrong `DATABASE_URL` (copy it again from Neon).

## Step 5. Render (the API), 15 minutes

1. Open <https://render.com>, click **Get Started**, choose **GitHub**.
   Allow Render to see the `Return_risk_Analyser` repo.
2. Click **New +** > **Blueprint**. Pick the `Return_risk_Analyser` repo.
   Render reads `render.yaml` from the repo and shows one service: `returnguard-api`.
3. It asks for 4 values:
   - `DATABASE_URL`: from Notepad
   - `REDIS_URL`: from Notepad
   - `CORS_ORIGINS`: type `https://returnguard.vercel.app` for now (you fix it in Step 7)
   - `SERVICE_API_KEYS`: a random key for machine callers. Make one in PowerShell:
     ```powershell
     -join ((48..57) + (97..122) | Get-Random -Count 32 | ForEach-Object {[char]$_})
     ```
4. Click **Apply** (or **Deploy Blueprint**). The first build takes 5 to 10 minutes.
5. When it says **Live**, copy the address at the top, like
   `https://returnguard-api.onrender.com`. Paste it in Notepad as `API URL`.
6. Test it in the browser: `<API URL>/api/v1/health/ready`
   You should see `"status":"ok"` and `"scorer":"model"`.
   Also open `<API URL>/docs` to see the API docs.
7. In Render open the service > **Settings** > **Deploy Hook**. Copy the URL.
   Paste it in Notepad as `RENDER HOOK`.

## Step 6. Vercel (the dashboard), 10 minutes

1. Open <https://vercel.com>, **Sign Up** > **Continue with GitHub** (Hobby plan).
2. **Add New...** > **Project** > **Import** the `Return_risk_Analyser` repo.
3. Settings on the import page:
   - Project Name: `returnguard` (this becomes `returnguard.vercel.app` if free)
   - **Root Directory: click Edit and choose `frontend`** (important)
   - Framework Preset: Vite (Vercel detects it)
   - **Environment Variables**: add `VITE_API_URL` = your `API URL` from Notepad
     (no `/` at the end)
4. Click **Deploy**. Wait 1 to 2 minutes.
5. Copy your address, like `https://returnguard.vercel.app`. Paste it in Notepad as
   `DASHBOARD URL`.
6. Project **Settings** > **Git** > **Deploy Hooks**: name `github-actions`, branch `main`,
   click **Create Hook**. Copy the URL to Notepad as `VERCEL HOOK`.

Note: `frontend/vercel.json` switches off Vercel's own deploy on every push to `main`.
Our GitHub Actions workflow deploys instead, but only after all tests pass.
Pull requests still get their own Vercel preview link.

## Step 7. Connect the dashboard to the API

The API only accepts browser calls from addresses it knows (this is called **CORS**).

1. Render > `returnguard-api` > **Environment**.
2. Edit `CORS_ORIGINS` and put your exact `DASHBOARD URL`, e.g. `https://returnguard.vercel.app`.
   (For more than one address, separate them with commas.)
3. Click **Save, rebuild, and deploy**. Wait for **Live**.
4. Open your `DASHBOARD URL`. Click **Use analyst** under the login form and log in.

If the login page says "Starting the server", wait. The free API was sleeping and
wakes up in about a minute.

## Step 8. Turn on automatic deploys (CI/CD)

GitHub repo > **Settings** > **Secrets and variables** > **Actions**.

On the **Secrets** tab, **New repository secret**, twice:

| Name | Value |
|---|---|
| `RENDER_DEPLOY_HOOK_URL` | `RENDER HOOK` from Notepad |
| `VERCEL_DEPLOY_HOOK_URL` | `VERCEL HOOK` from Notepad |

On the **Variables** tab, **New repository variable**, twice (these are public addresses):

| Name | Value |
|---|---|
| `LIVE_API_URL` | `API URL`, e.g. `https://returnguard-api.onrender.com` |
| `LIVE_DASHBOARD_URL` | `DASHBOARD URL`, e.g. `https://returnguard.vercel.app` |

Test it: **Actions** > **Deploy** > **Run workflow**. In about 10 minutes it should
be green, and the "Smoke test the live site" step ends with `Live site works.`

From now on every merge to `main` goes: **CI green > deploy > smoke test**, by itself.

## Step 9. Show it off

- Put the `DASHBOARD URL` at the top of `README.md` and on your resume.
- Tell people: "Demo login is on the login page. The first load can take a minute
  because it runs on free hosting."

---

## Step 10 (optional). "Run retraining" button on the website

With this, an admin can click **Run retraining** on the Retraining page. The API asks
GitHub to run the **Retrain live model** workflow, and the page shows the run's status.
The GitHub token stays on the server; the browser never sees it.

1. GitHub: click your photo (top right) > **Settings** > **Developer settings** (bottom left)
   > **Personal access tokens** > **Fine-grained tokens** > **Generate new token**.
   - Token name: `returnguard-retrain`
   - Expiration: 90 days (make a new one when it expires)
   - Repository access: **Only select repositories** > `Return_risk_Analyser`
   - Permissions > Repository permissions > **Actions: Read and write**
   - Click **Generate token** and copy it (it starts with `github_pat_`). It is shown once.
2. Render > `returnguard-api` > **Environment** > **Add Environment Variable**:
   `GITHUB_ACTIONS_TOKEN` = the token. Click **Save, rebuild, and deploy**.
3. Log in as admin > **Retraining**. The "Retraining runs" box appears with the button.

Safety: the button only works with 20 or more new reviews, only one run at a time, and
the run swaps the model only if it is not worse. The token can do nothing except Actions
on this one repo.

## Everyday commands

| I want to... | Do this |
|---|---|
| Ship a code change | Merge the PR. CI runs, then Deploy runs by itself. |
| Retrain with the verdicts made on the live site | Admin > Retraining > **Run retraining** (after Step 10), or Actions > **Retrain live model** > Run workflow. Keeps the live data; swaps the model only if it is not worse. Needs 20 new verdicts (or tick "force"). Results show on the Retraining page. |
| Start over: new data, new model | Actions > **Bootstrap live demo** > Run workflow. (It empties the tables.) |
| See API logs | Render > `returnguard-api` > **Logs** |
| Check the live site by hand | `python scripts/smoke_test.py --api <API URL> --dashboard <DASHBOARD URL>` |
| Deploy again without a code change | Actions > **Deploy** > Run workflow |

## Problems and fixes

| What you see | Why | Fix |
|---|---|---|
| Login says "Cannot reach the server" | API is waking up, or `VITE_API_URL` is wrong | Wait 1 minute. Then check `VITE_API_URL` in Vercel > Settings > Environment Variables, and redeploy. |
| Browser console says **CORS** | `CORS_ORIGINS` on Render does not match the dashboard address exactly | Copy the address from the browser bar (no `/` at the end) into `CORS_ORIGINS`. |
| `/health/ready` shows `"scorer":"rules"` | The API could not download the model | Run **Bootstrap live demo**, then Render > **Manual Deploy**. Check the release `model-latest` has `models.tar.gz`. |
| `/health/ready` shows `"redis":"error"` | Wrong `REDIS_URL` | It must start with `rediss://`. The API still works without Redis, just a bit slower. |
| Deploy workflow says "Skipping deploy" | Step 8 secrets/variables are missing | Add them. |
| Render build "out of memory" or keeps restarting | 512 MB limit | Tell me; we can drop the comparison models from the bundle. |
| Vercel did not deploy on import | `vercel.json` turns off git deploys for `main` | Vercel > Deployments > **Redeploy**, or use the deploy hook. |

## Good to know (interview points)

- **12-factor config**: the same Docker image runs on your laptop and on Render. Only
  environment variables change (`DATABASE_URL`, `REDIS_URL`, `CORS_ORIGINS`, ...).
- **Secrets never in git**: Render creates `JWT_SECRET` and `METRICS_TOKEN` itself
  (`generateValue` in `render.yaml`); the rest are pasted into Render and GitHub settings.
  `/metrics` on the live API needs `Authorization: Bearer <METRICS_TOKEN>`.
- **Real client IPs behind a proxy**: Render's load balancer forwards every request, so
  `FORWARDED_ALLOW_IPS=*` tells uvicorn to trust its `X-Forwarded-For` header. Without
  it, every visitor would share one IP and one login rate limit.
- **Infrastructure as code**: `render.yaml` and `frontend/vercel.json` describe the
  hosting, so anyone can recreate it from the repo.
- **Deploy only green builds**: `deploy.yml` runs after the CI workflow and only if it
  passed. Render's own auto-deploy is off (`autoDeployTrigger: "off"`).
- **Smoke test after deploy**: `scripts/smoke_test.py` waits until `/api/v1/health`
  reports the new git commit, then logs in, reads the queue and opens the dashboard.
- **Model registry (simple version)**: training publishes `models.tar.gz` to a GitHub
  Release; the API downloads it on start (`app/ml/bundle.py`) and falls back to the
  rule baseline if that fails, so the API never goes down because of the model.
- **Free-tier trade-offs**: cold starts (about 1 minute) and a disk that is wiped on
  every restart. That is why the retrain job's promoted model on the live server lasts
  only until the next restart; on the live demo, retraining runs in GitHub Actions
  instead (`retrain-live.yml`) and publishes the result to the model release. A paid plan with a persistent disk or object storage (S3) would fix both.
