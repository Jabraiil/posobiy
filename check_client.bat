@echo off
chcp 65001 >nul
echo ========================================
echo  Posobiya Checker — запуск проверки
echo ========================================
echo.
echo Использование:
echo   check_client.bat Фамилия_Имя [регион] [месяц] [год]
echo.
echo Примеры:
echo   check_client.bat Ivanov_Ivan
echo   check_client.bat Petrov_Petr "Москва" 1 2026
echo   check_client.bat Sidorov_Sidor "Московская область" 6 2026
echo.
if "%1"=="" (
    echo Ошибка: укажите Фамилия_Имя
    echo.
    echo Доступные клиенты:
    if exist "Clients" (
        for /d %%d in (Clients\*) do echo   %%~nxd
    ) else (
        echo   (папка Clients не найдена)
    )
    pause
    exit /b 1
)

set CLIENT=%1
set REGION=%2
set MONTH=%3
set YEAR=%4

echo Запуск проверки для: %CLIENT%
echo Регион: %REGION%
echo Месяц/год подачи: %MONTH%/%YEAR%
echo.

python posobiya_checker.py "%CLIENT%" --region "%REGION%" --month %MONTH% --year %YEAR%

echo.
echo Готово. Отчёт в Clients\%CLIENT%\report.md
pause