class PayloadCodec:
    # Payload: 
    #   ai_status (1 byte) + ai_count (1 byte) + ai_codes (4 bytes) 
    #       + reserved (3 bytes) + CRC32 (4 bytes) = 13 bytes (104 bits)
    PAYLOAD_BYTES = 13
    MAX_AI_COUNT = 4

    def encode(self, ai_status: int, ai_codes: list[int]):
        pass

    def decode(self, payload: bytes):
        pass


class ImageWatermarkCodec:
    def __init__(
        self,
        bit_length: int = 104,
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