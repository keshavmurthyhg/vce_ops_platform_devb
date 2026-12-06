@echo off
setlocal
cd /d "%~dp0"
REM Use the same dedicated port and profile as this deployment's scrapers.
"%~dp0venv\Scripts\python.exe" -c "from windchill_monitoring.module.edge_manager import launch_edge_debug, wait_for_debug_port; from common.utils.links import WINDCHILL_AUTOMATION_URL; import sys; sys.exit(0 if launch_edge_debug(WINDCHILL_AUTOMATION_URL) and wait_for_debug_port() else 1)"
if errorlevel 1 (
    echo ERROR: Edge debug session could not be started.
    exit /b 1
)
start "" "%~dp0venv\Scripts\pythonw.exe" -c "from common.config import ENV; from windchill_monitoring.module.edge_manager import DEBUG_PORT; from common.utils.edge_banner import watch_banners; watch_banners(DEBUG_PORT, ENV)"
echo Log in to Windchill if prompted.
