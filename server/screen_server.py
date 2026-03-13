import asyncio
import os
import time

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger
from openai import OpenAI

load_dotenv(override=True)

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

vision_client = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_API_KEY"),
)

screen_context = {"description": None}
last_analysis = 0
INTERVAL = 0.5


@app.get("/context")
async def get_context():
    return screen_context


@app.websocket("/screen")
async def screen_endpoint(websocket: WebSocket):
    global last_analysis
    await websocket.accept()
    logger.info("Screen share client connected")

    async def analyse(data: str):
        try:
            response = await asyncio.to_thread(
                vision_client.chat.completions.create,
                model="openrouter/healer-alpha",
                temperature=0,
                messages=[
                    {
                        "role": "system",
                        "content": "Analyse this computer screen. Describe apps, UI elements, text, errors. Be concise.",
                    },
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "Analyse this screen."},
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:image/png;base64,{data}"},
                            },
                        ],
                    },
                ],
            )
            description = response.choices[0].message.content.strip()
            logger.info(f"Vision: {description[:80]}...")
            screen_context["description"] = description
            await websocket.send_text(description)
        except Exception as e:
            logger.error(f"Vision error: {e}")

    try:
        while True:
            data = await websocket.receive_text()
            now = time.time()
            if now - last_analysis < INTERVAL:
                continue
            last_analysis = now
            asyncio.create_task(analyse(data))
    except Exception:
        logger.info("Screen share client disconnected")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8765)