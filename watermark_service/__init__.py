# Start code-coverage measurement before any system module is imported, so
# GET /test/report can count module-level lines too. See code_coverage.py.
from watermark_service import code_coverage as _code_coverage

_code_coverage.start()
