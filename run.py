"""Local development entry point.  Run with: python run.py"""

import os

from app import create_app

app = create_app()

if __name__ == '__main__':
    port = int(os.getenv('PORT', 5000))
    app.run(host=os.getenv('HOST', '127.0.0.1'), port=port, debug=app.config.get('DEBUG', False))


from flask import Flask

app = Flask(__name__)

# Your existing routes and application logic
# Your existing routes and application logic
