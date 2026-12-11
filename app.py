import os
from datetime import date
from pathlib import Path

import requests
import streamlit as st
from dotenv import load_dotenv


API_URL = "https://api.themoviedb.org/3/discover/movie"
POSTER_BASE = "https://image.tmdb.org/t/p/w342"
MOODS = {
    "Посмеяться": "35",
    "Посмотреть что-то захватывающее": "28|12",
    "Выбрать кино для двоих": "10749|18",
    "Узнать что-то новое": "99|36",
}
GENRES = {
    "Комедия": "35",
    "Приключения": "12",
    "Боевик": "28",
    "Драма": "18",
    "Мелодрама": "10749",
    "Фантастика": "878",
    "Документальный": "99",
    "История": "36",
}
FAMILY = "С семьёй"


def genre_filter(mood, company, genres):
    if company == FAMILY:
        return "10751|16"
    if genres:
        return "|".join(GENRES[genre] for genre in genres)
    return MOODS[mood]


def weighted_rating(movie):
    rating = movie.get("vote_average")
    votes = movie.get("vote_count")
    if rating is None or not votes:
        return -1.0
    return (rating * votes + 7.0 * 500) / (votes + 500)


def get_movies(mood, company, genres, min_rating, years):
    load_dotenv(Path(__file__).with_name(".env"))
    token = os.getenv("TMDB_TOKEN", "").strip()
    if not token:
        raise ValueError(
            "Добавь TMDB_TOKEN в Settings → Secrets в Streamlit Cloud. "
            "Для запуска на компьютере используй файл .env рядом с app.py."
        )

    first_year, last_year = years
    params = {
        "language": "ru-RU",
        "include_adult": "false",
        "sort_by": "popularity.desc",
        "with_genres": genre_filter(mood, company, genres),
        "vote_average.gte": min_rating,
        "vote_count.gte": 200,
        "primary_release_date.gte": f"{first_year}-01-01",
        "primary_release_date.lte": min(date(last_year, 12, 31), date.today()).isoformat(),
    }
    headers = {"Authorization": f"Bearer {token}", "accept": "application/json"}
    response = requests.get(API_URL, headers=headers, params=params, timeout=10)
    response.raise_for_status()
    try:
        data = response.json()
    except ValueError:
        raise ValueError("Ответ TMDB не удалось прочитать как JSON.") from None
    results = data.get("results") if isinstance(data, dict) else None
    if not isinstance(results, list) or not all(isinstance(movie, dict) for movie in results):
        raise ValueError("В ответе TMDB нет корректного списка фильмов.")
    ranked = sorted(results, key=weighted_rating, reverse=True)
    return ranked[:3], data


def search_movies(mood, company, genres, min_rating, years):
    st.session_state.pop("film_selection", None)
    try:
        st.session_state.film_selection = get_movies(mood, company, genres, min_rating, years)
    except requests.exceptions.HTTPError as error:
        status = error.response.status_code
        messages = {
            401: "Ошибка 401. Проверь токен TMDB в файле .env.",
            429: "Ошибка 429. Слишком много запросов. Попробуй позже.",
        }
        st.error(messages.get(status, f"TMDB вернул ошибку HTTP {status}."))
    except requests.exceptions.Timeout:
        st.error("TMDB не ответил вовремя. Попробуй ещё раз.")
    except requests.exceptions.RequestException:
        st.error("Не удалось связаться с TMDB. Проверь подключение к интернету.")
    except ValueError as error:
        st.error(str(error))


@st.cache_data(ttl=3600, max_entries=64, show_spinner=False)
def get_poster(poster_path):
    response = requests.get(POSTER_BASE + poster_path, timeout=4)
    response.raise_for_status()
    if not response.headers.get("Content-Type", "").startswith("image/"):
        raise ValueError("TMDB не вернул изображение.")
    return response.content


def render_movie(movie):
    with st.container(border=True):
        poster_path = movie.get("poster_path")
        if poster_path:
            try:
                st.image(get_poster(poster_path), width=165)
            except (OSError, ValueError):
                st.caption("Постер временно недоступен")
        st.subheader(movie.get("title") or "Без названия")
        year = (movie.get("release_date") or "")[:4] or "год неизвестен"
        rating = movie.get("vote_average")
        rating_text = f"{rating:.1f} из 10" if rating is not None else "нет оценки"
        st.caption(f"{year} · {rating_text} на TMDB")
        votes = movie.get("vote_count")
        if votes is not None:
            st.caption(f"Голосов — {votes:,}".replace(",", " "))
        score = weighted_rating(movie)
        if score >= 0:
            st.caption(f"Рейтинг с учётом голосов — {score:.2f}")
        st.write(movie.get("overview") or "Описание отсутствует.")


def main():
    st.set_page_config(page_title="КиноКомпас", page_icon="🧭", layout="wide")
    st.title("🧭 КиноКомпас")
    st.write("Выбери жанры или настроение и сравни три варианта на вечер.")

    filters, results = st.columns([1, 3], gap="medium")
    with filters:
        with st.form("filters"):
            mood = st.selectbox("Настроение", list(MOODS))
            company = st.selectbox("Компания", ["Смотрю один", "Вдвоём", "С друзьями", FAMILY])
            genres = st.multiselect(
                "Жанры вручную", list(GENRES),
                help="Жанры из списка заменяют настроение. В семейном режиме действуют семейные жанры.",
            )
            min_rating = st.slider("Рейтинг TMDB от", 5.0, 9.0, 7.0, 0.1)
            current_year = date.today().year
            years = st.slider("Годы выпуска", 1980, current_year, (2000, current_year))
            submitted = st.form_submit_button("Найти фильмы", type="primary")

    with results:
        if submitted:
            search_movies(mood, company, genres, min_rating, years)
        if "film_selection" in st.session_state:
            movies, raw_data = st.session_state.film_selection
            if movies:
                st.header("Фильмы на вечер")
                for column, movie in zip(st.columns(len(movies)), movies):
                    with column:
                        render_movie(movie)
            else:
                st.warning("Ничего не найдено. Снизь рейтинг или расширь диапазон лет.")
            with st.expander("Посмотреть сырой ответ API"):
                st.json(raw_data)

    st.caption("This product uses the TMDB API but is not endorsed or certified by TMDB.")


if __name__ == "__main__":
    main()
