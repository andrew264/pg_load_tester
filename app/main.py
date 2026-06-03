from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, status
from sqlmodel import SQLModel
from sqlalchemy import text
from app.database import engine
from app.routers import products, users, cart, orders, inventory

@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI lifespan context manager:
    1. Initializes database tables on startup using async engine's run_sync.
    2. Disposes the connection pool on shutdown to release PostgreSQL connections cleanly.
    """
    async with engine.begin() as conn:
        # Create all tables if they do not exist
        await conn.run_sync(SQLModel.metadata.create_all)
    
    yield
    
    # Clean shutdown of connection pools
    await engine.dispose()

app = FastAPI(
    title="E-Commerce Stress Testing Suite API",
    version="1.0.0",
    lifespan=lifespan
)

# Register routers with prefix /api/v1
app.include_router(products.router, prefix="/api/v1")
app.include_router(users.router, prefix="/api/v1")
app.include_router(cart.router, prefix="/api/v1")
app.include_router(orders.router, prefix="/api/v1")
app.include_router(inventory.router, prefix="/api/v1")

@app.get("/health")
async def health_check():
    """
    Health check endpoint:
    - Verifies connectivity by executing 'SELECT version();'.
    - Exposes PostgreSQL server details.
    - Exposes current connection pool statistics from SQLAlchemy's QueuePool.
    """
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT version();"))
            version_str = result.scalar()
            
        pool = engine.pool
        pool_stats = {
            "pool_size": pool.size(),
            "checked_in": pool.checkedin(),
            "checked_out": pool.checkedout(),
            "overflow": pool.overflow()
        }
        
        return {
            "status": "healthy",
            "postgres_version": version_str,
            "pool_stats": pool_stats
        }
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Database connection unhealthy: {str(e)}"
        )
