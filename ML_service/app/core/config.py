import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"

# Режим моделі: "auto" (використовує food20, якщо натренована, інакше food101), "food20" або "food101"
MODEL_MODE = os.getenv("ML_MODEL_MODE", "auto").lower()

FOOD20_WEIGHTS_PATH = Path(os.getenv("ML_FOOD20_WEIGHTS_PATH", str(MODELS_DIR / "efficientnet_food20.pth")))
FOOD20_CLASSES_PATH = Path(os.getenv("ML_FOOD20_CLASSES_PATH", str(MODELS_DIR / "food20_classes.json")))

FOOD101_WEIGHTS_PATH = Path(os.getenv("ML_FOOD101_WEIGHTS_PATH", str(MODELS_DIR / "efficientnet_food101.pth")))
FOOD101_CLASSES_PATH = Path(os.getenv("ML_FOOD101_CLASSES_PATH", str(MODELS_DIR / "food101_classes.json")))

BASE_WEIGHTS_PATH = Path(os.getenv("ML_BASE_WEIGHTS_PATH", str(MODELS_DIR / "food_base_weights.json")))

# Параметри інференсу та оцінки ваги
CONFIDENCE_THRESHOLD = float(os.getenv("ML_CONFIDENCE_THRESHOLD", "0.50"))
TOP_K = int(os.getenv("ML_TOP_K", "3"))
GRABCUT_MAX_DIM = int(os.getenv("ML_GRABCUT_MAX_DIM", "256"))
GRABCUT_ITERATIONS = int(os.getenv("ML_GRABCUT_ITERATIONS", "5"))
MIN_WEIGHT_GRAMS = 10
MAX_WEIGHT_GRAMS = 1500
DEFAULT_WEIGHT_GRAMS = 250

# Обмеження на завантаження файлів (10 МБ)
MAX_IMAGE_SIZE_BYTES = int(os.getenv("ML_MAX_IMAGE_SIZE_BYTES", str(10 * 1024 * 1024)))
ALLOWED_CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("ML_CORS_ORIGINS", "*").split(",")
    if origin.strip()
]
