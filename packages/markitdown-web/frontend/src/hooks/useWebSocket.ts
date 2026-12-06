import { useEffect, useRef, useCallback, useState } from 'react';
import type { WSEvent } from '../types';

interface UseWebSocketOptions {
  taskId: string | null;
  onEvent: (event: WSEvent) => void;
  onDisconnect?: () => void;
  reconnectAttempts?: number;
}

// A terminal event means the server has nothing more to say about this task.
export const TERMINAL_EVENTS: WSEvent['event'][] = ['completed', 'failed'];

// A connection only counts as "healthy" — and resets the backoff counter —
// after it has survived this long. Resetting on `onopen` alone lets a server
// that accepts and immediately drops connections drive an endless loop.
const STABLE_CONNECTION_MS = 5000;

export function useWebSocket({
  taskId,
  onEvent,
  onDisconnect,
  reconnectAttempts = 3,
}: UseWebSocketOptions) {
  const wsRef = useRef<WebSocket | null>(null);
  const onEventRef = useRef(onEvent);
  const onDisconnectRef = useRef(onDisconnect);
  const connectRef = useRef<() => void>(() => {});
  const attemptsRef = useRef(0);
  const heartbeatRef = useRef<ReturnType<typeof setInterval> | undefined>(undefined);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const stableTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  // Set while tearing down, so a close we caused never schedules a retry.
  const closedByUsRef = useRef(false);
  // Set once a terminal event arrives; the task is finished, stop reconnecting.
  const finishedRef = useRef(false);
  const [connected, setConnected] = useState(false);

  useEffect(() => {
    onEventRef.current = onEvent;
    onDisconnectRef.current = onDisconnect;
  }, [onEvent, onDisconnect]);

  const cleanup = useCallback(() => {
    closedByUsRef.current = true;
    if (heartbeatRef.current) clearInterval(heartbeatRef.current);
    if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
    if (stableTimerRef.current) clearTimeout(stableTimerRef.current);
    heartbeatRef.current = undefined;
    reconnectTimerRef.current = undefined;
    stableTimerRef.current = undefined;
    wsRef.current?.close();
    wsRef.current = null;
  }, []);

  const connect = useCallback(() => {
    if (!taskId || finishedRef.current) return;

    closedByUsRef.current = false;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/api/v1/ws/${taskId}`;

    const ws = new WebSocket(wsUrl);
    wsRef.current = ws;

    ws.onopen = () => {
      setConnected(true);
      // Heartbeat every 15s
      heartbeatRef.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send('ping');
        }
      }, 15000);
      // Only a connection that stays up is allowed to clear the backoff.
      stableTimerRef.current = setTimeout(() => {
        attemptsRef.current = 0;
      }, STABLE_CONNECTION_MS);
    };

    ws.onmessage = (event) => {
      try {
        const data: WSEvent = JSON.parse(event.data);
        // Terminal event: the task is done, there is nothing to reconnect for.
        if (TERMINAL_EVENTS.includes(data.event)) {
          finishedRef.current = true;
        }
        onEventRef.current(data);
      } catch {
        // ignore non-JSON
      }
    };

    ws.onerror = () => {
      // onclose always follows; reconnect logic lives there.
    };

    ws.onclose = (event) => {
      // Superseded by a newer socket (task switch / unmount) — ignore.
      if (wsRef.current !== ws) return;

      setConnected(false);
      if (heartbeatRef.current) clearInterval(heartbeatRef.current);
      if (stableTimerRef.current) clearTimeout(stableTimerRef.current);

      // We closed it ourselves, or the task already reported a terminal state.
      if (closedByUsRef.current || finishedRef.current) return;

      // Server closed normally after finishing the task.
      if (event.code === 1000) return;

      // Attempt reconnection with linear backoff, bounded by reconnectAttempts.
      if (attemptsRef.current < reconnectAttempts) {
        attemptsRef.current++;
        reconnectTimerRef.current = setTimeout(() => {
          connectRef.current();
        }, 1000 * attemptsRef.current);
      } else {
        onDisconnectRef.current?.();
      }
    };
  }, [taskId, reconnectAttempts]);

  useEffect(() => {
    connectRef.current = connect;
  }, [connect]);

  useEffect(() => {
    finishedRef.current = false;
    attemptsRef.current = 0;
    connect();
    return cleanup;
  }, [connect, cleanup]);

  // Manual reconnect: clear the terminal latch so a deliberate retry works.
  const reconnect = useCallback(() => {
    finishedRef.current = false;
    attemptsRef.current = 0;
    if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current);
    wsRef.current?.close();
    wsRef.current = null;
    connect();
  }, [connect]);

  return { connected, reconnect };
}
