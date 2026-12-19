# CrawlPay Render private trial
Upload the extracted files directly to the root of a private GitHub repository. Never upload a database, .env, API keys or passwords.
Render > New > Web Service > connect repository > Python 3 > Free. Leave Root Directory empty.
Build command: pip install -r requirements.txt
Start command: uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1
Health check path: /health
Set the following in Render's Environment section before deployment. Use different randomly generated 32-character letters and numbers for each secret. Store privately.
- PILOT_PASSWORD protects the browser with username pilot.
- OWNER_PASSWORD creates the owner on a fresh database. Sign in at /management as owner.
- WP_TRIAL_KEY is optional. It enables a connection-only check from the WordPress plugin for the specified hostname with strict access OFF.
- WP_TRIAL_HOST defaults to ytricks.freepage.cc. Hostname only, no https or slash.
Visit /health to wake the service before testing. Then open the assigned HTTPS root URL. After the browser login, register disposable publisher and company accounts separately. Try sample .test crawls.
Use CrawlPay Shield 0.5.0 in staging only. For connection testing use the HTTPS service origin and WP_TRIAL_KEY under Settings > CrawlPay Shield > Connect the gateway. This replaces the saved key on success. Do not enable strict mode. The connection check does not validate site ownership or send reports. Remove WP_TRIAL_KEY after testing. Normal gateway operations require verified ownership and a publisher-issued key. The browser password does not apply to the four gateway POST endpoints, which use plugin credentials.
This trial is temporary. Local SQLite files including accounts and issued keys can disappear on restarts, spin-downs or redeploys. The owner is recreated on a blank database from the environment. Simulated INR only, no production deployment or real user information. Keep both login credentials private and delete the service after testing. Close the private browser window to clear browser authentication.
