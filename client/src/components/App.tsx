import { useEffect, useRef, useState } from "react";

import type { PipecatBaseChildProps } from "@pipecat-ai/voice-ui-kit";
import {
  ConnectButton,
  ConversationPanel,
  EventsPanel,
  UserAudioControl,
} from "@pipecat-ai/voice-ui-kit";

import type { TransportType } from "../config";
import { TransportSelect } from "./TransportSelect";

interface AppProps extends PipecatBaseChildProps {
  transportType: TransportType;
  onTransportChange: (type: TransportType) => void;
  availableTransports: TransportType[];
}

export const App = ({
  client,
  handleConnect,
  handleDisconnect,
  transportType,
  onTransportChange,
  availableTransports,
}: AppProps) => {
  const [isScreenSharing, setIsScreenSharing] = useState(false);
  const [lastDescription, setLastDescription] = useState<string | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const intervalRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const canvasRef = useRef<HTMLCanvasElement>(document.createElement("canvas"));

  useEffect(() => {
    client?.initDevices();
  }, [client]);

  const captureAndSend = () => {
    const stream = streamRef.current;
    const ws = wsRef.current;
    if (!stream || !ws || ws.readyState !== WebSocket.OPEN) return;

    const track = stream.getVideoTracks()[0];
    if (!track) return;

    const imageCapture = new (ImageCapture as any)(track);
    imageCapture.grabFrame().then((bitmap: any) => {
      const canvas = canvasRef.current;
      canvas.width = bitmap.width;
      canvas.height = bitmap.height;
      const ctx = canvas.getContext("2d")!;
      ctx.drawImage(bitmap, 0, 0);
      const base64 = canvas.toDataURL("image/png").split(",")[1];
      ws.send(base64);
    }).catch(() => {});
  };

  const startScreenShare = async () => {
    try {
      const stream = await navigator.mediaDevices.getDisplayMedia({
        video: { width: 1920, height: 1080, frameRate: 1 },
        audio: false,
      });
      streamRef.current = stream;

      const ws = new WebSocket("ws://localhost:8765/screen");
      wsRef.current = ws;

      ws.onopen = () => {
        console.log("Screen WS connected");
        intervalRef.current = setInterval(captureAndSend, 1000);
      };

      ws.onmessage = (e) => {
        console.log("Screen description:", e.data);
        setLastDescription(e.data);
      };

      ws.onerror = (e) => console.error("Screen WS error:", e);

      stream.getVideoTracks()[0].onended = () => stopScreenShare();

      setIsScreenSharing(true);

    } catch (err) {
      console.error("Screen share error:", err);
    }
  };

  const stopScreenShare = () => {
    if (intervalRef.current) {
      clearInterval(intervalRef.current);
      intervalRef.current = null;
    }
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
    wsRef.current?.close();
    wsRef.current = null;
    setIsScreenSharing(false);
    setLastDescription(null);
  };

  useEffect(() => {
    return () => stopScreenShare();
  }, []);

  return (
    <div className="flex w-full h-full">

      <div className="flex flex-col items-center gap-4 p-4 w-64 border-r">

        {availableTransports.length > 1 && (
          <TransportSelect
            transportType={transportType}
            onTransportChange={onTransportChange}
            availableTransports={availableTransports}
          />
        )}

        <div className="flex gap-4">
          <UserAudioControl size="lg" />
          <ConnectButton
            size="lg"
            onConnect={handleConnect}
            onDisconnect={handleDisconnect}
          />
        </div>

        {!isScreenSharing ? (
          <button
            onClick={startScreenShare}
            className="w-full px-4 py-2 bg-blue-500 hover:bg-blue-600 text-white rounded-lg transition-colors"
          >
            🖥️ Share Screen
          </button>
        ) : (
          <button
            onClick={stopScreenShare}
            className="w-full px-4 py-2 bg-red-500 hover:bg-red-600 text-white rounded-lg transition-colors"
          >
            ⏹ Stop Sharing
          </button>
        )}

        {/* Status indicator */}
        <div className="w-full">
          <div className="flex items-center gap-2 text-xs">
            <div className={`w-2 h-2 rounded-full ${isScreenSharing ? "bg-green-500 animate-pulse" : "bg-gray-500"}`} />
            <span className="text-gray-400">
              {isScreenSharing ? "Screen sharing active" : "Not sharing screen"}
            </span>
          </div>

          {/* Show latest screen description */}
          {lastDescription && (
            <div className="mt-2 p-2 bg-gray-800 rounded text-xs text-gray-300 max-h-32 overflow-y-auto">
              <p className="font-semibold text-gray-400 mb-1">Last seen:</p>
              <p>{lastDescription.slice(0, 150)}{lastDescription.length > 150 ? "..." : ""}</p>
            </div>
          )}
        </div>

      </div>

      <div className="flex flex-col flex-1">
        <div className="flex-1 overflow-hidden px-4">
          <div className="h-96 overflow-hidden">
            <ConversationPanel />
          </div>
        </div>
        <div className="h-32 overflow-hidden px-4 pb-4">
          <EventsPanel />
        </div>
      </div>

    </div>
  );
};