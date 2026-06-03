import asyncio
import uuid
import random
from datetime import datetime, timezone
from decimal import Decimal
from faker import Faker
import bcrypt
from sqlalchemy import insert
from sqlmodel import SQLModel
from rich.console import Console
from rich.table import Table

from app.database import engine, async_session_factory
from app.models import Category, Product, Inventory, User, Cart, CartItem, utc_now_naive

async def seed_data():
    console = Console()
    console.print("[bold green]Starting Database Seeding...[/bold green]")

    fake = Faker()

    # Step 1: Ensure schemas are created cleanly by dropping old tables first
    async with engine.begin() as conn:
        console.print("Dropping existing tables and re-creating schema...")
        await conn.run_sync(SQLModel.metadata.drop_all)
        await conn.run_sync(SQLModel.metadata.create_all)

    async with async_session_factory() as session:
        # Step 2: Seed Categories
        console.print("Generating 10 Categories...")
        categories_data = [
            {
                "id": uuid.uuid4(),
                "name": f"Category {i}",
                "slug": f"category-{i}"
            }
            for i in range(1, 11)
        ]
        await session.execute(insert(Category), categories_data)

        # Step 3: Seed Products
        console.print("Generating 500 Products...")
        products_data = []
        for i in range(1, 501):
            category = random.choice(categories_data)
            price = Decimal(f"{random.uniform(1.0, 999.0):.2f}")
            products_data.append({
                "id": uuid.uuid4(),
                "name": f"Product {i}",
                "description": f"Standard description for product {i} under category {category['name']}.",
                "price": price,
                "category_id": category["id"],
                "created_at": utc_now_naive()
            })
        await session.execute(insert(Product), products_data)

        # Step 4: Seed Inventory (one row for each product, qty 5000-50000)
        console.print("Generating Inventory rows for all products...")
        inventories_data = [
            {
                "id": uuid.uuid4(),
                "product_id": prod["id"],
                "qty": random.randint(5000, 50000),
                "reserved_qty": 0,
                "updated_at": utc_now_naive()
            }
            for prod in products_data
        ]
        await session.execute(insert(Inventory), inventories_data)

        # Step 5: Seed 1000 Users
        # Optimization: Pre-hash password once to prevent 1000 blocking hashing calculations (extremely slow)
        console.print("Pre-hashing dummy user password...")
        dummy_pwd = "password123"
        hashed_pwd = bcrypt.hashpw(dummy_pwd.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

        console.print("Generating 1000 Users...")
        users_data = []
        emails_seen = set()
        while len(users_data) < 1000:
            email = fake.unique.email()
            if email not in emails_seen:
                emails_seen.add(email)
                users_data.append({
                    "id": uuid.uuid4(),
                    "email": email,
                    "hashed_password": hashed_pwd,
                    "created_at": utc_now_naive(),
                    "is_active": True
                })
        await session.execute(insert(User), users_data)

        # Step 6: Create a Cart for each user
        console.print("Creating user shopping carts...")
        carts_data = [
            {
                "id": uuid.uuid4(),
                "user_id": usr["id"],
                "created_at": utc_now_naive()
            }
            for usr in users_data
        ]
        await session.execute(insert(Cart), carts_data)

        # Step 7: Pre-load CartItems for 200 users
        console.print("Pre-loading CartItems for 200 random users...")
        cart_items_data = []
        selected_carts = random.sample(carts_data, 200)
        for cart in selected_carts:
            # 1 to 5 random items
            num_items = random.randint(1, 5)
            selected_products = random.sample(products_data, num_items)
            for prod in selected_products:
                cart_items_data.append({
                    "id": uuid.uuid4(),
                    "cart_id": cart["id"],
                    "product_id": prod["id"],
                    "qty": random.randint(1, 3)
                })
        await session.execute(insert(CartItem), cart_items_data)

        # Commit everything to the database
        console.print("Committing transaction...")
        await session.commit()
        console.print("[bold green]Database Seeding Completed Successfully![/bold green]\n")

        # Print summary using Rich
        table = Table(title="Database Seeding Summary", show_header=True, header_style="bold magenta")
        table.add_column("Entity / Table", style="cyan")
        table.add_column("Rows Inserted", style="green", justify="right")

        table.add_row("Categories", str(len(categories_data)))
        table.add_row("Products", str(len(products_data)))
        table.add_row("Inventory", str(len(inventories_data)))
        table.add_row("Users", str(len(users_data)))
        table.add_row("Carts", str(len(carts_data)))
        table.add_row("CartItems (Preloaded)", str(len(cart_items_data)))

        console.print(table)

if __name__ == "__main__":
    asyncio.run(seed_data())
