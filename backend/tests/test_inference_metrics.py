from mango.inference_metrics import metrics

def test_buffered_timing_is_not_ttft():
    m=metrics({'timings':{'predicted_per_second':12}},89.2,300)
    assert m['request_ms']==89 and m['ttft_ms'] is None
    assert m['decode_tokens_per_second']==12 and m['cold_start']=='unknown'

def test_untrusted_optional_metrics_do_not_break_output():
    for bad in (True, float('nan'), float('inf'), -1, 'fast'):
        assert metrics({'timings':{'predicted_per_second':bad}},1,1)['decode_tokens_per_second'] is None
