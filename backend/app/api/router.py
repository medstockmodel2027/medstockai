from fastapi import APIRouter
from app.api.routes import batches, health, medicines, transactions

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(medicines.router)
api_router.include_router(batches.router)
api_router.include_router(transactions.router)

