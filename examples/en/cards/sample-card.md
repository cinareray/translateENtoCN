---
id: cmp-examplekit-clock
type: comparison
title: "Clock native APIs: HarmonyOS Example Kit vs Windows, Android, macOS, iOS counterparts"
title_en: "Clock native APIs: HarmonyOS Example Kit vs Windows, Android, macOS, iOS counterparts"
keyword: "Clock QueryPerformanceCounter android.os.SystemClock.elapsedRealtimeNanos"
domain: examplekit
platforms:
  - harmonyos
  - windows
  - android
rows:
  - aspect: "Monotonic Time Query"
    dimension: "property-query"
    cells:
      - platform: harmonyos
        detail: "OH_Clock_GetMonotonicTime: Returns the monotonic time of the device in nanoseconds."
        api_ref: "harmonyos:clock.h#OH_Clock_GetMonotonicTime"
      - platform: windows
        detail: "QueryPerformanceCounter: Retrieves the current value of the performance counter. Differences: Windows returns ticks; divide by the value from \"QueryPerformanceFrequency\" to get seconds."
        api_ref: "QueryPerformanceCounter"
      - platform: android
        detail: "android.os.SystemClock.elapsedRealtimeNanos: Returns nanoseconds since boot, including time spent in sleep. Differences: Android includes deep sleep; available from API level 17."
        api_ref: "android.os.SystemClock.elapsedRealtimeNanos"
summary: "This card covers a clock API of HarmonyOS Example Kit. On Windows, the counter must be converted with the frequency value. On Android, the value includes sleep time."
status: source-confirmed
origin: human-reviewer
evidence:
  - type: official-doc
    ref: https://learn.microsoft.com/en-us/windows/win32/api/profileapi/nf-profileapi-queryperformancecounter
    accessed: 2026-01-01
verified_by: human-reviewer
verified_at: 2026-01-02
---

This comparison card covers the 1 native Clock APIs of HarmonyOS Example Kit, one row per API across 1 dimensions. Each platform cell names the counterpart the review accepted.

## Human sign-off

- 2026-01-02 · human-reviewer: Example Reviewer 0000
