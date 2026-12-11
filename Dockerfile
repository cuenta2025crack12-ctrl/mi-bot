FROM python:3.10-slim

# 1. Instalar Chromium, el Driver, FFmpeg y librerías necesarias para que Selenium no falle
RUN apt-get update && apt-get install -y \
    chromium \
    chromium-driver \
    ffmpeg \
    libglib2.0-0 \
    libnss3 \
    libgconf-2-4 \
    libfontconfig1 \
    && rm -rf /var/lib/apt/lists/*

# 2. Configurar el directorio de trabajo
WORKDIR /app

# 3. Copiar e instalar los requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copiar el resto del código
COPY . .

# 5. Comando para iniciar el bot
CMD ["python", "bot.py"]
