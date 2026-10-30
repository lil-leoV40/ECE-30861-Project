from pathlib import Path
from datetime import datetime
import csv

import cv2
import numpy as np

from machine_readable import PayloadCodec, ImageWatermarkCodec


BASE_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = BASE_DIR / "test_outputs"

IMAGE_DIR = (
    BASE_DIR.parent / "datasets" / "openimages" / "images"
)

IMAGE_PATHS = sorted(IMAGE_DIR.glob("*.jpg"))

if not IMAGE_PATHS:
    raise RuntimeError(f"No test images found in {IMAGE_DIR}")

# These are test values, not claims about the images' actual origins.
AI_STATUS = 3
AI_CODES = [3, 5]

SAVE_CASES = [
    ("PNG", ".png", []),
    ("JPEG_Q95", ".jpg", [cv2.IMWRITE_JPEG_QUALITY, 95]),
    ("JPEG_Q75", ".jpg", [cv2.IMWRITE_JPEG_QUALITY, 75]),
]


def test_saved_image(
    image_codec,
    payload_codec,
    saved_path,
    original_bits,
    expected,
):
    """Read the saved file, extract bits, and validate the payload."""
    saved_image = cv2.imread(str(saved_path))

    if saved_image is None:
        raise ValueError("Cannot read saved image")

    recovered_bits = np.asarray(
        image_codec.extract(saved_image)
    )

    if recovered_bits.shape != original_bits.shape:
        raise ValueError("Unexpected extracted bit-array shape")

    if not np.all((recovered_bits == 0) | (recovered_bits == 1)):
        raise ValueError("Extracted values must be bits")

    bit_errors = int(
        np.count_nonzero(original_bits != recovered_bits)
    )

    recovered_payload = np.packbits(
        recovered_bits.astype(np.uint8)
    ).tobytes()

    try:
        result = payload_codec.decode(recovered_payload)
    except ValueError as error:
        return bit_errors, False, str(error)

    if result != expected:
        return bit_errors, False, f"Payload mismatch: {result}"

    return bit_errors, True, ""


def main():
    # One run directory groups its images and CSV by execution timestamp.
    started_at = datetime.now().astimezone()
    run_id = started_at.strftime("%Y-%m-%d_%H-%M-%S")
    run_dir = OUTPUT_DIR / run_id
    if run_dir.exists():
        run_id += started_at.strftime("_%f")
        run_dir = OUTPUT_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=False)
    images_dir = run_dir / "images"
    reports_dir = run_dir / "reports"
    images_dir.mkdir()
    reports_dir.mkdir()
    print(f"Test run: {run_id} ({started_at.strftime('%z')})")

    payload_codec = PayloadCodec()
    image_codec = ImageWatermarkCodec(
        bit_length=payload_codec.PAYLOAD_BYTES * 8,
        block_size=4,
        strength=36,
    )

    payload = payload_codec.encode(AI_STATUS, AI_CODES)
    bits = np.unpackbits(
        np.frombuffer(payload, dtype=np.uint8)
    )

    expected = {
        "ai_status": AI_STATUS,
        "ai_count": len(AI_CODES),
        "ai_codes": AI_CODES,
    }

    # First verify the payload codec without image processing.
    assert payload_codec.decode(payload) == expected

    print(f"Payload: {len(payload)} bytes / {len(bits)} bits")
    print(f"Expected: {expected}\n")
    print(
        f"{'Image':<28} {'Format':<12} "
        f"{'Bit errors':<14} {'Payload recovered'}"
    )
    print("-" * 78)

    rows = []

    for index, input_path in enumerate(IMAGE_PATHS, start=1):
        image = cv2.imread(str(input_path))

        # Embed once, then compare different output encodings.
        embed_error = None
        watermarked = None

        if image is None:
            embed_error = "Cannot read input image"
        else:
            try:
                watermarked = image_codec.embed(image, bits)
            except Exception as error:
                embed_error = (
                    f"{type(error).__name__}: {error}"
                )

        for label, extension, save_params in SAVE_CASES:
            output_path = images_dir / (
                f"{index:03d}_{input_path.stem}_{label}{extension}"
            )

            bit_errors = None
            success = False
            error_message = embed_error or ""

            if embed_error is None and watermarked is not None:
                try:
                    if not cv2.imwrite(
                        str(output_path),
                        watermarked,
                        save_params
                    ):
                        raise RuntimeError("Image save failed")

                    bit_errors, success, error_message = (
                        test_saved_image(
                            image_codec,
                            payload_codec,
                            output_path,
                            bits,
                            expected,
                        )
                    )
                except Exception as error:
                    error_message = (
                        f"{type(error).__name__}: {error}"
                    )

            error_text = (
                f"{bit_errors}/{len(bits)}"
                if bit_errors is not None
                else "N/A"
            )

            print(
                f"{input_path.name:<28} {label:<12} "
                f"{error_text:<14} "
                f"{'PASS' if success else 'FAIL'}"
            )

            if error_message:
                print(f"  Reason: {error_message}")

            rows.append({
                "image": str(input_path),
                "format": label,
                "bit_errors_before_ecc": bit_errors,
                "total_bits": len(bits),
                "payload_recovered": success,
                "error": error_message,
                "output": (
                    str(output_path)
                    if embed_error is None
                    else ""
                ),
            })

    report_path = reports_dir / "report.csv"

    with report_path.open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "image",
                "format",
                "bit_errors_before_ecc",
                "total_bits",
                "payload_recovered",
                "error",
                "output",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    passed = sum(row["payload_recovered"] for row in rows)

    print(f"\nPassed: {passed}/{len(rows)} cases")
    print(f"Report: {report_path}")

    return 0 if passed == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())