import os
import subprocess
import sys
import time
import requests
from project import MyApp   # Kivy-приложение должно лежать рядом
# Список сервисов (порядок важен: api_getway запускается последним)

SERVICES = [
    ("maps_api:app",   8000, "Maps API"),
    ("route_api:app",  8001, "Route API"),
    ("places_api:app", 8002, "Places API"),
    ("api_getway:app", 8080, "API Gateway"),
]

# Route API использует нестандартный путь для health-check
HEALTH_PATH = {
    8001: "/api/v1/health",
}

# Путь к python внутри venv проекта
VENV_PYTHON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "venv", "bin", "python3")


# Запуск

def start_services() -> list:
    """Запускает все сервисы в отдельных процессах через venv."""
    python_bin = VENV_PYTHON if os.path.exists(VENV_PYTHON) else sys.executable

    processes = []
    for module, port, name in SERVICES:
        p = subprocess.Popen(
            [python_bin, "-m", "uvicorn", module,
             "--port", str(port), "--log-level", "warning"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        processes.append((p, name, port))
        print(f"  → {name:<15} :{port}")
    return processes


def wait_ready(processes: list) -> None:
    """Ждёт, пока каждый сервис не ответит на health-check."""
    print("\nОжидаю готовности:")
    time.sleep(1.5)  # даём время на инициализацию

    for _, name, port in processes:
        path = HEALTH_PATH.get(port, "/health")
        ready = False
        for _ in range(20):            # до 10 секунд на сервис
            try:
                r = requests.get(f"http://localhost:{port}{path}", timeout=1)
                if r.ok:
                    ready = True
                    break
            except Exception:
                time.sleep(0.5)
        status = "✓" if ready else "✗ не отвечает"
        print(f"  {status}  {name}")


def check_wsl_stack() -> None:
    """Проверяет, что WSL2-стек (PostgreSQL и т.д.) доступен."""
    try:
        r = requests.get("http://localhost:5000/health", timeout=2)
        if r.ok:
            print("  ✓ WSL2 Routing API (:5000) — доступен")
            return
    except Exception:
        pass
    print(" WSL2-стек не отвечает на :5000")
    print(" Запустите в WSL перед продолжением: wsl -d Ubuntu bash -c '~/start-all.sh'")


def stop_services(processes: list) -> None:
    """Останавливает все дочерние процессы."""
    print("\nОстановка сервисов…")
    for p, _, _ in processes:
        p.terminate()
    for p, name, _ in processes:
        try:
            p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            p.kill()
    print("Готово.")


# Точка входа
def main():
    print("=" * 45)
    print("  Проверка WSL2-стека")
    print("=" * 45)
    check_wsl_stack()

    print("\n" + "=" * 45)
    print("  Запуск backend")
    print("=" * 45)
    processes = start_services()
    wait_ready(processes)

    print("\n" + "=" * 45)
    print("  Kivy App")
    print("=" * 45 + "\n")

    try:
        MyApp().run()            # блокирует, пока окно не закрыто
    except Exception as e:
        print(f"\nОшибка Kivy: {e}")
    finally:
        stop_services(processes)


if __name__ == "__main__":
    main()