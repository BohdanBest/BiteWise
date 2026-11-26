from typing import List, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from app.core import config
from app.core.model_handler import recognize_food

router = APIRouter()


class TopPrediction(BaseModel):
    class_id: int
    class_name: str
    confidence: float


class RecognitionResponse(BaseModel):
    class_id: int
    class_name: Optional[str] = None
    confidence: float
    estimated_weight_grams: Optional[int] = None
    model_used: str
    warning: Optional[str] = None
    top_predictions: Optional[List[TopPrediction]] = None
    filename: Optional[str] = None


@router.post("/recognize", response_model=RecognitionResponse)
async def recognize_image(file: UploadFile = File(...)):
    """Ендпоінт для завантаження зображення і розпізнавання їжі."""
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Файл має бути зображенням (image/*).")

    contents = await file.read()
    if not contents:
        raise HTTPException(status_code=400, detail="Завантажений файл порожній.")

    if len(contents) > config.MAX_IMAGE_SIZE_BYTES:
        max_mb = config.MAX_IMAGE_SIZE_BYTES // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"Розмір зображення перевищує ліміт {max_mb} МБ.")

    try:
        # Виконуємо CPU/MPS-інференс та GrabCut у threadpool, щоб не блокувати event loop FastAPI
        result = await run_in_threadpool(recognize_food, contents)
        result["filename"] = file.filename
        return result
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Помилка обробки файлу: {exc}") from exc
