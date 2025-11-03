FROM python:3.11-slim

# Системные зависимости для сборки Python пакетов и браузера
RUN apt-get update && apt-get install -y \
    build-essential \
    gcc \
    g++ \
    make \
    cmake \
    pkg-config \
    fonts-liberation libasound2 libatk-bridge2.0-0 libatk1.0-0 \
    libatspi2.0-0 libcairo2 libdbus-1-3 libdrm2 libgbm1 \
    libglib2.0-0 libgtk-3-0 libnspr4 libnss3 libpango-1.0-0 \
    libpangocairo-1.0-0 libx11-6 libx11-xcb1 libxcb1 \
    libxcomposite1 libxcursor1 libxdamage1 libxext6 libxfixes3 \
    libxi6 libxrandr2 libxrender1 libxss1 libxtst6 \
    wget curl xvfb fonts-unifont fonts-dejavu-core fonts-freefont-ttf \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Копируем requirements
COPY requirements.txt .

# Устанавливаем зависимости
RUN pip install --no-cache-dir -r requirements.txt

# Копируем код приложения
COPY app/ ./app/

# Создаем директории для сессий и отладки
RUN mkdir -p /app/session /app/debug

# Устанавливаем браузеры (без зависимостей, так как мы уже установили их вручную)
RUN playwright install chromium

# Запуск с Xvfb для headless режима
CMD ["sh", "-c", "Xvfb :99 -screen 0 1280x720x16 & export DISPLAY=:99 && python app/main.py"]
