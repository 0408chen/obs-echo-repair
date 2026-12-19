"""Offline detection and attenuation of one stable delayed copy in a mixed recording."""
import argparse
import csv
import json
import mmap
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
import numpy as np

BASE = Path(__file__).resolve().parent
FF = 'ffmpeg'
PROBE = 'ffprobe'
SR = 48000
N = 131072
REF = 3293
OUT = 'EchoRepair'
EXT = {'.mp4', '.mov', '.mkv'}
TONES = ('off', 'half', 'standard')
PROFILES = ('a', 'b', 'flat')
rfft, irfft = np.fft.rfft, np.fft.irfft
FREQ = np.fft.rfftfreq(N, 1/SR)
BASS = (FREQ >= 120) & (FREQ < 250)
WEIGHT = np.interp(FREQ, [0, 250, 600, 12500, 14500, 24000], [0, 0, 1, 1, 0, 0])


def load_profile(name):
    if name == 'flat':
        return np.array([.35]), 0
    length, anchor = {'a': (990, 243), 'b': (900, 200)}[name]
    taps = np.loadtxt(BASE / ('filter-' + name + '.txt')).ravel()/4000
    if (len(taps) != length or not np.isfinite(taps).all()
            or not .05 <= np.max(abs(rfft(taps, 262144))) < .65):
        raise ValueError('滤波系数无效，请检查源码包')
    return taps, anchor


def bass_match(logpowers, h):
    """在已检出的延迟处单独回归低频梳状起伏。去掉平滑谱形，降低乐曲音高的影响。"""
    template = 2*np.log(abs(1+h[BASS]))
    window = np.hanning(len(template))
    poly = np.polynomial.legendre.legvander(np.linspace(-1, 1, len(template)), 4)
    fit = np.linalg.lstsq(poly*window[:, None], template*window, rcond=None)[0]
    weights = (template-poly@fit)*window**2
    denom = weights @ template
    if denom < 1e-6 or len(logpowers) < 5:
        return 0., 0.
    values = np.asarray(logpowers) @ (weights/denom)
    score = float(np.median(values))
    consistency = float(np.mean(values > .35))
    # 只允许降低原有抵消强度。音高持续变化时要求多个窗口共同支持。
    amount = np.clip((score-.35)/.5, 0, 1)*np.clip((consistency-.50)/.22, 0, 1)
    return score, float(amount)


def tone_response(n, tone):
    """由试听曲线设计 1441 点对称 FIR，移除 720 点群延迟，无需 SciPy。"""
    if tone == 'off':
        return 1.
    freq = [0,180,250,315,400,500,630,800,1000,1250,1600,2000,2500,3150,4000,5000,6300,8000,10000,SR/2]
    db = np.array([0,0,.5,0,.4,1.4,4.7,6,5.2,2.8,3.6,1.7,-1,-.9,-1.8,-.2,.9,0,0,0])
    strength = {'half': .5, 'standard': 1.}[tone]
    half = round(.015*SR)
    grid = 2048
    gains = np.interp(np.linspace(0, SR/2, grid+1), freq, 10**(db*strength/20))
    impulse = np.roll(irfft(gains), half)[:2*half+1]*np.kaiser(2*half+1, 6)
    return rfft(np.roll(np.pad(impulse, (0,n-len(impulse))), -half)).real


class Skip(Exception):
    pass


def run(*cmd):
    p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise RuntimeError(f'{Path(cmd[0]).stem} 退出码 {p.returncode}，请检查输入和编解码支持')
    return p.stdout


def probe(path):
    data = json.loads(run(PROBE, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', path))
    streams = data.get('streams', [])
    videos = [s for s in streams if s['codec_type'] == 'video']
    tracks = [s for s in streams if s['codec_type'] == 'audio']
    if len(videos) != 1 or len(tracks) != 1 or len(streams) != 2:
        raise Skip(f'视频流 {len(videos)}，音轨 {len(tracks)}，总流数 {len(streams)}，只处理单画面单音轨')
    a = tracks[0]
    if a.get('sample_rate') != '48000' or a.get('channels') not in (1, 2):
        raise Skip('仅适用 48 kHz 单声道或立体声')
    info = data['format']
    offset = float(a.get('start_time', 0)) - float(info.get('start_time', 0))
    return videos[0], a, float(info['duration']), offset


def response(n, lag, factor, profile):
    taps, anchor = profile
    kernel = np.zeros(n)
    pos = lag - anchor
    kernel[pos:pos+len(taps)] = taps * factor
    return rfft(kernel)


def projection(x, profile):
    """Returns per-window delay scores, sample offsets and low-frequency evidence."""
    # 实倒谱保留重复路径的频率响应。只在模板对应的频带寻找稳定的时延。
    if len(x) < SR*8:
        raise Skip('短于 8 秒，无法可靠判断')
    count = min(64, 1 + (len(x)-N)//(N//3))
    win = np.hanning(N)
    weight = WEIGHT
    ref = response(N, REF, 1, profile)
    norm = np.sum(irfft(ref*weight)**2)
    values, frames, lows = [], [], []
    for i in np.linspace(0, len(x)-N, count, dtype=int):
        y = x[i:i+N].T
        if np.std(y) < .0003:
            continue
        s = rfft(y*win)
        logp = np.log(np.abs(s)**2 + 1e-10).mean(axis=0)
        values.append(np.roll(irfft(logp * weight**2 * ref.conj()), REF)[1200:8641] / norm)
        frames.append(i)
        if np.mean(abs(s[:, BASS])**2) > 1e-4:
            lows.append(logp[BASS])
    if len(values) < 5:
        raise Skip('有效声音过少')
    return np.array(values), frames, lows


def detect(x, profile):
    scores, frames, lows = projection(x, profile)
    win = np.hanning(N)
    k = int(np.argmax(np.median(scores, axis=0)))
    lag = k + 1200
    scale = float(np.median(scores[:, k]))
    stable = float(np.mean(scores[:, k] > .32))
    msg = f'特征延迟 {lag/48:.3f} ms，匹配系数 {scale:.2f}，稳定窗口 {stable:.0%}'
    if not (.48 <= scale <= 1.48 and stable >= .77):
        raise Skip('所选模板未稳定匹配。' + msg)
    # 倒谱不区分哪一路更强。比较两个方向对起音前后短时能量的影响。
    factor = float(np.clip(scale, .6, 1.12))
    h = response(N, lag, factor, profile)
    w = np.interp(np.fft.rfftfreq(N, 1/SR),
                  [0, 120, 500, 2000, 9000, 14500, 17000], [0, 0, .2, .65, 1, .9, 0])
    changes = []
    for i in frames[::max(1, len(frames)//20)]:
        s = rfft(x[i:i+N].mean(axis=1)*win)*w
        def level(spec):
            z = irfft(spec)[N//4:3*N//4].reshape(-1, 512)
            return 10*np.log10(np.mean(z*z, axis=1)+1e-11).mean()
        baseline = level(s)
        changes.append([level(s/(1+h.conj()))-baseline, level(s/(1+h))-baseline])
    losses = np.mean(changes, axis=0)
    early = bool(losses[0] < losses[1])
    if min(losses) > -.045 or abs(losses[0]-losses[1]) < .12:
        raise Skip('检测到相似特征，但无法可靠判断强弱顺序。' + msg)
    msg += '，压低' + ('先出现' if early else '后出现') + '的弱声'
    low_score, bass = bass_match(lows, h)
    msg += f'，低频匹配系数 {low_score:.2f}，低频抵消比例 {bass:.0%}'
    return lag, factor, early, bass, scale, msg


def filter_audio(x, lag, scale, early, bass, tone, profile):
    """逆滤波和音色补偿合在一次 FFT。反向遍历处理弱声滞后，保留两侧原始上下文。"""
    n = 262144
    past = 4096
    future = past + 18*(lag+len(profile[0]))
    block = n-past-future
    h = response(n, lag, scale, profile)
    if bass < 1:
        # 250 到 500 Hz 平滑过渡到全量抵消，250 Hz 以下用单独测得的比例。
        u = np.clip((np.fft.rfftfreq(n, 1/SR)-250)/250, 0, 1)
        h *= bass+(1-bass)*.5*(1-np.cos(np.pi*u))
    kernel = tone_response(n, tone)/(1+h.conj())
    data = x if early else x[::-1]
    peak = 0.
    context = np.zeros((past, x.shape[1]), dtype='f')
    for i in range(0, len(data), block):
        end = min(i+block, len(data))
        buf = np.concatenate((context, data[i:i+block+future]))
        context = buf[end-i:end-i+past].copy()
        y = irfft(rfft(buf.T, n=n)*kernel)[:, past:past+end-i].T
        if not np.isfinite(y).all():
            raise RuntimeError('音频中存在无效采样')
        data[i:end] = y
        peak = max(peak, float(np.max(abs(y))))
    gain = min(1., .84/max(peak, 1e-8))
    if gain < 1:
        for i in range(0, len(x), n):
            x[i:i+n] *= gain
    return 20*np.log10(gain)


def true_peak(path):
    p = subprocess.run([FF, '-nostdin', '-hide_banner', '-nostats', '-xerror', '-i', path,
                        '-map', '0:a:0', '-af', 'ebur128=peak=true:framelog=verbose',
                        '-f', 'null', '-'], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    result = re.findall(rb'Peak:\s+([-0-9.]+|-inf) dBFS', p.stderr)
    if p.returncode or not result:
        raise RuntimeError('音轨解码或真峰值检查失败，需含 ebur128 和真峰值支持的 FFmpeg')
    return float(result[-1])


def video_hash(path):
    digest = run(FF, '-v', 'error', '-nostdin', '-xerror', '-i', path,
                 '-map', '0:v:0', '-c:v', 'copy', '-f', 'hash', '-hash', 'sha256', 'pipe:1')
    if not re.fullmatch(rb'SHA256=[0-9a-f]{64}', digest.strip()):
        raise RuntimeError('未能核对视频码流')
    return digest.strip()


def verify(src, candidate, original):
    video, track, duration, offset = original
    v2, a2, dur2, off2 = probe(candidate)
    if (any(video.get(k) != v2.get(k) for k in ('codec_name', 'width', 'height', 'nb_frames'))
            or track['channels'] != a2['channels'] or abs(duration-dur2) > .08
            or abs(offset-off2) > .045 or
            ('duration' in track and 'duration' in a2
             and abs(float(track['duration'])-float(a2['duration'])) > .08)):
        raise RuntimeError('输出时长、帧数、通道或时间戳检查失败')
    peak = true_peak(candidate)
    if not np.isfinite(peak) or peak >= 0:
        raise RuntimeError(f'输出真峰值 {peak:.1f} dBTP，未通过检查')
    if video_hash(src) != video_hash(candidate):
        raise RuntimeError('画面码流发生变化，取消输出')
    return peak


def publish(candidate, target):
    # Same filesystem. Never replace an existing file, even after a concurrent run.
    if os.name == 'nt':
        candidate.rename(target)
    else:
        os.link(candidate, target)


def decode(src, pcm, ch, track):
    run(FF, '-v', 'error', '-nostdin', '-xerror', '-n', '-i', src,
        '-map', '0:a:0', '-f', 'f32le', pcm)
    samples = pcm.stat().st_size//(4*ch)
    if not samples:
        raise Skip('音轨为空')
    if 'duration' in track and abs(samples/SR-float(track['duration'])) > .08:
        raise Skip('音轨时间戳与解码长度不符')
    return samples


def process(src, dest, mode, name, tone, log_dir):
    original = probe(src)
    _, track, duration, offset = original
    ch = track['channels']
    scan = mode == 'scan'
    tag = 'peak' if mode == 'peak' else name + '-' + tone
    target = dest/(src.stem+'.echo-'+tag+src.suffix)
    if not scan and target.exists():
        raise Skip('结果已存在，保留已有文件')
    work = log_dir if scan else dest
    work.mkdir(parents=True, exist_ok=True)
    need = duration*SR*ch*4 + (0 if scan else src.stat().st_size+duration*40000)
    if shutil.disk_usage(work).free < need + 64*1024**2:
        raise Skip('临时目录或输出盘空间不足')
    with tempfile.TemporaryDirectory(prefix='.processing-', dir=work) as folder:
        candidate = Path(folder)/('result'+src.suffix)
        ff = [FF, '-hide_banner', '-nostdin', '-v', 'error', '-xerror', '-n']
        if mode == 'peak':
            before = true_peak(src)
            if before <= 0:
                raise Skip(f'原片真峰值 {before:.1f} dBTP，无需衰减')
            gain = -1.6-before
            run(*ff, '-i', src, '-map', '0:v:0', '-map', '0:a:0', '-c:v', 'copy',
                '-af', f'volume={gain:.3f}dB:precision=double', '-c:a', 'aac',
                '-b:a', '320k' if ch == 2 else '160k', candidate)
            peak = verify(src, candidate, original)
            publish(candidate, target)
            return f'原片 {before:.1f} dBTP，增益 {gain:.2f} dB，成片 {peak:.1f} dBTP'
        profile = load_profile(name)
        pcm = Path(folder)/'audio.f32'
        samples = decode(src, pcm, ch, track)
        with pcm.open('r+b') as fp, mmap.mmap(fp.fileno(), 0) as mapping:
            x = np.ndarray((samples, ch), dtype='<f4', buffer=mapping)
            lag, scale, early, bass, before, msg = detect(x, profile)
            if scan:
                return msg
            db = filter_audio(x, lag, scale, early, bass, tone, profile)
            mapping.flush()
            del x
        run(*ff, '-i', src, '-itsoffset', f'{offset:.8f}', '-f', 'f32le', '-ar', str(SR),
            '-ac', str(ch), '-i', pcm, '-map', '0:v:0', '-map', '1:a:0',
            '-map_metadata', '0', '-map_chapters', '0', '-c:v', 'copy', '-c:a', 'aac',
            '-b:a', '256k' if ch == 2 else '160k', candidate)
        peak = verify(src, candidate, original)
        pcm.unlink()
        count = decode(candidate, pcm, ch, track)
        if abs(count-samples) > .08*SR:
            raise RuntimeError('输出音频采样长度变化过大')
        with pcm.open('rb') as fp, mmap.mmap(fp.fileno(), 0, access=mmap.ACCESS_READ) as mapping:
            x = np.ndarray((count, ch), dtype='<f4', buffer=mapping)
            after = float(np.median(projection(x, profile)[0][:, lag-1200]))
            del x
        if not np.isfinite(after) or abs(after) >= abs(before)*.7:
            raise RuntimeError(f'同延迟复测 {before:.3f} → {after:.3f}，下降不足，取消输出')
        publish(candidate, target)
        return (f'{msg}，同延迟复测 {before:.3f} → {after:.3f}，'
                f'峰值保护 {db:.2f} dB，成片真峰值 {peak:.1f} dBTP')


def sources(inputs):
    seen = set()
    for raw in inputs:
        p = Path(raw).resolve()
        if not p.exists():
            raise FileNotFoundError('输入路径不存在')
        items = sorted(p.rglob('*')) if p.is_dir() else [p]
        for src in items:
            if (src.suffix.lower() not in EXT or OUT in src.parts or not src.is_file()
                    or any(x.startswith('.processing-') for x in src.parts)
                    or re.search(r'\.echo-(peak|(flat|a|b)-(off|half|standard))$', src.stem)
                    or src.is_symlink() or src in seen):
                continue
            seen.add(src)
            yield src, src.parent/OUT


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    group = ap.add_mutually_exclusive_group()
    group.add_argument('--scan', dest='mode', action='store_const', const='scan', help='只检测（默认）')
    group.add_argument('--repair', dest='mode', action='store_const', const='repair', help='先检测，通过才输出')
    group.add_argument('--peak-only', dest='mode', action='store_const', const='peak', help='仅对真峰值过零的文件衰减，不去重声')
    ap.set_defaults(mode='scan')
    ap.add_argument('--profile', choices=PROFILES, default='a', help='固定响应 a、b 或单纯延迟 flat')
    ap.add_argument('--tone', choices=TONES, default='off', help='可选的全轨音色处理')
    ap.add_argument('--log-dir', type=Path, default=Path('echo-logs'), help='本地日志和扫描临时文件目录')
    ap.add_argument('--output-dir', type=Path, help='将同一目录的输入另存到指定目录')
    ap.add_argument('--names', action='store_true', help='在本地 CSV 加入文件名，分享前删除')
    ap.add_argument('paths', nargs='*')
    args = ap.parse_args()
    if args.tone != 'off' and (args.mode != 'repair' or args.profile != 'a'):
        ap.error('音色预设仅适用于 --repair --profile a')
    if args.mode == 'peak' and args.profile != 'a':
        ap.error('仅峰值保护时无需重声模板')
    if not all(shutil.which(tool) for tool in (FF, PROBE)):
        ap.error('请把 ffmpeg 和 ffprobe 加入 PATH 后重试')
    if not args.paths:
        if not sys.stdin.isatty():
            ap.error('请指定视频或目录')
        p = input('请拖入一个视频或文件夹，再按回车。直接回车退出。\n').strip().strip('"')
        if not p:
            return 0
        args.paths = [p]
    try:
        tasks = list(sources(args.paths))
    except OSError:
        ap.error('请检查输入路径与读权限')
    if not tasks:
        ap.error('未找到可处理的 MP4、MOV 或 MKV')
    if args.output_dir and len({src.parent for src, _ in tasks}) > 1:
        ap.error('指定输出位置时请选择同一个目录内的视频，防止重名冲突')
    label = '匹配' if args.mode == 'scan' else '完成'
    mode = args.mode if args.mode == 'peak' else '/'.join([args.mode, args.profile, args.tone])
    totals = {label: 0, '跳过': 0, '失败': 0}
    logs = args.log_dir.resolve()
    logs.mkdir(parents=True, exist_ok=True)
    log = logs/(datetime.now().strftime('%Y%m%d_%H%M%S_%f_')+str(os.getpid())+'.csv')
    with log.open('x', encoding='utf-8-sig', newline='') as fp:
        writer = csv.writer(fp)
        writer.writerow(['序号', '状态', '模式', '详情'] + (['文件名'] if args.names else []))
        for i, (src, dest) in enumerate(tasks, 1):
            print(f'[{i}/{len(tasks)}] {src.name!r}', flush=True)
            try:
                detail = process(src, args.output_dir or dest, args.mode, args.profile, args.tone, logs)
                status = label
            except Skip as e:
                status, detail = '跳过', str(e)
            except Exception as e:
                status = '失败'
                detail = str(e) if type(e) == RuntimeError else type(e).__name__
            print(' ', status, detail, flush=True)
            totals[status] += 1
            writer.writerow([i, status, mode, detail] + (["'"+src.name] if args.names else []))
            fp.flush()
    print('  '.join(f'{k} {v}' for k, v in totals.items()), '日志', log.name)
    return int(totals['失败'] > 0)


if __name__ == '__main__':
    sys.exit(main())
