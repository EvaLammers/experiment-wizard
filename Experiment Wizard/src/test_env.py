from dotenv import load_dotenv, find_dotenv
import os

dotenv_path = find_dotenv()
print("Found .env at:", dotenv_path)
load_dotenv(dotenv_path)

print("CORTEX_CLIENT_ID =", os.environ.get('CORTEX_CLIENT_ID'))
print("CORTEX_CLIENT_SECRET =", os.environ.get('CORTEX_CLIENT_SECRET'))