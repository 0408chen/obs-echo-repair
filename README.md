# OBS Echo Repair · 录屏重声修复工具

**录好的视频里，角色说一句话，紧接着又轻轻响一遍？** 如果同一声音的两份副本已经混进一条音轨，移动整条音轨只会改变口型同步。OBS Echo Repair 会逐个检测视频，估算两声的间隔和强弱顺序，尝试减弱其中较轻的一声。

[中文操作手册](RUNBOOK.zh-CN.md) · [English](#english) · [下载源码 ZIP](https://github.com/0408chen/obs-echo-repair/archive/refs/heads/main.zip) · [MIT 许可证](LICENSE)

## 先判断你的录像适不适合

| 你遇到的情况 | 建议 |
| --- | --- |
| 对白、脚步、菜单点击声都像重复了一遍，两声的间隔比较固定 | 先用本工具扫描一段，确认匹配后试修 |
| 有多条音轨，单独播放其中一条就很清楚 | 优先保留干净的音轨，避免再次编码 |
| 只有录制时听见两遍，回放文件正常 | 检查 OBS 监听和声卡直通 |
| 声音只出现一次但和画面不同步，或声音像在房间里拖着长尾 | 分别排查同步与混响，本工具主要处理固定延迟的重复声 |

支持 **MP4、MOV、MKV**。文件需要恰好一路视频和一路 48 kHz 单声道或立体声音频。重声检测至少需要 8 秒有效素材，搜索范围为 25–180 毫秒。遇到多轨、额外字幕流、信号不足或无法判断哪一声更弱时，程序会跳过并记录原因。

## Windows 快速上手

1. 解压源码，安装 64 位 Python 3.12 和[完整版 FFmpeg](https://ffmpeg.org/download.html)，确保命令行能找到 `ffmpeg` 和 `ffprobe`。
2. 在有 `repair.py` 的目录打开 PowerShell，首次使用时运行下面四行。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
ffmpeg -version
ffprobe -version
```

3. 把一段**原始录像**拖到 `scan.cmd`，查看检测结果。匹配后，再把同一段原片拖到 `repair.cmd`。默认使用模板 A，音色补偿关闭。
4. 在原片旁的 `EchoRepair` 文件夹找到成片。先对比对白、音乐和左右方向感，确认效果后再拖入文件夹批量处理。原片和同名结果都不会被覆盖。

两个拖放入口使用同一套默认参数。若能听到重复声但模板 A 没有匹配，先用下面的命令尝试另一种频响模板 B，或用 `flat` 检测单纯的延迟副本。将示例路径换成自己的文件。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py repair.py --scan --profile b ".\clips\example.mp4"
& $py repair.py --scan --profile flat ".\clips\example.mp4"
# 模板 B 匹配后，先修复一个文件
& $py repair.py --repair --profile b ".\clips\example.mp4"
# 试听确认适用后，再处理整个文件夹
& $py repair.py --repair --profile b ".\clips"
```

## 处理效果与隐私

- **保留游戏里的左右定位。** 左右声道分别处理，不合并为单声道。视频画面直接复制，音频重新编码为 AAC。
- **输出前自动检查。** 核对画面码流、时长、真峰值和原延迟处的重复特征。检测结果只反映模板匹配情况，单条混合音轨无法保证完整还原。
- **离线处理。** 安装依赖后，处理过程无需联网。仓库只提供源码、参数和文档。测试脚本在本地生成临时信号，无需下载或提交录像。
- **分享前另行检查隐私。** 默认 CSV 不含片名，终端和输出文件仍可能显示原文件名，成片也可能保留容器元数据。反馈问题时请勿公开私人录屏、OBS 配置或带个人信息的日志。

**预防下一次重声**　让同一游戏只通过一条采集路径进入主轨。使用游戏音频采集时，禁用重复的桌面和应用音频，关闭不必要的监听。再单独保留一条纯游戏音轨。具体设置和排查顺序见[中文操作手册](RUNBOOK.zh-CN.md)。

本项目独立开发，与 OBS Studio 官方无隶属关系。

---

## English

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
