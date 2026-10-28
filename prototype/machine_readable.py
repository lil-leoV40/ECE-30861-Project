import zlib
from reedsolo import RSCodec, ReedSolomonError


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
        pass

    def extract(self, image):
        pass


class WatermarkService:
    def __init__(self):
        self.payload_codec = PayloadCodec()
        self.image_codec = ImageWatermarkCodec()

    def generate(self, input_path, output_path):
        pass

    def detect(self, input_path, output_path):
        pass