FROM python:3.11-slim

# Prevent Python buffering
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# System deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1-mesa-glx libglib2.0-0 libsm6 libxrender1 libxext6 \
    && rm -rf /var/lib/apt/lists/*

# Copy project
COPY pyproject.toml ./
COPY cypy/ ./cypy/
COPY cypy_web/ ./cypy_web/
COPY app/ ./app/
COPY static/ ./static/
COPY .env.example ./.env

# Install dependencies
RUN pip install --no-cache-dir .

# Expose
EXPOSE 8000

# Run
CMD ["python", "-m", "cypy_web"]
