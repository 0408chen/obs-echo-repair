# OBS Echo Repair

Offline batch processing for a recording that contains a quieter copy of the same sound at a stable delay. A template match, a direction test and a post-encode check guard each repair. The program works on the two stereo channels separately and stream-copies the video. It has no OBS integration or telemetry.

**[中文实操手册 · 从预防、复现到验收](RUNBOOK.zh-CN.md)** · [MIT](LICENSE) · Independent project, unaffiliated with OBS Studio.

## First check the tracks

Play each track in isolation. If a clean track exists, select or remux it. If the problem occurs only while monitoring, first check your playback routing. Use this tool for a repeat already mixed into one audio stream. Keep the original recording.

## Requirements

- 64-bit Python 3.11 or 3.12, NumPy and a local FFmpeg installation with both `ffmpeg` and `ffprobe` on PATH. Use a full build including native AAC, the hash muxer and `ebur128` true-peak metering. [FFmpeg downloads](https://ffmpeg.org/download.html).
- The source archive contains no external runtime, binaries, OBS configuration, media or logs. Installation can require network access. Processing uses local files only. Use trusted local inputs and an up-to-date FFmpeg.
- Tested on Windows x64 with Python 3.12. The primary CLI and logs use Chinese. Other operating systems have not been verified.

In PowerShell, open the extracted directory containing `repair.py` and run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ffmpeg -version
ffprobe -version
.\.venv\Scripts\python.exe -B -X utf8 -m unittest -v
```

After setup, drop a file or folder on `scan.cmd` to scan or `repair.cmd` to try profile A with tone compensation off. The scripts expect the local virtual environment. Use the CLI for other modes.

## Quick start

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python repair.py --scan ".\clips"
& $python repair.py --scan --profile b ".\clips\example.mp4"
& $python repair.py --scan --profile flat ".\clips\example.mp4"
& $python repair.py --repair --profile a ".\clips\example.mp4"
```

Start with one file. Compare the result with the original at the same loudness. After confirming a profile, replace the example path with a folder containing similar originals. Process each file from its original. Avoid stacking filters.

| Option | Effect |
| --- | --- |
| No mode or `--scan` | Reports a match, skip or failure. Writes a local CSV and no video. |
| `--repair` | Detects first. Only matching recordings with a clear direction and validated output are published. |
| `--profile a`, `b`, `flat` | A and B model two different filtered paths. Flat models an unfiltered copy with nominal gain 0.35. Each profile estimates delay per file. A is the default. |
| `--tone half` or `--tone standard` | Optional whole-mix EQ with profile A and repair mode only. The default is off. Prefer off unless a matched reference supports the change. |
| `--peak-only` | Separate operation. Reduces static gain only if the input exceeds 0 dBTP. No echo detection or repair. Clipped detail cannot be recovered. |
| `--output-dir DIR` | Overrides the normal sibling `EchoRepair` folder. All inputs must have the same parent in this mode. |
| `--log-dir DIR`, `--names` | Defaults to `echo-logs` under the working directory. Names in the CSV are opt-in. The console shows local names. |

The default output for `clip.mp4` is `EchoRepair/clip.echo-a-off.mp4`. Existing targets, output subfolders and recognized result suffixes are skipped. For scan, temporary storage is in the log directory. For repair, allow roughly 1.38 GB per stereo hour plus a new copy of the video on the output disk. Non-Windows publishing requires support for hard links within the output filesystem.

The CSV status values are 匹配 (match), 完成 (written), 跳过 (skipped) and 失败 (failed). Exit code 0 includes intentional skips, 1 indicates a processing failure, and 2 denotes a usage or setup error. Check the CSV even on success.

## Limits

- MP4, MOV or MKV with exactly one video and one 48 kHz mono or stereo audio stream. Additional streams cause a skip. Echo detection needs at least 8 seconds and five non-quiet windows. The search spans 25–180 ms. A skip can mean insufficient evidence.
- Delay drift, multiple echoes, equal-strength copies, intentional music effects, room reverb, clipping and lip-sync errors need different treatment. A matched pattern can also occur naturally. Listen before accepting a batch.
- The output uses lossy AAC. A copied picture stream is verified by SHA-256. Timestamps, stream layout and true peak are checked. Echo mode also remeasures the encoded result at the original delay. See the [runbook](RUNBOOK.zh-CN.md) for gates and limitations.
- The media retains content, may retain identifying container metadata and uses the original stem. It is **not anonymized**. Never share recordings, OBS exports, terminal screenshots or logs without separate review.

## Reproducible checks and release

`python -B -m unittest -v` synthesizes noise bursts and video locally. Media tests are skipped when FFmpeg or FFprobe is missing. The signal tests cover both delay directions, all three templates, clean audio, silence, short input and optional EQ. The media tests cover the default scan, multi-track refusal, peak-only processing, output validation and repeat runs.

`python -B build_release.py` creates `obs-echo-repair-source.zip` in the working directory using a fixed list of text files and stable ZIP metadata. It refuses to replace an existing ZIP. Review the file contents before distribution. A file allowlist cannot prevent sensitive data from entering an edited file. Install third-party dependencies under their own terms. See [FFmpeg legal information](https://ffmpeg.org/legal.html) and [NumPy licensing](https://numpy.org/doc/stable/license.html).

## Related work

- [audio-echo-fix](https://github.com/mdafer/audio-echo-fix) also targets fixed repeats in recorded media. Its [documented workflow](https://github.com/mdafer/audio-echo-fix/blob/6b9f5dab11bc31e9e22cde8d074608525df719b3/README.md) offers delay overrides and previews, with mono processing. This project retains independent stereo channels.
- [SpeexDSP](https://github.com/xiph/speexdsp) has acoustic echo cancellation with a separate playback reference. [NARA-WPE](https://github.com/fgnt/nara_wpe) targets speech dereverberation.
- [OBS application audio capture](https://obsproject.com/kb/application-audio-capture-guide) and [multi-track recording](https://obsproject.com/kb/multiple-audio-track-recording-guide) cover prevention.

These are references only. No third-party project code is bundled.
