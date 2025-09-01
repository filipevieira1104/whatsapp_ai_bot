import requests
import os

# Configurações da API Znuny (OTRS)
OTRS_URL_BASE = "https://suporte.v8.tech/znuny/nph-genericinterface.pl/Webservice/GenericTicketConnectorREST"
OTRS_URL_TICKET_SEARCH = f"{OTRS_URL_BASE}/TicketSearch"
OTRS_URL_TICKET = f"{OTRS_URL_BASE}/Ticket"

# Autenticação (pode usar variáveis de ambiente, se desejar)
OTRS_USER = os.getenv("OTRS_USER", "usuario.teste1")
OTRS_PASSWORD = os.getenv("OTRS_PASSWORD", "mudar123")

print("🔐 Conectando com:")
print("🔗 URL:", OTRS_URL_TICKET_SEARCH)
print("👤 Usuário:", OTRS_USER)

def buscar_ticket_id_por_numero(ticket_number):
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "TicketNumber": ticket_number
    }
    headers = {"Content-Type": "application/json"}

    response = requests.post(OTRS_URL_TICKET_SEARCH, headers=headers, json=payload)
    print(f"🔍 TicketSearch Status: {response.status_code}")
    print(f"Resposta: {response.text}")

    if response.status_code == 200:
        resultado = response.json()
        return resultado.get("TicketID", [None])[0]
    return None

def buscar_detalhes_ticket(ticket_id):
    url = f"{OTRS_URL_TICKET}/{ticket_id}"
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD
    }
    headers = {"Content-Type": "application/json"}

    response = requests.post(url, headers=headers, json=payload)
    print(f"\n📄 TicketGet Status: {response.status_code}")
    print(f"Resposta: {response.text}")

    if response.status_code == 200:
        data = response.json()
        ticket = data.get("Ticket", [])[0]  # Primeiro ticket do array

        print("\n📋 Resumo do Chamado:")
        print(f"🔖 Título: {ticket.get('Title', 'Título não encontrado')}")
        print(f"📌 Estado: {ticket.get('State', 'Estado não encontrado')}")
        print(f"🗂️ Fila: {ticket.get('Queue', 'Fila não encontrada')}")
        print(f"👤 Cliente: {ticket.get('CustomerUserID', 'Cliente não identificado')}")
        print(f"⏳ SLA restante: {ticket.get('EscalationDestinationIn', 'Sem SLA')}")
        return ticket
    else:
        print("❌ Não foi possível obter os detalhes do ticket.")
        return None

def buscar_artigos_ticket(ticket_id):
    url = f"{OTRS_URL_TICKET}/{ticket_id}/ArticleGet"
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "AllArticles": 1,
        "Attachments": 1,
        "ArticleOrder": "DESC"
    }
    headers = {"Content-Type": "application/json"}

    response = requests.post(url, headers=headers, json=payload)
    print(f"\n📨 ArticleGet Status: {response.status_code}")
    print(f"Resposta: {response.text}")

    if response.status_code == 200:
        data = response.json()
        artigos = data.get("Article", [])
        if not artigos:
            print("⚠️ Nenhum artigo encontrado.")
            return None

        print(f"\n📚 {len(artigos)} artigos encontrados. Exibindo os 3 mais recentes:\n")
        for artigo in artigos[:3]:
            print(f"📝 Assunto: {artigo.get('Subject', 'Sem assunto')}")
            print(f"👤 De: {artigo.get('From', 'Remetente desconhecido')}")
            print(f"📅 Data: {artigo.get('Created', 'Data não informada')}")
            print(f"📎 Tem anexo? {'Sim' if artigo.get('Attachment') else 'Não'}")
            print("-" * 40)
        return artigos
    else:
        print("❌ Falha ao buscar artigos do ticket.")
        return None

# Bloco principal
if __name__ == "__main__":
    ticket_number = "2025061693000373"  # Altere aqui conforme o chamado desejado
    ticket_id = buscar_ticket_id_por_numero(ticket_number)

    if ticket_id:
        print(f"\n✅ Ticket encontrado. ID: {ticket_id}")
        detalhes = buscar_detalhes_ticket(ticket_id)

        if detalhes:
            buscar_artigos_ticket(ticket_id)
        else:
            print("❌ Não foi possível obter os detalhes do ticket.")
    else:
        print("❌ TicketNumber não encontrado.")








from fastapi import FastAPI, Request
from evolution_api import send_whatsapp_message
from config import OTRS_PASSWORD, OTRS_USER, OTRS_URL_BASE
import requests

app = FastAPI()

def buscar_ticket_id_por_numero(ticket_number):
    url = f"{OTRS_URL_BASE}/TicketSearch"
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "TicketNumber": ticket_number
    }
    headers = {"Content-Type": "application/json"}

    try:
        response = requests.post(url, headers=headers, json=payload)
        print(f"🔍 TicketSearch Status: {response.status_code}")
        print(f"Resposta: {response.text}")

        if response.status_code == 200:
            return response.json().get("TicketID", [None])[0]
    except Exception as e:
        print(f"❌ Erro ao buscar TicketID: {e}")
    return None

def consultar_detalhes_ticket(ticket_id):
    url = f"{OTRS_URL_BASE}/Ticket/{ticket_id}"
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD
    }
    headers = {"Content-Type": "application/json"}

    try:
        response = requests.post(url, headers=headers, json=payload)
        print(f"📄 TicketGet Status: {response.status_code}")
        print(f"Resposta: {response.text}")

        if response.status_code == 200:
            data = response.json()
            return data.get("Ticket", [])[0]
    except Exception as e:
        print(f"❌ Erro ao consultar detalhes do ticket: {e}")
    return None

def gerar_resposta_status(ticket):
    if not ticket:
        return "❌ Chamado não encontrado."
    return (
        f"📋 *Chamado:* {ticket.get('Title', 'Sem título')}\n"
        f"📌 *Estado:* {ticket.get('State', 'Desconhecido')}\n"
        f"🗂️ *Fila:* {ticket.get('Queue', 'Não informado')}\n"
        f"⏳ *SLA:* {ticket.get('EscalationDestinationIn', 'Não disponível')}\n"
        f"👨‍💼 *Atendente:* {ticket.get('Owner', 'Não disponível')}"
    )

@app.post("/webhook")
async def webhook(request: Request):
    body = await request.json()
    data = body.get("data", {})
    chat_id = data.get("key", {}).get("remoteJid")
    message = data.get("message", {}).get("conversation")

    if chat_id and message and '@g.us' not in chat_id:
        if message.lower().startswith("status"):
            partes = message.strip().split()
            if len(partes) > 1:
                ticket_number = partes[1]
                ticket_id = buscar_ticket_id_por_numero(ticket_number)

                if ticket_id:
                    ticket = consultar_detalhes_ticket(ticket_id)
                    texto = gerar_resposta_status(ticket)
                else:
                    texto = "❌ Chamado não encontrado. Verifique o número."
            else:
                texto = "❗ Envie no formato: `status <número_do_chamado>`"
        else:
            texto = "👋 Olá! Para consultar um chamado, envie:\n`status <número>`"

        send_whatsapp_message(number=chat_id, text=texto)

    return {"status": "ok"}

