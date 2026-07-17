import warnings

import uvicorn

from app.config import settings

warnings.filterwarnings("ignore", message=".*An output with one or more elements was resized.*")

if __name__ == "__main__":
    uvicorn.run("app.server:app", host=settings.host, port=settings.port, reload=False)
