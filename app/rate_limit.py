"""
Certivane — Rate Limiting (SEC rate-limit hardening)
Shared slowapi limiter instance, kept in its own module to avoid
circular imports between app.main and app.routers.
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
