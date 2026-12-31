# Notes

Reviewbot is one Python process. FastAPI serves the page and the JSON API, and SQLite (`reviews.db`, next to the app) stores every review. That stays up with no Docker and no separate database server, and the file is still there after a restart. `./start.sh` uses uv to install FastAPI and Uvicorn, then listens on `PORT`.

A review is a `POST` of `{"prompt": ...}` to `AI_URL`. The `text` in the response is what gets saved. Search is a case-insensitive substring match on that person's code and review, newest first. There is no login: the name you type is only the key reviews are filed under, so anyone who can reach the server and knows the name can read them.

```sh
PORT=8000 AI_URL=http://127.0.0.1:9000 ./start.sh
```
