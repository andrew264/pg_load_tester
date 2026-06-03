import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from app.database import get_session
from app.models import Inventory, InventoryResponse, InventoryUpdate

router = APIRouter(prefix="/inventory", tags=["inventory"])

@router.get("/{product_id}", response_model=InventoryResponse)
async def get_inventory(
    product_id: uuid.UUID,
    session: AsyncSession = Depends(get_session)
):
    """
    Get inventory detail for a specific product.
    """
    query = select(Inventory).where(Inventory.product_id == product_id)
    result = await session.execute(query)
    inv = result.scalars().first()
    if not inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Inventory record not found"
        )
    return inv

@router.patch("/{product_id}", response_model=InventoryResponse)
async def adjust_inventory(
    product_id: uuid.UUID,
    payload: InventoryUpdate,
    session: AsyncSession = Depends(get_session)
):
    """
    Adjust the physical quantity of stock (qty) for a product.
    """
    if payload.qty < 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantity cannot be negative"
        )

    # Acquire lock on the inventory row before updating
    query = select(Inventory).where(Inventory.product_id == product_id).with_for_update()
    result = await session.execute(query)
    inv = result.scalars().first()
    if not inv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Inventory record not found"
        )

    inv.qty = payload.qty
    await session.commit()
    await session.refresh(inv)
    return inv

@router.post("/reset", status_code=status.HTTP_200_OK)
async def reset_all_inventory(
    session: AsyncSession = Depends(get_session)
):
    """
    Bulk-reset all inventory rows to 50000 with 0 reserved_qty
    to prevent out-of-stock checkouts during sustained stress runs.
    """
    from sqlalchemy import text
    await session.execute(text("UPDATE inventory SET qty = 50000, reserved_qty = 0"))
    await session.commit()
    return {"message": "All inventory quantities reset successfully to 50000"}
