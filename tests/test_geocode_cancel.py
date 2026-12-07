"""P0-3 地名预取可取消：resolve_many 信令、请求次数、导出侧接线。"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

import app.geocode as geo
from app.batch import export_many
from app.config import WatermarkConfig
from app.exif_reader import ExifInfo, read_exif
from app.geocode import GeocodeResult, resolve_many

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTDATA = os.path.join(ROOT, "testdata")
SAMPLE = os.path.join(TESTDATA, "01_sony_landscape.jpg")

COORDS = [(31.2304, 121.4737), (39.9042, 116.4074), (23.1291, 113.2644)]


class _Resp:
    status_code = 200

    def __init__(self, payload: dict) -> None:
        self._payload = payload

    def json(self) -> dict:
        return self._payload


class _FakeRequests(types.ModuleType):
    """假 requests：只实现 get，统计请求次数，可选每次请求后回调。"""

    def __init__(self, on_get=None, name: str = "城市"):
        super().__init__("requests")
        self.calls: list[dict] = []
        self._on_get = on_get
        self._name = name

    def get(self, url, params=None, headers=None, timeout=None):  # noqa: A003
        self.calls.append({"url": url, "params": params or {}})
        if self._on_get:
            self._on_get(len(self.calls))
        return _Resp({"address": {"city": f"{self._name}{len(self.calls)}"}})


class _GeocodeTestBase(unittest.TestCase):
    def setUp(self) -> None:
        # 隔离真实缓存与限速状态，测试不碰网络也不留文件
        self._patches = [
            mock.patch.object(geo, "cache_lookup", return_value=None),
            mock.patch.object(geo, "cache_put", return_value=None),
            mock.patch.object(geo, "flush", return_value=None),
            mock.patch.object(geo, "_last_request", 0.0),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self) -> None:
        for p in reversed(self._patches):
            p.stop()

    def _install_requests(self, fake: _FakeRequests):
        patcher = mock.patch.dict(sys.modules, {"requests": fake})
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake


class ResolveManyCancelTest(_GeocodeTestBase):
    def test_cancel_set_before_start_sends_no_request(self) -> None:
        fake = self._install_requests(_FakeRequests())
        ev = threading.Event()
        ev.set()
        res = resolve_many(COORDS, should_cancel=ev)
        self.assertEqual(len(fake.calls), 0)
        self.assertTrue(res.cancelled)
        self.assertFalse(res.complete)
        self.assertEqual(len(res), 0)

    def test_cancel_during_first_request_stops_following_requests(self) -> None:
        ev = threading.Event()
        fake = self._install_requests(_FakeRequests(on_get=lambda n: ev.set()))
        res = resolve_many(COORDS, should_cancel=ev)
        # 第一张已经发出的请求允许完成，但不再发第二张
        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(res.cancelled)
        self.assertEqual(len(res), 1)
        self.assertEqual(res.done, 1)
        self.assertEqual(res.total, 3)

    def test_cancel_callable_is_supported(self) -> None:
        # 也接受无参 callable（GUI 里是读 self._cancel 的 lambda）
        self._install_requests(_FakeRequests())
        res = resolve_many(COORDS, should_cancel=lambda: True)
        self.assertTrue(res.cancelled)
        self.assertEqual(len(res), 0)

    def test_no_cancel_keeps_current_behavior(self) -> None:
        fake = self._install_requests(_FakeRequests())
        with mock.patch.object(geo, "_sleep_or_cancel", return_value=False):
            res = resolve_many(COORDS)
        self.assertEqual(len(fake.calls), 3)
        self.assertFalse(res.cancelled)
        self.assertTrue(res.complete)
        self.assertEqual(len(res), 3)
        self.assertEqual(set(res), set(COORDS))
        for value in res.values():
            self.assertTrue(value)

    def test_rate_limit_wait_is_interruptible_within_a_second(self) -> None:
        # 第一张立即发出（_last_request=0），第二张进入 ~1.1s 限速等待时取消
        fake = self._install_requests(_FakeRequests())
        ev = threading.Event()

        def _fire() -> None:
            time.sleep(0.15)
            ev.set()

        t = threading.Thread(target=_fire, daemon=True)
        started = time.time()
        t.start()
        res = resolve_many(COORDS, should_cancel=ev)
        elapsed = time.time() - started
        t.join(timeout=1.0)
        self.assertEqual(len(fake.calls), 1)
        self.assertTrue(res.cancelled)
        self.assertLess(elapsed, 1.0, f"取消后仍等了 {elapsed:.2f}s 才停")

    def test_progress_callback_counts(self) -> None:
        self._install_requests(_FakeRequests())
        seen: list[tuple[int, int]] = []
        with mock.patch.object(geo, "_sleep_or_cancel", return_value=False):
            resolve_many(COORDS, on_progress=lambda d, t: seen.append((d, t)))
        self.assertEqual(seen, [(1, 3), (2, 3), (3, 3)])

    def test_duplicate_coords_resolved_once(self) -> None:
        fake = self._install_requests(_FakeRequests())
        with mock.patch.object(geo, "_sleep_or_cancel", return_value=False):
            res = resolve_many([COORDS[0], COORDS[0], COORDS[1]])
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(res.total, 2)
        self.assertTrue(res.complete)


class GeocodeResultTest(unittest.TestCase):
    def test_is_plain_dict_for_callers(self) -> None:
        res = GeocodeResult({COORDS[0]: "上海市"})
        self.assertEqual(res.get(COORDS[0]), "上海市")
        self.assertIsNone(res.get((0.0, 0.0)))
        self.assertIn(COORDS[0], res)
        self.assertFalse(res.cancelled)
        self.assertTrue(res.complete)  # total=0、未取消 → 视为完成

    def test_cancelled_flag(self) -> None:
        res = GeocodeResult({COORDS[0]: "上海市"}, cancelled=True, total=2, done=1)
        self.assertTrue(res.cancelled)
        self.assertFalse(res.complete)
        self.assertIn("cancelled=True", repr(res))


class BatchGeocodeCancelTest(unittest.TestCase):
    """导出侧：地名阶段取消 → 一张都不派发，统计字段不混淆。"""

    def setUp(self) -> None:
        if not os.path.isfile(SAMPLE):
            self.skipTest(f"缺少 testdata 样片：{SAMPLE}")

    def _info(self) -> ExifInfo:
        info = read_exif(SAMPLE)
        info.gps = COORDS[0]
        info.location = ""
        return info

    def test_geocode_cancel_skips_all_renders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = WatermarkConfig(out_dir=tmp, out_format="jpeg", parse_location_online=True)
            cancelled_result = GeocodeResult({}, cancelled=True, total=1, done=0)
            progress: list[tuple] = []
            with mock.patch("app.batch.geocode.resolve_many", return_value=cancelled_result) as rm:
                stats = export_many([self._info()], cfg,
                                    on_progress=lambda *a: progress.append(a),
                                    should_cancel=lambda: False)
            self.assertEqual(rm.call_count, 1)
            # 取消信令必须真的传给 resolve_many（否则等满限速才停）
            self.assertIsNotNone(rm.call_args.kwargs.get("should_cancel"))
            self.assertTrue(stats["cancelled"])
            self.assertEqual(stats["ok"], 0)
            self.assertEqual(stats["outputs"], [])
            self.assertEqual(stats["unprocessed"], 1)
            self.assertEqual(os.listdir(tmp), [])
            self.assertTrue(any("取消" in str(call[-1]) for call in progress))

    def test_geocode_complete_still_exports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg = WatermarkConfig(out_dir=tmp, out_format="jpeg", parse_location_online=True)
            ok_result = GeocodeResult({COORDS[0]: "上海市 黄浦区"}, total=1, done=1)
            info = self._info()
            with mock.patch("app.batch.geocode.resolve_many", return_value=ok_result):
                stats = export_many([info], cfg, on_progress=lambda *a: None)
            self.assertFalse(stats["cancelled"])
            self.assertEqual(stats["ok"], 1)
            self.assertEqual(len(stats["outputs"]), 1)
            self.assertEqual(info.location, "上海市 黄浦区")
            self.assertTrue(os.path.isfile(stats["outputs"][0]))


if __name__ == "__main__":
    unittest.main()
