import os

# Os testes nunca usam o banco online: o .env pode ter DATABASE_URL (Neon) e load_dotenv nao sobrescreve
# uma variavel ja definida, mesmo vazia.
os.environ["DATABASE_URL"] = ""
