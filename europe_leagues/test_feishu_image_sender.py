import unittest
from unittest import mock

import feishu_image_sender as fis


class FeishuImageSenderTest(unittest.TestCase):
    def setUp(self):
        # 清掉 token 缓存，避免用例间串扰。
        fis._TOKEN_CACHE.clear()

    def test_missing_credentials_returns_reason(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            ok, reason = fis.send_html_screenshot("/nonexistent.html", "https://hook")
        self.assertFalse(ok)
        self.assertEqual(reason, "missing_credentials")

    def test_get_tenant_access_token_caches(self):
        resp = mock.Mock()
        resp.json.return_value = {"code": 0, "tenant_access_token": "tok-1", "expire": 7200}
        resp.raise_for_status.return_value = None
        with mock.patch("feishu_image_sender.requests.post", return_value=resp) as post:
            t1 = fis.get_tenant_access_token("app", "secret")
            t2 = fis.get_tenant_access_token("app", "secret")
        self.assertEqual(t1, "tok-1")
        self.assertEqual(t2, "tok-1")
        # 第二次应命中缓存，只调用一次网络。
        self.assertEqual(post.call_count, 1)

    def test_send_image_message_payload(self):
        resp = mock.Mock()
        resp.json.return_value = {"code": 0}
        resp.raise_for_status.return_value = None
        with mock.patch("feishu_image_sender.requests.post", return_value=resp) as post:
            ok = fis.send_image_message("https://hook", "img_xyz")
        self.assertTrue(ok)
        _, kwargs = post.call_args
        self.assertEqual(kwargs["json"]["msg_type"], "image")
        self.assertEqual(kwargs["json"]["content"]["image_key"], "img_xyz")

    def test_full_flow_with_mocks(self):
        # 打桩：截图成功、token、上传、发图全部成功。
        with mock.patch("feishu_image_sender.screenshot_html", return_value=True), \
             mock.patch("feishu_image_sender.get_tenant_access_token", return_value="tok"), \
             mock.patch("feishu_image_sender.upload_image", return_value="img_key_1"), \
             mock.patch("feishu_image_sender.send_image_message", return_value=True):
            ok, reason = fis.send_html_screenshot(
                "/tmp/whatever.html", "https://hook",
                app_id="a", app_secret="b",
            )
        self.assertTrue(ok)
        self.assertEqual(reason, "ok")

    def test_full_flow_screenshot_failure(self):
        with mock.patch("feishu_image_sender.screenshot_html", return_value=False), \
             mock.patch("feishu_image_sender.get_tenant_access_token", return_value="tok"):
            ok, reason = fis.send_html_screenshot(
                "/tmp/whatever.html", "https://hook",
                app_id="a", app_secret="b",
            )
        self.assertFalse(ok)
        self.assertEqual(reason, "screenshot_failed")


if __name__ == "__main__":
    unittest.main()
