# UFC Fight Prediction & Analytics Platform

[![CI](https://github.com/brendes6/UFC-Fight-Outcome-Prediction-System/actions/workflows/ci.yml/badge.svg)](https://github.com/brendes6/UFC-Fight-Outcome-Prediction-System/actions/workflows/ci.yml)

![Go](https://img.shields.io/badge/Go-00ADD8?logo=go&logoColor=white)
![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![ONNX](https://img.shields.io/badge/ONNX-005CED?logo=onnx&logoColor=white)
![MLflow](https://img.shields.io/badge/MLflow-0194E2?logo=mlflow&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?logo=react&logoColor=61DAFB)
![Google Cloud](https://img.shields.io/badge/Google%20Cloud%20Run-4285F4?logo=googlecloud&logoColor=white)

This project is a full-stack ML platform that predicts UFC fight outcomes (winner, finish method, probabilities)
from an automated data pipeline, an ensemble of neural networks, and a low-latency Go serving layer.
It tracks retraining runs in MLflow and ingests live odds to find
fights where the platform and models disagree with the market.

## Motivation

This project began as a simple stats dashboard I built to learn Pandas, then grew into an
end-to-end system as a way to learn machine learning, backend engineering, and MLOps at once -
built around a sport I follow closely. Turning it into a low-latency prediction service with a
real data and retraining pipeline let me practice a broad set of production engineering skills on
a problem I genuinely care about.

**Live demo:** https://ufc.brendandesjardins.fyi/

![UFC App demo](docs/demo.gif)

---

## Architecture

```mermaid
flowchart TB
    User([User]) --> FE["React Frontend<br/>(Vercel)"]
    FE -->|"POST /predict<br/>GET /upcoming, /previous"| API["Go + Gin API<br/>(Cloud Run)"]

    API <-->|"cache matchups (6h TTL)"| Redis[("Redis")]
    API -->|"fighter stats,<br/>upcoming / previous"| PG[("PostgreSQL")]
    API -->|"load active bundle<br/>+ scaler on startup"| GCS[("GCS<br/>model bundles")]
    API --> ENS{{"Four-NN ensemble"}}

    subgraph Jobs["Scheduled Cloud Run Jobs"]
        Scraper["fight-scraper<br/>(BeautifulSoup)"]
        Odds["odds-scraper"]
        Retrain["mlflow-retraining<br/>(weekly)"]
    end

    UFCStats[("ufcstats.com")] --> Scraper --> PG
    OddsAPI[("The Odds API")] --> Odds --> PG
    PG -->|"training data"| Retrain
    Retrain -->|"experiment tracking"| MLflow[("MLflow")]
    Retrain -->|"stage complete candidate"| GCS
```

## Tech stack

| Layer      | Technologies |
| ---------- | ------------ |
| Serving    | Go, Gin, ONNX Runtime, Redis |
| ML         | PyTorch, scikit-learn, ONNX |
| MLOps      | MLflow, Google Cloud Storage (model registry) |
| Data       | PostgreSQL (pgx), BeautifulSoup, The Odds API |
| Frontend   | React, MUI, Vite (deployed on Vercel) |
| Infra      | Docker, Google Cloud Run, Google Cloud Storage |

## How a prediction works

1. The frontend sends a red/blue fighter matchup to `POST /predict`.
2. The API checks **Redis** for a cached result (entries are namespaced by serving-model version and have a 6-hour TTL).
3. On a miss, it fetches both fighters' stats from **PostgreSQL** concurrently (goroutines).
4. It engineers **143 point-in-time features** for fight predictions.
   (differentials, Elo, recent form, defense, KD/control history, and bout context) and
   scales them with the production `StandardScaler` parameters loaded from GCS.
5. Four neural networks run concurrently; their class probabilities are averaged.
6. The result — win probability and most likely finish method (KO/TKO, submission, decision) —
   is cached and returned.


## Machine learning

- **Neural-network ensemble.** Four PyTorch networks use different seeds with the same
  architecture (GELU, batch norm, dropout, 256→128→64→32→6). Their probability
  vectors receive equal weight.
- **Chronological evaluation.** Fitting, early-stopping, and scored event blocks are separate.
  Release artifacts are refit on newer history and need prospective validation.
- **Mixup regularization.** Synthetic samples that interpolate feature/label pairs smooth decision
  boundaries and reduce overfitting on tabular data.
- Training uses AdamW, cosine-annealing warm restarts, label smoothing, and early stopping.

## Data & MLOps pipeline

- **Scraping.** A scheduled Cloud Run job scrapes fighter statistics and fight results from
  ufcstats.com, cleans them, engineers features, and writes them to PostgreSQL. It also records
  predictions for upcoming cards and scores past predictions for live accuracy tracking.
- **Odds & edge.** A second job pulls live bookmaker lines from The Odds API, removes the vig to
  get market-implied win probabilities, and flags fights where the model's win probability is
  meaningfully higher than the market's (the model **edge**).
- **Retraining.** The MLflow retraining job fits four NNs, logs a chronological
  backtest, then refits a release bundle on newer history. Every candidate is tracked in **MLflow**.
- **Publishing.** Training registers candidates in MLflow. `publish_model.py` uploads a selected
  run's four ONNX files and scaler in GCS. Publishing
  does not replace the running model by itself. The existing mixed-model bundle is retained for rollback with the previous backend image.

## Repository structure

```
backend/            Go + Gin prediction API — ONNX inference, PostgreSQL reads, Redis cache
fight-scraper/      BeautifulSoup pipeline: scrape -> clean -> feature-engineer -> PostgreSQL
odds-scraper/       Bookmaker odds ingestion + model-edge computation
mlflow-retraining/  PyTorch training and MLflow tracking
frontend/           React + MUI app (Vercel)
```

## Design decisions

- **Go + ONNX for serving.** Models are trained in Python and exported to ONNX, then served from a
  compiled Go binary. This keeps inference fast and decouples the serving layer from the training
  stack; goroutines fan out PostgreSQL reads, GCS model loads, and per-model inference concurrently.
- **Ensemble over a single model.** Averaging networks trained with different seeds reduces
  dependence on a single initialization.
- **PostgreSQL as the system of record.** Fighters, fights, and prediction cards are inherently
  relational, so they live in a normalized Postgres schema — typed columns and primary keys for
  fighter and fight rows, plus JSONB for the loosely-structured upcoming/previous cards. The Go
  backend reads through a `pgx` connection pool with Redis as a cache-aside layer in front, and
  schema changes are versioned as `goose` migrations.
- **Scaler versioned with the model.** Shipping preprocessing parameters atomically with the model
  removes a common and hard-to-debug source of training/serving skew.

## Local development

Each service is independently containerized (see each directory's `Dockerfile`). A
`docker-compose.yml` brings up local **PostgreSQL** and **Redis**, and the `Makefile` wraps the
common database tasks:

```
make db-up       # start Postgres + Redis
make db-migrate  # apply schema migrations (db/migrations, goose)
make db-reset    # tear down volumes and rebuild the schema from scratch
```

After `make db-up && make db-migrate` you have an empty, fully-migrated schema. The scraper and
odds jobs write through the same `DATABASE_URL`, so running them (or pointing `DATABASE_URL` at a
populated database) fills the tables; in production they run on a schedule against Cloud SQL.

Services read their connection string from `DATABASE_URL`
(e.g. `postgres://ufc:ufc@localhost:5432/ufc?sslmode=disable`). The Go backend additionally loads
models from GCS at startup, and the odds job needs an `ODDS_API_KEY`. Per-service dependencies live
in each service's `requirements.txt` (Python) or `go.mod` (Go).

## Testing

Unit tests cover the deterministic core of each service, and a GitHub Actions workflow
([`ci.yml`](.github/workflows/ci.yml)) runs them on every push and pull request:

- **Backend (Go):** softmax, scaler-metadata parsing/validation, and feature engineering — `cd backend && go test ./...`
- **Frontend (React):** fighter-tag normalization and the API client — `cd frontend && npm test`
- **Scraper (Python):** point-in-time feature history and parsing — `pytest fight-scraper`
- **ML (Python):** training and serving feature-contract order — `pytest mlflow-retraining`

The suite deliberately targets pure logic (no network or database), so it stays fast and
deterministic; the I/O layers (GCS, PostgreSQL, Redis, scraping) are left to integration testing.


## License

[MIT](LICENSE)
