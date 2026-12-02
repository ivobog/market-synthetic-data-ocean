import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

import numpy as np
import pytest

from sdo.rng import MAX_SEED, RandomStreamError, SemanticKey, SemanticStream

FIXTURES = Path(__file__).with_name("fixtures")


def test_independent_golden_keys_words_bits_and_transforms():
    golden = json.loads((FIXTURES / "rng_golden.json").read_bytes())
    assert golden["numpy"] == np.__version__
    for row in golden["keys"]:
        convention, *parts = json.loads(row["canonical"])
        assert convention == "sdo-rng-v1"
        key = SemanticKey(*parts)
        assert key.canonical_bytes() == row["canonical"].encode("utf-8")
        assert key.key_sha256 == row["sha256"]
        assert key.entropy_words == tuple(row["words"])
        stream = SemanticStream(key)
        assert type(stream.generator.bit_generator) is np.random.PCG64
        assert stream.generator.bit_generator.random_raw(4).tolist() == row["raw"]
        np.testing.assert_allclose(
            SemanticStream(key).generator.standard_normal(4), row["normal"], atol=1e-10, rtol=1e-10
        )
        np.testing.assert_allclose(
            SemanticStream(key).generator.random(4), row["uniform"], atol=1e-10, rtol=1e-10
        )


@pytest.mark.parametrize("seed", [-1, MAX_SEED + 1, True, 1.0, "1"])
def test_bad_seed(seed):
    with pytest.raises(RandomStreamError):
        SemanticKey(seed, "model", "issuer", "issuer:SYN1", "volume")


def test_nonstring_key():
    with pytest.raises(RandomStreamError):
        SemanticKey(0, "model", None, "issuer:SYN1", "volume")


def key():
    return SemanticKey(MAX_SEED, "fictional", "issuer", "issuer:SYN1", "observation")


def test_checkpoint_preserves_actual_uint32_buffer_and_cursor():
    stream = SemanticStream(key())
    stream.generator.integers(0, 16, dtype=np.uint32)
    assert stream.generator.bit_generator.state["has_uint32"] == 1
    checkpoint = stream.checkpoint(cursor=1)
    expected = stream.generator.integers(0, 16, 20, dtype=np.uint32)
    restored, cursor = SemanticStream.restore(key(), checkpoint, expected_cursor=1)
    assert cursor == 1
    assert restored.checkpoint(cursor=1) == checkpoint
    assert np.array_equal(restored.generator.integers(0, 16, 20, dtype=np.uint32), expected)


def _sign(data):
    data.pop("integrity_sha256", None)

    def encode(obj):
        return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")

    return encode(data | {"integrity_sha256": sha256(encode(data)).hexdigest()})


@pytest.mark.parametrize(
    "mutation",
    [
        {"schema_version": True},
        {"algorithm": "Philox"},
        {"stream_version": "v2"},
        {"state_format": "v2"},
        {"cursor": False},
        {"environment": {"numpy": "other"}},
        {"state": {}},
        {"future_draws": [0]},
        {"key_sha256": "z" * 64},
    ],
)
def test_checkpoint_rejects_resealed_malformed_state(mutation):
    raw = json.loads(SemanticStream(key()).checkpoint(cursor=0))
    with pytest.raises(RandomStreamError):
        SemanticStream.restore(key(), _sign(raw | mutation))


def test_checkpoint_rejects_resealed_state_from_a_different_stream():
    key_a = key()
    key_b = SemanticKey(0, "fictional", "issuer", "issuer:SYN1", "observation")
    stream_a = SemanticStream(key_a)
    stream_b = SemanticStream(key_b)
    stream_a.generator.integers(0, 16, dtype=np.uint32)
    stream_b.generator.integers(0, 16, dtype=np.uint32)

    checkpoint = json.loads(stream_a.checkpoint(cursor=1))
    state_b = stream_b.generator.bit_generator.state
    assert checkpoint["state"]["state"]["inc"] != state_b["state"]["inc"]
    checkpoint["state"] = state_b

    with pytest.raises(RandomStreamError, match="increment does not match the semantic key"):
        SemanticStream.restore(key_a, _sign(checkpoint), expected_cursor=1)


def test_checkpoint_rejects_corruption_key_cursor_and_missing_fields():
    checkpoint = SemanticStream(key()).checkpoint(cursor=5)
    different = SemanticKey(0, "fictional", "issuer", "issuer:SYN1", "observation")
    with pytest.raises(RandomStreamError, match="semantic key"):
        SemanticStream.restore(different, checkpoint)
    with pytest.raises(RandomStreamError, match="cursor"):
        SemanticStream.restore(key(), checkpoint, expected_cursor=6)
    for malformed in (
        checkpoint[:100],
        checkpoint.replace(b'"cursor":5', b'"cursor":6'),
        b'{"state":{},"state":{}}',
        b'{"state":NaN}',
    ):
        with pytest.raises(RandomStreamError):
            SemanticStream.restore(key(), malformed)
    state = json.loads(checkpoint)
    del state["state"]["state"]["inc"]
    with pytest.raises(RandomStreamError):
        SemanticStream.restore(key(), _sign(state))


def test_continuation_in_a_separate_process(tmp_path):
    stream = SemanticStream(key())
    stream.generator.standard_normal(30)
    next_value = stream.checkpoint(cursor=30)
    path = tmp_path / "checkpoint.json"
    path.write_bytes(next_value)
    script = """
import json
import sys
from pathlib import Path
from sdo.rng import MAX_SEED, SemanticKey, SemanticStream
key = SemanticKey(MAX_SEED, "fictional", "issuer", "issuer:SYN1", "observation")
stream, cursor = SemanticStream.restore(key, Path(sys.argv[1]).read_bytes(), expected_cursor=30)
print(json.dumps([key.key_sha256, cursor, stream.generator.standard_normal(30).tolist()]))
"""
    output = subprocess.check_output([sys.executable, "-c", script, str(path)], cwd=tmp_path)
    sha, cursor, draws = json.loads(output)
    assert sha == key().key_sha256 and cursor == 30
    assert np.array_equal(draws, stream.generator.standard_normal(30))
