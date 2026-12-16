"""
Fruit detection with the YOLOv5 "simplefruits" model (classes: apple, banana, orange).

Three detectors with the same methods (detect, detect_in_workspace, detect_workspace_image):
- FruitDetector:          .pt file with PyTorch / YOLOv5 (torch.hub; internet needed the first time)
- FruitDetectorTorch:     backwards-compatible alias for FruitDetector
- FruitDetectorRoboflow:  the Roboflow web service (internet needed for every image)
The model file is not in git; see FRUIT_MODEL_FILE in config.py.
"""
import os
from dataclasses import dataclass

import cv2
import numpy as np

from libraries.vision.markers_detection import get_workspace_transform

FRUIT_CLASSES = ("apple", "banana", "orange")


@dataclass
class Detection:
    """One detected fruit."""
    label: str            # "apple", "banana" or "orange"
    confidence: float     # 0..1
    box: tuple            # (x1, y1, x2, y2) in pixels of the camera image
    center: tuple         # (x, y) center of the box in pixels of the camera image
    # Only filled by detect_in_workspace():
    workspace_pos: tuple = None  # (x_rel, y_rel) for Workspace.to_robot(): x_rel top->bottom, y_rel left->right

    def __str__(self):
        text = f"{self.label} {self.confidence:.2f} center=({self.center[0]:.0f}, {self.center[1]:.0f})"
        if self.workspace_pos is not None:
            text += f" workspace=({self.workspace_pos[0]:.3f}, {self.workspace_pos[1]:.3f})"
        return text


class FruitDetector:
    """
    Detect fruit in a camera image.

        detector = FruitDetector()
        detections = detector.detect(image)                         # in camera pixels
        found, detections = detector.detect_in_workspace(image)     # also position in the workspace
        detections = detector.detect_workspace_image(im_work)       # on the extracted workspace image
    """

    def __init__(self, model_file=None, conf_threshold=0.5, nms_threshold=0.45, input_size=416):
        if model_file is None:
            import config
            model_file = config.FRUIT_MODEL_FILE
        if not os.path.isfile(model_file):
            raise FileNotFoundError(
                f"Fruit model not found: {model_file}\n"
                "Put SimpleFruitsv1iyolov5pytorch.pt in workspace/examples/support "
                "(or change FRUIT_MODEL_FILE in config.py).")
        import torch
        self.model = torch.hub.load('ultralytics/yolov5', 'custom', path=model_file)
        self.model.conf = conf_threshold
        self.model.iou = nms_threshold
        self.conf_threshold = conf_threshold
        self.input_size = input_size
        self.classes = self.model.names

    def detect(self, img):
        """Detect fruit in a BGR camera image. Returns a list of Detection, best first."""
        results = self.model(img[:, :, ::-1].copy(), size=self.input_size)
        detections = []
        for x1, y1, x2, y2, conf, cls in results.xyxy[0].tolist():
            detections.append(Detection(label=self.classes[int(cls)], confidence=float(conf),
                                        box=(x1, y1, x2, y2), center=((x1 + x2) / 2, (y1 + y2) / 2)))
        detections.sort(key=lambda d: d.confidence, reverse=True)
        return detections

    def detect_in_workspace(self, img, workspace_ratio=1.0):
        """
        Detect fruit and calculate its position in the workspace (between the 4 markers).

        :return: (markers_found, detections). Only fruit inside the workspace is returned;
                 detection.workspace_pos can be passed to Workspace.to_robot().
        """
        matrix, size = get_workspace_transform(img, workspace_ratio)
        if matrix is None:
            return False, []
        result = []
        for detection in self.detect(img):
            x_rel, y_rel = image_to_workspace(detection.center, matrix, size)
            if 0.0 <= x_rel <= 1.0 and 0.0 <= y_rel <= 1.0:
                detection.workspace_pos = (x_rel, y_rel)
                result.append(detection)
        return True, result


    def detect_workspace_image(self, im_work):
        """
        Detect fruit in the extracted (warped) workspace image, the image that
        markers_detection.extract_img_markers() returns.

        Box and center are in pixels of im_work; workspace_pos is filled for Workspace.to_robot().
        """
        detections = self.detect(im_work)
        height, width = im_work.shape[:2]
        for d in detections:
            d.workspace_pos = (d.center[1] / height, d.center[0] / width)
        return detections


def image_to_workspace(point, matrix, size):
    """
    Convert a point in the camera image to a relative workspace position.

    :param point: (x, y) in camera pixels
    :param matrix, size: result of markers_detection.get_workspace_transform()
    :return: (x_rel, y_rel): x_rel 0 = upper edge .. 1 = lower edge, y_rel 0 = left edge .. 1 = right edge,
             the order that Workspace.to_robot() expects
    """
    src = np.array([[point]], dtype=np.float32)
    u, v = cv2.perspectiveTransform(src, matrix)[0][0]
    width, height = size
    return float(v) / height, float(u) / width


def draw_detections(img, detections):
    """Return a copy of img with a box and label for every detection."""
    im_draw = img.copy()
    colors = {"apple": (0, 0, 255), "banana": (0, 220, 255), "orange": (0, 140, 255)}
    for d in detections:
        color = colors.get(d.label, (0, 255, 0))
        x1, y1, x2, y2 = (int(round(v)) for v in d.box)
        cv2.rectangle(im_draw, (x1, y1), (x2, y2), color, 2)
        cv2.drawMarker(im_draw, (int(d.center[0]), int(d.center[1])), color, cv2.MARKER_CROSS, 12, 2)
        text = f"{d.label} {d.confidence:.2f}"
        cv2.putText(im_draw, text, (x1, max(y1 - 6, 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 3)
        cv2.putText(im_draw, text, (x1, max(y1 - 6, 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    return im_draw


class FruitDetectorTorch(FruitDetector):
    """
    Backwards-compatible name for FruitDetector.
    """


class FruitDetectorRoboflow(FruitDetector):
    """
    Same as FruitDetector, but sends every image to the Roboflow web service.
    Needs: pip install -r requirements-ml.txt and an internet connection.
    """

    def __init__(self, api_key=None, project=None, version=None, conf_threshold=0.5, nms_threshold=0.3):
        from roboflow import Roboflow
        import config
        api_key = api_key or config.ROBOFLOW_API_KEY
        project = project or config.ROBOFLOW_PROJECT
        version = version or config.ROBOFLOW_VERSION
        self.model = Roboflow(api_key=api_key).workspace().project(project).version(version).model
        self.conf_threshold = conf_threshold
        self.nms_threshold = nms_threshold

    def detect(self, img):
        """Detect fruit in a BGR camera image. Returns a list of Detection, best first."""
        result = self.model.predict(img, confidence=int(self.conf_threshold * 100),
                                    overlap=int(self.nms_threshold * 100)).json()
        detections = []
        for p in result['predictions']:
            cx, cy, w, h = p['x'], p['y'], p['width'], p['height']
            detections.append(Detection(label=p['class'], confidence=float(p['confidence']),
                                        box=(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), center=(cx, cy)))
        detections.sort(key=lambda d: d.confidence, reverse=True)
        return detections
