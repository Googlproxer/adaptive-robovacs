# Changelog

All notable changes to Adaptive RoboVacs are documented here. The project uses
[Semantic Versioning](https://semver.org/). This file is the concise release
index; detailed upgrade, deployment, and validation notes for releases from
v1.3.0 onward remain in [`docs/releases`](docs/releases/).

## [1.22.2] - 2026-12-28

- Explain why **Recheck and resume** could not release a robot or room instead of
  finishing silently.
- Report what a robot error hold is waiting for now, such as docking and charging,
  instead of repeating an error that has already cleared. Show it as a
  **Hold reason** on the vacuum card.
- Refresh the test environment to Core 2026.12.3 and its native Roborock library.

Detailed notes: [`docs/releases/v1.22.2.md`](docs/releases/v1.22.2.md).

## [1.22.1] - 2026-11-16

- Honor the desired cleaning window for rooms with unavailable occupancy sensors
  in managed cleaning runs, queue rechecks and forecast previews.

Detailed notes: [`docs/releases/v1.22.1.md`](docs/releases/v1.22.1.md).

## [1.22.0] - 2026-11-09

- Exclude detections in confirmed cleaning rooms until observed docking, using
  known physical jobs when native room reporting is unavailable.
- Rebase persistent occupancy at docking and add a three-minute cooldown only
  in the robot's registry-assigned home room. Recheck unchanged sensors at both
  boundaries; preserve valid vacancy windows and existing human occupancy.
- Add Store schema 23 checkpoints, conservative interruption/restart handling,
  explicit scheduling gates and passive-heartbeat performance checks.
- Refresh CI to Python 3.14.10; retain native dependency pins matching Core.

Detailed notes: [`docs/releases/v1.22.0.md`](docs/releases/v1.22.0.md).

## [1.21.1] - 2026-11-06

- Bind passive Roborock location updates through the native Home trait. The
  map-content trait has no listener API in Core 2026.11.0's pinned library;
  v1.21.0 therefore left these rooms on ordinary occupancy handling.
- Ignore cached subscription replays and unchanged parsed frames when tracking
  location freshness. Add regression coverage using the actual pinned traits.

Detailed notes: [`docs/releases/v1.21.1.md`](docs/releases/v1.21.1.md).

## [1.21.0] - 2026-11-06

- Attribute short robot-aligned occupancy episodes through registry mappings,
  preserve vacancy anchors, and exclude robot/mixed episodes from learning.
- Keep established human occupancy, stale/ambiguous evidence and final physical
  traffic checks blocking. Expose raw and effective occupancy separately.
- Add Store schema 22 migration, passive native map listeners, bounded deadline
  wakeups and attribution performance regressions while retaining v1.20.3 caches.

Detailed notes: [`docs/releases/v1.21.0.md`](docs/releases/v1.21.0.md).

## [1.20.3] - 2026-11-06

- Reuse validated occupancy history and fingerprints during progress checkpoints;
  retain detached payloads, full restore validation and every required write.
- Encode atomic Store writes off the event loop; acknowledge completed writes,
  drain cancelled writes and preserve failed-write retryability.
- Validate directly on Home Assistant Core 2026.11.0.

Detailed notes: [`docs/releases/v1.20.3.md`](docs/releases/v1.20.3.md).

## [1.20.2] - 2026-11-05

### Changed

- Keep routine native cleaning progress durable without replanning and publishing
  the entire house on every timer increment. Full timer-driven evaluation resumes
  on the next increment after 30 seconds; safety events, timer resets, and
  uncertain jobs remain immediate.
- Compare detached durable payloads before validation and validate actual writes
  once. Retain forced checkpoints, Store validation, and write-failure retryability.
- Reuse repeated vacancy forecasts within synchronous planning and skip unchanged
  per-entity public values while retaining entity IDs and dashboard attributes.
- Add an offline active-clean and sequential timer benchmark to performance CI.

Detailed notes: [`docs/releases/v1.20.2.md`](docs/releases/v1.20.2.md).

## [1.20.1] - 2026-11-01

### Fixed

- Highlight reported water faults immediately below robot Status with an amber
  warning, the refill/refit or supply-check action, and the stored report time.
  Clear the warning after a healthy snapshot without changing water checks or
  scheduling behaviour.

Detailed notes: [`docs/releases/v1.20.1.md`](docs/releases/v1.20.1.md).

## [1.19.2] - 2026-10-31

### Fixed

- Learn battery consumption from Q10 custom vacuum stages by validating their
  native `customized` mode against the adapter's actual dispatch behaviour.
- Wait for the requested startup profile before sampling and time consumption
  from the confirmed baseline. Continue rejecting mid-clean profile changes
  and interrupted or restart-crossed measurements.

Detailed notes: [`docs/releases/v1.19.2.md`](docs/releases/v1.19.2.md).

## [1.19.1] - 2026-10-23

### Fixed

- Remove stale robot and room dispatch-fault Repairs after their durable faults
  clear, including automatic retries and subsequent Scheduler refreshes.
- Allow a robot Repair to close when its fault and hold are already cleared.
  Preserve other blockers, active work, and unreadable-storage safeguards.

Detailed notes: [`docs/releases/v1.19.1.md`](docs/releases/v1.19.1.md).

## [1.19.0] - 2026-10-22

### Added

- Managed multi-room cleaning queues with complete-program vacancy forecasts,
  deterministic room ordering, and cancellation of blocked pending rooms.
- Learned battery budgeting with a 20% finishing reserve and 25% consumption
  margin; the minimum-start setting applies once per managed run.
- Queue progress, battery-learning diagnostics, and restart-safe reservations.

Detailed notes: [`docs/releases/v1.19.0.md`](docs/releases/v1.19.0.md).

## [1.18.1] - 2026-10-13

### Fixed

- Floor-plan updates retain the card and SVG instead of replacing them, preserving
  scrolling and sensor focus. Unrelated updates are filtered and batched.
- Touch gestures scroll the whole diagram in view mode; only draggable editing
  targets suppress scrolling. Drag capture, cancellation and multi-pointer
  handling now preserve the draft and SVG throughout movement.

Detailed notes: [`docs/releases/v1.18.1.md`](docs/releases/v1.18.1.md).

## [1.18.0] - 2026-10-11

### Changed

- Added conditional remaining-vacancy forecasts, per-room horizon and stable
  vacancy fallback controls, missed-window diagnostics and separate vacuum,
  mop and full-program completion reporting.

Detailed notes: [`docs/releases/v1.18.0.md`](docs/releases/v1.18.0.md).

## [1.17.1] - 2026-09-27

### Fixed

- A managed clean whose native cleaning timer advances and then resets to zero
  no longer creates a false zero-duration dispatch fault. A timer that never
  advances still holds the schedule for review.
- Timer progress is captured from each Home Assistant state-change event and
  saved once in the active job so it survives an integration restart.

Detailed notes: [`docs/releases/v1.17.1.md`](docs/releases/v1.17.1.md).

## [1.17.0] - 2026-09-26

### Changed

- Added bounded recovery for ready, docked robots after interrupted cleans and
  retry deadlines for safe pre-start faults.

Detailed notes: [`docs/releases/v1.17.0.md`](docs/releases/v1.17.0.md).

## [1.16.9] - 2026-09-17

### Fixed

- Clock-only room projection values no longer mark a room scope as changed, so
  ordinary evaluations inside an active cleaning window do not fan out writes
  to every entity for that room.
- Occupancy, scheduling, readiness, safety, and other meaningful room changes
  remain equality-significant and continue to publish immediately.

Detailed notes: [`docs/releases/v1.16.9.md`](docs/releases/v1.16.9.md).

## [1.16.8] - 2026-09-17

### Performance

- Home Assistant state subscriptions now follow only discovered scheduler inputs,
  filter non-meaningful changes, preserve transitions in FIFO order, and coalesce
  settled scheduling evaluations.
- Ordinary evaluations no longer repeat registry discovery or unchanged Store
  writes. Discovery refreshes are coalesced around topology/capability changes,
  and immutable snapshot deltas update only affected entity scopes.
- Room Status entities now expose stable vacancy timestamps instead of changing
  elapsed-minute attributes; the bundled dashboard reconstructs the same live
  wording using one visibility-aware browser timer.
- Privacy-safe bounded diagnostics expose filtering, queue, discovery, evaluation,
  persistence, snapshot, and entity-write performance counters.

Detailed notes: [`docs/releases/v1.16.8.md`](docs/releases/v1.16.8.md).

## [1.16.7] - 2026-09-17

### Fixed

- An active room recovery now owns the robot-error Repair for its matching
  interrupted job, preventing the generic hold Repair from being recreated on
  every watched robot state change.
- Generic robot-hold Repairs remain available for orphaned, detached, or
  otherwise independent durable holds.
- Repair presentation changes do not clear the durable scheduler hold, mutate
  the interrupted job, or send a robot command.

Detailed notes: [`docs/releases/v1.16.7.md`](docs/releases/v1.16.7.md).

## [1.16.6] - 2026-09-16

### Fixed

- Roborock vacuum profiles now let the operation-mode update settle before
  writing the requested fan speed, then confirm the combined mode and fan
  state before a room clean can start.
- Native Roborock mop profiles now sequence route, operation mode, water
  intensity, and suction around the device's linked-control resets and confirm
  the complete stable profile.
- A requested vacuum or mop profile that does not converge after bounded
  retries blocks that dispatch instead of starting with different settings.

Detailed notes: [`docs/releases/v1.16.6.md`](docs/releases/v1.16.6.md).

## [1.16.5] - 2026-09-16

### Fixed

- A persisted manual occurrence whose current stage is already running can no
  longer become a new dispatch candidate during a mid-clean dock visit.
- Manual dispatch retains its immediate explicit-button path while refusing an
  active job or a vendor status that is emptying, washing, or otherwise
  servicing at the dock.
- Automatic work waits for three uninterrupted minutes of physical dock
  readiness after a completed or interrupted clean. A restart begins a fresh
  conservative interval.
- The final dispatch boundary independently verifies that the durable stage is
  pending and the robot has no active job before any adapter command is sent.

Detailed notes: [`docs/releases/v1.16.5.md`](docs/releases/v1.16.5.md).

## [1.16.4] - 2026-09-15

### Fixed

- **Recheck and resume** now inventories every durable robot hold, dispatch
  fault, and room recovery instead of requiring a current dispatch fault.
- A stable, error-free, terminally ready dock observation clears an orphaned
  hold and resets any interrupted stage to pending without completion credit or
  a physical vacuum command.
- Holds that remain unsafe now create a scoped persistent Repair with a bounded
  reason and current-state explanation. Independent blockers are rechecked even
  when another hold cannot be cleared.
- The robot Status sensor reports hold-only states as `Scheduler held` with an
  active Repair, and the dashboard confirmation now describes the global reset.

Detailed notes: [`docs/releases/v1.16.4.md`](docs/releases/v1.16.4.md).

## [1.16.3] - 2026-09-14

### Changed

- Due rooms now compete for robot capacity by oldest completed full-room clean,
  before due time, forecast confidence, and stable discovery order.
- Due rooms with no completed-clean history rank first. An older but ineligible
  room still leaves its compatible robot available to a younger eligible room.
- Fresh and persisted multi-stage candidates use the aggregate room completion;
  eligibility, safety gates, cadence, and explicit manual actions are unchanged.

Detailed notes: [`docs/releases/v1.16.3.md`](docs/releases/v1.16.3.md).

## [1.16.0] - 2026-09-08

### Added

- Room adjacency protection using saved direct floor-plan links, with per-room
  Off, Night only and Always selectors and configurable 23:00–09:00 night hours.
- Occupied and unresolved neighbours block scheduled vacuum/mop stage starts;
  room Status and robot previews explain the blocking neighbours.
- Local-time night-boundary evaluations and a final adjacency check after
  dispatch preparation. Running stages finish and manual overrides are retained.
- Store schema 18 migrates adjacency defaults while retaining jobs, room
  recoveries, floor plans and history. Saving settings/topology refreshes previews
  without dispatching.

Detailed notes: [`docs/releases/v1.16.0.md`](docs/releases/v1.16.0.md).

## [1.15.1] - 2026-09-08

### Fixed

- Restore Next clean rows by assigning the native Home Assistant row's `config`
  property instead of calling a nonexistent `setConfig` method.
- Return native card lists from the Kiosk template, preventing Auto-entities
  configuration errors when enabled rooms produce Bubble Card rows.
- Exercise the actual template subscription result type and native row interface
  in regression tests.

Detailed notes: [`docs/releases/v1.15.1.md`](docs/releases/v1.15.1.md).

## [1.15.0] - 2026-09-08

### Added

- Per-room Status sensors with activity, diagnostics, enabled state, and
  independent per-robot membership and conditional preview reasons.
- Auto-entities/Bubble Card schedule template for robot popups, with chronological
  day-and-time previews, conditional vacancy wording, and visible blocking reasons.

### Changed

- Next clean keeps its existing identity and now exposes a stable timestamp.
  Countdown updates run in the browser; window transitions only update presentation.
- Room cards lead with Status, Next clean, and Last clean. Diagnostics and duration
  rows use Status, with compatibility for the previous sensor layout.

Detailed notes and migration: [`docs/releases/v1.15.0.md`](docs/releases/v1.15.0.md).
Home Assistant activation awaits a user-initiated restart.

## [1.14.1] - 2026-09-08

### Changed

- Grouped the scheduler application into an `application/` package with focused
  module names, preserving the public `SchedulerApplication` import, scheduling
  behavior, entity IDs, and Store schema 17.
- Updated internal imports, shared clock test targets, recursive architecture
  checks, and compilation guidance for the new package layout.

Detailed notes: [`docs/releases/v1.14.1.md`](docs/releases/v1.14.1.md).
Migration: no additional migration from v1.14.0. Code installation is followed
by a separately initiated Home Assistant restart to activate the new package.

## [1.14.0] - 2026-09-07

### Added

- Room-scoped recovery for errors during scheduler or dashboard single-room
  cleans. A persistent Repair blocks the interrupted room while a safely docked,
  recovered robot can clean other eligible rooms.
- Repair confirmation permits a scheduled retry of only the unfinished stage,
  retaining completed work and clearing saved manual bypasses. Confirmation
  sends no physical command and cannot acknowledge a newer interruption.
- Schema 17 stores recovery episodes separately from mapping/profile faults and
  reconstructs matching legacy error holds from fresh observations on startup.

### Changed

- Updated the Home Assistant requirement and test environment to 2026.9.1,
  pytest-homeassistant-custom-component to 0.13.364, and CI Python to 3.14.7.

### Removed

- Removed map snapshots, automatic post-clean captures, archived previews,
  retained-map activation/confirmation controls, and their dedicated Roborock
  bridge. Upgrade deletes only the entry's obsolete archive and entities;
  outstanding map-selection holds require explicit confirmation through Repairs.

- Removed bedroom-transit label handling, the aggregate bedroom occupancy gate,
  the separate daytime restriction, and the special unresolved-occupancy rule.
- Removed the transit time selectors, configuration fields, and room attribute.
  Existing installations discard obsolete settings and retire only their own
  obsolete selectors on setup, preserving scheduler state and ordinary bedrooms.
- Adjacency remains separate future work. Previously labeled rooms follow
  ordinary room-local occupancy and desired-window rules.

Detailed notes: [`docs/releases/v1.14.0.md`](docs/releases/v1.14.0.md).
Migration: [`docs/migration-v1.14.0.md`](docs/migration-v1.14.0.md).

## [1.13.0] - 2026-09-06

### Changed

- Replaced the monolithic coordinator runtime with a typed FIFO application
  queue, pure planning and job reducers, explicit discovery/observation/gateway
  boundaries, independent infrastructure services, immutable snapshots, and a
  push-only Home Assistant coordinator.
- Moved per-entry runtime ownership to typed `ConfigEntry.runtime_data` and
  converted every platform to `CoordinatorEntity` presentation over snapshots.
- Advanced durable scheduler storage to schema 16 with validate-before-write
  migrations, registry-stable robot identities, retained unresolved legacy
  references, and storage-safe observe-only startup.
- Corrected manual room cleaning to use the documented physically-docked rule
  while preserving its non-bypassable global and adapter safety checks.
- Raised the minimum Home Assistant version to 2026.9 and added strict Ruff,
  mypy, behavioral, migration, coverage, and architecture-boundary checks.

Detailed notes: [`docs/releases/v1.13.0.md`](docs/releases/v1.13.0.md).

## [1.12.7] - 2026-09-02

### Changed

- Floor-plan editing handles and move cursors now appear only during editing.
- Room connections now route between nearest room edges using straight and
  45-degree grid-aligned segments.

Detailed notes: [`docs/releases/v1.12.7.md`](docs/releases/v1.12.7.md).

## [1.12.6] - 2026-09-02

### Changed

- Floor-plan cards now fit each diagram to the available browser height on
  wide displays, keeping room editing coordinates accurate in the centred plan.

Detailed notes: [`docs/releases/v1.12.6.md`](docs/releases/v1.12.6.md).

## [1.12.2] - 2026-09-01

### Changed

- Floor-plan sensor palette entries and marker hover text now use each source's
  Home Assistant friendly name instead of generated room/type labels.

Detailed notes: [`docs/releases/v1.12.2.md`](docs/releases/v1.12.2.md).

## [1.12.1] - 2026-09-01

### Changed

- The dedicated Floor plan dashboard tab now uses the available page width,
  and each plan canvas has an 800px minimum height for practical room layout.
- New scheduled and dashboard-manual cleans wait for the first minute after
  Home Assistant starts, allowing occupancy providers to restore live state.

Detailed notes: [`docs/releases/v1.12.1.md`](docs/releases/v1.12.1.md).

## [1.12.0] - 2026-09-01

### Added

- Per-floor visual dashboard plans with snap-to-grid room rectangles, direct
  two-way room links, and live radar/fallback occupancy-sensor markers.
- Admin-only services for atomically saving a diagram and managing direct room
  adjacency. The new durable graph and sensor placements are restart-safe.

### Changed

- Scheduler Store schema v15 adds the visual floor-plan document. This release
  does not alter cleaning eligibility; cross-room occupancy blocking remains a
  later feature built on the saved topology.

Detailed notes: [`docs/releases/v1.12.0.md`](docs/releases/v1.12.0.md).

## [1.11.5] - 2026-08-31

### Fixed

- Scheduled Roborock room preflight now safely removes only segment mappings
  disproven by a complete live segment response. The affected room requires an
  explicit non-dispatching Repair recheck before its next clean can start.

Detailed notes: [`docs/releases/v1.11.5.md`](docs/releases/v1.11.5.md).

## [1.11.4] - 2026-08-31

### Fixed

- Scheduled Roborock mop stages now revalidate an asserted water-shortage
  signal by requesting the mop when both the mop and water box remain attached.
  Other missing, unavailable, or detached water telemetry remains fail-closed.

Detailed notes: [`docs/releases/v1.11.4.md`](docs/releases/v1.11.4.md).

## [1.11.1] - 2026-08-31

### Fixed

- Radar occupancy discovery now inherits a device's labels when the occupancy
  entity has no direct labels. Direct entity labels remain authoritative.

Detailed notes: [`docs/releases/v1.11.1.md`](docs/releases/v1.11.1.md).

## [1.10.2] - 2026-08-27

### Changed

- Removed the room **Enabled** and **Ignore desired cleaning window** toggles
  from the simplified dashboard card. The public entities remain available for
  automations and advanced Home Assistant use; Cleaning period is the card's
  schedule enablement control.

Detailed notes: [`docs/releases/v1.10.2.md`](docs/releases/v1.10.2.md).

## [1.10.1] - 2026-08-27

### Fixed

- Put Cleaning period and Cleaning profile directly below room occupancy, hide
  profile overrides unless the profile is Custom, and hide detailed Desired
  bounds unless the period is Custom.
- Added the Cleaning period **Default** option for rooms inheriting both global
  Desired bounds.

Detailed notes: [`docs/releases/v1.10.1.md`](docs/releases/v1.10.1.md).

## [1.10.0] - 2026-08-27

### Added

- Every room now has a **Cleaning period** selector for Off, Night, Morning,
  Afternoon, Evening, and Custom scheduling windows.
- A room-wide **Cleaning profile** selector now provides a concise
  Robot-default view and reveals detailed per-room program, pass, and power
  overrides only when Custom is selected.

### Changed

- Existing room-level cleaning profile overrides migrate to Custom without
  changing their effective scheduling or robot requests.

Detailed notes: [`docs/releases/v1.10.0.md`](docs/releases/v1.10.0.md).

## [1.9.6] - 2026-08-27

### Changed

- Renamed the experimental Q10 interface to **map inspection**, **map capture**,
  and **map selection**. The service to release its scheduler hold is now
  `confirm_map_selection`.
- Clarified that the feature does not duplicate, preserve, import, or restore
  robot maps. It must not be treated as map protection.

Detailed notes: [`docs/releases/v1.9.6.md`](docs/releases/v1.9.6.md).

## [1.9.5] - 2026-08-25

### Changed

- Map snapshot preview choices now show only `map name - timestamp`. Snapshot
  and map identifiers remain private to the integration.

Detailed notes: [`docs/releases/v1.9.5.md`](docs/releases/v1.9.5.md).

## [1.9.4] - 2026-08-25

### Fixed

- Q10 frame parsing now treats undocumented header bytes as opaque, matching
  the current Home Assistant Roborock decoder while retaining strict packet,
  grid, LZ4, and room-record bounds.

Detailed notes: [`docs/releases/v1.9.4.md`](docs/releases/v1.9.4.md).

## [1.9.3] - 2026-08-25

### Fixed

- Q10 active-map archival now uses the firmware's read-only direct
  `MULTI_MAP` frame request rather than the unsupported per-slot `get` request.
  The response is matched to the retained slot before it can be stored.

Detailed notes: [`docs/releases/v1.9.3.md`](docs/releases/v1.9.3.md).

## [1.9.2] - 2026-08-25

### Fixed

- Q10 retained-map slot discovery now retries the robot's asynchronous,
  read-only `MULTI_MAP` list request within a bounded 15-second window. This
  matches the cloud-delayed Q10 response flow and avoids treating a delayed
  reply as an unavailable map.

Detailed notes: [`docs/releases/v1.9.2.md`](docs/releases/v1.9.2.md).

## [1.9.1] - 2026-08-25

### Fixed

- Q10 retained-map requests now subscribe to the raw response stream already
  associated with Home Assistant's authenticated Roborock session. This keeps
  the original map packet and recognises typed Q10 DPS map-list updates on
  Home Assistant 2026.8's bundled `python-roborock` runtime.
- Corrected Q10 full-map frame dimensions to use their documented wire-header
  offsets, avoiding false room-table detection during archival.

Detailed notes: [`docs/releases/v1.9.1.md`](docs/releases/v1.9.1.md).

## [1.9.0] - 2026-08-25

### Added

- Optional non-root Q10/B01 map-inspection interface. It reuses Home
  Assistant's authenticated Roborock runtime to request map data, expose
  read-only previews, and manually select a map the robot still holds. It does
  not duplicate, preserve, import, or restore maps, and it never starts a
  clean. A durable manual-confirmation hold prevents scheduler dispatch until
  the robot is relocalized and its current Home Assistant room mapping passes
  preflight.

Detailed notes: [`docs/releases/v1.9.0.md`](docs/releases/v1.9.0.md).

## [1.8.2] - 2026-08-25

### Fixed

- A zero-minute result from a vacuum's native cleaning-time sensor now fails
  scheduler, dashboard manual, and Home Assistant robot-control room cleans.
  The clean is not credited, its pending scheduler stage remains due, and only
  the affected robot is held for a Repair recheck. Native-app cleans remain
  untracked.

Detailed notes: [`docs/releases/v1.8.2.md`](docs/releases/v1.8.2.md).

## [1.8.1] - 2026-08-21

### Fixed

- Roborock Mop stages now recognise the discovered same-device
  `washing_the_mop` transition as positive start evidence. This prevents the
  two-minute raw-vacuum confirmation from incorrectly faulting while Rob
  prepares the mop at the dock before room cleaning begins.

Detailed notes: [`docs/releases/v1.8.1.md`](docs/releases/v1.8.1.md).

## [1.8.0] - 2026-08-21

### Fixed

- Roborock clean stages now wait through post-dock emptying and mop-washing,
  then require ten uninterrupted seconds of confirmed readiness before a new
  command is sent. Delayed ordered programs resume their exact pending stage.
- Dispatch and start-confirmation failures now hold only the affected robot;
  mapping and saved-profile failures block only the affected room. Other
  compatible robots and rooms remain schedulable.

### Changed

- Store schema v10 migrates the former global scheduler fault into a
  registry-keyed robot fault and adds durable room-scoped configuration faults.
  Repairs and dashboard status now report the affected scope rather than a
  scheduler-wide halt.

Detailed notes: [`docs/releases/v1.8.0.md`](docs/releases/v1.8.0.md).

### Added

- Added this central changelog as the release-history index.

## [1.7.3] - 2026-08-20

### Fixed

- Prevented stale or cancellation-rebased room deferrals from pushing a room's
  next due time beyond its configured cleaning cadence.

Detailed notes: [`docs/releases/v1.7.3.md`](docs/releases/v1.7.3.md).

## [1.7.2] - 2026-08-20

### Changed

- Dashboard cards now batch Home Assistant updates to one visible animation
  frame, pause unnecessary work while a browser tab is hidden, and update only
  native rows affected by a state change.
- Dashboard discovery now builds one shared entity index per state snapshot and
  recreates a nested card only when its own visible structure changes.
- Scheduler evaluations publish one final entity projection instead of an
  intermediate discovery projection followed by the final result.

Detailed notes: [`docs/releases/v1.7.2.md`](docs/releases/v1.7.2.md).

## [1.7.1] - 2026-08-20

### Fixed

- Corrected Roborock native mop-only preparation for linked Home Assistant
  controls. Concrete route and water settings are prepared first, then native
  **Mop** and suction **Off** are applied and confirmed before dispatch.
- The 30-second mop-profile deadline now includes service-call latency and
  safely skips only mopping on timeout or a profile-write failure, rather than
  raising a scheduler-wide fault.

### Changed

- Rob's dashboard now describes the verified physical contract as **Mop mode
  with suction off**. The existing one-time route/intensity migration remains
  unchanged.

Detailed notes: [`docs/releases/v1.7.1.md`](docs/releases/v1.7.1.md).

## [1.7.0] - 2026-08-20

### Fixed

- Qualifying Roborock mop stages now use native **Custom** cleaning with
  suction **Off** and explicit, verified route and water-intensity controls.
  They never select Mop, Mop-only, or Vacuum-and-mop on this path.
- The direct profile is retried for 30 seconds and safely skips only mopping
  when it cannot be confirmed. Ordered programs retain their completed vacuum
  stage and never repeat it.

### Changed

- Store schema v9 records a one-time, registry-keyed migration from Rob's
  non-concrete route and water defaults to Standard and Medium. Room overrides
  are preserved unchanged.

Detailed notes: [`docs/releases/v1.7.0.md`](docs/releases/v1.7.0.md).

## [1.6.11] - 2026-08-20

### Fixed

- Mop stages now confirm an exact Mop-only operating mode before starting. If
  the robot cannot settle in that mode within 30 seconds, only mopping is
  skipped; combined vacuum-and-mop cleaning is never started in its place.
- A shared Roborock operation/mop selector can no longer overwrite Mop-only
  with a saved combined-mode value. This applies to standalone mop runs and
  the mop stage of Vacuum then mop programs.

## [1.6.10] - 2026-08-19

### Fixed

- Corrected the Roborock Q10 transport mapping for **Fast** and **Daily**
  cleaning depth. The dashboard order remains Fast, Daily, Fine, while Fast
  now sends line 1 and the observed fastest Daily clean sends line 0.

Detailed notes: [`docs/releases/v1.6.10.md`](docs/releases/v1.6.10.md).

## [1.6.9] - 2026-08-17

### Fixed

- Separated non-dispatching scheduler-halt recovery from readiness checks for a
  future clean. A docked or already-cleaning vacuum can now clear a stale halt,
  while battery, occupancy, mapping, adapter, and profile checks still apply
  before the next dispatch.
- Added actionable reasons when a halt cannot be cleared.

Detailed notes: [`docs/releases/v1.6.9.md`](docs/releases/v1.6.9.md).

## [1.6.8] - 2026-08-17

### Fixed

- Allowed scheduler-halt recovery while the affected vacuum is already
  cleaning, without interrupting or incorrectly crediting an unconfirmed room
  clean.
- Exposed untracked native-app cleaning as `native_app_assumed`.

Detailed notes: [`docs/releases/v1.6.8.md`](docs/releases/v1.6.8.md).

## [1.6.7] - 2026-08-17

### Fixed

- Corrected Home Assistant Repair flows so opening a Repair does not treat the
  initial form as confirmation and clear the issue.

Detailed notes: [`docs/releases/v1.6.7.md`](docs/releases/v1.6.7.md).

## [1.6.6] - 2026-08-14

### Added

- Added a per-robot **Stop and return to dock** control that preserves
  cancellation semantics until the robot is observed docked.

### Changed

- Removed the legacy room carpet/no-mopping toggle in favour of explicit
  programs and room mop controls. Store schema v8 removes the retired setting.

Detailed notes: [`docs/releases/v1.6.6.md`](docs/releases/v1.6.6.md).

## [1.6.5] - 2026-08-14

### Changed

- Made dashboard manual room cleans explicit user overrides. They require a
  compatible, docked robot and retain Party Mode and observe-only safeguards,
  but bypass normal scheduler timing and eligibility gates.

Detailed notes: [`docs/releases/v1.6.5.md`](docs/releases/v1.6.5.md).

## [1.6.4] - 2026-08-14

### Added

- Added Roborock Q10 custom-clean support for the native **Max+** fan-speed
  value, with a safe persisted downgrade to Max after a rejected or
  unconfirmed Max+ start.

Detailed notes: [`docs/releases/v1.6.4.md`](docs/releases/v1.6.4.md).

## [1.6.3] - 2026-08-14

### Fixed

- Corrected the initial Q10 Cleaning Depth default to **Daily** while
  preserving an intentional later **Not configured** choice.

Detailed notes: [`docs/releases/v1.6.3.md`](docs/releases/v1.6.3.md).

## [1.6.2] - 2026-08-14

### Added

- Added Q10 **Cleaning Depth** defaults and room overrides: Fast, Daily, and
  Fine. The selected depth is encoded into the transient custom-clean profile.

Detailed notes: [`docs/releases/v1.6.2.md`](docs/releases/v1.6.2.md).

## [1.6.1] - 2026-08-14

### Fixed

- Added safe recovery for an unstarted scheduled Q10 occurrence whose saved
  profile is no longer supported while the assigned robot is docked.

Detailed notes: [`docs/releases/v1.6.1.md`](docs/releases/v1.6.1.md).

## [1.6.0] - 2026-08-14

### Added

- Added one-command native two-pass room cleaning for compatible Roborock
  Q10/B01 vacuums using their custom-clean protocol.

Detailed notes: [`docs/releases/v1.6.0.md`](docs/releases/v1.6.0.md).

## [1.5.2] - 2026-08-14

### Changed

- Removed the redundant room-card manual-request status row while retaining
  the backend audit and normal cadence updates.

Detailed notes: [`docs/releases/v1.5.2.md`](docs/releases/v1.5.2.md).

## [1.5.1] - 2026-08-14

### Fixed

- Scoped profile validation to the current physical operation, so stale
  mop-only values cannot block a vacuum stage.

Detailed notes: [`docs/releases/v1.5.1.md`](docs/releases/v1.5.1.md).

## [1.5.0] - 2026-08-14

### Added

- Added inherited robot defaults and exact room-level cleaning profiles.
- Added safety-gated manual clean, vacuum-only, and mop-only room actions,
  completing GitHub issue #4. Store schema v7 made profiles and manual
  occurrences restart-safe.

Detailed notes: [`docs/releases/v1.5.0.md`](docs/releases/v1.5.0.md).

## [1.4.4] - 2026-08-13

### Fixed

- Hardened restart recovery, registry-stable robot identity, duration
  forecasting, Store validation, and config-entry shutdown behaviour.

Detailed notes: [`docs/releases/v1.4.4.md`](docs/releases/v1.4.4.md).

## [1.4.3] - 2026-08-13

### Fixed

- Completed mop-capability discovery for late-loading vendor mode selectors.

Detailed notes: [`docs/releases/v1.4.3.md`](docs/releases/v1.4.3.md).

## [1.4.2] - 2026-08-13

### Fixed

- Added a bounded, non-dispatching post-start capability refresh for vendor
  entities that become available after watcher registration.

Detailed notes: [`docs/releases/v1.4.2.md`](docs/releases/v1.4.2.md).

## [1.4.1] - 2026-08-13

### Fixed

- Made cleaning-program and profile controls refresh from live adapter
  capabilities after entity setup.

Detailed notes: [`docs/releases/v1.4.1.md`](docs/releases/v1.4.1.md).

## [1.4.0] - 2026-08-13

### Added

- Added water-aware ordered cleaning programs, independent vacuum/mop pass
  settings, and restart-safe multi-stage occurrences.
- Added authoritative water checks and fail-closed one-hour confirmation for
  mopping without water telemetry.

Detailed notes: [`docs/releases/v1.4.0.md`](docs/releases/v1.4.0.md).

## [1.3.2] - 2026-08-13

### Fixed

- Restored translated content and actionable context in Home Assistant Repair
  dialogs.

Detailed notes: [`docs/releases/v1.3.2.md`](docs/releases/v1.3.2.md).

## [1.3.1] - 2026-08-13

### Fixed

- Corrected late-loading vendor capability discovery so controls such as fan
  speed appear without another restart.

Detailed notes: [`docs/releases/v1.3.1.md`](docs/releases/v1.3.1.md).

## [1.3.0] - 2026-08-13

### Added

- Added typed generic and Roborock adapter contracts, native two-pass
  capability, room pass controls, scheduler-wide dispatch-failure halting,
  Home Assistant Repairs, and robot fan-speed selection.

Detailed notes: [`docs/releases/v1.3.0.md`](docs/releases/v1.3.0.md).

## Earlier tagged releases

The repository retains these releases as Git tags. They predate the detailed
release-note files above.

- [1.2.1](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.2.1) (2026-08-11): fixed docked scheduler completion.
- [1.2.0](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.2.0) (2026-08-10): added per-room daily cleaning windows.
- [1.1.1](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.1.1) (2026-08-10): shortened target-card entity labels.
- [1.1.0](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.1.0) (2026-08-10): split the dashboard into global, robot, and room cards.
- [1.0.11](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.0.11) (2026-08-08): added desired cleaning windows.
- [1.0.10](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.0.10) (2026-08-08): used observed physical recovery for held cleans.
- [1.0.9](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.0.9) (2026-08-08): held scheduling after robot pauses and errors.
- [1.0.8](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.0.8) (2026-08-08): simplified unresolved-room countdowns.
- [1.0.7](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.0.7) (2026-08-08): added room retry behaviour after dispatch failures.
- [1.0.6](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.0.6) (2026-08-08): simplified next-clean countdowns.
- [1.0.5](https://github.com/Googlproxer/adaptive-robovacs/tree/v1.0.5) (2026-08-08): improved safe room-status reporting.
- [1.0.4](https://github.com/Googlproxer/adaptive-robovacs/tree/1.0.4) (2026-08-08): added tracking for Home Assistant-initiated manual room cleans.
