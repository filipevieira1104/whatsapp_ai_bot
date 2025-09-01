import json
import requests
import redis
from config import OTRS_USER, OTRS_PASSWORD, OTRS_URL_BASE

r = redis.Redis(host="redis", port=6379, decode_responses=True)

def limpar_estado_conversa(chat_id):
    """Limpa o estado da conversa armazenado no Redis"""
    r.delete(f"proxima_acao:{chat_id}")
    r.delete(f"acao_dados:{chat_id}")

def abrir_chamado_completo(assunto, descricao, chat_id=None):
    """Cria um novo chamado no OTRS com os dados fornecidos"""
    customer_map = {
        "5511999999999@c.us": "usuario.teste1@empresa.com"
    }
    user_email = customer_map.get(chat_id, "usuario.teste1@empresa.com")
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "Ticket": {
            "Title": assunto,
            "Queue": "NOC::OTRS",
            "TypeID": "1",
            "State": "new",
            "PriorityID": "3 normal",
            "CustomerUser": user_email
        },
        "Article": {
            "Subject": assunto,
            "Body": descricao,
            "MimeType": "text/html",
            "Charset": "utf-8",
            "IsVisibleForCustomer": 1,
            "HistoryType": "AddNote",
            "HistoryComment": "Chamado criado via WhatsApp",
            "TimeUnit": 10
        }
    }
    try:
        response = requests.post(f"{OTRS_URL_BASE}/Ticket", headers={"Content-Type": "application/json"}, json=payload)
        if response.status_code == 200:
            return response.json().get("TicketNumber")
    except Exception as e:
        print(f"Erro ao abrir chamado: {e}")
    return None

def buscar_ticket_id_por_numero(ticket_number):
    """Busca o ID interno do chamado pelo número externo"""
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "TicketNumber": ticket_number
    }
    try:
        response = requests.post(f"{OTRS_URL_BASE}/TicketSearch", headers={"Content-Type": "application/json"}, json=payload)
        if response.status_code == 200:
            return response.json().get("TicketID", [None])[0]
    except Exception as e:
        print(f"Erro ao buscar TicketID: {e}")
    return None

def consultar_detalhes_ticket(ticket_id):
    """Retorna os dados detalhados de um chamado"""
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD
    }
    try:
        response = requests.post(f"{OTRS_URL_BASE}/Ticket/{ticket_id}", headers={"Content-Type": "application/json"}, json=payload)
        if response.status_code == 200:
            return response.json().get("Ticket", [])[0]
    except Exception as e:
        print(f"Erro ao consultar detalhes: {e}")
    return None

def atualizar_chamado(ticket_id, assunto, mensagem, tempo="10"):
    """Atualiza um chamado existente com nova mensagem"""
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "Article": {
            "Subject": assunto,
            "Body": mensagem,
            "MimeType": "text/html",
            "Charset": "utf-8",
            "TimeUnit": tempo
        }
    }
    try:
        response = requests.patch(f"{OTRS_URL_BASE}/Ticket/{ticket_id}", headers={"Content-Type": "application/json"}, json=payload)
        return response.status_code in (200, 204)
    except Exception as e:
        print(f"Erro ao atualizar chamado: {e}")
    return False

def gerar_resposta_status(ticket):
    """Gera um texto amigável com os dados do chamado"""
    if not ticket:
        return "❌ Chamado não encontrado."
    return (
        f"📋 *Chamado:* {ticket.get('Title')}\n"
        f"📌 *Estado:* {ticket.get('State')}\n"
        f"🗂️ *Fila:* {ticket.get('Queue')}\n"
        f"⏳ *SLA:* {ticket.get('EscalationDestinationIn')}\n"
        f"👨‍💼 *Atendente:* {ticket.get('Owner')}"
    )
