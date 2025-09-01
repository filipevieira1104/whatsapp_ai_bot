from dotenv import load_dotenv
import os

load_dotenv()

EVOLUTION_API_URL = os.getenv('EVOLUTION_API_URL')
EVOLUTION_INSTANCE_NAME = os.getenv('EVOLUTION_INSTANCE_NAME')
AUTHENTICATION_API_KEY = os.getenv('AUTHENTICATION_API_KEY')

OTRS_URL_BASE = os.getenv('OTRS_URL_BASE')

OTRS_USER = os.getenv('OTRS_USER')
OTRS_PASSWORD = os.getenv('OTRS_PASSWORD')