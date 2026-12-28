"""Measured transport totals and optional backend decode timing, never invented TTFT."""
import math
from datetime import datetime


def queue_wait_ms(task):
    """Difference of broker timestamps, never the worker machine's wall clock."""
    try:
        created, started = (datetime.fromisoformat(str(task[key]).replace('Z', '+00:00'))
                            for key in ('created_at', 'started_at'))
        elapsed = (started-created).total_seconds()*1000
        return round(elapsed) if math.isfinite(elapsed) and elapsed >= 0 else None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def metrics(data, elapsed_ms, context_chars):
    timings = data.get('timings') if isinstance(data.get('timings'), dict) else {}
    rate = timings.get('predicted_per_second')
    if type(rate) not in (int, float) or not math.isfinite(rate) or rate < 0:
        rate = None
    return {'request_ms': max(0, round(elapsed_ms)), 'ttft_ms': None,
            'decode_tokens_per_second': rate, 'decode_source': 'backend' if rate is not None else 'unavailable',
            'context_chars': context_chars, 'cold_start': 'unknown',
            'note': 'Buffered response: request time includes load, prompt and network; speed is not answer quality.'}
