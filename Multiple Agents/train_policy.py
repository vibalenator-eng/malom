"""Create and evaluate a Level 6 model candidate outside the web server."""
from __future__ import annotations

import argparse

from learning import train_and_maybe_promote


def main() -> None:
    parser = argparse.ArgumentParser(description="Készíts és értékelj Tanuló AI-jelöltet.")
    parser.add_argument("--force", action="store_true", help="Küszöbérték nélkül is készíts jelöltet.")
    result = train_and_maybe_promote(force=parser.parse_args().force)
    if not result["created"]:
        print("Még nincs elég új adat a jelöltkészítéshez.")
        return
    candidate = result["candidate"]
    verdict = "AKTIVÁLVA" if result["promoted"] else "nem aktivált"
    print(f"Jelölt {candidate['model_version']}: {verdict}")
    print(f"Értékelés: {candidate['evaluation']['wins']}/{candidate['evaluation']['games']} győzelem")


if __name__ == "__main__":
    main()
