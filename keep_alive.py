from flask import Flask
from threading import Thread

# Create a Flask web server instance
app = Flask('')

@app.route('/')
def home():
    """This is the route that UptimeRobot will ping."""
    return "I'm alive"

def run():
    """Runs the Flask server."""
    # Use 0.0.0.0 to make it accessible from outside the container
    app.run(host='0.0.0.0', port=8080)

def keep_alive():
    """
    Creates and starts a new thread that runs the Flask web server
    in the background, so it doesn't block the Discord bot.
    """
    server_thread = Thread(target=run)
    server_thread.start()

    