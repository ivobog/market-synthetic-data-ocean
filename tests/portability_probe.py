"""Produce compact public-fixture evidence from a freshly installed wheel."""

import json
import sys
from pathlib import Path

import sdo
from sdo.calendar import SessionCalendar
from sdo.config import ExperimentConfig
from sdo.rng import SemanticKey, SemanticStream, runtime_provenance

FIXTURES = Path(__file__).with_name("fixtures")


def main():
    assert Path(sdo.__file__).is_relative_to(sys.prefix)
    config = ExperimentConfig.from_json((FIXTURES / "foundation_config.json").read_bytes())
    calendar = SessionCalendar(config.calendar)
    golden = json.loads((FIXTURES / "rng_golden.json").read_bytes())
    keys = []
    for item in golden["keys"]:
        _, *parts = json.loads(item["canonical"])
        key = SemanticKey(*parts)
        keys.append(
            {
                "canonical": key.canonical_bytes().decode("ascii"),
                "sha256": key.key_sha256,
                "words": key.entropy_words,
                "raw": SemanticStream(key).generator.bit_generator.random_raw(4).tolist(),
                "normal": SemanticStream(key).generator.standard_normal(4).tolist(),
                "uniform": SemanticStream(key).generator.random(4).tolist(),
            }
        )
    result = {
        "environment": runtime_provenance(),
        "calendar": calendar.provenance,
        "config_sha256": config.config_sha256,
        "entities": [entry.entity_id for entry in config.universe],
        "keys": keys,
    }
    print("SDO_PORTABILITY " + json.dumps(result, sort_keys=True, ensure_ascii=True))


if __name__ == "__main__":
    main()
