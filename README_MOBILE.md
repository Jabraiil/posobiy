# Posobiya Mobile — Инструкция для Android (Termux + Flet)

## Быстрый старт (5 минут)

### Вариант 1: Через Flet-приложение (рекомендуется, красивый UI)

**На ПК (один раз):**
```bash
# 1. Установите Flet
pip install flet

# 2. Запустите приложение в режиме Android
cd C:\Users\JABRAIL\OneDrive\Рабочий стол\Posobiya
flet run posobiya_app.py --android
```

**На телефоне:**
1. Установите **Flet** из Google Play (бесплатно, иконка синяя Flutter)
2. Подключитесь к той же WiFi, что и ПК
3. Откройте приложение Flet → оно само найдёт ваш ПК → откроется Posobiya

---

### Вариант 2: Полностью на телефоне через Termux (без ПК)

**Установка (одна команда в Termux):**
```bash
curl -fsSL https://raw.githubusercontent.com/YOUR_REPO/Posobiya/main/install_termux.sh | bash
```

**Или пошагово в Termux:**
```bash
# 1. Обновление и установка зависимостей
pkg update && pkg upgrade -y
pkg install -y python git tesseract wget

# 2. Python-пакеты
pip install flet pytesseract pillow pymupdf pdfplumber python-dateutil

# 3. Языки для Tesseract
mkdir -p $PREFIX/share/tessdata
cd $PREFIX/share/tessdata
wget -q https://github.com/tesseract-ocr/tessdata/raw/main/rus.traineddata
wget -q https://github.com/tesseract-ocr/tessdata/raw/main/eng.traineddata

# 4. Проект
cd ~
git clone https://github.com/YOUR_REPO/Posobiya.git
cd Posobiya

# 5. Запуск
python posobiya_app.py
```

**Ярлык для быстрого запуска:**
```bash
echo 'cd ~/Posobiya && python posobiya_app.py' > $PREFIX/bin/posobiya
chmod +x $PREFIX/bin/posobiya
# Теперь просто вводите: posobiya
```

---

## Как пользоваться приложением

### Главный экран
- Список всех клиентов
- **Плюс (+)** — добавить нового клиента
- Тап по клиенту — открыть карточку
- Меню (три точки) — Проверить / Документы / Отчёт / Удалить

### Карточка клиента
- Регион, месяц подачи, расчётный период
- Таблица состава семьи (ФИО, роль, возраст, доход)
- Кнопки: **Документы** → **Проверить** → **Отчёт**

### Документы
- **Камера** — сфотографировать паспорт, СНИЛС, 2-НДФЛ, свидетельства
- **Папка** — выбрать файлы из памяти телефона (PDF, фото, текст)
- Тап на файл — просмотр / OCR / удаление
- Поддерживаемые форматы: PDF, PNG, JPG, JPEG, TIFF, BMP, WebP, TXT, MD, CSV

### Проверка
- Кнопка **«Запустить проверку»**
- Прогресс-бар с этапами
- Результаты по 4 выплатам:
  - 🟦 Единое пособие на детей
  - 🟨 Пособие по беременности и родам
  - 🟩 Единовременное при рождении
  - 🟪 Материнский капитал
- Статусы: ✅ Пройдено / ⚠️ Есть вопросы / ❌ Не проходит
- Тап на результат — детали
- Кнопка **«Открыть полный отчёт»**

### Отчёт
- Красивый Markdown-рендеринг
- Таблицы семьи, доходов, имущества, документов
- Вердикты по каждой выплате
- Нумерованные вопросы к клиенту
- Конкретные шаги для исправления
- Кнопки: **Поделиться** / **Сохранить .md**

### Справочник (офлайн)
- Полный `ALL_BENEFITS_REFERENCE.md` в приложении
- Условия, размеры, документы, сроки по всем выплатам
- Работает без интернета

---

## Структура папок на телефоне (Termux)

```
~/Posobiya/
├── posobiya_app.py          # Основное приложение
├── posobiya_checker.py      # Движок проверок (импортируется)
├── data/
│   └── Clients/
│       ├── Ivanov_Ivan/
│       │   ├── meta.json           # Данные клиента
│       │   ├── passport.jpg        # Фото паспорта
│       │   ├── snils.pdf           # СНИЛС
│       │   ├── 2ndfl_2024.pdf      # 2-НДФЛ
│       │   ├── birth_cert.pdf      # Свидетельство
│       │   └── report.md           # Сгенерированный отчёт
│       └── Petrov_Petr/
│           └── ...
├── _Checklists/
│   ├── edinoe_posobie.md
│   └── ALL_BENEFITS_REFERENCE.md
└── _Templates/
    └── client_report.md
```

---

## Добавление новых выплат (гибкость)

Создайте файл `my_checker.py` рядом с `posobiya_app.py`:

```python
from posobiya_app import BaseChecker, BenefitType, CheckStatus, register_checker, ClientCase

@register_checker
class MyNewBenefitChecker(BaseChecker):
    benefit_type = BenefitType.MATCAP_MONTHLY  # или новый тип
    display_name = "Моя новая выплата"
    icon = ft.Icons.NEW_LABEL
    color = ft.Colors.DEEP_ORANGE
    
    async def check(self) -> dict:
        # Ваша логика проверки
        return {
            "benefit": self.display_name,
            "overall": CheckStatus.PASS,
            "summary": "Всё ок",
            "questions": [],
        }
```

Импортируйте в `posobiya_app.py`:
```python
import my_checker  # просто импорт — декоратор зарегистрирует проверщик
```

---

## Частые вопросы

**Q: Приложение не находит ПК через Flet**
- Проверьте: один WiFi? Файрвол не блокирует порт 8550?
- Попробуйте: `flet run posobiya_app.py --android --port 8550`

**Q: OCR не читает русский текст**
- Убедитесь, что скачаны `rus.traineddata` и `eng.traineddata` в `$PREFIX/share/tessdata`
- Фото должно быть чётким, без бликов, текст — горизонтальным

**Q: Где лежат отчёты?**
- В `~/Posobiya/data/Clients/Фамилия_Имя/report.md`
- Можно открыть любым редактором, отправить в Telegram, почту

**Q: Как обновить чек-листы?**
- Настройки → «Обновить справочники» (перезагружает из `_Checklists/`)
- Или замените файлы в `_Checklists/` и перезапустите приложение

**Q: Работает ли офлайн?**
- Да, полностью. Только Flet-режим требует WiFi для связи с ПК.
- Termux-режим — 100% офлайн после установки.

---

## Безопасность

✅ Данные **никогда не уходят в интернет**  
✅ Обработка **только локально** на вашем телефоне/ПК  
✅ Нет авторизации в Госуслугах/СФР  
✅ Пароли/СМС **не запрашиваются**  
✅ Соответствует 152-ФЗ (персональные данные не покидают устройство)

---

## Поддержка

- Логи в консоли Termux / терминале ПК
- Ошибки показываются в snackbar'ах в приложении
- При краше — перезапустите `python posobiya_app.py`