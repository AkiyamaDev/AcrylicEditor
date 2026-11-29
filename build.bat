@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo === Установка зависимостей ===
py -m pip install -U -r requirements.txt pyinstaller || goto :err

echo === Очистка старой сборки (чтобы в dist не остался старый exe) ===
taskkill /f /im Acrylic.exe >nul 2>&1
if exist dist\Acrylic.exe del /f /q dist\Acrylic.exe
if exist dist\AcrylicServer.exe del /f /q dist\AcrylicServer.exe
if exist build rmdir /s /q build
if exist dist\Acrylic.exe (
  echo Не удалось удалить dist\Acrylic.exe - закройте игру и повторите.
  goto :err
)

echo === Сборка игры: Acrylic.exe ===
rem Всё берётся из Acrylic.spec: textures (с blocks и ui), layouts, resources, шрифт.
py -m PyInstaller --noconfirm --clean Acrylic.spec || goto :err

echo === Сборка сервера: AcrylicServer.exe ===
py -m PyInstaller --noconfirm AcrylicServer.spec || goto :err

echo.
echo Готово! Файлы в папке dist\
echo Текстуры блоков, картинки интерфейса и layouts уже вшиты в Acrylic.exe.
echo Чтобы переопределить их без пересборки - положите папки textures\ и layouts\ рядом с Acrylic.exe.
pause
exit /b 0

:err
echo.
echo ОШИБКА СБОРКИ. Пришли текст выше.
pause
exit /b 1
