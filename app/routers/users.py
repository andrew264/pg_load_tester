import uuid
import asyncio
import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select
from app.database import get_session
from app.models import User, UserRegister, UserResponse, Cart

router = APIRouter(prefix="/users", tags=["users"])

def hash_password(password: str) -> str:
    """Synchronous CPU-bound password hashing using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")

@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: UserRegister,
    session: AsyncSession = Depends(get_session)
):
    """
    Register a new user. Automatically hashes the password asynchronously via asyncio.to_thread
    and instantiates an empty Cart for the user within a single transaction.
    """
    # Check if email is already taken
    existing_user_query = select(User).where(User.email == payload.email)
    existing_user_res = await session.execute(existing_user_query)
    if existing_user_res.scalars().first():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email is already registered"
        )

    # Hash the password asynchronously to keep FastAPI event loop free
    hashed_pwd = await asyncio.to_thread(hash_password, payload.password)
    
    new_user = User(email=payload.email, hashed_password=hashed_pwd)
    session.add(new_user)
    await session.flush()  # Populate new_user.id
    
    # Create the user's Cart
    new_cart = Cart(user_id=new_user.id)
    session.add(new_cart)
    
    await session.commit()
    await session.refresh(new_user)
    return new_user

@router.get("/{id}", response_model=UserResponse)
async def get_user(
    id: uuid.UUID,
    session: AsyncSession = Depends(get_session)
):
    """
    Retrieve user detail by ID.
    """
    user_query = select(User).where(User.id == id)
    user_res = await session.execute(user_query)
    user = user_res.scalars().first()
    
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    return user
