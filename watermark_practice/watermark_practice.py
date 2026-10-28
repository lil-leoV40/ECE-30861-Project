import numpy as np
from machine_readable import *

codec = PayloadCodec()

payload = codec.encode(ai_status=3, ai_codes=[3, 5])

seq = np.frombuffer(payload, dtype=np.uint8)
bits = np.unpackbits(seq)

print(len(payload))  
print(len(bits))     
print(list(payload[:9]))