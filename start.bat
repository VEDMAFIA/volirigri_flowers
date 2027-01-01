@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Создаю виртуальное окружение Python...
    py -3 -m venv .venv
    if errorlevel 1 (
        echo Не удалось создать окружение. Установите Python 3.11 или новее с python.org
        pause
        exit /b 1
    )
)
if not exist ".env" copy ".env.example" ".env" >nul
echo Проверяю зависимости...
.venv\Scripts\python.exe -m pip install -q -r requirements.txt
if errorlevel 1 (
    echo Ошибка установки зависимостей.
    pause
    exit /b 1
)
echo.
echo Сайт откроется по адресу: http://127.0.0.1:8000
echo Для остановки нажмите Ctrl+C в этом окне.
.venv\Scripts\python.exe run.py
pause
