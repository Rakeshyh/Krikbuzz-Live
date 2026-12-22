"""Start a loopback-only review match with disposable test accounts."""
import secrets
from aiohttp import web

from server import SERVICE, create_app


def create_review():
    fan, admin = "fan@example.test", "admin@example.test"
    fan_password = secrets.token_urlsafe(16)
    admin_password = secrets.token_urlsafe(16)
    # No inherited DB, provider keys or Redis connections. Discard the store on exit.
    app = create_app(dict(DB_PATH=":memory:", ADMIN_EMAIL=admin,
                          ADMIN_PASSWORD=admin_password))

    async def add_reviewer(app):
        srv = app[SERVICE]
        encoded = await srv.password(fan_password)
        srv.store.sql("INSERT INTO users VALUES(?,?,?,?,'fan')",
                      (secrets.token_hex(12), fan, "Review fan", encoded))

    app.on_startup.append(add_reviewer)
    return app, {fan: fan_password, admin: admin_password}


if __name__ == "__main__":
    app, accounts = create_review()
    print("Local review only. These passwords expire when the process stops.")
    for email, password in accounts.items():
        print(f"{email}    {password}")
    web.run_app(app, host="127.0.0.1", port=8010, access_log=None)
