import argparse
import asyncio
import sys
import time
import math
import random
from collections import defaultdict
import httpx
from rich.console import Console
from rich.table import Table

from app.database import engine, async_session_factory
from app.models import User, Product, Category
from sqlmodel import select

# Shared Console
console = Console()

# Target Scenario Configuration
SCENARIOS = [
    "GET_products",
    "GET_product_detail",
    "GET_cart",
    "POST_cart_item",
    "GET_order_history",
    "POST_checkout",
    "PATCH_order_status"
]
# Approx weights: 40%, 15%, 10%, 10%, 10%, 10%, 5%
WEIGHTS = [40, 15, 10, 10, 10, 10, 5]

def choose_scenario() -> str:
    return random.choices(SCENARIOS, weights=WEIGHTS)[0]

class StatsCollector:
    """Thread/Task-safe stats collection for request count, latency, success, and error codes."""
    def __init__(self):
        self.scenarios = SCENARIOS
        self.latencies = {name: [] for name in self.scenarios}
        self.success_count = {name: 0 for name in self.scenarios}
        self.error_count = {name: 0 for name in self.scenarios}
        self.status_codes = {name: defaultdict(int) for name in self.scenarios}

    def record(self, scenario: str, latency: float, success: bool, status_code: str | int):
        self.latencies[scenario].append(latency)
        if success:
            self.success_count[scenario] += 1
        else:
            self.error_count[scenario] += 1
        self.status_codes[scenario][status_code] += 1

def calculate_percentile(latencies: list[float], percentile: float) -> float:
    """Calculate percentile in milliseconds."""
    if not latencies:
        return 0.0
    sorted_latencies = sorted(latencies)
    idx = math.ceil((percentile / 100.0) * len(sorted_latencies)) - 1
    idx = max(0, min(idx, len(sorted_latencies) - 1))
    return sorted_latencies[idx] * 1000.0  # Convert to ms

def print_summary_table(stats: StatsCollector, elapsed: float, is_final: bool = False):
    """Formats and prints the live or final stats summary table."""
    status_label = "[bold green]FINAL SUMMARY[/bold green]" if is_final else "[bold yellow]LIVE STATS[/bold yellow]"
    table = Table(
        title=f"Stress Test Status - {status_label}",
        show_header=True,
        header_style="bold magenta",
        expand=True
    )
    table.add_column("Scenario", style="cyan")
    table.add_column("Total Requests", justify="right", style="white")
    table.add_column("Success", justify="right", style="green")
    table.add_column("Failure", justify="right", style="red")
    table.add_column("p50 (ms)", justify="right", style="blue")
    table.add_column("p95 (ms)", justify="right", style="blue")
    table.add_column("p99 (ms)", justify="right", style="blue")
    table.add_column("Errors Breakdown", style="yellow")

    total_requests = 0
    total_success = 0
    total_failures = 0

    for name in stats.scenarios:
        success = stats.success_count[name]
        failures = stats.error_count[name]
        reqs = success + failures
        
        total_requests += reqs
        total_success += success
        total_failures += failures

        lats = stats.latencies[name]
        p50 = calculate_percentile(lats, 50)
        p95 = calculate_percentile(lats, 95)
        p99 = calculate_percentile(lats, 99)

        # Build status code breakdown for errors
        errors_list = []
        for code, count in stats.status_codes[name].items():
            if code not in (200, 201, 204):
                errors_list.append(f"{code}:{count}")
        errors_breakdown = ", ".join(errors_list) if errors_list else "-"

        table.add_row(
            name,
            str(reqs),
            str(success),
            str(failures),
            f"{p50:.1f}",
            f"{p95:.1f}",
            f"{p99:.1f}",
            errors_breakdown
        )

    # Compute overall RPS
    overall_rps = total_requests / elapsed if elapsed > 0 else 0.0

    console.print(table)
    console.print(f"[bold]Duration:[/bold] {elapsed:.2f}s")
    console.print(f"[bold]Total Requests:[/bold] {total_requests}  |  [bold green]Success:[/bold green] {total_success}  |  [bold red]Failures:[/bold red] {total_failures}")
    console.print(f"[bold green]Overall RPS:[/bold green] {overall_rps:.2f} req/s\n")

async def load_ids():
    """Load sample user, product, and category IDs from database to randomize scenarios."""
    async with async_session_factory() as session:
        user_ids = (await session.execute(select(User.id))).scalars().all()
        product_ids = (await session.execute(select(Product.id))).scalars().all()
        category_ids = (await session.execute(select(Category.id))).scalars().all()
        return (
            [str(uid) for uid in user_ids],
            [str(pid) for pid in product_ids],
            [str(cid) for cid in category_ids]
        )

async def worker_loop(
    worker_id: int,
    client: httpx.AsyncClient,
    user_ids: list[str],
    product_ids: list[str],
    category_ids: list[str],
    recent_order_ids: list[str],
    stats: StatsCollector,
    stop_event: asyncio.Event
):
    # Introduce tiny jitter to prevent synchronization storms
    await asyncio.sleep(random.uniform(0.0, 0.2))

    while not stop_event.is_set():
        scenario = choose_scenario()

        # Fallback to GET products if we don't have order IDs yet for patching
        if scenario == "PATCH_order_status" and not recent_order_ids:
            scenario = "GET_products"

        start_time = time.perf_counter()
        success = False
        status_code = "Exception"

        try:
            if scenario == "GET_products":
                params = {
                    "offset": random.randint(0, 50),
                    "limit": random.randint(10, 50)
                }
                if random.random() < 0.5:
                    if category_ids and random.random() < 0.5:
                        params["category_id"] = random.choice(category_ids)
                    if random.random() < 0.5:
                        params["price_min"] = round(random.uniform(1.0, 100.0), 2)
                        params["price_max"] = round(random.uniform(101.0, 999.0), 2)

                resp = await client.get("/api/v1/products", params=params)
                status_code = resp.status_code
                if resp.status_code == 200:
                    success = True

            elif scenario == "GET_product_detail":
                pid = random.choice(product_ids)
                resp = await client.get(f"/api/v1/products/{pid}")
                status_code = resp.status_code
                if resp.status_code == 200:
                    success = True

            elif scenario == "GET_cart":
                uid = random.choice(user_ids)
                resp = await client.get(f"/api/v1/cart/{uid}")
                status_code = resp.status_code
                if resp.status_code == 200:
                    success = True

            elif scenario == "POST_cart_item":
                uid = random.choice(user_ids)
                pid = random.choice(product_ids)
                qty = random.randint(1, 3)
                resp = await client.post(
                    f"/api/v1/cart/{uid}/items",
                    json={"product_id": pid, "qty": qty}
                )
                status_code = resp.status_code
                if resp.status_code in (200, 201):
                    success = True

            elif scenario == "GET_order_history":
                uid = random.choice(user_ids)
                resp = await client.get(f"/api/v1/orders/user/{uid}")
                status_code = resp.status_code
                if resp.status_code == 200:
                    success = True

            elif scenario == "POST_checkout":
                uid = random.choice(user_ids)
                resp = await client.post(
                    "/api/v1/orders",
                    json={"user_id": uid}
                )
                status_code = resp.status_code
                if resp.status_code == 201:
                    success = True
                    order_data = resp.json()
                    order_id = order_data.get("id")
                    if order_id:
                        recent_order_ids.append(order_id)
                        # Keep list bounded
                        if len(recent_order_ids) > 1000:
                            recent_order_ids.pop(0)
                else:
                    success = False

            elif scenario == "PATCH_order_status":
                oid = random.choice(recent_order_ids)
                status_val = random.choice(["confirmed", "shipped", "cancelled"])
                resp = await client.patch(
                    f"/api/v1/orders/{oid}/status",
                    json={"status": status_val}
                )
                status_code = resp.status_code
                if resp.status_code == 200:
                    success = True

        except httpx.RequestError as exc:
            status_code = "NetworkError"
            success = False
        except Exception as exc:
            status_code = "Exception"
            success = False

        latency = time.perf_counter() - start_time
        stats.record(scenario, latency, success, status_code)

async def monitor_loop(stats: StatsCollector, start_time: float, stop_event: asyncio.Event):
    """Periodically prints live progress table every 10 seconds."""
    while not stop_event.is_set():
        try:
            await asyncio.sleep(10)
            if stop_event.is_set():
                break
            console.clear()
            elapsed = time.perf_counter() - start_time
            print_summary_table(stats, elapsed, is_final=False)
        except asyncio.CancelledError:
            break

import tomllib
from pathlib import Path

async def main():
    # Load defaults from config.toml if present
    config_path = Path(__file__).resolve().parent / "config.toml"
    default_workers = 50
    default_duration = 60
    default_base_url = "http://localhost:8000"

    if config_path.exists():
        try:
            with open(config_path, "rb") as f:
                config_data = tomllib.load(f)
                test_params = config_data.get("test_params", {})
                default_workers = test_params.get("workers", default_workers)
                default_duration = test_params.get("duration", default_duration)
                default_base_url = test_params.get("base_url", default_base_url)
        except Exception:
            pass

    parser = argparse.ArgumentParser(description="E-Commerce API Stress Tester")
    parser.add_argument("--workers", type=int, default=default_workers, help="Number of concurrent workers")
    parser.add_argument("--duration", type=int, default=default_duration, help="Test duration in seconds")
    parser.add_argument("--base-url", type=str, default=default_base_url, help="FastAPI Base URL")
    args = parser.parse_args()

    console.print(f"[bold cyan]Loading setup parameters from Database...[/bold cyan]")
    try:
        user_ids, product_ids, category_ids = await load_ids()
    except Exception as e:
        console.print(f"[bold red]Failed to load IDs from DB: {e}[/bold red]")
        console.print("Ensure you have run: [bold]uv run python seed.py[/bold]")
        sys.exit(1)

    if not user_ids or not product_ids:
        console.print("[bold red]No user or product data found. Please run the seeder: uv run python seed.py[/bold red]")
        sys.exit(1)

    console.print(f"Loaded {len(user_ids)} User IDs, {len(product_ids)} Product IDs.")
    console.print(f"Starting test targeting {args.base_url} with {args.workers} workers for {args.duration}s...")

    stats = StatsCollector()
    recent_order_ids = []
    stop_event = asyncio.Event()

    # Configure httpx limits & timeouts
    limits = httpx.Limits(max_keepalive_connections=args.workers, max_connections=args.workers * 2)
    timeout = httpx.Timeout(10.0, connect=5.0)

    start_time = time.perf_counter()

    async with httpx.AsyncClient(base_url=args.base_url, limits=limits, timeout=timeout) as client:
        # Spawn worker tasks
        tasks = [
            asyncio.create_task(
                worker_loop(i, client, user_ids, product_ids, category_ids, recent_order_ids, stats, stop_event)
            )
            for i in range(args.workers)
        ]
        
        # Start periodic console logger
        monitor_task = asyncio.create_task(monitor_loop(stats, start_time, stop_event))

        try:
            await asyncio.sleep(args.duration)
        except KeyboardInterrupt:
            console.print("\n[bold red]Load test interrupted by KeyboardInterrupt! Gracefully exiting...[/bold red]")
        finally:
            stop_event.set()
            monitor_task.cancel()
            # Wait for all tasks to stop
            await asyncio.gather(*tasks, return_exceptions=True)

    elapsed_time = time.perf_counter() - start_time
    console.clear()
    print_summary_table(stats, elapsed_time, is_final=True)
    
    # Dispose engine pools
    await engine.dispose()

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        console.print("\n[bold red]Interrupted. Exiting.[/bold red]")
