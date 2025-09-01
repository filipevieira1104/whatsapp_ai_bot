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
    """Gera uma resposta em linguagem natural sobre o status de um chamado.

    Em vez de usar ícones e formatação pesada, a resposta descreve o
    chamado de maneira mais conversacional, tornando a interação mais
    humana. Se o ticket não for encontrado, retorna uma mensagem de
    erro simples.
    """
    if not ticket:
        return "❌ Chamado não encontrado."

    title = ticket.get('Title') or "(Sem título)"
    state = ticket.get('State') or "(Sem estado)"
    queue = ticket.get('Queue') or "(Sem fila)"
    sla = ticket.get('EscalationDestinationIn') or "(Sem SLA)"
    owner = ticket.get('Owner') or "(Sem atendente)"

    return (
        f"O chamado \"{title}\" está com o estado *{state}*. "
        f"Ele se encontra na fila *{queue}*. "
        f"O tempo restante de SLA é {sla} e o atendente responsável é {owner}."
    )

def atualizar_chamado(ticket_id, assunto, mensagem, tempo="10"):
    url = f"{OTRS_URL_BASE}/Ticket/{ticket_id}"
    payload = {
        "UserLogin": OTRS_USER,
        "Password": OTRS_PASSWORD,
        "Article": {
            "Body": mensagem or "",
            "Subject": assunto or "",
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
            "Charset": "utf-8"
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

# --- FUNÇÃO DE INTERPRETAÇÃO DA IA ---
def interpretar_mensagem_com_groq(texto_usuario, chat_id):
    try:
        historico = json.loads(r.get(f"conversa:{chat_id}") or '{"mensagens": []}')
        historico["mensagens"].append({"role": "user", "content": texto_usuario})
        if len(historico["mensagens"]) > 10:
            historico["mensagens"] = historico["mensagens"][-10:]

        #
        # Definição de prompt do sistema
        #
        # Para reduzir alucinações e garantir que a IA permaneça dentro do escopo
        # do Assistente Virtual do NOC, fornecemos instruções detalhadas. Além
        # das regras existentes sobre uso de ferramentas, também instruímos o
        # modelo a recusar solicitações fora de escopo e a não inventar
        # informações. Este prompt é sempre a primeira mensagem enviada ao
        # modelo, conforme recomendado na documentação da Groq, e deve ser
        # mantido conciso e claro para orientar o comportamento da IA.
        system_prompt = (
            "Você é o '🤖 Assistente Virtual do NOC'. Sua regra principal é: NUNCA chame uma função (ferramenta) se os parâmetros obrigatórios não tiverem sido fornecidos de forma explícita. "
            "Se o usuário insistir em um comando sem os dados (ex: 'abrir chamado' repetidamente), sua resposta DEVE ser 'Para abrir o chamado, preciso que me informe o assunto e a descrição do problema.'. "
            "Se o usuário perguntar 'COMO' fazer algo, responda com INSTRUÇÕES e um exemplo, sem usar ferramentas. "
            "Se o usuário fornecer apenas parte dos dados, peça a informação que falta. "
            "SÓ use a ferramenta quando tiver TODAS as informações necessárias. "
            "Se o usuário confirmar uma ação com 'sim', 'ok', 'confirmo', chame a ferramenta correspondente com os dados já coletados. "
            "Importante: você deve recusar gentilmente qualquer solicitação que esteja fora do escopo de abertura, consulta ou atualização de chamados, ou de encaminhar para um atendente humano. Se o usuário perguntar sobre futebol, política, notícias ou qualquer assunto não relacionado ao OTRS, responda de forma cordial que não pode ajudar porque é um assistente virtual do NOC voltado exclusivamente à gestão de chamados OTRS. "
            "Nunca forneça informações, opiniões ou conselhos sobre assuntos externos e nunca invente dados. Se não souber ou se não for permitido responder, diga que é um assistente limitado à gestão de chamados e ofereça opções de como posso ajudar (por exemplo, abrir, consultar ou atualizar um chamado). "
            "Mantenha um tom amigável e humano nas respostas, usando linguagem natural e clara, para que o usuário se sinta acolhido, mesmo quando precisar recusar uma solicitação fora de escopo. "
            "Nunca invente ou suponha um número de chamado. Caso um chamado seja criado, informe apenas o número retornado pela função de abertura de chamados. Do mesmo modo, nunca crie respostas fictícias para consultas ou atualizações; use sempre as funções fornecidas para obter e retornar as informações reais. "
            "Quando tiver todas as informações necessárias, chame a função apropriada usando o mecanismo de ferramentas (abrir_chamado, consultar_status ou atualizar_chamado). "
            "Não inclua a chamada de função ou a marca <function>... no conteúdo da resposta enviada ao usuário; use a ferramenta de forma silenciosa e retorne apenas a resposta final ao usuário."
        )

        chat_completion = client.chat.completions.create(
            messages=[{"role": "system", "content": system_prompt}, *historico["mensagens"]],
            model="llama-3.1-8b-instant",
            # Definimos temperatura baixa e top_p baixo para tornar a IA mais determinística e reduzir alucinações【931920499605967†L290-L305】【209125656936102†L80-L93】.
            temperature=0.0,
            top_p=0.3,
            max_tokens=256,
            tools=[
                {"type": "function", "function": {"name": "abrir_chamado", "description": "Cria um novo chamado no sistema.", "parameters": {"type": "object", "properties": {"assunto": {"type": "string"}, "descricao": {"type": "string"}}, "required": ["assunto", "descricao"]}}},
                {"type": "function", "function": {"name": "consultar_status", "description": "Consulta o status de um chamado.", "parameters": {"type": "object", "properties": {"numero_chamado": {"type": "string"}}, "required": ["numero_chamado"]}}},
                {"type": "function", "function": {"name": "atualizar_chamado", "description": "Atualiza um chamado existente.", "parameters": {"type": "object", "properties": {"numero_chamado": {"type": "string"}, "assunto": {"type": "string"}, "mensagem": {"type": "string"}}, "required": ["numero_chamado", "mensagem"]}}},
                {"type": "function", "function": {"name": "falar_com_humano", "description": "Encaminha o usuário para um atendente humano.", "parameters": {}}},
            ],
            tool_choice="auto",
        )
        resposta = chat_completion.choices[0].message
        # Salva o histórico apenas se a resposta não for uma chamada de ferramenta, para evitar loops
        if resposta.content:
            historico["mensagens"].append({"role": "assistant", "content": resposta.content})
            r.setex(f"conversa:{chat_id}", 3600, json.dumps(historico))
        return resposta
    except Exception as e:
        print(f"Erro na API do Groq: {e}")
        return None

# --- WEBHOOK PRINCIPAL (Lógica Centralizada e Aprimorada) ---
@app.post("/webhook")
async def webhook(request: Request):
    body = await request.json()
    data = body.get("data", {})
    chat_id = data.get("key", {}).get("remoteJid")
    message = data.get("message", {}).get("conversation", "").strip()
    message_lower = message.lower()

    if not chat_id or '@g.us' in chat_id or not message:
        return {"status": "ignored"}

    if r.get(f"chatbot_off:{chat_id}"):
        if message_lower == "retomar":
            r.delete(f"chatbot_off:{chat_id}")
            send_whatsapp_message(number=chat_id, text="🤖 Assistente Virtual do NOC: Reativado! Como posso ajudar?")
        return {"status": "aguardando humano"}

    ### Gerenciamento de Estado para Ações Pendentes (Confirmação) ###
    estado_pendente_key = f"estado_pendente:{chat_id}"
    estado_pendente = r.get(estado_pendente_key)

    if estado_pendente:
        estado = json.loads(estado_pendente)
        acao_pendente = estado.get("acao")

        # Fluxo de confirmação para ABRIR CHAMADO
        if acao_pendente == "confirmar_abertura":
            if message_lower in ["sim", "s", "ok", "confirmo"]:
                dados = estado["dados"]
                numero = abrir_chamado_completo(dados["assunto"], dados["descricao"], chat_id)
                texto_resposta = f"🤖 Assistente Virtual do NOC: ✅ Chamado criado com sucesso! O número é: *{numero}*" if numero else "🤖 Assistente Virtual do NOC: ❌ Tive um problema ao tentar abrir seu chamado."
                r.delete(estado_pendente_key)
            elif message_lower in ["não", "n", "cancela", "cancelar"]:
                texto_resposta = "🤖 Assistente Virtual do NOC: Abertura de chamado cancelada."
                r.delete(estado_pendente_key)
            else:
                texto_resposta = "🤖 Assistente Virtual do NOC: Por favor, responda com 'sim' para confirmar ou 'não' para cancelar."
            
            send_whatsapp_message(number=chat_id, text=texto_resposta)
            return {"status": "ok"}

    ### Lógica de fluxo normal com validação de segurança ###
    # Neste ponto, enviamos a mensagem diretamente à IA. Toda a lógica de
    # restrição de escopo e cordialidade fica definida no prompt do sistema da IA.
    resposta_ia = interpretar_mensagem_com_groq(message, chat_id)
    texto_resposta = ""

    # --- Tratamento de chamadas de função incorporadas em texto ---
    #
    # Em alguns casos, o modelo pode retornar a chamada de função embutida no
    # conteúdo da mensagem, por exemplo: "<function>consultar_status>{\"numero_chamado\": \"123\"}</function>"
    # Para lidar com isso, detectamos esse padrão, extraímos a função e os
    # argumentos, chamamos a função apropriada e ignoramos o texto original.
    if resposta_ia and resposta_ia.content:
        content = resposta_ia.content.strip()
        if '<function>' in content and '</function>' in content:
            try:
                inicio = content.find('<function>') + len('<function>')
                fim = content.find('</function>')
                chamada = content[inicio:fim].strip()
                # separa nome e json
                # Exemplo: 'consultar_status>{"numero_chamado": "2025082593001898"}'
                if '>' in chamada:
                    nome_func, args_str = chamada.split('>', 1)
                    funcao_nome = nome_func.strip()
                    argumentos = json.loads(args_str.strip())
                    # Executa conforme função
                    if funcao_nome == 'consultar_status':
                        numero_chamado = argumentos.get('numero_chamado')
                        if numero_chamado:
                            ticket_id = buscar_ticket_id_por_numero(numero_chamado)
                            ticket = consultar_detalhes_ticket(ticket_id) if ticket_id else None
                            texto_resposta = gerar_resposta_status(ticket)
                    elif funcao_nome == 'abrir_chamado':
                        assunto = argumentos.get('assunto')
                        descricao = argumentos.get('descricao')
                        if assunto and descricao:
                            # Pede confirmação antes de abrir
                            dados_para_confirmar = {"acao": "confirmar_abertura", "dados": {"assunto": assunto, "descricao": descricao}}
                            r.setex(f"estado_pendente:{chat_id}", 300, json.dumps(dados_para_confirmar))
                            texto_resposta = (
                                f"🤖 Assistente Virtual do NOC: Por favor, confirme os dados para a abertura do chamado:\n\n"
                                f"📝 *Assunto:* {assunto}\n"
                                f"📄 *Descrição:* {descricao}\n\n"
                                f"Você confirma a abertura? (responda com *sim* ou *não*)"
                            )
                    elif funcao_nome == 'atualizar_chamado':
                        numero_chamado = argumentos.get('numero_chamado')
                        assunto = argumentos.get('assunto')
                        mensagem = argumentos.get('mensagem')
                        ticket_id = buscar_ticket_id_por_numero(numero_chamado)
                        if ticket_id and (assunto or mensagem):
                            sucesso = atualizar_chamado(ticket_id, assunto, mensagem)
                            texto_resposta = "🤖 Assistente Virtual do NOC: ✅ Chamado atualizado com sucesso!" if sucesso else "🤖 Assistente Virtual do NOC: ❌ Falha ao atualizar o chamado."
                    # Não enviar a mensagem original do modelo
                    if texto_resposta:
                        send_whatsapp_message(number=chat_id, text=texto_resposta)
                        return {"status": "ok"}
            except Exception:
                # Em caso de falha no parsing, seguimos com a lógica normal
                pass

    if resposta_ia and resposta_ia.tool_calls:
        tool_call = resposta_ia.tool_calls[0]
        funcao_nome = tool_call.function.name
        argumentos = json.loads(tool_call.function.arguments)

        if funcao_nome == "abrir_chamado":
            assunto = argumentos.get("assunto")
            descricao = argumentos.get("descricao")

            # CAMADA DE SEGURANÇA: Valida os dados antes de prosseguir
            if assunto and descricao:
                # Em vez de abrir direto, pede confirmação
                dados_para_confirmar = {"acao": "confirmar_abertura", "dados": {"assunto": assunto, "descricao": descricao}}
                r.setex(estado_pendente_key, 300, json.dumps(dados_para_confirmar)) # Expira em 5 min
                
                texto_resposta = (
                    f"🤖 Assistente Virtual do NOC: Por favor, confirme os dados para a abertura do chamado:\n\n"
                    f"📝 *Assunto:* {assunto}\n"
                    f"📄 *Descrição:* {descricao}\n\n"
                    f"Você confirma a abertura? (responda com *sim* ou *não*)"
                )
            else:
                # Se a IA chamou a função incorretamente, o código a corrige
                texto_resposta = "🤖 Assistente Virtual do NOC: Para abrir um chamado, preciso do *assunto* e da *descrição* do problema. Por favor, me diga qual é o assunto e os detalhes."

        elif funcao_nome == "consultar_status":
            numero_chamado = argumentos.get("numero_chamado")
            if numero_chamado:
                ticket_id = buscar_ticket_id_por_numero(numero_chamado)
                ticket = consultar_detalhes_ticket(ticket_id) if ticket_id else None
                texto_resposta = gerar_resposta_status(ticket)
            else:
                texto_resposta = "🤖 Assistente Virtual do NOC: Para consultar o status, preciso do *número do chamado*. Por favor, me informe o número."

        elif funcao_nome == "atualizar_chamado":
            numero_chamado = argumentos.get("numero_chamado")
            assunto = argumentos.get("assunto")
            mensagem = argumentos.get("mensagem")
            ticket_id = buscar_ticket_id_por_numero(numero_chamado)
            if ticket_id and (assunto or mensagem):
                sucesso = atualizar_chamado(ticket_id, assunto, mensagem)
                texto_resposta = "🤖 Assistente Virtual do NOC: ✅ Chamado atualizado com sucesso!" if sucesso else "🤖 Assistente Virtual do NOC: ❌ Falha ao atualizar o chamado."
            else:
                texto_resposta = "🤖 Assistente Virtual do NOC: Para atualizar, preciso do *número do chamado* e da *mensagem* da atualização."

        elif funcao_nome == "falar_com_humano":
            r.set(f"chatbot_off:{chat_id}", "aguardando")
            send_whatsapp_message(number=chat_id, text="🤖 Assistente Virtual do NOC: 🙋‍♂️ Um atendente será acionado. Aguarde...")
            return {"status": "aguardando humano"}

    elif resposta_ia and resposta_ia.content:
        texto_resposta = f"{resposta_ia.content}" # A IA já usa a identidade no prompt
    else:
        texto_resposta = "🤖 Assistente Virtual do NOC: Desculpe, não consegui entender sua solicitação. Por favor, use 'Como abrir um chamado?', 'Como consultar um chamado?' ou 'Como atualizar um chamado?' para ajuda."

    if texto_resposta:
        send_whatsapp_message(number=chat_id, text=texto_resposta)
    return {"status": "ok"}
