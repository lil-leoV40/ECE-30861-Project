"""Run from repository root: python -m unittest prototype.test_web -v"""
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import cv2
import numpy as np
import img_upload_web.main as web


class WebPrototypeTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.old_upload = web.UPLOAD_FOLDER
        self.old_output = web.OUTPUT_FOLDER
        self.old_config = web.app.config.copy()
        web.UPLOAD_FOLDER = Path(self.temp.name) / "uploads"
        web.OUTPUT_FOLDER = Path(self.temp.name) / "outputs"
        web.UPLOAD_FOLDER.mkdir()
        web.OUTPUT_FOLDER.mkdir()
        web.app.config.update(TESTING=True, UPLOAD_FOLDER=str(web.UPLOAD_FOLDER))
        self.client = web.app.test_client()

    def tearDown(self):
        web.UPLOAD_FOLDER = self.old_upload
        web.OUTPUT_FOLDER = self.old_output
        web.app.config.update(self.old_config)
        self.temp.cleanup()

    @staticmethod
    def image_bytes():
        y, x = np.indices((256, 256))
        image = np.stack([80 + x // 3, 80 + y // 3,
                          90 + (x + y) // 6], axis=2).astype(np.uint8)
        ok, encoded = cv2.imencode(".png", image)
        assert ok
        return encoded.tobytes()

    def test_embed_download_detect_without_sidecar(self):
        response = self.client.post("/", data={
            "file": (io.BytesIO(self.image_bytes()), "image.png"),
            "ai_status": "both", "ai_tools": ["stable_diffusion", "firefly"],
        }, follow_redirects=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Invisible watermark embedded and verified", response.data)
        self.assertIn(b"14 bytes / 112 bits", response.data)
        output = next(web.OUTPUT_FOLDER.glob("*.png"))
        cache = json.loads(output.with_suffix(".json").read_text())
        self.assertEqual(cache["decoded"]["ai_codes"], [3, 5])
        download = self.client.get("/download/" + output.name)
        marked_bytes = download.data
        download.close()
        self.assertEqual(len(list(web.UPLOAD_FOLDER.iterdir())), 0)
        # Removing metadata must not affect detection.
        output.with_suffix(".json").unlink()
        result = self.client.post("/detect", data={
            "file": (io.BytesIO(marked_bytes), "renamed.png"),
        })
        self.assertIn(b"Supported watermark detected", result.data)
        self.assertIn(b"stable_diffusion, firefly", result.data)
        self.assertEqual(len(list(web.UPLOAD_FOLDER.iterdir())), 0)

    def test_unmarked_image(self):
        response = self.client.post("/detect", data={
            "file": (io.BytesIO(self.image_bytes()), "original.png"),
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"No valid supported watermark recovered", response.data)

    def test_invalid_uploads(self):
        for route in ("/", "/detect"):
            for content, name in [(b"bad", "bad.png"), (b"bad", "bad.gif")]:
                with self.subTest(route=route, name=name):
                    response = self.client.post(route, data={
                        "file": (io.BytesIO(content), name),
                        "ai_status": "generated", "ai_tools": ["openai"],
                    }, follow_redirects=True)
                    self.assertEqual(response.status_code, 200)
                    self.assertIn(b'role="alert"', response.data)
        ok, tiny = cv2.imencode(".png", np.zeros((8, 8, 3), np.uint8))
        self.assertTrue(ok)
        response = self.client.post("/", data={
            "file": (io.BytesIO(tiny.tobytes()), "tiny.png"),
            "ai_status": "generated", "ai_tools": ["openai"],
        }, follow_redirects=True)
        self.assertIn(b"Not enough blocks", response.data)
        response = self.client.post("/", data={
            "file": (io.BytesIO(self.image_bytes()), "ok.png"),
            "ai_status": "invalid", "ai_tools": ["openai"],
        }, follow_redirects=True)
        self.assertIn(b"Select generated, edited, or both", response.data)
        self.assertEqual(list(web.UPLOAD_FOLDER.iterdir()), [])
        self.assertEqual(list(web.OUTPUT_FOLDER.iterdir()), [])

    def test_size_limit_and_missing_result(self):
        web.app.config["MAX_CONTENT_LENGTH"] = 100
        response = self.client.post("/detect", data={
            "file": (io.BytesIO(self.image_bytes()), "image.png"),
        })
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.client.get("/result/missing_watermark.png").status_code, 404)
        self.assertEqual(self.client.get("/download/missing_watermark.png").status_code, 404)


if __name__ == "__main__":
    unittest.main()
