"""Scheduled information publication over immutable private fiscal histories."""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from statistics import median
from time import perf_counter

from .._contracts import canonical_json, digest, strict_json
from ..finance.economics import AnnualRevenue, CompanyHistory
from ..finance.history import QUARTER_TABLE, iter_history_records
from ..finance.ledger import JOURNAL, OPENING, STATEMENT
from ..finance.model import BASIS, FiscalQuarter, stamp, time_from_record, utc
from ..finance.observations import DisclosedQuarter, DistressNotice, KnownShares
from .contracts import (
    FORECAST_BASIS,
    Event,
    Forecast,
    InformationError,
    InformationModel,
    LateBasis,
    PublicTape,
    TimestampQueue,
    quarter,
)
from .estimates import (
    analyst_panel,
    consensus,
    early_signal,
    eligible_forecasts,
    late_signal,
    panel_forecasts,
    prospective_guidance,
    revision,
    surprise,
)
from .scheduling import (
    ScheduleChange,
    event_clock,
    ordinary_announcement,
    release_sessions,
    revision_time,
)


def _clock(day, hour=0):
    return datetime.combine(day, time(hour), UTC)


@dataclass(frozen=True, slots=True)
class FiscalSource:
    period: FiscalQuarter
    late_basis: LateBasis
    statement_bytes: bytes | None
    journal: tuple[bytes, ...]
    distress_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class PublishedReport:
    disclosure: DisclosedQuarter
    public_values: dict

    @property
    def start(self):
        return date.fromisoformat(self.public_values["target"])


@dataclass(slots=True)
class _Issuer:
    shares: KnownShares
    panel: tuple
    reports: list = field(default_factory=list)
    forecasts: dict = field(default_factory=lambda: defaultdict(list))
    by_forecast: dict = field(default_factory=dict)
    schedules: dict = field(default_factory=lambda: defaultdict(list))
    distress: DistressNotice | None = None
    fiscal: set = field(default_factory=set)


class InformationEngine:
    """Global append-only publication machine with a public-only forecast interface."""

    def __init__(self, model, calendar):
        if type(model) is not InformationModel:
            raise InformationError("Expected a qualified information model")
        self.model, self.calendar = model, calendar
        self.queue, self.tape = TimestampQueue(), PublicTape(model.world)
        self.issuers = {}
        self._latent = []
        self.cutoff = None
        self._failed = False

    def _add(self, kind, issuer, time, key, payload=None):
        self.queue.add(Event.make(time, kind, issuer, key, payload))

    def add_history(self, history, *, changes=(), actual_times=None):
        """Add one immutable economic history. Optional time overrides are evaluator inputs."""
        if type(history) is not CompanyHistory or history.config.world != self.model.world:
            raise InformationError("Incompatible private fiscal history")
        posted = defaultdict(list)
        for table, row in history.ledger.canonical_records():
            if table == JOURNAL:
                posted[strict_json(row)["period"]].append(row)
        active = []
        for outcome in history.results:
            if outcome.status != "CENSORED":
                plan = outcome.plan
                basis = LateBasis(plan.planned_revenue, plan.state.gross_margin, plan.opex_ratio)
                active.append(
                    FiscalSource(
                        outcome.period,
                        basis,
                        outcome.statement_bytes,
                        tuple(posted[outcome.period.id]),
                        outcome.distress_at,
                    )
                )
        self._register(
            history.issuer,
            history.config.origin,
            history.opening.shares,
            active,
            changes,
            actual_times,
        )

    def add_sealed_history(self, path, request, revision, lock):
        """Re-admit exact history identity and project qualified inputs without regeneration."""
        if request.model.world != self.model.world:
            raise InformationError("Incompatible archived economic world")
        origin = request.model.origin
        for (_, issuer), records in iter_history_records(path, request, revision, lock):
            posted, statements, periods = defaultdict(list), {}, []
            shares = None
            for table, row in records:
                if table == JOURNAL:
                    posted[row["period"]].append(canonical_json(row))
                elif table == STATEMENT:
                    statements[row["period"]] = canonical_json(row)
                elif table == OPENING and row["period"] == origin.isoformat():
                    shares = row["outstanding_shares"]
                elif table == QUARTER_TABLE and row["status"] != "CENSORED":
                    periods.append(row)
            active = []
            for row in periods:
                plan, period_id = row["plan"], row["period"]
                period = quarter(date.fromisoformat(period_id))
                basis = LateBasis(
                    plan["planned_revenue"], plan["state"]["gross_margin"], plan["opex_ratio"]
                )
                active.append(
                    FiscalSource(
                        period,
                        basis,
                        statements.get(period_id),
                        tuple(posted[period_id]),
                        time_from_record(row["distress_at"]) if row["distress_at"] else None,
                    )
                )
            self._register(issuer, origin, shares, active, (), None)

    def _register(self, issuer, start, shares, sources, changes, actual_times):
        if self.cutoff is not None:
            raise InformationError("Register the fixed population before processing")
        if issuer in self.issuers or not sources:
            raise InformationError("Duplicate issuer or empty history")
        origin = _clock(start)
        share = KnownShares(
            self.model.world,
            issuer,
            shares,
            origin,
            origin,
            f"shares:{issuer}:opening",
        )
        state = _Issuer(share, analyst_panel(self.model, issuer))
        overrides = {} if actual_times is None else dict(actual_times)
        changes_by_period = defaultdict(list)
        for change in changes:
            if type(change) is not ScheduleChange or change.issuer != issuer:
                raise InformationError("Schedule change conflicts with issuer")
            changes_by_period[change.target].append(change)
        future = quarter(sources[-1].period.end)
        known_targets = {item.period.start for item in sources} | {future.start}
        if set(overrides) - known_targets or set(changes_by_period) - known_targets:
            raise InformationError("Schedule metadata targets an unknown quarter")
        self.issuers[issuer] = state
        self._add("opening_shares", issuer, origin, "opening")
        for source in sources:
            period = source.period
            self._register_period(issuer, period, source, changes_by_period, overrides)
            if source.distress_at is not None:
                at = source.distress_at
                notice = DistressNotice(
                    self.model.world,
                    issuer,
                    at,
                    at + timedelta(days=35),
                    f"distress-notice:{issuer}:{period.id}",
                )
                self._add("distress", issuer, notice.available_at, period.id, notice)
                if _clock(future.start) < notice.available_at:
                    self._register_period(issuer, future, None, changes_by_period, overrides)
                break
        else:
            self._register_period(issuer, future, None, changes_by_period, overrides)

    def _register_period(self, issuer, period, source, changes, overrides):
        start, target = _clock(period.start), period.id
        ordinary = ordinary_announcement(self.model, self.calendar, issuer, period)
        self._add(
            "schedule", issuer, start, f"{target}:initial", (period.start, ordinary, "initial")
        )
        last_public = start
        for change in sorted(changes.get(period.start, ()), key=lambda x: x.public_at):
            if not last_public < change.public_at < ordinary:
                raise InformationError("Schedule change is out of order or follows the prior plan")
            release_sessions(self.calendar, change.planned_at)
            self._add(
                "schedule",
                issuer,
                change.public_at,
                f"{target}:{change.vintage}",
                (period.start, change.planned_at, change.vintage),
            )
            ordinary, last_public = change.planned_at, change.public_at
        self._add("early", issuer, _clock(period.start + timedelta(days=10), 15), target, period)
        if source is not None:
            self._add(
                "late",
                issuer,
                _clock(period.end - timedelta(days=7), 15),
                target,
                (period, source.late_basis),
            )
            self._add("fiscal", issuer, period.closing_time, target, source)
        actual = overrides.get(period.start, ordinary)
        if source is not None and source.statement_bytes is not None and actual is not None:
            if utc(actual) <= max(period.closing_time, last_public):
                raise InformationError("Actual distribution predates close or eligible schedule")
            release_sessions(self.calendar, actual)
            self._add("release", issuer, actual, target, source)
        elif period.start in overrides and actual is not None:
            raise InformationError("Actual release requires a completed fiscal result")

    def add_forecast(self, forecast):
        """Admit an explicit external fictional forecast vintage, including withdrawal fixtures."""
        if (
            self.cutoff is not None
            or type(forecast) is not Forecast
            or (forecast.world != self.model.world or forecast.issuer not in self.issuers)
        ):
            raise InformationError("Conflicting explicit forecast input")
        self._add(
            "forecast",
            forecast.issuer,
            forecast.public_at,
            f"{forecast.target}:{forecast.analyst}:{forecast.vintage}",
            forecast,
        )

    def advance(self, cutoff, *, timings=None):
        utc(cutoff)
        if self._failed or (self.cutoff is not None and cutoff < self.cutoff):
            raise InformationError("Use deterministic replay for a previous or failed queue state")
        self._failed = True
        for event in self.queue.consume(cutoff):
            started = perf_counter() if timings is not None else None
            self._process(event)
            if started is not None:
                timings[event.kind] = timings.get(event.kind, 0) + perf_counter() - started
        self.cutoff = cutoff
        self._failed = False

    def _process(self, event):
        state = self.issuers[event.issuer]
        issuer, at, body = event.issuer, event.at, event.payload
        if event.kind == "fiscal":
            state.fiscal.add(body.period.start)
        elif event.kind == "opening_shares":
            self.tape.put(
                "shares",
                state.shares.source_ref,
                issuer,
                at,
                {
                    "effective_at": stamp(state.shares.effective_at),
                    "amount": state.shares.amount,
                    "unit": "thousand_shares",
                },
            )
        elif event.kind == "schedule":
            target, planned, vintage = body
            schedules = state.schedules[target]
            rid = f"schedule:{issuer}:{target}:{vintage}"
            self.tape.put(
                "schedule",
                rid,
                issuer,
                at,
                {
                    "target": target.isoformat(),
                    "planned_at": stamp(planned),
                    "vintage": vintage,
                    "supersedes": schedules[-1][2] if schedules else None,
                },
            )
            schedules.append((at, planned, rid))
        elif event.kind == "distress":
            self.tape.put(
                "distress",
                body.source_ref,
                issuer,
                at,
                {"occurred_at": stamp(body.occurred_at), "status": "TERMINAL_DISTRESS"},
            )
            state.distress = body
        elif event.kind in ("early", "late"):
            self._signal(state, issuer, at, event.kind, body)
        elif event.kind == "forecast":
            self._forecast(state, body)
        elif event.kind == "release":
            self._release(state, issuer, at, body)
        elif event.kind == "revision":
            self._revision(state, issuer, at, *body)

    def _signal(self, state, issuer, at, stage, payload):
        period, basis = (payload, None) if stage == "early" else payload
        rid = f"signal:{issuer}:{period.id}:{stage}"
        signal, source = None, state.shares.source_ref
        if state.distress is None:
            if stage == "early":
                prior = [
                    r
                    for r in state.reports
                    if r.start < period.start
                    and r.disclosure.available_at <= at
                    and r.public_values["income"]["revenue"] > 0
                ]
                if prior:
                    report = max(prior, key=lambda r: r.start)
                    source = report.disclosure.source_ref
                    signal = early_signal(self.model, rid, report.public_values["income"], at)
            else:
                signal = late_signal(self.model, issuer, period, rid, basis, at)
                noise = float(self.model.stream("latent-belief", issuer, period.id).normal(0, 0.03))
                self._latent.append((issuer, period.id, stamp(at), signal.net_margin + noise))
        self.tape.put(
            "signal",
            rid,
            issuer,
            at,
            {
                "target": period.id,
                "stage": stage,
                "revenue": signal.sales if signal else None,
                "net_margin": signal.net_margin if signal else None,
                "status": "AVAILABLE" if signal else "MISSING",
                "reason": "QUALIFIED"
                if signal
                else ("TERMINAL_DISTRESS" if state.distress else "NO_ELIGIBLE_PRIOR_REPORT"),
                "source_refs": [source] if signal else [],
            },
        )
        if signal:
            for forecast in panel_forecasts(
                self.model,
                issuer,
                state.panel,
                period.start,
                stage,
                signal,
                at,
                state.shares.amount,
                state.shares.source_ref,
            ):
                self._forecast(state, forecast)

    def _forecast(self, state, row):
        if row.supersedes is not None:
            old = state.by_forecast.get(row.supersedes)
            if (
                old is None
                or (row.target, row.analyst, row.basis) != (old.target, old.analyst, old.basis)
                or (row.public_at, row.id) <= (old.public_at, old.id)
            ):
                raise InformationError("Forecast supersession requires an eligible predecessor")
        elif row.withdrawn:
            raise InformationError("Withdrawal requires a superseded forecast")
        if not all(
            self.tape.eligible_source(ref, row.issuer, row.issued_at) for ref in row.sources
        ):
            raise InformationError("Ineligible forecast source at issue")
        self.tape.put("forecast", row.id, row.issuer, row.public_at, row.payload())
        state.by_forecast[row.id] = row
        state.forecasts[row.target].append(row)

    def _freeze(self, state, issuer, target, at, metric, released):
        value = consensus(state.forecasts[target], issuer, target, at, metric, strict=True)
        identifier = f"consensus:{issuer}:{released}:{target}:{metric}"
        self.tape.put("consensus", identifier, issuer, at, value)
        return identifier, value

    def _release(self, state, issuer, at, source):
        fiscal = source.period
        if fiscal.start not in state.fiscal:
            raise InformationError("Publication lacks completed private fiscal event")
        record = strict_json(source.statement_bytes)
        rid = f"report:{issuer}:{fiscal.id}:initial"
        disclosure = DisclosedQuarter.bind(
            record, (strict_json(r) for r in source.journal), at, rid
        )
        values = {
            "target": fiscal.id,
            "period_end_exclusive": fiscal.end.isoformat(),
            "report_type": "quarterly",
            "vintage": "initial",
            "issued_at": stamp(at),
            "currency": "USD",
            "scale": 1000,
            "basis": BASIS,
            "supersedes": None,
            "income": record["income"],
            "cash_flow": record["cash_flow"],
            "balance": record["balance"],
            "shares": record["shares"],
            "basic_eps": record["eps"],
            "dividends": disclosure.dividends,
        }
        self.tape.put("report", rid, issuer, at, values)
        state.reports.append(PublishedReport(disclosure, values))
        next_target = fiscal.end
        freezes, packets, guidance_refs = {}, [], []
        event_ref = f"release:{issuer}:{fiscal.id}:initial"
        for target in (fiscal.start, next_target):
            for metric in ("revenue", "basic_eps"):
                freezes[target, metric] = self._freeze(state, issuer, target, at, metric, fiscal.id)
        actuals = {"revenue": values["income"]["revenue"], "basic_eps": values["basic_eps"]}
        for metric, actual in actuals.items():
            ref, frozen = freezes[fiscal.start, metric]
            if metric == "revenue" and actual <= 0:
                continue  # No positive-sales earnings event in the ordinary operating profile.
            packet = f"surprise:{issuer}:{fiscal.id}:actual:{metric}"
            self.tape.put(
                "surprise",
                packet,
                issuer,
                at,
                surprise(actual, frozen, metric)
                | {
                    "release_ref": event_ref,
                    "target": fiscal.id,
                    "signal_kind": "ACTUAL",
                    "actual_ref": rid,
                    "consensus_ref": ref,
                },
            )
            packets.append(packet)
        if actuals["revenue"] > 0 and (state.distress is None or state.distress.available_at > at):
            guidance = prospective_guidance(
                self.model, issuer, next_target, values["income"], state.shares.amount
            )
            ref = f"guidance:{issuer}:{fiscal.id}:initial"
            guidance_refs.append(ref)
            self.tape.put("guidance", ref, issuer, at, guidance | {"report_ref": rid})
            for metric in ("revenue", "basic_eps"):
                con_ref, frozen = freezes[next_target, metric]
                packet = f"surprise:{issuer}:{fiscal.id}:guidance:{metric}"
                self.tape.put(
                    "surprise",
                    packet,
                    issuer,
                    at,
                    surprise(guidance[metric][1], frozen, metric)
                    | {
                        "release_ref": event_ref,
                        "target": next_target.isoformat(),
                        "signal_kind": "GUIDANCE",
                        "actual_ref": ref,
                        "consensus_ref": con_ref,
                    },
                )
                packets.append(packet)
            prior = eligible_forecasts(
                state.forecasts[next_target], issuer, next_target, at, strict=True
            )
            if prior:
                when = revision_time(self.calendar, at)
                self._add("revision", issuer, when, fiscal.id, (prior, guidance, ref, fiscal.id))
        plan = state.schedules[fiscal.start][-1]
        self.tape.put(
            "release",
            event_ref,
            issuer,
            at,
            event_clock(self.calendar, at)
            | {
                "target": fiscal.id,
                "event_type": "QUARTERLY_EARNINGS",
                "report_ref": rid,
                "schedule_ref": plan[2],
                "planned_at": stamp(plan[1]),
                "actual_at": stamp(at),
                "observed_at": stamp(at),
                "guidance_refs": guidance_refs,
                "consensus_refs": [ref for ref, _ in freezes.values()],
                "surprise_refs": packets,
                "basis": BASIS,
                "status": "AVAILABLE",
            },
        )

    def _revision(self, state, issuer, at, prior, guidance, ref, period_key):
        if state.distress is not None:
            return
        revisions = [revision(row, guidance, at, ref, f"revision-{period_key}") for row in prior]
        for row in revisions:
            self._forecast(state, row)
        self.tape.put(
            "revision",
            f"revision:{issuer}:{period_key}",
            issuer,
            at,
            {
                "target": guidance["target"],
                "classification": "GUIDANCE_REPROCESSING",
                "guidance_ref": ref,
                "basis": FORECAST_BASIS,
                "previous_refs": [row.id for row in prior],
                "forecast_refs": [r.id for r in revisions],
                "analyst_ids": [r.analyst for r in revisions],
                "eps_median_before": median(r.basic_eps for r in prior),
                "eps_median_after": median(r.basic_eps for r in revisions),
                "revenue_median_before": median(r.revenue for r in prior),
                "revenue_median_after": median(r.revenue for r in revisions),
            },
        )

    def report_history(self, issuer, cutoff):
        self._view_clock(cutoff)
        return tuple(
            sorted(
                (r for r in self.issuers[issuer].reports if r.disclosure.available_at <= cutoff),
                key=lambda r: r.start,
            )
        )

    def calendar_schedule(self, issuer, cutoff):
        self._view_clock(cutoff)
        state = self.issuers[issuer]
        released = {r.start for r in state.reports if r.disclosure.available_at <= cutoff}
        choices = [
            (plan[1], target, plan[2], plan[0])
            for target, plans in state.schedules.items()
            if target not in released
            and (known := [item for item in plans if item[0] <= cutoff])
            and (plan := known[-1])[1] > cutoff
        ]
        return min(choices, default=None)

    def disclosed_credit(self, issuer, cutoff):
        """Qualified annual-revenue adapter for a future coupled economics profile."""
        reports = self.report_history(issuer, cutoff)
        years = defaultdict(list)
        for row in reports:
            years[row.start.year].append(row)
        return tuple(
            AnnualRevenue(
                issuer,
                year,
                sum(row.public_values["income"]["revenue"] for row in rows),
                max(row.disclosure.available_at for row in rows),
                f"annual:{issuer}:{year}",
            )
            for year, rows in sorted(years.items())
            if len(rows) == 4
        )

    def _view_clock(self, cutoff):
        if self._failed or self.cutoff is None or utc(cutoff) > self.cutoff:
            raise InformationError("Advance the queue through the requested observation clock")

    def public_rows(self, cutoff, issuer=None):
        self._view_clock(cutoff)
        return self.tape.rows(cutoff, issuer)

    def checkpoint(self):
        self._view_clock(self.cutoff)
        return canonical_json(
            {
                "cutoff": stamp(self.cutoff),
                "public_digest": digest(b"\n".join(self.tape.at(self.cutoff))),
                "latent_digest": digest(canonical_json(sorted(self._latent))),
            }
        )

    def replay_to(self, checkpoint):
        if self.cutoff is not None:
            raise InformationError("Replay starts with an unprocessed registration")
        self.advance(time_from_record(strict_json(checkpoint)["cutoff"]))
        if self.checkpoint() != checkpoint:
            raise InformationError("Information replay does not match the checkpoint")
