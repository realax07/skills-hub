import os


def get(name: str, default: str = "") -> str:
    return os.environ.get(f"PARCELS_{name}", default)
