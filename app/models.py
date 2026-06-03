import uuid
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Optional
from sqlmodel import SQLModel, Field
from sqlalchemy import UniqueConstraint, CheckConstraint, Index, Numeric, text, String

class OrderStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    SHIPPED = "shipped"
    CANCELLED = "cancelled"

def utc_now_naive() -> datetime:
    """Helper to return a timezone-naive UTC datetime to prevent asyncpg timezone conflicts."""
    return datetime.now(timezone.utc).replace(tzinfo=None)

# --- User Table ---
class User(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    email: str = Field(unique=True, index=True, sa_type=String(255))
    hashed_password: str = Field(sa_type=String(255))
    created_at: datetime = Field(default_factory=utc_now_naive)
    is_active: bool = Field(default=True)

# --- Category Table ---
class Category(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(unique=True, index=True, sa_type=String(100))
    slug: str = Field(unique=True, index=True, sa_type=String(100))

# --- Product Table ---
class Product(SQLModel, table=True):
    __table_args__ = (
        Index("ix_product_category_price", "category_id", "price"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(index=True, sa_type=String(255))
    description: str = Field(default="", sa_type=String(1000))
    price: Decimal = Field(sa_type=Numeric(10, 2))
    category_id: uuid.UUID = Field(foreign_key="category.id", index=True)
    created_at: datetime = Field(default_factory=utc_now_naive)

# --- Inventory Table ---
class Inventory(SQLModel, table=True):
    __table_args__ = (
        CheckConstraint("qty >= 0", name="qty_non_negative"),
        CheckConstraint("reserved_qty >= 0", name="reserved_qty_non_negative"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    product_id: uuid.UUID = Field(foreign_key="product.id", unique=True, index=True)
    qty: int = Field(default=0)
    reserved_qty: int = Field(default=0)
    updated_at: datetime = Field(default_factory=utc_now_naive)

# --- Cart Table ---
class Cart(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", unique=True, index=True)
    created_at: datetime = Field(default_factory=utc_now_naive)

# --- CartItem Table ---
class CartItem(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint("cart_id", "product_id", name="uq_cart_product"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    cart_id: uuid.UUID = Field(foreign_key="cart.id", index=True)
    product_id: uuid.UUID = Field(foreign_key="product.id", index=True)
    qty: int = Field(default=1)

# --- Order Table ---
class Order(SQLModel, table=True):
    __table_args__ = (
        Index("ix_order_user_created_desc", "user_id", text("created_at DESC")),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    status: OrderStatus = Field(default=OrderStatus.PENDING, sa_type=String(20))
    total: Decimal = Field(sa_type=Numeric(10, 2))
    created_at: datetime = Field(default_factory=utc_now_naive)

# --- OrderItem Table ---
class OrderItem(SQLModel, table=True):
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    order_id: uuid.UUID = Field(foreign_key="order.id", index=True)
    product_id: uuid.UUID = Field(foreign_key="product.id", index=True)
    qty: int = Field(default=1)
    unit_price: Decimal = Field(sa_type=Numeric(10, 2))


# --- API Pydantic Schemas for Requests/Responses ---
class ProductCreate(SQLModel):
    name: str
    description: str = ""
    price: Decimal
    category_id: uuid.UUID

class ProductResponse(SQLModel):
    id: uuid.UUID
    name: str
    description: str
    price: Decimal
    category_id: uuid.UUID
    created_at: datetime

class ProductDetailResponse(SQLModel):
    id: uuid.UUID
    name: str
    description: str
    price: Decimal
    category_id: uuid.UUID
    created_at: datetime
    inventory_qty: int

class UserRegister(SQLModel):
    email: str
    password: str

class UserResponse(SQLModel):
    id: uuid.UUID
    email: str
    created_at: datetime
    is_active: bool

class CartItemCreate(SQLModel):
    product_id: uuid.UUID
    qty: int

class CartItemDetail(SQLModel):
    product_id: uuid.UUID
    product_name: str
    qty: int
    price: Decimal
    subtotal: Decimal

class CartResponse(SQLModel):
    cart_id: uuid.UUID
    user_id: uuid.UUID
    items: list[CartItemDetail]
    total: Decimal

class OrderCreate(SQLModel):
    user_id: uuid.UUID

class OrderItemResponse(SQLModel):
    id: uuid.UUID
    product_id: uuid.UUID
    qty: int
    unit_price: Decimal

class OrderResponse(SQLModel):
    id: uuid.UUID
    user_id: uuid.UUID
    status: OrderStatus
    total: Decimal
    created_at: datetime
    items: list[OrderItemResponse] = []

class InventoryResponse(SQLModel):
    product_id: uuid.UUID
    qty: int
    reserved_qty: int
    updated_at: datetime

class InventoryUpdate(SQLModel):
    qty: int
