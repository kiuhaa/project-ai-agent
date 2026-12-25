from functools import lru_cache
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

SHOP = Path(__file__).resolve().parent / "shop"
MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MIN_SCORE = 0.40

# Не все заголовки в rules.md описывают тему раздела.
TOPICS = {
    "Кто спрашивает": "Email покупателя и доступ к своим заказам",
    "Чего не делаем": "Скидки, изменение цены, передача курса другому человеку, переоформление обучения",
}


@lru_cache(maxsize=1)
def get_model():
    return TextEmbedding(MODEL, threads=4)


def encode(texts):
    vectors = np.stack(list(get_model().embed(texts)))
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.maximum(norms, 1e-12)


@lru_cache(maxsize=1)
def build_index(documents):
    sections = []
    for filename, text in documents:
        for section in text.split("\n## ")[1:]:
            section = section.strip()
            if section:
                sections.append({
                    "source": filename,
                    "title": section.splitlines()[0],
                    "text": section,
                })

    if not sections:
        return [], None, None

    topics = [TOPICS.get(s["title"], s["title"]) for s in sections]
    return sections, encode(topics), encode([s["text"] for s in sections])


def search_documents(question, top_k=3):
    if not question.strip() or top_k <= 0:
        return []

    documents = tuple(
        (name, (SHOP / name).read_text(encoding="utf-8"))
        for name in ("courses.md", "rules.md")
    )
    sections, topics, contents = build_index(documents)
    if not sections:
        return []

    query = encode([question])[0]
    # Сравниваем вопрос и с темой, и с полным текстом раздела.
    scores = np.maximum(topics @ query, contents @ query)
    results = [
        {**section, "score": round(float(score), 4)}
        for section, score in zip(sections, scores)
        if score >= MIN_SCORE
    ]
    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:top_k]
