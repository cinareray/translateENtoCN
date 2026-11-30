---
title: "Getting started with the Sensor API"
description: Read accelerometer data and react to device motion.
author: Example Team
tags: [sensors, tutorial]
version: 2
---

# Getting started

The `SensorManager` class gives your application access to the motion sensors of the device.
Call `getDefaultSensor()` once and keep the returned object.

> **Note:** On Windows 10 build 19041 or later, the API is also available to desktop apps.

## Steps

1. Request the `ohos.permission.ACCELEROMETER` permission.
2. Register a callback with [`on()`](https://example.com/docs/sensor#on "Sensor docs").
   The callback runs on a background thread.
3. Unregister it when the screen is closed.

- [x] Works on phones
- [ ] Works on watches

| Platform | API | Notes |
|---|---|---|
| Android | `SensorManager.registerListener` | Returns a Boolean. |
| iOS | `CMMotionManager` | Uses an operation queue. |

```kotlin
val sm = getSystemService(SENSOR_SERVICE) as SensorManager
// this comment stays in English
```

See the [reference][ref] or visit https://example.com/sensors for more information.

[ref]: https://example.com/reference

<!-- internal note, not translated -->
