@echo off
rem Double-click to rebuild the site (docs\) from moilia.json and glossary.csv in this folder.
python manage.py build_site
if errorlevel 1 (echo. & echo Something went wrong - see the message above.)
pause
