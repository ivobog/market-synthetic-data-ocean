"""Immutable, fixed-origin earnings plans consumed in bounded market blocks."""

import math
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType

import numpy as np

from .._contracts import canonical_json, digest
from ..calendar import FIRST_DATE, LAST_DATE, CalendarSpec, SessionCalendar
from ..finance.model import stamp
from ..information.scheduling import release_sessions
from .admission import AdmittedHistory, EarningsPacket
from .model import (
    METHOD,
    SUPPORT,
    Contribution,
    Mechanism,
    ResponseError,
    ResponsePolicy,
    kernel,
    score,
)

_KERNELS = {10: kernel(10), 15: kernel(15)}


@lru_cache(maxsize=8)
def _calendar(mic, origin, version):
    return SessionCalendar(CalendarSpec(mic, origin, FIRST_DATE, LAST_DATE, version))


def _binding(config):
    cal = config.experiment.calendar
    return (
        config.world_id,
        cal.mic,
        cal.origin,
        cal.version,
        tuple((row.issuer_id, row.entity_id, row.sector_id) for row in config.listings),
    )


@dataclass(frozen=True, slots=True)
class Planned:
    packet: EarningsPacket
    listing: str
    sector: str
    start: int
    observable_z: float | None
    latent_eps: float | None
    latent_z: float | None
    mass: float
    fraction: float
    half_life: int
    known_load: int | None
    status: str
    noise: tuple

    def own(self, lag):
        if self.status != "QUALIFIED":
            return 0.0
        if lag == 0:
            return self.fraction * self.mass
        if 1 <= lag <= SUPPORT:
            return (1 - self.fraction) * self.mass * _KERNELS[self.half_life][lag - 1]
        return 0.0


def _attention_load(calendar, history, starts):
    updates = []
    for schedule in history.schedules:
        index = release_sessions(calendar, schedule.planned_at)[1].index
        updates.append((schedule.public_at, 0, schedule.issuer, schedule.target, index))
    updates.extend(
        (event.actual_at, 1, event.issuer, event.target, None) for event in history.packets
    )
    updates.sort()
    book, counts, result = {}, Counter(), {}
    cursor = 0
    for start in sorted(set(starts)):
        # A session at the very beginning of the admitted calendar has no qualified prior close.
        as_of = calendar.at(start - 1).close_utc
        while cursor < len(updates) and updates[cursor][0] < as_of:
            _, _, issuer, target, plan = updates[cursor]
            key = issuer, target
            previous = book.pop(key, None)
            if previous is not None:
                counts[previous] -= 1
            if plan is not None:
                book[key] = plan
                counts[plan] += 1
            cursor += 1
        result[start] = counts[start]
    return result


def _event(event, listing, sector, start, world, policy, load):
    obs, latent, private_z = None, None, None
    status = event.available_reason
    if status == "QUALIFIED":
        obs = score(
            event.eps_actual - event.eps_consensus,
            event.eps_consensus,
            event.sales_relative,
            event.guide_delta,
            event.guide_consensus,
        )
        if None in (event.late_sales, event.late_margin, event.assumed_shares):
            status = "LATENT_SIGNAL_UNAVAILABLE"
        else:
            generator = policy.stream(world, "latent-eps", event.issuer, event.target)
            latent = (
                event.late_sales
                * (event.late_margin + float(generator.normal(0, 0.03)))
                / event.assumed_shares
            )
            private_z = score(
                event.eps_actual - latent,
                latent,
                event.sales_relative,
                event.guide_delta,
                event.guide_consensus,
            )
    mode = policy.mechanism
    half_life = 15 if mode == Mechanism.ATTENTION else 10
    fraction = {
        Mechanism.PEAD: 0.45,
        Mechanism.REVERSAL: 1.5,
        Mechanism.ATTENTION: min(0.85, max(0.2, 0.85 - 0.012 * (load or 0))),
    }.get(mode, 1.0)
    noise = ()
    if mode == Mechanism.VOL_VOLUME and private_z is not None:
        generator = policy.stream(world, "event-noise", event.issuer, event.target)
        noise = tuple(float(x) for x in generator.standard_normal(6))
    if mode == Mechanism.DISABLED:
        status = "DISABLED"
    mass = 0.08 * private_z if status == "QUALIFIED" else 0.0
    return Planned(
        event,
        listing,
        sector,
        start,
        obs,
        latent,
        private_z,
        mass,
        fraction,
        half_life,
        load,
        status,
        noise,
    )


@dataclass(frozen=True, slots=True, init=False)
class ResponsePlan:
    history: AdmittedHistory
    policy: ResponsePolicy
    identity: str
    events: tuple
    _starts: tuple
    _binding: tuple
    _calendar: SessionCalendar
    _positions: MappingProxyType
    _sectors: MappingProxyType
    _revisions: MappingProxyType

    def __init__(self, config, history, policy):
        if type(history) is not AdmittedHistory or type(policy) is not ResponsePolicy:
            raise ResponseError("Expected admitted history and a versioned treatment")
        binding = _binding(config)
        world, mic, origin, version, listings = binding
        by_issuer = {issuer: (listing, sector) for issuer, listing, sector in listings}
        if world != history.world or not set(history.issuers) <= by_issuer.keys():
            raise ResponseError("Unmatched information and market world/listing identities")
        cal = _calendar(mic, origin, version)
        timed = []
        for event in history.packets:
            session = release_sessions(cal, event.actual_at)[1]
            if (
                session.date.isoformat() != event.first_session
                or session.open_utc != event.executable_at
            ):
                raise ResponseError("Unqualified release for the configured market calendar")
            timed.append((event, session.index))
        timed.sort(key=lambda pair: (pair[1], pair[0].event_id))
        starts = tuple(start for _, start in timed)
        loads = (
            _attention_load(cal, history, starts) if policy.mechanism == Mechanism.ATTENTION else {}
        )
        events = tuple(
            _event(event, *by_issuer[event.issuer], start, world, policy, loads.get(start))
            for event, start in timed
        )
        positions, sectors, revisions = {}, defaultdict(list), defaultdict(list)
        for i, (issuer, listing, sector) in enumerate(listings):
            positions[listing] = i
            sectors[sector].append((issuer, listing))
        if policy.mechanism == Mechanism.REVISION:
            for event in events:
                revision = event.packet.revision
                if event.status == "QUALIFIED" and revision:
                    ref, public_at, difference, expected = revision
                    index = release_sessions(cal, public_at)[1].index
                    shock = 0.025 * math.tanh(difference / max(0.25, abs(expected)))
                    revisions[index].append(
                        Contribution(
                            event.packet.event_id,
                            ref,
                            event.packet.issuer,
                            event.listing,
                            index,
                            index - event.start,
                            overnight=shock,
                            revision=shock,
                        )
                    )
        for key, value in (
            ("history", history),
            ("policy", policy),
            ("events", events),
            ("_starts", starts),
            ("_binding", binding),
            ("_calendar", cal),
            ("_positions", MappingProxyType(positions)),
            ("_sectors", MappingProxyType({key: tuple(value) for key, value in sectors.items()})),
            (
                "_revisions",
                MappingProxyType({key: tuple(value) for key, value in revisions.items()}),
            ),
        ):
            object.__setattr__(self, key, value)
        object.__setattr__(self, "identity", digest(canonical_json(self.provenance())))

    @property
    def enabled(self):
        return self.policy.mechanism != Mechanism.DISABLED

    def validate_for(self, config):
        if self._binding != _binding(config):
            raise ResponseError("Response plan binds a different world, calendar or listing scope")

    def provenance(self):
        world, mic, origin, version, listings = self._binding
        source = self.history.identity
        return {
            "method": METHOD,
            "world": world,
            "mic": mic,
            "origin": origin.isoformat(),
            "calendar_version": version,
            "listings": listings,
            "mechanism": self.policy.mechanism.value,
            "response_seed": self.policy.seed,
            "information_run_id": source.run_id,
            "information_revision": source.generator_revision,
            "information_lock": source.dependency_lock_sha256,
            "information_cutoff": stamp(self.history.cutoff),
            "public_payloads": self.history.public_payloads,
        }

    def _peers(self, index, day_zero):
        groups = defaultdict(list)
        for event in day_zero:
            groups[event.sector].append(event)
        for sector, events in sorted(groups.items()):
            for issuer, listing in self._sectors[sector]:
                other = [event for event in events if event.packet.issuer != issuer]
                for event in other:
                    packet = event.packet
                    delta = 0.02 * event.latent_z / len(other)
                    yield Contribution(
                        packet.event_id,
                        packet.event_id,
                        packet.issuer,
                        listing,
                        index,
                        0,
                        overnight=delta,
                        peer=delta,
                    )

    def at(self, index):
        """Derive one session's contributions from immutable absolute anchors."""
        if not self.enabled:
            return
        mode = self.policy.mechanism
        support = (
            SUPPORT
            if mode in {Mechanism.PEAD, Mechanism.REVERSAL, Mechanism.ATTENTION, Mechanism.RISK}
            else 5
            if mode == Mechanism.VOL_VOLUME
            else 0
        )
        left = bisect_left(self._starts, index - support)
        right = bisect_right(self._starts, index)
        day_zero = []
        risk_factor = None
        for event in self.events[left:right]:
            if event.status != "QUALIFIED":
                continue
            packet = event.packet
            lag = index - event.start
            own = event.own(lag)
            risk, noise, volume = 0.0, 0.0, 1.0
            if mode == Mechanism.RISK and lag:
                if risk_factor is None:
                    day = self._calendar.at(index).date.isoformat()
                    generator = self.policy.stream(self.history.world, "risk", "market", day)
                    risk_factor = float(generator.normal(0.0008, 0.008))
                risk = 2 * event.latent_z * 2.0 ** (-lag / 15) * risk_factor
            if mode == Mechanism.VOL_VOLUME:
                decay = 2.0 ** (-lag / 2)
                noise = event.noise[lag] * (0.02 if lag == 0 else 0.01 * decay)
                volume = 1 + 2 * abs(event.latent_z) * decay
            if lag == 0:
                day_zero.append(event)
            yield Contribution(
                packet.event_id,
                packet.event_id,
                packet.issuer,
                event.listing,
                index,
                lag,
                own=own,
                overnight=own if lag == 0 else 0.0,
                risk=risk,
                noise=noise,
                volume=volume,
            )
        yield from self._revisions.get(index, ())
        if mode == Mechanism.PEER:
            yield from self._peers(index, day_zero)

    def block(self, indices):
        shape = len(self._positions), len(indices)
        change, opening, volume = np.zeros(shape), np.zeros(shape), np.ones(shape)
        attribution = []
        for offset, index in enumerate(indices):
            day = tuple(self.at(index))
            attribution.append(day)
            by_listing = defaultdict(list)
            for row in day:
                by_listing[row.listing].append(row)
            for listing, parts in by_listing.items():
                i = self._positions[listing]
                change[i, offset] = math.fsum(r.total for r in parts)
                opening[i, offset] = math.fsum(r.overnight for r in parts)
                volume[i, offset] = math.prod(r.volume for r in parts)
        return change, opening, volume, tuple(attribution)

    def receipts(self, first, stop):
        for row in self.events:
            if row.start < first - SUPPORT and not row.packet.revision:
                continue
            first_lag = min(SUPPORT + 1, max(0, first - row.start))
            stop_lag = min(SUPPORT + 1, max(0, stop - row.start))
            yield {
                "method": METHOD,
                "mechanism": self.policy.mechanism.value,
                "event_id": row.packet.event_id,
                "issuer": row.packet.issuer,
                "listing": row.listing,
                "report_ref": row.packet.report_ref,
                "release_public_at": stamp(row.packet.actual_at),
                "first_session": row.packet.first_session,
                "index": row.start,
                "executable_at": stamp(row.packet.executable_at),
                "status": row.status,
                "observable_z": row.observable_z,
                "latent_eps": row.latent_eps,
                "latent_z": row.latent_z,
                "original_information": row.mass,
                "fraction": row.fraction,
                "half_life": row.half_life,
                "known_session_load": row.known_load,
                "applied_lag_start": first_lag,
                "applied_lag_stop": stop_lag,
                "applied_own": math.fsum(row.own(k) for k in range(first_lag, stop_lag)),
                "pending_own": math.fsum(row.own(k) for k in range(stop_lag, SUPPORT + 1)),
                "pre_initial_own": math.fsum(row.own(k) for k in range(first_lag)),
                "right_censored": stop_lag < SUPPORT + 1,
            }
