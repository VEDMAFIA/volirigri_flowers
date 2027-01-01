import os

from dotenv import load_dotenv
from waitress import serve

from app import create_app

load_dotenv()

if __name__ == "__main__":
    app = create_app()
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    print(f"Сайт запущен: http://127.0.0.1:{port}")
    print(f"Админ-панель: http://127.0.0.1:{port}/admin")
    serve(app, host=host, port=port, threads=16, channel_timeout=120)
