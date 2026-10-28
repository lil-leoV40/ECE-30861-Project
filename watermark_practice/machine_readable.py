import zlib

class PayloadCodec:
    """
    Payload: 
       ai_status (1 byte) + ai_count (1 byte) + ai_codes (4 bytes) 
          + reserved (3 bytes) + CRC32 (4 bytes) = 13 bytes (104 bits)
    
    ai_status: 
        - 1: image is "generated" by AI
        - 2: image is "editted" by AI
        - 3: both of 1 and 2      

    ai_count: how many AI was used for Image generation or editting
    """
    
    PAYLOAD_BYTES = 13
    MAX_AI_COUNT  = 4
    CRC_BYTES     = 4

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

        padding_size = self.PAYLOAD_BYTES - len(data) -  self.CRC_BYTES

        if padding_size < 0:
            raise ValueError("Payload size is too small")

        data += bytes(padding_size)

        crc = zlib.crc32(data).to_bytes(self.CRC_BYTES, byteorder="big")

        return data + crc
    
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