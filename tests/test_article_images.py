import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, MagicMock

import requests

from resolve_digest.article_images import _client, _get, ImageExtractionError, download_all_article_images
from resolve_digest.direct import DirectAdapter


class ArticleImageClientTests(unittest.TestCase):
    @patch('resolve_digest.direct.sys.platform', 'win32')
    @patch('resolve_digest.direct.physical_interface', return_value=9)
    @patch('resolve_digest.article_images.time.sleep')
    def test_system_then_direct_then_system_for_spbstu(self, sleep, interface):
        routes = []
        def fetch(url, **kwargs):
            routes.append(isinstance(session.get_adapter(url), DirectAdapter))
            if len(routes) == 1:
                raise requests.exceptions.ConnectTimeout()
            if len(routes) == 2:
                raise requests.exceptions.SSLError('UNEXPECTED_EOF_WHILE_READING')
            return MagicMock()

        with _client() as session, patch.object(session, 'get', side_effect=fetch):
            _get(session, 'https://www.spbstu.ru/news/', label='Статья')
            _get(session, 'https://www.spbstu.ru/photo.jpg', label='Фото')
            _get(session, 'https://www.spbstu.ru.example.test/news', label='Статья')
        self.assertEqual(routes, [False, True, False, False, False])
        interface.assert_called_once()

    @patch('resolve_digest.direct.sys.platform', 'win32')
    @patch('resolve_digest.direct.physical_interface')
    def test_working_tun_rules_do_not_require_interface_lookup(self, interface):
        with _client() as session, patch.object(session, 'get'):
            for host in ('www.spbstu.ru', 'media.spbstu.ru'):
                url = f'https://{host}/news/'
                _get(session, url, label='Статья')
                self.assertIs(session.get_adapter(url), session.adapters['https://'])
        interface.assert_not_called()

    @patch('resolve_digest.direct.sys.platform', 'win32')
    @patch('resolve_digest.direct.physical_interface', return_value=9)
    @patch('resolve_digest.article_images.time.sleep')
    def test_working_direct_fallback_is_reused_per_host(self, sleep, interface):
        with _client() as session, patch.object(session, 'get', side_effect=[
                requests.exceptions.SSLError('EOF'), MagicMock(), MagicMock()]):
            _get(session, 'https://www.spbstu.ru/news/', label='Статья')
            photo = 'https://www.spbstu.ru/photo.jpg'
            _get(session, photo, label='Фото')
            self.assertIsInstance(session.get_adapter(photo), DirectAdapter)
            self.assertIs(session.get_adapter('https://media.spbstu.ru/'), session.adapters['https://'])

    @patch('resolve_digest.article_images.time.sleep')
    def test_truncated_response_retries_without_compression(self, sleep):
        session = MagicMock()
        short = MagicMock(headers={'Content-Length': '20'}, content=b'short')
        session.get.side_effect = [requests.exceptions.ChunkedEncodingError(), short, MagicMock()]
        _get(session, 'https://example.test/a.jpg', label='Фото')
        short.close.assert_called_once()
        self.assertEqual(session.get.call_count, 3)
        self.assertEqual(session.get.call_args.kwargs['headers']['Accept-Encoding'], 'identity')

    def test_resume_only_recent_matching_intact_files(self):
        urls = ['https://example.test/a.jpg', 'https://example.test/b.jpg']
        response = MagicMock(headers={'Content-Type': 'image/jpeg'}, content=b'photo')
        with tempfile.TemporaryDirectory() as folder, patch(
            'resolve_digest.article_images.article_image_urls', return_value=urls
        ), patch('resolve_digest.article_images._get', return_value=response) as get:
            def download():
                return download_all_article_images('https://example.test/news', Path(folder))[0]
            paths = download()
            self.assertEqual(download(), paths)
            self.assertEqual(get.call_count, 2)
            paths[0].write_bytes(b'wrong')
            download()
            self.assertEqual(get.call_count, 3)
            urls[1] += '?new'
            get.side_effect = ImageExtractionError('offline')
            self.assertEqual(download(), paths[:1])
            self.assertEqual(paths[1].read_bytes(), b'photo')
            get.side_effect = None
            with patch('resolve_digest.article_images.time.time', return_value=paths[0].stat().st_mtime + 86401):
                self.assertEqual(download(), paths)
            self.assertEqual(get.call_count, 6)

    def test_timeout_retries_and_reports_attempts(self):
        session = MagicMock()
        response = MagicMock()
        session.get.side_effect = [requests.exceptions.ReadTimeout(), response]
        messages = []
        with patch('resolve_digest.article_images.time.sleep'):
            self.assertIs(_get(session, 'https://example.test', label='Статья', notify=messages.append), response)
        self.assertEqual(session.get.call_count, 2)
        self.assertTrue(any('2/3' in message for message in messages))
        self.assertEqual(session.get.call_args.kwargs['timeout'], (15, 60))

    def test_retry_exhaustion_has_readable_error(self):
        session = MagicMock()
        session.get.side_effect = requests.exceptions.ReadTimeout('read timed out')
        with patch('resolve_digest.article_images.time.sleep'):
            with self.assertRaisesRegex(ImageExtractionError, 'Выполнено попыток: 3'):
                _get(session, 'https://example.test', label='Статья')
        self.assertEqual(session.get.call_count, 3)

    def test_access_denied_is_not_retried(self):
        session = MagicMock()
        response = session.get.return_value
        response.status_code = 403
        response.raise_for_status.side_effect = requests.exceptions.HTTPError()
        with self.assertRaisesRegex(ImageExtractionError, 'HTTP 403'):
            _get(session, 'https://example.test', label='Статья')
        self.assertEqual(session.get.call_count, 1)
        response.close.assert_called_once()

    def test_server_error_is_retried_and_failed_response_closed(self):
        session = MagicMock()
        failed, success = MagicMock(), MagicMock()
        failed.status_code = 503
        failed.headers = {'Retry-After': '3'}
        failed.raise_for_status.side_effect = requests.exceptions.HTTPError()
        session.get.side_effect = [failed, success]
        with patch('resolve_digest.article_images.time.sleep') as sleep:
            self.assertIs(_get(session, 'https://example.test', label='Фото'), success)
        self.assertEqual(sleep.call_count, 3)
        failed.close.assert_called_once()

    def test_cancel_during_retry_delay_does_not_start_next_request(self):
        from resolve_digest.progress import ProgressCancelled
        session = MagicMock()
        session.get.side_effect = requests.exceptions.ReadTimeout()
        def notify(message):
            if 'Повтор' in message:
                raise ProgressCancelled()
        with self.assertRaises(ProgressCancelled):
            _get(session, 'https://example.test', label='Фото', notify=notify)
        self.assertEqual(session.get.call_count, 1)

    def test_image_requests_send_article_referer(self):
        session = MagicMock()
        _get(session, 'https://example.test/a.jpg', label='Фото', referer='https://example.test/news')
        self.assertEqual(session.get.call_args.kwargs['headers']['Referer'], 'https://example.test/news')

    def test_disables_environment_proxies_on_new_session(self):
        self.assertFalse(_client().trust_env)

    def test_disables_environment_proxies_on_provided_session(self):
        class Session:
            trust_env = True

        session = Session()
        self.assertIs(_client(session), session)
        self.assertFalse(session.trust_env)

    def test_downloads_all_images_as_zero_based_sequence(self):
        class Response:
            headers = {"Content-Type": "image/jpeg"}

            def __init__(self, content):
                self.content = content

            def raise_for_status(self):
                pass

        class Session:
            trust_env = True

            def get(self, url, **_kwargs):
                return Response(url.encode())

        with tempfile.TemporaryDirectory() as directory, patch(
            "resolve_digest.article_images.article_image_urls",
            return_value=["https://example.test/a.jpg", "https://example.test/b.jpg"],
        ):
            paths, urls = download_all_article_images(
                "https://example.test/news", Path(directory), Session()
            )
            self.assertEqual(
                [path.name for path in paths],
                ["photo_01.jpg", "photo_02.jpg"],
            )
            self.assertEqual(len(urls), 2)
            self.assertEqual(paths[1].read_bytes(), b"https://example.test/b.jpg")
