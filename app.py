"""Local development and WSGI entry point for AgriConnect."""

import os

from agriconnect.application import create_app
from agriconnect.database import initialize_database
from agriconnect.settings import DEFAULT_DATABASE, DEFAULT_REACT_BUILD, database_path


DB_PATH = str(DEFAULT_DATABASE)
REACT_BUILD = DEFAULT_REACT_BUILD
app = create_app({"DATABASE_PATH": lambda: DB_PATH, "REACT_BUILD": lambda: REACT_BUILD})


def init_db():
    with app.app_context():
        initialize_database(database_path())

        
if __name__ == "__main__":
    init_db()
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "5000")))
