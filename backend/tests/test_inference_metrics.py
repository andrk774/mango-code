from mango.inference_metrics import metrics, queue_wait_ms

def test_buffered_timing_is_not_ttft():
    m=metrics({'timings':{'predicted_per_second':12}},89.2,300)
    assert m['request_ms']==89 and m['ttft_ms'] is None
    assert m['decode_tokens_per_second']==12 and m['cold_start']=='unknown'

def test_untrusted_optional_metrics_do_not_break_output():
    for bad in (True, float('nan'), float('inf'), -1, 'fast'):
        assert metrics({'timings':{'predicted_per_second':bad}},1,1)['decode_tokens_per_second'] is None

def test_queue_time_uses_broker_timestamps_only():
    assert queue_wait_ms({'created_at':'2026-12-28T12:00:00Z','started_at':'2026-12-28T12:00:02.500Z'}) == 2500
    assert queue_wait_ms({}) is None
    assert queue_wait_ms({'created_at':'bad','started_at':'bad'}) is None
    assert queue_wait_ms({'created_at':'2026-12-28T12:00:00Z','started_at':'2026-12-27T12:00:00Z'}) is None
