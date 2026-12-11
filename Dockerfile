FROM python:3.10-slim

# Instalar Chromium, el Driver, FFmpeg y librerías de soporte para Selenium
RUN apt-get update && apt-get install -y \
    chromium \
    chromium-driver \
    ffmpeg \
    libglib2.0-0 \
    libnss3 \
    libgconf-2-4 \
    libfontconfig1 \
    wget \
    unzip \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

CMD ["python", "bot.py"]
