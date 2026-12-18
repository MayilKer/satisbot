"""Замер задержки /chat на фиксированном наборе сообщений.

Запуск:  docker compose exec api python -m eval.latency_eval baseline
Каждый прогон — новые покупатели (канал cli), заказы не создаются (только сводка через preview_order).
"""
import statistics
import sys
import uuid

import httpx

API = "http://localhost:8000/chat"

# Каждый сценарий — отдельный новый покупатель; сообщения внутри идут по очереди.
SCENARIOS = [
    ["Salam"],
    ["Kişi üçün axşam ətri tövsiyə edin"],
    ["Посоветуйте женский аромат на лето до 100 манат"],
    ["Bakıya çatdırılma nə qədərdir?"],
    ["Lattafa Khamrah varmı?", "Bu neçəyədir?"],
    ["Qadın üçün şirin ətir", "Birincisini götürürəm, kuryerlə. Adım Leyla, 055 765 43 21, Nizami küçəsi 10"],
]


def percentile(values: list[int], p: float) -> int:
    ordered = sorted(values)
    k = max(0, min(len(ordered) - 1, round(p * (len(ordered) - 1))))
    return ordered[k]


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    latencies = []
    for scenario in SCENARIOS:
        user = f"lat-{uuid.uuid4().hex[:8]}"
        for message in scenario:
            r = httpx.post(API, json={"store_id": 2, "channel": "cli", "external_user_id": user,
                                      "message": message}, timeout=120)
            data = r.json()
            ms = data.get("latency_ms")
            if r.status_code != 200 or not ms:
                print(f"  ошибка {r.status_code}: {data}  «{message}»")
                continue
            latencies.append(ms)
            print(f"{ms:>6} ms  {data.get('tools_used')}  «{message}»")

    print(f"\n[{label}] n={len(latencies)}  "
          f"p50={percentile(latencies, 0.5)} ms  p95={percentile(latencies, 0.95)} ms  "
          f"среднее={statistics.mean(latencies):.0f} ms")
    print("n маленький: p95 ориентировочный, запускай 2 раза и сравнивай средние.")


if __name__ == "__main__":
    main()