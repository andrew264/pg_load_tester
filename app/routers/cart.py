import uuid
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, delete
from app.database import get_session
from app.models import Cart, CartItem, CartItemCreate, CartResponse, CartItemDetail, Product

router = APIRouter(prefix="/cart", tags=["cart"])

@router.get("/{user_id}", response_model=CartResponse)
async def get_cart(
    user_id: uuid.UUID,
    session: AsyncSession = Depends(get_session)
):
    """
    Retrieve user cart items, including product details, subtotals, and total price.
    """
    cart_query = select(Cart).where(Cart.user_id == user_id)
    cart_res = await session.execute(cart_query)
    cart = cart_res.scalars().first()
    if not cart:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart not found"
        )

    # Perform join to pull product names and prices to calculate subtotals
    query = (
        select(CartItem, Product.name, Product.price)
        .join(Product, CartItem.product_id == Product.id)
        .where(CartItem.cart_id == cart.id)
    )
    result = await session.execute(query)
    rows = result.all()

    items = []
    total = 0
    for cart_item, name, price in rows:
        subtotal = cart_item.qty * price
        total += subtotal
        items.append(
            CartItemDetail(
                product_id=cart_item.product_id,
                product_name=name,
                qty=cart_item.qty,
                price=price,
                subtotal=subtotal
            )
        )

    return CartResponse(
        cart_id=cart.id,
        user_id=cart.user_id,
        items=items,
        total=total
    )

@router.post("/{user_id}/items", response_model=CartItemDetail)
async def upsert_cart_item(
    user_id: uuid.UUID,
    payload: CartItemCreate,
    session: AsyncSession = Depends(get_session)
):
    """
    Add or update (upsert) an item in the user's cart.
    """
    if payload.qty <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quantity must be greater than 0"
        )

    cart_query = select(Cart).where(Cart.user_id == user_id)
    cart_res = await session.execute(cart_query)
    cart = cart_res.scalars().first()
    if not cart:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart not found"
        )

    product_query = select(Product).where(Product.id == payload.product_id)
    product_res = await session.execute(product_query)
    product = product_res.scalars().first()
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Product not found"
        )

    # Look for existing cart item
    item_query = select(CartItem).where(
        CartItem.cart_id == cart.id,
        CartItem.product_id == payload.product_id
    )
    item_res = await session.execute(item_query)
    cart_item = item_res.scalars().first()

    if cart_item:
        # Upsert: overwrite current quantity with the new quantity
        cart_item.qty = payload.qty
    else:
        cart_item = CartItem(
            cart_id=cart.id,
            product_id=payload.product_id,
            qty=payload.qty
        )
        session.add(cart_item)

    await session.commit()
    
    return CartItemDetail(
        product_id=cart_item.product_id,
        product_name=product.name,
        qty=cart_item.qty,
        price=product.price,
        subtotal=cart_item.qty * product.price
    )

@router.delete("/{user_id}/items/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_cart_item(
    user_id: uuid.UUID,
    product_id: uuid.UUID,
    session: AsyncSession = Depends(get_session)
):
    """
    Remove an item from the user's cart.
    """
    cart_query = select(Cart).where(Cart.user_id == user_id)
    cart_res = await session.execute(cart_query)
    cart = cart_res.scalars().first()
    if not cart:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart not found"
        )

    delete_query = delete(CartItem).where(
        CartItem.cart_id == cart.id,
        CartItem.product_id == product_id
    )
    await session.execute(delete_query)
    await session.commit()
