"""Tests for scheduler decisions that do not need a Home Assistant runtime."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

MODULE_PATH = (
    Path(__file__).parents[1] / "custom_components" / "adaptive_robovacs" / "models.py"
)
SPEC = importlib.util.spec_from_file_location("adaptive_robovacs_models", MODULE_PATH)
assert SPEC and SPEC.loader
models = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = models
SPEC.loader.exec_module(models)


class CleaningTimerDecisionTests(unittest.TestCase):
    def test_only_finite_increasing_timer_values_are_routine_progress(self):
        for previous, current, expected in (
            (0, 0.1, True),
            (2, 3, True),
            (3, 0, False),
            (3, 3, False),
            (-1, 2, False),
            (None, 2, False),
            (2, None, False),
            (float("nan"), 2, False),
            (2, float("inf"), False),
        ):
            with self.subTest(previous=previous, current=current):
                self.assertEqual(
                    models.routine_cleaning_timer_progress(previous, current), expected
                )


class DockWaterDecisionTests(unittest.TestCase):
    def test_reported_conditions_are_flags_and_onboard_does_not_prove_dock_water(self):
        for status, ready, eligible, faults in (
            (models.DockWaterStatus("off", "off", "ok", "off"), True, False, ()),
            (
                models.DockWaterStatus("on", "off", "water_empty", "off"),
                False,
                True,
                ("clean",),
            ),
            (
                models.DockWaterStatus("off", "on", "waste_water_tank_full"),
                False,
                True,
                ("dirty",),
            ),
            (
                models.DockWaterStatus("off", "off", "ok", "on"),
                True,
                False,
                ("onboard",),
            ),
            (
                models.DockWaterStatus("off", "off", "water_empty"),
                False,
                True,
                ("clean",),
            ),
            (models.DockWaterStatus("unknown", "off", "ok"), False, False, ()),
            (
                models.DockWaterStatus("on", "off", "duct_blockage"),
                False,
                False,
                ("clean",),
            ),
        ):
            with self.subTest(status=status):
                self.assertEqual(status.dock_ready, ready)
                self.assertEqual(status.revalidation_eligible, eligible)
                self.assertEqual(status.faults, faults)

    def test_unknown_reports_preserve_only_the_affected_notification_faults(self):
        self.assertEqual(
            models.water_notification_faults(
                models.DockWaterStatus("unknown", "off", "unknown", "off"),
                ("clean", "dirty", "onboard"),
            ),
            ("clean", "dirty"),
        )
        self.assertEqual(
            models.water_notification_faults(
                models.DockWaterStatus("off", "off", "ok", "unknown"),
                ("clean", "onboard"),
            ),
            ("onboard",),
        )
        self.assertEqual(
            models.water_notification_faults(
                models.DockWaterStatus("off", "on", "ok", "off"),
                (),
            ),
            ("dirty",),
        )


class RunEnergyTests(unittest.TestCase):
    def test_q10_battery_profile_checks_the_native_customized_mode(self):
        capabilities = models.AdapterCapabilities(
            "roborock",
            12,
            True,
            frozenset({1, 2}),
            custom_vacuum_mode="customized",
        )
        profile = models.ResolvedCleaningProfile(
            models.CleaningOperation.VACUUM,
            fan_speed="max",
            mode="vacuum",
            cleaning_depth="daily",
        )
        for passes, depth, observed_mode, expected in (
            (2, "daily", "customized", True),
            (1, "daily", "customized", True),
            (2, None, "customized", True),
            (1, None, "vacuum", True),
            (1, None, "customized", False),
            (2, "daily", "vacuum", False),
            (2, "daily", "mop", False),
            (2, "daily", None, False),
        ):
            with self.subTest(passes=passes, depth=depth, mode=observed_mode):
                self.assertEqual(
                    models.battery_profile_matches(
                        models.ResolvedCleaningProfile(
                            profile.operation,
                            fan_speed="max",
                            mode="vacuum",
                            cleaning_depth=depth,
                        ),
                        {"fan_speed": "max", "mode": observed_mode},
                        capabilities,
                        passes,
                    ),
                    expected,
                )
        self.assertFalse(
            models.battery_profile_matches(
                profile,
                {"fan_speed": "quiet", "mode": "customized"},
                capabilities,
                2,
            )
        )
        self.assertFalse(
            models.battery_profile_matches(
                profile,
                {"fan_speed": "max", "mode": "customized"},
                models.AdapterCapabilities("generic", 1, True, frozenset({1, 2})),
                2,
            )
        )
        mop = models.ResolvedCleaningProfile(
            models.CleaningOperation.MOP,
            fan_speed="off",
            mode="mop",
            mop_mode="standard",
            mop_intensity="high",
        )
        observed = {
            "fan_speed": "off",
            "mode": "mop",
            "mop_mode": "standard",
            "mop_intensity": "high",
        }
        self.assertTrue(models.battery_profile_matches(mop, observed, capabilities, 1))
        self.assertFalse(
            models.battery_profile_matches(
                mop,
                {**observed, "mop_intensity": None},
                capabilities,
                1,
            )
        )

    def test_learned_consumption_uses_recent_valid_samples_and_margin(self):
        self.assertEqual(models.learned_battery_rate([1, 2]), (None, 2))
        self.assertEqual(models.learned_battery_rate([1, 2, 3]), (3.75, 3))
        self.assertEqual(
            models.learned_battery_rate([0, -1, float("nan"), True]), (None, 0)
        )
        self.assertEqual(models.learned_battery_rate([100] * 10 + [1] * 50), (1.25, 50))

    def test_observed_battery_must_cover_complete_work_and_inclusive_reserve(self):
        for battery, cost, expected in [
            (40, 20, True),
            (39.99, 20, False),
            (100, 81, False),
            (20, 0, True),
            (None, 0, False),
            (float("nan"), 10, False),
            (101, 10, False),
            (100, float("inf"), False),
            (100, -1, False),
        ]:
            with self.subTest(battery=battery, cost=cost):
                self.assertEqual(models.run_battery_fits(battery, cost), expected)

    def test_queue_delay_never_counts_as_observed_clear_time(self):
        self.assertEqual(models.run_vacancy_horizon(20, 30, 5, 10), 60)
        self.assertEqual(models.run_vacancy_horizon(20, 30, 90, 10), 120)
        self.assertEqual(models.run_vacancy_horizon(20.1, 0, 0, 10), 31)


class RemainingVacancyTests(unittest.TestCase):
    def forecast(
        self,
        elapsed,
        durations,
        *,
        horizon=30,
        fallback=True,
        minimum=6,
        start=None,
        wait=0,
    ):
        start = start or datetime(2026, 10, 5, 9, tzinfo=UTC)
        samples = [
            {"start": start - timedelta(days=7 * (index + 1)), "minutes": duration}
            for index, duration in enumerate(durations)
        ]
        now = (start.astimezone(UTC) + timedelta(minutes=elapsed)).astimezone(
            start.tzinfo
        )
        return models.forecast_vacancy(
            samples,
            now,
            start,
            horizon,
            80,
            minimum,
            fallback_enabled=fallback,
            fallback_minutes=wait,
        )

    def test_sixth_bad_sample_cannot_remove_a_stable_fallback(self):
        for count in (0, 5, 6, 100):
            result = self.forecast(180, [1] * count, horizon=55)
            self.assertTrue(result.allowed)
            self.assertEqual(result.decision_source, "stable_vacancy_fallback")
            self.assertEqual(result.confidence, 0)
            self.assertFalse(result.confidence_available)

    def test_conditioning_uses_remaining_time_and_surviving_denominator(self):
        initial = self.forecast(0, [10, 10, *([70] * 6)], fallback=False)
        later = self.forecast(11, [10, 10, *([70] * 6)], fallback=False)
        self.assertFalse(initial.allowed)
        self.assertEqual(initial.confidence, 0.75)
        self.assertTrue(later.allowed)
        self.assertEqual(later.surviving_samples, 6)
        self.assertEqual(later.successful_samples, 6)
        self.assertEqual(later.decision_source, "historical")
        # Surviving this long does not prove another full cleaning horizon fits.
        self.assertFalse(self.forecast(50, [70] * 6, fallback=False).allowed)

    def test_insufficient_survivors_and_disabled_or_longer_fallback(self):
        result = self.forecast(20, [10] * 20 + [100] * 5, fallback=False)
        self.assertFalse(result.allowed)
        self.assertFalse(result.confidence_available)
        self.assertEqual(result.surviving_samples, 5)
        self.assertFalse(self.forecast(500, [1] * 6, fallback=False).allowed)
        self.assertFalse(self.forecast(89.99, [], wait=90).allowed)
        self.assertTrue(self.forecast(90, [], wait=90).allowed)
        self.assertFalse(self.forecast(29.99, [], wait=1).allowed)
        self.assertTrue(self.forecast(30, [], wait=1).allowed)

    def test_comparable_cohort_stays_with_vacancy_start_across_boundaries(self):
        for start in (
            datetime(2026, 10, 5, 7, 50, tzinfo=UTC),
            datetime(2026, 10, 9, 23, 50, tzinfo=UTC),
        ):
            self.assertTrue(
                self.forecast(20, [100] * 6, start=start, fallback=False).allowed
            )

    def test_dst_uses_real_elapsed_time(self):
        spring = datetime(2026, 10, 4, 1, 50, tzinfo=ZoneInfo("Australia/Sydney"))
        result = self.forecast(20, [], start=spring)
        self.assertEqual(result.clear_minutes, 20)
        self.assertFalse(result.allowed)
        self.assertTrue(self.forecast(30, [], start=spring).allowed)
        autumn = datetime(2026, 4, 5, 2, 40, tzinfo=ZoneInfo("Australia/Sydney"))
        self.assertEqual(self.forecast(60, [], start=autumn).clear_minutes, 60)

    def test_invalid_or_open_samples_never_supply_confidence(self):
        start = datetime(2026, 10, 5, 9, tzinfo=UTC)
        samples = [
            {"start": start - timedelta(days=7), "minutes": value}
            for value in (
                True,
                "bad",
                float("nan"),
                float("inf"),
                1e300,
                10**1000,
                -1,
                {},
                0,
            )
        ]
        samples += [{"start": "bad", "minutes": 100}, {"start": start, "minutes": 100}]
        result = models.forecast_vacancy(samples, start, start, 30, 80, 6)
        self.assertEqual(result.comparable_samples, 0)
        self.assertFalse(result.allowed)
        self.assertFalse(models.forecast_vacancy([], start, None, 30, 80, 6).allowed)
        self.assertFalse(
            models.forecast_vacancy(
                [], start, start + timedelta(seconds=1), 30, 80, 6
            ).allowed
        )


class FaultRetryPolicyTests(unittest.TestCase):
    def test_only_prestart_preparation_faults_receive_bounded_retry(self) -> None:
        self.assertEqual(
            [models.fault_retry_delay(value) for value in (1, 2, 3, 4, 9)],
            [
                timedelta(minutes=2),
                timedelta(minutes=5),
                timedelta(minutes=15),
                timedelta(minutes=30),
                timedelta(minutes=30),
            ],
        )
        self.assertTrue(
            models.fault_can_retry(
                models.FaultCode.PROFILE_APPLY_FAILED,
                native_command_may_have_started=False,
                outcome_uncertain=False,
            )
        )
        for code in (
            models.FaultCode.AREA_MAPPING_STALE,
            models.FaultCode.PROFILE_OPTION_UNSUPPORTED,
            models.FaultCode.NATIVE_DISPATCH_FAILED,
            models.FaultCode.START_OUTCOME_UNCERTAIN,
        ):
            self.assertFalse(
                models.fault_can_retry(
                    code,
                    native_command_may_have_started=False,
                    outcome_uncertain=False,
                )
            )
        self.assertFalse(
            models.fault_can_retry(
                models.FaultCode.PROFILE_APPLY_FAILED,
                native_command_may_have_started=True,
                outcome_uncertain=True,
            )
        )


class AdjacencyPolicyTests(unittest.TestCase):
    def decision(self, *, area="hall", mode="night_only", now=None, occupancy=None):
        return models.resolve_adjacency(
            area,
            models.AdjacencyMode(mode),
            now or datetime(2026, 9, 8, 23, tzinfo=UTC),
            "23:00",
            "09:00",
            (
                ("bedroom", "hall"),
                ("hall", "living"),
                ("hall", "missing"),
                ("hall", "upstairs"),
                ("hall", "hall"),
            ),
            {
                "bedroom": "ground",
                "hall": "ground",
                "living": "ground",
                "upstairs": "upper",
            },
            occupancy
            or {"bedroom": "occupied", "hall": "unoccupied", "living": "unoccupied"},
        )

    def test_direct_two_way_links_do_not_propagate_restrictions(self):
        hall = self.decision()
        self.assertEqual(hall.neighbor_area_ids, ("bedroom", "living"))
        self.assertEqual(
            hall.blockers, (models.AdjacencyBlocker("bedroom", "occupied"),)
        )
        self.assertFalse(self.decision(area="living").blocked)
        self.assertTrue(
            self.decision(area="bedroom", occupancy={"hall": "occupied"}).blocked
        )
        self.assertEqual(self.decision(area="missing").neighbor_area_ids, ())

    def test_modes_and_half_open_night_boundaries(self):
        for hour, minute, night in (
            (22, 59, False),
            (23, 0, True),
            (0, 0, True),
            (8, 59, True),
            (9, 0, False),
            (12, 0, False),
        ):
            for mode in ("off", "night_only", "always"):
                with self.subTest(hour=hour, minute=minute, mode=mode):
                    result = self.decision(
                        mode=mode, now=datetime(2026, 9, 8, hour, minute, tzinfo=UTC)
                    )
                    self.assertEqual(
                        result.blocked,
                        mode == "always" or (mode == "night_only" and night),
                    )

    def test_unknown_missing_and_multiple_neighbours_fail_closed(self):
        for state in ("unresolved", "unknown", "unavailable"):
            result = self.decision(occupancy={"bedroom": state})
            self.assertEqual(
                result.blockers,
                (
                    models.AdjacencyBlocker("bedroom", "unresolved"),
                    models.AdjacencyBlocker("living", "unresolved"),
                ),
            )
        result = self.decision(
            occupancy={"bedroom": "unoccupied", "living": "unoccupied"}
        )
        self.assertFalse(result.blocked)

    def test_sensor_resolution_remains_the_single_occupancy_authority(self):
        for radars, fallbacks, blocked in (
            ([], [], False),
            (["unavailable"], ["off"], False),
            (["on"], ["off"], True),
            (["unavailable"], [], True),
            ([], ["on"], True),
            (["off"], ["on"], False),
        ):
            resolved = models.resolve_occupancy(radars, fallbacks)
            self.assertEqual(
                self.decision(
                    occupancy={"bedroom": resolved.state, "living": "unoccupied"}
                ).blocked,
                blocked,
            )

    def test_clear_neighbor_remains_blocked_until_its_vacancy_forecast_allows(self):
        waiting = models.Forecast(
            False,
            0.0,
            "waiting for 30 clear minutes",
            required_minutes=30,
            clear_minutes=0.35,
        )
        result = models.resolve_adjacency(
            "hall",
            models.AdjacencyMode.ALWAYS,
            datetime(2026, 9, 8, 23, tzinfo=UTC),
            "23:00",
            "09:00",
            (("bedroom", "hall"),),
            {"bedroom": "ground", "hall": "ground"},
            {"bedroom": "unoccupied"},
            {"bedroom": waiting},
        )
        self.assertEqual(
            result.blockers,
            (models.AdjacencyBlocker("bedroom", "unoccupied", waiting),),
        )
        self.assertFalse(
            models.resolve_adjacency(
                "hall",
                models.AdjacencyMode.ALWAYS,
                datetime(2026, 9, 8, 23, tzinfo=UTC),
                "23:00",
                "09:00",
                (("bedroom", "hall"),),
                {"bedroom": "ground", "hall": "ground"},
                {"bedroom": "unoccupied"},
                {"bedroom": models.Forecast(True, 1.0, "forecast safe")},
            ).blocked
        )

    def test_night_boundary_uses_local_time_and_daylight_saving_transitions(self):
        tz = ZoneInfo("Australia/Sydney")
        self.assertEqual(
            models.next_daily_window_boundary(
                datetime(2026, 10, 3, 23, tzinfo=tz), "23:00", "09:00"
            ),
            datetime(2026, 10, 3, 22, tzinfo=UTC),
        )
        self.assertEqual(
            models.next_daily_window_boundary(
                datetime(2026, 9, 8, 9, tzinfo=tz), "23:00", "09:00"
            ),
            datetime(2026, 9, 8, 13, tzinfo=UTC),
        )
        # The clock jump itself closes an interval whose endpoint is nonexistent.
        self.assertEqual(
            models.next_daily_window_boundary(
                datetime(2026, 10, 4, 1, tzinfo=tz), "01:00", "02:30"
            ),
            datetime(2026, 10, 3, 16, tzinfo=UTC),
        )
        # Repeated wall times close at the first occurrence and reopen on rollback.
        self.assertEqual(
            models.next_daily_window_boundary(
                datetime(2026, 4, 5, 2, 45, fold=0, tzinfo=tz), "02:00", "02:30"
            ),
            datetime(2026, 4, 4, 16, tzinfo=UTC),
        )
        self.assertIsNone(
            models.next_daily_window_boundary(datetime(2026, 9, 8), "23:00", "09:00")
        )
        for start, end in (("23:00", "23:00"), ("invalid", "09:00")):
            self.assertIsNone(
                models.next_daily_window_boundary(
                    datetime(2026, 9, 8, tzinfo=UTC), start, end
                )
            )


@dataclass
class ProfileSettings:
    """Small typed policy used to exercise domain profile decisions."""

    enabled: bool = True
    desired_window_start: str | None = None
    desired_window_end: str | None = None
    profile_custom: bool = False
    cleaning_program: str | None = None
    vacuum_pass_count: int | None = None
    mop_pass_count: int | None = None
    fan_speed: str | None = None
    mode: str | None = None
    mop_mode: str | None = None
    mop_intensity: str | None = None
    cleaning_depth: str | None = None
    direct_custom_mop_migrated: bool = False


def settings(**values: object) -> ProfileSettings:
    return ProfileSettings(**values)


class NextCleanTimestampTests(unittest.TestCase):
    def test_stable_overdue_and_future_window_times(self) -> None:
        due = datetime(2026, 9, 8, 7, tzinfo=UTC)
        for hour, expected_day, expected_hour in (
            (6, 8, 8),
            (9, 8, 8),
            (16, 8, 8),
            (18, 9, 8),
            (23, 9, 8),
        ):
            now = due.replace(hour=hour)
            timestamp, boundary = models.next_clean_schedule(due, now, "08:00", "18:00")
            self.assertEqual(
                timestamp, due.replace(day=expected_day, hour=expected_hour)
            )
            self.assertEqual(boundary, due.replace(day=expected_day, hour=18))
        due = due.replace(hour=12, minute=30)
        self.assertEqual(
            models.next_clean_schedule(due, due.replace(hour=15), "08:00", "18:00")[0],
            due,
        )
        self.assertEqual(
            models.next_clean_schedule(due.replace(hour=23), due, "08:00", "18:00")[0],
            due.replace(day=9, hour=8, minute=0),
        )

    def test_disabled_missing_naive_and_bypassed_windows(self) -> None:
        due = datetime(2026, 9, 8, tzinfo=UTC)
        for options in ({"enabled": False}, {"active": True}):
            self.assertEqual(
                models.next_clean_schedule(due, due, "08:00", "18:00", **options),
                (None, None),
            )
        for value in (None, due.replace(tzinfo=None)):
            self.assertEqual(
                models.next_clean_schedule(value, due, "08:00", "18:00"), (None, None)
            )
        self.assertEqual(
            models.next_clean_schedule(due, due.replace(tzinfo=None), "08:00", "18:00"),
            (None, None),
        )
        for start, end in (("bad", "18:00"), ("08:00", "bad"), ("08:00", "08:00")):
            self.assertEqual(
                models.next_clean_schedule(due, due, start, end), (None, None)
            )
            self.assertEqual(
                models.next_clean_schedule(due, due, start, end, bypass_window=True),
                (due, None),
            )

    def test_overnight_window_retains_previous_evening_opening(self) -> None:
        now = datetime(2026, 9, 8, 2, tzinfo=UTC)
        due = now - timedelta(days=2)
        self.assertEqual(
            models.next_clean_schedule(due, now, "22:00", "06:00"),
            (now.replace(day=7, hour=22), now.replace(hour=6)),
        )
        self.assertEqual(
            models.next_clean_schedule(due, now.replace(hour=6), "22:00", "06:00")[0],
            now.replace(hour=22),
        )

    def test_dst_gap_fold_and_overnight_windows_match_wall_time_policy(self) -> None:
        zone = ZoneInfo("Australia/Sydney")
        for date in ((2026, 10, 4), (2026, 4, 5)):
            anchor = datetime(*date, tzinfo=zone).astimezone(UTC)
            for start, end in (
                ("02:30", "04:00"),
                ("01:00", "02:30"),
                ("02:15", "02:45"),
                ("22:00", "06:00"),
                ("08:00", "18:00"),
            ):
                for minutes in range(0, 300, 30):
                    now = (anchor + timedelta(minutes=minutes)).astimezone(zone)
                    for due in (
                        anchor - timedelta(days=1),
                        anchor + timedelta(hours=3),
                    ):
                        with self.subTest(
                            date=date, start=start, end=end, now=now, due=due
                        ):
                            timestamp, boundary = models.next_clean_schedule(
                                due, now, start, end
                            )
                            self.assertIsNotNone(timestamp)
                            self.assertGreater(boundary, max(due, now.astimezone(UTC)))
                            self.assertTrue(
                                models.in_daytime_window(
                                    timestamp.astimezone(zone), start, end
                                )
                            )
                            self.assertFalse(
                                models.in_daytime_window(
                                    boundary.astimezone(zone), start, end
                                )
                            )
                            reference = max(due, now.astimezone(UTC))
                            if models.in_daytime_window(
                                reference.astimezone(zone), start, end
                            ):
                                opening = reference
                                while models.in_daytime_window(
                                    (opening - timedelta(minutes=1)).astimezone(zone),
                                    start,
                                    end,
                                ):
                                    opening -= timedelta(minutes=1)
                                self.assertEqual(timestamp, max(due, opening))
                            else:
                                opening = reference
                                while not models.in_daytime_window(
                                    opening.astimezone(zone), start, end
                                ):
                                    opening += timedelta(minutes=1)
                                self.assertEqual(timestamp, opening)

    def test_persisted_occurrence_and_manual_deferral_contract(self) -> None:
        due = datetime(2026, 9, 8, tzinfo=UTC)
        future = due + timedelta(days=1)
        self.assertEqual(models.effective_scheduled_due(future, due, None), due)
        self.assertEqual(models.effective_scheduled_due(future, due, future), future)
        self.assertEqual(
            models.effective_scheduled_due(future, due, future, manual_request=True),
            due,
        )
        self.assertEqual(models.effective_scheduled_due(future, None, due), future)
        self.assertIsNone(models.effective_scheduled_due(None, None, None))


class OccupancyTests(unittest.TestCase):
    def test_complete_radar_set_is_preferred(self) -> None:
        result = models.resolve_occupancy(["off", "off"], ["on"])
        self.assertEqual(result.state, "unoccupied")
        self.assertEqual(result.source, "radars")

    def test_available_radar_on_blocks_even_with_fallback_clear(self) -> None:
        result = models.resolve_occupancy(["on", "unavailable"], ["off"])
        self.assertEqual(result.state, "occupied")
        self.assertEqual(result.source, "radars")

    def test_incomplete_radar_uses_complete_clear_fallback(self) -> None:
        result = models.resolve_occupancy(["off", "unavailable"], ["off"])
        self.assertEqual(result.state, "unoccupied")
        self.assertEqual(result.source, "motion_fallback")

    def test_unconfigured_room_is_eligible(self) -> None:
        result = models.resolve_occupancy([], [])
        self.assertEqual(result.state, "unoccupied")
        self.assertEqual(result.source, "no_sensor")


class FloorPlanModelTests(unittest.TestCase):
    def test_floor_plan_edges_are_sorted_and_reject_self_links(self) -> None:
        self.assertEqual(
            models.normalize_floor_plan_edge("kitchen", "hall"),
            ("hall", "kitchen"),
        )
        with self.assertRaises(ValueError):
            models.normalize_floor_plan_edge("study", "study")

    def test_floor_plan_values_are_bounded_integers(self) -> None:
        self.assertEqual(models.floor_plan_integer(4, "x", 0, 10), 4)
        for value in (True, 1.5, -1, 11):
            with self.subTest(value=value), self.assertRaises(ValueError):
                models.floor_plan_integer(value, "x", 0, 10)


class CadenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 8, 7, 12, 0)

    def test_manual_clean_defers_only_near_due_work(self) -> None:
        self.assertEqual(
            models.manual_deferral(self.now, self.now + timedelta(hours=23)),
            self.now + timedelta(days=1),
        )
        self.assertIsNone(
            models.manual_deferral(self.now, self.now + timedelta(hours=25))
        )

    def test_only_scheduler_mops_can_revalidate_eligible_water_shortage(self) -> None:
        eligible = models.WaterReadiness(
            "sensor_blocked",
            "water_unavailable",
            authoritative=True,
            revalidation_eligible=True,
        )
        blocked = models.WaterReadiness(
            "sensor_blocked", "water_unavailable", authoritative=True
        )
        self.assertTrue(
            models.scheduled_mop_revalidation_allowed("scheduler", "mop", eligible)
        )
        self.assertFalse(
            models.scheduled_mop_revalidation_allowed(
                "manual_dashboard", "mop", eligible
            )
        )
        self.assertFalse(
            models.scheduled_mop_revalidation_allowed("scheduler", "vacuum", eligible)
        )
        self.assertFalse(
            models.scheduled_mop_revalidation_allowed("scheduler", "mop", blocked)
        )

    def test_manual_clean_accepts_only_a_docked_robot(self) -> None:
        self.assertTrue(models.manual_clean_robot_is_docked("docked"))
        self.assertFalse(models.manual_clean_robot_is_docked("idle"))
        self.assertFalse(models.manual_clean_robot_is_docked("cleaning"))
        self.assertFalse(models.manual_clean_robot_is_docked(None))

    def test_startup_settle_blocks_dispatch_only_until_its_deadline(self) -> None:
        settle_until = self.now + timedelta(minutes=1)

        self.assertFalse(models.startup_dispatch_allowed(self.now, settle_until))
        self.assertTrue(models.startup_dispatch_allowed(settle_until, settle_until))
        self.assertTrue(models.startup_dispatch_allowed(self.now, None))

    def test_docked_robot_can_acknowledge_a_halt_without_dispatch_readiness(
        self,
    ) -> None:
        result = models.scheduler_halt_recheck_result("docked")
        self.assertTrue(result.cleared)
        self.assertEqual(result.reason, "cleared_docked")

    def test_cleaning_robot_can_acknowledge_a_halt_without_room_attribution(
        self,
    ) -> None:
        result = models.scheduler_halt_recheck_result("cleaning")
        self.assertTrue(result.cleared)
        self.assertEqual(result.reason, "cleared_cleaning")

    def test_halt_recheck_explains_unavailable_or_unsafe_robot_state(self) -> None:
        unavailable = models.scheduler_halt_recheck_result("unavailable")
        self.assertFalse(unavailable.cleared)
        self.assertEqual(unavailable.reason, "robot_state_unavailable")

        returning = models.scheduler_halt_recheck_result("returning")
        self.assertFalse(returning.cleared)
        self.assertEqual(returning.reason, "robot_not_docked_or_cleaning")

    def test_hold_reset_requires_clear_error_and_stable_terminal_dock(self) -> None:
        clear = models.RobotErrorObservation("clear")
        ready = models.robot_hold_recheck_result(
            "docked",
            clear,
            terminal_ready=True,
            dock_stable=True,
            startup_settling=False,
        )
        self.assertTrue(ready.cleared)
        self.assertEqual(ready.reason, "cleared_docked")

        cases = (
            (
                models.RobotErrorObservation("error"),
                True,
                True,
                False,
                "robot_error_present",
            ),
            (
                models.RobotErrorObservation("unknown"),
                True,
                True,
                False,
                "robot_error_unavailable",
            ),
            (clear, False, True, False, "robot_servicing"),
            (clear, True, False, False, "robot_state_not_stable"),
            (clear, True, True, True, "startup_settling"),
        )
        for error, terminal, stable, settling, reason in cases:
            with self.subTest(reason=reason):
                result = models.robot_hold_recheck_result(
                    "docked",
                    error,
                    terminal_ready=terminal,
                    dock_stable=stable,
                    startup_settling=settling,
                )
                self.assertFalse(result.cleared)
                self.assertEqual(result.reason, reason)

    def test_error_hold_reason_names_what_still_blocks_release(self) -> None:
        error = "scheduler held after robot error"
        dock = "scheduler held until robot is docked and charging"
        confirming = "scheduler held while confirming robot dock"
        for reason, state, expected in (
            ("robot_error_present", "error", error),
            ("robot_error_present", "docked", error),
            ("robot_error_unavailable", "docked", error),
            # A robot without an error sensor reports its fault only as a state.
            ("robot_not_docked_or_cleaning", "error", error),
            ("robot_not_docked_or_cleaning", "idle", dock),
            ("robot_not_docked_or_cleaning", "returning", dock),
            ("robot_servicing", "docked", dock),
            (
                "robot_state_unavailable",
                "unavailable",
                "scheduler held while robot is unavailable",
            ),
            ("robot_state_not_stable", "docked", confirming),
            ("startup_settling", "docked", confirming),
            ("cleared_docked", "docked", confirming),
        ):
            with self.subTest(reason=reason, state=state):
                self.assertEqual(
                    models.robot_error_hold_reason(
                        models.SchedulerHaltRecheckResult(False, reason, state)
                    ),
                    expected,
                )

    def test_observed_cleaning_can_release_a_hold_without_dispatch_gates(self) -> None:
        result = models.robot_hold_recheck_result(
            "cleaning",
            models.RobotErrorObservation("unsupported"),
            terminal_ready=False,
            dock_stable=False,
            startup_settling=True,
        )
        self.assertTrue(result.cleared)
        self.assertEqual(result.reason, "cleared_cleaning")

    def test_return_to_dock_is_available_until_the_robot_is_docked(self) -> None:
        self.assertTrue(models.can_request_return_to_dock("cleaning"))
        self.assertTrue(models.can_request_return_to_dock("paused"))
        self.assertFalse(models.can_request_return_to_dock("docked"))
        self.assertFalse(models.can_request_return_to_dock("unavailable"))
        self.assertFalse(models.can_request_return_to_dock(None))

    def test_map_recovery_hold_requires_explicit_verification(self) -> None:
        self.assertTrue(models.map_recovery_hold_is_manual("map_recovery_pending"))
        self.assertFalse(models.map_recovery_hold_is_manual("paused"))
        self.assertFalse(models.map_recovery_hold_is_manual(None))

    def test_room_pass_override_never_downgrades_an_unsupported_request(self) -> None:
        self.assertEqual(models.resolve_pass_count(None, False, {1, 2}), 1)
        self.assertEqual(models.resolve_pass_count(None, True, {1, 2}), 2)
        self.assertEqual(models.resolve_pass_count(1, True, {1, 2}), 1)
        self.assertEqual(models.resolve_pass_count(2, False, {1, 2}), 2)
        self.assertIsNone(models.resolve_pass_count(2, True, {1}))

    def test_cleaning_programs_expand_into_ordered_physical_stages(self) -> None:
        self.assertEqual(models.expand_cleaning_program("vacuum_only"), ("vacuum",))
        self.assertEqual(models.expand_cleaning_program("mop_only"), ("mop",))
        self.assertEqual(
            models.expand_cleaning_program("vacuum_then_mop"), ("vacuum", "mop")
        )
        self.assertEqual(
            models.expand_cleaning_program("mop_then_vacuum"), ("mop", "vacuum")
        )

    def test_vacuum_and_mop_passes_resolve_independently(self) -> None:
        capabilities = models.AdapterCapabilities(
            adapter_id="test",
            schema_version=2,
            portable_area_clean=True,
            supported_pass_counts=frozenset({1, 2}),
            supported_operations=frozenset({"vacuum", "mop"}),
            vacuum_pass_counts=frozenset({1, 2}),
            mop_pass_counts=frozenset({1, 2}),
        )
        self.assertEqual(
            models.stage_pass_count("vacuum", None, None, True, False, capabilities), 2
        )
        self.assertEqual(
            models.stage_pass_count("mop", None, None, True, False, capabilities), 1
        )

    def test_operation_specific_native_passes_do_not_inherit_to_mopping(self) -> None:
        capabilities = models.AdapterCapabilities(
            adapter_id="q10",
            schema_version=4,
            portable_area_clean=True,
            supported_pass_counts=frozenset({1, 2}),
            native_area_pass_counts=frozenset({2}),
            supported_operations=frozenset({"vacuum", "mop"}),
            vacuum_pass_counts=frozenset({1, 2}),
            mop_pass_counts=frozenset({1}),
            native_vacuum_pass_counts=frozenset({2}),
            native_mop_pass_counts=frozenset(),
        )
        self.assertEqual(capabilities.native_pass_counts_for("vacuum"), frozenset({2}))
        self.assertEqual(capabilities.native_pass_counts_for("mop"), frozenset())

    def test_due_at_honours_later_manual_deferral(self) -> None:
        result = models.due_at(
            self.now - timedelta(hours=100),
            84,
            self.now + timedelta(hours=10),
            self.now,
        )
        self.assertEqual(result, self.now + timedelta(hours=10))

    def test_due_at_ignores_a_deferral_beyond_the_cleaning_cadence(self) -> None:
        last_cleaned = self.now - timedelta(hours=1)
        result = models.due_at(
            last_cleaned,
            48,
            self.now + timedelta(days=5),
            self.now,
        )
        self.assertEqual(result, last_cleaned + timedelta(hours=48))

    def test_hidden_initial_baseline_is_used_only_without_a_real_completion(
        self,
    ) -> None:
        baseline = self.now - timedelta(hours=2)
        completed = self.now - timedelta(hours=1)
        self.assertEqual(
            models.effective_cadence_anchor(None, baseline),
            baseline,
        )
        self.assertEqual(
            models.effective_cadence_anchor(completed, baseline),
            completed,
        )

    def test_last_cleaned_display_keeps_sub_48_hour_ages_precise(self) -> None:
        self.assertEqual(
            models.format_last_cleaned_age(
                self.now - timedelta(hours=47, minutes=59), self.now
            ),
            "47 hours ago",
        )
        self.assertEqual(
            models.format_last_cleaned_age(self.now - timedelta(hours=48), self.now),
            "2 days ago",
        )
        self.assertEqual(models.format_last_cleaned_age(None, self.now), "unknown")

    def test_time_until_uses_only_the_largest_whole_unit(self) -> None:
        self.assertEqual(
            models.format_time_until(
                self.now + timedelta(days=1, hours=2, minutes=3, seconds=1), self.now
            ),
            "in 1 day",
        )
        self.assertEqual(
            models.format_time_until(
                self.now + timedelta(hours=2, minutes=59), self.now
            ),
            "in 2 hours",
        )
        self.assertEqual(
            models.format_time_until(self.now + timedelta(seconds=1), self.now),
            "in 1 minute",
        )

    def test_conservative_forecast_waits_for_clear_duration(self) -> None:
        result = models.forecast_vacancy(
            [], self.now, self.now - timedelta(minutes=20), 30, 80, 6
        )
        self.assertFalse(result.allowed)
        self.assertIn("waiting for 30 clear minutes", result.reason)
        self.assertEqual(result.decision_source, "insufficient_history")
        self.assertEqual(result.required_minutes, 30)
        self.assertEqual(result.comparable_samples, 0)
        result = models.forecast_vacancy(
            [], self.now, self.now - timedelta(minutes=30), 30, 80, 6
        )
        self.assertTrue(result.allowed)

    def test_daily_window_is_half_open(self) -> None:
        self.assertTrue(models.in_daytime_window(self.now, "09:00", "20:00"))
        self.assertFalse(
            models.in_daytime_window(self.now.replace(hour=20), "09:00", "20:00")
        )

    def test_night_window_can_cross_midnight(self) -> None:
        self.assertTrue(
            models.in_daytime_window(self.now.replace(hour=2), "22:00", "05:00")
        )
        self.assertFalse(
            models.in_daytime_window(self.now.replace(hour=12), "22:00", "05:00")
        )

    def test_next_window_start_uses_today_before_the_window_and_tomorrow_after_it(
        self,
    ) -> None:
        self.assertEqual(
            models.next_window_start(self.now.replace(hour=0, minute=30), "01:00"),
            self.now.replace(hour=1, minute=0),
        )
        self.assertEqual(
            models.next_window_start(self.now, "01:00"),
            self.now.replace(hour=1, minute=0) + timedelta(days=1),
        )

    def test_desired_window_defers_default_rooms_but_allows_the_room_override(
        self,
    ) -> None:
        daytime = self.now.replace(hour=12)
        after_hours = self.now.replace(hour=21)
        self.assertTrue(models.desired_window_allows(False, daytime, "09:00", "20:00"))
        self.assertFalse(
            models.desired_window_allows(False, after_hours, "09:00", "20:00")
        )
        self.assertTrue(
            models.desired_window_allows(True, after_hours, "09:00", "20:00")
        )

    def test_simple_cleaning_periods_translate_to_the_existing_room_settings(
        self,
    ) -> None:
        self.assertEqual(
            models.room_cleaning_period_update("Default"),
            {
                "enabled": True,
                "desired_window_start": None,
                "desired_window_end": None,
            },
        )
        self.assertEqual(models.room_cleaning_period_update("Off"), {"enabled": False})
        self.assertEqual(
            models.room_cleaning_period_update("Night"),
            {
                "enabled": True,
                "desired_window_start": "00:00",
                "desired_window_end": "06:00",
            },
        )
        self.assertEqual(
            models.room_cleaning_period_update("Morning"),
            {
                "enabled": True,
                "desired_window_start": "06:00",
                "desired_window_end": "12:00",
            },
        )
        self.assertEqual(
            models.room_cleaning_period_update("Afternoon"),
            {
                "enabled": True,
                "desired_window_start": "12:00",
                "desired_window_end": "18:00",
            },
        )
        self.assertEqual(
            models.room_cleaning_period_update("Evening"),
            {
                "enabled": True,
                "desired_window_start": "18:00",
                "desired_window_end": "00:00",
            },
        )
        self.assertEqual(
            models.room_cleaning_period_update("Custom"),
            {
                "enabled": True,
                "desired_window_start": "09:00",
                "desired_window_end": "20:00",
            },
        )

    def test_simple_cleaning_period_is_derived_without_changing_inherited_windows(
        self,
    ) -> None:
        self.assertEqual(models.room_cleaning_period(settings(enabled=False)), "Off")
        self.assertEqual(
            models.room_cleaning_period(
                settings(
                    enabled=True,
                    desired_window_start=None,
                    desired_window_end=None,
                )
            ),
            "Default",
        )
        self.assertEqual(
            models.room_cleaning_period(
                settings(
                    enabled=True,
                    desired_window_start="00:00",
                    desired_window_end="06:00",
                )
            ),
            "Night",
        )
        self.assertEqual(
            models.room_cleaning_period(
                settings(
                    enabled=True,
                    desired_window_start="09:15",
                    desired_window_end="20:00",
                )
            ),
            "Custom",
        )

    def test_room_profile_mode_keeps_or_clears_every_room_override(self) -> None:
        inherited = settings()
        self.assertEqual(models.room_cleaning_profile(inherited), "Robot default")
        self.assertEqual(
            models.room_cleaning_profile_update("Custom"), {"profile_custom": True}
        )
        custom_with_inheritance = settings(profile_custom=True)
        self.assertEqual(
            models.room_cleaning_profile(custom_with_inheritance), "Custom"
        )
        legacy_override = settings(fan_speed="max")
        self.assertEqual(models.room_cleaning_profile(legacy_override), "Custom")
        self.assertEqual(
            models.room_cleaning_profile_update("Robot default"),
            {
                "profile_custom": False,
                "pass_count": None,
                **{key: None for key in models.ROOM_PROFILE_OVERRIDE_KEYS},
            },
        )

    def test_unresolved_occupancy_requires_desired_window_for_normal_rooms(
        self,
    ) -> None:
        desired_window = self.now.replace(hour=12)
        self.assertTrue(
            models.unresolved_occupancy_allowed(
                "unresolved", desired_window, "09:00", "20:00"
            )
        )
        self.assertFalse(
            models.unresolved_occupancy_allowed(
                "unresolved", desired_window.replace(hour=21), "09:00", "20:00"
            )
        )
        self.assertFalse(
            models.unresolved_occupancy_allowed(
                "occupied", desired_window, "09:00", "20:00"
            )
        )

    def test_unresolved_window_boundaries_and_overnight_policy(self) -> None:
        for start, end, hour, minute, expected in (
            ("09:00", "20:00", 8, 59, False),
            ("09:00", "20:00", 9, 0, True),
            ("09:00", "20:00", 19, 59, True),
            ("09:00", "20:00", 20, 0, False),
            ("22:00", "06:00", 23, 0, True),
            ("22:00", "06:00", 5, 59, True),
            ("22:00", "06:00", 6, 0, False),
        ):
            with self.subTest(start=start, end=end, hour=hour, minute=minute):
                now = self.now.replace(hour=hour, minute=minute)
                self.assertEqual(
                    models.unresolved_occupancy_allowed("unresolved", now, start, end),
                    expected,
                )
                for occupancy in ("occupied", "unknown", "unavailable"):
                    self.assertFalse(
                        models.unresolved_occupancy_allowed(occupancy, now, start, end)
                    )

    def test_room_window_bounds_inherit_independently(self) -> None:
        inherited = models.resolve_daily_window(None, None, "09:00", "20:00")
        partial = models.resolve_daily_window("10:15", None, "09:00", "20:00")

        self.assertEqual((inherited.start, inherited.end), ("09:00", "20:00"))
        self.assertTrue(inherited.start_inherited)
        self.assertTrue(inherited.end_inherited)
        self.assertEqual((partial.start, partial.end), ("10:15", "20:00"))
        self.assertFalse(partial.start_inherited)
        self.assertTrue(partial.end_inherited)

    def test_daily_window_validation_rejects_malformed_times_and_equal_bounds(
        self,
    ) -> None:
        for value in ("9:00", "24:00", "09:60", "09:00:00", None):
            self.assertFalse(models.is_valid_daily_time(value))
        with self.assertRaises(ValueError):
            models.resolve_daily_window("9:00", None, "09:00", "20:00")
        self.assertFalse(
            models.resolve_daily_window("09:00", "09:00", "08:00", "20:00").valid
        )

    def test_daily_window_boundaries_are_half_open_for_day_and_overnight_ranges(
        self,
    ) -> None:
        self.assertTrue(
            models.in_daytime_window(self.now.replace(hour=9), "09:00", "20:00")
        )
        self.assertFalse(
            models.in_daytime_window(self.now.replace(hour=20), "09:00", "20:00")
        )
        self.assertTrue(
            models.in_daytime_window(self.now.replace(hour=22), "22:00", "05:00")
        )
        self.assertTrue(
            models.in_daytime_window(
                self.now.replace(hour=4, minute=59), "22:00", "05:00"
            )
        )
        self.assertFalse(
            models.in_daytime_window(self.now.replace(hour=5), "22:00", "05:00")
        )

    def test_next_usable_window_start_is_now_inside_and_next_boundary_outside(
        self,
    ) -> None:
        inside = self.now.replace(hour=10, minute=30)
        outside = self.now.replace(hour=21, minute=30)
        self.assertEqual(
            models.next_usable_window_start(inside, "09:00", "20:00"),
            inside,
        )
        self.assertEqual(
            models.next_usable_window_start(outside, "09:00", "20:00"),
            self.now.replace(hour=9, minute=0) + timedelta(days=1),
        )

    def test_two_rooms_can_have_different_candidate_windows(self) -> None:
        now = self.now.replace(hour=10)
        morning = models.resolve_daily_window("09:00", "11:00", "01:00", "05:00")
        afternoon = models.resolve_daily_window("14:00", "16:00", "01:00", "05:00")

        self.assertTrue(
            models.desired_window_allows(False, now, morning.start, morning.end)
        )
        self.assertFalse(
            models.desired_window_allows(False, now, afternoon.start, afternoon.end)
        )

    def test_due_mopping_is_selected_when_the_room_program_supports_it(self) -> None:
        mop_due = self.now - timedelta(hours=1)
        vacuum_due = self.now + timedelta(hours=4)
        self.assertEqual(
            models.select_operation(vacuum_due, mop_due, True, self.now),
            ("mop", mop_due),
        )

    def test_learned_duration_keeps_the_user_prior_until_samples_are_sufficient(
        self,
    ) -> None:
        self.assertEqual(models.learned_duration_minutes([12, 14], 30), (30, 2))

    def test_learned_duration_uses_a_conservative_outlier_resistant_percentile(
        self,
    ) -> None:
        duration, samples = models.learned_duration_minutes([20, 22, 24, 180], 30)
        self.assertEqual(duration, 24)
        self.assertEqual(samples, 3)

    def test_duration_estimate_keeps_typical_and_safe_values_distinct(self) -> None:
        estimate = models.learned_duration_estimate([20, 22, 24, 180], 30)
        self.assertEqual(estimate.typical_minutes, 22)
        self.assertEqual(estimate.safe_minutes, 24)
        self.assertEqual(estimate.sample_count, 3)
        self.assertTrue(estimate.learned)

    def test_terminal_status_and_dock_deadline_require_explicit_evidence(self) -> None:
        self.assertTrue(
            models.detailed_status_confirms_completion(
                "charging",
                required=True,
                terminal_states=frozenset({"charging", "charging_complete"}),
            )
        )
        self.assertFalse(
            models.detailed_status_confirms_completion(
                "emptying_the_bin",
                required=True,
                terminal_states=frozenset({"charging", "charging_complete"}),
            )
        )
        docked = self.now
        self.assertEqual(
            models.dock_completion_deadline(
                docked + timedelta(minutes=8), docked, timedelta(minutes=5)
            ),
            docked + timedelta(minutes=8),
        )
        self.assertEqual(
            models.dock_completion_deadline(
                docked - timedelta(minutes=1), docked, timedelta(minutes=5)
            ),
            docked + timedelta(minutes=5),
        )

    def test_elapsed_duration_includes_servicing_but_excludes_holds(self) -> None:
        started = self.now
        finished = started + timedelta(minutes=31)
        self.assertEqual(
            models.elapsed_total_duration_minutes(started, finished, 4), 27
        )

    def test_zero_native_clean_duration_fails_only_an_attributed_clean(self) -> None:
        for source in ("scheduler", "manual_dashboard", "manual_home_assistant"):
            self.assertTrue(
                models.managed_clean_duration_failed(source, "robot_timer", 0)
            )
        self.assertTrue(
            models.managed_clean_duration_failed("scheduler", "robot_timer", -1)
        )
        self.assertFalse(
            models.managed_clean_duration_failed("scheduler", "robot_timer", 0.5)
        )
        self.assertFalse(
            models.managed_clean_duration_failed("scheduler", "state_transition", 0)
        )
        self.assertFalse(
            models.managed_clean_duration_failed("scheduler", "robot_timer", None)
        )
        self.assertFalse(
            models.managed_clean_duration_failed("native_app", "robot_timer", 0)
        )
        self.assertFalse(
            models.managed_clean_duration_failed(
                "scheduler", "elapsed_total_v2", None, 0, True
            )
        )

    def test_native_timer_observations_require_finite_progress_after_baseline(
        self,
    ) -> None:
        self.assertEqual(models.cleaning_timer_minutes("90", "seconds"), 1.5)
        self.assertEqual(models.cleaning_timer_minutes("0.5", "hours"), 30)
        for value in ("unknown", "nan", "inf", "-1"):
            self.assertIsNone(models.cleaning_timer_minutes(value))
        self.assertFalse(models.native_timer_progress_observed(None, 1))
        self.assertFalse(models.native_timer_progress_observed(0, 0))
        self.assertTrue(models.native_timer_progress_observed(0, 0.05))


class CleaningProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.capabilities = models.AdapterCapabilities(
            adapter_id="roborock",
            schema_version=2,
            portable_area_clean=True,
            supported_pass_counts=frozenset({1, 2}),
            supported_operations=frozenset({"vacuum", "mop"}),
            fan_speed_options=("quiet", "max"),
            mode_options=("vacuum", "mop"),
            mop_mode_options=("standard", "deep"),
            mop_intensity_options=("low", "high"),
            cleaning_depth_options=("fast", "daily", "fine"),
            native_vacuum_pass_counts=frozenset({2}),
        )

    def test_room_values_replace_robot_defaults_and_are_exact(self) -> None:
        resolved = models.resolve_cleaning_profile(
            "mop",
            settings(fan_speed="max", mop_mode="deep"),
            settings(
                fan_speed="quiet",
                mode="vacuum",
                mop_mode="standard",
                mop_intensity="high",
            ),
            self.capabilities,
        )

        self.assertEqual(
            resolved.to_mapping(),
            {
                "operation": "mop",
                "fan_speed": "max",
                "mode": "mop",
                "mop_mode": "deep",
                "mop_intensity": "high",
                "cleaning_depth": None,
            },
        )

    def test_stale_or_operation_conflicting_room_values_fail_closed(self) -> None:
        self.assertIsNone(
            models.resolve_cleaning_profile(
                "vacuum",
                settings(fan_speed="removed"),
                settings(),
                self.capabilities,
            )
        )

    def test_mop_only_is_preferred_and_combined_mop_mode_is_rejected(self) -> None:
        capabilities = models.AdapterCapabilities(
            adapter_id="roborock",
            schema_version=2,
            portable_area_clean=True,
            supported_pass_counts=frozenset({1}),
            supported_operations=frozenset({"vacuum", "mop"}),
            mode_options=("vacuum", "mop", "mop_only", "vac_and_mop"),
            mop_mode_options=("mop", "mop_only", "vac_and_mop"),
        )
        resolved = models.resolve_cleaning_profile(
            "mop", settings(), settings(), capabilities
        )
        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.mode, "mop_only")
        self.assertEqual(resolved.mop_mode, "mop_only")
        self.assertIsNone(
            models.resolve_cleaning_profile(
                "mop",
                settings(mop_mode="vac_and_mop"),
                settings(),
                capabilities,
            )
        )

    def test_native_mop_profile_resolves_explicit_native_controls(self) -> None:
        capabilities = models.AdapterCapabilities(
            adapter_id="roborock",
            schema_version=7,
            portable_area_clean=True,
            supported_pass_counts=frozenset({1}),
            supported_operations=frozenset({"vacuum", "mop"}),
            fan_speed_options=("quiet", "off", "custom"),
            mode_options=("vacuum", "mop", "vac_and_mop", "custom"),
            mop_mode_options=("standard", "deep", "deep_plus", "fast", "smart_mode"),
            mop_intensity_options=("off", "low", "medium", "high", "smart_mode"),
            native_mop_profile=True,
        )

        resolved = models.resolve_cleaning_profile(
            "mop", settings(), settings(), capabilities
        )

        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.mode, "mop")
        self.assertEqual(resolved.fan_speed, "off")
        self.assertEqual(resolved.mop_mode, "standard")
        self.assertEqual(resolved.mop_intensity, "medium")

    def test_native_mop_profile_preserves_a_nonconcrete_room_override_for_safe_blocking(
        self,
    ) -> None:
        capabilities = models.AdapterCapabilities(
            adapter_id="roborock",
            schema_version=7,
            portable_area_clean=True,
            supported_pass_counts=frozenset({1}),
            supported_operations=frozenset({"vacuum", "mop"}),
            fan_speed_options=("quiet", "off"),
            mode_options=("vacuum", "mop"),
            mop_mode_options=("standard", "deep", "smart_mode"),
            mop_intensity_options=("off", "medium", "smart_mode"),
            native_mop_profile=True,
        )

        resolved = models.resolve_cleaning_profile(
            "mop",
            settings(mop_mode="smart_mode", mop_intensity="smart_mode"),
            settings(mop_mode="standard", mop_intensity="medium"),
            capabilities,
        )

        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.mode, "mop")
        self.assertEqual(resolved.fan_speed, "off")
        self.assertEqual(resolved.mop_mode, "smart_mode")
        self.assertEqual(resolved.mop_intensity, "smart_mode")

    def test_native_mop_profile_migration_normalizes_only_robot_defaults_once(
        self,
    ) -> None:
        migrated = models.native_mop_profile_default_migration(
            settings(mop_mode="smart_mode", mop_intensity="off")
        )

        self.assertEqual(
            migrated,
            {
                "direct_custom_mop_migrated": True,
                "mop_mode": "standard",
                "mop_intensity": "medium",
            },
        )
        self.assertEqual(
            models.native_mop_profile_default_migration(
                settings(mop_mode="deep", mop_intensity="high")
            ),
            {"direct_custom_mop_migrated": True},
        )
        self.assertIsNone(
            models.native_mop_profile_default_migration(
                settings(
                    direct_custom_mop_migrated=True,
                    mop_mode="deep",
                    mop_intensity="high",
                )
            )
        )

    def test_native_mop_profile_controls_accept_only_concrete_route_and_water_values(
        self,
    ) -> None:
        for value in ("standard", "deep", "deep_plus", "fast"):
            self.assertTrue(models.is_native_mop_profile_value("mop_mode", value))
        for value in ("low", "medium", "high"):
            self.assertTrue(models.is_native_mop_profile_value("mop_intensity", value))
        for key, value in (
            ("mop_mode", "custom"),
            ("mop_mode", "smart_mode"),
            ("mop_intensity", "off"),
            ("mop_intensity", "custom"),
            ("mop_intensity", None),
        ):
            self.assertFalse(models.is_native_mop_profile_value(key, value))

    def test_vacuum_profile_ignores_retained_mop_only_values(self) -> None:
        resolved = models.resolve_cleaning_profile(
            "vacuum",
            settings(),
            settings(
                fan_speed="max",
                mode=None,
                mop_mode="removed_mop_mode",
                mop_intensity="removed_mop_intensity",
            ),
            self.capabilities,
        )

        self.assertEqual(
            resolved.to_mapping(),
            {
                "operation": "vacuum",
                "fan_speed": "max",
                "mode": "vacuum",
                "mop_mode": None,
                "mop_intensity": None,
                "cleaning_depth": None,
            },
        )

    def test_supported_fields_require_a_robot_default_or_room_override(self) -> None:
        self.assertIsNone(
            models.resolve_cleaning_profile(
                "vacuum",
                settings(),
                settings(mode="vacuum"),
                self.capabilities,
            )
        )
        resolved = models.resolve_cleaning_profile(
            "vacuum",
            settings(fan_speed="quiet"),
            settings(mode="vacuum"),
            self.capabilities,
        )
        self.assertIsNotNone(resolved)
        self.assertIsNone(
            models.resolve_cleaning_profile(
                "mop",
                settings(mode="vacuum"),
                settings(),
                self.capabilities,
            )
        )

    def test_persisted_profile_support_ignores_later_default_changes(self) -> None:
        profile = models.ResolvedCleaningProfile(
            operation="vacuum",
            fan_speed="max",
            mode="vacuum",
        )
        self.assertTrue(
            models.cleaning_profile_is_supported(profile, self.capabilities)
        )

    def test_q10_cleaning_depth_resolves_for_eligible_vacuum_profiles(self) -> None:
        resolved = models.resolve_cleaning_profile(
            "vacuum",
            settings(fan_speed="max", cleaning_depth="fine"),
            settings(mode="vacuum"),
            self.capabilities,
        )

        self.assertIsNotNone(resolved)
        self.assertEqual(resolved.cleaning_depth, "fine")


class RecoveryTransitionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.recovered_at = datetime(2026, 8, 8, 12, 0)

    def test_live_returning_transition_after_recovery_is_authoritative(self) -> None:
        self.assertTrue(
            models.recovery_transition_is_observed(
                "cleaning",
                "returning",
                self.recovered_at + timedelta(minutes=2),
                self.recovered_at,
            )
        )

    def test_state_snapshot_without_a_cleaning_or_returning_origin_is_not_authoritative(
        self,
    ) -> None:
        self.assertFalse(
            models.recovery_transition_is_observed(
                "unavailable",
                "docked",
                self.recovered_at + timedelta(minutes=2),
                self.recovered_at,
            )
        )

    def test_idle_transition_does_not_complete_a_recovered_job(self) -> None:
        self.assertFalse(
            models.recovery_transition_is_observed(
                "returning",
                "idle",
                self.recovered_at + timedelta(minutes=2),
                self.recovered_at,
            )
        )

    def test_transition_from_before_recovery_remains_an_offline_completion(
        self,
    ) -> None:
        self.assertFalse(
            models.recovery_transition_is_observed(
                "cleaning",
                "docked",
                self.recovered_at - timedelta(seconds=1),
                self.recovered_at,
            )
        )


class ManualCleanRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.robots = ["vacuum.sheila"]
        self.rooms = ["lego_room", "bedroom_1"]

    def test_user_room_clean_tracks_multiple_discovered_areas(self) -> None:
        request = models.parse_manual_clean_request(
            "vacuum",
            "clean_area",
            "user-id",
            {
                "entity_id": "vacuum.sheila",
                "cleaning_area_id": ["lego_room", "bedroom_1"],
            },
            self.robots,
            self.rooms,
        )
        self.assertEqual(
            request,
            models.ManualCleanRequest("vacuum.sheila", ("lego_room", "bedroom_1")),
        )

    def test_no_user_context_is_not_a_manual_home_assistant_clean(self) -> None:
        self.assertIsNone(
            models.parse_manual_clean_request(
                "vacuum",
                "clean_area",
                None,
                {"entity_id": "vacuum.sheila", "cleaning_area_id": ["lego_room"]},
                self.robots,
                self.rooms,
            )
        )

    def test_whole_home_or_unknown_area_calls_are_not_tracked(self) -> None:
        self.assertIsNone(
            models.parse_manual_clean_request(
                "vacuum",
                "start",
                "user-id",
                {"entity_id": "vacuum.sheila"},
                self.robots,
                self.rooms,
            )
        )
        self.assertIsNone(
            models.parse_manual_clean_request(
                "vacuum",
                "clean_area",
                "user-id",
                {
                    "entity_id": "vacuum.sheila",
                    "cleaning_area_id": ["native_segment_1"],
                },
                self.robots,
                self.rooms,
            )
        )


class ActiveJobHoldTests(unittest.TestCase):
    def test_physical_resume_continues_a_held_job(self) -> None:
        self.assertEqual(
            models.held_job_transition("cleaning", "held", False), "resumed"
        )

    def test_direct_error_recovery_to_idle_remains_held(self) -> None:
        self.assertEqual(models.held_job_transition("idle", "held", False), "held")

    def test_returning_then_docked_is_a_physical_cancellation(self) -> None:
        self.assertEqual(
            models.held_job_transition("returning", "held", False), "cancelling"
        )
        self.assertEqual(
            models.held_job_transition("docked", "cancelling", False), "cancelled"
        )

    def test_completion_before_a_fault_waits_for_a_physical_return(self) -> None:
        self.assertEqual(models.held_job_transition("docked", "held", True), "held")
        self.assertEqual(
            models.held_job_transition("returning", "held", True), "completion_pending"
        )
        self.assertEqual(
            models.held_job_transition("docked", "completion_pending", True), "complete"
        )

    def test_pending_completion_accepts_a_direct_dock_observation(self) -> None:
        self.assertTrue(
            models.pending_completion_is_docked("docked", "completion_held")
        )
        self.assertFalse(
            models.pending_completion_is_docked("idle", "recovery_waiting")
        )
        self.assertFalse(models.pending_completion_is_docked("docked", "held"))
        self.assertFalse(
            models.pending_completion_is_docked("returning", "completion_held")
        )

    def test_only_a_docked_robot_can_start_scheduled_work(self) -> None:
        self.assertTrue(models.can_start_scheduled_clean("docked"))
        self.assertFalse(models.can_start_scheduled_clean("idle"))
        self.assertFalse(models.can_start_scheduled_clean("returning"))
        self.assertFalse(models.can_start_scheduled_clean(None))

    def test_roborock_status_must_be_terminal_before_dispatch(self) -> None:
        for status in ("idle", "docked", "charging", "charging_complete"):
            self.assertTrue(
                models.detailed_status_is_dispatchable(status, required=True)
            )
        for status in ("emptying_the_bin", "washing_the_mop", "docking", None):
            self.assertFalse(
                models.detailed_status_is_dispatchable(status, required=True)
            )
        self.assertTrue(models.detailed_status_is_dispatchable(None, required=False))

    def test_mop_washing_confirms_only_an_adapter_opted_in_mop_stage(self) -> None:
        mop_start_states = frozenset({"washing_the_mop"})
        self.assertTrue(
            models.mop_stage_start_is_observed(
                "mop", "Washing the Mop", mop_start_states
            )
        )
        self.assertFalse(
            models.mop_stage_start_is_observed(
                "vacuum", "washing_the_mop", mop_start_states
            )
        )
        self.assertFalse(
            models.mop_stage_start_is_observed("mop", "charging", mop_start_states)
        )
        self.assertFalse(
            models.mop_stage_start_is_observed("mop", "washing_the_mop", frozenset())
        )

    def test_ready_confirmation_requires_the_full_ten_seconds(self) -> None:
        now = datetime(2026, 8, 21, 10, 0)
        delay = timedelta(seconds=10)
        self.assertFalse(models.ready_confirmation_elapsed(now, now, delay))
        self.assertFalse(
            models.ready_confirmation_elapsed(now, now + timedelta(seconds=9), delay)
        )
        self.assertTrue(
            models.ready_confirmation_elapsed(now, now + timedelta(seconds=10), delay)
        )

    def test_only_pending_occurrence_stages_allow_dispatch(self) -> None:
        self.assertTrue(models.stage_status_allows_dispatch(models.StageStatus.PENDING))
        self.assertTrue(models.stage_status_allows_dispatch("pending"))
        self.assertFalse(
            models.stage_status_allows_dispatch(models.StageStatus.RUNNING)
        )
        self.assertFalse(models.stage_status_allows_dispatch(None))

    def test_idle_does_not_close_a_held_cancellation(self) -> None:
        self.assertEqual(
            models.held_job_transition("idle", "cancelling", False), "held"
        )

    def test_cancellation_rebases_due_queue_without_collapsing_spacing(self) -> None:
        now = datetime(2026, 8, 8, 12, 0)
        result = models.rebase_due_times(
            {
                "area_a:vacuum": now - timedelta(hours=2),
                "area_b:vacuum": now + timedelta(hours=1),
                "area_c:mop": now + timedelta(hours=4),
            },
            now + timedelta(hours=24),
        )
        self.assertEqual(result["area_a:vacuum"], now + timedelta(hours=24))
        self.assertEqual(result["area_b:vacuum"], now + timedelta(hours=27))
        self.assertEqual(result["area_c:mop"], now + timedelta(hours=30))

    def test_offline_held_job_uses_expected_duration_to_classify_docked_state(
        self,
    ) -> None:
        recovered = datetime(2026, 8, 8, 12, 0)
        self.assertEqual(
            models.offline_held_recovery_outcome(
                "docked", "held", recovered - timedelta(minutes=31), 30, recovered
            ),
            "complete",
        )
        self.assertEqual(
            models.offline_held_recovery_outcome(
                "idle", "held", recovered - timedelta(minutes=29), 30, recovered
            ),
            "held",
        )
        self.assertEqual(
            models.offline_held_recovery_outcome("idle", "held", None, None, recovered),
            "held",
        )

    def test_profile_control_metadata_precedes_option_heuristics(self) -> None:
        self.assertEqual(
            models.profile_control_kind(
                "mop_intensity", ("off", "light", "medium", "high", "custom")
            ),
            "mop_intensity",
        )
        self.assertEqual(
            models.profile_control_kind("mop_mode", ("standard", "deep")),
            "mop_mode",
        )
        self.assertEqual(
            models.profile_control_kind("cleaning_mode", ("silent", "turbo")),
            "mode",
        )

    def test_profile_control_fallback_rejects_unrelated_selects(self) -> None:
        self.assertIsNone(
            models.profile_control_kind(None, ("enabled", "disabled", "automatic"))
        )


class DomainBoundaryCoverageTests(unittest.TestCase):
    def test_invalid_edges_periods_profiles_and_profile_keys_are_rejected(self) -> None:
        for left, right in ((None, "study"), ("study", None), ("", "study")):
            with self.subTest(left=left, right=right), self.assertRaises(ValueError):
                models.normalize_floor_plan_edge(left, right)
        self.assertEqual(
            models.AdapterCleaningProfile().get("unknown", "fallback"), "fallback"
        )
        with self.assertRaises(ValueError):
            models.room_cleaning_period_update("Fortnightly")
        with self.assertRaises(ValueError):
            models.room_cleaning_profile_update("Turbo forever")

    def test_invalid_programs_operations_and_service_identifiers_fail_closed(
        self,
    ) -> None:
        self.assertEqual(models.expand_cleaning_program("invalid"), ())
        self.assertIsNone(models.effective_cleaning_program("invalid", None))
        self.assertEqual(
            models._service_entity_ids({"entity_id": ["vacuum.a", 1]}),
            ["vacuum.a"],
        )
        self.assertEqual(models._service_entity_ids({"entity_id": 42}), [])
        for area_ids in (42, [], ["missing"]):
            with self.subTest(area_ids=area_ids):
                self.assertIsNone(
                    models.parse_manual_clean_request(
                        "vacuum",
                        "clean_area",
                        "user",
                        {
                            "entity_id": "vacuum.alpha",
                            "cleaning_area_id": area_ids,
                        },
                        ("vacuum.alpha",),
                        ("study",),
                    )
                )
        self.assertIsNone(
            models.parse_manual_clean_request(
                "vacuum",
                "clean_area",
                "user",
                {
                    "entity_id": ["vacuum.alpha", "vacuum.beta"],
                    "cleaning_area_id": "study",
                },
                ("vacuum.alpha", "vacuum.beta"),
                ("study",),
            )
        )

    def test_elapsed_and_offline_recovery_cover_all_uncertain_outcomes(self) -> None:
        now = datetime(2026, 8, 8, 12, 0)
        self.assertIsNone(models.elapsed_total_duration_minutes(None, now, 0))
        self.assertIsNone(
            models.elapsed_total_duration_minutes(now, now - timedelta(minutes=1), 0)
        )
        self.assertEqual(
            models.offline_held_recovery_outcome("docked", "cancelling", now, 30, now),
            "cancelled",
        )
        self.assertEqual(
            models.offline_held_recovery_outcome(
                "docked", "held", now - timedelta(minutes=1), 30, now
            ),
            "cancelled",
        )
        self.assertEqual(models.rebase_due_times({}, now), {})

    def test_control_heuristics_and_fallback_occupancy_are_explicit(self) -> None:
        cases = (
            (("one pass", "two pass"), "passes"),
            (("low", "medium", "high", "water"), "mop_intensity"),
            (("vacuum", "mop-only"), "mode"),
            (("standard", "deep mop"), "mop_mode"),
            (("vacuum",), "mode"),
        )
        for options, expected in cases:
            with self.subTest(options=options):
                self.assertEqual(models.profile_control_kind(None, options), expected)
        self.assertEqual(
            models.resolve_occupancy(["unavailable"], ["on"]).state, "occupied"
        )
        self.assertEqual(
            models.resolve_occupancy(["unavailable"], []).state, "unresolved"
        )

    def test_time_formatting_forecast_samples_and_windows_cover_boundaries(
        self,
    ) -> None:
        now = datetime(2026, 8, 8, 12, 0)
        self.assertEqual(models.format_last_cleaned_age(now, now), "just now")
        self.assertEqual(
            models.format_last_cleaned_age(now - timedelta(minutes=1), now),
            "1 minute ago",
        )
        self.assertEqual(
            models.format_last_cleaned_age(now - timedelta(minutes=4), now),
            "4 minutes ago",
        )
        samples = [
            {"start": "bad", "minutes": 100},
            {"start": now - timedelta(days=7, minutes=45), "minutes": "bad"},
            {"start": now - timedelta(days=7, minutes=45), "minutes": 40},
            {"start": now - timedelta(days=7, minutes=45), "minutes": 50},
        ]
        forecast = models.forecast_vacancy(
            samples,
            now,
            now - timedelta(minutes=45),
            30,
            50,
            minimum_samples=3,
        )
        self.assertTrue(forecast.allowed)
        self.assertEqual(forecast.comparable_samples, 2)
        self.assertFalse(models.in_daytime_window(now, "bad", "10:00"))
        with self.assertRaises(ValueError):
            models.next_window_start(now, "bad")
        with self.assertRaises(ValueError):
            models.next_usable_window_start(now, "08:00", "08:00")

    def test_profile_resolution_and_support_reject_bad_domain_values(self) -> None:
        capabilities = models.AdapterCapabilities(
            adapter_id="fake",
            schema_version=2,
            portable_area_clean=True,
            supported_pass_counts=frozenset({1}),
            supported_operations=frozenset({"vacuum", "mop"}),
            fan_speed_options=("quiet",),
            mode_options=("vacuum", "mop_only"),
            mop_mode_options=("standard",),
            mop_intensity_options=("medium",),
            cleaning_depth_options=("daily",),
            native_mop_profile=True,
        )
        self.assertIsNone(
            models.resolve_cleaning_profile(
                "invalid", settings(), settings(), capabilities
            )
        )
        self.assertIsNone(
            models.resolve_cleaning_profile(
                "mop",
                settings(mop_mode=None),
                settings(mop_mode=None),
                capabilities,
            )
        )
        self.assertIsNone(
            models.resolve_cleaning_profile(
                "vacuum",
                settings(cleaning_depth="removed"),
                settings(),
                capabilities,
            )
        )
        unsupported = models.ResolvedCleaningProfile(
            operation="invalid",
            fan_speed=None,
            mode=None,
            mop_mode=None,
            mop_intensity=None,
            cleaning_depth=None,
        )
        self.assertFalse(
            models.cleaning_profile_is_supported(unsupported, capabilities)
        )

    def test_legacy_operation_selects_each_due_combination(self) -> None:
        now = datetime(2026, 8, 8, 12, 0)
        self.assertEqual(
            models.select_operation(
                now - timedelta(hours=1), now - timedelta(hours=2), True, now
            )[0],
            "vac_and_mop",
        )
        self.assertEqual(
            models.select_operation(
                now + timedelta(hours=1), now - timedelta(hours=1), True, now
            )[0],
            "mop",
        )
        self.assertEqual(
            models.select_operation(now - timedelta(hours=1), None, False, now)[0],
            "vacuum",
        )


class RoomRecoveryDecisionTests(unittest.TestCase):
    def test_error_normalization_never_exposes_unknown_vendor_text(self):
        for value in (None, "unknown", "unavailable"):
            self.assertEqual(models.normalize_robot_error(value).status, "unknown")
        for value in ("none", "ok", "no_error"):
            self.assertEqual(models.normalize_robot_error(value).status, "clear")
        self.assertEqual(
            models.normalize_robot_error("robot_trapped").category, "robot_trapped"
        )
        self.assertEqual(
            models.normalize_robot_error("main_brush_jammed").category, "brush_jammed"
        )
        self.assertEqual(
            models.normalize_robot_error("raw vendor detail").category, "robot_error"
        )

    def test_safe_dock_requires_all_physical_evidence_and_startup_settling(self):
        for state in (
            "error",
            "paused",
            "idle",
            "returning",
            "cleaning",
            "unavailable",
            None,
        ):
            self.assertFalse(
                models.room_recovery_dock_is_safe(
                    state,
                    models.RobotErrorObservation("clear"),
                    terminal_ready=True,
                    startup_settling=False,
                )
            )
        for error in ("unknown", "error"):
            self.assertFalse(
                models.room_recovery_dock_is_safe(
                    "docked",
                    models.RobotErrorObservation(error),
                    terminal_ready=True,
                    startup_settling=False,
                )
            )
        for terminal, settling in ((False, False), (True, True)):
            self.assertFalse(
                models.room_recovery_dock_is_safe(
                    "docked",
                    models.RobotErrorObservation("clear"),
                    terminal_ready=terminal,
                    startup_settling=settling,
                )
            )
        for status in ("clear", "unsupported"):
            self.assertTrue(
                models.room_recovery_dock_is_safe(
                    "docked",
                    models.RobotErrorObservation(status),
                    terminal_ready=True,
                    startup_settling=False,
                )
            )


class RobotOccupancyDecisionTests(unittest.TestCase):
    now = datetime(2026, 1, 5, 10, tzinfo=UTC)

    def clear(self, minutes=140):
        return models.OccupancyAttribution(
            raw="unoccupied", vacancy_since=self.now - timedelta(minutes=minutes)
        )

    def visit(self, *, entered=None, observed=None, left=None, robot="robot-a"):
        return models.RobotVisit(
            robot,
            "room-b",
            entered or self.now,
            observed or self.now,
            left,
        )

    def test_robot_pulse_preserves_anchor_and_does_not_complete_training_spell(self):
        previous = self.clear()
        visit = self.visit()
        occupied = models.attribute_occupancy(previous, "occupied", self.now, (visit,))
        self.assertEqual(occupied.occupancy, "unoccupied")
        self.assertEqual(occupied.checkpoint.classification, "robot")
        self.assertEqual(occupied.clear_since, previous.vacancy_since)
        cleared = models.attribute_occupancy(
            occupied.checkpoint,
            "unoccupied",
            self.now + timedelta(seconds=30),
            (visit,),
        )
        self.assertIsNone(cleared.sample)
        self.assertEqual(cleared.clear_since, previous.vacancy_since)
        self.assertEqual(previous.raw, "unoccupied")

    def test_return_pulse_no_longer_loses_complete_program_window(self):
        anchor = self.now - timedelta(minutes=139)
        pulse = self.now - timedelta(minutes=70)
        previous = models.OccupancyAttribution(raw="unoccupied", vacancy_since=anchor)
        visit = self.visit(
            entered=pulse, observed=pulse, left=pulse + timedelta(seconds=30)
        )
        occupied = models.attribute_occupancy(previous, "occupied", pulse, (visit,))
        cleared = models.attribute_occupancy(
            occupied.checkpoint, "unoccupied", pulse + timedelta(seconds=30), (visit,)
        )
        forecast = models.forecast_vacancy(
            [], self.now, cleared.clear_since, 107, 80, 6
        )
        self.assertTrue(forecast.allowed)
        self.assertIsNone(cleared.sample)
        for offset in (10, 20, 30):
            at = self.now + timedelta(minutes=offset)
            visit = self.visit(entered=at, observed=at)
            occupied = models.attribute_occupancy(
                cleared.checkpoint, "occupied", at, (visit,)
            )
            cleared = models.attribute_occupancy(
                occupied.checkpoint, "unoccupied", at + timedelta(seconds=30), (visit,)
            )
            self.assertEqual(cleared.clear_since, anchor)
            self.assertIsNone(cleared.sample)

    def test_pending_blocks_until_late_location_explains_an_already_cleared_pulse(self):
        previous = self.clear()
        pending = models.attribute_occupancy(previous, "occupied", self.now, ())
        self.assertEqual(pending.occupancy, "occupied")
        self.assertEqual(pending.deadline, self.now + timedelta(seconds=120))
        cleared = models.attribute_occupancy(
            pending.checkpoint, "unoccupied", self.now + timedelta(seconds=30), ()
        )
        late = self.visit(
            entered=self.now + timedelta(seconds=100),
            observed=self.now + timedelta(seconds=100),
            left=self.now + timedelta(seconds=100),
        )
        resolved = models.attribute_occupancy(
            cleared.checkpoint, "unoccupied", self.now + timedelta(seconds=105), (late,)
        )
        self.assertEqual(resolved.clear_since, previous.vacancy_since)
        self.assertIsNone(resolved.sample)

    def test_unmatched_human_pulse_ends_sample_at_original_onset_exactly_once(self):
        previous = self.clear()
        pending = models.attribute_occupancy(previous, "occupied", self.now, ())
        human = models.attribute_occupancy(
            pending.checkpoint, "occupied", self.now + timedelta(seconds=120), ()
        )
        self.assertEqual(human.sample, (previous.vacancy_since, self.now))
        self.assertIsNone(human.clear_since)
        repeat = models.attribute_occupancy(
            human.checkpoint,
            "occupied",
            self.now + timedelta(minutes=5),
            (self.visit(),),
        )
        self.assertEqual(repeat.occupancy, "occupied")
        self.assertIsNone(repeat.sample)
        off = models.attribute_occupancy(
            repeat.checkpoint, "unoccupied", self.now + timedelta(minutes=6), ()
        )
        self.assertEqual(off.clear_since, self.now + timedelta(minutes=6))

    def test_unmatched_short_pulse_is_resolved_without_extending_its_clear_time(self):
        pending = models.attribute_occupancy(self.clear(), "occupied", self.now, ())
        ended = self.now + timedelta(seconds=20)
        off = models.attribute_occupancy(pending.checkpoint, "unoccupied", ended, ())
        final = models.attribute_occupancy(
            off.checkpoint, "unoccupied", self.now + timedelta(seconds=120), ()
        )
        self.assertEqual(final.clear_since, ended)
        self.assertIsNotNone(final.sample)

    def test_preexisting_human_presence_cannot_be_erased_by_robot_arrival(self):
        pending = models.attribute_occupancy(self.clear(), "occupied", self.now, ())
        human = models.attribute_occupancy(
            pending.checkpoint, "occupied", self.now + timedelta(minutes=3), ()
        )
        at = self.now + timedelta(minutes=4)
        result = models.attribute_occupancy(
            human.checkpoint, "occupied", at, (self.visit(entered=at, observed=at),)
        )
        self.assertEqual(result.occupancy, "occupied")
        self.assertEqual(result.checkpoint.classification, "human")

    def test_persistent_post_departure_occupancy_is_censored_and_latched(self):
        visit = self.visit(left=self.now)
        robot = models.attribute_occupancy(self.clear(), "occupied", self.now, (visit,))
        human = models.attribute_occupancy(
            robot.checkpoint, "occupied", self.now + timedelta(seconds=180), (visit,)
        )
        self.assertEqual(human.occupancy, "occupied")
        self.assertEqual(human.checkpoint.classification, "uncertain")
        self.assertIsNone(human.sample)
        off = models.attribute_occupancy(
            human.checkpoint, "unoccupied", self.now + timedelta(minutes=4), ()
        )
        self.assertEqual(off.clear_since, self.now + timedelta(minutes=4))

    def test_stale_locations_unknown_sources_and_missing_clear_checkpoint_never_clear(
        self,
    ):
        stale = self.visit(
            entered=self.now - timedelta(minutes=4),
            observed=self.now - timedelta(minutes=4),
        )
        result = models.attribute_occupancy(
            self.clear(), "occupied", self.now, (stale,)
        )
        self.assertEqual(result.occupancy, "occupied")
        for raw in ("unresolved", "unavailable"):
            with self.subTest(raw=raw):
                result = models.attribute_occupancy(self.clear(), raw, self.now, ())
                self.assertEqual(result.occupancy, "unresolved")
                self.assertIsNone(result.clear_since)
                self.assertIsNone(result.sample)
        result = models.attribute_occupancy(
            models.OccupancyAttribution(), "occupied", self.now, (self.visit(),)
        )
        self.assertEqual(result.occupancy, "occupied")
        clear = models.attribute_occupancy(
            models.OccupancyAttribution(), "unoccupied", self.now, ()
        )
        self.assertEqual(clear.clear_since, self.now)

    def test_overlapping_robots_and_later_radar_changes_share_one_episode(self):
        first = self.visit(left=self.now)
        second = self.visit(robot="robot-b", observed=self.now + timedelta(seconds=60))
        on = models.attribute_occupancy(
            self.clear(), "occupied", self.now, (first, second)
        )
        self.assertEqual(on.checkpoint.robot_ids, ("robot-a", "robot-b"))
        continued = models.attribute_occupancy(
            on.checkpoint,
            "occupied",
            self.now + timedelta(seconds=190),
            (first, second),
        )
        self.assertEqual(continued.occupancy, "unoccupied")
        self.assertEqual(continued.checkpoint.robot_ids, ("robot-b",))

    def test_only_unavoidable_mapped_intermediate_rooms_are_inferred(self):
        edges = (("a", "b"), ("b", "c"), ("c", "d"), ("b", "d"))
        self.assertEqual(models.mandatory_transit_areas("a", "d", edges), ("b",))
        self.assertEqual(models.mandatory_transit_areas("b", "d", edges), ())
        self.assertEqual(models.mandatory_transit_areas("a", "missing", edges), ())
        self.assertEqual(models.mandatory_transit_areas("a", "a", edges), ())


class CleaningOccupancyDecisionTests(unittest.TestCase):
    now = datetime(2026, 1, 5, 10, tzinfo=UTC)

    def clear(self):
        return models.OccupancyAttribution(
            raw="unoccupied", vacancy_since=self.now - timedelta(hours=2)
        )

    def test_only_physical_cleaning_starts_coverage_and_return_retains_it(self):
        for state in ("docked", "returning", "idle", "paused", "error", None):
            self.assertIsNone(
                models.advance_cleaning_occupancy(
                    None, state, self.now, areas=("a",), dock_area_id="home"
                )
            )
        session = models.advance_cleaning_occupancy(
            None, "cleaning", self.now, areas=("a",), dock_area_id="home"
        )
        self.assertTrue(session.covers("a", self.now + timedelta(hours=2)))
        self.assertFalse(session.covers("queued", self.now))
        self.assertIs(
            models.advance_cleaning_occupancy(session, "returning", self.now), session
        )
        self.assertIs(
            models.advance_cleaning_occupancy(
                session, "cleaning", self.now, areas=("a",)
            ),
            session,
        )

    def test_only_dock_room_has_cooldown_and_heartbeats_do_not_extend_it(self):
        session = models.advance_cleaning_occupancy(
            None, "cleaning", self.now, areas=("a",), dock_area_id="home"
        )
        docked = models.advance_cleaning_occupancy(
            session, "docked", self.now, dock_area_id="home"
        )
        self.assertFalse(docked.covers("a", self.now))
        self.assertTrue(docked.covers("home", self.now + timedelta(seconds=179)))
        self.assertFalse(docked.covers("home", self.now + timedelta(seconds=180)))
        self.assertIs(
            models.advance_cleaning_occupancy(
                docked, "docked", self.now + timedelta(seconds=30), dock_area_id="home"
            ),
            docked,
        )
        self.assertIsNone(
            models.advance_cleaning_occupancy(
                docked, "docked", self.now + timedelta(seconds=180), dock_area_id="home"
            )
        )

    def test_new_departure_keeps_only_the_remaining_previous_dock_cooldown(self):
        session = models.CleaningOccupancySession(self.now, ("a",), "home")
        docked = models.advance_cleaning_occupancy(
            session, "docked", self.now, dock_area_id="home"
        )
        resumed = models.advance_cleaning_occupancy(
            docked,
            "cleaning",
            self.now + timedelta(seconds=30),
            areas=("b",),
            dock_area_id="home",
        )
        self.assertTrue(resumed.covers("home", self.now + timedelta(seconds=179)))
        self.assertFalse(resumed.covers("home", self.now + timedelta(seconds=180)))
        self.assertTrue(resumed.covers("b", self.now + timedelta(minutes=30)))
        self.assertFalse(resumed.covers("a", self.now + timedelta(seconds=30)))

    def test_mask_preserves_anchor_without_claiming_unknown_evidence_clear(self):
        clear = self.clear()
        for raw in ("occupied", "unoccupied"):
            result = models.attribute_cleaning_occupancy(
                clear, raw, self.now, robots=("r",)
            )
            self.assertEqual(result.clear_since, clear.vacancy_since)
            self.assertIsNone(result.sample)
            self.assertEqual(result.checkpoint.classification, "cleaning")
        unknown = models.attribute_cleaning_occupancy(
            clear, "unresolved", self.now, robots=("r",)
        )
        self.assertEqual(unknown.occupancy, "unresolved")
        self.assertIsNone(unknown.clear_since)
        occupied = models.attribute_cleaning_occupancy(
            unknown.checkpoint, "occupied", self.now, robots=("r",)
        )
        self.assertEqual(occupied.occupancy, "unresolved")

    def test_occupied_boundary_rebases_onset_and_completes_exactly_one_spell(self):
        original = self.clear()
        masked = models.attribute_cleaning_occupancy(
            original, "occupied", self.now, robots=("r",)
        )
        end = self.now + timedelta(minutes=30)
        ended = models.attribute_cleaning_occupancy(
            masked.checkpoint, "occupied", end, boundary=end
        )
        self.assertEqual(ended.checkpoint.started_at, end)
        self.assertEqual(ended.sample, (original.vacancy_since, end))
        again = models.attribute_cleaning_occupancy(ended.checkpoint, "occupied", end)
        self.assertIsNone(again.sample)
        clear = models.attribute_cleaning_occupancy(
            again.checkpoint, "unoccupied", end + timedelta(minutes=5)
        )
        self.assertEqual(clear.clear_since, end + timedelta(minutes=5))

    def test_clear_boundary_preserves_window_and_uncertainty_censors_it(self):
        masked = models.attribute_cleaning_occupancy(
            self.clear(), "occupied", self.now, robots=("r",)
        )
        for raw, continuous, expected in (
            ("unoccupied", True, self.clear().vacancy_since),
            ("unoccupied", False, self.now),
            ("unresolved", True, None),
            ("occupied", False, None),
        ):
            result = models.attribute_cleaning_occupancy(
                masked.checkpoint, raw, self.now, continuous=continuous
            )
            self.assertEqual(result.clear_since, expected)
            self.assertIsNone(result.sample)

    def test_preexisting_humans_stay_blocking_through_clean_and_cooldown(self):
        prior = models.OccupancyAttribution(
            raw="occupied",
            classification="human",
            started_at=self.now - timedelta(minutes=10),
        )
        for cooldown in (None, self.now + timedelta(minutes=3)):
            result = models.attribute_cleaning_occupancy(
                prior, "occupied", self.now, robots=("r",), cooldown_until=cooldown
            )
            self.assertEqual(result.checkpoint, prior)
            self.assertEqual(result.occupancy, "occupied")

    def test_location_only_sessions_expire_but_known_jobs_do_not(self):
        session = models.advance_cleaning_occupancy(
            None,
            "cleaning",
            self.now,
            location_area="a",
            location_expires_at=self.now + timedelta(seconds=180),
        )
        self.assertFalse(session.covers("a", self.now + timedelta(seconds=180)))
        known = models.advance_cleaning_occupancy(
            session, "cleaning", self.now, areas=("a", "b")
        )
        self.assertIsNone(known.deadline)
        self.assertTrue(known.covers("a", self.now + timedelta(hours=2)))


if __name__ == "__main__":
    unittest.main()
