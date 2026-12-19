"""Курс долара (USD → UAH) з Національного банку України."""
import requests

NBU_URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange"
TIMEOUT = 20


class NbuError(Exception):
    """Помилка з зрозумілим текстом українською."""


def fetch_usd_rate():
    """Офіційний курс: скільки гривень коштує 1 долар."""
    try:
        response = requests.get(NBU_URL, params={"valcode": "USD", "json": ""}, timeout=TIMEOUT)
    except requests.exceptions.RequestException:
        raise NbuError("Не вдалося отримати курс долара з НБУ (немає з'єднання).") from None
    if response.status_code != 200:
        raise NbuError(f"НБУ повернув помилку {response.status_code} під час запиту курсу.")
    try:
        data = response.json()
        return float(data[0]["rate"])
    except (ValueError, KeyError, IndexError, TypeError):
        raise NbuError("НБУ повернув неочікувані дані курсу.") from None
