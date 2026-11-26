import io
import json
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch
from PIL import Image, UnidentifiedImageError
from torchvision import models, transforms

from app.core import config

logger = logging.getLogger("bitewise.ml")

preprocess = transforms.Compose([
    transforms.Resize(256),
    transforms.CenterCrop(224),
    transforms.ToTensor(),
    transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]),
])


def _load_json(path: Path) -> Any:
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def _select_device() -> torch.device:
    if torch.cuda.is_available():
        return torch.device("cuda:0")
    if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def _extract_state_dict(checkpoint: Any) -> Dict[str, torch.Tensor]:
    if isinstance(checkpoint, dict) and "model_state_dict" in checkpoint:
        return checkpoint["model_state_dict"]
    return checkpoint


def _build_model(
    arch: str,
    num_classes: int,
    pretrained: bool = False,
    dropout: float = 0.2,
    use_sequential_fc: bool = False,
) -> torch.nn.Module:
    if arch == "resnet18":
        weights = models.ResNet18_Weights.DEFAULT if pretrained else None
        net = models.resnet18(weights=weights)
        in_features = net.fc.in_features
        if use_sequential_fc:
            setattr(
                net,
                "fc",
                torch.nn.Sequential(
                    torch.nn.Dropout(p=dropout),
                    torch.nn.Linear(in_features, num_classes),
                ),
            )
        else:
            net.fc = torch.nn.Linear(in_features, num_classes)
        return net
    if arch == "mobilenet_v3_large":
        weights = models.MobileNet_V3_Large_Weights.DEFAULT if pretrained else None
        net = models.mobilenet_v3_large(weights=weights)
        last_layer = net.classifier[3]
        assert isinstance(last_layer, torch.nn.Linear)
        net.classifier[2] = torch.nn.Dropout(p=dropout, inplace=True)
        net.classifier[3] = torch.nn.Linear(last_layer.in_features, num_classes)
        return net

    weights = models.EfficientNet_B0_Weights.DEFAULT if pretrained else None
    net = models.efficientnet_b0(weights=weights)
    if num_classes != 1000:
        last_layer = net.classifier[1]
        assert isinstance(last_layer, torch.nn.Linear)
        net.classifier = torch.nn.Sequential(
            torch.nn.Dropout(p=dropout, inplace=True),
            torch.nn.Linear(last_layer.in_features, num_classes),
        )
    return net


class FoodRecognitionService:
    """Інкапсулює завантаження PyTorch-моделі, інференс та оцінку ваги порції."""

    def __init__(self) -> None:
        self.device = _select_device()
        self.base_weights: Dict[str, int] = _load_json(config.BASE_WEIGHTS_PATH) or {}
        self.food_classes: Optional[List[str]] = None
        self.model: Optional[torch.nn.Module] = None
        self.model_used: str = "Uninitialized"
        self.architecture: str = "efficientnet_b0"
        self.is_custom_model: bool = False
        self.load_model()

    def _resolve_model_paths(self) -> Tuple[Optional[Path], Optional[Path], str]:
        mode = config.MODEL_MODE
        if mode == "food20" and config.FOOD20_WEIGHTS_PATH.exists():
            return config.FOOD20_WEIGHTS_PATH, config.FOOD20_CLASSES_PATH, "Food-20 Fine-Tuned"
        if mode == "food101" and config.FOOD101_WEIGHTS_PATH.exists():
            return config.FOOD101_WEIGHTS_PATH, config.FOOD101_CLASSES_PATH, "Food-101 Custom"

        # auto: пріоритет новішій моделі Food-20, інакше fallback на Food-101
        if config.FOOD20_WEIGHTS_PATH.exists() and config.FOOD20_CLASSES_PATH.exists():
            return config.FOOD20_WEIGHTS_PATH, config.FOOD20_CLASSES_PATH, "Food-20 Fine-Tuned"
        if config.FOOD101_WEIGHTS_PATH.exists() and config.FOOD101_CLASSES_PATH.exists():
            return config.FOOD101_WEIGHTS_PATH, config.FOOD101_CLASSES_PATH, "Food-101 Custom"
        return None, None, "ImageNet Default"

    def load_model(self) -> None:
        weights_path, classes_path, label = self._resolve_model_paths()

        if weights_path and classes_path and weights_path.exists() and classes_path.exists():
            loaded_classes = _load_json(classes_path)
            if not isinstance(loaded_classes, list) or not loaded_classes:
                raise ValueError(f"Некоректний файл класів: {classes_path}")
            self.food_classes = [str(c) for c in loaded_classes]
            num_classes = len(self.food_classes)

            raw_ckpt = torch.load(weights_path, map_location="cpu", weights_only=True)
            arch = "efficientnet_b0"
            dropout = 0.2
            if isinstance(raw_ckpt, dict):
                arch = str(raw_ckpt.get("architecture", arch))
                dropout = float(raw_ckpt.get("dropout", dropout))
            state_dict = _extract_state_dict(raw_ckpt)
            use_seq_fc = "fc.1.weight" in state_dict

            # Передаємо pretrained=False, щоб не тягнути ImageNet-ваги з інтернету при старті
            model = _build_model(
                arch=arch,
                num_classes=num_classes,
                pretrained=False,
                dropout=dropout,
                use_sequential_fc=use_seq_fc,
            )
            model.load_state_dict(state_dict)
            model.to(self.device)
            model.eval()
            self.model = model
            self.architecture = arch
            self.is_custom_model = True
            self.model_used = f"{label} ({arch})"
            logger.info("Завантажено модель %s (%d класів) на %s", self.model_used, num_classes, self.device)
        else:
            model = _build_model(arch="efficientnet_b0", num_classes=1000, pretrained=True)
            model.to(self.device)
            model.eval()
            self.model = model
            self.is_custom_model = False
            self.model_used = "ImageNet Default"
            logger.warning("Локальної моделі не знайдено. Використовується базова EfficientNet-B0 (ImageNet).")

    def estimate_weight(self, image_bytes: bytes, class_name: str) -> int:
        base_weight = self.base_weights.get(class_name, config.DEFAULT_WEIGHT_GRAMS)
        np_arr = np.frombuffer(image_bytes, np.uint8)
        img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
        if img is None:
            return base_weight

        height, width = img.shape[:2]
        max_dim = config.GRABCUT_MAX_DIM
        if max(height, width) > max_dim:
            scale = max_dim / float(max(height, width))
            new_w = max(16, int(width * scale))
            new_h = max(16, int(height * scale))
            img = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
            height, width = img.shape[:2]

        total_area = width * height
        if total_area == 0:
            return base_weight

        mask = np.zeros((height, width), np.uint8)
        rect = (
            max(1, int(width * 0.05)),
            max(1, int(height * 0.05)),
            max(2, int(width * 0.90)),
            max(2, int(height * 0.90)),
        )
        bgd_model = np.zeros((1, 65), np.float64)
        fgd_model = np.zeros((1, 65), np.float64)

        try:
            cv2.grabCut(
                img,
                mask,
                rect,
                bgd_model,
                fgd_model,
                config.GRABCUT_ITERATIONS,
                cv2.GC_INIT_WITH_RECT,
            )
            fg_mask = np.where((mask == cv2.GC_BGD) | (mask == cv2.GC_PR_BGD), 0, 1).astype("uint8")
            food_area = int(np.sum(fg_mask))
        except Exception as exc:
            logger.warning("Помилка GrabCut для %s: %s", class_name, exc)
            return base_weight

        area_ratio = food_area / float(total_area)
        typical_ratio = 0.50
        estimated_weight = base_weight * (area_ratio / typical_ratio)
        estimated_weight = max(config.MIN_WEIGHT_GRAMS, min(config.MAX_WEIGHT_GRAMS, estimated_weight))
        return int(round(estimated_weight))

    def recognize(self, image_bytes: bytes) -> Dict[str, Any]:
        if self.model is None:
            raise RuntimeError("ML-модель не ініціалізована.")

        try:
            image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("Некоректний або пошкоджений файл зображення.") from exc

        input_tensor = preprocess(image)
        assert isinstance(input_tensor, torch.Tensor)
        input_batch = input_tensor.unsqueeze(0).to(self.device)

        with torch.no_grad():
            logits = self.model(input_batch)
            probabilities = torch.nn.functional.softmax(logits[0], dim=0).cpu()

        top_k = min(config.TOP_K, probabilities.shape[0])
        top_probs, top_indices = torch.topk(probabilities, k=top_k)

        class_id = int(top_indices[0].item())
        confidence = float(top_probs[0].item())

        result: Dict[str, Any] = {
            "class_id": class_id,
            "confidence": round(confidence, 4),
            "model_used": self.model_used,
        }

        if not self.is_custom_model or not self.food_classes:
            result["warning"] = "Використовується базова модель ImageNet (повертає номер класу з 1000)."
            return result

        top_predictions = [
            {
                "class_id": int(idx.item()),
                "class_name": self.food_classes[int(idx.item())],
                "confidence": round(float(prob.item()), 4),
            }
            for prob, idx in zip(top_probs, top_indices)
        ]
        result["top_predictions"] = top_predictions

        if confidence < config.CONFIDENCE_THRESHOLD:
            result["class_name"] = "unknown/not_food"
            result["warning"] = "Низька впевненість моделі. Можливо, це не їжа або страва поза підтримуваними класами."
            result["estimated_weight_grams"] = 0
        else:
            class_name = self.food_classes[class_id]
            result["class_name"] = class_name
            result["estimated_weight_grams"] = self.estimate_weight(image_bytes, class_name)

        return result


_service: Optional[FoodRecognitionService] = None


def get_recognition_service() -> FoodRecognitionService:
    global _service
    if _service is None:
        _service = FoodRecognitionService()
    return _service


def estimate_weight(image_bytes: bytes, class_name: str) -> int:
    return get_recognition_service().estimate_weight(image_bytes, class_name)


def recognize_food(image_bytes: bytes) -> Dict[str, Any]:
    return get_recognition_service().recognize(image_bytes)
