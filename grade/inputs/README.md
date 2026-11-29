# Camera conversion LUTs

Log footage (D-Log M, Apple Log) looks grey and flat until it's converted to normal colour. The grader converts it with the camera maker's own LUT, which you download once and put in this folder. The kit doesn't ship them: they're the makers' files, and the Apple one is over 6 MB.

**You don't need them to start.** Normal-colour clips and HDR (HLG) clips need no LUT. Without a LUT, a D-Log M or Apple Log clip shows on the Grade page as "needs its LUT" and is shown as normal colour until you add it; `grade.py` says the same.

| Footage | Where to get the LUT | File name the grader looks for |
|---|---|---|
| D-Log M (DJI Osmo Pocket 3 and other DJI cameras that record D-Log M) | Your camera's Downloads page on dji.com: the "D-Log M to Rec.709" LUT. DJI uses the same D-Log M curve across its cameras, so one file covers them | `DJI Osmo Pocket 3 D-Log M to Rec.709 V1.cube` |
| Apple Log (iPhone Pro models) | Apple's developer downloads (developer.apple.com/download/all/, search "Apple Log"; sign in with your Apple Account): the Apple Log profile zip. Unzip it and use the Apple Log to Rec.709 file | `AppleLogToRec709-v1.0.cube` |

The name doesn't have to match exactly. If the usual name isn't here, the grader uses any `.cube` in this folder whose name says the log and Rec.709 (for D-Log M, "D-Log M", "DLogM" or similar, plus "709"; for Apple Log, "Apple Log" or "AppleLog", plus "709"). A file for Apple Log 2 isn't picked up: the grader was built and checked with Apple's v1.0 Apple Log LUT, so check the first clips from a newer iPhone on a preview sheet.

After adding a LUT, reload the Grade page. Saved looks then get a `.cube` for that footage too.

Keep the LUTs somewhere else if you like: set `grade_luts_dir` in `studio.json` to that folder.

The `.cube` files here stay out of git (`.gitignore`). Only this README is shared.
