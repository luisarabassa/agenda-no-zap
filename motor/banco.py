import os
import sqlite3
from datetime import datetime, timedelta, timezone


def agora_utc():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Banco:
    def __init__(self, caminho):
        self.caminho = caminho
        os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
        conexao = self.conectar()
        conexao.execute(
            "CREATE TABLE IF NOT EXISTS notificacoes ("
            "chave TEXT PRIMARY KEY, tipo TEXT, evento_id TEXT, mensagem TEXT, enviado_em TEXT)"
        )
        conexao.execute(
            "CREATE TABLE IF NOT EXISTS erros ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, origem TEXT, no TEXT, mensagem TEXT, registrado_em TEXT)"
        )
        conexao.commit()
        conexao.close()

    def conectar(self):
        conexao = sqlite3.connect(self.caminho)
        conexao.row_factory = sqlite3.Row
        return conexao

    # o ? deixa o sqlite colocar o valor sem misturar com o sql e evita sql injection
    def ja_enviada(self, chave):
        conexao = self.conectar()
        linha = conexao.execute("SELECT 1 FROM notificacoes WHERE chave = ?", (chave,)).fetchone()
        conexao.close()
        return linha is not None

    # INSERT OR IGNORE n da erro se a chave ja existir, devolve False nesse caso
    def marcar_enviada(self, chave, tipo, evento_id, mensagem):
        conexao = self.conectar()
        cursor = conexao.execute(
            "INSERT OR IGNORE INTO notificacoes (chave, tipo, evento_id, mensagem, enviado_em) VALUES (?, ?, ?, ?, ?)",
            (chave, tipo, evento_id, mensagem, agora_utc()),
        )
        conexao.commit()
        conexao.close()
        return cursor.rowcount == 1

    def registrar_erro(self, origem, no, mensagem):
        conexao = self.conectar()
        cursor = conexao.execute(
            "INSERT INTO erros (origem, no, mensagem, registrado_em) VALUES (?, ?, ?, ?)",
            (origem, no, mensagem, agora_utc()),
        )
        conexao.commit()
        conexao.close()
        return cursor.lastrowid

    # apaga o historico antigo pq titulo de evento eh dado pessoal
    def apagar_antigos(self, dias):
        limite = (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat(timespec="seconds")
        conexao = self.conectar()
        conexao.execute("DELETE FROM notificacoes WHERE enviado_em < ?", (limite,))
        conexao.execute("DELETE FROM erros WHERE registrado_em < ?", (limite,))
        conexao.commit()
        conexao.close()

    def historico(self, limite):
        conexao = self.conectar()
        enviadas = conexao.execute(
            "SELECT chave, tipo, evento_id, mensagem, enviado_em FROM notificacoes ORDER BY enviado_em DESC LIMIT ?",
            (limite,),
        ).fetchall()
        erros = conexao.execute(
            "SELECT id, origem, no, mensagem, registrado_em FROM erros ORDER BY id DESC LIMIT ?",
            (limite,),
        ).fetchall()
        conexao.close()
        return {"enviadas": [dict(linha) for linha in enviadas], "erros": [dict(linha) for linha in erros]}
