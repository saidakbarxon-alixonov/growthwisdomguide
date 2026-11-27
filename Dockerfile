# A Dockerfile is the recipe for building an IMAGE (a frozen copy of your app
# plus everything it needs). Each instruction below creates one cached LAYER.

# 1. Start from an image that already has Python installed.
FROM python:3.13-slim

# Python: don't write .pyc files, and print logs immediately (not buffered).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 2. Install the libraries FIRST. This layer is rebuilt only when
#    requirements.txt changes, so normal code edits build in seconds.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 3. Copy the project code.
COPY . .

# 4. Gather all static files into /app/staticfiles for WhiteNoise.
#    The two values are throw-away, used only while building the image.
RUN SECRET_KEY=build-only DATABASE_URL=sqlite:////tmp/build.db \
    python manage.py collectstatic --noinput

# 5. Don't run the app as root inside the container.
RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

EXPOSE 8000

# 6. On start: update the database tables, then run gunicorn.
#    Render gives us the port in $PORT; locally we fall back to 8000.
CMD ["sh", "-c", "python manage.py migrate --noinput && exec gunicorn my_project.wsgi:application --bind 0.0.0.0:${PORT:-8000} --workers 2"]
