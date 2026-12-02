FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
RUN useradd --create-home --uid 1000 app

COPY requirements/ requirements/
RUN pip install -r requirements/base.txt

COPY . .
RUN DJANGO_SETTINGS_MODULE=config.settings.prod SECRET_KEY=build DATABASE_URL=sqlite:// \
    DEFAULT_FROM_EMAIL=build@example.com SUPPORT_EMAIL=build@example.com \
    python manage.py collectstatic --noinput

USER app
EXPOSE 8000
# Gunicorn with Uvicorn workers serves HTTP now and websockets once Channels lands.
CMD ["gunicorn", "config.asgi:application", "-k", "uvicorn.workers.UvicornWorker", "-w", "2", "-b", "0.0.0.0:8000"]
