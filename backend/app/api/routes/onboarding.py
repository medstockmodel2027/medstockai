from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.onboarding import (
    OnboardingConfirmRequest,
    OnboardingConfirmResponse,
    OnboardingPreviewResponse,
)
from app.services.onboarding import (
    MAX_ONBOARDING_UPLOAD_BYTES,
    OnboardingTooLargeError,
    OnboardingValidationError,
    build_onboarding_csv_template_content,
    confirm_onboarding_rows,
    preview_onboarding_file,
)

router = APIRouter(prefix="/onboarding", tags=["Pilot Onboarding & Opening Stock"])


@router.get(
    "/template",
    status_code=status.HTTP_200_OK,
    summary="Download pilot medicine & opening stock onboarding CSV template",
)
def download_onboarding_template() -> Response:
    return Response(
        content=build_onboarding_csv_template_content(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="pilot_onboarding_template.csv"',
        },
    )


@router.post(
    "/preview",
    response_model=OnboardingPreviewResponse,
    status_code=status.HTTP_200_OK,
    summary="Stage A: Preview and validate pilot onboarding CSV or XLSX",
    description=(
        "Validates Medicine Master, opening stock, batch numbers, expiry dates, and supplier metadata "
        "from CSV or .xlsx workbooks. Reports total, ready, duplicate, rejected, and missing-information rows."
    ),
)
async def preview_onboarding(
    file: UploadFile = File(..., description="UTF-8 CSV or .xlsx onboarding spreadsheet"),
    db: Session = Depends(get_db),
) -> OnboardingPreviewResponse:
    file_bytes = await file.read(MAX_ONBOARDING_UPLOAD_BYTES + 1)
    try:
        return preview_onboarding_file(db, file_bytes=file_bytes, filename=file.filename)
    except OnboardingTooLargeError as exc:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=str(exc),
        ) from exc
    except OnboardingValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc


@router.post(
    "/confirm",
    response_model=OnboardingConfirmResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Stage B: Confirm pilot onboarding import",
    description="Saves validated Medicine Master, Batch, and OPENING_STOCK ledger entries with full accounting.",
)
def confirm_onboarding(
    payload: OnboardingConfirmRequest,
    db: Session = Depends(get_db),
) -> OnboardingConfirmResponse:
    return confirm_onboarding_rows(db, payload)
