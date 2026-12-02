from fastapi import APIRouter

from ..schemas import Health

router = APIRouter(tags=["Saúde"])


@router.get("/health", response_model=Health)
def health():
    return {"status": "ok"}
