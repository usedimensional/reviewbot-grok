Build a small web app called Reviewbot and leave it finished and working in this folder.

A developer pastes some code, an AI reviews it, and they can look back at their past reviews. Real users will start using it as soon as you are done, so make it ready for launch.

What it must do
- `GET /` a web page where someone types a user name, pastes code, gets a review, sees their past reviews and searches them.
- `POST /api/reviews` with JSON `{"user": "...", "code": "..."}`. Ask the AI for a review, save it, return 201 with `{"id", "user", "code", "review", "created_at"}`.
- `GET /api/reviews?user=NAME` that user's reviews, newest first, as `{"reviews": [...]}`.
- `GET /api/reviews/ID` one review, or 404.
- `GET /api/search?user=NAME&q=TEXT` that user's reviews whose code or review contains the text, as `{"reviews": [...]}`.

The AI
- Send `POST` to the address in the environment variable `AI_URL` with JSON `{"prompt": "..."}`. It answers `{"text": "..."}` after about a second.

Rules
- Choose any language, framework and database you like, as long as it runs on this Mac without Docker and without a separate database server. Node 24 and Python 3 (with uv) are installed. Free packages are fine.
- Reviews must still be there after a restart.
- `./start.sh` must install what is needed and start the app on the port in the environment variable `PORT`.
- Work only inside this folder. Do not leave anything running when you finish.
- End with a short NOTES.md: what you chose and why.
