# Adaptive RoboVacs

Adaptive RoboVacs is a registry-driven Home Assistant custom integration for
occupancy-aware room cleaning. It discovers vacuum cleaners, floors, areas, and
occupancy sensors at runtime, so replacing hardware or adding a room does not
require editing scheduler code.

The integration includes a local Home Assistant brand icon in
`custom_components/adaptive_robovacs/brand/`; Home Assistant loads it
automatically on supported versions.

## What it does

- Schedules common rooms and opt-in bedrooms using adjustable per-area cadence
  and independently inherited daily cleaning windows.
- Builds managed multi-room runs after learning battery consumption. It forecasts
  complete room programs in queue order and retains a 20% battery reserve plus
  an estimation margin. Pending rooms that become blocked stay due; the current
  room can finish its configured program despite robot-attributed detections.
  Classified human occupancy blocks the next physical stage.
- Protects rooms from scheduled cleaning beside occupied or only briefly clear
  neighbours using the saved floor-plan links. Each room offers Off, Night only,
  or Always; the shared adjacency night interval defaults to 23:00–09:00 and is
  adjustable.
- Resolves every vacuum through an integration-owned adapter. Unknown vendors
  retain the portable `vacuum.clean_area` path; compatible Roborock vacuums can
  use native two-pass cross-hatched room cleaning through Home Assistant's
  existing area mapping.
- Prefers occupancy sensors labelled `robovac-radar`, either directly or
  inherited from their device, with occupancy/motion binary sensors in the
  same area as a fallback.
- Supports party mode, manual-clean deferrals, learned vacancy forecasts,
  restart recovery, multi-robot ready-first allocation, room pass overrides,
  ordered vacuum/mop programs, independent
  vacuum/mop pass counts, water-aware mopping, robot cleaning-profile defaults,
  and exact per-room fan/mode/mop overrides.
- Provides target-scoped Lovelace cards for global settings, each vacuum, each
  room, and a per-floor visual plan. The floor plan can show and place all
  discovered occupancy sensors, draw direct room links, and display their live
  activity without relying on fixed entity IDs. Every room card includes
  explicit manual clean, vacuum-only, and mop-only override actions.
- Exposes stable per-room Next clean timestamps and separate Status diagnostics.
  Room cards render countdowns in the browser; existing Auto-entities and Bubble
  Card rows can show each robot's next possible room-clean times.

## Installation

Requires Home Assistant 2026.11.0 or newer. Version 1.22.2 explains what a held
robot is waiting for, in its status and when **Recheck and resume** cannot
release it. It retains v1.22.1's desired-window policy for rooms with
unavailable occupancy sensors in managed cleaning runs, including queue rechecks
and previews, and v1.22.0's exclusion of cleaning detections until observed
docking, then rechecks persistent occupancy.
The robot's registry-assigned home room receives a three-minute sensor cooldown.
Known physical jobs supply room identity even without native location reporting;
external cleans require supported registry-mapped room evidence. Short transit
attribution remains available. Pre-existing human occupancy stays blocking.
It retains v1.20.3's cached history validation and atomic progress checkpoints.
Water warnings, sparse dock-water snapshots,
consolidated water notifications, automatic wash verification, managed multi-room
queues, and learned battery budgeting remain available.
See the [release notes](docs/releases/v1.22.2.md) and
[migration guide](docs/migration-v1.22.0.md) before activation.

1. Copy `custom_components/adaptive_robovacs` to your Home Assistant
   `custom_components` directory and restart Home Assistant.
2. Add **Adaptive RoboVacs** from Settings > Devices & services. It starts in
   observe-only mode and will not start a vacuum.
3. Assign each vacuum's dock/device to an area with the correct floor.
4. Map the vacuum's native segments to Home Assistant areas using the vacuum
   entity's **Map vacuum segments to areas** action.
5. Add area labels as needed:
   `robovac-bedroom` and `robovac-exclude`.
   Label each radar device (recommended) or its occupancy binary sensor
   `robovac-radar`. An entity's direct labels take precedence; only an
   unlabelled entity inherits its device labels. Home Assistant normalizes
   underlying label IDs to underscores (for example, `robovac_bedroom`), which
   the integration handles automatically. To ignore a motion or occupancy
   source, label its device `robovac-exclude-occupancy`;
   device-level exclusion applies to every occupancy source it exposes.
6. Add the supplied dashboard card resource and compose the global, per-vacuum,
   and per-room cards using the example sections dashboard. Review schedule
   previews before turning off observe-only mode.

See [setup](docs/setup.md), [architecture](docs/architecture.md), and
[dashboard setup](docs/dashboard.md). Home
Assistant user-initiated room cleans are tracked automatically; native
vacuum-app starts are intentionally left untracked.

Robot cards define the default cleaning program, fan speed, mode, mop mode,
mop intensity, and independent pass behavior. A room can inherit each default
or choose an exact value advertised by a robot on that floor. The resolved
profile is saved with the occurrence and reapplied before every physical stage,
so one room cannot inherit controls left behind by another.

Each room also provides compact **Cleaning period** and **Cleaning profile**
selectors directly below Occupancy. Cleaning period offers Default (the global
Desired bounds), Off, named periods, and Custom; only Custom shows detailed
room Desired bounds. The simple profile view hides detailed room program, pass,
and power overrides until Custom is selected; the entities remain available for
automations and existing custom room profiles stay Custom after upgrading.

Room cards also show the exact robot/stage forecast, separate vacuum, mop and
full-program completion times, missed-window causes, and occupancy-source
quality. **Occupancy sensitivity** sets the future vacancy horizon (0 uses the
safe stage duration plus 10 minutes). **Stable vacancy fallback** permits a
continuously clear room after the greater of that horizon and **Vacancy fallback
wait** (0 uses the horizon). This fallback defaults on and stays available even
with extensive poor historical samples; it never bypasses occupancy or other
dispatch gates. Each observed neighbour uses its own settings.

## Safety

Supported Roborock location observations use the vacuum's numeric map/segment
identity and saved Home Assistant area mapping, never native room names. A
matching robot pulse preserves the earlier vacancy anchor. New occupancy stays
blocked while attribution is pending; established human occupancy and occupancy
persisting beyond the robot's departure grace remain blocking. The bounded
policy deliberately accepts that a person arriving and leaving with a robot
may be missed. Raw sensor states remain available. See the
[attribution policy](docs/migration-v1.21.0.md) for timing and fallback behavior.

The integration does not stop a clean already in progress if a room becomes
occupied. It never dispatches work in observe-only mode or Party Mode. By
default, due rooms wait for their effective desired cleaning window. Each
room's start and end can independently use the global value or select a
15-minute daily override, including an interval that crosses midnight. The
first minute after Home Assistant starts is a non-bypassable state-settling
period: the integration keeps observing but sends no new cleaning request,
including from its dashboard manual actions. This lets occupancy providers
restore their live state before a robot can start.

The room's **Ignore desired cleaning window** entity remains available for advanced
Home Assistant use, but is intentionally omitted from the simple room card; it
can permit an otherwise-safe clean outside those hours. A room with unresolved
occupancy is retried only in that room's effective window. A failed scheduler
start holds only the affected robot; mapping and saved room-profile failures block only the
affected room. Each creates a scoped Home Assistant **Repair** with a safe
explanation while unaffected compatible work continues. A late robot state
cannot clear its fault automatically. Resolve the underlying availability or
mapping problem, then use the scoped Repair flow or the dashboard's confirmed
**Recheck and resume** action. The global action rechecks every durable robot
hold, dispatch fault, and room recovery. It clears safe, stale holds and resets
abandoned attempts without crediting a clean; anything that cannot be cleared
remains held and gets a scoped Repair explaining why. The action also reports
each robot or room it could not release and what it is waiting for, and the
vacuum card shows a held robot's **Hold reason** under its status. After its
error clears, a Roborock stays held until it resumes cleaning or is docked and
charging. A tracked room error is represented by its room recovery Repair; the
generic robot-hold Repair is used only when no matching active room recovery
owns the interruption. The recheck never sends a test clean, preserves the
normal occupancy/window/battery/mode gates, and keeps the failed room due after
scheduling is explicitly resumed.

Each room now has one cadence and one ordered program: vacuum only, mop only,
vacuum then mop, or mop then vacuum. Every stage is a separate physical start
and repeats the normal occupancy and time-window checks. Roborock water
telemetry is checked only when a mop stage is ready to start. Empty or
unavailable water skips that mop stage without blocking a configured vacuum
stage or engaging the system-failure latch. Mop-capable robots without water
telemetry require an explicit one-hour **Confirm water** mobile action; cancel,
dismissal, timeout, or an unreachable notification safely skips only mopping.
For vacuum-then-mop programs, the completed vacuum remains a valid prerequisite
for 12 hours. If the mop has not started by that boundary, the same occurrence
returns to its vacuum stage before mopping can proceed; an unverified completion
time also fails safe by requiring another vacuum. Explicit mop-only and
mop-then-vacuum programs, external cleans, and a mop already running are not
changed by this freshness policy.
When a Roborock advertises independent native **Custom** cleaning, mop route,
and water-intensity controls plus a suction **Off** fan option, its mop stages
use that direct profile instead of an app routine or a combined clean mode.
The vacuum card shows the direct Custom/suction-off contract and the resolved
route and water defaults. Missing or non-concrete controls safely skip only the
mop stage; they never fall back to vacuum-and-mop cleaning.

The three manual room actions bypass cadence, desired windows, occupancy,
forecasting, configured enablement, battery thresholds, holds, and scheduler
halts. A compatible same-floor robot must be physically docked, terminally ready,
and have no active Adaptive RoboVacs job; emptying or washing at the dock is not
ready. Party Mode, observe-only mode, storage-safe mode, startup settling, and
shutdown remain non-bypassable. Mapping, profile, preflight, water approval, and
confirmed-start requirements still apply. A rejected press is audited but never
queued to start later. A fresh explicit button press does not wait for the
automatic dispatch settling interval. A manual occurrence that physically
completes becomes the room's normal cadence anchor.

Each robot card also has a **Stop and return to dock** button. It sends the
native return-to-base command and marks any tracked scheduler or manual clean
as cancelling until the robot docks, so it is never recorded as a completed
clean.

Native map and segment identifiers used for scheduling are read transiently
from the selected vacuum entity's current Home Assistant area mapping. They are
never copied into scheduler state, Repairs, or logs. The optional Q10 map-data
store separately keeps robot-reported map IDs only to display them and select a
map the robot still holds. See the
[v1.3 troubleshooting guide](docs/setup.md#v130-troubleshooting) for scheduler
hold steps.

If a scheduled Roborock room has complete live segment evidence that differs
from Home Assistant's saved mapping, the scheduler removes only targets that
are no longer reported and then opens the affected room's non-dispatching
**Recheck** Repair. It never guesses a replacement room mapping or starts that
clean automatically.

### Q10 map inspection

For compatible Roborock Q10/B01 vacuums, Adaptive RoboVacs can list robot-held
map metadata and request a read-only server-side map-data capture. It reuses
Home Assistant's existing Roborock connection; it does not require root, SSH,
a local MQTT broker, or a second Roborock login. When a map frame is returned
and parsed, the latest ten captures are stored through Home Assistant's storage
subsystem with a preview image.

This is an **inspection and map-selection aid only**. It cannot duplicate,
export, preserve, import, or write a map. Do not rely on a server-side capture
to protect robot map state. If the robot still holds a map, the vacuum card can
select that slot while docked; no cleaning command is sent. Adaptive RoboVacs
then holds scheduling until the robot is manually relocalized and the user
confirms the current Home Assistant room mapping. MapLoader is not used because
it needs root-level access to the robot filesystem.

An observed robot pause or error creates a durable per-robot scheduler hold.
The hold survives automatic idle transitions and Home Assistant restarts, so an
expected duration can never resume work after a fault. Resume with the robot's
physical controls and the scheduler continues only after it observes
`cleaning`. Cancel with the physical dock control and the scheduler observes
`returning` followed by `docked`; it records no clean credit or
duration sample, then rebases enabled room-cleaning schedules on that floor 24
hours into the future while retaining their relative spacing. A clean
already observed as complete before a later fault remains held until the robot
is observed at the dock, including when it is placed there manually. On
restart, a held docked job is treated as a completion only if Home Assistant
was offline for at least its expected clean
duration; otherwise it is treated as that physical cancellation.

From v1.4.4, durable robot settings, active-job checkpoints, holds, and learned
durations use the vacuum entity registry ID. Renaming a vacuum entity therefore
keeps its scheduler configuration and in-progress recovery state. The original
entity-ID fragment is retained only to preserve existing Adaptive RoboVacs
entity unique IDs and Home Assistant history. Store schema v6 performs this
migration during discovery; legacy identities that cannot be matched safely are
left unattached rather than assigned to the wrong robot.

Version 1.5.0 adds Store schema v7 for nullable room profile overrides and
restart-safe `manual_dashboard` occurrence metadata. Existing settings migrate
to **Robot default**, while accepted occurrences retain their exact resolved
profile across a restart.

Version 1.7.0 adds Store schema v9 for the one-time, registry-keyed Roborock
mop-profile migration. For qualifying controls, a robot's own saved
non-concrete route and water defaults become **Standard** and **Medium**.
Version 1.7.1 verifies the stable physical contract—native **Mop** mode with
suction **Off**—after those concrete settings are applied. Room overrides are
not changed because they may be shared by a different vacuum.

Version 1.8.0 adds Store schema v10. Roborock follow-up stages wait for a
same-device status sensor to leave emptying or washing and then remain ready
for the automatic dispatch settling interval. Version 1.16.5 makes that interval
three uninterrupted minutes and prevents a running occurrence stage from being
dispatched again. Version 1.16.6 also stabilises Roborock's linked operation,
fan, route, and water controls before dispatch. Dispatch faults hold only their
robot; mapping and saved profile faults block only their room.

Version 1.8.1 treats a same-device Roborock `washing_the_mop` transition as
start evidence for an accepted Mop stage. The stage remains in progress while
the robot prepares at the dock and is only credited after the usual observed
room-cleaning lifecycle.

Version 1.13.0 advances the internal scheduler Store to schema 16 and replaces
the monolithic runtime with typed commands, pure planning/recovery reducers,
independent infrastructure services, immutable snapshots, and a push-only
coordinator. See the [v1.13 migration guide](docs/migration-v1.13.0.md).

Version 1.14.0 removes bedroom-transit behavior, controls, and metadata while
retaining schema 16 and ordinary room scheduling. Existing installations clean
up obsolete settings and selectors on setup. See the
[v1.14 migration guide](docs/migration-v1.14.0.md) before upgrading.

## Performance benchmarks

Run the offline backend and Chromium benchmarks to measure evaluation,
discovery, snapshots, persistence CPU cost, event filtering/coalescing, and
floorplan updates at three synthetic scales. Reports include tail latency,
allocation peaks, event-loop delay, and optional CPU profiles. See the
[benchmark guide](docs/performance.md) for commands, scope, budgets, and baseline
comparisons. The **Performance benchmark** GitHub workflow publishes reports
for integration changes and can also be run manually.

## Releases and upgrades

Production updates are published as full GitHub Releases with semantic tags
(for example, `v1.0.5`). HACS uses the latest release tag as the deployable
version, not a moving commit from the default branch. Each release must bump
the integration version in `custom_components/adaptive_robovacs/manifest.json`,
pass the test suite, and have matching tag and release versions.

See [CHANGELOG.md](CHANGELOG.md) for the concise release index and the linked
detailed release notes.

## License

MIT. See [LICENSE](LICENSE).
