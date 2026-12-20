import contextlib
import io
import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch
import monitor


NOW = datetime(2026, 12, 10, 12, tzinfo=monitor.CST)


def post(number=1, **params):
    return dict({"signalId": "id" + str(number), "id": str(number),
                 "source": {"origin": "x", "handle": "thsottiaux", "postId": str(number)},
                 "announcedAt": NOW.isoformat(), "kind": "reset_completed", "resetType": "global"},
                **params)


def planned(**params):
    return post(2, **dict({"kind": "reset_scheduled", "scheduleState": "pending",
                          "scheduleBasis": "explicit", "schedulePrecision": "datetime",
                          "effectiveAt": "2026-12-10T10:00:00Z"}, **params))


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.send = Mock(return_value=True)
        self.refresh()
        self.send.reset_mock()

    def refresh(self, *extra, key="example", now=NOW, test=False):
        with contextlib.redirect_stdout(io.StringIO()):
            return monitor.update(self.state, [*extra, post()], now, key, test, self.send)

    def test_bind_once_without_replay(self):
        self.refresh(key="")
        self.send.assert_not_called()
        self.refresh()
        self.refresh()
        self.send.assert_called_once()
        self.assertIn("测试", self.send.call_args.args[1])

    def test_preannouncement_and_completion(self):
        self.refresh(planned())
        self.assertIn("12/10 18:00", self.send.call_args.args[1])
        self.refresh(planned())
        self.assertEqual(self.send.call_count, 1)
        self.refresh(post(2))
        self.assertEqual(self.send.call_count, 2)
        self.assertIn("重置完成", self.send.call_args.args[1])

    def test_corrected_schedule(self):
        self.refresh(planned())
        self.refresh(planned(effectiveAt="2026-12-10T11:00:00Z"))
        self.assertEqual(self.send.call_count, 2)
        self.assertIn("19:00", self.send.call_args.args[1])

    def test_ignore_duplicates_when_source_changes(self):
        self.refresh(post(3, signalId="id1"))
        self.send.assert_not_called()

    def test_source_validation(self):
        self.refresh(post(2, source={"origin": "operator"}),
                     post(3, source={"origin": "x", "handle": "someone_else"}),
                     post(4, source={"origin": "x", "handle": "thsottiaux", "postId": "bad/url"}))
        self.send.assert_not_called()

    def test_skip_stale_or_inferred(self):
        self.refresh(planned(scheduleState="elapsed"), planned(scheduleState="fulfilled"),
                     planned(scheduleBasis="contextual_inference"),
                     planned(effectiveAt="2026-12-10T03:59:00Z"),
                     post(5, announcedAt=(NOW - timedelta(days=2)).isoformat()))
        self.send.assert_not_called()

    def test_deadline_and_no_invented_time(self):
        self.refresh(planned(scheduleConstraint="deadline"))
        self.assertIn("18:00前", self.send.call_args.args[1])
        self.refresh(planned(scheduleTimingSource="fallback"))
        self.assertNotIn("18:00", self.send.call_args.args[1])

    def test_banked_and_combined(self):
        self.refresh(post(4, resetType="banked"), post(5, resetType="global_and_banked"))
        self.send.assert_called_once()
        body = self.send.call_args.args[2]
        self.assertIn("重置券", body)
        self.assertIn("重置并发券", body)
        self.assertIn("https://x.com/thsottiaux/status/4", body)

    def test_retry_with_limit(self):
        self.send.return_value = False
        for _ in range(6):
            self.assertFalse(self.refresh(post(4)))
        self.assertEqual(self.send.call_count, 4)  # one test already sent
        self.send.return_value = True
        self.assertTrue(self.refresh(post(4), now=NOW + timedelta(hours=13)))
        self.assertEqual(self.send.call_count, 5)
        self.assertIn("重置完成", self.send.call_args.args[1])

    def test_api_result_and_redaction(self):
        fake = "SCT" + "x" * 15
        with patch.object(monitor, "request_json", side_effect=[
            {"code": 0, "data": {"errno": 0}}, {"code": 0, "data": {"errno": 1}},
            {"code": 401}, OSError(fake),
        ]), contextlib.redirect_stdout(io.StringIO()) as logs:
            self.assertTrue(monitor.notify(fake, "title", "body"))
            for _ in range(3):
                self.assertFalse(monitor.notify(fake, "title", "body"))
        self.assertNotIn(fake, logs.getvalue())

    def test_no_changes_on_repeat(self):
        before = repr(self.state)
        self.refresh()
        self.assertEqual(repr(self.state), before)
        self.send.assert_not_called()

    def test_bad_feed_cannot_replace_state(self):
        before = repr(self.state)
        with self.assertRaises(ValueError):
            monitor.update(self.state, [], NOW, "", send=self.send)
        self.assertEqual(repr(self.state), before)


if __name__ == "__main__":
    unittest.main()
