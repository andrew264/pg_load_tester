import uuid
from decimal import Decimal
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select, delete, SQLModel
from sqlalchemy import text
from app.database import get_session
from app.models import (
    Cart, CartItem, Order, OrderItem, Product, Inventory,
    OrderCreate, OrderResponse, OrderItemResponse, OrderStatus
)

router = APIRouter(prefix="/orders", tags=["orders"])

class OrderStatusUpdate(SQLModel):
    status: OrderStatus

@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def checkout(
    payload: OrderCreate,
    session: AsyncSession = Depends(get_session)
):
    """
    Checkout flow (Single Transaction):
    1. Lock cart items & products.
    2. Sort and lock inventory rows using SELECT FOR UPDATE to prevent deadlocks and overselling.
    3. Validate stock availability.
    4. Reserve quantities (increment reserved_qty).
    5. Save order & items, clear the cart.
    """
    # 1. Fetch user's cart
    cart_query = select(Cart).where(Cart.user_id == payload.user_id)
    cart_res = await session.execute(cart_query)
    cart = cart_res.scalars().first()
    if not cart:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cart not found for user"
        )

    # 2. Get cart items and price
    items_query = (
        select(CartItem, Product.price)
        .join(Product, CartItem.product_id == Product.id)
        .where(CartItem.cart_id == cart.id)
    )
    items_res = await session.execute(items_query)
    cart_items = items_res.all()
    if not cart_items:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot checkout: User cart is empty"
        )

    # Sort product IDs to establish a deterministic locking order and avoid deadlocks
    product_ids = sorted([item.CartItem.product_id for item in cart_items])

    try:
        # 3. Lock relevant inventory rows with SELECT FOR UPDATE
        inv_query = (
            select(Inventory)
            .where(Inventory.product_id.in_(product_ids))
            .order_by(Inventory.product_id)
            .with_for_update()
        )
        inv_res = await session.execute(inv_query)
        inventories = {inv.product_id: inv for inv in inv_res.scalars().all()}

        order_total = Decimal("0.00")
        items_to_create = []

        # Validate stock and compute total
        for cart_item, price in cart_items:
            product_id = cart_item.product_id
            inv = inventories.get(product_id)
            if not inv:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Inventory record missing for product {product_id}"
                )

            # Available qty = physical qty - currently reserved qty
            available_qty = inv.qty - inv.reserved_qty
            if available_qty < cart_item.qty:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Product {product_id} is out of stock. "
                        f"Requested: {cart_item.qty}, Available: {available_qty}"
                    )
                )

            # Reserve quantity
            inv.reserved_qty += cart_item.qty
            
            # Subtotal calculation
            subtotal = cart_item.qty * price
            order_total += subtotal
            items_to_create.append((product_id, cart_item.qty, price))

        # 4. Create the order
        order = Order(
            user_id=payload.user_id,
            status=OrderStatus.PENDING,
            total=order_total
        )
        session.add(order)
        await session.flush()  # Populate order.id

        # 5. Populate order items
        order_items_objs = []
        for product_id, qty, price in items_to_create:
            order_item = OrderItem(
                order_id=order.id,
                product_id=product_id,
                qty=qty,
                unit_price=price
            )
            session.add(order_item)
            order_items_objs.append(order_item)

        # 6. Clear user's cart items
        clear_cart_query = delete(CartItem).where(CartItem.cart_id == cart.id)
        await session.execute(clear_cart_query)

        await session.commit()

        return OrderResponse(
            id=order.id,
            user_id=order.user_id,
            status=order.status,
            total=order.total,
            created_at=order.created_at,
            items=[
                OrderItemResponse(
                    id=item.id,
                    product_id=item.product_id,
                    qty=item.qty,
                    unit_price=item.unit_price
                )
                for item in order_items_objs
            ]
        )

    except Exception as e:
        await session.rollback()
        if isinstance(e, HTTPException):
            raise e
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Checkout failed: {str(e)}"
        )

@router.get("/{id}", response_model=OrderResponse)
async def get_order(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_session)
):
    """
    Get order details by ID, including order items.
    """
    order_query = select(Order).where(Order.id == id)
    order_res = await session.execute(order_query)
    order = order_res.scalars().first()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found"
        )

    items_query = select(OrderItem).where(OrderItem.order_id == id)
    items_res = await session.execute(items_query)
    items = items_res.scalars().all()

    return OrderResponse(
        id=order.id,
        user_id=order.user_id,
        status=order.status,
        total=order.total,
        created_at=order.created_at,
        items=[
            OrderItemResponse(
                id=item.id,
                product_id=item.product_id,
                qty=item.qty,
                unit_price=item.unit_price
            )
            for item in items
        ]
    )

@router.get("/user/{user_id}", response_model=List[OrderResponse])
async def get_user_orders(
    user_id: uuid.UUID,
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100),
    session: AsyncSession = Depends(get_session)
):
    """
    Get paginated order history for a specific user, sorted from newest to oldest.
    """
    query = (
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(text("created_at DESC"))
        .offset(offset)
        .limit(limit)
    )
    result = await session.execute(query)
    orders = result.scalars().all()

    order_responses = []
    for order in orders:
        items_query = select(OrderItem).where(OrderItem.order_id == order.id)
        items_res = await session.execute(items_query)
        items = items_res.scalars().all()

        order_responses.append(
            OrderResponse(
                id=order.id,
                user_id=order.user_id,
                status=order.status,
                total=order.total,
                created_at=order.created_at,
                items=[
                    OrderItemResponse(
                        id=item.id,
                        product_id=item.product_id,
                        qty=item.qty,
                        unit_price=item.unit_price
                    )
                    for item in items
                ]
            )
        )
    return order_responses

@router.patch("/{id}/status", response_model=OrderResponse)
async def update_order_status(
    id: uuid.UUID,
    payload: OrderStatusUpdate,
    session: AsyncSession = Depends(get_session)
):
    """
    Update order status.
    If transitioning from PENDING:
    - To CONFIRMED or SHIPPED: Deduct inventory physical quantity and release reservation.
    - To CANCELLED: Release reservation.
    """
    order_query = select(Order).where(Order.id == id)
    order_res = await session.execute(order_query)
    order = order_res.scalars().first()
    if not order:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Order not found"
        )

    # If status is the same, just return
    if order.status == payload.status:
        return await get_order(id=id, session=session)

    items_query = select(OrderItem).where(OrderItem.order_id == id)
    items_res = await session.execute(items_query)
    order_items = items_res.scalars().all()

    try:
        # Check transition from PENDING to process inventory change
        if order.status == OrderStatus.PENDING:
            product_ids = sorted([item.product_id for item in order_items])
            
            # Lock inventories for update
            if product_ids:
                inv_query = (
                    select(Inventory)
                    .where(Inventory.product_id.in_(product_ids))
                    .order_by(Inventory.product_id)
                    .with_for_update()
                )
                inv_res = await session.execute(inv_query)
                inventories = {inv.product_id: inv for inv in inv_res.scalars().all()}

                for item in order_items:
                    inv = inventories.get(item.product_id)
                    if not inv:
                        continue
                    
                    if payload.status in (OrderStatus.CONFIRMED, OrderStatus.SHIPPED):
                        # Finalize purchase: decrease physical inventory and release reservation
                        inv.qty = max(0, inv.qty - item.qty)
                        inv.reserved_qty = max(0, inv.reserved_qty - item.qty)
                    elif payload.status == OrderStatus.CANCELLED:
                        # Release reservation back to available pool
                        inv.reserved_qty = max(0, inv.reserved_qty - item.qty)
                    
                    inv.updated_at = text("NOW()")

        order.status = payload.status
        await session.commit()
        
        # Return full updated representation
        return OrderResponse(
            id=order.id,
            user_id=order.user_id,
            status=order.status,
            total=order.total,
            created_at=order.created_at,
            items=[
                OrderItemResponse(
                    id=item.id,
                    product_id=item.product_id,
                    qty=item.qty,
                    unit_price=item.unit_price
                )
                for item in order_items
            ]
        )

    except Exception as e:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Status update failed: {str(e)}"
        )
