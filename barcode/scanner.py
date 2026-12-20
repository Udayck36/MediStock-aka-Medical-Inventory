import re
import threading
from datetime import date
from pathlib import Path

from database.repositories.batch_repository import BatchRepository
from database.repositories.medicine_repository import MedicineRepository

BARCODE_PATTERN = re.compile(r"^[A-Za-z0-9\-_.]{3,64}$")


def normalize_barcode(code):
    """Normalize and validate a scanned barcode string."""
    if not isinstance(code, str):
        raise ValueError("Barcode must be text.")
    cleaned = code.strip()
    if not cleaned or not BARCODE_PATTERN.fullmatch(cleaned):
        raise ValueError(
            "Invalid barcode. Use 3-64 alphanumeric characters (or '-', '_', '.')."
        )
    return cleaned


def generate_ean13(medicine_id):
    """Generate a valid EAN-13 barcode for a medicine ID."""
    num = max(1, int(medicine_id))
    body = f"890{num:09d}"[-12:]
    total = sum(
        int(digit) * (3 if idx % 2 else 1)
        for idx, digit in enumerate(body)
    )
    check = (10 - (total % 10)) % 10
    return f"{body}{check}"


def _points_to_bbox(points):
    """Compute axis-aligned (x, y, w, h) bounding box from polygon vertices."""
    if not points:
        return (0, 0, 0, 0)
    xs = [float(p[0]) for p in points]
    ys = [float(p[1]) for p in points]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    return (int(round(x_min)), int(round(y_min)), int(round(x_max - x_min)), int(round(y_max - y_min)))


def _normalize_points(raw_points):
    """Convert OpenCV/zxing corner points into a list of (float, float) tuples."""
    if raw_points is None:
        return []
    pts = []
    try:
        import numpy as np

        arr = np.asarray(raw_points, dtype=float)
        if arr.ndim == 3:
            arr = arr[0]
        if arr.ndim == 2 and arr.shape[1] >= 2:
            for row in arr:
                pts.append((float(row[0]), float(row[1])))
    except Exception:
        return []
    return pts


def _make_detection(text, fmt, points):
    clean_text = str(text or "").strip()
    if not clean_text:
        return None
    norm_points = [(float(p[0]), float(p[1])) for p in points] if points else []
    return {
        "text": clean_text,
        "format": str(fmt or "BARCODE"),
        "points": norm_points,
        "bbox": _points_to_bbox(norm_points),
    }


class BarcodeScannerService:
    """Lookup and decode medicine barcodes via USB wedge, image, or live camera."""

    def __init__(self):
        self.medicine_repository = MedicineRepository()
        self.batch_repository = BatchRepository()

    def lookup_medicine(self, barcode):
        """Find an active medicine and its sellable FEFO batches by barcode."""
        cleaned = normalize_barcode(barcode)
        medicine = self.medicine_repository.get_medicine_by_barcode(cleaned)
        if medicine is None:
            return None

        today_iso = date.today().isoformat()
        all_batches = self.batch_repository.get_batches_by_medicine(
            medicine["medicine_id"]
        )
        sellable_batches = [
            dict(batch)
            for batch in all_batches
            if int(batch["quantity"]) > 0 and str(batch["expiry_date"])[:10] >= today_iso
        ]
        return {
            "medicine": dict(medicine),
            "batches": sellable_batches,
            "recommended_batch": sellable_batches[0] if sellable_batches else None,
        }

    @staticmethod
    def _detect_with_zxing(frame):
        """Detect 1D/2D barcodes with exact 4-corner coordinates via zxing-cpp."""
        try:
            import zxingcpp
        except ImportError:
            return []

        results = []
        try:
            barcodes = zxingcpp.read_barcodes(
                frame,
                try_rotate=True,
                try_downscale=True,
                try_invert=True,
            )
        except Exception:
            return []

        for bc in barcodes:
            if not getattr(bc, "valid", True):
                continue
            text = (getattr(bc, "text", "") or "").strip()
            if not text:
                continue
            pos = getattr(bc, "position", None)
            points = []
            if pos is not None:
                for corner_name in ("top_left", "top_right", "bottom_right", "bottom_left"):
                    corner = getattr(pos, corner_name, None)
                    if corner is not None:
                        points.append((float(corner.x), float(corner.y)))
            fmt_obj = getattr(bc, "format", None)
            fmt = getattr(fmt_obj, "name", None) or str(fmt_obj or "BARCODE")
            det = _make_detection(text, fmt, points)
            if det is not None:
                results.append(det)
        return results

    @staticmethod
    def _detect_with_opencv(frame):
        """Fallback detector using fixed OpenCV 4.8+/5.x QRCodeDetector & BarcodeDetector APIs."""
        import cv2

        detections = []
        seen = set()

        # 1. QR codes (multi with polygon vertices)
        try:
            qr_detector = cv2.QRCodeDetector()
            if hasattr(qr_detector, "detectAndDecodeMulti"):
                ok, infos, points_arr, _ = qr_detector.detectAndDecodeMulti(frame)
                if ok and infos:
                    for idx, info in enumerate(infos):
                        text = str(info or "").strip()
                        if not text or text in seen:
                            continue
                        pts = (
                            _normalize_points(points_arr[idx])
                            if points_arr is not None and idx < len(points_arr)
                            else []
                        )
                        det = _make_detection(text, "QRCode", pts)
                        if det is not None:
                            detections.append(det)
                            seen.add(text)
            if not detections:
                text, points_arr, _ = qr_detector.detectAndDecode(frame)
                text = str(text or "").strip()
                if text and text not in seen:
                    det = _make_detection(text, "QRCode", _normalize_points(points_arr))
                    if det is not None:
                        detections.append(det)
                        seen.add(text)
        except Exception:
            pass

        # 2. 1D retail barcodes (EAN-13, EAN-8, UPC-A, UPC-E)
        # NOTE: In OpenCV 4.8+/5.x:
        #   detectAndDecodeWithType(img) -> (retval_bool, decoded_info_tuple, decoded_type_tuple, points_array)
        #   detectAndDecode(img)         -> (retval_str, points_array, straight_code)
        barcode_ns = getattr(cv2, "barcode", None)
        detector_cls = getattr(barcode_ns, "BarcodeDetector", None) if barcode_ns else None
        if detector_cls is not None:
            try:
                detector = detector_cls()
                if hasattr(detector, "detectAndDecodeWithType"):
                    ok, decoded_infos, decoded_types, points_arr = detector.detectAndDecodeWithType(frame)
                    if ok and decoded_infos:
                        for idx, info in enumerate(decoded_infos):
                            text = str(info or "").strip()
                            if not text or text in seen:
                                continue
                            fmt = (
                                str(decoded_types[idx])
                                if decoded_types and idx < len(decoded_types) and decoded_types[idx]
                                else "BARCODE"
                            )
                            pts = (
                                _normalize_points(points_arr[idx])
                                if points_arr is not None and idx < len(points_arr)
                                else []
                            )
                            det = _make_detection(text, fmt, pts)
                            if det is not None:
                                detections.append(det)
                                seen.add(text)
                else:
                    # Legacy/direct fallback where retval itself is the decoded string
                    result = detector.detectAndDecode(frame)
                    if isinstance(result, tuple) and result:
                        first = result[0]
                        pts = _normalize_points(result[1]) if len(result) > 1 else []
                        if isinstance(first, str) and first.strip() and first.strip() not in seen:
                            det = _make_detection(first.strip(), "BARCODE", pts)
                            if det is not None:
                                detections.append(det)
                                seen.add(first.strip())
            except Exception:
                pass

        return detections

    @classmethod
    def detect_barcodes(cls, frame):
        """
        Detect all barcodes/QR codes in a BGR or grayscale frame.

        Returns a list of dicts:
            {"text": str, "format": str, "points": [(x, y), ...], "bbox": (x, y, w, h)}
        """
        if frame is None or getattr(frame, "size", 0) == 0:
            return []

        # Primary: zxing-cpp (supports EAN-13/8, UPC-A/E, Code128, Code39, ITF, QR, DataMatrix, etc.)
        detections = cls._detect_with_zxing(frame)
        if detections:
            return detections

        # Secondary: OpenCV fixed detectors
        detections = cls._detect_with_opencv(frame)
        if detections:
            return detections

        # Contrast-boost fallback for dim / low-contrast frames
        try:
            import cv2

            if frame.ndim == 3:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            else:
                gray = frame
            clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
            enhanced = clahe.apply(gray)
            detections = cls._detect_with_zxing(enhanced)
            if detections:
                return detections
            detections = cls._detect_with_opencv(enhanced)
            if detections:
                return detections
        except Exception:
            pass

        return []

    @classmethod
    def _decode_frame(cls, frame):
        """Decode the first barcode or QR code string from a frame (backward compatible)."""
        detections = cls.detect_barcodes(frame)
        if detections:
            return detections[0]["text"]
        return None

    def scan_from_image(self, image_path):
        """Decode a barcode/QR code from an image file."""
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Image file not found: {path}")
        import cv2

        frame = cv2.imread(str(path))
        if frame is None:
            raise ValueError("Unable to read image file.")
        decoded = self._decode_frame(frame)
        if not decoded:
            raise ValueError("No readable barcode or QR code detected in the image.")
        return normalize_barcode(decoded)

    def detect_from_image(self, image_path):
        """Load an image file and return (frame_bgr, list_of_detections)."""
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Image file not found: {path}")
        import cv2

        frame = cv2.imread(str(path))
        if frame is None:
            raise ValueError("Unable to read image file.")
        detections = self.detect_barcodes(frame)
        return frame, detections

    @staticmethod
    def open_camera_capture(camera_index=0):
        """Open a webcam using the best available backend on the current OS."""
        import sys
        import cv2

        capture = None
        if sys.platform.startswith("win") and hasattr(cv2, "CAP_DSHOW"):
            try:
                capture = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
                if not capture.isOpened():
                    capture.release()
                    capture = None
            except Exception:
                capture = None

        if capture is None:
            capture = cv2.VideoCapture(camera_index)

        if not capture.isOpened():
            capture.release()
            raise RuntimeError(
                "No camera detected or camera permission denied. "
                "Connect a camera, check app permissions, use a USB barcode scanner, or scan an image."
            )

        # Request sensible resolution for crisp barcode edges
        try:
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        return capture

    def scan_from_camera(self, camera_index=0, timeout_seconds=None, stop_event=None):
        """
        Capture frames continuously from a webcam until a barcode is decoded or stopped.

        There is NO automatic timeout by default (timeout_seconds=None).
        """
        import time

        capture = self.open_camera_capture(camera_index)
        event = stop_event or threading.Event()
        deadline = (
            time.monotonic() + max(1, timeout_seconds)
            if timeout_seconds is not None
            else None
        )
        try:
            while not event.is_set():
                if deadline is not None and time.monotonic() >= deadline:
                    raise ValueError("No barcode detected before camera timeout.")
                ok, frame = capture.read()
                if not ok or frame is None:
                    time.sleep(0.02)
                    continue
                decoded = self._decode_frame(frame)
                if decoded:
                    try:
                        return normalize_barcode(decoded)
                    except ValueError:
                        # Continue scanning if a partial/invalid fragment was read
                        continue
            return None
        finally:
            capture.release()
