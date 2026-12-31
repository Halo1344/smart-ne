# Changelog

## 0.1.1-alpha – 2026-12-31
- Diagnostic update after the SF3000 Hybrid Pro test: live HA report age and
  status for the primary and optional backup meter and each battery SOC.
- Specific stale/missing/unavailable/invalid-value messages distinguish the
  source. Retain the last measurement fault after recovery and count fault
  transitions since integration load. Log transitions, not every cycle.
- Diagnostics export contains the last 50 fault/change/recovery events and
  their ages and limits, without entity IDs or device names.
- No automatic re-arming, no relaxed timeouts and no change to dispatch,
  allocation, ramp, SOC limits or control interval. Existing config entry
  and existing entity unique IDs remain unchanged.
- 27 local tests: pure controller logic and fake-HA adapter/diagnostic tests.
  New version has not yet been run in real Home Assistant.

## 0.1.0-alpha – 2026-12-30
- Initial local controller, GUI config flow and options, DE/EN.
- Bidirectional multi-battery control with SOC rotation, weighting, SOC lock and configurable stages.
- Indevolt action adapter plus experimental signed number adapter.
- Dry run default, explicit arming, stale data interlocks, best-effort zero stop.
- Local tests of controller only. HA runtime and real devices not tested.
