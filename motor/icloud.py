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

    # evento repetido tem o mesmo uid em todas as ocorrencias
    # o recurrence-id diferencia cada uma pra n virar um aviso so
    identificador = f"icloud:{uid}"
    recorrencia = componente.get("RECURRENCE-ID")
    if recorrencia is not None:
        identificador += f"@{recorrencia.dt.isoformat()}"

    # devolve no mesmo formato do google pra o resto do motor tratar os dois igual
    inicio = dtstart.dt
    if isinstance(inicio, datetime):
        # horario sem fuso eh tratado como horario local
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
            # percorre todas as agendas da conta e em cada uma os eventos do periodo
            # expand=True abre os eventos repetidos em ocorrencias separadas
            for agenda in cliente.principal().calendars():
                for item in agenda.search(start=inicio, end=fim, event=True, expand=True):
                    for componente in item.icalendar_instance.walk("VEVENT"):
                        evento = converter_evento(componente, fuso)
                        if evento:
                            eventos.append(evento)
    except AuthorizationError as erro:
        raise FalhaICloud("login recusado pelo iCloud (confira o e-mail e a senha de app)") from erro
    # a mensagem leva so o tipo do erro pra n vazar usuario ou url no whatsapp
    except Exception as erro:
        raise FalhaICloud(f"não consegui ler o iCloud ({type(erro).__name__})") from erro
    return eventos
