"""Quick translation quality check with typical meeting sentences.

Usage: python test_translator.py
"""
import time

from translator import Translator

SENTENCES = {
    "en": [
        "Hi everyone, thanks for joining the call today.",
        "Can you share your screen?",
        "We are working on the new release.",
        "I am still waiting for the report.",
        "Please send me the file and I'll take a look at it by tomorrow.",
        "I'm going to catch the train, so I'll call you from my mobile phone.",
    ],
    "es": [
        "Buenos días a todos, gracias por participar en la reunión.",
        "¿Puedes compartir tu pantalla?",
        "Estamos trabajando en la nueva versión del producto.",
        "Te mando el informe antes del viernes.",
    ],
    "fr": [
        "Bonjour à tous, merci d'être là aujourd'hui.",
        "Pouvez-vous partager votre écran ?",
        "Nous avons pris un peu de retard sur le projet.",
        "Je vous envoie le rapport avant vendredi.",
    ],
}

if __name__ == "__main__":
    t = Translator()
    available = Translator.available()
    for lang, sentences in SENTENCES.items():
        if lang not in available:
            print(f"\n[{lang}] no translation model installed, skipping")
            continue
        print(f"\n[{lang}]")
        for s in sentences:
            t0 = time.perf_counter()
            pt = t.translate(s, lang)
            print(f"[{(time.perf_counter() - t0) * 1000:4.0f} ms] {s}\n           -> {pt}")
