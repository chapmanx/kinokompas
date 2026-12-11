import json
import os
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import requests
import streamlit as st
from PIL import Image
from streamlit.testing.v1 import AppTest


APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
API_URL = "https://api.themoviedb.org/3/discover/movie"


def api_response(payload=None, status=200):
    response = requests.Response()
    response.url = API_URL
    response.status_code = status
    response.encoding = "utf-8"
    response._content = json.dumps(payload).encode("utf-8")
    return response


class KinoKompasTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("dotenv.load_dotenv"))
        self.enterContext(patch.dict(os.environ, {"TMDB_TOKEN": "mock-token"}))
        self.enterContext(patch(
            "requests.sessions.Session.request",
            side_effect=AssertionError("Только тестовые ответы"),
        ))
        self.get = self.enterContext(patch("requests.get"))
        self.app = AppTest.from_file(str(APP_PATH)).run()
        self.assertFalse(self.app.exception)
        self.get.assert_not_called()

    def search(self):
        self.app.button[0].click().run()
        self.assertFalse(self.app.exception)

    def test_multi_genre_filters_weighted_order_and_raw_json(self):
        movies = [
            {"title": "Высокая оценка", "vote_average": 9.0, "vote_count": 200},
            {"title": "Много голосов", "vote_average": 8.0, "vote_count": 1500},
            {"title": "Рейтинг ниже", "vote_average": 7.5, "vote_count": 1000},
            {"title": "Четвёртый", "vote_average": 6.0, "vote_count": 1000},
        ]
        payload = {"results": movies, "page": 1}
        self.get.return_value = api_response(payload)
        self.app.multiselect[0].set_value(["Комедия", "Приключения"])
        self.app.slider[0].set_value(7.5)
        self.app.slider[1].set_value((2005, 2020))
        self.search()

        self.get.assert_called_once()
        self.assertEqual(self.get.call_args.args, (API_URL,))
        kwargs = self.get.call_args.kwargs
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer mock-token")
        self.assertEqual(kwargs["timeout"], 10)
        self.assertEqual(kwargs["params"], {
            "language": "ru-RU",
            "include_adult": "false",
            "sort_by": "popularity.desc",
            "with_genres": "35|12",
            "vote_average.gte": 7.5,
            "vote_count.gte": 200,
            "primary_release_date.gte": "2005-01-01",
            "primary_release_date.lte": "2020-12-31",
        })
        self.assertEqual([item.value for item in self.app.subheader],
                         ["Много голосов", "Высокая оценка", "Рейтинг ниже"])
        self.assertIn("Рейтинг с учётом голосов — 7.75", [item.value for item in self.app.caption])
        self.assertEqual(json.loads(self.app.json[0].value), payload)

    def test_poster_is_served_as_image_bytes(self):
        payload = {"results": [{"title": "Фильм", "poster_path": "/cover.jpg"}]}
        buffer = BytesIO()
        Image.new("RGB", (2, 2)).save(buffer, format="PNG")
        poster = requests.Response()
        poster.status_code = 200
        poster.headers["Content-Type"] = "image/png"
        poster._content = buffer.getvalue()
        self.get.side_effect = [api_response(payload), poster]
        with patch("streamlit.image", wraps=st.image) as render_image:
            self.search()
        render_image.assert_called_once_with(poster.content, width=165)
        self.assertEqual(self.get.call_args.args, ("https://image.tmdb.org/t/p/w342/cover.jpg",))
        self.assertEqual(self.get.call_args.kwargs, {"timeout": 4})

    def test_family_genres_and_missing_fields(self):
        self.get.return_value = api_response({"results": [{}]})
        self.app.selectbox[1].select("С семьёй")
        self.app.multiselect[0].set_value(["Боевик"])
        self.search()
        self.assertEqual(self.get.call_args.kwargs["params"]["with_genres"], "10751|16")
        self.assertIn("Без названия", [item.value for item in self.app.subheader])
        self.assertIn("год неизвестен · нет оценки на TMDB", [item.value for item in self.app.caption])

    def test_empty_results(self):
        self.get.return_value = api_response({"results": []})
        self.search()
        self.assertIn("Ничего не найдено", self.app.warning[0].value)

    def test_http_errors(self):
        for status in (401, 429, 503):
            with self.subTest(status=status):
                self.get.return_value = api_response(status=status)
                self.search()
                self.assertIn(str(status), self.app.error[0].value)

    def test_missing_token(self):
        with patch.dict(os.environ, {"TMDB_TOKEN": ""}):
            self.search()
        self.assertIn("TMDB_TOKEN", self.app.error[0].value)
        self.get.assert_not_called()

    def test_network_failure(self):
        self.get.side_effect = requests.exceptions.ConnectionError("offline")
        self.search()
        self.assertIn("подключение к интернету", self.app.error[0].value)
