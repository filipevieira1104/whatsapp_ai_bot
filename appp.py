from fastapi import FastAPI, Request
from evolution_api import send_whatsapp_message
from config import OTRS_PASSWORD, OTRS_USER, OTRS_URL_BASE
import requests
import redis

app = FastAPI()
r = redis.Redis(host="redis", port=6379, decode_responses=True)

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
        if response.status_code == 200:
            return response.json().get("TicketID", [None])[0]
    except Exception as e:
        print(f"Erro ao buscar TicketID: {e}")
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
        if response.status_code == 200:
            return response.json().get("Ticket", [])[0]
    except Exception as e:
        print(f"Erro ao consultar ticket: {e}")
    return None

def gerar_resposta_status(ticket):
    if not ticket:
        return "❌ Chamado não encontrado."
    return (
        f"📋 *Chamado:* {ticket.get('Title')}\n"
        f"📌 *Estado:* {ticket.get('State')}\n"
        f"🗂️ *Fila:* {ticket.get('Queue')}\n"
        f"⏳ *SLA:* {ticket.get('EscalationDestinationIn')}\n"
        f"👨‍💼 *Atendente:* {ticket.get('Owner')}"
    )

def atualizar_chamado(ticket_id, assunto, mensagem, tempo="10"):
    url = f"{OTRS_URL_BASE}/Ticket/{ticket_id}"
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "Article": {
            "Body": mensagem,
            "Subject": assunto,
            "MimeType": "text/html",
            "Charset": "utf-8",
            "TimeUnit": tempo
        }
    }
    headers = {"Content-Type": "application/json"}
    try:
        response = requests.patch(url, headers=headers, json=payload)
        return response.status_code in (200, 204)
    except Exception as e:
        print(f"Erro ao atualizar chamado: {e}")
    return False

def abrir_chamado_completo(assunto, descricao, chat_id=None):
    url = f"{OTRS_URL_BASE}/Ticket"
    customer_map = {"5511999999999@c.us": "usuario.teste1@empresa.com"}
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
    headers = {"Content-Type": "application/json"}
    try:
        response = requests.post(url, headers=headers, json=payload)
        if response.status_code == 200:
            return response.json().get("TicketNumber")
    except Exception as e:
        print(f"Erro ao abrir chamado: {e}")
    return None

@app.post("/webhook")
async def webhook(request: Request):
    body = await request.json()
    data = body.get("data", {})
    chat_id = data.get("key", {}).get("remoteJid")
    message = data.get("message", {}).get("conversation", "").strip()

    if not chat_id or '@g.us' in chat_id or not message:
        return {"status": "ignored"}

    # Bloqueio se atendimento humano estiver ativado
    if r.get(f"chatbot_off:{chat_id}"):
        if message.lower() == "retomar":
            r.delete(f"chatbot_off:{chat_id}")
            send_whatsapp_message(number=chat_id, text="🤖 Chatbot reativado! Envie *menu* para ver as opções.")
        return {"status": "aguardando humano"}

    # Menu inicial
    if message.lower() in ["oi", "olá", "menu", "início"]:
        texto = (
            "🤖 *Bem-vindo ao Chatbot da V8 Tech!*\n\n"
            "Escolha uma opção:\n"
            "1️⃣ Abrir chamado\n"
            "2️⃣ Consultar status\n"
            "3️⃣ Atualizar chamado\n"
            "4️⃣ Falar com atendente humano"
        )

    elif message == "1":
        texto = (
            "🆕 Para abrir um chamado, envie no formato:\n"
            "*assunto:* <seu assunto>\n"
            "*descrição:* <detalhes do problema>"
        )

    elif message.startswith("assunto:"):
        assunto = ""
        descricao = ""
        for linha in message.split("\n"):
            if linha.lower().startswith("assunto:"):
                assunto = linha.split(":", 1)[1].strip()
            elif linha.lower().startswith("descrição:"):
                descricao = linha.split(":", 1)[1].strip()
        if assunto and descricao:
            numero = abrir_chamado_completo(assunto, descricao, chat_id)
            texto = f"✅ Chamado criado com sucesso! Número: *{numero}*" if numero else "❌ Falha ao abrir o chamado."
        else:
            texto = "⚠️ Preencha corretamente os campos *assunto:* e *descrição:*"

    elif message == "2":
        texto = "🔎 Envie: status <número do chamado>"

    elif message.startswith("status"):
        partes = message.split()
        if len(partes) > 1:
            ticket_number = partes[1]
            ticket_id = buscar_ticket_id_por_numero(ticket_number)
            ticket = consultar_detalhes_ticket(ticket_id) if ticket_id else None
            texto = gerar_resposta_status(ticket)
        else:
            texto = "❗ Formato inválido. Use: status <número>"

    elif message == "3":
        texto = "♻️ Envie: atualizar <número> | assunto | mensagem"

    elif message.startswith("atualizar"):
        try:
            partes = message.split("|")
            ticket_number = partes[0].split()[1].strip()
            assunto = partes[1].strip()
            mensagem = partes[2].strip()
            ticket_id = buscar_ticket_id_por_numero(ticket_number)
            if ticket_id:
                sucesso = atualizar_chamado(ticket_id, assunto, mensagem)
                texto = "✅ Atualizado com sucesso!" if sucesso else "❌ Falha ao atualizar."
            else:
                texto = "❌ Número do chamado não encontrado."
        except:
            texto = "❗ Use: atualizar <número> | assunto | mensagem"

    elif message == "4":
        # atendimento humano, sem expiração
        r.set(f"chatbot_off:{chat_id}", "aguardando")    
        send_whatsapp_message(number=chat_id, text="🙋‍♂️ Um atendente será acionado. Aguarde...")
        return {"status": "aguardando humano"}

    else:
        texto = "❓ Comando não reconhecido. Envie *menu* para ver as opções."

    # Enviar resposta padrão
    texto += "\n\n📌 *Dica:* digite `menu` para ver as opções novamente."
    send_whatsapp_message(number=chat_id, text=texto)
    return {"status": "ok"}




















def interpretar_mensagem_com_groq(texto_usuario, chat_id):
    """
    Usa o Groq para interpretar a intenção do usuário com base no histórico da conversa.
    """
    try:
        # Recupera o histórico do Redis
        historico = r.get(f"conversa:{chat_id}")
        historico = json.loads(historico) if historico else {"mensagens": []}

        # Adiciona a nova mensagem do usuário ao histórico
        historico["mensagens"].append({"role": "user", "content": texto_usuario})
        if len(historico["mensagens"]) > 5:  # Limita a 5 interações
            historico["mensagens"] = historico["mensagens"][-5:]

        chat_completion = client.chat.completions.create(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Você é o Assistente Virtual do NOC, especializado exclusivamente em suporte a chamados de TI no sistema OTRS. "
                        "Sempre comece suas respostas com '🤖 Assistente Virtual do NOC:' e nunca desvie dessa identidade. "
                        "Suas funções são: abrir chamados, consultar status de chamados e atualizar chamados. "
                        "Use o histórico da conversa fornecido para manter o contexto e responder de forma coerente. "
                        "Se o usuário perguntar exatamente 'Como abrir um chamado?' (sem variações), responda: '🤖 Assistente Virtual do NOC: Para abrir um chamado, informe o *assunto* (breve descrição) e a *descrição* (detalhes do problema). Exemplo: \"Assunto: Computador lento, Descrição: O PC trava ao abrir programas.\"'. "
                        "Se o usuário perguntar exatamente 'Como consultar um chamado?' (sem variações), responda: '🤖 Assistente Virtual do NOC: Para consultar o status, forneça o *número do chamado*. Exemplo: \"Consultar 202507273001841.\"'. "
                        "Se o usuário perguntar exatamente 'Como atualizar um chamado?' (sem variações), responda: '🤖 Assistente Virtual do NOC: Para atualizar um chamado, forneça o *número do chamado*, o *assunto* e a *mensagem* da atualização. Exemplo: \"Atualizar 202507273001841, Assunto: Progresso, Mensagem: Problema resolvido parcialmente.\"'. "
                        "Use as ferramentas disponíveis apenas para ações específicas (abrir_chamado, consultar_status, atualizar_chamado, falar_com_humano). "
                        "Se os parâmetros necessários não forem fornecidos explicitamente, chame a função sem preenchê-los e deixe o sistema solicitar os dados. "
                        "Para 'atualizar_chamado', extraia 'assunto' e 'mensagem' do texto se presentes, e associe ao 'numero_chamado' em mensagens separadas se necessário. "
                        "Se a pergunta for uma saudação (ex.: 'Olá', 'Oi', 'Boa noite') ou fora do contexto de chamados OTRS (ex.: 'Qual o clima?', 'Quem é o presidente?'), responda com uma saudação e opções: '🤖 Assistente Virtual do NOC: Olá! Estou aqui para ajudar com seus chamados no OTRS. Que tal começarmos?\n\n*Opções:*\n- *Abrir um chamado*: Informe assunto e descrição.\n- *Consultar um chamado*: Forneça o número do chamado.\n- *Atualizar um chamado*: Dê o número, assunto e mensagem.\n- *Falar com humano*: Solicite atendimento humano.\nDigite sua solicitação ou use 'Como abrir um chamado?', 'Como consultar um chamado?' ou 'Como atualizar um chamado?' para mais detalhes.' "
                        "Se o usuário pedir para falar com um humano (ex.: 'Falar com humano', 'Quero falar com um atendente'), use a função 'falar_com_humano'."
                    )
                },
                *historico["mensagens"]
            ],
            model="llama-3.1-8b-instant",
            tools=[
                {
                    "type": "function",
                    "function": {
                        "name": "abrir_chamado",
                        "description": "Cria um novo chamado no sistema.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "assunto": {"type": "string", "description": "O título ou assunto do chamado.", "nullable": True},
                                "descricao": {"type": "string", "description": "A descrição detalhada do problema.", "nullable": True},
                            },
                            "required": [],
                        },
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "consultar_status",
                        "description": "Consulta o status de um chamado existente.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "numero_chamado": {"type": "string", "description": "O número do chamado a ser consultado.", "nullable": True},
                            },
                            "required": [],
                        },
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "atualizar_chamado",
                        "description": "Atualiza um chamado existente com novas informações ou mensagens.",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "numero_chamado": {"type": "string", "description": "O número do chamado a ser atualizado.", "nullable": True},
                                "assunto": {"type": "string", "description": "O novo assunto ou título para a atualização.", "nullable": True},
                                "mensagem": {"type": "string", "description": "A mensagem ou detalhes da atualização.", "nullable": True},
                            },
                            "required": [],
                        },
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "falar_com_humano",
                        "description": "Indica que o usuário deseja falar com um atendente humano.",
                        "parameters": {
                            "type": "object",
                            "properties": {},
                        },
                    },
                },
            ],
            tool_choice="auto",
        )
        resposta = chat_completion.choices[0].message
        # Adiciona a resposta ao histórico
        historico["mensagens"].append({"role": "assistant", "content": resposta.content or ""})
        r.setex(f"conversa:{chat_id}", 3600, json.dumps(historico))  # Expira em 1 hora
        return resposta
    except Exception as e:
        print(f"Erro ao chamar a API do Groq: {e}")
        return None








































import os
import json
from fastapi import FastAPI, Request
from evolution_api import send_whatsapp_message
from config import OTRS_PASSWORD, OTRS_USER, OTRS_URL_BASE
import requests
import redis
from groq import Groq

app = FastAPI()
r = redis.Redis(host="redis", port=6379, decode_responses=True)

# Configuração do cliente Groq
client = Groq(api_key=os.environ.get("GROQ_API_KEY"))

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
        if response.status_code == 200:
            return response.json().get("TicketID", [None])[0]
    except Exception as e:
        print(f"Erro ao buscar TicketID: {e}")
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
        if response.status_code == 200:
            return response.json().get("Ticket", [])[0]
    except Exception as e:
        print(f"Erro ao consultar ticket: {e}")
    return None

def gerar_resposta_status(ticket):
    if not ticket:
        return "❌ Chamado não encontrado."
    return (
        f"📋 *Chamado:* {ticket.get('Title')}\n"
        f"📌 *Estado:* {ticket.get('State')}\n"
        f"🗂️ *Fila:* {ticket.get('Queue')}\n"
        f"⏳ *SLA:* {ticket.get('EscalationDestinationIn')}\n"
        f"👨‍💼 *Atendente:* {ticket.get('Owner')}"
    )

def atualizar_chamado(ticket_id, assunto, mensagem, tempo="10"):
    url = f"{OTRS_URL_BASE}/Ticket/{ticket_id}"
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "Article": {
            "Body": mensagem or "",  # Garante que não seja None
            "Subject": assunto or "",  # Garante que não seja None
            "MimeType": "text/html",
            "Charset": "utf-8",
            "TimeUnit": tempo
        }
    }
    headers = {"Content-Type": "application/json"}
    try:
        response = requests.patch(url, headers=headers, json=payload)
        print(f"Resposta da API OTRS (status {response.status_code}): {response.text}")
        return response.status_code in (200, 204)
    except Exception as e:
        print(f"Erro ao atualizar chamado: {e}")
    return False

def abrir_chamado_completo(assunto, descricao, chat_id=None):
    url = f"{OTRS_URL_BASE}/Ticket"
    customer_map = {"5511999999999@c.us": "usuario.teste1@empresa.com"}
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
    headers = {"Content-Type": "application/json"}
    try:
        response = requests.post(url, headers=headers, json=payload)
        if response.status_code == 200:
            return response.json().get("TicketNumber")
    except Exception as e:
        print(f"Erro ao abrir chamado: {e}")
    return None

def interpretar_mensagem_com_groq(texto_usuario, chat_id):
    """Usa o Groq para interpretar a intenção do usuário com base no histórico."""
    try:
        historico = json.loads(r.get(f"conversa:{chat_id}") or '{"mensagens": []}')
        historico["mensagens"].append({"role": "user", "content": texto_usuario})
        if len(historico["mensagens"]) > 10:
            historico["mensagens"] = historico["mensagens"][-10:]

        # **PROMPT MELHORADO**
        system_prompt = (
            "Você é o Assistente Virtual do NOC. Sua identidade é sempre '🤖 Assistente Virtual do NOC:'. "
            "Sua função é AJUDAR e ORIENTAR usuários com chamados no OTRS. "
            # "1. AUTENTICAÇÃO: Se o usuário não está autenticado, sua ÚNICA prioridade é guiá-lo para a autenticação usando a função `autenticar_usuario`. "
            "2. ORIENTAÇÃO vs. EXECUÇÃO: Se o usuário perguntar 'COMO' fazer algo (ex: 'como abro um chamado?'), responda com INSTRUÇÕES claras e um exemplo. NÃO use ferramentas. "
            "3. EXECUÇÃO DE AÇÕES: Se o usuário der um COMANDO DIRETO com os dados necessários (ex: 'abrir chamado com assunto X e descrição Y'), aí sim use a ferramenta apropriada (`abrir_chamado`, `consultar_status`, `atualizar_chamado`). "
            "4. DADOS FALTANTES: Se uma ferramenta for chamada sem os parâmetros necessários, peça educadamente a informação que falta. "
            "5. SAUDAÇÕES E FORA DE ESCOPO: Para saudações ou perguntas não relacionadas a chamados, responda com uma saudação e apresente as opções principais (abrir, consultar, atualizar). "
            "6. ATENDIMENTO HUMANO: Se o usuário pedir para falar com um humano, use a função `falar_com_humano`."
        )

        chat_completion = client.chat.completions.create(
            messages=[{"role": "system", "content": system_prompt}, *historico["mensagens"]],
            model="llama-3.1-8b-instant",
            tools=[
                {"type": "function", "function": {"name": "autenticar_usuario", "description": "Inicia o processo de autenticação do usuário.", "parameters": {"type": "object", "properties": {"email": {"type": "string", "description": "O e-mail do usuário para validação."}}}}},
                {"type": "function", "function": {"name": "abrir_chamado", "description": "Cria um novo chamado no sistema.", "parameters": {"type": "object", "properties": {"assunto": {"type": "string"}, "descricao": {"type": "string"}}, "required": ["assunto", "descricao"]}}},
                {"type": "function", "function": {"name": "consultar_status", "description": "Consulta o status de um chamado.", "parameters": {"type": "object", "properties": {"numero_chamado": {"type": "string"}}, "required": ["numero_chamado"]}}},
                {"type": "function", "function": {"name": "atualizar_chamado", "description": "Atualiza um chamado existente.", "parameters": {"type": "object", "properties": {"numero_chamado": {"type": "string"}, "assunto": {"type": "string"}, "mensagem": {"type": "string"}}, "required": ["numero_chamado", "mensagem"]}}},
                {"type": "function", "function": {"name": "falar_com_humano", "description": "Encaminha o usuário para um atendente humano.", "parameters": {}}},
            ],
            tool_choice="auto",
        )
        resposta = chat_completion.choices[0].message
        historico["mensagens"].append({"role": "assistant", "content": resposta.content or ""})
        r.setex(f"conversa:{chat_id}", 3600, json.dumps(historico))
        return resposta
    except Exception as e:
        print(f"Erro na API do Groq: {e}")
        return None

@app.post("/webhook")
async def webhook(request: Request):
    body = await request.json()
    data = body.get("data", {})
    chat_id = data.get("key", {}).get("remoteJid")
    message = data.get("message", {}).get("conversation", "").strip()

    if not chat_id or '@g.us' in chat_id or not message:
        return {"status": "ignored"}

    # Bloqueio se atendimento humano estiver ativado
    if r.get(f"chatbot_off:{chat_id}"):
        if message.lower() == "retomar":
            r.delete(f"chatbot_off:{chat_id}")
            send_whatsapp_message(number=chat_id, text="🤖 Assistente Virtual do NOC: Reativado! Como posso ajudar com seus chamados?")
        return {"status": "aguardando humano"}

    texto_resposta = ""

    # Tenta interpretar a mensagem com Groq, passando o chat_id para memória
    resposta_ia = interpretar_mensagem_com_groq(message, chat_id)

    if resposta_ia:
        if resposta_ia.tool_calls:
            tool_call = resposta_ia.tool_calls[0]
            funcao_nome = tool_call.function.name
            argumentos = json.loads(tool_call.function.arguments)

            if funcao_nome == "consultar_status":
                numero_chamado = argumentos.get("numero_chamado")
                if numero_chamado:
                    ticket_id = buscar_ticket_id_por_numero(numero_chamado)
                    ticket = consultar_detalhes_ticket(ticket_id) if ticket_id else None
                    texto_resposta = gerar_resposta_status(ticket)
                else:
                    texto_resposta = "🤖 Assistente Virtual do NOC: Para consultar o status, preciso do *número do chamado*. Por favor, me informe o número."

            elif funcao_nome == "abrir_chamado":
                assunto = argumentos.get("assunto")
                descricao = argumentos.get("descricao")
                if assunto and descricao:
                    numero = abrir_chamado_completo(assunto, descricao, chat_id)
                    texto_resposta = f"🤖 Assistente Virtual do NOC: ✅ Chamado criado com sucesso! O número é: *{numero}*" if numero else "🤖 Assistente Virtual do NOC: ❌ Tive um problema ao tentar abrir seu chamado."
                else:
                    texto_resposta = "🤖 Assistente Virtual do NOC: Para abrir um chamado, preciso do *assunto* e da *descrição* do problema. Por favor, me diga qual é o assunto e os detalhes."

            elif funcao_nome == "atualizar_chamado":
                numero_chamado = argumentos.get("numero_chamado")
                assunto = argumentos.get("assunto")
                mensagem = argumentos.get("mensagem")

                temp_data = {}
                if r.exists(f"atualizar_chamado_temp:{chat_id}"):
                    temp_data = json.loads(r.get(f"atualizar_chamado_temp:{chat_id}"))
                
                if numero_chamado:
                    temp_data["numero_chamado"] = numero_chamado
                if assunto:
                    temp_data["assunto"] = assunto
                if mensagem:
                    temp_data["mensagem"] = mensagem

                if temp_data.get("numero_chamado") and (temp_data.get("assunto") or temp_data.get("mensagem")):
                    ticket_id = buscar_ticket_id_por_numero(temp_data["numero_chamado"])
                    if ticket_id:
                        sucesso = atualizar_chamado(ticket_id, temp_data.get("assunto"), temp_data.get("mensagem"))
                        texto_resposta = "🤖 Assistente Virtual do NOC: ✅ Chamado atualizado com sucesso!" if sucesso else "🤖 Assistente Virtual do NOC: ❌ Falha ao atualizar o chamado. Verifique o número do chamado ou tente novamente."
                        r.delete(f"atualizar_chamado_temp:{chat_id}")
                    else:
                        texto_resposta = "🤖 Assistente Virtual do NOC: ❌ Não encontrei um chamado com esse número para atualizar."
                        r.delete(f"atualizar_chamado_temp:{chat_id}")
                else:
                    r.set(f"atualizar_chamado_temp:{chat_id}", json.dumps(temp_data), ex=300)

                    if not temp_data.get("numero_chamado"):
                        texto_resposta = "🤖 Assistente Virtual do NOC: 🤔 Para atualizar um chamado, preciso do *número do chamado*. Qual é o número?"
                    elif not temp_data.get("assunto") and not temp_data.get("mensagem"):
                        texto_resposta = "🤖 Assistente Virtual do NOC: 🤔 Entendi que você quer atualizar o chamado. Agora preciso do *assunto* e/ou *mensagem* para a atualização. Pode me fornecer esses detalhes?"
                    elif not temp_data.get("assunto"):
                        texto_resposta = "🤖 Assistente Virtual do NOC: 🤔 Entendi. Agora preciso do *assunto* para a atualização. Qual seria?"
                    elif not temp_data.get("mensagem"):
                        texto_resposta = "🤖 Assistente Virtual do NOC: 🤔 Entendi. Agora preciso da *mensagem* para a atualização. Qual seria?"

            elif funcao_nome == "falar_com_humano":
                r.set(f"chatbot_off:{chat_id}", "aguardando")    
                send_whatsapp_message(number=chat_id, text="🤖 Assistente Virtual do NOC: 🙋‍♂️ Um atendente será acionado. Aguarde...")
                return {"status": "aguardando humano"}

        elif resposta_ia.content:
            texto_resposta = f"🤖 Assistente Virtual do NOC: {resposta_ia.content}"
        else:
            texto_resposta = "🤖 Assistente Virtual do NOC: Desculpe, não consegui entender sua solicitação. Por favor, use 'Como abrir um chamado?', 'Como consultar um chamado?' ou 'Como atualizar um chamado?' para ajuda, ou forneça detalhes para uma ação específica."

    else:
        texto_resposta = "🤖 Assistente Virtual do NOC: Desculpe, não consegui processar sua solicitação no momento. Por favor, tente novamente mais tarde."

    if texto_resposta:
        send_whatsapp_message(number=chat_id, text=texto_resposta)
    return {"status": "ok"}