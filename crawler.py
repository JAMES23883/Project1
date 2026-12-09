
import os
import json
import sqlite3
import requests
import logging

from datetime import datetime, timezone
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse

DB_FILE = "hotdeals.db"
JSON_DIR = "api"
JSON_FILE = os.path.join(JSON_DIR, "data.json")

BASE_URL = "https://www.fmkorea.com"
LIST_URL = f"{BASE_URL}/hotdeal"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)

headers = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "text/html"
}


def get_session():
    session = requests.Session()
    session.headers.update(headers)
    return session


def init_db():
    with sqlite3.connect(DB_FILE) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS deals (
                key TEXT PRIMARY KEY,
                value TEXT
            )
        """)


def save_to_db(key, value_dict):
    with sqlite3.connect(DB_FILE) as conn:
        row = conn.execute(
            "SELECT value FROM deals WHERE key=?",
            (key,)
        ).fetchone()

        if row:
            old_value = json.loads(row[0])
            value_dict["created_at"] = old_value.get(
                "created_at",
                datetime.now(timezone.utc).isoformat()
            )
        else:
            value_dict["created_at"] = datetime.now(
                timezone.utc
            ).isoformat()

        conn.execute("""
            INSERT INTO deals (key, value)
            VALUES (?, ?)
            ON CONFLICT(key)
            DO UPDATE SET value=excluded.value
        """, (key, json.dumps(value_dict, ensure_ascii=False)))


def export_to_json():
    os.makedirs(JSON_DIR, exist_ok=True)

    with sqlite3.connect(DB_FILE) as conn:
        rows = conn.execute(
            "SELECT key, value FROM deals"
        ).fetchall()

    data = {
        key: json.loads(value)
        for key, value in rows
    }

    temp_file = JSON_FILE + ".tmp"

    with open(temp_file, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    os.replace(temp_file, JSON_FILE)

    logging.info("JSON exported: %s deals", len(data))


def get_post_list(session):
    response = session.get(LIST_URL, timeout=30)

    if response.status_code == 430:
        raise RuntimeError(
            "FMKorea access denied (HTTP 430)."
        )

    response.raise_for_status()

    if "보안 시스템" in response.text:
        raise RuntimeError(
            "FMKorea security verification page received."
        )

    soup = BeautifulSoup(response.text, "html.parser")

    posts = {}

    for a in soup.select("td.title a, .title a"):
        href = a.get("href", "")
        title = a.get_text(" ", strip=True)

        if not href or not title:
            continue

        post_url = urljoin(BASE_URL, href)
        parsed = urlparse(post_url)

        if parsed.hostname not in ("www.fmkorea.com", "m.fmkorea.com"):
            continue

        post_id = parsed.path.rstrip("/").split("/")[-1]

        if not post_id.isdigit():
            continue

        posts[post_id] = {
            "title": title,
            "url": post_url
        }

    if not posts:
        raise RuntimeError(
            "No posts found. HTML structure may have changed."
        )

    logging.info("Found %s posts", len(posts))

    return posts


def crawl_hotdeals():
    session = get_session()

    posts = get_post_list(session)

    for post_id, post in posts.items():
        save_to_db(post_id, post)

    logging.info("Saved %s posts", len(posts))


def main():
    init_db()

    try:
        crawl_hotdeals()

        # 수집 성공 후에만 JSON 갱신
        export_to_json()

        logging.info("Crawler completed successfully")

    except Exception:
        logging.exception("Crawler failed")
        raise


if __name__ == "__main__":
    main()
