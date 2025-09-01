from config import EVOLUTION_API_URL, EVOLUTION_INSTANCE_NAME, AUTHENTICATION_API_KEY
import requests

def send_whatsapp_message(number, text):
    url = f'{EVOLUTION_API_URL}/message/sendText/{EVOLUTION_INSTANCE_NAME}'
    headers = {
        'apikey': AUTHENTICATION_API_KEY,
        'Content-Type': 'application/json'
    }
    payload = {
        'number': number,
        'text': text,
    }
    
    try:
        response = requests.post(url=url, json=payload, headers=headers)
        response.raise_for_status()  # dispara erro se o status não for 200
        print(f'Mensagem enviada para {number}')
    except requests.exceptions.RequestException as e:
        print(f'Erro ao enviar mensagem para {number}: {e}')