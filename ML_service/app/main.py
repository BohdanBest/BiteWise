import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.endpoints import router as api_router
from app.core import config
from app.core.model_handler import get_recognition_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Прогріваємо та завантажуємо модель один раз на старті сервісу
    get_recognition_service()
    yield


app = FastAPI(
    title="BiteWise ML Service",
    description="API для розпізнавання страв по фотографії та оцінки ваги порції",
    version="2.0.0",
    lifespan=lifespan,
)

allow_all = config.ALLOWED_CORS_ORIGINS == ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.ALLOWED_CORS_ORIGINS,
    allow_credentials=not allow_all,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/")
async def root():
    return {"message": "BiteWise ML Service is running!"}


@app.get("/health")
async def health_check():
    service = get_recognition_service()
    return {
        "status": "ok",
        "model_used": service.model_used,
        "device": str(service.device),
        "num_classes": len(service.food_classes) if service.food_classes else 1000,
    }
