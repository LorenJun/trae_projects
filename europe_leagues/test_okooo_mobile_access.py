import unittest
import tempfile
import os
import time
import multiprocessing
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from okooo_mobile_access import available_mobile_profiles, cache_busted_okooo_url, mobile_headers, random_mobile_profile
from runtime.okooo_access import (
    OkoooAccessBlocked, assert_okooo_access_allowed, open_okooo_site_breaker,
    open_okooo_verification_breaker, read_okooo_verification_breaker,
    read_okooo_site_breaker, wait_for_okooo_market_slot, prune_expired_okooo_breakers,
    prematch_access_priority,
)


def _reserve_access_slot_for_test(base_dir, queue, capture_reservation=False):
    if capture_reservation:
        from runtime.okooo_access import _save_runtime_json
        # 包装真实写入以读取锁内登记的时间；不替换事务、时钟或等待实现。
        with patch("runtime.okooo_access._save_runtime_json", wraps=_save_runtime_json) as saved:
            wait_for_okooo_market_slot(base_dir, min_interval_seconds=0.08)
            saved.assert_called_once()
            reserved_at = saved.call_args.args[1]["last_access_at"]
        queue.put(reserved_at)
        return
    wait_for_okooo_market_slot(base_dir, min_interval_seconds=0.08)
    queue.put(time.monotonic())


class OkoooMobileAccessTest(unittest.TestCase):
    def test_explicit_profile_is_shared_by_new_sessions(self):
        from okooo_mobile_access import fresh_mobile_profile
        with patch.dict(os.environ, {"OKOOO_MOBILE_PROFILE_ID": "iphone_13_17_6"}):
            selected = random_mobile_profile()
            self.assertEqual(selected.profile_id, "iphone_13_17_6")
            self.assertIs(fresh_mobile_profile(available_mobile_profiles()[0]), selected)
            self.assertEqual(selected.viewport, {"width": 390, "height": 844})

    def test_unknown_explicit_profile_does_not_silently_randomize(self):
        with patch.dict(os.environ, {"OKOOO_MOBILE_PROFILE_ID": "missing_profile"}):
            with self.assertRaisesRegex(ValueError, "okooo_mobile_profile_unknown"):
                random_mobile_profile()

    def test_available_mobile_profiles_cover_multiple_device_pools(self):
        profiles = available_mobile_profiles()
        # 指纹池刻意做大以提升反爬多样性，断言用不变量而非脆弱的精确条数：
        # 每个 profile_id 唯一、设备池数量充足、且都是 iPhone 机型池。
        self.assertGreaterEqual(len(profiles), 500)
        self.assertEqual(len({p.profile_id for p in profiles}), len(profiles))
        pool_ids = {p.device_pool_id for p in profiles}
        self.assertGreaterEqual(len(pool_ids), 5)
        self.assertTrue(all(pid.startswith("iphone") for pid in pool_ids))

    def test_all_mobile_profiles_are_iphone_safari_variants(self):
        profiles = available_mobile_profiles()
        for profile in profiles:
            self.assertIn("(iPhone; CPU iPhone OS", profile.user_agent)
            self.assertIn("AppleWebKit/605.1.15", profile.user_agent)
            self.assertIn("Mobile/15E148 Safari/604.1", profile.user_agent)
            self.assertNotIn("Android", profile.user_agent)
            self.assertIn(profile.device_scale_factor, {2, 3})
            self.assertIn("width", profile.viewport)
            self.assertIn("height", profile.viewport)
            self.assertGreater(profile.viewport["width"], 0)
            self.assertGreater(profile.viewport["height"], 0)

    def test_cache_busted_okooo_url_adds_mobile_markers(self):
        raw = "https://m.okooo.com/match/odds.php?MatchID=1302914"
        profile = available_mobile_profiles()[0]
        updated = cache_busted_okooo_url(raw, profile=profile)
        parts = urlsplit(updated)
        query = parse_qs(parts.query)

        self.assertEqual(parts.scheme, "https")
        self.assertEqual(parts.netloc, "m.okooo.com")
        self.assertEqual(query["MatchID"], ["1302914"])
        self.assertEqual(query[profile.cache_key], [profile.profile_id])
        self.assertTrue(query[profile.ts_key][0].isdigit())
        self.assertTrue(query[profile.nonce_key][0].startswith(profile.nonce_prefix))

    def test_cache_busted_okooo_url_keeps_non_okooo_urls_unchanged(self):
        raw = "https://example.com/path?a=1"
        self.assertEqual(cache_busted_okooo_url(raw), raw)

    def test_mobile_headers_include_user_agent_and_no_cache(self):
        profile = available_mobile_profiles()[0]
        headers = mobile_headers(profile=profile)
        self.assertEqual(headers["User-Agent"], profile.user_agent)
        self.assertEqual(headers["Cache-Control"], profile.cache_control)
        self.assertEqual(headers["Pragma"], "no-cache")
        self.assertEqual(headers["Referer"], "https://m.okooo.com/")
        self.assertEqual(headers["Accept-Language"], profile.accept_language)
        # 刻意不发自定义 X-Okooo-* 头：真实 iOS Safari 不会带这些字段，带上反而是自动化 tell。
        self.assertNotIn("X-Okooo-Mobile-Profile", headers)
        self.assertNotIn("X-Okooo-Mobile-Device-Pool", headers)

    def test_random_mobile_profile_uses_random_choice(self):
        profile = available_mobile_profiles()[3]
        with patch("okooo_mobile_access.random.choice", return_value=profile):
            selected = random_mobile_profile()
        self.assertEqual(selected.profile_id, profile.profile_id)

    def test_device_pool_has_multiple_versions(self):
        profiles = available_mobile_profiles()
        # 每个机型池都覆盖多个 iOS 版本（同机型不同系统版本→不同 UA），
        # 用不变量断言"版本多样性充足"而非绑定某个精确条数。
        pools: dict[str, list] = {}
        for profile in profiles:
            pools.setdefault(profile.device_pool_id, []).append(profile)
        self.assertTrue(pools)
        for pool_id, pool_profiles in pools.items():
            self.assertGreaterEqual(
                len({p.user_agent for p in pool_profiles}), 10,
                f"设备池 {pool_id} 的 iOS 版本多样性不足",
            )

    def test_verification_breaker_opens_and_expires(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("runtime.okooo_access.time.time", return_value=1000.0):
                opened = open_okooo_verification_breaker(tmp, "1315851", "odds_family", ttl_seconds=10)
                active = read_okooo_verification_breaker(tmp, "1315851", "odds_family")
            with patch("runtime.okooo_access.time.time", return_value=2001.0):
                expired = read_okooo_verification_breaker(tmp, "1315851", "odds_family")

        self.assertEqual(opened["match_id"], "1315851")
        self.assertTrue(active["open"])
        self.assertFalse(expired["open"])

    def test_wait_for_okooo_market_slot_returns_zero_when_no_wait_needed(self):
        with tempfile.TemporaryDirectory() as tmp, patch(
            "runtime.okooo_access.assert_okooo_access_allowed"
        ), patch(
            "runtime.okooo_access._load_runtime_json", return_value={"last_access_at": 1000.0}
        ), patch.dict(os.environ, {"OKOOO_SHARED_MIN_REQUEST_INTERVAL": "1"}), patch(
            "runtime.okooo_access._save_runtime_json"
        ), patch("runtime.okooo_access.time.time", side_effect=[1002.0, 1002.0]), patch(
            "runtime.okooo_access.time.sleep"
        ) as mock_sleep:
            waited = wait_for_okooo_market_slot(tmp)

        self.assertEqual(waited, 0.0)
        mock_sleep.assert_not_called()

    def test_separate_processes_cannot_reserve_the_same_slot(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"OKOOO_SHARED_MIN_REQUEST_INTERVAL": "0.08"}
        ):
            queue = context.Queue()
            workers = [context.Process(target=_reserve_access_slot_for_test,
                       args=(tmp, queue, True)) for _ in range(4)]
            try:
                for worker in workers:
                    worker.start()
                stamps = sorted(queue.get(timeout=15) for _ in workers)
                for worker in workers:
                    worker.join(timeout=15)
                    self.assertEqual(worker.exitcode, 0)
                # 返回后到 queue.put 前可能被抢占；检查真正登记的访问槽间隔。
                self.assertTrue(all(b - a >= 0.08 - 1e-6 for a, b in zip(stamps, stamps[1:])), stamps)
            finally:
                for worker in workers:
                    if worker.is_alive():
                        worker.terminate()
                        worker.join()
                queue.close()
                queue.join_thread()

    def test_challenge_pauses_other_matches_and_site_entrances(self):
        with tempfile.TemporaryDirectory() as tmp:
            open_okooo_verification_breaker(tmp, "1315851", "odds_family")
            self.assertFalse(read_okooo_site_breaker(tmp)["open"])
            open_okooo_site_breaker(tmp, reason="http_405")
            self.assertTrue(read_okooo_site_breaker(tmp)["open"])
            self.assertFalse(read_okooo_verification_breaker(tmp, "different", "asian_family")["open"])
            with self.assertRaises(OkoooAccessBlocked), patch(
                "runtime.okooo_access.time.sleep"
            ) as sleep:
                wait_for_okooo_market_slot(tmp)
            sleep.assert_not_called()

    def test_document_challenge_needs_more_than_a_verification_mention(self):
        from runtime.okooo_access import is_okooo_document_challenge
        self.assertFalse(is_okooo_document_challenge("球队资料", "登录提示：请进行验证，输入验证码"))
        self.assertTrue(is_okooo_document_challenge("安全验证", "请按住滑块", challenge_control=True))
        self.assertTrue(is_okooo_document_challenge("HTTP ERROR 403", ""))

    def test_prematch_lease_reserves_next_slot_without_holding_wait_lock(self):
        context = multiprocessing.get_context("spawn")
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            os.environ, {"OKOOO_SHARED_MIN_REQUEST_INTERVAL": "0.08",
                         "PREDICT_TASK_PRIORITY": "normal"}
        ):
            queue = context.Queue()
            worker = context.Process(target=_reserve_access_slot_for_test, args=(tmp, queue))
            try:
                with prematch_access_priority(tmp, seconds=5):
                    worker.start()
                    # Ordinary child is waiting; priority still gets a slot.
                    with patch.dict(os.environ, {"PREDICT_TASK_PRIORITY": "prematch"}):
                        wait_for_okooo_market_slot(tmp, min_interval_seconds=0.08)
                        urgent_at = time.monotonic()
                normal_at = queue.get(timeout=15)
                worker.join(timeout=15)
                self.assertEqual(worker.exitcode, 0)
                self.assertGreater(normal_at, urgent_at)
            finally:
                if worker.is_alive():
                    worker.terminate()
                    worker.join()
                queue.close()
                queue.join_thread()

    def test_wait_sleep_runs_outside_transaction_and_respects_deadline(self):
        from storage._jsonio import json_transaction
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {"OKOOO_SHARED_MIN_REQUEST_INTERVAL": "8",
                                     "PREDICT_DEADLINE_MONOTONIC": "11"}), \
             patch("runtime.okooo_access.time.monotonic", side_effect=[10, 10, 10, 12]), \
             patch("runtime.okooo_access.time.time", return_value=1000), \
             patch("runtime.okooo_access.assert_okooo_access_allowed"):
            path = Path(tmp) / ".okooo-scraper/runtime/okooo_market_throttle.json"
            path.parent.mkdir(parents=True)
            path.write_text('{"last_access_at": 999}')
            sleeps = []
            def sleep(seconds):
                # A separate process can acquire the lock while this caller sleeps.
                import subprocess, sys
                code = ("import fcntl,sys; f=open(sys.argv[1],'a+'); "
                        "fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)")
                result = subprocess.run([sys.executable, "-B", "-c", code, str(path)+".lock"],
                                        capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)
                sleeps.append(seconds)
            with patch("runtime.okooo_access.time.sleep", side_effect=sleep):
                with self.assertRaisesRegex(TimeoutError, "deadline_exceeded"):
                    wait_for_okooo_market_slot(tmp)
            self.assertEqual(sleeps, [1.0])

    def test_observing_local_cooldown_does_not_extend_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = open_okooo_site_breaker(tmp, reason="http_403")
            for _ in range(3):
                with self.assertRaises(OkoooAccessBlocked):
                    assert_okooo_access_allowed(tmp)
            self.assertEqual(read_okooo_site_breaker(tmp)["expires_at"], original["expires_at"])

    def test_legacy_pruning_cannot_clear_active_match_or_site_pause(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("runtime.okooo_access.time.time", return_value=1000):
                open_okooo_verification_breaker(tmp, "1315851", "odds_family", ttl_seconds=10)
                open_okooo_site_breaker(tmp, reason="http_403")
                self.assertEqual(prune_expired_okooo_breakers(tmp, ["1315851", "__site__"]), 0)
            with patch("runtime.okooo_access.time.time", return_value=1011):
                self.assertEqual(prune_expired_okooo_breakers(tmp, ["1315851", "__site__"]), 1)
                self.assertTrue(read_okooo_site_breaker(tmp)["open"])

    def test_damaged_access_state_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".okooo-scraper/runtime/okooo_market_throttle.json"
            path.parent.mkdir(parents=True)
            path.write_text("{broken")
            with self.assertRaisesRegex(RuntimeError, "okooo_access_state_invalid"):
                wait_for_okooo_market_slot(tmp)
            self.assertEqual(path.read_text(), "{broken")


if __name__ == "__main__":
    unittest.main()
