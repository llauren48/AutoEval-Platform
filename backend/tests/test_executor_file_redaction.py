import hashlib

import pytest

from autoeval_runtime.debug_files import binary_preview, masked_slice, text_preview


@pytest.mark.parametrize("start,end", [(0, 11), (4, 18), (10, 14), (2, 21)])
def test_preview_masks_known_secret_even_when_boundary_splits_it(start, end):
    secret = b"synthetic-token"
    data = b"before:" + secret + b":after"
    fingerprint = {
        "length": len(secret),
        "prefix": hashlib.sha256(secret[:32]).hexdigest(),
        "digest": hashlib.sha256(secret).hexdigest(),
    }
    result = masked_slice(data, start, end, fingerprint)
    assert (
        result
        == data[start : min(end, 7)] + b"[REDACTED]" + data[max(start, 7 + len(secret)) : end]
    )


def test_config_redacts_escaped_keys_composite_values_and_truncated_json():
    import json

    config = r'{"workers":2,"p\u0061ssword":["one","two"],"env":{"OPENAI_API_KEY":"a\"b"}}'
    raw = text_preview(config, 0, len(config), len(config))["content"]
    assert json.loads(raw) == {
        "workers": 2,
        "password": "[REDACTED]",
        "env": {"OPENAI_API_KEY": "[REDACTED]"},
    }
    partial = config[: config.index("two")]
    assert "one" not in text_preview(partial, 0, len(partial), len(config))["content"]
    raw = b'\0{"password":"fixture"}\xff'
    result = binary_preview(raw, 0, len(raw), len(raw), True)
    assert b"fixture" not in bytes.fromhex(result["content"])
    text = "password: |\n  multi-line\n  fixture\nmax_tokens: 4096"
    assert (
        text_preview(text, 0, len(text), len(text))["content"]
        == 'password: "[REDACTED]"\nmax_tokens: 4096'
    )
