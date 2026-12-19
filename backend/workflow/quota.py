import time
from functools import lru_cache

import redis
from django.conf import settings
from django.db import transaction

from .errors import Denied
from .models import Minute

SCRIPT = """
local window = math.floor(tonumber(redis.call('TIME')[1]) / 60)
local previous = tonumber(redis.call('HGET', KEYS[1], 'window'))
if previous ~= window then
  redis.call('HSET', KEYS[1], 'window', window, 'calls', 0)
end
local count = redis.call('HINCRBY', KEYS[1], 'calls', 1)
if count == 1 then redis.call('EXPIRE', KEYS[1], 120) end
return count
"""


@lru_cache(maxsize=2)
def client(url):
    return redis.Redis.from_url(url, socket_timeout=2, socket_connect_timeout=2)


def consume(tenant_id):
    if settings.REDIS_URL:
        try:
            count = client(settings.REDIS_URL).eval(SCRIPT, 1, f"relay:tool:v2:{tenant_id}")
        except redis.RedisError:
            raise Denied("quota_unavailable") from None
    else:
        window = int(time.time()) // 60
        with transaction.atomic():
            minute, _ = Minute.objects.select_for_update().get_or_create(
                tenant_id=tenant_id, defaults={"window": window}
            )
            count = minute.calls + 1 if minute.window == window else 1
            minute.window, minute.calls = window, count
            minute.save()
    if count > settings.TOOL_LIMIT:
        raise Denied("quota_exceeded")
