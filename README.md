# E-Commerce Backend Stress-Testing Suite

A high-concurrency, production-realistic backend stress-testing environment for an e-commerce platform using Python 3.14, FastAPI, SQLModel, PostgreSQL 18, and `httpx`.

---

## 🛠️ Tech Stack & Architecture
- **FastAPI**: Asynchronous web framework with lifespan database setup/teardown.
- **SQLModel / SQLAlchemy**: Object-relational mapping with high-concurrency safe locks (`SELECT FOR UPDATE` deadlock prevention).
- **PostgreSQL 18**: High-performance relational database storage.
- **uv**: Ultrafast Python package resolver and virtual environment manager.
- **httpx**: Asynchronous client for driving request generation.
- **rich**: Terminal styling, dashboard tables, and progress indicators.

---

## ⚙️ Configuration (`config.toml`)

Control database connection parameters and default test configurations in the root directory:

```toml
[database]
# Make sure to specify the credentials corresponding to your PostgreSQL instance
url = "postgresql+asyncpg://postgres:password@localhost:5432/tlinsy"

[test_params]
workers = 50
duration = 60
base_url = "http://localhost:8000"
```

---

## 🚀 Commands Guide

### 1. Database Setup (Docker)
Ensure your PostgreSQL container is running:
```bash
# Start your PostgreSQL container
docker start tlinsy_db

# Check the port and health of the database container
docker ps --filter "name=tlinsy_db"
```

### 2. Install Project Dependencies
Use `uv` to resolve and prepare the environment automatically:
```bash
uv sync
```

### 3. Seed Database
Wipes the existing schemas and seeds fresh high-volume test data (Categories, Products, Users, Carts, and Items) using naive UTC timestamps to avoid serialization mismatch:
```bash
uv run python seed.py
```
*Creates 10 categories, 500 products (with 5,000–50,000 inventory items each), 1000 users, and pre-populates carts.*

### 4. Run the API Server
Start the Uvicorn ASGI server to handle e-commerce operations:
```bash
uv run uvicorn app.main:app --host 0.0.0.0 --port 8000
```

### 5. Execute the Stress Load Test
Run the concurrent HTTP client workers to generate realistic traffic patterns (GET products, cart updates, checkouts, and order status updates):
```bash
# Run with defaults specified in config.toml
uv run python stress.py

# Run with custom overrides (e.g. 100 concurrent workers for 2 minutes)
uv run python stress.py --workers 100 --duration 120 --base-url http://localhost:8000
```

### 6. Reset Inventory (On-the-fly)
When conducting back-to-back high-concurrency runs, reset product stock instantly without re-seeding the entire database:
```bash
curl -X POST http://localhost:8000/api/v1/inventory/reset
```

---

## 📈 Monitoring Live Stats

During execution, `stress.py` outputs a live, auto-refreshing performance dashboard:
```
                                            Stress Test Status - LIVE STATS                                            
┏━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━┓
┃ Scenario            ┃  Total Requests ┃  Success ┃  Failure ┃ p50 (ms) ┃ p95 (ms) ┃ p99 (ms) ┃ Errors Breakdown ┃
┡━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━┩
│ GET_products        │            7811 │     7808 │        3 │    105.1 │    426.1 │    692.8 │ NetworkError:3   │
│ GET_product_detail  │            2906 │     2904 │        2 │    100.4 │    412.7 │    665.7 │ NetworkError:2   │
│ GET_cart            │            1917 │     1917 │        0 │    112.6 │    443.2 │    668.0 │ -                │
│ POST_cart_item      │            1958 │     1957 │        1 │    138.4 │    498.5 │    795.2 │ NetworkError:1   │
│ GET_order_history   │             1910 │     1909 │        1 │    107.3 │    436.8 │    643.9 │ NetworkError:1   │
│ POST_checkout       │             1873 │      787 │     1086 │    136.0 │    484.7 │    778.5 │ 400:1086         │
│ PATCH_order_status  │              946 │      946 │        0 │    140.1 │    435.6 │    777.6 │ -                │
└─────────────────────┴─────────────────┴──────────┴──────────┴──────────┴──────────┴──────────┴──────────────────┘
```
