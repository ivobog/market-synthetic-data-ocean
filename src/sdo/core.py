"""Bounded scenario generation, public datasets and paired run publication."""

import math
import os
import shutil
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from itertools import groupby
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

from ._contracts import canonical_json, digest, fields, strict_json
from .artifacts import ArtifactError, StreamPublication, _directory, verify_artifact
from .identity import RunIdentity, new_invocation_id
from .market.engine import MarketEngine
from .market.records import BARS, QUOTES, block_records, canonical_line, opening_records, utc_text
from .market.spec import MarketConfig, MarketError
from .public_data import (
    CONTRACT,
    FUND_BARS,
    FUND_QUOTES,
    MANIFEST,
    MEMBERS,
    OBS,
    REL,
    clocks,
    seal_manifest,
    verify_public,
)
from .scenario import MECHANISMS, Scenario
from .technical import ObservationCompiler, ShareCount, export_snapshot, relative_rows
from .technical.inputs import FUND_BASIS, PRICE_BASIS, RETURN_BASIS, parse_stamp

CONTEXT = "truth/run_context.json"
INTERVENTIONS = "truth/interventions.jsonl"
ATTRIBUTION = "truth/attribution.jsonl"
EARNINGS = "truth/earnings_contributions.jsonl"
EARNINGS_EVENTS = "truth/earnings_events.jsonl"
SCOPES = {"latest", "observed", "full"}


def now():
    return utc_text(datetime.now(UTC))


def load_request(payload):
    data = fields(strict_json(payload), {"schema_version", "market", "shares"}, {"scenario"})
    if type(data["schema_version"]) is not int or data["schema_version"] != 1:
        raise MarketError("Unsupported core request version")
    config = MarketConfig.from_json(canonical_json(data["market"]))
    if type(data["shares"]) is not list:
        raise MarketError("Expected the separate benchmark share-count records")
    shares = {}
    for item in data["shares"]:
        row = fields(item, {"listing_id", "shares", "known_at", "source_id"})
        listing = row["listing_id"]
        if listing in shares:
            raise MarketError("Duplicate benchmark share input")
        shares[listing] = ShareCount(row["shares"], parse_stamp(row["known_at"]), row["source_id"])
    scenario = Scenario.from_mapping(data.get("scenario", Scenario().as_dict()))
    return config, scenario, shares


def _context(config, scenario, shares, history, snapshots, branch):
    return {
        "schema_version": 1,
        "market": strict_json(config.canonical_bytes()),
        "scenario": scenario.as_dict(),
        "shares": [
            {
                "listing_id": key,
                "shares": share.shares,
                "known_at": utc_text(share.known_at),
                "source_id": share.source_id,
            }
            for key, share in sorted(shares.items())
        ],
        "history_scope": history,
        "snapshot_scope": snapshots,
        "branch": branch,
    }


class _Public:
    def __init__(self, publication):
        self.publication = publication
        self.counts = Counter()
        self.statuses = {}
        self.dataset_id = new_invocation_id()

    def record(self, name, row):
        self.publication.append("public/" + name, canonical_line(row))
        self.counts[name] += 1
        if "status" in row:
            self.statuses.setdefault(name, Counter())[row["status"]] += 1

    def csv(self, name, payload, rows):
        self.publication.write("public/" + name, payload)
        self.counts[name] = rows

    def seal(self, start, end, *, contract=CONTRACT):
        for name in self.counts:
            path = "public/" + name
            if path in self.publication.opened:
                self.publication.finish(path)
        files = []
        for name, count in sorted(self.counts.items()):
            record = self.publication.entries["public/" + name].as_dict()
            files.append(
                record
                | {"path": name, "records": count, "statuses": dict(self.statuses.get(name, {}))}
            )
        self.publication.write(
            "public/" + MANIFEST,
            seal_manifest(
                {
                    "schema_version": 1,
                    "dataset_id": self.dataset_id,
                    "fictional": True,
                    "contract_id": contract,
                    "session_range": {"start": start, "end": end},
                    "observation_clocks": clocks(),
                    "price_bases": [PRICE_BASIS, FUND_BASIS],
                    "return_basis": RETURN_BASIS,
                    "files": files,
                }
            ),
        )


class _InterventionTrace:
    def __init__(self, engine, publication, branch):
        self.engine = engine
        self.publication = publication
        self.branch = branch
        self.means = {item.assignment.id: [] for item in engine.schedules}
        self.rows = 0

    def advance(self, index, block, offset):
        active = [
            item
            for item in self.engine.schedules
            if (item.assignment.enabled and item.start <= index < item.stop)
        ]
        if not active:
            return
        day = self.engine.calendar.at(index).date.isoformat()
        total = block.log_returns[:, offset]
        background = (
            total if block.background_returns is None else block.background_returns[:, offset]
        )
        for item in active:
            rule = item.assignment
            mean = math.fsum(float(total[p]) for p in item.positions) / len(item.positions)
            self.means[rule.id].append(mean)
            for position in item.positions:
                listing = self.engine.listings[position]
                row = {
                    "world_id": self.engine.config.world_id,
                    "listing_id": listing.entity_id,
                    "session_date": day,
                    "session_index": index,
                    "mechanism_id": rule.mechanism,
                    "mechanism_version": rule.version,
                    "event_id": rule.id,
                    "active_kernel_id": rule.id,
                    "component_log_return": rule.log_return,
                    "background_log_return": float(background[position]),
                    "total_log_return": float(total[position]),
                    "state_effect": None,
                    "source_ref": "scenario-instance:" + rule.id,
                    "availability_phase": "REGULAR_SESSION_OPEN",
                }
                self.publication.append(ATTRIBUTION, canonical_line(row))
                self.rows += 1

    def finish(self):
        for item in self.engine.schedules:
            rule = item.assignment
            mechanism = MECHANISMS[rule.mechanism, rule.version]
            planned = self.engine.calendar.at(item.start)
            actual = self.means[rule.id]
            activated = bool(actual)
            complete = len(actual) == rule.duration
            realized = math.fsum(actual) if actual else None
            outcome = (
                ("PASS" if realized * rule.log_return > 0 else "FAIL")
                if (complete and rule.log_return != 0)
                else "NOT_APPLICABLE"
                if complete
                else "NOT_RUN"
            )
            row = {
                "world_id": self.engine.config.world_id,
                "scenario_instance_id": rule.id,
                "mechanism_id": mechanism.id,
                "mechanism_version": mechanism.version,
                "branch_id": self.branch,
                "scope": rule.scope,
                "targets": {"id": rule.target, "listing_count": len(item.positions)},
                "parameters": {"duration": rule.duration, "daily_log_return": rule.log_return},
                "planned_at": utc_text(planned.open_utc),
                "actual_at": utc_text(planned.open_utc) if activated else None,
                "activation_status": "ACTIVATED"
                if activated
                else "PENDING"
                if rule.enabled
                else "DISABLED",
                "expected_predicate": mechanism.predicate,
                "outcome": {
                    "definition": mechanism.outcome,
                    "status": outcome,
                    "log_return": realized,
                },
                "censoring": "RIGHT_CENSORED"
                if activated and not complete
                else "PENDING"
                if rule.enabled and not activated
                else "NONE",
                "scheduled_sessions": rule.duration,
                "realized_sessions": len(actual),
                "start_index": item.start,
                "stop_index_exclusive": item.stop,
            }
            self.publication.append(INTERVENTIONS, canonical_line(row))


def generate(
    config,
    root,
    catalogue,
    *,
    scenario=None,
    response=None,
    shares=None,
    revision,
    lock,
    history="latest",
    snapshots="latest",
    checkpoint_at=None,
    branch=None,
    timings=None,
):
    """Run one fictional market and publish selected scopes only after successful completion."""
    if config.mode != "bars" or history not in SCOPES or snapshots not in {"latest", "all"}:
        raise MarketError("Invalid core market output scope")

    def timed(phase, operation, *args, **kwargs):
        if timings is None:
            return operation(*args, **kwargs)
        started = perf_counter()
        try:
            return operation(*args, **kwargs)
        finally:
            timings[phase] = timings.get(phase, 0.0) + perf_counter() - started

    scenario = Scenario() if scenario is None else scenario
    shares = {} if shares is None else shares
    engine = MarketEngine(
        config, scenario=None if not scenario.assignments else scenario, response=response
    )
    window = config.experiment.export_window
    start = max(0, engine.next_index, window.start if window else 0)
    stop = window.stop if window else config.stop_index
    if start >= stop:
        raise MarketError("Core output needs at least one complete observable session")
    if checkpoint_at is not None and (
        type(checkpoint_at) is not int or not engine.next_index < checkpoint_at < config.stop_index
    ):
        raise MarketError("Checkpoint cursor must follow a transition and precede the horizon")
    native_start = stop - 1 if history == "latest" else start
    if history == "full":
        native_start = engine.next_index
    chosen = range(native_start, stop)
    initial_rows = list(opening_records(engine, unfiltered=True))
    initial_quotes = [row for name, row in initial_rows if name == QUOTES]
    compiler = ObservationCompiler(
        config.world_id,
        config.experiment.universe,
        engine.calendar,
        config.initial_index,
        initial_quotes,
        shares=shares,
    )
    context = _context(config, scenario, shares, history, snapshots, branch) | {
        "checkpoint_at": checkpoint_at,
        "calendar": engine.calendar.provenance,
    }
    if engine.response is not None:
        context["earnings_response"] = engine.response.provenance()
    identity = RunIdentity(digest(canonical_json(context)), revision, lock)
    execution_start = now()
    checkpoint_digest = None
    private_counts = Counter()
    with StreamPublication(root, identity) as pub:
        public = _Public(pub)
        trace = _InterventionTrace(engine, pub, branch)
        published_entities = set()
        for name, row in initial_rows:
            if name.endswith("universe.jsonl"):
                public.record(name, row)
                published_entities.add(row["entity_id"])
            elif history == "full":
                public.record(name, row)
        for entity in compiler.entities:
            if entity.entity_id not in published_entities:
                public.record(
                    "native/universe.jsonl", {"world_id": config.world_id, **entity.as_dict()}
                )
        if history == "full":
            for row in compiler.opening_funds():
                public.record(FUND_QUOTES, row)
        try:
            while engine.remaining:
                count = min(engine.remaining, 16)
                if checkpoint_at is not None and engine.next_index < checkpoint_at:
                    count = min(count, checkpoint_at - engine.next_index)
                block = timed("market_s", engine.advance, count)
                if engine.response is not None:
                    for day in block.earnings:
                        for contribution in day:
                            payload = asdict(contribution) | {
                                "method": context["earnings_response"]["method"],
                                "mechanism": context["earnings_response"]["mechanism"],
                                "world_id": config.world_id,
                            }
                            timed(
                                "earnings_serialization_s",
                                pub.append,
                                EARNINGS,
                                canonical_line(payload),
                            )
                            private_counts[EARNINGS] += 1
                native = block_records(
                    engine, block, private_factors=True, truth_indices=chosen, unfiltered=True
                )
                for index, records in groupby(native, key=lambda item: item[1]["session_index"]):
                    bar_rows = []
                    for name, row in records:
                        if name == BARS:
                            bar_rows.append(row)
                        if index in chosen:
                            if name.startswith("private/"):
                                table = "truth/" + name.split("/", 1)[1]
                                pub.append(table, canonical_line(row))
                                private_counts[table] += 1
                            else:
                                public.record(name, row)
                    timed(
                        "scenario_trace_s", trace.advance, index, block, index - block.indices.start
                    )
                    save_csv = index == stop - 1 or snapshots == "all" and start <= index < stop
                    native_visible = index in chosen
                    snapshot = timed(
                        "compile_s",
                        compiler.advance,
                        index,
                        bar_rows,
                        emit=native_visible or save_csv,
                        portfolio_records=native_visible,
                    )
                    if native_visible:
                        for name, rows in (
                            (FUND_BARS, snapshot.fund_rows),
                            (MEMBERS, snapshot.memberships),
                            (OBS, snapshot.observations()),
                            (REL, relative_rows(snapshot)),
                        ):
                            for row in rows:
                                if name == MEMBERS:
                                    row = {
                                        key: value
                                        for key, value in row.items()
                                        if key != "share_input_ref"
                                    }
                                public.record(name, row)
                    if save_csv:
                        output, receipt = timed("csv_s", export_snapshot, snapshot, catalogue)
                        path = "snapshots/" + snapshot.session.date.isoformat() + "/"
                        for kind, filename in (("stock", "stocks.csv"), ("etf", "etfs.csv")):
                            public.csv(
                                path + filename, output[kind], receipt["layouts"][kind]["rows"]
                            )
                        public.record(
                            path + "observations.jsonl",
                            receipt
                            | {
                                "price_bases": [PRICE_BASIS, FUND_BASIS],
                                "return_basis": RETURN_BASIS,
                            },
                        )
                if engine.next_index == checkpoint_at:
                    checkpoint = timed("checkpoint_s", engine.checkpoint)
                    checkpoint_digest = digest(checkpoint)
                    pub.write("truth/market_checkpoint.json", checkpoint)
                    engine = timed(
                        "checkpoint_s",
                        MarketEngine.restore,
                        config,
                        checkpoint,
                        scenario=None if not scenario.assignments else scenario,
                        response=response,
                    )
        except (ArithmeticError, ValueError) as exc:
            pub.write("truth/failure.json", canonical_json({"status": "FAIL", "reason": str(exc)}))
            raise
        trace.finish()
        if engine.response is not None:
            for row in engine.response.receipts(config.initial_index + 1, config.stop_index):
                timed("earnings_serialization_s", pub.append, EARNINGS_EVENTS, canonical_line(row))
                private_counts[EARNINGS_EVENTS] += 1
        private_counts[ATTRIBUTION] = trace.rows
        private_counts[INTERVENTIONS] = len(engine.schedules)
        first_public = (
            config.initial_index
            if history == "full"
            else min(native_start, start if snapshots == "all" else stop - 1)
        )
        public.seal(
            engine.calendar.at(first_public).date.isoformat(),
            engine.calendar.at(stop - 1).date.isoformat(),
        )
        pub.write(
            CONTEXT,
            canonical_json(
                context
                | {
                    "run_id": identity.run_id,
                    "invocation_id": pub.invocation,
                    "dataset_id": public.dataset_id,
                    "checkpoint_sha256": checkpoint_digest,
                    "started_at": execution_start,
                    "completed_at": now(),
                    "private_record_counts": dict(private_counts),
                }
            ),
        )
        return timed("atomic_publish_s", pub.publish)


def verify_run(directory, catalogue, *, scan=True):
    private = verify_artifact(directory)
    root = Path(directory)
    provenance = strict_json((root / CONTEXT).read_bytes())
    manifest = verify_public(root / "public", catalogue=catalogue, scan=scan)
    if (provenance["run_id"], provenance["invocation_id"], provenance["dataset_id"]) != (
        private.identity.run_id,
        private.invocation_id,
        manifest["dataset_id"],
    ):
        raise ArtifactError("Private run and public dataset identity mismatch")
    checkpoint = provenance["checkpoint_sha256"]
    if checkpoint is not None and not any(
        entry.path == "truth/market_checkpoint.json" and entry.sha256 == checkpoint
        for entry in private.files
    ):
        raise ArtifactError("Recorded market checkpoint seal differs")
    identity_context = {
        key: value
        for key, value in provenance.items()
        if key
        not in {
            "run_id",
            "invocation_id",
            "dataset_id",
            "checkpoint_sha256",
            "started_at",
            "completed_at",
            "private_record_counts",
        }
    }
    if digest(canonical_json(identity_context)) != private.identity.config_sha256:
        raise ArtifactError("Resolved private configuration seal differs")
    return private, manifest


def handoff(run, destination, catalogue, *, scan=True):
    source = Path(run) / "public"
    manifest = verify_public(source, catalogue=catalogue, scan=scan)
    parent = _directory(destination)
    target = parent / manifest["dataset_id"]
    if os.path.lexists(target):
        raise ArtifactError("Public dataset handoff already exists")
    stage = Path(mkdtemp(prefix=".handoff-", dir=parent))
    for name in [MANIFEST, *(entry["path"] for entry in manifest["files"])]:
        output = stage / name
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, output)
    verify_public(stage, catalogue=catalogue, scan=False)
    if os.path.lexists(target):
        raise ArtifactError("Public dataset handoff already exists")
    stage.rename(target)
    return target


def paired(config, scenario, root, catalogue, **options):
    root = _directory(root)
    if not scenario.assignments:
        raise MarketError("A paired intervention requires explicit scenario assignments")
    if options.get("history") not in {"observed", "full"}:
        raise MarketError("Paired replay requires observed or full histories")
    experiment_id = new_invocation_id()
    baseline = generate(config, root, catalogue, **options, branch=experiment_id + ":baseline")
    treated = generate(
        config,
        root,
        catalogue,
        **options,
        branch=experiment_id + ":intervention",
        scenario=scenario,
    )
    return experiment_id, baseline, treated
