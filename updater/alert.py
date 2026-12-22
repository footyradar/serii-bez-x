"""Кратко съобщение до собственика в Telegram, когато нещо в Actions се провали. Ползва GITHUB_* променливите и TELEGRAM_*."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import push

what = sys.argv[1] if len(sys.argv) > 1 else "Работата"
run = f"{os.environ.get('GITHUB_SERVER_URL', 'https://github.com')}/{os.environ.get('GITHUB_REPOSITORY', '')}/actions/runs/{os.environ.get('GITHUB_RUN_ID', '')}"
txt = f"⚠️ Грешка в Actions: {what}.\nДанните може да не са обновени. Ако се повтори, отвори:\n{run}"
for c in push.owner_chats():
    push.tg_send(c, txt)
print("аларма изпратена" if push.owner_chats() else "няма Telegram канал за аларма")
