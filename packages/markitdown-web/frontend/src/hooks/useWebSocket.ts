import { useEffect, useRef, useCallback, useState } from 'react';
import type { WSEvent } from '../types';

interface UseWebSocketOptions {
  taskId: string | null;
  onEvent: (event: WSEvent) => void;
  onDisconnect?: () => void;
  reconnectAttempts?: number;
}

export function useWebSocket({
  taskId,
  onEvent,
  onDisconnect,
  reconnectAttempts = 3,
}: UseWebSocketOptions) {
  const wsRef = useRef<WebSocket | null>(null);
  const onEventRef = useRef(onEvent);
  const onDisconnectRef = useRef(onDisconnect);
  const attemptsRef = useRef(0);
  const heartbeatRef = useRef<ReturnType<typeof setInterval> | undefined>(undefined);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const [connected, setConnected] = useState(false);

  onEventRef.current = onEvent;
  onDisconnectRef.current = onDisconnect;

  const cleanup = useCallback(() => {
    if (heartbeatRef.current) clearInterval(heartbeatRef.current);
    if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
    wsRef.current?.close();
    wsRef.current = null;
  }, []);

  const connect = useCallback(() => {
    if (!taskId) return;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/api/v1/ws/${taskId}`;

    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onopen = () => {
      setConnected(true);
      attemptsRef.current = 0;
      // Heartbeat every 15s
      heartbeatRef.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send('ping');
        }
      }, 15000);
    };

    ws.onmessage = (event) => {
      try {
        const data: WSEvent = JSON.parse(event.data);
        onEventRef.current(data);
      } catch {
        // ignore non-JSON
      }
    };

    ws.onerror = () => {
      // attempt reconnect
    };

    ws.onclose = (event) => {
      setConnected(false);
      if (heartbeatRef.current) clearInterval(heartbeatRef.current);

      // Don't reconnect if the server closed normally after task completion
      if (event.code === 1000) {
        return;
      }

      // Attempt reconnection
      if (attemptsRef.current < reconnectAttempts) {
        attemptsRef.current++;
        reconnectTimerRef.current = setTimeout(() => {
          connect();
        }, 1000 * attemptsRef.current); // exponential backoff
      } else {
        onDisconnectRef.current?.();
      }
    };
  }, [taskId, reconnectAttempts]);

  useEffect(() => {
    connect();
    return cleanup;
  }, [connect, cleanup]);

  return { connected, reconnect: connect };
}
