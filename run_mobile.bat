@echo off
chcp 65001 >nul
echo ========================================
echo  Posobiya Mobile App — запуск через Flet
echo ========================================
echo.
echo ВАРИАНТ 1: Через Flet на телефоне (рекомендуется)
echo ----------------------------------------
echo 1. Установите приложение "Flet" из Google Play на телефоне
echo 2. Подключите телефон и ПК к одной WiFi
echo 3. Нажмите Enter для запуска сервера
echo.
echo ВАРИАНТ 2: На ПК в окне (для тестов)
echo ----------------------------------------
echo Запустится окно приложения на ПК
echo.
pause

echo.
echo Выберите режим:
echo   1 - Android (телефон через Flet)
echo   2 - Desktop (окно на ПК)
echo.
set /p choice="Ваш выбор [1/2]: "

if "%choice%"=="1" (
    echo.
    echo Запуск в режиме Android...
    echo На телефоне откройте приложение Flet
    echo.
    flet run posobiya_app.py --android
) else if "%choice%"=="2" (
    echo.
    echo Запуск в режиме Desktop...
    flet run posobiya_app.py
) else (
    echo Неверный выбор. Запуск в Desktop режиме...
    flet run posobiya_app.py
)

pause