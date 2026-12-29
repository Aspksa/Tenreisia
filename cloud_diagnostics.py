"""Approved, non-sensitive diagnostic messages. Never include remote response bodies."""
import socket
import ssl
import urllib.error
import time

MESSAGES={
    "ok":"Каталог моделей доступен.",
    "generation_ok":"Последний ответ Cloud.ru получен.",
    "no_key":"Сначала введи API-ключ Cloud.ru.",
    "auth":"Cloud.ru отклонил API-ключ (401). Проверь ключ.",
    "forbidden":"Нет доступа (403). Проверь права ключа и доступ к модели.",
    "balance":"Проверь баланс или условия тарифа (402).",
    "rate_limit":"Лимит запросов Cloud.ru (429). Подожди и повтори вручную.",
    "model":"Модель или метод недоступны (404). Обнови каталог.",
    "invalid_request":"Cloud.ru отклонил параметры запроса (400/422).",
    "server":"Cloud.ru временно недоступен (5xx). Повтори вручную позже.",
    "dns":"Не удалось найти адрес Cloud.ru. Проверь DNS и интернет.",
    "tls":"Не удалось проверить защищённое соединение. Проверь дату и сертификаты.",
    "timeout":"Истекло время ожидания Cloud.ru. Результат запроса может быть неизвестен.",
    "network":"Соединение с Cloud.ru прервано. Проверь интернет.",
    "response":"Cloud.ru вернул неполный или неподдерживаемый ответ.",
    "interrupted":"Ответ прерван. Результат запроса не подтверждён.",
}
def classify(exc):
    if isinstance(exc,urllib.error.HTTPError):
        code=exc.code
        return {401:"auth",403:"forbidden",402:"balance",429:"rate_limit",404:"model",
                400:"invalid_request",422:"invalid_request",408:"timeout"}.get(code,"server" if 500<=code<=599 else "response")
    if isinstance(exc,urllib.error.URLError):exc=exc.reason
    if isinstance(exc,ssl.SSLError):return "tls"
    if isinstance(exc,socket.gaierror):return "dns"
    if isinstance(exc,(TimeoutError,socket.timeout)):return "timeout"
    if isinstance(exc,OSError):return "network"
    return "response"

def report(code,stage,started=None):
    if code not in MESSAGES:code="interrupted"
    return {"code":code,"message":MESSAGES[code],"stage":stage,
            "elapsed_ms":None if started is None else round((time.monotonic()-started)*1000),
            "checked_at":time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime())}
