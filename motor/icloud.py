from datetime import datetime

from caldav.davclient import DAVClient
from caldav.lib.error import AuthorizationError


class FalhaICloud(Exception):
    pass


def converter_evento(componente, fuso):
    uid = componente.get("UID")
    dtstart = componente.get("DTSTART")
    if uid is None or dtstart is None:
        return None

    identificador = f"icloud:{uid}"
    recorrencia = componente.get("RECURRENCE-ID")
    if recorrencia is not None:
        identificador += f"@{recorrencia.dt.isoformat()}"

    inicio = dtstart.dt
    if isinstance(inicio, datetime):
        if inicio.tzinfo is None:
            inicio = inicio.replace(tzinfo=fuso)
        start = {"dateTime": inicio.isoformat()}
    else:
        start = {"date": inicio.isoformat()}

    cancelado = str(componente.get("STATUS", "")).upper() == "CANCELLED"
    return {
        "id": identificador,
        "origem": "icloud",
        "status": "cancelled" if cancelado else "confirmed",
        "summary": str(componente.get("SUMMARY", "")),
        "location": str(componente.get("LOCATION", "")) or None,
        "start": start,
    }


def buscar_eventos_icloud(url, usuario, senha, inicio, fim, fuso):
    eventos = []
    try:
        with DAVClient(url=url, username=usuario, password=senha, timeout=15) as cliente:
            for agenda in cliente.principal().calendars():
                for item in agenda.search(start=inicio, end=fim, event=True, expand=True):
                    for componente in item.icalendar_instance.walk("VEVENT"):
                        evento = converter_evento(componente, fuso)
                        if evento:
                            eventos.append(evento)
    except AuthorizationError as erro:
        raise FalhaICloud("login recusado pelo iCloud (confira o e-mail e a senha de app)") from erro
    except Exception as erro:
        raise FalhaICloud(f"não consegui ler o iCloud ({type(erro).__name__})") from erro
    return eventos
