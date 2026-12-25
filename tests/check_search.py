from search import search_documents

cases = [
    ("Кто преподаёт SQL с нуля?", "SQL с нуля"),
    ("Сколько стоит курс LLM-инженерия?", "LLM-инженерия"),
    ("Сколько рабочих дней ждать деньги после возврата?", "Возврат"),
    ("Какой минимальный процент курса нужен для сертификата?", "Сертификат"),
    ("Разработак ИИ агетов", "Разработка ИИ-агентов"),
    ("Я передумал учиться. Когда деньги вернутся на карту?", "Возврат"),
    ("Можно переоформить обучение на друга?", "Чего не делаем"),
    ("работать с контейнерами", "Docker и Kubernetes"),
    ("Какая погода в Москве?", None),
]


if __name__ == "__main__":
    passed = 0
    for question, expected in cases:
        results = search_documents(question)
        titles = [r["title"] for r in results]
        ok = titles[:1] == [expected] if expected else not results
        passed += ok
        print("OK" if ok else "FAIL", question)
        print([(r["title"], r["score"]) for r in results])
    print(f"Проверки поиска: {passed}/{len(cases)}")
    if passed != len(cases):
        raise SystemExit(1)
