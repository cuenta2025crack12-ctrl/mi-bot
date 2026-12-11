FROM python:3.10-slim

# Instalar Chromium y ChromeDriver (versiones compatibles con Debian)
RUN apt-get update && apt-get install -y \
    chromium \
    chromium-driver \
    chromium-chromedriver \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["python", "bot.py"]
