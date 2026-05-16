"""Entry point: lockfile acquire + app.run()."""
from app import run
from lockfile import acquire


if __name__ == "__main__":
    acquire()
    run()
