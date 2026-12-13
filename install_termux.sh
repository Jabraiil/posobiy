#!/data/data/com.termux/files/usr/bin/bash
# install_termux.sh — Установка Posobiya в Termux (Android)
# Запуск: curl -fsSL https://raw.githubusercontent.com/.../install_termux.sh | bash
# Или скопируйте файл в Termux и выполните: bash install_termux.sh

set -e

echo "========================================"
echo "  Posobiya Mobile — установка в Termux"
echo "========================================"
echo

# 1. Обновление пакетов
echo "[1/6] Обновление пакетов..."
pkg update -y && pkg upgrade -y

# 2. Установка зависимостей системы
echo "[2/6] Установка системных зависимостей..."
pkg install -y python git tesseract wget unzip

# 3. Установка Python-пакетов
echo "[3/6] Установка Python-пакетов..."
pip install --upgrade pip
pip install flet pytesseract pillow pymupdf pdfplumber python-dateutil

# 4. Настройка Tesseract (языки)
echo "[4/6] Настройка Tesseract OCR (рус+англ)..."
mkdir -p $PREFIX/share/tessdata
cd $PREFIX/share/tessdata
if [ ! -f rus.traineddata ]; then
    wget -q https://github.com/tesseract-ocr/tessdata/raw/main/rus.traineddata
fi
if [ ! -f eng.traineddata ]; then
    wget -q https://github.com/tesseract-ocr/tessdata/raw/main/eng.traineddata
fi

# 5. Клонирование/копирование проекта
echo "[5/6] Подготовка проекта..."
PROJECT_DIR="$HOME/Posobiya"
if [ -d "$PROJECT_DIR" ]; then
    echo "Папка $PROJECT_DIR уже существует, обновляем..."
    cd "$PROJECT_DIR"
    git pull 2>/dev/null || echo "Не git-репозиторий, пропускаем pull"
else
    echo "Клонируем проект..."
    # Замените на ваш репозиторий или копируйте файлы вручную
    git clone https://github.com/YOUR_REPO/Posobiya.git "$PROJECT_DIR" 2>/dev/null || {
        echo "Не удалось клонировать. Создаём пустую структуру..."
        mkdir -p "$PROJECT_DIR"/{data/Clients,_Checklists,_Templates,assets}
    }
fi

cd "$PROJECT_DIR"

# 6. Создание папок данных
echo "[6/6] Создание папок данных..."
mkdir -p data/Clients _Checklists _Templates assets

echo
echo "========================================"
echo "  Установка завершена!"
echo "========================================"
echo
echo "Для запуска:"
echo "  cd $PROJECT_DIR"
echo "  python posobiya_app.py"
echo
echo "Или создайте ярлык на рабочем столе Termux:"
echo "  echo 'cd $PROJECT_DIR && python posobiya_app.py' > $PREFIX/bin/posobiya"
echo "  chmod +x $PREFIX/bin/posobiya"
echo "  # Теперь можно запускать командой: posobiya"
echo
echo "Для работы через Flet на телефоне:"
echo "  1. Установите приложение 'Flet' из Google Play"
echo "  2. Запустите на ПК: flet run posobiya_app.py --android"
echo "  3. Откройте Flet на телефоне в той же WiFi"
echo
echo "Готово!"