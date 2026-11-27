from fastapi import APIRouter
from app.api.routes import (
    batches,
    forecasts,
    health,
    medicines,
    onboarding,
    purchase_recommendations,
    purchases,
    reconciliation,
    risks,
    sales,
    transactions,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(medicines.router)
api_router.include_router(batches.router)
api_router.include_router(transactions.router)
api_router.include_router(purchases.router)
api_router.include_router(sales.router)
api_router.include_router(risks.router)
api_router.include_router(forecasts.router)
api_router.include_router(purchase_recommendations.router)
api_router.include_router(onboarding.router)
api_router.include_router(reconciliation.router)

