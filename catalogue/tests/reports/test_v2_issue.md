### Camera

Alpha 7 IV (ILCE-7M4)

### Firmware

6.02

### What you applied

My card: Big 6 and two made-up modules

### Result

Works

### What you saw

The key opens the Big 6 Home Screen.
My serial: [serial removed]

### The app's report

Arcane Lantern Patch Kit 0.0.0 (build 00000000000000000000000000000000; engine 0.5.0; catalogue fedcba9876543210) on windows
Camera: Alpha 7 IV (ILCE-7M4), firmware 6.02 (read from the camera), PAL, dial on MOVIE at the start
Loader: 1.8 (build 0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f), installed
Chose: My card: Big 6 and two made-up modules
Run: Reading the loader's report, ended "Finished" after 1 of 1 steps
Steps:
1. Read the report over USB
What the camera did:
- big6 (big6_v1): applied
- example-menu: applied
- example-step: refused (a check before the write did not pass)

```alreport
{"format":"alreport/2","spec":"d948e4ab5789661ea7611cb919610fb5","app":"0.0.0","build":"00000000000000000000000000000000","engine":"0.5.0","catalogue":"fedcba9876543210","kind":"test","result":"works","demo":false,"date":"2026-12-13","model":"ILCE-7M4","firmware":"6.02","identity":"read","video":"pal","start":"movie","route":"card","items":[{"feature":"big6","design":"big6_v1","file":"0123456789abcdef","module":"big6-v1","outcome":"applied"},{"feature":"example-menu","design":null,"file":null,"module":"example-menu-v1","outcome":"applied"},{"feature":"example-step","design":null,"file":null,"module":"example-step-v1","outcome":"refused","reason":"a check before the write did not pass"}],"choice":"My card: Big 6 and two made-up modules","steps":"1/1","ended":"finished","session":"1a2b3c4d","loader":{"version":"1.8","build":"0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f","state":"installed","core_api":4},"probe":null}
```

Log (last 2 lines):
```text
module big6-v1: applied
module example-step-v1: refused
```
