import os
import socket
import subprocess
import sys
import time
import requests

# Реальные имена файлов в проекте
SERVICES = [
    # (модуль uvicorn,   порт, название,    файл на диске)
    ("maps_api:app",   8000, "Maps API",   "maps_api.py"),
    ("route_api:app",  8001, "Route API",  "route_api.py"),
    ("places_api:app", 8002, "Places API", "places_api.py"),
    ("api_getway:app", 8080, "API Gateway","api_getway.py"),
]

HEALTH_PATH = {8001: "/api/v1/health"}

# venv лежит в корне проекта: venv/bin/python3
VENV_PYTHON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "venv", "bin", "python3")
PYTHON_BIN = VENV_PYTHON if os.path.exists(VENV_PYTHON) else sys.executable


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("localhost", port)) != 0


def health_ok(port: int) -> bool:
    path = HEALTH_PATH.get(port, "/health")
    try:
        r = requests.get(f"http://localhost:{port}{path}", timeout=2)
        return r.ok
    except Exception:
        return False


def check_wsl_stack():
    print("▸ WSL2-стек")
    checks = [
        (5432, "PostgreSQL", None),   # TCP-only, нет http health
        (80,   "Apache/renderd", "/"),
        (7800, "pg_tileserv", "/"),
        (5000, "Routing API", "/health"),
    ]
    for port, name, path in checks:
        if path is None:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                ok = s.connect_ex(("localhost", port)) == 0
        else:
            try:
                r = requests.get(f"http://localhost:{port}{path}", timeout=2)
                ok = r.status_code < 500
            except Exception:
                ok = False
        print(f"  {'✓' if ok else '✗'}  {name:<14} :{port}")
    print()


print("  Диагностика сервисов")
print()

check_wsl_stack()

all_ok = True

for module, port, name, filename in SERVICES:
    print(f"▸ {name}  (порт :{port})")

    # 1. Файл существует?
    if not os.path.exists(filename):
        print(f"Файл не найден: {filename}")
        all_ok = False
        print()
        continue

    print(f"{filename} найден")

    # 2. Порт свободен?
    if not port_free(port):
        if health_ok(port):
            print(f" Порт :{port} занят, но сервис уже работает")
            print()
            continue
        else:
            print(f" Порт :{port} занят другим процессом (health-check не отвечает)")
            all_ok = False
            print()
            continue

    # 3. Запускаем и смотрим на вывод
    print(f"  Пробный запуск (3 сек)…")
    p = subprocess.Popen(
        [PYTHON_BIN, "-m", "uvicorn", module,
         "--port", str(port), "--log-level", "info"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    time.sleep(3)

    if p.poll() is not None:
        output_lines = p.stdout.read().splitlines()
        print(f" Сервис упал. Причина:")
        for line in output_lines[-15:]:
            if line.strip():
                print(f"{line}")
        all_ok = False
    else:
        if health_ok(port):
            print(f"Работает, health-check пройден")
        else:
            print(f"Запустился, но health-check не отвечает")
            all_ok = False
        p.terminate()
        p.wait()

    print()

if all_ok:
    print("  Все сервисы работают. Можно запускать run.py")
else:
    print("  Найдены проблемы — исправьте их по подсказкам выше,")
    print("  затем запустите diagnose.py снова.")