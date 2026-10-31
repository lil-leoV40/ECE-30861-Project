# NEW
from pathlib import Path
# TILL HERE
import zlib
from reedsolo import RSCodec, ReedSolomonError
import cv2
import numpy as np
import pywt

class PayloadCodec:
    """
    Payload: 
       ai_status (1 byte) + ai_count (1 byte) + ai_codes (4 bytes)
        + CRC32 (4 bytes) + ECC (4bytes) 
        =  14 bytes (112 bits)
    
    ai_status: 
        - 1: image is "generated" by AI
        - 2: image is "editted" by AI
        - 3: both of 1 and 2      

    ai_count: how many AI was used for Image generation or editting
    """
    
    MAX_AI_COUNT  = 4
    CRC_BYTES     = 4
    ECC_BYTES     = 4

    DATA_BYTES    = 2 + MAX_AI_COUNT
    PAYLOAD_BYTES = DATA_BYTES + CRC_BYTES + ECC_BYTES

    AI_CODES = {
        "unknown": 0,
        "openai": 1,
        "midjourney": 2,
        "stable_diffusion": 3,
        "flux": 4,
        "firefly": 5,
        "google": 6,
        "other": 254,
    }

    AI_NAMES = {code: name for name, code in AI_CODES.items()}

    def __init__(self):
        self.rs = RSCodec(self.ECC_BYTES)

    AI_STATUSES = {"generated": 1, "edited": 2, "both": 3}

    def AI_NAMES_strs2codes(self, names: list[str]) -> list[int]:
        if not 1 <= len(names) <= self.MAX_AI_COUNT:
            raise ValueError(f"Select 1 to {self.MAX_AI_COUNT} AI tools")
        if len(set(names)) != len(names):
            raise ValueError("Select each AI tool only once")
        try:
            return [self.AI_CODES[name] for name in names]
        except KeyError as error:
            raise ValueError("Unknown AI tool selection") from error

    def encode_survey(self, status: str, names: list[str]) -> bytes:
        try:
            status_code = self.AI_STATUSES[status]
        except KeyError as error:
            raise ValueError("Select generated, edited, or both") from error
        return self.encode(status_code, self.AI_NAMES_strs2codes(names))

    def encode(self, ai_status: int, ai_codes: list[int]) -> bytes:
        if type(ai_status) is not int or ai_status not in (1, 2, 3):
            raise ValueError("ai_status must be integer 1, 2, or 3")
        if not 1 <= len(ai_codes) <= self.MAX_AI_COUNT:
            raise ValueError(f"provide 1 to {self.MAX_AI_COUNT} codes")
        for code in ai_codes:
            if type(code) is not int or not 0 <= code <=255:
                raise ValueError("AI codes must be integers from 0 to 255")

        padded_ai_codes = ai_codes + [0] * (self.MAX_AI_COUNT - len(ai_codes))

        data = bytes([ai_status, len(ai_codes), *padded_ai_codes])

        crc = zlib.crc32(data).to_bytes(self.CRC_BYTES, byteorder="big")

        return bytes(self.rs.encode(data + crc))
    
    def decode(self, payload: bytes):
        if len(payload) != self.PAYLOAD_BYTES:
            raise ValueError(f"Payload must be {self.PAYLOAD_BYTES} bytes")

        try:
            decoded, _, _ = self.rs.decode(payload)
        except ReedSolomonError as error:
            raise ValueError("ECC recovery failed") from error

        decoded = bytes(decoded)

        data = decoded[:-self.CRC_BYTES]
        stored_crc = int.from_bytes(
            decoded[-self.CRC_BYTES:], byteorder="big"
        )

        if stored_crc != zlib.crc32(data):
            raise ValueError("CRC mismatch: payload is corrupted")

        ai_status = data[0]
        ai_count  = data[1]

        ai_codes  = data[2: 2 + self.MAX_AI_COUNT]

        if ai_status not in (1, 2, 3):
            raise ValueError("Invalid AI status")
        if not 1 <= ai_count <= self.MAX_AI_COUNT:
            raise ValueError("Invalid AI count")
        if any(ai_codes[ai_count:]):
            raise ValueError("Unused AI code slots must be zero")

        return {
            "ai_status": ai_status,
            "ai_count" : ai_count,
            "ai_codes" : list(ai_codes[:ai_count])
        }


        


class ImageWatermarkCodec:
    def __init__(
        self,
        bit_length: int = PayloadCodec.PAYLOAD_BYTES * 8,
        block_size: int = 4,
        strength: float = 36,
        # defulat values are according to the reference Github
        # https://github.com/ShieldMnt/invisible-watermark/tree/main/imwatermark
    ):
        self.bit_length = bit_length
        self.block_size = block_size
        self.strength = strength

    def embed(self, image, bits):
        if image is None or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("Expected a BGR image with 3 channels")

        if image.dtype != np.uint8:
            raise ValueError("Expected uint8 image values from 0 to 255")

        bits = np.asarray(bits)

        if bits.ndim != 1 or len(bits) != self.bit_length:
            raise ValueError(f"Expected {self.bit_length} bits")

        if not np.all((bits == 0) | (bits == 1)):
            raise ValueError("Bits must contain only 0 and 1")

        if self.block_size <= 0 or self.strength <= 0:
            raise ValueError("Block size and strength must be positive")

        height, width = image.shape[:2]
        alignment = 2 * self.block_size

        work_height = (height // alignment) * alignment
        work_width = (width // alignment) * alignment

        if work_height == 0 or work_width == 0:
            raise ValueError("Image is too small")

        yuv = cv2.cvtColor(image, cv2.COLOR_BGR2YUV)

        u_channel = yuv[:work_height, :work_width, 1].astype(np.float32)

        ll, (cH, cV, cD) = pywt.dwt2(u_channel, "haar")

        block_count = (
            (ll.shape[0] // self.block_size)
            * (ll.shape[1] // self.block_size)
        )

        if block_count < self.bit_length:
            raise ValueError("Not enough blocks for the watermark")

        marked_ll = self._embed_frame(ll, bits)

        restored_u = pywt.idwt2((marked_ll, (cH, cV, cD)), "haar")

        yuv[:work_height, :work_width, 1] = np.clip(np.rint(restored_u), 0, 255).astype(np.uint8)


        return cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR)

    def _embed_frame(self, frame, bits):
        marked_frame = frame.copy()
        rows, cols = marked_frame.shape
        size = self.block_size
        num = 0

        for i in range(rows // size):
            for j in range(cols // size):
                y = i * size
                x = j * size

                block = marked_frame[y:y + size, x:x + size]

                bit = int(bits[num % len(bits)])

                marked_block = self._embed_block(block, bit)

                marked_frame[y:y + size, x:x + size] = marked_block
                num += 1

        return marked_frame
    
    def _embed_block(self, block, bit):
        dct_block = cv2.dct(block.astype(np.float32))
        u, s, vt = np.linalg.svd(dct_block)
        scale = self.strength
        s[0] = (
            np.floor(s[0] / scale)
            + 0.25 + (0.5 * bit)
        ) * scale
        marked_dct = u @ np.diag(s) @ vt

        return cv2.idct(marked_dct.astype(np.float32))
    
    def extract(self, image, return_confidence=False):
        if image is None or image.ndim != 3 or image.shape[2] != 3:
            raise ValueError("Expected a BGR image with 3 channels")

        if image.dtype != np.uint8:
            raise ValueError("Expected uint8 image values from 0 to 255")

        if (
            type(self.block_size) is not int
            or self.block_size <= 0
            or self.block_size % 2 != 0
        ):
            raise ValueError("Block size must be a positive even integer")

        if not np.isfinite(self.strength) or self.strength <= 0:
            raise ValueError("Strength must be finite and positive")

        if type(self.bit_length) is not int or self.bit_length <= 0:
            raise ValueError("Bit length must be a positive integer")

        height, width = image.shape[:2]
        alignment = 2 * self.block_size

        work_height = (height // alignment) * alignment
        work_width = (width // alignment) * alignment

        if work_height == 0 or work_width == 0:
            raise ValueError("Image is too small")

        yuv = cv2.cvtColor(image, cv2.COLOR_BGR2YUV)
        u_channel = yuv[
            :work_height, :work_width, 1
        ].astype(np.float32)

        ll, _ = pywt.dwt2(u_channel, "haar")
        return self._extract_frame(ll, return_confidence=return_confidence)

    def _extract_block(self, block):
        dct_block = cv2.dct(block.astype(np.float32))
        s = np.linalg.svd(dct_block, compute_uv=False)

        remainder = s[0] % self.strength

        return int(remainder > self.strength / 2)

    def _extract_frame(self, frame, return_confidence=False):
        rows, cols = frame.shape
        size = self.block_size

        block_count = (rows // size) * (cols // size)

        if block_count < self.bit_length:
            raise ValueError("Not enough blocks for the watermark")
        
        ones = np.zeros(self.bit_length, dtype=np.int32)
        counts = np.zeros(self.bit_length, dtype=np.int32)

        num = 0

        for i in range(rows // size):
            for j in range(cols // size):
                y = i * size
                x = j * size

                block = frame[y:y + size, x:x + size]
                bit = self._extract_block(block)

                position = num % self.bit_length
                ones[position] += bit
                counts[position] += 1

                num += 1

        bits = (ones * 2 > counts).astype(np.uint8)
        if return_confidence:
            agreements = np.maximum(ones, counts - ones) / counts
            confidence = float(np.clip(np.mean(2 * agreements - 1), 0, 1))
            return bits, confidence
        return bits

    
class WatermarkService:
    def __init__(self):
        self.payload_codec = PayloadCodec()
        self.image_codec = ImageWatermarkCodec()

    @staticmethod
    def _read_image(input_path):
        # Byte-based IO also supports Windows paths containing non-ASCII text.
        encoded = np.frombuffer(Path(input_path).read_bytes(), dtype=np.uint8)
        if not len(encoded):
            raise ValueError("The uploaded image is empty")
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Cannot decode this image")
        if image.shape[0] * image.shape[1] > 20_000_000:
            raise ValueError("Image exceeds the prototype limit of 20 megapixels")
        return image

    # NEW
    def generate(self, input_path, output_path, status, ai_codes):
        try:
            status_code = self.payload_codec.AI_STATUSES[status]
        except KeyError as error:
            raise ValueError("Select generated, edited, or both") from error
        payload = self.payload_codec.encode(status_code, ai_codes)
        # TILL HERE
        expected = self.payload_codec.decode(payload)
        image = self._read_image(input_path)
        bits = np.unpackbits(np.frombuffer(payload, dtype=np.uint8))
        marked = self.image_codec.embed(image, bits)
        output_path = Path(output_path)
        # NEW
        suffix = output_path.suffix.lower()
        if suffix == ".png":
            ok, encoded = cv2.imencode(".png", marked)
        elif suffix in (".jpg", ".jpeg"):
            ok, encoded = cv2.imencode(
                ".jpg", marked,
                [cv2.IMWRITE_JPEG_QUALITY, 95],
            )
        else:
            raise ValueError("Output must be PNG, JPG, or JPEG")
        # TILL HERE
        if not ok:
            raise ValueError("Cannot encode the output image")
        output_path.write_bytes(encoded.tobytes())
        result = self.detect(output_path)
        if not result["detected"] or result["decoded"] != expected:
            output_path.unlink(missing_ok=True)
            raise ValueError("Output verification failed; try a different image")
        return result

    def detect(self, input_path):
        image = self._read_image(input_path)
        # NEW
        bits, confidence = self.image_codec.extract(image, return_confidence=True)
        # TILL HERE
        extracted = np.packbits(bits).tobytes()
        try:
            decoded = self.payload_codec.decode(extracted)
        except ValueError:
            return {
                "detected": False,
                "confidence": confidence,
                "mediaKind": "image",
                "message": "No valid supported watermark was recovered. This does not establish whether AI was used.",
            }
        # Re-encode corrected fields for display, rather than displaying damaged bits.
        payload = self.payload_codec.encode(decoded["ai_status"], decoded["ai_codes"])
        statuses = {value: key for key, value in self.payload_codec.AI_STATUSES.items()}
        return {
            "detected": True,
            "confidence": confidence,
            "mediaKind": "image",
            "message": "A supported watermark passed ECC, CRC and field validation.",
            "decoded": decoded,
            "ai_status": statuses[decoded["ai_status"]],
            "ai_tools": [self.payload_codec.AI_NAMES.get(code, f"unregistered ({code})")
                         for code in decoded["ai_codes"]],
            "payload_decimal": list(payload),
            "payload": payload.hex(),
            "payload_hex": payload.hex(),
            "payload_bytes": len(payload),
            "payload_bits": len(payload) * 8,
        }
