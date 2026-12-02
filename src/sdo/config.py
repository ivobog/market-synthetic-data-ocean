"""Strict resolution of the private SDO-03B experiment configuration."""

from dataclasses import asdict, dataclass

from ._contracts import canonical_json, digest, fields, integer, iso_date, strict_json, text
from .calendar import CalendarSpec, SessionCalendar
from .identity import Entity, RunIdentity, resolve_universe
from .rng import MAX_SEED, STREAM_VERSION, SemanticKey

CONFIG_VERSION = 1


class ConfigurationError(ValueError):
    """An experiment configuration failed validation."""


@dataclass(frozen=True, slots=True)
class ModelIdentity:
    id: str
    version: str
    namespace: str


@dataclass(frozen=True, slots=True)
class Warmup:
    sessions: int
    quarters: int


@dataclass(frozen=True, slots=True)
class ExportWindow:
    start: int
    stop: int


@dataclass(frozen=True, slots=True, init=False)
class ExperimentConfig:
    """Immutable result of resolving a schema-1 configuration."""

    model: ModelIdentity
    seed: int
    calendar: CalendarSpec
    horizon: int
    warmup: Warmup
    universe: tuple[Entity, ...]
    stream_version: str
    export_window: ExportWindow | None

    def __new__(cls):
        raise TypeError("Resolve an experiment with from_json or from_mapping")

    @classmethod
    def from_json(cls, payload: bytes):
        try:
            return cls.from_mapping(strict_json(payload))
        except (ValueError, AttributeError) as exc:
            raise ConfigurationError(str(exc)) from exc

    @classmethod
    def from_mapping(cls, value):
        try:
            data = fields(
                value,
                {
                    "schema_version",
                    "model",
                    "seed",
                    "calendar",
                    "horizon",
                    "warmup",
                    "universe",
                    "stream_version",
                },
                {"export_window"},
            )
            integer(data["schema_version"], "schema_version", CONFIG_VERSION, CONFIG_VERSION)
            seed = integer(data["seed"], "seed", 0, MAX_SEED)
            if text(data["stream_version"], "stream_version") != STREAM_VERSION:
                raise ValueError("Unsupported stream convention")
            model = ModelIdentity(
                **{
                    key: text(item, f"model.{key}")
                    for key, item in fields(data["model"], {"id", "version", "namespace"}).items()
                }
            )
            raw = fields(data["calendar"], {"mic", "origin", "range_start", "range_end", "version"})
            spec = CalendarSpec(
                text(raw["mic"], "calendar.mic"),
                iso_date(raw["origin"]),
                iso_date(raw["range_start"]),
                iso_date(raw["range_end"]),
                text(raw["version"], "calendar.version"),
            )
            first, last = SessionCalendar(spec).index_bounds
            horizon = integer(data["horizon"], "horizon", 0, last + 1)
            warm = fields(data["warmup"], {"sessions", "quarters"})
            quarter_index = 4 * (spec.origin.year - 1) + (spec.origin.month - 1) // 3
            warmup = Warmup(
                integer(warm["sessions"], "warmup.sessions", 0, -first),
                integer(warm["quarters"], "warmup.quarters", 0, quarter_index),
            )
            window = data.get("export_window")
            export = None
            if window is not None:
                window = fields(window, {"start", "stop"})
                start = integer(window["start"], "export_window.start", 0, horizon)
                export = ExportWindow(
                    start, integer(window["stop"], "export_window.stop", start, horizon)
                )
            result = object.__new__(cls)
            values = {
                "model": model,
                "seed": seed,
                "calendar": spec,
                "horizon": horizon,
                "warmup": warmup,
                "universe": resolve_universe(data["universe"]),
                "stream_version": STREAM_VERSION,
                "export_window": export,
            }
            for key, item in values.items():
                object.__setattr__(result, key, item)
            return result
        except (ValueError, TypeError) as exc:
            raise ConfigurationError(str(exc)) from exc

    def as_dict(self):
        return {
            "schema_version": CONFIG_VERSION,
            "model": asdict(self.model),
            "seed": self.seed,
            "calendar": self.calendar.as_dict(),
            "horizon": self.horizon,
            "warmup": asdict(self.warmup),
            "universe": [item.as_dict() for item in self.universe],
            "stream_version": self.stream_version,
            "export_window": None if self.export_window is None else asdict(self.export_window),
        }

    def canonical_bytes(self):
        return canonical_json(self.as_dict())

    @property
    def config_sha256(self):
        return digest(self.canonical_bytes())

    def run_identity(self, *, generator_revision, dependency_lock_sha256):
        return RunIdentity(self.config_sha256, generator_revision, dependency_lock_sha256)

    def random_key(self, component, entity_id, stream_purpose):
        """Create a semantic key without consuming randomness."""
        return SemanticKey(self.seed, self.model.namespace, component, entity_id, stream_purpose)
