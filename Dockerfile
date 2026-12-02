# Usar una imagen de Python ligera
FROM python:3.10-slim

# 1. Instalar Chromium y el Driver (Aquí va tu línea)
RUN apt-get update && apt-get install -y chromium chromium-driver && rm -rf /var/lib/apt/lists/*

# 2. Configurar el directorio de trabajo
WORKDIR /app

# 3. Copiar e instalar los requirements
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 4. Copiar el resto del código
COPY . .

# 5. Comando para iniciar el bot
CMD ["python", "bot.py"]
