"""cypy-web entry point."""
import uvicorn
import os
from dotenv import load_dotenv

load_dotenv()

HOST = os.getenv("CYPY_HOST", "0.0.0.0")
PORT = int(os.getenv("CYPY_PORT", "8000"))


def main():
    uvicorn.run(
        "cypy_web.api:app",
        host=HOST,
        port=PORT,
        reload=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
