import uuid
from typing import Optional, List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from app.database import get_session
from app.models import Product, ProductCreate, ProductResponse, ProductDetailResponse, Inventory

router = APIRouter(prefix="/products", tags=["products"])

@router.get("", response_model=List[ProductResponse])
async def list_products(
    category_id: Optional[uuid.UUID] = None,
    price_min: Optional[float] = None,
    price_max: Optional[float] = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=1000),
    session: AsyncSession = Depends(get_session)
):
    """
    List products with pagination and filters.
    Utilizes composite index on (category_id, price) for optimized filtering.
    """
    query = select(Product)
    if category_id is not None:
        query = query.where(Product.category_id == category_id)
    if price_min is not None:
        query = query.where(Product.price >= price_min)
    if price_max is not None:
        query = query.where(Product.price <= price_max)
    
    # Pagination
    query = query.offset(offset).limit(limit)
    
    result = await session.execute(query)
    products = result.scalars().all()
    return products

@router.get("/{id}", response_model=ProductDetailResponse)
async def get_product(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_session)
):
    """
    Retrieve product detail combined with current available inventory quantity.
    """
    # Outer join ensures that we still return the product even if inventory does not exist
    query = select(Product, Inventory.qty).outerjoin(
        Inventory, Product.id == Inventory.product_id
    ).where(Product.id == id)
    
    result = await session.execute(query)
    row = result.first()
    
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found"
        )
    
    product, inventory_qty = row
    return ProductDetailResponse(
        id=product.id,
        name=product.name,
        description=product.description,
        price=product.price,
        category_id=product.category_id,
        created_at=product.created_at,
        inventory_qty=inventory_qty if inventory_qty is not None else 0
    )

@router.post("", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(
    payload: ProductCreate,
    session: AsyncSession = Depends(get_session)
):
    """
    Create a new product. Also automatically inserts an inventory row to ensure consistency.
    """
    product = Product(
        name=payload.name,
        description=payload.description,
        price=payload.price,
        category_id=payload.category_id
    )
    session.add(product)
    await session.commit()
    await session.refresh(product)
    
    # Initialize default inventory row
    inventory = Inventory(product_id=product.id, qty=0, reserved_qty=0)
    session.add(inventory)
    await session.commit()
    
    return product
