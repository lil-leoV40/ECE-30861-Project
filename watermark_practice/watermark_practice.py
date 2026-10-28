import numpy as np
from machine_readable import *

codec = PayloadCodec()
payload = codec.encode(3, [3, 5])

expected = {
    "ai_status": 3,
    "ai_count": 2,
    "ai_codes": [3, 5],
}

assert len(payload) == 14
assert codec.decode(payload) == expected

damaged = bytearray(payload)
damaged[2] ^= 0xFF
damaged[8] ^= 0xFF

assert codec.decode(bytes(damaged)) == expected

print("All tests passed")