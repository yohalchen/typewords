import io
import unittest
import urllib.error
from unittest.mock import patch

import translation


class TranslationLimitTests(unittest.TestCase):
    def setUp(self):
        self.previous_deadline = translation._rate_limited_until
        self.previous_request = translation._last_request
        translation._rate_limited_until = 0
        translation._last_request = 0

    def tearDown(self):
        translation._rate_limited_until = self.previous_deadline
        translation._last_request = self.previous_request

    def test_upstream_429_stops_retries_until_the_cooldown_expires(self):
        failure = urllib.error.HTTPError('https://example.test', 429, 'limited', {'Retry-After': '120'}, io.BytesIO())
        with patch.object(translation.urllib.request, 'urlopen', side_effect=failure) as upstream:
            with self.assertRaises(translation.UpstreamRateLimited):
                translation.translate_one('environment')
            with self.assertRaises(translation.UpstreamRateLimited):
                translation.translate_many(['hello', 'world'])
        self.assertEqual(upstream.call_count, 1)
        self.assertGreater(translation.rate_limit_remaining(), 100)

    def test_successful_peers_still_reach_the_cache_callback(self):
        updates = []
        def translate(text):
            if text == 'hello':
                return '你好'
            raise translation.UpstreamRateLimited()
        with patch.object(translation, 'translate_one', side_effect=translate):
            results = translation.translate_many(['hello', 'world'], on_result=lambda i, value: updates.append((i, value)))
        self.assertEqual(results, ['你好', None])
        self.assertEqual(updates, [(0, '你好')])


if __name__ == '__main__':
    unittest.main()
