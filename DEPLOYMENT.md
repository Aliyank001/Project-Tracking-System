# Deploy ProjectTrack for a free university live test

Reviewed November 25, 2026. Recommended layout: one Render Docker web service
for React, Django and Admin, with a Neon PostgreSQL database. All browser
requests share the same HTTPS origin.

The local audit passed 38 Django tests and built the production frontend.
The hosted PostgreSQL connection and actual Linux Docker/Gunicorn startup
still need verification on the host. No live deployment was performed.

## 1. Prepare and push the source

From the project root in PowerShell:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend/requirements-deploy.txt
.\backend\.venv\Scripts\python.exe backend/manage.py test projects config --noinput
.\backend\.venv\Scripts\python.exe backend/manage.py makemigrations --check --dry-run
cd frontend
npm.cmd ci
npm.cmd run build -- --base=/static/
cd ..
```

The Docker build repeats dependency installation and frontend compilation.
Do not upload your virtual environment or local database.

```powershell
git add -- backend frontend Dockerfile .dockerignore .gitignore .gitattributes README.md ACCEPTANCE.md DEPLOYMENT.md
git diff --cached --stat
git diff --cached
git commit -m "Fix analytics and prepare deployment"
git push
```

Review the staged files before committing. Keep passwords, connection strings,
.env files and SQLite databases out of Git. If the branch has no upstream, run
`git branch --show-current`, then
`git push -u origin YOUR_BRANCH` with that name. Do not force push.

## 2. Create a Neon database

1. Create/sign into [Neon](https://neon.com/) and select the Free plan.
2. Create a project and a database for this installation.
3. Choose a region close to the Render service region.
4. In **Connect**, select the database and role and copy the PostgreSQL URL.
   Prefer a direct, non-pooler connection for this small installation because
   the same connection also applies migrations on startup.
5. Preserve TLS options such as `sslmode=require`. Keep the URL private.

The hosted database starts empty. Existing local projects/users are not copied.
Use fresh hosted accounts for the multi-PC role test.

Neon advertises a Free plan without a fixed expiry or credit-card requirement.
It still has usage/storage limits: check your dashboard, especially if uploading
evidence. See [current pricing](https://neon.com/pricing) and
[connection instructions](https://neon.com/docs/connect/connect-from-any-app).

## 3. Create the Render web service

Follow [Render's deploy flow](https://render.com/docs/your-first-deploy):

1. Sign into Render, connect GitHub and authorize the project repository.
2. Choose **New > Web Service** and select the repository and pushed branch.
3. Choose the **Docker** runtime and the **Free** instance.
4. Leave **Root Directory** empty; both frontend and backend must be in the
   root Docker build context. Dockerfile path: `./Dockerfile`.
5. Leave Docker command overrides empty. The Dockerfile builds React and
   `backend/start-production.sh` starts the app.
6. Add the environment variables in the next section.
7. Set the health check path to `/api/v1/health/` and deploy.

See [Docker on Render](https://render.com/docs/docker).
A separate frontend service is unnecessary for this repository.

## 4. Set environment variables

| Variable | Value |
| --- | --- |
| DATABASE_URL | Private Neon PostgreSQL URL, retaining TLS options |
| DJANGO_DEBUG | 0 |
| DJANGO_SECRET_KEY | A new random secret for this deployment |
| DJANGO_ALLOWED_HOSTS | Exact assigned Render hostname; no scheme or trailing slash |

Generate the secret in your own terminal, then copy it only into Render:

```powershell
.\backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(64))"
```

Example allowed host: `projecttrack-abc.onrender.com`.
Use the actual assigned hostname, including any generated suffix. Update it
and redeploy if needed. Keep Render's supplied PORT; the startup script uses it.
Do not run Django's development server in the live service.

On startup, the container applies migrations, creates missing role groups,
collects static assets and starts Gunicorn. Check these stages in the logs.
React, API and Admin share HTTPS, so this layout needs no cross-origin setup.

## 5. Create the first hosted administrator

Wait for successful migrations first. Render Free does not provide an
interactive service shell, so create the administrator from your PC by
connecting to the SAME hosted Neon database.

In **PowerShell 7**, from the project root:

```powershell
$env:DATABASE_URL = Read-Host 'Neon connection string' -MaskInput
try {
    .\backend\.venv\Scripts\python.exe backend/manage.py createsuperuser
} finally {
    Remove-Item Env:DATABASE_URL
}
```

This targets Neon while DATABASE_URL is set, then restores normal local
SQLite selection by removing that temporary variable. Use new credentials.
If your terminal does not support -MaskInput, use PowerShell 7.

Open the HTTPS app URL and sign in. Open **Administration > New employee**
to create each tester's account, then assign their group on the user edit page:

- Project Managers
- Project Officers
- Reviewers
- Auditors

Only trusted administrators need staff access. Appoint a manager to a project;
the manager grants employee project access and assigns tasks.
Do not run seed_demo on the live database unless fictional sample records
are specifically wanted.

## 6. Verify from separate PCs

- HTTPS app, health endpoint and styled Admin pages load.
- Admin creates accounts and appoints a project manager.
- Manager grants membership and assigns different tasks to two officers.
- Each officer sees only their own assignments and submissions.
- Reviewer approves or requests correction; auditor can inspect authorized
  finances/history but cannot edit the project.
- Removing membership blocks both the project page and its direct API URLs.
- CSV, Excel, PDF and evidence downloads work with the correct permissions.
- AI workspace: choose a started project with a positive budget and active
  task/milestone. Record completion and run nonzero scenario inputs. Check
  results change without changing the saved project budget.
- Closed projects explain why simulations are disabled.
- Complete a new task and inspect dated report charts. Older completions
  without timestamps are excluded from weekly metrics.
- Open a project's **Team chat** in two separate accounts. Send a message and
  a work file; verify automatic refresh and download. Remove one member and
  confirm both their conversation and file access are blocked.
- Redeploy once and verify users, projects and evidence remain. Evidence
  bytes live in PostgreSQL, not an ephemeral upload directory.

## 7. Free-plan constraints and alternatives

Render Free sleeps after 15 idle minutes, has 750 free service hours per
workspace/month, and loses local filesystem writes on restart/redeploy.
Its free PostgreSQL expires after 30 days. Use Neon for durable project
records rather than a Render-local SQLite database. Free hosting is intended
for hobby/testing use. Check bandwidth/build allowances before deployment.
[Render Free documentation](https://render.com/docs/free)

| Option | Suitability for this project |
| --- | --- |
| Render Free + Neon Free | Recommended for the university multi-PC test; current Docker setup fits directly. |
| Koyeb Free + Neon | Another Docker option: one free 512 MB service, sleeps after idle time. Account/card verification and selected plan can involve holds/charges; verify onboarding before choosing it for a zero-cost requirement. |
| Railway Free + Neon | Docker alternative with $1 monthly resource credit; services stop when it is exhausted. Better for occasional tests than sustained use. |

Sources: [Koyeb instances](https://www.koyeb.com/docs/reference/instances),
[Koyeb billing](https://www.koyeb.com/docs/faqs/pricing),
[Railway Free plan](https://docs.railway.com/pricing/free-plan).

## 8. AI and reminders: actual scope

The bundled logistic/linear forecast runs locally on the server; no OpenAI or
other AI API key is needed. It is trained on synthetic data and is not validated
for real company decisions. Scenarios are deterministic what-if calculations.
The UI shows missing inputs, input source and stale-report warnings.
A missing/corrupt model leaves core work, reports and scenarios available.

The inbox generates deadline reminders on refresh. Background scheduled
execution of send_deadline_reminders needs a separately configured scheduler;
a sleeping free web service does not provide an always-running worker.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| DisallowedHost / HTTP 400 | DJANGO_ALLOWED_HOSTS must exactly match the browser hostname. |
| Database connection/migration error | Neon URL, database role, TLS options and database availability. |
| Blank page or missing styling | Docker context is repository root; frontend build uses --base=/static/; collectstatic completes. |
| Cannot sign in with a local account | The live Neon database is separate. Create a hosted admin using step 5. |
| CSRF 403 | Use the same HTTPS hostname for frontend and API; do not mix HTTP/custom domains during login. |
| Forecast unavailable | Read its specific reasons; check start date, active work, budget, project state and model file. |
| First request takes longer | Free service may be waking from idle; wait for startup. |
| No automated reminders while nobody is online | Inbox refresh works; background scheduling requires separate setup. |
