import os
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import requests
from dotenv import load_dotenv
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error


API_BASE = "https://api.themoviedb.org/3"
MAX_DETAILS = 20
TIMEOUT = 10
MAE_NOTE = (
    "Модель обучена и оценена на одних и тех же данных. "
    "Поэтому MAE оптимистична для прогноза на новых фильмах."
)


def request_json(url, headers, params=None):
    response = requests.get(url, headers=headers, params=params, timeout=TIMEOUT)
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError:
        raise ValueError("TMDB вернул ответ, который не удалось прочитать как JSON.") from None
    if not isinstance(data, dict):
        raise ValueError("TMDB вернул JSON неожиданного формата.")
    return data


def collect_movies(headers):
    params = {
        "language": "ru-RU",
        "sort_by": "popularity.desc",
        "vote_count.gte": 1000,
    }
    data = request_json(f"{API_BASE}/discover/movie", headers, params)
    movies = data.get("results")
    if not isinstance(movies, list) or not all(isinstance(movie, dict) for movie in movies):
        raise ValueError("В ответе TMDB отсутствует корректный список results.")

    rows = []
    for movie in movies[:MAX_DETAILS]:
        movie_id = movie.get("id")
        if movie_id is None:
            continue
        try:
            details = request_json(f"{API_BASE}/movie/{movie_id}", headers)
        except requests.exceptions.HTTPError as error:
            status = error.response.status_code
            if status == 404:
                print(f"Детали фильма {movie_id} недоступны (404).")
                continue
            if status == 429:
                print("Ошибка 429. Запросы остановлены. Используем уже собранные данные.")
                break
            raise

        budget = details.get("budget") or 0
        revenue = details.get("revenue") or 0
        if budget > 0 and revenue > 0:
            rows.append({
                "title": details.get("title") or movie.get("title") or "Без названия",
                "budget": budget,
                "revenue": revenue,
            })

    return pd.DataFrame(rows, columns=["title", "budget", "revenue"])


def main():
    load_dotenv(Path(__file__).with_name(".env"))
    token = os.getenv("TMDB_TOKEN", "").strip()
    if not token:
        print("Не найден TMDB_TOKEN в файле .env.")
        return

    headers = {"Authorization": f"Bearer {token}", "accept": "application/json"}
    try:
        df = collect_movies(headers)
    except requests.exceptions.HTTPError as error:
        status = error.response.status_code
        if status == 401:
            print("Ошибка 401. Проверь TMDB_TOKEN.")
        elif status == 429:
            print("Ошибка 429. Запросы остановлены. Попробуй позже.")
        else:
            print(f"API вернул ошибку HTTP {status}.")
        return
    except requests.exceptions.Timeout:
        print("TMDB не ответил вовремя. Попробуй ещё раз.")
        return
    except requests.exceptions.RequestException:
        print("Не удалось подключиться к TMDB. Проверь интернет и попробуй ещё раз.")
        return
    except ValueError as error:
        print(str(error))
        return

    if df.empty:
        print("Нет данных о фильмах с положительным бюджетом и сборами.")
        return
    if df["budget"].nunique() < 2:
        print("Для эксперимента нужны хотя бы два фильма с разными бюджетами.")
        return

    df = df.sort_values("budget")
    print(df)
    X = df[["budget"]]
    y = df["revenue"]

    model = LinearRegression()
    model.fit(X, y)
    predictions = model.predict(X)
    print(f"MAE на обучающих данных: {mean_absolute_error(y, predictions):,.2f}")
    print(MAE_NOTE)

    plt.scatter(df["budget"], df["revenue"], label="Фильмы TMDB")
    plt.plot(df["budget"], predictions, color="tab:orange", label="Линейная регрессия")
    plt.xlabel("Бюджет")
    plt.ylabel("Сборы")
    plt.title("Бюджет → сборы\nОценка на обучающих данных (MAE оптимистична)")
    plt.legend()
    plt.tight_layout()
    plt.show()


if __name__ == "__main__":
    main()
