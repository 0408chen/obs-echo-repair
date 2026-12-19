"""Regression tests. All audio and video here are generated locally."""
import csv
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import repair as r


def signal(name=None, early=False, seconds=12, lag=None):
    """Independent stereo noise bursts, optionally mixed with a weak copy."""
    n = r.SR * seconds
    t = np.arange(n) / r.SR
    x = np.random.default_rng(123).standard_normal((n, 2)) * .05
    x *= np.where((t % .47 < .17) | (t % .37 < .06), 1, .005)[:, None]
    if not name:
        return x
    taps, anchor = r.load_profile(name)
    lag = lag or (2400 if early else 4608)
    y = x.copy()
    for ch in range(2):
        if early:
            z = np.convolve(x[::-1, ch], taps)
            y[:n-lag+anchor, ch] += z[:n-lag+anchor][::-1]
        else:
            z = np.convolve(x[:, ch], taps)
            y[lag-anchor:, ch] += z[:n-lag+anchor]
    return y


class Audio(unittest.TestCase):
    def test_weak_copy_in_both_directions(self):
        clean = signal()
        for name in r.PROFILES:
            for early in (True, False):
                with self.subTest(profile=name, early=early):
                    p = r.load_profile(name)
                    x = signal(name, early)
                    lag, factor, order, bass, _, _ = r.detect(x, p)
                    self.assertEqual(order, early)
                    self.assertEqual(lag, 2400 if early else 4608)
                    err = np.mean((x-clean)**2)
                    r.filter_audio(x, lag, factor, order, bass, 'off', p)
                    self.assertLess(np.mean((x-clean)**2), err * .2)
                    self.assertGreater(np.std(x[:, 0]-x[:, 1]), .01)

    def test_skip_clean_short_silent(self):
        for x in (signal(), signal('a', seconds=4), np.zeros((r.SR*10, 1))):
            for name in r.PROFILES:
                with self.assertRaises(r.Skip):
                    r.detect(x, r.load_profile(name))

    def test_tone(self):
        self.assertEqual(r.tone_response(r.N, 'off'), 1.)
        for mode, target in [('half', 3), ('standard', 6)]:
            db = 20*np.log10(r.tone_response(r.N, mode)[round(800*r.N/r.SR)])
            self.assertAlmostEqual(db, target, delta=.3)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'need FFmpeg')
class Media(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='echo test ')
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)

    def make(self, name, x, multi=False):
        src = self.folder/name
        command = ['ffmpeg', '-v', 'error', '-nostdin', '-n', '-f', 'lavfi',
                   '-i', 'color=c=blue:s=128x72:r=10:d=12', '-f', 'f32le', '-ar', '48000',
                   '-ac', '2', '-i', 'pipe:0', '-map', '0:v', '-map', '1:a']
        if multi:
            command += ['-map', '1:a']
        subprocess.run(command+['-c:v', 'mpeg4', '-c:a', 'aac', '-b:a', '256k', src],
                       input=x.astype('<f4').tobytes(), check=True)
        return src

    def cli(self, *args):
        p = subprocess.run([sys.executable, '-B', '-X', 'utf8', r.__file__, *args],
                           cwd=self.folder, capture_output=True)
        self.assertEqual(p.returncode, 0, (p.stdout+p.stderr).decode('utf8', 'replace'))
        log = max((self.folder/'echo-logs').glob('*.csv'), key=lambda x: x.name)
        self.assertNotIn(str(self.folder), log.read_text('utf-8-sig'))
        with log.open(encoding='utf-8-sig', newline='') as f:
            return list(csv.DictReader(f))

    def test_default_scan_repair_and_repeat(self):
        src = self.make('测试 sample.mp4', signal('a', True))
        original = src.read_bytes()
        self.make('two.mp4', signal('a', True), multi=True)
        result = self.cli(src)
        self.assertEqual(result[0]['状态'], '匹配', result)
        self.assertNotIn(src.name, str(result))
        self.assertFalse((self.folder/r.OUT).exists())
        result = self.cli('--repair', self.folder)
        self.assertCountEqual([x['状态'] for x in result], ['完成', '跳过'], result)
        dest = self.folder/r.OUT/'测试 sample.echo-a-off.mp4'
        self.assertEqual(r.video_hash(src), r.video_hash(dest))
        self.assertLess(r.true_peak(dest), 0)
        self.assertEqual(src.read_bytes(), original)
        stamp = dest.stat().st_mtime_ns
        self.assertEqual(self.cli('--repair', src)[0]['状态'], '跳过')
        self.assertEqual(dest.stat().st_mtime_ns, stamp)
        self.assertEqual(len(list(r.sources([self.folder]))), 2)

    def test_peak_only(self):
        t = np.arange(r.SR*12)/r.SR
        x = 1.12*np.sin(2*np.pi*1000*t)
        src = self.make('loud.mp4', np.column_stack([x, x]))
        self.assertGreater(r.true_peak(src), 0)
        result = self.cli('--peak-only', src)
        self.assertEqual(result[0]['状态'], '完成', result)
        self.assertLess(r.true_peak(self.folder/r.OUT/'loud.echo-peak.mp4'), 0)


if __name__ == '__main__':
    unittest.main()
