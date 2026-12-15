# Hostribe

A group expense splitter built with HTML, CSS, JavaScript and Django, using SQLite as the database.

## Features

* Sign up, log in, profile settings and password reset
* Groups with email invitations
* Equal or exact expense splits
* Balances, suggested settlements and payment history with delete
* Recent activity for every group
* CSV export of expenses and payments
* Write what work was done in plain words, AI records it with points and a member graph updates
* Responsive layout and Django admin

## Run it

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000

Password reset links are printed in the terminal running the server.

To use the admin at http://127.0.0.1:8000/admin/ create an account first:

```bash
python manage.py createsuperuser
```

## AI agent

The work page needs a Google Gemini key. Create a file named `.env` next to `manage.py`, then restart the server:

```text
GEMINI_API_KEY=your_key
```

Each submitted note and the member names are sent to Google. Never share the `.env` file.

Checks on the AI: only current members, points estimated by the AI itself and never below 1, no repeat of the same chore on the same day, 300 characters and 20 notes per person per day.

## Test

```bash
python manage.py test
```

## Structure

```text
hostribe/    project settings and URLs
accounts/    custom user (email login), signup, profile, password reset
expenses/    groups, invitations, expenses, settlements, tests
templates/   HTML
static/      CSS, JavaScript, logo
```

## Deployment note

The settings are for local use. Before hosting it, change `SECRET_KEY`, set `DEBUG = False`, fill in `ALLOWED_HOSTS` and serve the static files with a web server.
