import io
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

import matplotlib

matplotlib.use("Agg")

import regression_demo
from test_app import api_response


class RegressionDemoTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"TMDB_TOKEN": "mock-token"}))
        self.enterContext(patch("regression_demo.load_dotenv"))
        self.enterContext(patch(
            "requests.sessions.Session.request",
            side_effect=AssertionError("Тесты должны работать без сети."),
        ))
        self.get = self.enterContext(patch("requests.get"))
        self.show_plot = self.enterContext(patch("regression_demo.plt.show"))
        self.addCleanup(regression_demo.plt.close, "all")

    def run_demo(self, responses):
        self.get.side_effect = responses
        output = io.StringIO()
        with redirect_stdout(output):
            regression_demo.main()
        return output.getvalue()

    def test_empty_dataframe(self):
        output = self.run_demo([api_response({"results": []})])
        self.assertIn("Нет данных", output)
        self.get.assert_called_once()
        self.show_plot.assert_not_called()

    def test_rate_limit_stops_requests_and_uses_available_data(self):
        output = self.run_demo([
            api_response({"results": [{"id": number} for number in range(1, 6)]}),
            api_response({"title": "Первый", "budget": 20, "revenue": 70}),
            api_response({"title": "Второй", "budget": 10, "revenue": 30}),
            api_response(status=429),
        ])
        self.assertIn("Ошибка 429. Запросы остановлены", output)
        self.assertIn("MAE на обучающих данных: 0.00", output)
        self.assertIn("Поэтому MAE оптимистична", output)
        urls = [call.args[0] for call in self.get.call_args_list]
        self.assertEqual(urls, [
            f"{regression_demo.API_BASE}/discover/movie",
            f"{regression_demo.API_BASE}/movie/1",
            f"{regression_demo.API_BASE}/movie/2",
            f"{regression_demo.API_BASE}/movie/3",
        ])
        self.show_plot.assert_called_once()
        line = regression_demo.plt.gca().lines[0]
        self.assertEqual(list(line.get_xdata()), [10, 20])

    def test_limits_details_to_twenty(self):
        self.get.side_effect = [
            api_response({"results": [{"id": number} for number in range(1, 22)]}),
            *[api_response({"budget": 0, "revenue": None}) for _ in range(20)],
        ]
        data = regression_demo.collect_movies({})
        self.assertTrue(data.empty)
        self.assertEqual(self.get.call_count, 21)
