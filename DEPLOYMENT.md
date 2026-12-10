# Single-command deployment (preview)
Prerequisites: authorized GitHub SSH access to this private repository, Python 3.10+, Docker Engine with Compose plugin.
After cloning, run bash run_all.sh. The service binds to localhost only.
Check curl http://127.0.0.1:8091/health and /catalogue.
Run bash update_all.sh to pull and rebuild after a GitHub update.
This is not unattended deployment yet. Live payments, Telegram bot, database persistence, source integration, media QA, secure streaming, rewards and automated updates are not implemented. Do not expose the preview publicly or take payments using it.
