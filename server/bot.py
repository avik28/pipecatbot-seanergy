import os
import asyncio

import httpx
from dotenv import load_dotenv
from loguru import logger

from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.runner import PipelineRunner
from pipecat.pipeline.task import PipelineParams, PipelineTask
from pipecat.processors.frame_processor import FrameProcessor
from pipecat.services.groq.llm import GroqLLMService, GroqLLMSettings
from pipecat.services.groq.stt import GroqSTTService, GroqSTTSettings
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.transports.base_transport import BaseTransport, TransportParams
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport
from pipecat.runner.types import RunnerArguments, SmallWebRTCRunnerArguments

load_dotenv(override=True)

SCREEN_SERVER_URL = "http://localhost:8765/context"


# ---------------------------------------------------------
# Screen Context Injector
# ---------------------------------------------------------

class ScreenContextInjector(FrameProcessor):

    def __init__(self, context: LLMContext):
        super().__init__()
        self.context = context
        self.last_injected = None
        self._http = httpx.AsyncClient()

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)

        try:
            resp = await self._http.get(SCREEN_SERVER_URL, timeout=1.0)
            description = resp.json().get("description")
        except Exception:
            description = None

        if description and description != self.last_injected:
            self.last_injected = description
            logger.info(f"Injecting screen context: {description[:80]}...")

            screen_msg = (
                "SCREEN CONTEXT:\n"
                f"{description}\n\n"
                "Use this when answering questions about the user's screen."
            )

            messages = self.context.messages
            updated = False
            for i, msg in enumerate(messages):
                if isinstance(msg.get("content"), str) and "SCREEN CONTEXT:" in msg["content"]:
                    messages[i]["content"] = screen_msg
                    updated = True
                    break

            if not updated:
                messages.insert(1, {"role": "system", "content": screen_msg})

        await self.push_frame(frame, direction)


# ---------------------------------------------------------
# Bot Pipeline
# ---------------------------------------------------------

async def run_bot(transport: BaseTransport):
    logger.info("Starting bot")

    stt = GroqSTTService(
        settings=GroqSTTSettings(model="whisper-large-v3-turbo"),
        api_key=os.getenv("GROQ_API_KEY"),
    )

    llm = GroqLLMService(
        settings=GroqLLMSettings(model=os.getenv("GROQ_MODEL")),
        api_key=os.getenv("GROQ_API_KEY"),
    )

    messages = [
        {
            "role": "system",
            "content": (
                "You are a helpful AI assistant that can hear the user and see their screen.\n\n"
                "When the user asks about their screen, use the SCREEN CONTEXT system message.\n\n"
                "If no screen context is available say: "
                "'I can't see your screen yet — please click Share Screen.'"
            ),
        }
    ]

    context = LLMContext(messages)

    user_agg, assistant_agg = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(
            vad_analyzer=SileroVADAnalyzer(),
        ),
    )

    screen_injector = ScreenContextInjector(context)

    pipeline = Pipeline([
        transport.input(),
        stt,
        user_agg,
        screen_injector,
        llm,
        transport.output(),
        assistant_agg,
    ])

    task = PipelineTask(pipeline, params=PipelineParams(enable_metrics=True))
    runner = PipelineRunner(handle_sigint=True)
    await runner.run(task)


# ---------------------------------------------------------
# Runner
# ---------------------------------------------------------

async def bot(runner_args: RunnerArguments):
    transport = None

    if isinstance(runner_args, SmallWebRTCRunnerArguments):
        transport = SmallWebRTCTransport(
            webrtc_connection=runner_args.webrtc_connection,
            params=TransportParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                video_in_enabled=False,
            ),
        )

    await run_bot(transport)


# ---------------------------------------------------------
# Main
# ---------------------------------------------------------

if __name__ == "__main__":
    from pipecat.runner.run import main
    main()