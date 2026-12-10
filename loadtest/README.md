# Load test (Locust)

A load test sends many requests at the same time, like a busy day, and measures
how fast the API answers and when it starts to struggle.

`locustfile.py` simulates two kinds of users at once:

| User | Share | What it does |
|---|---|---|
| `CheckoutService` | 80% | The shop's checkout: `POST /score/return` (dry run) every 1 to 3 s, with the API key |
| `Analyst` | 20% | Logs in once, then opens the review queue, customers, analytics and System health every 2 to 6 s |
| `PasswordGuesser` | off | Only when named: wrong passwords non-stop, to show the login rate limit |

Every scoring request uses a real, random order item from the database, so the
API does the full work (checks, history, features, model, SHAP reasons).
Requests are dry runs, so you can run the test again and again.

## Run it (Windows PowerShell, Docker)

The stack must be running with data (`docker compose up -d`, and the setup job done once).

**With the web UI** (good for watching live charts):

```powershell
docker compose --profile loadtest up --build loadtest
```

Open http://localhost:8089, set **Number of users** = 50 and **Ramp up** = 2, click
**Start**. Watch the "Charts" tab. Stop with Ctrl+C in PowerShell.

**Headless, with a saved report** (what `docs/results/load_test.md` used):

```powershell
docker compose --profile loadtest run --rm loadtest -f /mnt/locust/locustfile.py --host http://api:8000 --headless -u 50 -r 5 -t 2m --csv /mnt/locust/results/u50 --html /mnt/locust/results/u50.html CheckoutService Analyst
```

The report is in `loadtest/results/u50.html` (open it in a browser).

**See the rate limiter work** (1 user guessing passwords for 30 seconds):

```powershell
docker compose --profile loadtest run --rm loadtest -f /mnt/locust/locustfile.py --host http://api:8000 --headless -u 1 -r 1 -t 30s PasswordGuesser
```

About 10 requests get `401` (wrong password), then everything else gets `429 Too
Many Requests` until the minute is over. Open the dashboard's **Health** page:
the "Refused: too many" number goes up.

**More workers.** The API runs 1 worker process in docker compose. To try 4:
change the `api` command in `docker-compose.yml` to add `"--workers", "4"` (and
remove `"--reload"`, which only works with 1 worker), then `docker compose up -d api`.

## What the numbers mean

- **RPS**: requests per second the API answered.
- **p50 (median)**: half of the requests were faster than this.
- **p95**: 95 of 100 requests were faster. This is what users feel on a bad moment,
  so targets are set on p95, not on the average.
- **Failures**: anything that was not a 2xx answer (except the 404/409 cases the
  test expects).
