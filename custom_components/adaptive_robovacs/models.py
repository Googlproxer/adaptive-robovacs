"""Pure scheduler models and decisions.

This module deliberately has no Home Assistant imports so the safety-critical
occupancy and due-date behaviour can be tested without a running instance.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from itertools import pairwise
from typing import Literal, NewType, Protocol

AreaId = NewType("AreaId", str)
FloorId = NewType("FloorId", str)
RobotEntityId = NewType("RobotEntityId", str)
RobotRegistryId = NewType("RobotRegistryId", str)


class CleaningOperation(StrEnum):
    """Physical operation performed by a vacuum."""

    VACUUM = "vacuum"
    MOP = "mop"


class AdjacencyMode(StrEnum):
    """When neighbouring occupancy protects a room from scheduled starts."""

    OFF = "off"
    NIGHT_ONLY = "night_only"
    ALWAYS = "always"


@dataclass(frozen=True, slots=True)
class AdjacencyBlocker:
    """Resolved occupancy evidence for one direct neighbour."""

    area_id: str
    occupancy: Literal["occupied", "unresolved", "unoccupied"]
    vacancy: Forecast | None = None


@dataclass(frozen=True, slots=True)
class AdjacencyDecision:
    """A transient restriction, independent of the target room's occupancy."""

    active: bool
    neighbor_area_ids: tuple[str, ...]
    blockers: tuple[AdjacencyBlocker, ...]

    @property
    def blocked(self) -> bool:
        return bool(self.blockers)


def resolve_adjacency(
    area_id: str,
    mode: AdjacencyMode,
    now: datetime,
    night_start: str,
    night_end: str,
    edges: Iterable[tuple[str, str]],
    room_floor_by_id: Mapping[str, str],
    occupancy_by_id: Mapping[str, str],
    vacancy_by_id: Mapping[str, Forecast] | None = None,
) -> AdjacencyDecision:
    """Protect direct live same-floor neighbours and their vacancy evidence."""

    floor_id = room_floor_by_id.get(area_id)
    neighbors = tuple(
        sorted(
            {
                right if left == area_id else left
                for left, right in edges
                if area_id in (left, right)
                and left != right
                and floor_id is not None
                and room_floor_by_id.get(left) == floor_id
                and room_floor_by_id.get(right) == floor_id
            }
        )
    )
    active = mode == AdjacencyMode.ALWAYS or (
        mode == AdjacencyMode.NIGHT_ONLY
        and in_daytime_window(now, night_start, night_end)
    )
    forecasts = vacancy_by_id or {}
    blockers = []
    if active:
        for neighbor in neighbors:
            occupancy = occupancy_by_id.get(neighbor)
            if occupancy != "unoccupied":
                blockers.append(
                    AdjacencyBlocker(
                        neighbor,
                        "occupied" if occupancy == "occupied" else "unresolved",
                    )
                )
                continue
            forecast = forecasts.get(neighbor)
            if forecast is not None and not forecast.allowed:
                blockers.append(AdjacencyBlocker(neighbor, "unoccupied", forecast))
    return AdjacencyDecision(active, neighbors, tuple(blockers))


class CleaningProgram(StrEnum):
    """Ordered room-cleaning program."""

    VACUUM_ONLY = "vacuum_only"
    MOP_ONLY = "mop_only"
    VACUUM_THEN_MOP = "vacuum_then_mop"
    MOP_THEN_VACUUM = "mop_then_vacuum"


class JobPhase(StrEnum):
    """Durable physical lifecycle phase for a tracked job."""

    RECHARGING = "recharging"

    MANUAL_REQUESTED = "manual_requested"
    DISPATCHING = "dispatching"
    ACCEPTED = "accepted"
    MOP_WASHING = "mop_washing"
    CLEANING = "cleaning"
    RETURNING = "returning"
    DOCK_COMPLETION_PENDING = "dock_completion_pending"
    RECOVERY_WAITING = "recovery_waiting"
    PAUSED = "paused"
    ERROR_WAITING = "error_waiting"
    COMPLETION_HELD = "completion_held"
    COMPLETION_PENDING = "completion_pending"
    CANCELLING = "cancelling"
    START_OUTCOME_UNCERTAIN = "start_outcome_uncertain"


class JobSource(StrEnum):
    """Origin of an integration-tracked clean."""

    SCHEDULER = "scheduler"
    MANUAL_DASHBOARD = "manual_dashboard"
    MANUAL_HOME_ASSISTANT = "manual_home_assistant"


class OccurrenceSource(StrEnum):
    """Origin of a multi-stage room occurrence."""

    SCHEDULER = "scheduler"
    MANUAL_DASHBOARD = "manual_dashboard"


class StageStatus(StrEnum):
    """Durable outcome of one physical occurrence stage."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    SKIPPED_NO_WATER = "skipped_no_water"
    SKIPPED_UNCONFIRMED_WATER = "skipped_unconfirmed_water"
    SKIPPED_NO_MOP = "skipped_no_mop"


def stage_status_allows_dispatch(status: StageStatus | str | None) -> bool:
    """Return whether an occurrence stage may receive one start command."""

    return status == StageStatus.PENDING


class DispatchOutcome(StrEnum):
    """Normalized adapter transaction outcome."""

    READY = "ready"
    ACCEPTED = "accepted"
    BLOCKED = "blocked"
    UNSUPPORTED = "unsupported"
    MAPPING_ERROR = "mapping_error"
    FAILED = "failed"


class FaultCode(StrEnum):
    """Stable scheduler fault identifiers safe to expose to users."""

    AREA_MAPPING_MISSING = "area_mapping_missing"
    AREA_MAPPING_STALE = "area_mapping_stale"
    AREA_MAPPING_AMBIGUOUS = "area_mapping_ambiguous"
    AREA_MAPPING_RECHECK_REQUIRED = "area_mapping_recheck_required"
    TWO_PASS_NO_LONGER_SUPPORTED = "two_pass_no_longer_supported"
    ADAPTER_REQUEST_UNSUPPORTED = "adapter_request_unsupported"
    ADAPTER_PREFLIGHT_FAILED = "adapter_preflight_failed"
    PROFILE_APPLY_FAILED = "profile_apply_failed"
    PROFILE_VALIDATION_FAILED = "profile_validation_failed"
    PROFILE_OPTION_UNSUPPORTED = "profile_option_unsupported"
    PROFILE_CONTROL_UNAVAILABLE = "profile_control_unavailable"
    GENERIC_DISPATCH_FAILED = "generic_dispatch_failed"
    NATIVE_DISPATCH_FAILED = "native_dispatch_failed"
    START_CONFIRMATION_FAILED = "start_confirmation_failed"
    START_OUTCOME_UNCERTAIN = "start_outcome_uncertain"
    NATIVE_CLEANING_ZERO_DURATION = "native_cleaning_zero_duration"
    Q10_MAX_PLUS_PROFILE_WRITE_FAILED = "q10_max_plus_profile_write_failed"
    Q10_MAX_PLUS_START_FAILED = "q10_max_plus_start_failed"
    COORDINATOR_SHUTTING_DOWN = "coordinator_shutting_down"
    MOP_ONLY_MODE_UNCONFIRMED = "mop_only_mode_unconfirmed"
    NATIVE_MOP_PROFILE_INVALID = "native_mop_profile_invalid"
    NATIVE_MOP_PROFILE_CONTROL_UNAVAILABLE = "native_mop_profile_control_unavailable"
    NATIVE_MOP_PROFILE_UNCONFIRMED = "native_mop_profile_unconfirmed"
    NATIVE_MOP_PROFILE_APPLY_FAILED = "native_mop_profile_apply_failed"
    DIRECT_CUSTOM_MOP_PROFILE_INVALID = "direct_custom_mop_profile_invalid"
    DIRECT_CUSTOM_MOP_CONTROL_UNAVAILABLE = "direct_custom_mop_control_unavailable"
    DIRECT_CUSTOM_MOP_UNCONFIRMED = "direct_custom_mop_unconfirmed"
    WATER_CONFIRMATION_REQUIRED = "water_confirmation_required"
    UNRECOGNIZED_ADAPTER_FAILURE = "unrecognized_adapter_failure"


RETRYABLE_SCHEDULER_FAULTS = frozenset(
    {
        FaultCode.ADAPTER_PREFLIGHT_FAILED,
        FaultCode.PROFILE_VALIDATION_FAILED,
        FaultCode.PROFILE_APPLY_FAILED,
        FaultCode.Q10_MAX_PLUS_PROFILE_WRITE_FAILED,
        FaultCode.START_CONFIRMATION_FAILED,
    }
)


def fault_retry_delay(attempt: int) -> timedelta:
    """Bound repeated pre-start retries without sending commands from a timer."""

    minutes = (2, 5, 15, 30)
    return timedelta(minutes=minutes[min(max(attempt, 1), len(minutes)) - 1])


def fault_can_retry(
    code: FaultCode, *, native_command_may_have_started: bool, outcome_uncertain: bool
) -> bool:
    """Allow only pre-start failures or a confirmed no-start retry."""

    return (
        code in RETRYABLE_SCHEDULER_FAULTS
        and not native_command_may_have_started
        and not outcome_uncertain
    )


class EvaluationMode(StrEnum):
    """Whether an evaluation may dispatch physical work."""

    PREVIEW = "preview"
    DISPATCH = "dispatch"


class EvaluationCause(StrEnum):
    """Stable categories for scheduler evaluation triggers."""

    STARTUP = "startup"
    STARTUP_SETTLED = "startup-state-settled"
    HOME_ASSISTANT_STARTED = "ha_started"
    INTERVAL = "interval"
    STATE_CHANGE = "state_change"
    SETTINGS_CHANGE = "settings_change"
    SERVICE = "service"
    MANUAL_REQUEST = "manual_request"
    START_CONFIRMATION = "start_confirmation"
    READY_CONFIRMATION = "ready_confirmation"
    RECOVERY = "recovery"
    WATER_CONFIRMATION = "water_confirmation"
    CAPABILITY_REFRESH = "capability_refresh"
    REPAIR = "repair"
    USER_PREVIEW = "dashboard_preview"
    STAGE_TRANSITION = "stage_transition"
    ADJACENCY_BOUNDARY = "adjacency_boundary"
    OPPORTUNITY_BOUNDARY = "opportunity_boundary"


VALID_OCCUPANCY_STATES = {"on", "off"}
DAILY_TIME_PATTERN = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")
NATIVE_MOP_PROFILE_ROUTES = frozenset({"standard", "deep", "deep_plus", "fast"})
NATIVE_MOP_PROFILE_INTENSITIES = frozenset({"low", "medium", "high"})
ROBOROCK_DISPATCHABLE_STATES = frozenset(
    {"idle", "docked", "charging", "charging_complete"}
)
FLOOR_PLAN_MAX_GRID_COORDINATE = 1000
FLOOR_PLAN_MIN_ROOM_SPAN = 2


def normalize_floor_plan_edge(left: object, right: object) -> tuple[str, str]:
    """Return one canonical undirected area pair for the floor-plan graph."""

    if not isinstance(left, str) or not left:
        raise ValueError("floor-plan edge source must be a non-empty area ID")
    if not isinstance(right, str) or not right:
        raise ValueError("floor-plan edge target must be a non-empty area ID")
    if left == right:
        raise ValueError("floor-plan edges cannot link a room to itself")
    return (left, right) if left < right else (right, left)


def floor_plan_integer(value: object, name: str, minimum: int, maximum: int) -> int:
    """Validate one finite integer used by a durable floor-plan document."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


@dataclass(frozen=True, slots=True)
class OccupancyResolution:
    """The resolved occupancy for one Home Assistant area."""

    state: str
    source: str
    unavailable_radars: int = 0


@dataclass(frozen=True, slots=True)
class Forecast:
    """Safety result for a potential cleaning start."""

    allowed: bool
    confidence: float
    reason: str
    required_minutes: int = 0
    clear_minutes: float | None = None
    comparable_samples: int = 0
    successful_samples: int = 0
    surviving_samples: int = 0
    confidence_available: bool = False
    decision_source: str = "policy"
    fallback_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class DurationEstimate:
    """A room-duration estimate for display and safe vacancy planning."""

    typical_minutes: float
    safe_minutes: float
    sample_count: int
    learned: bool


@dataclass(frozen=True, slots=True)
class Candidate:
    """A ready room-cleaning candidate."""

    room_id: str
    robot_entity_id: str
    operation: CleaningOperation
    due_at: datetime
    confidence: float
    reason: str


@dataclass(frozen=True, slots=True)
class RoomObservation:
    """Home Assistant observations needed for a room scheduling decision."""

    occupancy: str
    source: str
    unavailable_radars: int = 0


ROBOT_OCCUPANCY_MATCH = timedelta(seconds=120)
ROBOT_OCCUPANCY_TAIL = timedelta(seconds=180)
ROBOT_LOCATION_MAX_AGE = timedelta(seconds=180)
ROBOT_DOCK_OCCUPANCY_COOLDOWN = timedelta(seconds=180)


@dataclass(frozen=True, slots=True)
class CleaningOccupancySession:
    """Observed physical work, independent of job completion and reservations."""

    started_at: datetime
    areas: tuple[str, ...] = ()
    dock_area_id: str | None = None
    docked_at: datetime | None = None
    source: str = "unknown"
    location_expires_at: datetime | None = None
    cooldown_until: datetime | None = None

    @property
    def deadline(self) -> datetime | None:
        return min(
            (
                value
                for value in (self.cooldown_until, self.location_expires_at)
                if value is not None
            ),
            default=None,
        )

    def covers(self, area_id: str, now: datetime) -> bool:
        return bool(
            (
                area_id == self.dock_area_id
                and self.cooldown_until
                and now < self.cooldown_until
            )
            or (
                self.docked_at is None
                and area_id in self.areas
                and (self.location_expires_at is None or now < self.location_expires_at)
            )
        )


def advance_cleaning_occupancy(
    previous: CleaningOccupancySession | None,
    state: str | None,
    now: datetime,
    *,
    areas: tuple[str, ...] = (),
    dock_area_id: str | None = None,
    location_area: str | None = None,
    location_expires_at: datetime | None = None,
) -> CleaningOccupancySession | None:
    """Only observed cleaning starts a session; only observed docking cools it."""

    if state == "docked":
        if previous is None or previous.docked_at is not None:
            return (
                previous
                if previous and previous.covers(dock_area_id or "", now)
                else None
            )
        return (
            replace(
                previous,
                docked_at=now,
                location_expires_at=None,
                cooldown_until=now + ROBOT_DOCK_OCCUPANCY_COOLDOWN,
            )
            if dock_area_id is not None
            else None
        )
    if state == "returning":
        if (
            previous
            and previous.docked_at is None
            and previous.source == "location"
            and location_expires_at
        ):
            return replace(previous, location_expires_at=location_expires_at)
        return previous if previous and previous.docked_at is None else None
    if state != "cleaning":
        if previous is None or previous.docked_at is not None:
            return previous
        # Remember that a physical clean occurred so a later real dock can
        # cool its home room. Interruptions provide no ongoing room exemption.
        if not previous.areas and previous.source == "unknown":
            return previous
        return replace(previous, areas=(), source="unknown", location_expires_at=None)
    session = (
        previous
        if previous and previous.docked_at is None
        else CleaningOccupancySession(
            now,
            dock_area_id=dock_area_id,
            cooldown_until=previous.cooldown_until if previous else None,
        )
    )
    if areas:
        if session.source == "job" and all(area in session.areas for area in areas):
            return session
        return replace(
            session,
            areas=tuple(sorted(set((*session.areas, *areas)))),
            source="job",
            location_expires_at=None,
        )
    if session.source != "job" and location_area is not None:
        if (
            location_area in session.areas
            and session.location_expires_at == location_expires_at
        ):
            return session
        return replace(
            session,
            areas=tuple(sorted(set((*session.areas, location_area)))),
            source="location",
            location_expires_at=location_expires_at,
        )
    return session


@dataclass(frozen=True, slots=True)
class RobotLocation:
    """One adapter-resolved location; native map identifiers never escape I/O."""

    robot_id: str
    area_id: str | None
    observed_at: datetime
    moving: bool
    valid: bool = True


@dataclass(frozen=True, slots=True)
class RobotVisit:
    """A bounded observed or unavoidable transit through a registered area."""

    robot_id: str
    area_id: str
    entered_at: datetime
    observed_at: datetime
    left_at: datetime | None = None
    inferred: bool = False

    @property
    def expires_at(self) -> datetime:
        expires = self.observed_at + ROBOT_LOCATION_MAX_AGE
        return (
            min(expires, self.left_at + ROBOT_OCCUPANCY_TAIL)
            if self.left_at
            else expires
        )


@dataclass(frozen=True, slots=True)
class OccupancyAttribution:
    """Small durable checkpoint for an occupancy episode awaiting attribution."""

    raw: str = "unresolved"
    classification: str = "clear"
    started_at: datetime | None = None
    cleared_at: datetime | None = None
    vacancy_since: datetime | None = None
    robot_ids: tuple[str, ...] = ()
    evidence: str = "none"


@dataclass(frozen=True, slots=True)
class AttributedOccupancy:
    """Pure occupancy result, including at most one completed training spell."""

    checkpoint: OccupancyAttribution
    occupancy: str
    clear_since: datetime | None
    sample: tuple[datetime, datetime] | None = None
    deadline: datetime | None = None


def attribute_cleaning_occupancy(
    previous: OccupancyAttribution,
    raw: str,
    now: datetime,
    visits: tuple[RobotVisit, ...] = (),
    *,
    robots: tuple[str, ...] = (),
    cooldown_until: datetime | None = None,
    boundary: datetime | None = None,
    continuous: bool = True,
) -> AttributedOccupancy:
    """Exclude a clean's detections and split unchanged signals at its boundary."""

    masked = previous.classification in {"cleaning", "dock_cooldown"}
    if robots:
        # Earlier established occupancy is never explained away by a new clean.
        if (
            previous.classification in {"human", "uncertain"}
            and previous.raw == "occupied"
        ):
            return attribute_occupancy(previous, raw, now, ())
        vacancy = previous.vacancy_since if continuous else None
        if raw == "unoccupied" and vacancy is None:
            vacancy = now
        if raw not in {"occupied", "unoccupied"}:
            raw, vacancy = "unresolved", None
        checkpoint = OccupancyAttribution(
            raw=raw,
            classification="dock_cooldown" if cooldown_until else "cleaning",
            started_at=previous.started_at
            if masked and previous.vacancy_since is not None
            else now,
            vacancy_since=vacancy,
            robot_ids=robots,
            evidence="dock_return" if cooldown_until else "physical_clean",
        )
        return AttributedOccupancy(
            checkpoint,
            "unoccupied" if vacancy is not None else "unresolved",
            vacancy,
            deadline=cooldown_until,
        )
    if masked:
        ended = boundary or now
        vacancy = previous.vacancy_since if continuous else None
        if raw == "unoccupied":
            checkpoint = OccupancyAttribution(raw=raw, vacancy_since=vacancy or ended)
            return AttributedOccupancy(checkpoint, raw, checkpoint.vacancy_since)
        if raw == "occupied":
            checkpoint = OccupancyAttribution(
                raw=raw,
                classification="human" if continuous else "uncertain",
                started_at=ended,
            )
            sample = (
                (vacancy, ended) if vacancy is not None and ended > vacancy else None
            )
            return AttributedOccupancy(checkpoint, "occupied", None, sample)
        return AttributedOccupancy(
            OccupancyAttribution(raw="unresolved", classification="uncertain"),
            "unresolved",
            None,
        )
    return attribute_occupancy(previous, raw, now, visits)


def attribute_occupancy(
    previous: OccupancyAttribution,
    raw: str,
    now: datetime,
    visits: tuple[RobotVisit, ...],
) -> AttributedOccupancy:
    """Delay learning until a pulse is human, robot-only, or censored.

    Human presence latches until clear. A robot may explain a new episode, never
    erase an established human one. Mixed/stale episodes are not training data.
    """

    if raw not in {"occupied", "unoccupied"}:
        checkpoint = OccupancyAttribution(raw="unresolved", classification="uncertain")
        return AttributedOccupancy(checkpoint, "unresolved", None)
    episode = previous
    if episode.started_at is None:
        if raw == "unoccupied":
            checkpoint = OccupancyAttribution(
                raw=raw, vacancy_since=episode.vacancy_since or now
            )
            return AttributedOccupancy(checkpoint, raw, checkpoint.vacancy_since)
        episode = OccupancyAttribution(
            raw=raw,
            classification="pending" if episode.vacancy_since is not None else "human",
            started_at=now,
            vacancy_since=episode.vacancy_since,
        )
    elif raw != episode.raw:
        episode = replace(
            episode, raw=raw, cleared_at=now if raw == "unoccupied" else None
        )
    assert episode.started_at is not None
    if episode.classification in {"human", "uncertain"}:
        if raw == "occupied":
            return AttributedOccupancy(episode, "occupied", None)
        checkpoint = OccupancyAttribution(
            raw=raw, vacancy_since=episode.cleared_at or now
        )
        return AttributedOccupancy(checkpoint, raw, checkpoint.vacancy_since)
    evidence_at = episode.cleared_at or now
    matches = tuple(
        visit
        for visit in visits
        if visit.entered_at - ROBOT_OCCUPANCY_MATCH <= episode.started_at
        and (
            visit.left_at is None
            or episode.started_at <= visit.left_at + ROBOT_OCCUPANCY_TAIL
        )
        and visit.entered_at <= evidence_at + ROBOT_OCCUPANCY_MATCH
        and evidence_at < visit.expires_at
    )
    if matches:
        robots = tuple(sorted({visit.robot_id for visit in matches}))
        if raw == "unoccupied":
            checkpoint = OccupancyAttribution(
                raw=raw, vacancy_since=episode.vacancy_since or episode.cleared_at
            )
            return AttributedOccupancy(checkpoint, raw, checkpoint.vacancy_since)
        checkpoint = replace(
            episode,
            classification="robot",
            robot_ids=robots,
            evidence="inferred_transit"
            if all(visit.inferred for visit in matches)
            else "observed_location",
        )
        return AttributedOccupancy(
            checkpoint,
            "unoccupied",
            episode.vacancy_since,
            deadline=max(visit.expires_at for visit in matches),
        )
    if (
        episode.classification == "pending"
        and now < episode.started_at + ROBOT_OCCUPANCY_MATCH
    ):
        return AttributedOccupancy(
            episode,
            "occupied",
            episode.vacancy_since,
            deadline=episode.started_at + ROBOT_OCCUPANCY_MATCH,
        )
    # A stale location or an occupancy that outlasts a robot is mixed evidence.
    # Censor it; do not retroactively call the robot's arrival a human arrival.
    sample = (
        (episode.vacancy_since, episode.started_at)
        if episode.classification == "pending" and episode.vacancy_since is not None
        else None
    )
    if raw == "unoccupied":
        checkpoint = OccupancyAttribution(raw=raw, vacancy_since=episode.cleared_at)
        return AttributedOccupancy(checkpoint, raw, checkpoint.vacancy_since, sample)
    checkpoint = replace(
        episode,
        classification="human" if episode.classification == "pending" else "uncertain",
        vacancy_since=None,
    )
    return AttributedOccupancy(checkpoint, "occupied", None, sample)


def mandatory_transit_areas(
    start: str, end: str, edges: tuple[tuple[str, str], ...]
) -> tuple[str, ...]:
    """Find unavoidable intermediate areas without choosing a guessed route."""

    graph: dict[str, set[str]] = {}
    for first, second in edges:
        graph.setdefault(first, set()).add(second)
        graph.setdefault(second, set()).add(first)

    def reachable(excluded: str | None) -> bool:
        pending = [start]
        seen = {start, excluded}
        while pending:
            current = pending.pop()
            if current == end:
                return True
            for neighbor in graph.get(current, ()):
                if neighbor not in seen:
                    seen.add(neighbor)
                    pending.append(neighbor)
        return False

    if start == end or not reachable(None):
        return ()
    return tuple(
        sorted(area for area in graph.keys() - {start, end} if not reachable(area))
    )


@dataclass(frozen=True, slots=True)
class RobotObservation:
    """Home Assistant observations needed to decide whether a robot is ready."""

    state: str | None
    battery: float | None
    cleaning_timer_minutes: float | None = None
    error: RobotErrorObservation = field(
        default_factory=lambda: RobotErrorObservation()
    )


@dataclass(frozen=True, slots=True)
class RobotErrorObservation:
    """Normalized diagnostic evidence; raw vendor text never leaves the adapter."""

    status: Literal["unsupported", "clear", "error", "unknown"] = "unsupported"
    category: str = "robot_error"


ROBOT_ERROR_CATEGORIES = frozenset(
    {"robot_error", "robot_trapped", "brush_jammed", "wheels_jammed", "sensor_error"}
)


def normalize_robot_error(value: str | None) -> RobotErrorObservation:
    """Normalize a registry-identified robot error sensor conservatively."""

    if value in {None, "unknown", "unavailable"}:
        return RobotErrorObservation("unknown")
    if value in {"none", "ok", "no_error"}:
        return RobotErrorObservation("clear")
    categories = {
        "robot_trapped": "robot_trapped",
        "main_brush_jammed": "brush_jammed",
        "side_brush_jammed": "brush_jammed",
        "wheels_jammed": "wheels_jammed",
        "cliff_sensor_error": "sensor_error",
        "lidar_blocked": "sensor_error",
    }
    return RobotErrorObservation("error", categories.get(value, "robot_error"))


def room_recovery_dock_is_safe(
    robot_state: str | None,
    error: RobotErrorObservation,
    *,
    terminal_ready: bool,
    startup_settling: bool,
) -> bool:
    """Docking permits abandoning an interrupted attempt, never crediting it."""

    return (
        robot_state == "docked"
        and terminal_ready
        and error.status in {"unsupported", "clear"}
        and not startup_settling
    )


@dataclass(frozen=True, slots=True)
class RobotReadiness:
    """A displayable readiness decision for a discovered robot."""

    ready: bool
    reason: str


type SchedulerHaltRecheckReason = Literal[
    "all_holds_cleared",
    "cleared_docked",
    "cleared_cleaning",
    "holds_remaining",
    "no_scheduler_halt",
    "recovery_target_unavailable",
    "robot_error_present",
    "robot_error_unavailable",
    "robot_state_unavailable",
    "robot_state_not_stable",
    "robot_servicing",
    "startup_settling",
    "robot_not_docked_or_cleaning",
]


@dataclass(frozen=True, slots=True)
class SchedulerHaltRecheckResult:
    """The safe outcome of acknowledging a scheduler halt."""

    cleared: bool
    reason: SchedulerHaltRecheckReason
    robot_state: str | None = None
    attempted: int = 0
    cleared_count: int = 0
    remaining: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RoomCandidate:
    """A pure room candidate before it is assigned to a robot."""

    room_id: str
    operation: CleaningOperation
    due_at: datetime
    confidence: float
    reason: str
    duration_minutes: float
    duration_sample_count: int
    passes: int


@dataclass(frozen=True, slots=True)
class Assignment:
    """A pure robot-to-room assignment produced by a scheduling pass."""

    robot_id: str
    candidate: RoomCandidate


@dataclass(frozen=True, slots=True)
class SchedulePlan:
    """The safe, side-effect-free result of evaluating the house."""

    candidates: tuple[RoomCandidate, ...]
    assignments: tuple[Assignment, ...]
    blocks: Mapping[str, str]
    readiness: Mapping[str, RobotReadiness]


@dataclass(frozen=True, slots=True)
class DockWaterEntities:
    """Registry-discovered sources sampled on deadlines, never subscribed to."""

    clean: str | None = None
    dirty: str | None = None
    error: str | None = None
    washing: str | None = None
    onboard: str | None = None
    ambiguous: bool = False

    @property
    def supported(self) -> bool:
        return bool(self.clean or self.dirty or self.ambiguous)


@dataclass(frozen=True, slots=True)
class DockWaterStatus:
    """Last reported conditions, without claiming a physical level check."""

    clean: str | None = None
    dirty: str | None = None
    error: str | None = None
    onboard: str | None = None

    @property
    def faults(self) -> tuple[str, ...]:
        return tuple(
            key
            for key, problem in (
                ("clean", self.clean == "on" or self.error == "water_empty"),
                (
                    "dirty",
                    self.dirty == "on"
                    or self.error in {"waste_water_tank_full", "dirty_tank_latch_open"},
                ),
                ("onboard", self.onboard == "on"),
            )
            if problem
        )

    @property
    def dock_ready(self) -> bool:
        return all(
            value in {None, "off"} for value in (self.clean, self.dirty)
        ) and self.error in {None, "ok"}

    @property
    def revalidation_eligible(self) -> bool:
        return (
            bool({"clean", "dirty"}.intersection(self.faults))
            and all(value in {None, "on", "off"} for value in (self.clean, self.dirty))
            and self.error
            in {
                None,
                "ok",
                "water_empty",
                "waste_water_tank_full",
                "dirty_tank_latch_open",
            }
        )


def water_notification_faults(
    observed: DockWaterStatus, previous: tuple[str, ...]
) -> tuple[str, ...]:
    """Preserve individual notification faults while their evidence is unknown."""

    faults = set(observed.faults)
    for key in previous:
        value = getattr(observed, key)
        if value not in {"on", "off"} or (
            key in {"clean", "dirty"} and observed.error == "unknown"
        ):
            faults.add(key)
    return tuple(key for key in ("clean", "dirty", "onboard") if key in faults)


@dataclass(frozen=True, slots=True)
class WaterReadiness:
    """Vendor-neutral decision for starting one mop stage."""

    status: str
    reason: str
    ready: bool = False
    authoritative: bool = False
    revalidation_eligible: bool = False

    @classmethod
    def unsupported(cls) -> WaterReadiness:
        return cls("unsupported", "mopping_unsupported")

    @classmethod
    def confirmation_required(cls) -> WaterReadiness:
        return cls("confirmation_required", "water_confirmation_required")


def scheduled_mop_revalidation_allowed(
    source: str | None, operation: str, water: WaterReadiness
) -> bool:
    """Return whether one scheduler mop may revalidate stale water telemetry."""

    return source == "scheduler" and operation == "mop" and water.revalidation_eligible


@dataclass(frozen=True, slots=True)
class AdapterCapabilities:
    """Vendor-neutral capabilities advertised by one vacuum adapter."""

    adapter_id: str
    schema_version: int
    portable_area_clean: bool
    supported_pass_counts: frozenset[int]
    native_area_pass_counts: frozenset[int] = frozenset()
    supported_operations: frozenset[str] = frozenset({"vacuum"})
    fan_speed_options: tuple[str, ...] = ()
    mode_options: tuple[str, ...] = ()
    mop_mode_options: tuple[str, ...] = ()
    mop_intensity_options: tuple[str, ...] = ()
    cleaning_depth_options: tuple[str, ...] = ()
    water_readiness: WaterReadiness = field(default_factory=WaterReadiness.unsupported)
    dock_water: DockWaterEntities = field(default_factory=DockWaterEntities)
    vacuum_pass_counts: frozenset[int] = frozenset()
    mop_pass_counts: frozenset[int] = frozenset()
    native_vacuum_pass_counts: frozenset[int] = frozenset()
    native_mop_pass_counts: frozenset[int] = frozenset()
    watched_entity_ids: tuple[str, ...] = ()
    native_mop_profile: bool = False
    readiness_entity_id: str | None = None
    readiness_states: frozenset[str] = frozenset()
    mop_start_states: frozenset[str] = frozenset()
    completion_status_entity_id: str | None = None
    terminal_completion_states: frozenset[str] = frozenset()
    error_entity_ids: tuple[str, ...] = ()
    custom_vacuum_mode: str | None = None

    def __post_init__(self) -> None:
        """Normalize schema-one adapter snapshots during a rolling upgrade."""

        if not self.vacuum_pass_counts:
            object.__setattr__(self, "vacuum_pass_counts", self.supported_pass_counts)
        if not self.mop_pass_counts and "mop" in self.supported_operations:
            object.__setattr__(self, "mop_pass_counts", self.supported_pass_counts)
        if not self.native_vacuum_pass_counts and not self.native_mop_pass_counts:
            # Schema-one snapshots exposed one native pass-count set shared by
            # both operations. Preserve that legacy interpretation only when a
            # newer adapter has not supplied either operation-specific set.
            object.__setattr__(
                self, "native_vacuum_pass_counts", self.native_area_pass_counts
            )
            if "mop" in self.supported_operations:
                object.__setattr__(
                    self, "native_mop_pass_counts", self.native_area_pass_counts
                )

    def supports(self, operation: str, passes: int) -> bool:
        """Return whether the normalized request can be attempted."""

        pass_counts = (
            self.mop_pass_counts if operation == "mop" else self.vacuum_pass_counts
        )
        return operation in self.supported_operations and passes in pass_counts

    def native_pass_counts_for(self, operation: str) -> frozenset[int]:
        """Return pass counts handled by a vendor-native command."""

        return (
            self.native_mop_pass_counts
            if operation == "mop"
            else self.native_vacuum_pass_counts
        )


@dataclass(frozen=True, slots=True)
class AdapterCleaningProfile:
    """Exact typed settings and approvals carried to a vacuum adapter."""

    fan_speed: str | None = None
    mode: str | None = None
    mop_mode: str | None = None
    mop_intensity: str | None = None
    cleaning_depth: str | None = None
    water_confirmed: bool = False
    ignore_water_readiness: bool = False

    @classmethod
    def from_resolved(
        cls,
        profile: ResolvedCleaningProfile | None,
        *,
        water_confirmed: bool = False,
        ignore_water_readiness: bool = False,
    ) -> AdapterCleaningProfile:
        """Create an adapter profile from a domain profile without a mapping."""

        return cls(
            fan_speed=profile.fan_speed if profile else None,
            mode=profile.mode if profile else None,
            mop_mode=profile.mop_mode if profile else None,
            mop_intensity=profile.mop_intensity if profile else None,
            cleaning_depth=profile.cleaning_depth if profile else None,
            water_confirmed=water_confirmed,
            ignore_water_readiness=ignore_water_readiness,
        )

    def get(self, key: str, default: object = None) -> object:
        """Support bounded adapter lookups without exposing a raw mapping."""

        if key not in {
            "fan_speed",
            "mode",
            "mop_mode",
            "mop_intensity",
            "cleaning_depth",
            "water_confirmed",
            "ignore_water_readiness",
        }:
            return default
        return getattr(self, key)


@dataclass(frozen=True, slots=True)
class AdapterDispatchRequest:
    """A vendor-neutral room-clean request passed to an adapter."""

    robot_entity_id: str
    area_ids: tuple[str, ...]
    operation: CleaningOperation
    passes: int
    cleaning_profile: AdapterCleaningProfile


@dataclass(frozen=True, slots=True)
class AdapterDispatchResult:
    """Normalized adapter preflight or dispatch result."""

    status: DispatchOutcome
    code: str
    summary: str
    native_attempted: bool = False
    outcome_uncertain: bool = False

    @property
    def accepted(self) -> bool:
        return self.status is DispatchOutcome.ACCEPTED

    @property
    def ready(self) -> bool:
        return self.status in {DispatchOutcome.READY, DispatchOutcome.ACCEPTED}

    @property
    def blocked(self) -> bool:
        return self.status is DispatchOutcome.BLOCKED


PROFILE_SETTING_KEYS = (
    "fan_speed",
    "mode",
    "mop_mode",
    "mop_intensity",
    "cleaning_depth",
)
ROOM_PROFILE_OVERRIDE_KEYS = (
    "cleaning_program",
    "vacuum_pass_count",
    "mop_pass_count",
    *PROFILE_SETTING_KEYS,
)
ROOM_CLEANING_PERIOD_OPTIONS = (
    "Default",
    "Off",
    "Night",
    "Morning",
    "Afternoon",
    "Evening",
    "Custom",
)
ROOM_CLEANING_PERIOD_WINDOWS = {
    "Night": ("00:00", "06:00"),
    "Morning": ("06:00", "12:00"),
    "Afternoon": ("12:00", "18:00"),
    "Evening": ("18:00", "00:00"),
}
CUSTOM_ROOM_CLEANING_WINDOW = ("09:00", "20:00")
ROOM_CLEANING_PROFILE_OPTIONS = ("Robot default", "Custom")


@dataclass(frozen=True, slots=True)
class RequestedCleaningProfile:
    """Robot defaults with optional room-owned replacements."""

    fan_speed: str | None = None
    mode: str | None = None
    mop_mode: str | None = None
    mop_intensity: str | None = None
    cleaning_depth: str | None = None

    def to_mapping(self) -> dict[str, str | None]:
        return {
            "fan_speed": self.fan_speed,
            "mode": self.mode,
            "mop_mode": self.mop_mode,
            "mop_intensity": self.mop_intensity,
            "cleaning_depth": self.cleaning_depth,
        }

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, object] | None,
    ) -> RequestedCleaningProfile:
        """Decode a validated requested-profile snapshot."""

        source = value or {}
        return cls(
            fan_speed=_optional_profile_value(source.get("fan_speed")),
            mode=_optional_profile_value(source.get("mode")),
            mop_mode=_optional_profile_value(source.get("mop_mode")),
            mop_intensity=_optional_profile_value(source.get("mop_intensity")),
            cleaning_depth=_optional_profile_value(source.get("cleaning_depth")),
        )


@dataclass(frozen=True, slots=True)
class ResolvedCleaningProfile:
    """Exact adapter-facing settings resolved for one physical stage."""

    operation: CleaningOperation
    fan_speed: str | None = None
    mode: str | None = None
    mop_mode: str | None = None
    mop_intensity: str | None = None
    cleaning_depth: str | None = None

    def to_mapping(self) -> dict[str, str | None]:
        """Return a Store- and adapter-safe snapshot."""

        return {
            "operation": self.operation,
            "fan_speed": self.fan_speed,
            "mode": self.mode,
            "mop_mode": self.mop_mode,
            "mop_intensity": self.mop_intensity,
            "cleaning_depth": self.cleaning_depth,
        }

    @classmethod
    def from_mapping(
        cls,
        operation: CleaningOperation | str,
        value: Mapping[str, object] | None,
    ) -> ResolvedCleaningProfile:
        """Decode a validated operation-specific profile snapshot."""

        source = value or {}
        return cls(
            operation=CleaningOperation(operation),
            fan_speed=_optional_profile_value(source.get("fan_speed")),
            mode=_optional_profile_value(source.get("mode")),
            mop_mode=_optional_profile_value(source.get("mop_mode")),
            mop_intensity=_optional_profile_value(source.get("mop_intensity")),
            cleaning_depth=_optional_profile_value(source.get("cleaning_depth")),
        )


def _optional_profile_value(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


class ProfilePolicy(Protocol):
    """Typed settings needed to resolve an adapter-facing profile."""

    fan_speed: str | None
    mode: str | None
    mop_mode: str | None
    mop_intensity: str | None
    cleaning_depth: str | None


class RoomProfilePolicy(ProfilePolicy, Protocol):
    """Room profile settings and their explicit-override marker."""

    profile_custom: bool
    enabled: bool
    desired_window_start: str | None
    desired_window_end: str | None


def _profile_value(
    room_settings: RoomProfilePolicy,
    robot_settings: ProfilePolicy,
    key: str,
) -> str | None:
    value = getattr(room_settings, key)
    if value is None:
        value = getattr(robot_settings, key)
    return value if isinstance(value, str) and value else None


def requested_cleaning_profile(
    room_settings: RoomProfilePolicy, robot_settings: ProfilePolicy
) -> RequestedCleaningProfile:
    """Resolve raw requested values without applying operation semantics."""

    return RequestedCleaningProfile(
        **{
            key: _profile_value(room_settings, robot_settings, key)
            for key in PROFILE_SETTING_KEYS
        }
    )


def native_mop_profile_default_migration(
    robot_settings: ProfilePolicy,
) -> dict[str, str | bool] | None:
    """Return the one-time native mop-profile defaults for one robot's settings.

    This deliberately accepts no room data: those overrides can belong to
    another vacuum and must remain untouched.  A caller keys the marker by the
    robot's stable registry identity, so a user's later concrete choices are
    never rewritten.
    """

    if bool(getattr(robot_settings, "direct_custom_mop_migrated", False)):
        return None
    migration: dict[str, str | bool] = {"direct_custom_mop_migrated": True}
    route = robot_settings.mop_mode
    if not is_native_mop_profile_value("mop_mode", route):
        migration["mop_mode"] = "standard"
    intensity = robot_settings.mop_intensity
    if not is_native_mop_profile_value("mop_intensity", intensity):
        migration["mop_intensity"] = "medium"
    return migration


def is_native_mop_profile_value(key: str, value: object) -> bool:
    """Return whether one native mop-profile control has a concrete value."""

    allowed = (
        NATIVE_MOP_PROFILE_ROUTES
        if key == "mop_mode"
        else NATIVE_MOP_PROFILE_INTENSITIES
        if key == "mop_intensity"
        else frozenset()
    )
    return isinstance(value, str) and _normalized_profile_option(value) in allowed


def cleaning_profile_sources(
    room_settings: RoomProfilePolicy,
) -> tuple[tuple[str, str], ...]:
    """Describe whether each effective value is room-owned or inherited."""

    return tuple(
        (key, "room" if getattr(room_settings, key) is not None else "robot")
        for key in PROFILE_SETTING_KEYS
    )


def room_cleaning_period(room_settings: RoomProfilePolicy) -> str:
    """Return the simple period currently represented by room settings."""

    if not bool(room_settings.enabled):
        return "Off"
    bounds = (
        room_settings.desired_window_start,
        room_settings.desired_window_end,
    )
    if bounds == (None, None):
        return "Default"
    for option, window in ROOM_CLEANING_PERIOD_WINDOWS.items():
        if bounds == window:
            return option
    return "Custom"


def room_cleaning_period_update(option: str) -> dict[str, object]:
    """Translate one simple period choice into existing room settings."""

    if option not in ROOM_CLEANING_PERIOD_OPTIONS:
        raise ValueError(f"Unknown room cleaning period: {option}")
    if option == "Off":
        return {"enabled": False}
    if option == "Default":
        return {
            "enabled": True,
            "desired_window_start": None,
            "desired_window_end": None,
        }
    start, end = (
        CUSTOM_ROOM_CLEANING_WINDOW
        if option == "Custom"
        else ROOM_CLEANING_PERIOD_WINDOWS[option]
    )
    return {
        "enabled": True,
        "desired_window_start": start,
        "desired_window_end": end,
    }


def room_cleaning_profile_is_custom(room_settings: RoomProfilePolicy) -> bool:
    """Return whether a room keeps its detailed profile controls expanded."""

    return room_settings.profile_custom or any(
        getattr(room_settings, key) is not None for key in ROOM_PROFILE_OVERRIDE_KEYS
    )


def room_cleaning_profile(room_settings: RoomProfilePolicy) -> str:
    """Return the simple profile choice represented by one room."""

    return (
        "Custom" if room_cleaning_profile_is_custom(room_settings) else "Robot default"
    )


def room_cleaning_profile_update(option: str) -> dict[str, object]:
    """Translate a simple profile choice into durable room settings."""

    if option not in ROOM_CLEANING_PROFILE_OPTIONS:
        raise ValueError(f"Unknown room cleaning profile: {option}")
    if option == "Custom":
        return {"profile_custom": True}
    return {
        "profile_custom": False,
        "pass_count": None,
        **{key: None for key in ROOM_PROFILE_OVERRIDE_KEYS},
    }


def _normalized_profile_option(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.strip().lower()).strip("_")


def _operation_mode_option(
    options: Iterable[str], operation: CleaningOperation
) -> str | None:
    wanted = ("vacuum_only", "vacuum") if operation == "vacuum" else ("mop_only", "mop")
    normalized = {_normalized_profile_option(option): option for option in options}
    return next((normalized[option] for option in wanted if option in normalized), None)


def resolve_cleaning_profile(
    operation: CleaningOperation | str,
    room_settings: RoomProfilePolicy,
    robot_settings: ProfilePolicy,
    capabilities: AdapterCapabilities,
) -> ResolvedCleaningProfile | None:
    """Resolve one exact stage profile, rejecting stale saved options.

    The normalized program owns a vendor operation selector. A room mode
    override is therefore accepted only when it describes the current stage;
    otherwise the request is incompatible instead of silently changing the
    user's requested operation.
    """

    try:
        operation = CleaningOperation(operation)
    except ValueError:
        return None
    option_sets = {
        "fan_speed": capabilities.fan_speed_options,
        "mode": capabilities.mode_options,
        "mop_mode": capabilities.mop_mode_options,
        "mop_intensity": capabilities.mop_intensity_options,
        "cleaning_depth": capabilities.cleaning_depth_options,
    }
    requested = requested_cleaning_profile(room_settings, robot_settings)
    values = {key: getattr(requested, key) for key in PROFILE_SETTING_KEYS}
    if operation == "mop" and capabilities.native_mop_profile:
        # Rob's exposed route, intensity, operation, and fan controls are
        # linked at the device protocol.  The stable, physical no-vacuum
        # contract is therefore native Mop plus suction Off, with concrete
        # route and water settings. Non-concrete shared room values survive
        # into the stage so the adapter can skip only mopping without
        # preventing an earlier vacuum stage from being scheduled.
        mop_mode = next(
            (
                option
                for option in capabilities.mode_options
                if _normalized_profile_option(option) == "mop"
            ),
            None,
        )
        fan_off = next(
            (
                option
                for option in capabilities.fan_speed_options
                if _normalized_profile_option(option) == "off"
            ),
            None,
        )
        if not mop_mode or not fan_off:
            return None
        # Robot defaults are migrated when the integration discovers this
        # capability.  These fallbacks also make a newly discovered robot's
        # first direct-custom mop explicit without modifying a shared room
        # override.  A non-concrete override still reaches the adapter and is
        # blocked safely there.
        mop_route = values["mop_mode"] or next(
            (
                option
                for option in capabilities.mop_mode_options
                if _normalized_profile_option(option) == "standard"
            ),
            None,
        )
        mop_intensity = values["mop_intensity"] or next(
            (
                option
                for option in capabilities.mop_intensity_options
                if _normalized_profile_option(option) == "medium"
            ),
            None,
        )
        return ResolvedCleaningProfile(
            operation=operation,
            fan_speed=fan_off,
            mode=mop_mode,
            mop_mode=mop_route,
            mop_intensity=mop_intensity,
        )
    applicable_keys: tuple[str, ...] = (
        ("fan_speed", "mode", "mop_mode", "mop_intensity")
        if operation == "mop"
        else ("fan_speed", "mode")
    )
    depth_applicable = operation == "vacuum" and bool(
        capabilities.cleaning_depth_options
    )
    if depth_applicable:
        applicable_keys += ("cleaning_depth",)
    for key in applicable_keys:
        value = values[key]
        if value is not None and value not in option_sets[key]:
            return None
    if not depth_applicable and values["cleaning_depth"] is not None:
        return None

    operation_mode = _operation_mode_option(capabilities.mode_options, operation)
    explicit_modes = {
        "vacuum",
        "vacuum_only",
        "mop",
        "mop_only",
        "vacuum_and_mop",
        "vac_and_mop",
    }
    wanted = {"vacuum", "vacuum_only"} if operation == "vacuum" else {"mop", "mop_only"}
    room_mode = room_settings.mode
    if isinstance(room_mode, str) and room_mode:
        normalized = _normalized_profile_option(room_mode)
        operation_selector = any(
            _normalized_profile_option(option) in explicit_modes
            for option in capabilities.mode_options
        )
        if (operation_selector and normalized not in wanted) or (
            normalized in explicit_modes and normalized not in wanted
        ):
            return None
        mode = room_mode
    else:
        saved_mode = values["mode"]
        if (
            saved_mode
            and _normalized_profile_option(saved_mode) in explicit_modes
            and _normalized_profile_option(saved_mode) not in wanted
            and operation_mode is None
        ):
            return None
        mode = operation_mode or values["mode"]

    mop_mode = values["mop_mode"] if operation == "mop" else None
    if (
        operation == "mop"
        and mop_mode is not None
        and _normalized_profile_option(mop_mode) in explicit_modes
        and _normalized_profile_option(mop_mode) not in wanted
    ):
        return None
    if operation == "mop" and mop_mode is None:
        mop_mode = _operation_mode_option(capabilities.mop_mode_options, operation)

    required: tuple[tuple[tuple[str, ...], str | None], ...] = (
        (capabilities.fan_speed_options, values["fan_speed"]),
        (capabilities.mode_options, mode),
    )
    if operation == "mop":
        required += (
            (capabilities.mop_mode_options, mop_mode),
            (capabilities.mop_intensity_options, values["mop_intensity"]),
        )
    if any(options and value is None for options, value in required):
        return None

    return ResolvedCleaningProfile(
        operation=operation,
        fan_speed=values["fan_speed"],
        mode=mode,
        mop_mode=mop_mode,
        mop_intensity=(values["mop_intensity"] if operation == "mop" else None),
        cleaning_depth=(values["cleaning_depth"] if depth_applicable else None),
    )


def battery_profile_matches(
    profile: ResolvedCleaningProfile,
    observed: Mapping[str, str | None],
    capabilities: AdapterCapabilities,
    passes: int,
) -> bool:
    """Compare exposed controls with the mode actually used by the adapter.

    Custom vacuum commands keep their logical forecast profile, but may use
    a different native selector value. Unexposed controls are not observations.
    """

    expected = profile.to_mapping()
    if (
        capabilities.custom_vacuum_mode
        and profile.operation == "vacuum"
        and (passes == 2 or profile.cleaning_depth is not None)
    ):
        expected["mode"] = capabilities.custom_vacuum_mode
    return all(
        expected.get(key) is None or value == expected[key]
        for key, value in observed.items()
    )


def cleaning_profile_is_supported(
    profile: ResolvedCleaningProfile, capabilities: AdapterCapabilities
) -> bool:
    """Return whether a persisted exact profile still exists in capabilities."""

    option_sets = {
        "fan_speed": capabilities.fan_speed_options,
        "mode": capabilities.mode_options,
        "mop_mode": capabilities.mop_mode_options,
        "mop_intensity": capabilities.mop_intensity_options,
        "cleaning_depth": capabilities.cleaning_depth_options,
    }
    if not all(
        value is None or value in option_sets[key]
        for key, value in ((key, getattr(profile, key)) for key in PROFILE_SETTING_KEYS)
    ):
        return False
    operation = profile.operation
    if operation not in {"vacuum", "mop"}:
        return False
    required: tuple[tuple[tuple[str, ...], str | None], ...] = (
        (capabilities.fan_speed_options, profile.fan_speed),
        (capabilities.mode_options, profile.mode),
    )
    if operation == "mop":
        required += (
            (capabilities.mop_mode_options, profile.mop_mode),
            (capabilities.mop_intensity_options, profile.mop_intensity),
        )
    return not any(options and value is None for options, value in required)


CLEANING_PROGRAMS: tuple[CleaningProgram, ...] = (
    CleaningProgram.VACUUM_ONLY,
    CleaningProgram.MOP_ONLY,
    CleaningProgram.VACUUM_THEN_MOP,
    CleaningProgram.MOP_THEN_VACUUM,
)


def expand_cleaning_program(
    program: CleaningProgram | str,
) -> tuple[CleaningOperation, ...]:
    """Expand a public cleaning program into ordered physical starts."""

    programs = {
        CleaningProgram.VACUUM_ONLY: (CleaningOperation.VACUUM,),
        CleaningProgram.MOP_ONLY: (CleaningOperation.MOP,),
        CleaningProgram.VACUUM_THEN_MOP: (
            CleaningOperation.VACUUM,
            CleaningOperation.MOP,
        ),
        CleaningProgram.MOP_THEN_VACUUM: (
            CleaningOperation.MOP,
            CleaningOperation.VACUUM,
        ),
    }
    try:
        normalized = CleaningProgram(program)
    except ValueError:
        return ()
    return programs[normalized]


def effective_cleaning_program(
    room_program: CleaningProgram | str | None,
    robot_program: CleaningProgram | str,
) -> CleaningProgram | None:
    """Resolve a room override while rejecting malformed stored values."""

    program = room_program or robot_program
    try:
        return CleaningProgram(program)
    except ValueError:
        return None


def stage_pass_count(
    operation: str,
    room_vacuum_passes: int | None,
    room_mop_passes: int | None,
    robot_vacuum_double_pass: bool,
    robot_mop_double_pass: bool,
    capabilities: AdapterCapabilities,
) -> int | None:
    """Resolve an operation-specific pass count without silent downgrade."""

    room_value = room_mop_passes if operation == "mop" else room_vacuum_passes
    default_double = (
        robot_mop_double_pass if operation == "mop" else robot_vacuum_double_pass
    )
    supported = (
        capabilities.mop_pass_counts
        if operation == "mop"
        else capabilities.vacuum_pass_counts
    )
    return resolve_pass_count(room_value, default_double, supported)


def resolve_pass_count(
    room_pass_count: int | None,
    robot_default_double_pass: bool,
    supported_pass_counts: Iterable[int],
) -> int | None:
    """Resolve a room override against one robot without downgrading it."""

    supported = frozenset(int(value) for value in supported_pass_counts)
    requested = (
        room_pass_count
        if room_pass_count is not None
        else (2 if robot_default_double_pass else 1)
    )
    return requested if requested in supported else None


@dataclass(frozen=True, slots=True)
class ManualCleanRequest:
    """A room-targeted clean explicitly initiated by a Home Assistant user."""

    robot_id: str
    area_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ResolvedDailyWindow:
    """One room's configured and effective daily cleaning window."""

    configured_start: str | None
    configured_end: str | None
    start: str
    end: str
    start_inherited: bool
    end_inherited: bool

    @property
    def valid(self) -> bool:
        """Return whether the effective half-open interval is usable."""

        return self.start != self.end


def _service_entity_ids(service_data: Mapping[str, object]) -> list[str]:
    """Return the explicitly targeted entities from a service call."""

    target = service_data.get("target")
    target_data = target if isinstance(target, Mapping) else {}
    value = service_data.get("entity_id", target_data.get("entity_id"))
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple, set)):
        return [item for item in value if isinstance(item, str)]
    return []


def parse_manual_clean_request(
    domain: str,
    service: str,
    user_id: str | None,
    service_data: Mapping[str, object],
    managed_robot_ids: Iterable[str],
    managed_area_ids: Iterable[str],
) -> ManualCleanRequest | None:
    """Return only an unambiguous, user-initiated HA room-clean request.

    Native-app starts do not produce a Home Assistant call-service event with a
    user context, and whole-home ``vacuum.start`` calls never identify a room.
    Both deliberately remain outside scheduler tracking.
    """

    if domain != "vacuum" or service != "clean_area" or not user_id:
        return None

    raw_area_ids = service_data.get("cleaning_area_id")

    def identifiers(value: object) -> list[str]:
        if isinstance(value, str):
            return [value]
        if isinstance(value, (list, tuple, set)):
            return [item for item in value if isinstance(item, str)]
        return []

    robot_ids = _service_entity_ids(service_data)
    area_ids = list(dict.fromkeys(identifiers(raw_area_ids)))
    managed_robots = set(managed_robot_ids)
    managed_areas = set(managed_area_ids)
    if len(robot_ids) != 1 or robot_ids[0] not in managed_robots:
        return None
    if not area_ids or any(area_id not in managed_areas for area_id in area_ids):
        return None
    return ManualCleanRequest(robot_ids[0], tuple(area_ids))


def held_job_transition(
    robot_state: str | None,
    phase: str | None,
    completed_before_hold: bool,
) -> str:
    """Classify only the safe ways an interrupted job can leave its hold.

    A docked robot is not enough to infer user intent because some
    native integrations report it shortly after an error. A live ``returning``
    state is the physical-dock signal; a fresh ``cleaning`` state is a physical
    resume. A job that had already entered returning before its fault has a
    confirmed clean phase and can complete once it is observed at the dock,
    including when it was placed there manually.
    """

    if pending_completion_is_docked(robot_state, phase):
        return "complete"
    if robot_state == "cleaning":
        return "resumed"
    if robot_state == "returning":
        return "completion_pending" if completed_before_hold else "cancelling"
    if phase == "cancelling" and robot_state == "docked":
        return "cancelled"
    return "held"


def pending_completion_is_docked(robot_state: str | None, phase: str | None) -> bool:
    """Return whether a pending completion has reached the dock.

    A completion-pending job has already established that its room clean
    finished.  Its final dock observation is therefore sufficient regardless
    of whether the robot navigated there by itself or was placed on the dock.
    """

    return (
        phase in {"completion_pending", "completion_held"} and robot_state == "docked"
    )


def can_start_scheduled_clean(robot_state: str | None) -> bool:
    """Return whether the robot is physically safe to start scheduled work."""

    return robot_state == "docked"


def detailed_status_is_dispatchable(
    status: str | None,
    *,
    required: bool,
    ready_states: frozenset[str] = ROBOROCK_DISPATCHABLE_STATES,
) -> bool:
    """Return whether an adapter's detailed post-dock state permits dispatch.

    Generic robots do not expose a reliable post-dock servicing sensor and
    retain the established docked-state behaviour.  A discovered Roborock
    status sensor is authoritative: unavailable and unfamiliar values are
    deliberately treated as not ready rather than risking a second command
    while the dock is emptying or washing the robot.
    """

    if not required:
        return True
    return str(status or "").strip().lower() in ready_states


def detailed_status_confirms_completion(
    status: str | None,
    *,
    required: bool,
    terminal_states: frozenset[str],
) -> bool:
    """Return whether an adapter's detailed state proves a clean has ended."""

    return bool(
        required
        and terminal_states
        and str(status or "").strip().lower() in terminal_states
    )


def dock_completion_deadline(
    expected_end: datetime | None, docked_at: datetime, dwell: timedelta
) -> datetime:
    """Return the earliest safe inferred-completion time at a dock."""

    dwell_end = docked_at + dwell
    return max(expected_end, dwell_end) if expected_end else dwell_end


def elapsed_total_duration_minutes(
    started_at: datetime | None,
    finished_at: datetime | None,
    interruption_minutes: float,
) -> float | None:
    """Measure end-to-end work while excluding observed non-working holds."""

    if not started_at or not finished_at:
        return None
    elapsed = (finished_at - started_at).total_seconds() / 60
    if elapsed < 0:
        return None
    return max(0, elapsed - max(0, interruption_minutes))


def cleaning_timer_minutes(value: object, unit: object = "min") -> float | None:
    """Normalize one native cleaning-timer observation to finite minutes."""

    try:
        minutes = float(value)  # type: ignore[arg-type]
    except TypeError, ValueError:
        return None
    if not math.isfinite(minutes) or minutes < 0:
        return None
    normalized_unit = str(unit).lower()
    if normalized_unit in {"h", "hour", "hours"}:
        minutes *= 60
    elif normalized_unit in {"s", "second", "seconds"}:
        minutes /= 60
    return minutes if math.isfinite(minutes) else None


def native_timer_progress_observed(
    timer_start: float | None, timer_minutes: float | None
) -> bool:
    """Recognize native work only after an attributed timer baseline exists."""

    return bool(
        timer_start is not None
        and timer_minutes is not None
        and math.isfinite(timer_start)
        and math.isfinite(timer_minutes)
        and timer_minutes > timer_start
    )


def mop_stage_start_is_observed(
    operation: str | None,
    detailed_status: str | None,
    mop_start_states: frozenset[str],
) -> bool:
    """Return whether vendor status proves an accepted Mop stage has begun.

    A Roborock can wash its mop at the dock before changing its primary vacuum
    entity to ``cleaning``.  That preparation is positive command-start
    evidence, not post-dispatch servicing or a completion signal.  Adapters
    opt in explicitly so generic vacuums retain the normal raw-state
    confirmation behaviour.
    """

    normalized_status = (
        str(detailed_status or "").strip().lower().replace("-", "_").replace(" ", "_")
    )
    return (
        operation == "mop"
        and bool(mop_start_states)
        and normalized_status in mop_start_states
    )


def ready_confirmation_elapsed(
    ready_since: datetime | None, now: datetime, delay: timedelta
) -> bool:
    """Require one uninterrupted observed-ready interval before dispatch."""

    return bool(ready_since and now - ready_since >= delay)


def scheduler_halt_recheck_result(
    robot_state: str | None,
) -> SchedulerHaltRecheckResult:
    """Classify whether a physical state can acknowledge a scheduler halt.

    Acknowledging a halt never dispatches cleaning work, so it must not apply
    future-dispatch gates such as battery level, occupancy, or map readiness.
    Those safeguards are re-evaluated when the scheduler later considers a
    new clean.
    """

    if robot_state == "docked":
        return SchedulerHaltRecheckResult(True, "cleared_docked", robot_state)
    if robot_state == "cleaning":
        return SchedulerHaltRecheckResult(True, "cleared_cleaning", robot_state)
    if robot_state in {None, "unknown", "unavailable"}:
        return SchedulerHaltRecheckResult(False, "robot_state_unavailable", robot_state)
    return SchedulerHaltRecheckResult(
        False, "robot_not_docked_or_cleaning", robot_state
    )


def robot_hold_recheck_result(
    robot_state: str | None,
    error: RobotErrorObservation,
    *,
    terminal_ready: bool,
    dock_stable: bool,
    startup_settling: bool,
) -> SchedulerHaltRecheckResult:
    """Classify whether an explicit reset can safely release a robot hold.

    This is deliberately narrower than dispatch readiness. Battery, room
    occupancy, schedule windows, Party Mode, and observe-only mode remain
    future-dispatch gates. The reset requires only authoritative evidence that
    an interrupted robot is actively cleaning again or has safely settled at
    its dock with no reported error.
    """

    if robot_state in {None, "unknown", "unavailable"}:
        return SchedulerHaltRecheckResult(False, "robot_state_unavailable", robot_state)
    if error.status == "error":
        return SchedulerHaltRecheckResult(False, "robot_error_present", robot_state)
    if error.status == "unknown":
        return SchedulerHaltRecheckResult(False, "robot_error_unavailable", robot_state)
    if robot_state == "cleaning":
        return SchedulerHaltRecheckResult(True, "cleared_cleaning", robot_state)
    if robot_state != "docked":
        return SchedulerHaltRecheckResult(
            False, "robot_not_docked_or_cleaning", robot_state
        )
    if startup_settling:
        return SchedulerHaltRecheckResult(False, "startup_settling", robot_state)
    if not terminal_ready:
        return SchedulerHaltRecheckResult(False, "robot_servicing", robot_state)
    if not dock_stable:
        return SchedulerHaltRecheckResult(False, "robot_state_not_stable", robot_state)
    return SchedulerHaltRecheckResult(True, "cleared_docked", robot_state)


def robot_error_hold_reason(recheck: SchedulerHaltRecheckResult) -> str:
    """Name what blocks an error hold now, not the error that started it.

    The fault often clears while the robot is still away from its charger. The
    original error stays the reason only while a robot reports one, or while its
    error sensor cannot confirm that it has cleared.
    """

    if recheck.robot_state != "error":
        if recheck.reason in {"robot_not_docked_or_cleaning", "robot_servicing"}:
            return "scheduler held until robot is docked and charging"
        if recheck.reason == "robot_state_unavailable":
            return "scheduler held while robot is unavailable"
        if recheck.reason in {
            "robot_state_not_stable",
            "startup_settling",
            "cleared_docked",
        }:
            return "scheduler held while confirming robot dock"
    return "scheduler held after robot error"


def offline_held_recovery_outcome(
    robot_state: str | None,
    hold_phase: str | None,
    last_observed_at: datetime | None,
    expected_minutes: float | None,
    recovered_at: datetime,
) -> str:
    """Classify an unobserved held-job ending after Home Assistant restarts."""

    if robot_state != "docked":
        return "held"
    if hold_phase == "cancelling":
        return "cancelled"
    if (
        last_observed_at
        and expected_minutes
        and expected_minutes > 0
        and recovered_at - last_observed_at >= timedelta(minutes=expected_minutes)
    ):
        return "complete"
    if last_observed_at and expected_minutes and expected_minutes > 0:
        return "cancelled"
    return "held"


def profile_control_kind(
    translation_key: str | None,
    options: Iterable[str],
    labels: Iterable[str] = (),
) -> str | None:
    """Classify a same-device profile select from stable metadata first."""

    key = (translation_key or "").strip().lower().replace("-", "_")
    metadata_kinds = {
        "mop_intensity": "mop_intensity",
        "water_flow": "mop_intensity",
        "water_level": "mop_intensity",
        "mop_mode": "mop_mode",
        "cleaning_mode": "mode",
        "clean_mode": "mode",
        "operation_mode": "mode",
        "cleaning_passes": "passes",
        "pass_count": "passes",
    }
    if key in metadata_kinds:
        return metadata_kinds[key]

    normalised = {
        str(option).strip().lower().replace(" ", "-").replace("_", "-")
        for option in options
    }
    normalised_labels = {
        str(label).strip().lower().replace(" ", "-").replace("_", "-")
        for label in labels
    }
    if (
        {"one-pass", "two-pass"}.issubset(normalised)
        or {"single-pass", "double-pass"}.issubset(normalised)
        or "robovac-double-pass" in normalised_labels
    ):
        return "passes"
    if {"low", "medium", "high"}.issubset(normalised) and any(
        "water" in option or "mop" in option for option in normalised
    ):
        return "mop_intensity"
    if "vacuum" in normalised and normalised.intersection({"mop", "mop-only"}):
        return "mode"
    if any("mop" in option or "deep" in option for option in normalised):
        return "mop_mode"
    if normalised.intersection({"vacuum", "vac-and-mop", "mop"}):
        return "mode"
    return None


def rebase_due_times(
    due_times: Mapping[str, datetime], cooldown_until: datetime
) -> dict[str, datetime]:
    """Move a due queue past a cooldown while retaining its natural spacing."""

    if not due_times:
        return {}
    earliest = min(due_times.values())
    return {
        key: max(due_at, cooldown_until + (due_at - earliest))
        for key, due_at in due_times.items()
    }


def recovery_transition_is_observed(
    old_state: str | None,
    new_state: str | None,
    transition_at: datetime | None,
    recovered_at: datetime | None,
) -> bool:
    """Return whether a live post-restart transition proves a completion.

    Home Assistant can learn a robot's *current* state while starting without
    knowing when that state changed.  That snapshot is not enough to replace a
    stored expected end time.  A transition delivered after recovery, however,
    is a contemporaneous observation and is therefore the authoritative end of
    the cleaning phase.
    """

    return bool(
        transition_at
        and recovered_at
        and transition_at >= recovered_at
        and old_state in {"cleaning", "returning"}
        and new_state in {"returning", "docked"}
    )


def resolve_occupancy(
    radar_states: Iterable[str | None], fallback_states: Iterable[str | None]
) -> OccupancyResolution:
    """Resolve occupancy with radars preferred over fallback motion sources.

    All available radars must be clear to establish vacancy. If a radar is
    unavailable, a complete clear fallback set can establish vacancy instead.
    Rooms with no sources are intentionally eligible when due.
    """

    radars = list(radar_states)
    fallbacks = list(fallback_states)
    unavailable = sum(state not in VALID_OCCUPANCY_STATES for state in radars)

    if not radars and not fallbacks:
        return OccupancyResolution("unoccupied", "no_sensor")
    if "on" in radars:
        return OccupancyResolution("occupied", "radars", unavailable)
    if radars and unavailable == 0:
        return OccupancyResolution("unoccupied", "radars")

    if "on" in fallbacks:
        return OccupancyResolution("occupied", "motion_fallback", unavailable)
    if fallbacks and all(state == "off" for state in fallbacks):
        return OccupancyResolution("unoccupied", "motion_fallback", unavailable)
    return OccupancyResolution("unresolved", "unavailable", unavailable)


def due_at(
    last_completed: datetime | None,
    interval_hours: float,
    deferred_until: datetime | None,
    now: datetime,
) -> datetime:
    """Return the cadence due time, accepting only bounded deferrals.

    A cancellation rebase or stale restored Store value must not leave a room
    deferred beyond one complete cadence.  Deferrals within that horizon still
    provide the intended short cooldown after a manual clean or cancellation.
    """

    baseline = (
        now
        if last_completed is None
        else last_completed + timedelta(hours=interval_hours)
    )
    if deferred_until is None:
        return baseline
    if deferred_until > now + timedelta(hours=interval_hours):
        return baseline
    return max(baseline, deferred_until)


def effective_cadence_anchor(
    last_completed: datetime | None, first_scheduler_online: datetime | None
) -> datetime | None:
    """Prefer a real completion while retaining one hidden initial baseline."""

    return last_completed or first_scheduler_online


def effective_scheduled_due(
    cadence_due: datetime | None,
    occurrence_due: datetime | None,
    deferred_until: datetime | None,
    *,
    manual_request: bool = False,
) -> datetime | None:
    """Keep pending stages on their persisted occurrence, including cooldowns."""

    if occurrence_due is None:
        return cadence_due
    if manual_request or deferred_until is None:
        return occurrence_due
    return max(occurrence_due, deferred_until)


def next_clean_schedule(
    due: datetime | None,
    now: datetime,
    start: str,
    end: str,
    *,
    enabled: bool = True,
    active: bool = False,
    bypass_window: bool = False,
) -> tuple[datetime | None, datetime | None]:
    """Return stable eligibility and the next genuine window closing boundary.

    ``now`` supplies the configured local timezone. Conditions such as occupancy
    and robot readiness deliberately do not predict a future clearing time.
    Boundaries are compared in UTC, including both folds and offset transitions,
    so gaps and repeated wall times obey the same half-open daily window rule.
    """

    if not enabled or active or due is None or due.tzinfo is None or now.tzinfo is None:
        return None, None
    if bypass_window:
        return due, None
    if not is_valid_daily_time(start) or not is_valid_daily_time(end) or start == end:
        return None, None
    reference = max(due.astimezone(UTC), now.astimezone(UTC))
    local = reference.astimezone(now.tzinfo)
    midnight = local.replace(hour=0, minute=0, second=0, microsecond=0, fold=0)
    boundaries: set[datetime] = set()
    for offset in range(-1, 4):
        day = midnight + timedelta(days=offset)
        for wall_time in ("00:00", start, end):
            hour, minute = map(int, wall_time.split(":"))
            wall = day.replace(hour=hour, minute=minute)
            folds = sorted(wall.replace(fold=fold).astimezone(UTC) for fold in (0, 1))
            boundaries.update(folds)
            # A nonexistent or repeated boundary straddles a clock change.
            low, high = folds
            initial_offset = low.astimezone(now.tzinfo).utcoffset()
            while high - low > timedelta(minutes=1):
                middle = low + timedelta(
                    minutes=int((high - low).total_seconds() / 120)
                )
                if middle.astimezone(now.tzinfo).utcoffset() == initial_offset:
                    low = middle
                else:
                    high = middle
            boundaries.add(high)
        # A repeated hour can reopen a window even when neither endpoint is
        # ambiguous (for example 01:00-02:00 across a 02:00 -> 01:00 change).
        low = day.astimezone(UTC)
        high = (day + timedelta(days=1)).astimezone(UTC)
        initial_offset = low.astimezone(now.tzinfo).utcoffset()
        if initial_offset != high.astimezone(now.tzinfo).utcoffset():
            while high - low > timedelta(minutes=1):
                middle = low + timedelta(
                    minutes=int((high - low).total_seconds() / 120)
                )
                if middle.astimezone(now.tzinfo).utcoffset() == initial_offset:
                    low = middle
                else:
                    high = middle
            boundaries.add(high)
    ordered = sorted(boundaries)
    opening: datetime | None = None
    for left, right in pairwise(ordered):
        permitted = in_daytime_window(left.astimezone(now.tzinfo), start, end)
        if permitted:
            opening = opening or left
            if right == ordered[-1] or not in_daytime_window(
                right.astimezone(now.tzinfo), start, end
            ):
                if right > reference:
                    return max(due.astimezone(UTC), opening), right
                opening = None
        else:
            opening = None
    return None, None


def next_daily_window_boundary(now: datetime, start: str, end: str) -> datetime | None:
    """Return the next real opening or closing, including DST clock changes."""

    opening, closing = next_clean_schedule(now, now, start, end)
    if opening is None:
        return None
    return closing if opening <= now.astimezone(UTC) else opening


def format_time_until(due_at: datetime, now: datetime) -> str:
    """Return a concise remaining-time label using its largest whole unit."""

    remaining_minutes = max(0, math.ceil((due_at - now).total_seconds() / 60))
    if remaining_minutes >= 24 * 60:
        days = remaining_minutes // (24 * 60)
        return f"in {days} day" if days == 1 else f"in {days} days"
    if remaining_minutes >= 60:
        hours = remaining_minutes // 60
        return f"in {hours} hour" if hours == 1 else f"in {hours} hours"
    return (
        f"in {remaining_minutes} minute"
        if remaining_minutes == 1
        else f"in {remaining_minutes} minutes"
    )


def format_last_cleaned_age(last_cleaned: datetime | None, now: datetime) -> str:
    """Return precise elapsed time without changing a timestamp entity's state."""

    if last_cleaned is None:
        return "unknown"
    elapsed_seconds = max(0, (now - last_cleaned).total_seconds())
    elapsed_minutes = int(elapsed_seconds // 60)
    if elapsed_minutes == 0:
        return "just now"
    if elapsed_minutes < 60:
        return (
            "1 minute ago" if elapsed_minutes == 1 else f"{elapsed_minutes} minutes ago"
        )
    elapsed_hours = elapsed_minutes // 60
    if elapsed_hours < 48:
        return "1 hour ago" if elapsed_hours == 1 else f"{elapsed_hours} hours ago"
    elapsed_days = elapsed_hours // 24
    return "1 day ago" if elapsed_days == 1 else f"{elapsed_days} days ago"


def routine_cleaning_timer_progress(
    previous: float | None, current: float | None
) -> bool:
    """Only finite, increasing timers can bypass a full safety evaluation."""

    return bool(
        previous is not None
        and current is not None
        and math.isfinite(previous)
        and math.isfinite(current)
        and 0 <= previous < current
    )


def forecast_vacancy(
    samples: Iterable[Mapping[str, object]],
    now: datetime,
    clear_since: datetime | None,
    required_minutes: int,
    confidence_percent: float,
    minimum_samples: int,
    *,
    fallback_enabled: bool = True,
    fallback_minutes: int = 0,
) -> Forecast:
    """Estimate remaining vacancy, with a separately identified elapsed fallback.

    Condition completed historical spells on surviving the already-observed
    vacancy. The open spell is evidence, never a completed training sample.
    UTC subtraction preserves real elapsed time across local DST boundaries.
    """

    if clear_since is None:
        return Forecast(
            False,
            0.0,
            "clear period has not started",
            required_minutes=required_minutes,
        )

    elapsed = (now.astimezone(UTC) - clear_since.astimezone(UTC)).total_seconds() / 60
    if elapsed < 0:
        return Forecast(
            False,
            0.0,
            "clear period is in the future",
            required_minutes=required_minutes,
        )
    comparable: list[float] = []
    weekend = clear_since.weekday() >= 5
    bucket = clear_since.hour // 2
    for sample in samples:
        started = sample.get("start")
        minutes = sample.get("minutes")
        if not isinstance(started, datetime) or isinstance(minutes, bool):
            continue
        if not isinstance(minutes, (int, float, str)):
            continue
        try:
            duration = float(minutes)
        except ValueError, OverflowError:
            continue
        if not math.isfinite(duration) or duration <= 0:
            continue
        if (
            duration
            > (now.astimezone(UTC) - started.astimezone(UTC)).total_seconds() / 60
        ):
            continue
        local_start = started.astimezone(clear_since.tzinfo)
        if (local_start.weekday() >= 5) == weekend and local_start.hour // 2 == bucket:
            comparable.append(duration)
    survivors = sum(minutes >= elapsed for minutes in comparable)
    successes = sum(minutes >= elapsed + required_minutes for minutes in comparable)
    confidence = successes / survivors if survivors else 0.0
    confidence_available = survivors >= minimum_samples
    fallback_wait = max(required_minutes, fallback_minutes)
    fallback_at = (
        clear_since.astimezone(UTC) + timedelta(minutes=fallback_wait)
        if fallback_enabled
        else None
    )
    historical_allowed = confidence_available and confidence >= confidence_percent / 100
    fallback_allowed = fallback_enabled and elapsed >= fallback_wait
    if historical_allowed:
        source = "historical"
        reason = f"{successes}/{survivors} surviving comparable vacancies"
    elif fallback_allowed:
        source = "stable_vacancy_fallback"
        reason = f"stable vacancy fallback after {fallback_wait} clear minutes"
    else:
        source = "low_confidence" if confidence_available else "insufficient_history"
        reason = (
            f"{successes}/{survivors} surviving comparable vacancies"
            if confidence_available
            else "insufficient surviving vacancy history"
        )
        if fallback_enabled:
            reason += f"; waiting for {fallback_wait} clear minutes"
    return Forecast(
        historical_allowed or fallback_allowed,
        confidence,
        reason,
        required_minutes=required_minutes,
        clear_minutes=elapsed,
        comparable_samples=len(comparable),
        successful_samples=successes,
        surviving_samples=survivors,
        confidence_available=confidence_available,
        decision_source=source,
        fallback_at=fallback_at,
    )


def manual_deferral(now: datetime, next_due: datetime) -> datetime | None:
    """Delay a known manual clean only if the next scheduled job is within 24h."""

    if now <= next_due <= now + timedelta(hours=24):
        return now + timedelta(days=1)
    return None


def manual_clean_robot_is_docked(state: str | None) -> bool:
    """Return whether a robot meets the raw dock-state gate for a manual clean.

    Dashboard-triggered room cleans are an explicit user override.  They do
    not inherit scheduler gates such as battery thresholds, room occupancy,
    cadence, or vacancy forecasting. Application policy separately requires
    no active job and, where available, a dispatchable vendor status.
    """

    return state == "docked"


def startup_dispatch_allowed(now: datetime, settle_until: datetime | None) -> bool:
    """Return whether Home Assistant has finished its startup settle period."""

    return settle_until is None or now >= settle_until


def can_request_return_to_dock(state: str | None) -> bool:
    """Return whether Home Assistant can send a physical return command."""

    return state not in {None, "unavailable", "unknown", "docked"}


def map_recovery_hold_is_manual(reason: str | None) -> bool:
    """Recognize an old map-selection hold requiring the compatibility Repair."""

    return reason == "map_recovery_pending"


def learned_duration_estimate(
    samples: Iterable[float], fallback: float, minimum: int = 3
) -> DurationEstimate:
    """Return typical and safe durations without letting outliers dominate."""

    values = sorted(value for value in samples if 0 < value <= 240)
    if len(values) < minimum:
        return DurationEstimate(fallback, fallback, len(values), False)
    median = values[len(values) // 2]
    deviations = sorted(abs(value - median) for value in values)
    mad = deviations[len(deviations) // 2]
    tolerance = max(2.0, mad * 3)
    values = [value for value in values if abs(value - median) <= tolerance]
    if len(values) < minimum:
        return DurationEstimate(fallback, fallback, len(values), False)
    middle = len(values) // 2
    typical = (
        values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2
    )
    index = min(len(values) - 1, max(0, int(len(values) * 0.8 + 0.999999) - 1))
    return DurationEstimate(typical, values[index], len(values), True)


def learned_duration_minutes(
    samples: Iterable[float], fallback: float, minimum: int = 3
) -> tuple[float, int]:
    """Return the conservative duration retained by the established API."""

    estimate = learned_duration_estimate(samples, fallback, minimum)
    return estimate.safe_minutes, estimate.sample_count


RUN_BATTERY_RESERVE = 20.0
RUN_BATTERY_MARGIN = 1.25
RUN_TURNAROUND_MINUTES = 5.0


def learned_battery_rate(samples: Iterable[float]) -> tuple[float | None, int]:
    """Estimate percentage points per minute from bounded valid stage samples."""

    values = [
        float(value)
        for value in samples
        if not isinstance(value, bool) and math.isfinite(value) and value > 0
    ][-50:]
    if len(values) < 3:
        return None, len(values)
    values.sort()
    index = min(len(values) - 1, math.ceil(len(values) * 0.8) - 1)
    return values[index] * RUN_BATTERY_MARGIN, len(values)


def run_battery_fits(battery: float | None, consumption: float) -> bool:
    """Require observed charge to cover work and an inclusive 20% reserve."""

    return (
        battery is not None
        and math.isfinite(battery)
        and 0 <= battery <= 100
        and math.isfinite(consumption)
        and consumption >= 0
        and battery >= consumption + RUN_BATTERY_RESERVE
    )


def run_vacancy_horizon(
    duration_minutes: float,
    delay_minutes: float,
    configured_minutes: int,
    clearance_minutes: int,
) -> int:
    """Cover the entire delayed program, retaining longer room horizons."""

    return math.ceil(
        delay_minutes + max(duration_minutes + clearance_minutes, configured_minutes)
    )


def managed_clean_duration_failed(
    job_source: object,
    duration_source: object,
    measured_minutes: object,
    native_timer_elapsed: object | None = None,
    native_timer_progress_seen: bool = False,
) -> bool:
    """Return whether an integration-attributed clean did not run.

    A zero (or invalid negative) duration from the vacuum's own clean timer is
    authoritative evidence that an accepted room-clean request did not run.
    Timestamp-derived durations are deliberately excluded: Home Assistant may
    coalesce state transitions at the same instant without indicating a failed
    clean. Native-app jobs are never attributed, failed, or held by this rule.
    """

    timer_minutes = (
        native_timer_elapsed
        if isinstance(native_timer_elapsed, (float, int))
        and not isinstance(native_timer_elapsed, bool)
        else measured_minutes
    )
    timer_is_authoritative = (
        native_timer_elapsed is not None or duration_source == "robot_timer"
    )
    return (
        job_source in {"scheduler", "manual_dashboard", "manual_home_assistant"}
        and timer_is_authoritative
        and isinstance(timer_minutes, (float, int))
        and not isinstance(timer_minutes, bool)
        and timer_minutes <= 0
        and not native_timer_progress_seen
    )


def is_valid_daily_time(value: object) -> bool:
    """Return whether a value is a zero-padded local ``HH:MM`` time."""

    return isinstance(value, str) and DAILY_TIME_PATTERN.fullmatch(value) is not None


def resolve_daily_window(
    configured_start: str | None,
    configured_end: str | None,
    global_start: str,
    global_end: str,
) -> ResolvedDailyWindow:
    """Resolve independently inherited room bounds against global defaults."""

    values = {
        "configured start": configured_start,
        "configured end": configured_end,
        "global start": global_start,
        "global end": global_end,
    }
    for name, value in values.items():
        if value is not None and not is_valid_daily_time(value):
            raise ValueError(f"Invalid {name}: {value!r}")
    return ResolvedDailyWindow(
        configured_start=configured_start,
        configured_end=configured_end,
        start=configured_start if configured_start is not None else global_start,
        end=configured_end if configured_end is not None else global_end,
        start_inherited=configured_start is None,
        end_inherited=configured_end is None,
    )


def in_daytime_window(now: datetime, start: str, end: str) -> bool:
    """Return whether a local time is in a configured half-open time range.

    Supporting windows that cross midnight avoids treating a valid night
    range as empty.
    """

    if not is_valid_daily_time(start) or not is_valid_daily_time(end) or start == end:
        return False
    time_text = now.strftime("%H:%M")
    if start < end:
        return start <= time_text < end
    return time_text >= start or time_text < end


def next_window_start(now: datetime, start: str) -> datetime:
    """Return the next occurrence of a local HH:MM window start."""

    if not is_valid_daily_time(start):
        raise ValueError(f"Invalid daily window start: {start!r}")
    hour, minute = (int(part) for part in start.split(":", maxsplit=1))
    candidate = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return candidate if now < candidate else candidate + timedelta(days=1)


def next_usable_window_start(now: datetime, start: str, end: str) -> datetime:
    """Return now inside a valid window, otherwise its next start boundary."""

    if not is_valid_daily_time(start) or not is_valid_daily_time(end) or start == end:
        raise ValueError(f"Invalid daily window: {start!r}-{end!r}")
    return now if in_daytime_window(now, start, end) else next_window_start(now, start)


def desired_window_allows(
    ignore_desired_window: bool, now: datetime, start: str, end: str
) -> bool:
    """Return whether a room may start within the preferred cleaning window."""

    return ignore_desired_window or in_daytime_window(now, start, end)


def unresolved_occupancy_allowed(
    occupancy: str,
    now: datetime,
    start: str,
    end: str,
) -> bool:
    """Allow unresolved occupancy only in the desired cleaning window."""

    return occupancy == "unresolved" and in_daytime_window(now, start, end)


def select_operation(
    vacuum_due: datetime,
    mop_due: datetime | None,
    can_mop: bool,
    now: datetime,
) -> tuple[str, datetime]:
    """Choose the due operation for a room's configured cleaning program."""

    if can_mop and mop_due is not None and mop_due <= now:
        if vacuum_due <= now:
            return "vac_and_mop", min(vacuum_due, mop_due)
        return "mop", mop_due
    return "vacuum", vacuum_due
