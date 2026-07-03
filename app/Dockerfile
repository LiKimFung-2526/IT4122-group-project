# ---- DILWL Campus LMS : Flask web app image ----
FROM python:3.12-slim

# Keep Python lean & logs unbuffered (good for kubectl logs)
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install deps first so Docker layer-caches them
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy the application code
COPY . .

EXPOSE 5000

# gunicorn = production WSGI server (not Flask's dev server)
# --preload imports the app ONCE in the master (so DB init/seed runs once,
# not races across workers), then forks 3 workers for a little concurrency.
CMD ["gunicorn", "-b", "0.0.0.0:5000", "-w", "3", "--preload", "app:app"]
